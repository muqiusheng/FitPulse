"""体重监测页：体重录入、同日覆盖确认、趋势折线图与历史分页管理。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from typing import TYPE_CHECKING

import matplotlib.dates as mdates
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from fitpulse.models import (
    DUPLICATE_DAY,
    INVALID_INPUT,
    NOT_FOUND,
    STORAGE_ERROR,
    FitPulseError,
    Weight,
)
from fitpulse.services.profile_weight import ProfileWeightService

from ..charts import MplCanvas
from ..theme import COLORS
from ..widgets import (
    CardFrame,
    EmptyStateCard,
    MetricCard,
    PageHeader,
    StatusBadge,
    make_button,
)
from .base import BasePage

if TYPE_CHECKING:
    from fitpulse.storage import Database


def _to_qdate(value: date) -> QDate:
    return QDate(value.year, value.month, value.day)


def _from_qdate(value: QDate) -> date:
    return date(value.year(), value.month(), value.day())


def _format_short_day(day: date, include_year: bool = False) -> str:
    if include_year:
        return f"{day.year}年{day.month}月{day.day}日"
    return f"{day.month}月{day.day}日"


def format_weight_summary(series: list[Weight]) -> str:
    """生成体重折线图的中文文字摘要。"""
    if not series:
        return "当前范围内暂无体重记录，点击“+ 记录体重”即可开始追踪变化。"
    if len(series) == 1:
        item = series[0]
        return (
            f"{item.day.isoformat()}：{item.kg:.1f} kg"
            "（再记录一次即可查看体重变化趋势）"
        )
    first = series[0]
    last = series[-1]
    include_year = first.day.year != last.day.year
    delta = last.kg - first.kg
    if abs(delta) < 1e-9:
        delta_text = "持平（0.0 kg）"
    else:
        delta_text = f"变化 {delta:+.1f} kg"
    return (
        f"{_format_short_day(first.day, include_year)} → "
        f"{_format_short_day(last.day, include_year)}："
        f"{first.kg:.1f} → {last.kg:.1f} kg，{delta_text}"
    )


def _set_widget_error(widget: QWidget, has_error: bool) -> None:
    widget.setProperty("error", has_error)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class WeightEntryDialog(QDialog):
    """记录体重弹窗（支持日期选择、错误定位与同日覆盖确认）。"""

    def __init__(
        self,
        service: ProfileWeightService,
        *,
        today_fn: Callable[[], date] = date.today,
        default_kg: float | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._today_fn = today_fn
        self.saved_weight: Weight | None = None

        self.setWindowTitle("记录体重")
        self.setModal(True)
        self.setMinimumWidth(420)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(14)

        title = QLabel("录入每日体重")
        title.setObjectName("SectionTitle")
        subtitle = QLabel("同日仅保留一条测量记录；若该日已有记录，保存时会提示确认覆盖。")
        subtitle.setObjectName("PageSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(12)

        today = self._today_fn()
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setDate(_to_qdate(today))
        form.addRow("测量日期：", self.date_edit)

        kg_row = QHBoxLayout()
        kg_row.setSpacing(8)
        self.kg_spin = QDoubleSpinBox()
        self.kg_spin.setRange(0.0, 500.0)
        self.kg_spin.setDecimals(1)
        self.kg_spin.setSingleStep(0.1)
        self.kg_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.kg_spin.setValue(default_kg if default_kg is not None else 65.0)
        kg_unit = QLabel("kg")
        kg_unit.setObjectName("MetricUnit")
        kg_row.addWidget(self.kg_spin, 1)
        kg_row.addWidget(kg_unit)
        form.addRow("体重数值：", kg_row)

        root.addLayout(form)

        self.error_label = QLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet(
            f"color: {COLORS['danger_text']}; background-color: {COLORS['danger_bg']}; "
            "border-radius: 8px; padding: 8px 10px; font-size: 12px;"
        )
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.btn_cancel = make_button("取消", "secondary")
        self.btn_save = make_button("保存体重", "primary")
        self.btn_save.setDefault(True)
        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_save)
        root.addLayout(btn_row)

        self.btn_cancel.clicked.connect(self.reject)
        self.btn_save.clicked.connect(self._on_save)
        self.date_edit.dateChanged.connect(lambda *_: self._clear_errors())
        self.kg_spin.valueChanged.connect(lambda *_: self._clear_errors())

        self.setTabOrder(self.date_edit, self.kg_spin)
        self.setTabOrder(self.kg_spin, self.btn_save)
        self.setTabOrder(self.btn_save, self.btn_cancel)

    def _clear_errors(self) -> None:
        _set_widget_error(self.date_edit, False)
        _set_widget_error(self.kg_spin, False)
        self.error_label.setVisible(False)
        self.error_label.setText("")

    def _show_error(self, message: str, field: str | None = None) -> None:
        self._clear_errors()
        self.error_label.setText(message)
        self.error_label.setVisible(True)
        if field == "day":
            _set_widget_error(self.date_edit, True)
            self.date_edit.setFocus()
        elif field == "kg":
            _set_widget_error(self.kg_spin, True)
            self.kg_spin.setFocus()
            self.kg_spin.selectAll()

    def _on_save(self) -> None:
        self._clear_errors()
        day = _from_qdate(self.date_edit.date())
        kg = float(self.kg_spin.value())

        self.btn_save.setEnabled(False)
        try:
            saved = self._service.save_weight(day, kg, replace=False)
            self.saved_weight = saved
            self.accept()
        except FitPulseError as exc:
            if exc.code == DUPLICATE_DAY:
                box = QMessageBox(self)
                box.setIcon(QMessageBox.Icon.Question)
                box.setWindowTitle("确认覆盖当日体重")
                box.setText(exc.message)
                box.setInformativeText("选择“取消”将保留原有记录，选择“覆盖保存”将更新为新数值。")
                btn_confirm = box.addButton("覆盖保存", QMessageBox.ButtonRole.AcceptRole)
                box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
                box.exec()
                if box.clickedButton() is btn_confirm:
                    try:
                        saved = self._service.save_weight(day, kg, replace=True)
                        self.saved_weight = saved
                        self.accept()
                        return
                    except FitPulseError as retry_exc:
                        self._show_error(retry_exc.message, retry_exc.field)
                        return
                return
            if exc.code == STORAGE_ERROR:
                self._show_error(f"{exc.message}（已保留当前输入，请检查存储位置后重试）")
            else:
                self._show_error(exc.message, exc.field)
        finally:
            self.btn_save.setEnabled(True)


class WeightsPage(BasePage):
    """体重变化管理页面。"""

    PAGE_SIZE = 10

    def __init__(
        self,
        db: Database | None = None,
        parent: QWidget | None = None,
        *,
        today_fn: Callable[[], date] = date.today,
    ) -> None:
        super().__init__(db=db, parent=parent)
        self._today_fn = today_fn
        self.service: ProfileWeightService | None = (
            ProfileWeightService(db, today_fn=today_fn) if db is not None else None
        )
        self._current_page = 1
        self._total_count = 0
        self._latest_weight: Weight | None = None

        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        # 1. 页眉
        header = PageHeader(
            title="体重监测",
            subtitle="按日期记录体重数据，支持补录、同日覆盖确认与折线趋势监测",
        )
        self.btn_add = make_button("+ 记录体重", "primary")
        self.btn_add.clicked.connect(self._open_add_dialog)
        header.add_action(self.btn_add)
        self.body_layout.addWidget(header)

        # 2. 顶部 3 张关键指标卡
        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(14)

        self.card_latest = MetricCard(
            title="最新体重",
            value="--",
            unit="kg",
            hint="尚未记录体重",
            badge_text="待记录",
            badge_tone="neutral",
        )
        self.card_delta = MetricCard(
            title="区间变化幅度",
            value="--",
            unit="",
            hint="需至少两条记录计算变化",
            badge_text="暂无趋势",
            badge_tone="neutral",
        )
        self.card_count = MetricCard(
            title="记录总次数",
            value="0",
            unit="次",
            hint="当前筛选区间内的称重次数",
            badge_text="全部历史",
            badge_tone="info",
        )

        metrics_row.addWidget(self.card_latest, 1)
        metrics_row.addWidget(self.card_delta, 1)
        metrics_row.addWidget(self.card_count, 1)
        self.body_layout.addLayout(metrics_row)

        # 3. 体重变化折线图卡片
        self.chart_card = CardFrame(padding=(20, 18, 20, 18), spacing=10)
        chart_header = QHBoxLayout()
        chart_header.setSpacing(10)

        chart_title = QLabel("体重变化折线图")
        chart_title.setObjectName("SectionTitle")
        self.chart_badge = StatusBadge("0 个数据点", "neutral")
        chart_header.addWidget(chart_title)
        chart_header.addStretch(1)
        chart_header.addWidget(self.chart_badge)
        self.chart_card.content_layout.addLayout(chart_header)

        self.chart_summary_label = QLabel("")
        self.chart_summary_label.setObjectName("PageSubtitle")
        self.chart_summary_label.setWordWrap(True)
        self.chart_card.content_layout.addWidget(self.chart_summary_label)

        self.chart_stack = QStackedWidget()

        canvas_page = QWidget()
        canvas_layout = QVBoxLayout(canvas_page)
        canvas_layout.setContentsMargins(0, 4, 0, 0)
        canvas_layout.setSpacing(6)
        self.chart_canvas = MplCanvas(width=7.6, height=3.1, dpi=100)
        self.chart_canvas.setMinimumHeight(260)
        canvas_layout.addWidget(self.chart_canvas)

        self.single_point_hint = QLabel(
            "提示：当前区间仅有 1 次称重记录，再记录一次即可查看体重变化趋势。"
        )
        self.single_point_hint.setStyleSheet(
            f"color: {COLORS['info_text']}; background-color: {COLORS['info_bg']}; "
            "border-radius: 8px; padding: 8px 12px; font-size: 12px;"
        )
        self.single_point_hint.setWordWrap(True)
        self.single_point_hint.setVisible(False)
        canvas_layout.addWidget(self.single_point_hint)

        self.chart_empty_card = EmptyStateCard(
            title="暂无可绘制的体重记录",
            description="点击下方按钮记录第一条体重，系统将按真实日期自动生成趋势折线图。",
            action_text="+ 立即记录体重",
            on_action=self._open_add_dialog,
            badge_text="开始体重监测",
        )
        self.chart_filtered_empty_card = EmptyStateCard(
            title="当前日期范围内无体重记录",
            description="尝试放宽起止日期条件，或重置筛选查看全部历史体重。",
            action_text="重置筛选",
            on_action=self._reset_filters,
            badge_text="筛选结果为空",
        )

        self.chart_stack.addWidget(canvas_page)               # index 0
        self.chart_stack.addWidget(self.chart_empty_card)     # index 1
        self.chart_stack.addWidget(self.chart_filtered_empty_card)  # index 2
        self.chart_card.content_layout.addWidget(self.chart_stack)
        self.body_layout.addWidget(self.chart_card)

        # 4. 历史体重筛选与分页表格卡片
        self.history_card = CardFrame(padding=(20, 18, 20, 18), spacing=12)

        history_header = QHBoxLayout()
        history_header.setSpacing(10)
        history_title = QLabel("历史体重明细")
        history_title.setObjectName("SectionTitle")
        self.history_range_badge = StatusBadge("全部日期", "neutral")
        history_header.addWidget(history_title)
        history_header.addStretch(1)
        history_header.addWidget(self.history_range_badge)
        self.history_card.content_layout.addLayout(history_header)

        # 筛选控制栏
        filter_row = QHBoxLayout()
        filter_row.setSpacing(10)

        today = self._today_fn()
        self.chk_start = QCheckBox("开始日期")
        self.start_date_edit = QDateEdit()
        self.start_date_edit.setCalendarPopup(True)
        self.start_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.start_date_edit.setDate(_to_qdate(today - timedelta(days=29)))
        self.start_date_edit.setEnabled(False)

        self.chk_end = QCheckBox("结束日期")
        self.end_date_edit = QDateEdit()
        self.end_date_edit.setCalendarPopup(True)
        self.end_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.end_date_edit.setDate(_to_qdate(today))
        self.end_date_edit.setEnabled(False)

        self.btn_query = make_button("筛选", "primary")
        self.btn_reset = make_button("重置筛选", "secondary")

        filter_row.addWidget(self.chk_start)
        filter_row.addWidget(self.start_date_edit)
        filter_row.addSpacing(6)
        filter_row.addWidget(self.chk_end)
        filter_row.addWidget(self.end_date_edit)
        filter_row.addSpacing(6)
        filter_row.addWidget(self.btn_query)
        filter_row.addWidget(self.btn_reset)
        filter_row.addStretch(1)
        self.history_card.content_layout.addLayout(filter_row)

        # 筛选错误 / 移出范围提示栏
        self.filter_notice = QLabel("")
        self.filter_notice.setWordWrap(True)
        self.filter_notice.setVisible(False)
        self.history_card.content_layout.addWidget(self.filter_notice)

        # 表格
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["测量日期", "体重 (kg)", "操作"])
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.setMinimumHeight(220)
        self.table.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.MinimumExpanding,
        )

        header_view = self.table.horizontalHeader()
        header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header_view.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header_view.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(2, 120)
        self.history_card.content_layout.addWidget(self.table)

        self.table_empty_hint = QLabel("")
        self.table_empty_hint.setObjectName("PageSubtitle")
        self.table_empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.table_empty_hint.setVisible(False)
        self.history_card.content_layout.addWidget(self.table_empty_hint)

        # 分页栏
        pager_row = QHBoxLayout()
        pager_row.setSpacing(10)
        self.page_info_label = QLabel("第 1 / 1 页（共 0 条）")
        self.page_info_label.setObjectName("PageSubtitle")
        self.btn_prev = make_button("上一页", "secondary")
        self.btn_next = make_button("下一页", "secondary")
        pager_row.addWidget(self.page_info_label)
        pager_row.addStretch(1)
        pager_row.addWidget(self.btn_prev)
        pager_row.addWidget(self.btn_next)
        self.history_card.content_layout.addLayout(pager_row)

        self.body_layout.addWidget(self.history_card)
        self.body_layout.addStretch(1)

        # 绑定交互事件
        self.chk_start.toggled.connect(self._on_start_toggle)
        self.chk_end.toggled.connect(self._on_end_toggle)
        self.btn_query.clicked.connect(self._on_apply_filter)
        self.btn_reset.clicked.connect(self._reset_filters)
        self.btn_prev.clicked.connect(self._go_prev_page)
        self.btn_next.clicked.connect(self._go_next_page)

    def _on_start_toggle(self, checked: bool) -> None:
        self.start_date_edit.setEnabled(checked)
        _set_widget_error(self.start_date_edit, False)

    def _on_end_toggle(self, checked: bool) -> None:
        self.end_date_edit.setEnabled(checked)
        _set_widget_error(self.end_date_edit, False)

    def _current_filters(self) -> tuple[date | None, date | None]:
        start = _from_qdate(self.start_date_edit.date()) if self.chk_start.isChecked() else None
        end = _from_qdate(self.end_date_edit.date()) if self.chk_end.isChecked() else None
        return start, end

    def _has_active_filter(self) -> bool:
        return self.chk_start.isChecked() or self.chk_end.isChecked()

    def _show_notice(self, message: str, *, tone: str = "info") -> None:
        if not message:
            self.filter_notice.setVisible(False)
            self.filter_notice.setText("")
            return
        if tone == "danger":
            fg, bg = COLORS["danger_text"], COLORS["danger_bg"]
        elif tone == "warning":
            fg, bg = COLORS["warning_text"], COLORS["warning_bg"]
        elif tone == "success":
            fg, bg = COLORS["success_text"], COLORS["success_bg"]
        else:
            fg, bg = COLORS["info_text"], COLORS["info_bg"]
        self.filter_notice.setStyleSheet(
            f"color: {fg}; background-color: {bg}; "
            "border-radius: 8px; padding: 8px 12px; font-size: 12px;"
        )
        self.filter_notice.setText(message)
        self.filter_notice.setVisible(True)

    def _on_apply_filter(self) -> None:
        self._current_page = 1
        self._show_notice("")
        self.refresh_data()

    def _reset_filters(self) -> None:
        self.chk_start.setChecked(False)
        self.chk_end.setChecked(False)
        today = self._today_fn()
        self.start_date_edit.setDate(_to_qdate(today - timedelta(days=29)))
        self.end_date_edit.setDate(_to_qdate(today))
        _set_widget_error(self.start_date_edit, False)
        _set_widget_error(self.end_date_edit, False)
        self._current_page = 1
        self._show_notice("")
        self.refresh_data()

    def _go_prev_page(self) -> None:
        if self._current_page > 1:
            self._current_page -= 1
            self.refresh_data()

    def _go_next_page(self) -> None:
        total_pages = max(1, (self._total_count + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        if self._current_page < total_pages:
            self._current_page += 1
            self.refresh_data()

    def _open_add_dialog(self) -> None:
        if self.service is None:
            QMessageBox.warning(self, "暂不可用", "当前未连接数据库，无法记录体重。")
            return
        default_kg = self._latest_weight.kg if self._latest_weight is not None else 65.0
        dlg = WeightEntryDialog(
            self.service,
            today_fn=self._today_fn,
            default_kg=default_kg,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.saved_weight is not None:
            saved = dlg.saved_weight
            start, end = self._current_filters()
            out_of_range = (
                (start is not None and saved.day < start)
                or (end is not None and saved.day > end)
            )
            self._current_page = 1
            self.refresh_data()
            if out_of_range:
                self._show_notice(
                    f"已保存 {saved.day.isoformat()} 的体重（{saved.kg:.1f} kg），"
                    "该日期不在当前筛选范围内，点击“重置筛选”可查看全部记录。",
                    tone="warning",
                )
            else:
                self._show_notice(
                    f"已成功保存 {saved.day.isoformat()} 的体重：{saved.kg:.1f} kg。",
                    tone="success",
                )
            self.data_changed.emit()

    def _confirm_delete(self, item: Weight) -> None:
        if self.service is None:
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("确认删除体重记录")
        box.setText(f"确定要删除 {item.day.isoformat()} 的体重记录（{item.kg:.1f} kg）吗？")
        box.setInformativeText("删除后该日称重记录将被移除，且无法恢复。")
        btn_del = box.addButton("确认删除", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is not btn_del:
            return

        try:
            self.service.delete_weight(item.day)
        except FitPulseError as exc:
            if exc.code == NOT_FOUND:
                self._show_notice("该条体重记录已不存在，已为您刷新列表。", tone="warning")
            else:
                self._show_notice(exc.message, tone="danger")
            self.refresh_data()
            return

        self._show_notice(
            f"已删除 {item.day.isoformat()} 的体重记录（{item.kg:.1f} kg）。",
            tone="info",
        )
        self.refresh_data()
        self.data_changed.emit()

    def refresh_data(self) -> None:
        """重新从服务层加载最新体重、折线序列与分页历史记录。"""
        _set_widget_error(self.start_date_edit, False)
        _set_widget_error(self.end_date_edit, False)

        if self.service is None:
            self.btn_add.setEnabled(False)
            self._update_metrics([], None, 0)
            self._render_chart([], has_any_data=False)
            self._render_table([], 0, has_any_data=False)
            return

        self.btn_add.setEnabled(True)
        start, end = self._current_filters()

        try:
            all_latest_page = self.service.list_weights(page=1, size=1)
            self._latest_weight = all_latest_page.items[0] if all_latest_page.items else None
            total_all = all_latest_page.total

            series = self.service.list_weight_series(start, end)
            page_data = self.service.list_weights(
                start, end, page=self._current_page, size=self.PAGE_SIZE
            )
            # 若删除后当前页越界，自动回退到最后一页
            if page_data.total > 0 and not page_data.items and self._current_page > 1:
                self._current_page = max(
                    1, (page_data.total + self.PAGE_SIZE - 1) // self.PAGE_SIZE
                )
                page_data = self.service.list_weights(
                    start, end, page=self._current_page, size=self.PAGE_SIZE
                )
        except FitPulseError as exc:
            if exc.code == INVALID_INPUT:
                if exc.field == "start":
                    _set_widget_error(self.start_date_edit, True)
                    self.start_date_edit.setFocus()
                elif exc.field == "end":
                    _set_widget_error(self.end_date_edit, True)
                    self.end_date_edit.setFocus()
            self._show_notice(exc.message, tone="danger")
            return

        self._total_count = page_data.total
        self._update_range_badge(start, end)
        self._update_metrics(series, self._latest_weight, total_all)
        self._render_chart(series, has_any_data=(total_all > 0))
        self._render_table(page_data.items, page_data.total, has_any_data=(total_all > 0))

    def _update_range_badge(self, start: date | None, end: date | None) -> None:
        if start is None and end is None:
            self.history_range_badge.setText("全部日期")
            self.history_range_badge.set_tone("neutral")
        elif start is not None and end is not None:
            self.history_range_badge.setText(f"{start.isoformat()} 至 {end.isoformat()}")
            self.history_range_badge.set_tone("info")
        elif start is not None:
            self.history_range_badge.setText(f"{start.isoformat()} 起")
            self.history_range_badge.set_tone("info")
        else:
            assert end is not None
            self.history_range_badge.setText(f"截至 {end.isoformat()}")
            self.history_range_badge.set_tone("info")

    def _update_metrics(
        self,
        series: list[Weight],
        latest: Weight | None,
        total_all: int,
    ) -> None:
        # 卡片 1：最新体重
        if latest is not None:
            self.card_latest.set_data(
                value=f"{latest.kg:.1f}",
                unit="kg",
                hint=f"最近测量日期：{latest.day.isoformat()}",
                badge_text="最新记录",
                badge_tone="info",
            )
        else:
            self.card_latest.set_data(
                value="--",
                unit="kg",
                hint="点击右上角“+ 记录体重”录入首次测量",
                badge_text="待记录",
                badge_tone="neutral",
            )

        # 卡片 2：区间变化幅度（末次减首次）
        if len(series) >= 2:
            delta = series[-1].kg - series[0].kg
            span_hint = f"{series[0].day.isoformat()} → {series[-1].day.isoformat()}"
            if abs(delta) < 1e-9:
                self.card_delta.set_data(
                    value="0.0",
                    unit="kg",
                    hint=span_hint,
                    badge_text="持平",
                    badge_tone="neutral",
                )
            elif delta < 0:
                self.card_delta.set_data(
                    value=f"{delta:+.1f}",
                    unit="kg",
                    hint=span_hint,
                    badge_text=f"下降 {abs(delta):.1f} kg",
                    badge_tone="success",
                )
            else:
                self.card_delta.set_data(
                    value=f"{delta:+.1f}",
                    unit="kg",
                    hint=span_hint,
                    badge_text=f"上升 {delta:.1f} kg",
                    badge_tone="warning",
                )
        elif len(series) == 1:
            self.card_delta.set_data(
                value="--",
                unit="",
                hint="再记录一次即可对比区间变化",
                badge_text="仅 1 条记录",
                badge_tone="info",
            )
        else:
            self.card_delta.set_data(
                value="--",
                unit="",
                hint="当前范围内暂无变化数据",
                badge_text="暂无趋势",
                badge_tone="neutral",
            )

        # 卡片 3：记录总次数
        filtered = self._has_active_filter()
        if filtered:
            self.card_count.set_data(
                value=str(len(series)),
                unit="次",
                hint=f"全库累计 {total_all} 次称重记录",
                badge_text="当前筛选",
                badge_tone="info",
            )
        else:
            self.card_count.set_data(
                value=str(total_all),
                unit="次",
                hint="已持久化保存至本地 SQLite 数据库",
                badge_text="全部历史",
                badge_tone="success" if total_all > 0 else "neutral",
            )

    def _render_chart(self, series: list[Weight], *, has_any_data: bool) -> None:
        self.chart_summary_label.setText(format_weight_summary(series))
        self.chart_badge.setText(f"{len(series)} 个数据点")
        self.chart_badge.set_tone("info" if series else "neutral")

        if not series:
            self.single_point_hint.setVisible(False)
            self.chart_stack.setCurrentIndex(2 if has_any_data and self._has_active_filter() else 1)
            return

        self.chart_stack.setCurrentIndex(0)
        self.single_point_hint.setVisible(len(series) == 1)

        ax = self.chart_canvas.reset_axes()
        days = [w.day for w in series]
        kgs = [w.kg for w in series]
        x_vals = [mdates.date2num(d) for d in days]

        # 样式细节：柔和横网格 + 去掉上/右边框
        ax.grid(True, axis="y", linestyle="--", linewidth=0.8, color=COLORS["border"], alpha=0.9)
        ax.set_axisbelow(True)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(COLORS["border_strong"])
        ax.spines["bottom"].set_color(COLORS["border_strong"])

        if len(series) == 1:
            ax.plot(
                x_vals,
                kgs,
                marker="o",
                markersize=9,
                color=COLORS["primary"],
                markerfacecolor=COLORS["primary"],
                markeredgecolor="#FFFFFF",
                markeredgewidth=2.0,
                linestyle="None",
                zorder=4,
            )
            ax.annotate(
                f"{kgs[0]:.1f} kg",
                xy=(x_vals[0], kgs[0]),
                xytext=(0, 12),
                textcoords="offset points",
                ha="center",
                fontsize=10,
                fontweight="bold",
                color=COLORS["primary_hover"],
            )
            ax.set_xlim(x_vals[0] - 1.5, x_vals[0] + 1.5)
            ax.set_ylim(max(0.0, kgs[0] - 2.0), kgs[0] + 2.0)
            ax.set_xticks([x_vals[0]])
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d"))
        else:
            ax.plot(
                x_vals,
                kgs,
                color=COLORS["primary"],
                linewidth=2.4,
                marker="o",
                markersize=7,
                markerfacecolor=COLORS["primary"],
                markeredgecolor="#FFFFFF",
                markeredgewidth=1.6,
                zorder=4,
            )
            y_min, y_max = min(kgs), max(kgs)
            y_span = max(1.0, y_max - y_min)
            pad = max(0.6, y_span * 0.25)
            bottom_limit = max(0.0, y_min - pad)
            top_limit = y_max + pad
            ax.set_ylim(bottom_limit, top_limit)
            ax.fill_between(
                x_vals,
                kgs,
                bottom_limit,
                color=COLORS["primary"],
                alpha=0.09,
                zorder=2,
            )

            # 点数较少时直接标注精确数值，直观易读
            if len(series) <= 12:
                for x_v, y_v in zip(x_vals, kgs):
                    ax.annotate(
                        f"{y_v:.1f}",
                        xy=(x_v, y_v),
                        xytext=(0, 9),
                        textcoords="offset points",
                        ha="center",
                        fontsize=9,
                        color=COLORS["text_primary"],
                    )

            span_days = (days[-1] - days[0]).days
            x_pad = max(0.3, span_days * 0.06)
            ax.set_xlim(x_vals[0] - x_pad, x_vals[-1] + x_pad)

            if len(series) <= 8:
                ax.set_xticks(x_vals)
            else:
                locator = mdates.AutoDateLocator(minticks=4, maxticks=8)
                ax.xaxis.set_major_locator(locator)

            fmt = "%Y-%m-%d" if days[0].year != days[-1].year else "%m-%d"
            ax.xaxis.set_major_formatter(mdates.DateFormatter(fmt))

        ax.set_ylabel("体重 (kg)", fontsize=10, labelpad=8)
        ax.tick_params(axis="both", labelsize=9)
        self.chart_canvas.figure.tight_layout(pad=1.2)
        self.chart_canvas.draw_idle()

    def _render_table(
        self,
        items: list[Weight],
        total: int,
        *,
        has_any_data: bool,
    ) -> None:
        self.table.setRowCount(len(items))
        for row_idx, item in enumerate(items):
            day_item = QTableWidgetItem(item.day.isoformat())
            day_item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

            kg_item = QTableWidgetItem(f"{item.kg:.1f}")
            kg_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            self.table.setItem(row_idx, 0, day_item)
            self.table.setItem(row_idx, 1, kg_item)

            action_wrap = QWidget()
            action_layout = QHBoxLayout(action_wrap)
            action_layout.setContentsMargins(6, 4, 6, 4)
            action_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            btn_del = QPushButton("删除")
            btn_del.setProperty("variant", "danger")
            btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_del.setFixedHeight(30)
            btn_del.clicked.connect(
                lambda _checked=False, target=item: self._confirm_delete(target)
            )
            action_layout.addWidget(btn_del)
            self.table.setCellWidget(row_idx, 2, action_wrap)

        if not items:
            self.table_empty_hint.setVisible(True)
            if has_any_data and self._has_active_filter():
                self.table_empty_hint.setText("当前筛选条件下没有匹配记录，请点击“重置筛选”查看全部历史。")
            else:
                self.table_empty_hint.setText("还没有任何体重记录，点击右上角“+ 记录体重”添加第一条吧。")
        else:
            self.table_empty_hint.setVisible(False)

        total_pages = max(1, (total + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        self.page_info_label.setText(f"第 {self._current_page} / {total_pages} 页（共 {total} 条）")
        self.btn_prev.setEnabled(self._current_page > 1)
        self.btn_next.setEnabled(self._current_page < total_pages)
