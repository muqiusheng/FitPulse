"""体重监测页：体重录入与编辑、同日覆盖确认、目标线趋势图与历史记录管理。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from typing import TYPE_CHECKING

import matplotlib.dates as mdates
from PySide6.QtCore import QDate, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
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
    Goals,
    Weight,
)
from fitpulse.services.goals import GoalService
from fitpulse.services.profile_weight import ProfileWeightService

from ..charts import MplCanvas, format_date_axis
from ..theme import COLORS
from ..widgets import (
    CardFrame,
    EmptyStateCard,
    MetricCard,
    PageHeader,
    SegmentedControl,
    make_button,
    style_table,
)
from .base import BasePage

if TYPE_CHECKING:
    from fitpulse.storage import Database


def _to_qdate(value: date) -> QDate:
    return QDate(value.year, value.month, value.day)


def _from_qdate(value: QDate) -> date:
    return date(value.year(), value.month(), value.day())


def _set_widget_error(widget: QWidget, has_error: bool) -> None:
    widget.setProperty("error", has_error)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def _field_label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(
        f"color: {COLORS['text_secondary']}; font-size: 13px; font-weight: 600;"
    )
    return lbl


def _weight_delta_tone(
    delta: float,
    goals: Goals,
    start_kg: float | None = None,
) -> tuple[str, str]:
    """根据用户目标体重方向返回变化色调 (badge_tone, text_color)。"""
    if abs(delta) < 1e-9:
        return ("neutral", COLORS["text_primary"])
    if goals.target_kg is None:
        return ("info", COLORS["info_text"])

    ref = goals.baseline_kg if goals.baseline_kg is not None else start_kg
    if ref is None or abs(goals.target_kg - ref) < 1e-9:
        return ("neutral", COLORS["text_primary"])

    want_loss = goals.target_kg < ref
    is_favorable = (delta < 0) if want_loss else (delta > 0)
    if is_favorable:
        return ("success", COLORS["success_text"])
    return ("warning", COLORS["warning_text"])


def format_weight_summary(series: list[Weight]) -> str:
    """生成体重折线图的简洁文字摘要。"""
    if not series:
        return "当前区间暂无体重记录"
    if len(series) == 1:
        item = series[0]
        return f"{item.day.month}月{item.day.day}日 · {item.kg:.1f} kg，共 1 次记录"
    return f"{series[0].kg:.1f} → {series[-1].kg:.1f} kg，共 {len(series)} 次记录"


class WeightEntryDialog(QDialog):
    """新增或编辑体重弹窗（打开时自动聚焦并全选体重输入框，支持同日覆盖确认）。"""

    def __init__(
        self,
        service: ProfileWeightService,
        *,
        today_fn: Callable[[], date] = date.today,
        default_kg: float | None = None,
        editing: Weight | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._today_fn = today_fn
        self._editing = editing
        self.saved_weight: Weight | None = None

        is_edit = editing is not None
        self.setWindowTitle("编辑体重" if is_edit else "记体重")
        self.setModal(True)
        self.setMinimumWidth(380)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 22)
        root.setSpacing(14)

        title = QLabel("编辑体重记录" if is_edit else "记录今日体重")
        title.setObjectName("SectionTitle")
        subtitle = QLabel(
            "修改日期或体重数值，保存后将同步更新趋势图。"
            if is_edit
            else "每天保留一条记录，若该日已有记录会先请您确认。"
        )
        subtitle.setObjectName("PageSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        # 日期
        root.addWidget(_field_label("测量日期"))
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setMinimumWidth(140)
        init_day = editing.day if editing is not None else self._today_fn()
        self.date_edit.setDate(_to_qdate(init_day))
        root.addWidget(self.date_edit)

        # 体重
        root.addWidget(_field_label("体重"))
        self.kg_spin = QDoubleSpinBox()
        self.kg_spin.setRange(0.0, 500.0)
        self.kg_spin.setDecimals(1)
        self.kg_spin.setSingleStep(0.1)
        self.kg_spin.setSuffix(" kg")
        self.kg_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        init_kg = (
            editing.kg
            if editing is not None
            else (default_kg if default_kg is not None else 65.0)
        )
        self.kg_spin.setValue(init_kg)
        root.addWidget(self.kg_spin)

        # 错误提示
        self.error_label = QLabel("")
        self.error_label.setObjectName("FormError")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        # 按钮
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 4, 0, 0)
        btn_row.setSpacing(10)
        btn_row.addStretch(1)
        self.btn_cancel = make_button("取消", "secondary")
        self.btn_save = make_button("保存修改" if is_edit else "保存记录", "primary")
        self.btn_save.setDefault(True)
        self.btn_save.setAutoDefault(True)
        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_save)
        root.addLayout(btn_row)

        self.btn_cancel.clicked.connect(self.reject)
        self.btn_save.clicked.connect(self._on_save)
        self.date_edit.dateChanged.connect(lambda *_: self._clear_errors())
        self.kg_spin.valueChanged.connect(lambda *_: self._clear_errors())

        self.setTabOrder(self.kg_spin, self.date_edit)
        self.setTabOrder(self.date_edit, self.btn_save)
        self.setTabOrder(self.btn_save, self.btn_cancel)

        QTimer.singleShot(0, self._focus_kg_input)

    def _focus_kg_input(self) -> None:
        self.kg_spin.setFocus()
        self.kg_spin.selectAll()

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
            self._focus_kg_input()

    def _confirm_overwrite(self, message: str) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("确认覆盖体重")
        box.setText(message)
        box.setInformativeText("选择“取消”将保留原有记录，选择“覆盖保存”将更新为新数值。")
        btn_confirm = box.addButton("覆盖保存", QMessageBox.ButtonRole.AcceptRole)
        btn_cancel = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(btn_cancel)
        box.exec()
        return box.clickedButton() is btn_confirm

    def _on_save(self) -> None:
        self._clear_errors()
        day = _from_qdate(self.date_edit.date())
        kg = float(self.kg_spin.value())

        same_day_edit = self._editing is not None and day == self._editing.day
        self.btn_save.setEnabled(False)
        try:
            saved = self._service.save_weight(day, kg, replace=same_day_edit)
        except FitPulseError as exc:
            if exc.code == DUPLICATE_DAY:
                if not self._confirm_overwrite(exc.message):
                    self.btn_save.setEnabled(True)
                    return
                try:
                    saved = self._service.save_weight(day, kg, replace=True)
                except FitPulseError as retry_exc:
                    self._show_error(retry_exc.message, retry_exc.field)
                    self.btn_save.setEnabled(True)
                    return
            elif exc.code == STORAGE_ERROR:
                self._show_error("保存失败，请稍后重试（当前输入已保留）。")
                self.btn_save.setEnabled(True)
                return
            else:
                self._show_error(exc.message, exc.field)
                self.btn_save.setEnabled(True)
                return

        # 编辑时若更改了日期，新日期写入成功后再移除旧日期记录
        if self._editing is not None and day != self._editing.day:
            try:
                self._service.delete_weight(self._editing.day)
            except FitPulseError as exc:
                if exc.code != NOT_FOUND:
                    self._show_error("新记录已保存，但清理旧日期记录失败，请手动检查。")
                    self.btn_save.setEnabled(True)
                    return

        self.saved_weight = saved
        self.btn_save.setEnabled(True)
        self.accept()


class WeightsPage(BasePage):
    """体重变化管理页面。"""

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
        self.goal_service: GoalService | None = (
            GoalService(db, today_fn=today_fn) if db is not None else None
        )
        self._range_mode = "30d"
        self._syncing_dates = False
        self._current_page = 1
        self._page_size = 10
        self._total_count = 0
        self._latest_weight: Weight | None = None
        self._current_goals = Goals()
        self._page_items: list[Weight] = []

        self._build_ui()
        self._apply_preset_dates("30d")
        self.refresh_data()
        self._dirty = False

    def set_database(self, db: Database | None) -> None:
        super().set_database(db)
        self.service = (
            ProfileWeightService(db, today_fn=self._today_fn) if db is not None else None
        )
        self.goal_service = (
            GoalService(db, today_fn=self._today_fn) if db is not None else None
        )
        self._current_page = 1
        self._total_count = 0
        self._latest_weight = None
        self._current_goals = Goals()
        self._page_items = []

    def _build_ui(self) -> None:
        # 1. 页眉
        header = PageHeader(title="体重监测", subtitle="追踪体重变化趋势与目标进度")
        self.btn_add = make_button("记体重", "primary", icon_name="plus")
        self.btn_add.clicked.connect(self.open_add_dialog)
        header.add_action(self.btn_add)
        self.body_layout.addWidget(header)

        # 2. 筛选栏（位于折线图与指标上方，即时生效）
        filter_row = QHBoxLayout()
        filter_row.setSpacing(12)

        self.range_segment = SegmentedControl(
            [
                ("30d", "近 30 天"),
                ("7d", "近 7 天"),
                ("90d", "近 90 天"),
                ("all", "全部"),
                ("custom", "自定义"),
            ],
            default="30d",
        )
        self.range_segment.changed.connect(self._on_range_mode_changed)
        filter_row.addWidget(self.range_segment)

        self.custom_range_wrap = QWidget()
        custom_layout = QHBoxLayout(self.custom_range_wrap)
        custom_layout.setContentsMargins(0, 0, 0, 0)
        custom_layout.setSpacing(8)

        self.start_date_edit = QDateEdit()
        self.start_date_edit.setCalendarPopup(True)
        self.start_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.start_date_edit.setMinimumWidth(132)

        sep = QLabel("至")
        sep.setObjectName("PageSubtitle")

        self.end_date_edit = QDateEdit()
        self.end_date_edit.setCalendarPopup(True)
        self.end_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.end_date_edit.setMinimumWidth(132)

        custom_layout.addWidget(self.start_date_edit)
        custom_layout.addWidget(sep)
        custom_layout.addWidget(self.end_date_edit)
        self.custom_range_wrap.setVisible(False)
        filter_row.addWidget(self.custom_range_wrap)
        filter_row.addStretch(1)
        self.body_layout.addLayout(filter_row)

        self.start_date_edit.dateChanged.connect(self._on_custom_date_changed)
        self.end_date_edit.dateChanged.connect(self._on_custom_date_changed)

        # 3. 顶部 3 张清爽指标卡
        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(14)

        self.card_latest = MetricCard(
            title="最新体重",
            value="--",
            unit="kg",
            hint="暂无记录",
            icon_name="gauge",
            icon_fg=COLORS["primary"],
            icon_bg=COLORS["primary_soft"],
        )
        self.card_delta = MetricCard(
            title="区间变化",
            value="--",
            hint="暂无记录",
            icon_name="activity",
            icon_fg=COLORS["info"],
            icon_bg=COLORS["info_bg"],
        )
        self.card_target = MetricCard(
            title="距目标体重",
            value="--",
            hint="前往“我的”设置目标体重",
            clickable=True,
            icon_name="target",
            icon_fg=COLORS["warning"],
            icon_bg=COLORS["warning_bg"],
        )
        self.card_target.clicked.connect(self._on_target_card_clicked)

        metrics_row.addWidget(self.card_latest, 1)
        metrics_row.addWidget(self.card_delta, 1)
        metrics_row.addWidget(self.card_target, 1)
        self.body_layout.addLayout(metrics_row)

        # 4. 体重趋势折线图卡片
        self.chart_card = CardFrame(padding=(20, 18, 20, 16), spacing=10)
        chart_header = QHBoxLayout()
        chart_header.setSpacing(10)
        chart_title = QLabel("体重趋势")
        chart_title.setObjectName("SectionTitle")
        self.chart_summary_label = QLabel("")
        self.chart_summary_label.setObjectName("PageSubtitle")
        chart_header.addWidget(chart_title)
        chart_header.addStretch(1)
        chart_header.addWidget(self.chart_summary_label)
        self.chart_card.content_layout.addLayout(chart_header)

        self.chart_stack = QStackedWidget()

        canvas_page = QWidget()
        canvas_layout = QVBoxLayout(canvas_page)
        canvas_layout.setContentsMargins(0, 2, 0, 0)
        canvas_layout.setSpacing(6)
        self.chart_canvas = MplCanvas(width=7.4, height=2.4, dpi=100, min_height=240)
        canvas_layout.addWidget(self.chart_canvas)

        self.single_point_hint = QLabel("再记录一次即可查看体重变化趋势")
        self.single_point_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.single_point_hint.setStyleSheet(
            f"color: {COLORS['text_muted']}; font-size: 12px; padding: 2px 0;"
        )
        self.single_point_hint.setVisible(False)
        canvas_layout.addWidget(self.single_point_hint)

        self.chart_empty_card = EmptyStateCard(
            title="还没有体重记录",
            description="点击下方按钮记录第一次体重，系统会自动绘制变化趋势。",
            action_text="+ 记体重",
            on_action=self.open_add_dialog,
            icon_name="gauge",
        )
        self.chart_filtered_empty_card = EmptyStateCard(
            title="当前时间范围内无记录",
            description="可以切换更长的时间范围，或点击查看全部历史记录。",
            action_text="查看全部",
            on_action=self._show_all_range,
            icon_name="calendar",
        )

        self.chart_stack.addWidget(canvas_page)
        self.chart_stack.addWidget(self.chart_empty_card)
        self.chart_stack.addWidget(self.chart_filtered_empty_card)
        self.chart_card.content_layout.addWidget(self.chart_stack)
        self.body_layout.addWidget(self.chart_card)

        # 5. 历史体重记录卡片
        self.history_card = CardFrame(padding=(20, 18, 20, 16), spacing=12)
        history_header = QHBoxLayout()
        history_title = QLabel("历史记录")
        history_title.setObjectName("SectionTitle")
        history_tip = QLabel("双击行可快速编辑")
        history_tip.setObjectName("MetricHint")
        history_header.addWidget(history_title)
        history_header.addStretch(1)
        history_header.addWidget(history_tip)
        self.history_card.content_layout.addLayout(history_header)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["日期", "体重 (kg)", "较上次", "操作"])
        style_table(self.table, row_height=44)
        self.table.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )

        alignments = (
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter,
        )
        for col, align in enumerate(alignments):
            h_item = self.table.horizontalHeaderItem(col)
            if h_item is not None:
                h_item.setTextAlignment(align)

        hv = self.table.horizontalHeader()
        hv.setMinimumSectionSize(90)
        hv.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hv.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hv.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hv.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 140)
        self.table.setColumnWidth(3, 136)
        self.table.cellDoubleClicked.connect(self._on_row_double_clicked)
        self.history_card.content_layout.addWidget(self.table)

        self.table_empty_hint = QLabel("")
        self.table_empty_hint.setObjectName("PageSubtitle")
        self.table_empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.table_empty_hint.setStyleSheet("padding: 18px 0;")
        self.table_empty_hint.setVisible(False)
        self.history_card.content_layout.addWidget(self.table_empty_hint)

        # 分页栏
        pager_row = QHBoxLayout()
        pager_row.setSpacing(10)
        self.page_info_label = QLabel("第 1 / 1 页（共 0 条）")
        self.page_info_label.setObjectName("PageSubtitle")

        lbl_size = QLabel("每页")
        lbl_size.setObjectName("MetricHint")
        self.page_size_combo = QComboBox()
        for sz in (10, 20, 50):
            self.page_size_combo.addItem(f"{sz} 条", sz)
        self.page_size_combo.setMinimumWidth(98)
        self.page_size_combo.currentIndexChanged.connect(self._on_page_size_changed)

        self.btn_prev = make_button("上一页", "secondary")
        self.btn_next = make_button("下一页", "secondary")
        self.btn_prev.clicked.connect(self._go_prev_page)
        self.btn_next.clicked.connect(self._go_next_page)

        pager_row.addWidget(self.page_info_label)
        pager_row.addStretch(1)
        pager_row.addWidget(lbl_size)
        pager_row.addWidget(self.page_size_combo)
        pager_row.addSpacing(4)
        pager_row.addWidget(self.btn_prev)
        pager_row.addWidget(self.btn_next)
        self.history_card.content_layout.addLayout(pager_row)

        self.body_layout.addWidget(self.history_card)
        self.body_layout.addStretch(1)

    # ------------------------------------------------------------------
    # 筛选与分页交互
    # ------------------------------------------------------------------
    def _apply_preset_dates(self, mode: str) -> None:
        today = self._today_fn()
        if mode == "7d":
            start, end = today - timedelta(days=6), today
        elif mode == "90d":
            start, end = today - timedelta(days=89), today
        else:
            start, end = today - timedelta(days=29), today
        self._syncing_dates = True
        try:
            self.start_date_edit.setDate(_to_qdate(start))
            self.end_date_edit.setDate(_to_qdate(end))
        finally:
            self._syncing_dates = False

    def _on_range_mode_changed(self, mode: str) -> None:
        self._range_mode = mode
        is_custom = mode == "custom"
        self.custom_range_wrap.setVisible(is_custom)
        _set_widget_error(self.start_date_edit, False)
        _set_widget_error(self.end_date_edit, False)
        if mode in ("7d", "30d", "90d"):
            self._apply_preset_dates(mode)
        self._current_page = 1
        self.refresh_data()

    def _on_custom_date_changed(self) -> None:
        if self._syncing_dates or self._range_mode != "custom":
            return
        self._current_page = 1
        self.refresh_data()

    def _show_all_range(self) -> None:
        self.range_segment.set_value("all")
        self._on_range_mode_changed("all")

    def _current_filters(self) -> tuple[date | None, date | None]:
        if self._range_mode == "all":
            return None, None
        return _from_qdate(self.start_date_edit.date()), _from_qdate(self.end_date_edit.date())

    def _on_page_size_changed(self) -> None:
        size = self.page_size_combo.currentData()
        if isinstance(size, int) and size > 0:
            self._page_size = size
            self._current_page = 1
            self.refresh_data()

    def _go_prev_page(self) -> None:
        if self._current_page > 1:
            self._current_page -= 1
            self.refresh_data()

    def _go_next_page(self) -> None:
        total_pages = max(1, (self._total_count + self._page_size - 1) // self._page_size)
        if self._current_page < total_pages:
            self._current_page += 1
            self.refresh_data()

    def _on_target_card_clicked(self) -> None:
        if self._current_goals.target_kg is None:
            self.navigate_requested.emit("profile:goals")

    # ------------------------------------------------------------------
    # 新增 / 编辑 / 删除
    # ------------------------------------------------------------------
    def open_add_dialog(self) -> None:
        """弹出新增体重录入框（供本页按钮及首页快捷入口调用）。"""
        if self.service is None:
            self.notify_toast("当前暂不可用", "error")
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
            self._current_page = 1
            self.refresh_data()
            start, end = self._current_filters()
            out_of_range = (
                (start is not None and saved.day < start)
                or (end is not None and saved.day > end)
            )
            if out_of_range:
                self.notify_toast(
                    f"已保存 {saved.day.isoformat()}（{saved.kg:.1f} kg），不在当前筛选范围内",
                    "info",
                )
            else:
                self.notify_toast(
                    f"已记录 {saved.day.isoformat()} 体重 {saved.kg:.1f} kg",
                    "success",
                )
            self.data_changed.emit()

    def _open_edit_dialog(self, item: Weight) -> None:
        if self.service is None:
            return
        dlg = WeightEntryDialog(
            self.service,
            today_fn=self._today_fn,
            editing=item,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.saved_weight is not None:
            saved = dlg.saved_weight
            self.refresh_data()
            self.notify_toast(
                f"已更新 {saved.day.isoformat()} 体重为 {saved.kg:.1f} kg",
                "success",
            )
            self.data_changed.emit()

    def _on_row_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._page_items):
            self._open_edit_dialog(self._page_items[row])

    def _confirm_delete(self, item: Weight) -> None:
        if self.service is None:
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("删除体重记录")
        box.setText(f"确定删除 {item.day.isoformat()} 的体重记录（{item.kg:.1f} kg）吗？")
        box.setInformativeText("删除后无法恢复。")
        btn_del = box.addButton("确认删除", QMessageBox.ButtonRole.DestructiveRole)
        btn_cancel = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(btn_cancel)
        box.exec()
        if box.clickedButton() is not btn_del:
            return

        try:
            self.service.delete_weight(item.day)
        except FitPulseError as exc:
            if exc.code == NOT_FOUND:
                self.notify_toast("该条记录已不存在，已同步刷新", "warning")
                self.refresh_data()
                self.data_changed.emit()
            else:
                self.notify_toast(exc.message, "error")
            return

        self.refresh_data()
        self.notify_toast(f"已删除 {item.day.isoformat()} 的记录", "info")
        self.data_changed.emit()

    # ------------------------------------------------------------------
    # 数据加载与渲染
    # ------------------------------------------------------------------
    def refresh_data(self) -> None:
        """重新拉取最新体重、目标设置、趋势序列与分页历史记录。"""
        _set_widget_error(self.start_date_edit, False)
        _set_widget_error(self.end_date_edit, False)

        if self.service is None:
            self.btn_add.setEnabled(False)
            self._update_metrics([], None, Goals())
            self._render_chart([], Goals(), has_any_data=False)
            self._render_table([], 0, {}, has_any_data=False)
            return

        if self._range_mode in ("7d", "30d", "90d"):
            self._apply_preset_dates(self._range_mode)

        start, end = self._current_filters()
        if start is not None and end is not None and start > end:
            _set_widget_error(self.start_date_edit, True)
            _set_widget_error(self.end_date_edit, True)
            self.notify_toast("开始日期不能晚于结束日期", "error")
            return

        self.btn_add.setEnabled(True)
        try:
            all_series = self.service.list_weight_series()
            total_all = len(all_series)
            self._latest_weight = all_series[-1] if all_series else None
            self._current_goals = (
                self.goal_service.get_goals() if self.goal_service is not None else Goals()
            )

            series = self.service.list_weight_series(start, end)
            page_data = self.service.list_weights(
                start, end, page=self._current_page, size=self._page_size
            )
            if page_data.total > 0 and not page_data.items and self._current_page > 1:
                self._current_page = max(
                    1, (page_data.total + self._page_size - 1) // self._page_size
                )
                page_data = self.service.list_weights(
                    start, end, page=self._current_page, size=self._page_size
                )
        except FitPulseError as exc:
            if exc.code == INVALID_INPUT:
                _set_widget_error(self.start_date_edit, exc.field == "start")
                _set_widget_error(self.end_date_edit, exc.field == "end")
            self.notify_toast(exc.message, "error")
            return

        prev_kg_by_day: dict[date, float] = {}
        for idx in range(1, len(all_series)):
            prev_kg_by_day[all_series[idx].day] = all_series[idx - 1].kg

        self._total_count = page_data.total
        self._page_items = list(page_data.items)
        self._update_metrics(series, self._latest_weight, self._current_goals)
        self._render_chart(series, self._current_goals, has_any_data=(total_all > 0))
        self._render_table(
            page_data.items,
            page_data.total,
            prev_kg_by_day,
            has_any_data=(total_all > 0),
        )

    def _update_metrics(
        self,
        series: list[Weight],
        latest: Weight | None,
        goals: Goals,
    ) -> None:
        # 1. 最新体重
        if latest is not None:
            self.card_latest.set_data(
                value=f"{latest.kg:.1f}",
                unit="kg",
                hint=f"{latest.day.month}月{latest.day.day}日 测量",
            )
        else:
            self.card_latest.set_data(value="--", unit="kg", hint="暂无记录")

        # 2. 区间变化（按目标体重方向智能配色）
        if len(series) >= 2:
            delta = series[-1].kg - series[0].kg
            tone, fg = _weight_delta_tone(delta, goals, start_kg=series[0].kg)
            if abs(delta) < 1e-9:
                self.card_delta.set_data(value="持平", hint="与区间首次相同")
            else:
                self.card_delta.set_data(
                    value=f"{delta:+.1f}",
                    unit="kg",
                    hint=f"{series[0].kg:.1f} → {series[-1].kg:.1f} kg",
                    badge_text="下降" if delta < 0 else "上升",
                    badge_tone=tone,
                )
            self.card_delta.value_label.setStyleSheet(
                f"color: {fg}; font-size: 28px; font-weight: 700;"
            )
        elif len(series) == 1:
            self.card_delta.set_data(value="--", hint="再记一次即可对比")
            self.card_delta.value_label.setStyleSheet("")
        else:
            self.card_delta.set_data(value="--", hint="当前区间暂无记录")
            self.card_delta.value_label.setStyleSheet("")

        # 3. 距目标体重
        target = goals.target_kg
        if target is None:
            self.card_target.set_data(value="--", hint="前往“我的”设置目标体重 →")
            self.card_target.setCursor(Qt.CursorShape.PointingHandCursor)
            self.card_target.value_label.setStyleSheet("")
            return

        self.card_target.setCursor(Qt.CursorShape.ArrowCursor)
        if latest is None:
            self.card_target.set_data(value="--", hint=f"目标 {target:.1f} kg · 待录体重")
            self.card_target.value_label.setStyleSheet("")
            return

        ref = goals.baseline_kg
        if ref is not None and abs(target - ref) >= 1e-9:
            reached = (latest.kg <= target + 1e-9) if target < ref else (latest.kg >= target - 1e-9)
        else:
            reached = abs(latest.kg - target) < 0.05

        if reached:
            self.card_target.set_data(
                value="已达标",
                hint=f"目标 {target:.1f} kg",
                badge_text="达成",
                badge_tone="success",
            )
            self.card_target.value_label.setStyleSheet(
                f"color: {COLORS['success_text']}; font-size: 26px; font-weight: 700;"
            )
        else:
            diff = abs(latest.kg - target)
            self.card_target.set_data(
                value=f"还差 {diff:.1f}",
                unit="kg",
                hint=f"目标 {target:.1f} kg",
            )
            self.card_target.value_label.setStyleSheet(
                f"color: {COLORS['text_primary']}; font-size: 26px; font-weight: 700;"
            )

    def _render_chart(
        self,
        series: list[Weight],
        goals: Goals,
        *,
        has_any_data: bool,
    ) -> None:
        self.chart_summary_label.setText(format_weight_summary(series))

        if not series:
            self.single_point_hint.setVisible(False)
            is_filtered = self._range_mode != "all"
            self.chart_stack.setCurrentIndex(2 if (has_any_data and is_filtered) else 1)
            return

        self.chart_stack.setCurrentIndex(0)
        self.single_point_hint.setVisible(len(series) == 1)

        ax = self.chart_canvas.reset_axes()
        days = [w.day for w in series]
        kgs = [w.kg for w in series]
        x_vals = [mdates.date2num(d) for d in days]
        target = goals.target_kg

        all_y = list(kgs)
        if target is not None:
            all_y.append(target)
        y_min, y_max = min(all_y), max(all_y)
        y_span = max(1.2, y_max - y_min)
        pad = max(0.6, y_span * 0.25)
        bottom_limit = max(0.0, y_min - pad)
        top_limit = y_max + pad
        ax.set_ylim(bottom_limit, top_limit)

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
                xytext=(0, 11),
                textcoords="offset points",
                ha="center",
                fontsize=9.5,
                fontweight="bold",
                color=COLORS["primary_hover"],
            )
            x_lo, x_hi = x_vals[0] - 1.5, x_vals[0] + 1.5
            ax.set_xlim(x_lo, x_hi)
            format_date_axis(ax, days[0], days[0], max_ticks=3)
        else:
            ax.plot(
                x_vals,
                kgs,
                color=COLORS["primary"],
                linewidth=2.4,
                marker="o",
                markersize=6.5,
                markerfacecolor=COLORS["primary"],
                markeredgecolor="#FFFFFF",
                markeredgewidth=1.6,
                zorder=4,
            )
            ax.fill_between(
                x_vals,
                kgs,
                bottom_limit,
                color=COLORS["primary"],
                alpha=0.10,
                zorder=2,
            )
            if len(series) <= 12:
                for x_v, y_v in zip(x_vals, kgs):
                    ax.annotate(
                        f"{y_v:.1f}",
                        xy=(x_v, y_v),
                        xytext=(0, 8),
                        textcoords="offset points",
                        ha="center",
                        fontsize=8.5,
                        color=COLORS["text_primary"],
                    )
            span_days = max(1, (days[-1] - days[0]).days)
            x_pad = max(0.4, span_days * 0.08)
            x_lo, x_hi = x_vals[0] - x_pad, x_vals[-1] + x_pad
            ax.set_xlim(x_lo, x_hi)
            format_date_axis(ax, days[0], days[-1], max_ticks=7)

        # 目标体重水平虚线
        if target is not None:
            ax.axhline(
                target,
                color=COLORS["warning"],
                linestyle="--",
                linewidth=1.3,
                alpha=0.85,
                zorder=3,
            )
            ax.text(
                x_hi - (x_hi - x_lo) * 0.015,
                target,
                f" 目标 {target:.1f} kg ",
                va="bottom",
                ha="right",
                fontsize=8.5,
                color=COLORS["warning_text"],
                bbox={"facecolor": "#FFFFFF", "edgecolor": "none", "alpha": 0.85, "pad": 1.2},
                zorder=5,
            )

        ax.set_ylabel("kg", fontsize=9.5, labelpad=6)
        self.chart_canvas.figure.subplots_adjust(left=0.075, right=0.975, top=0.90, bottom=0.15)
        self.chart_canvas.draw_idle()

    def _render_table(
        self,
        items: list[Weight],
        total: int,
        prev_kg_by_day: dict[date, float],
        *,
        has_any_data: bool,
    ) -> None:
        self.table.setRowCount(len(items))
        for row_idx, item in enumerate(items):
            day_item = QTableWidgetItem(item.day.isoformat())
            day_item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

            kg_item = QTableWidgetItem(f"{item.kg:.1f}")
            kg_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            prev_kg = prev_kg_by_day.get(item.day)
            if prev_kg is None:
                diff_text = "首次"
                diff_color = COLORS["text_muted"]
            else:
                delta = item.kg - prev_kg
                if abs(delta) < 1e-9:
                    diff_text = "持平"
                    diff_color = COLORS["text_muted"]
                else:
                    diff_text = f"{delta:+.1f} kg"
                    _, diff_color = _weight_delta_tone(
                        delta, self._current_goals, start_kg=prev_kg
                    )
            diff_item = QTableWidgetItem(diff_text)
            diff_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            diff_item.setForeground(QColor(diff_color))

            self.table.setItem(row_idx, 0, day_item)
            self.table.setItem(row_idx, 1, kg_item)
            self.table.setItem(row_idx, 2, diff_item)

            action_wrap = QWidget()
            action_wrap.setStyleSheet("background: transparent;")
            action_layout = QHBoxLayout(action_wrap)
            action_layout.setContentsMargins(4, 2, 4, 2)
            action_layout.setSpacing(4)
            action_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

            btn_edit = make_button("编辑", "ghost")
            btn_edit.setFixedHeight(28)
            btn_edit.clicked.connect(
                lambda _c=False, target=item: self._open_edit_dialog(target)
            )
            btn_del = make_button("删除", "danger_ghost")
            btn_del.setFixedHeight(28)
            btn_del.clicked.connect(
                lambda _c=False, target=item: self._confirm_delete(target)
            )
            action_layout.addWidget(btn_edit)
            action_layout.addWidget(btn_del)
            self.table.setCellWidget(row_idx, 3, action_wrap)

        if items:
            self.table.setVisible(True)
            self.table_empty_hint.setVisible(False)
            header_h = max(38, self.table.horizontalHeader().sizeHint().height())
            visible_rows = min(len(items), 12)
            self.table.setFixedHeight(header_h + visible_rows * 44 + 4)
        else:
            self.table.setVisible(False)
            self.table_empty_hint.setVisible(True)
            if has_any_data and self._range_mode != "all":
                self.table_empty_hint.setText("当前时间范围内没有记录。")
            else:
                self.table_empty_hint.setText("还没有任何体重记录。")

        total_pages = max(1, (total + self._page_size - 1) // self._page_size)
        self.page_info_label.setText(f"第 {self._current_page} / {total_pages} 页（共 {total} 条）")
        self.btn_prev.setEnabled(self._current_page > 1)
        self.btn_next.setEnabled(self._current_page < total_pages)
