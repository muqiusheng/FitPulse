"""运动记录管理页：支持日期与类型组合筛选、分页浏览及增删改弹窗交互。"""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import date, timedelta
from typing import TYPE_CHECKING

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from fitpulse.models import (
    INVALID_INPUT,
    KIND_LABELS,
    NOT_FOUND,
    FitPulseError,
    Kind,
    Page,
    Workout,
    WorkoutInput,
)
from fitpulse.services.workouts import WorkoutService
from fitpulse.ui.theme import COLORS

from ..widgets import CardFrame, EmptyStateCard, PageHeader, StatusBadge, make_button
from .base import BasePage

if TYPE_CHECKING:
    from fitpulse.storage import Database


KIND_TONES: dict[Kind, str] = {
    "run": "success",
    "walk": "info",
    "cycle": "warning",
    "swim": "info",
    "gym": "neutral",
}

PAGE_SIZE_OPTIONS: tuple[int, ...] = (1, 5, 10, 20, 50)


def _date_to_qdate(value: date) -> QDate:
    return QDate(value.year, value.month, value.day)


def _qdate_to_date(value: QDate) -> date:
    return date(value.year(), value.month(), value.day())


def _format_km(km: float | None) -> str:
    if km is None:
        return "—"
    return f"{km:.2f}"


def _set_widget_error(widget: QWidget, has_error: bool) -> None:
    """动态切换输入控件的错误高亮状态并即时刷新样式。"""
    widget.setProperty("error", has_error)
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


class WorkoutDialog(QDialog):
    """新增 / 编辑运动记录模态弹窗。"""

    def __init__(
        self,
        *,
        on_submit: Callable[[WorkoutInput], Workout],
        today: date,
        workout: Workout | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._on_submit = on_submit
        self._today = today
        self._editing = workout
        self.saved_workout: Workout | None = None

        is_edit = workout is not None
        self.setWindowTitle("编辑运动记录" if is_edit else "新增运动记录")
        self.setModal(True)
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 22)
        root.setSpacing(16)

        # 弹窗标题区
        title = QLabel("编辑运动记录" if is_edit else "新增运动记录")
        title.setObjectName("SectionTitle")
        subtitle = QLabel(
            "修改后将保留原记录编号，并自动同步至首页与统计分析。"
            if is_edit
            else "填写本次运动的日期、类型、时长与热量，距离可留空。"
        )
        subtitle.setObjectName("PageSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        # 内联错误提示框（校验失败时显示，保留用户输入）
        self.error_banner = QLabel()
        self.error_banner.setWordWrap(True)
        self.error_banner.setVisible(False)
        self.error_banner.setStyleSheet(
            f"background-color: {COLORS['danger_bg']};"
            f"color: {COLORS['danger_text']};"
            f"border: 1px solid #FECACA;"
            f"border-radius: 8px;"
            f"padding: 8px 12px;"
            f"font-size: 12px;"
            f"font-weight: 600;"
        )
        root.addWidget(self.error_banner)

        # 表单区域
        form_card = CardFrame(padding=(18, 16, 18, 16), spacing=10)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(12)

        # 1. 运动日期（默认今天，允许手动选未来日期以演示后端校验）
        self.date_edit = QDateEdit()
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDate(_date_to_qdate(workout.day if workout else today))
        form.addRow("运动日期", self.date_edit)

        # 2. 运动类型
        self.kind_combo = QComboBox()
        for kind_key, label in KIND_LABELS.items():
            self.kind_combo.addItem(label, kind_key)
        if workout is not None:
            idx = self.kind_combo.findData(workout.kind)
            if idx >= 0:
                self.kind_combo.setCurrentIndex(idx)
        form.addRow("运动类型", self.kind_combo)

        # 3. 持续时间（允许输入 0 以演示保存校验失败）
        self.minutes_spin = QSpinBox()
        self.minutes_spin.setRange(0, 1440)
        self.minutes_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.minutes_spin.setValue(workout.minutes if workout else 30)
        minutes_row = self._with_unit(self.minutes_spin, "分钟")
        form.addRow("持续时间", minutes_row)

        # 4. 运动距离（选填，留空为 None）
        self.km_edit = QLineEdit()
        self.km_edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.km_edit.setPlaceholderText("选填，留空表示未记录")
        if workout is not None and workout.km is not None:
            self.km_edit.setText(f"{workout.km:g}")
        km_row = self._with_unit(self.km_edit, "km")
        form.addRow("运动距离", km_row)

        # 5. 消耗热量
        self.kcal_spin = QSpinBox()
        self.kcal_spin.setRange(0, 20000)
        self.kcal_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.kcal_spin.setValue(workout.kcal if workout else 200)
        kcal_row = self._with_unit(self.kcal_spin, "kcal")
        form.addRow("消耗热量", kcal_row)

        form_card.content_layout.addLayout(form)
        root.addWidget(form_card)

        # 底部操作按钮
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)
        self.btn_cancel = make_button("取消", "secondary")
        self.btn_save = make_button("保存修改" if is_edit else "保存记录", "primary")
        self.btn_save.setDefault(True)
        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_save)
        root.addLayout(btn_row)

        self._field_widgets: dict[str, QWidget] = {
            "day": self.date_edit,
            "kind": self.kind_combo,
            "minutes": self.minutes_spin,
            "km": self.km_edit,
            "kcal": self.kcal_spin,
        }

        # 清晰的 Tab 键顺序
        QWidget.setTabOrder(self.date_edit, self.kind_combo)
        QWidget.setTabOrder(self.kind_combo, self.minutes_spin)
        QWidget.setTabOrder(self.minutes_spin, self.km_edit)
        QWidget.setTabOrder(self.km_edit, self.kcal_spin)
        QWidget.setTabOrder(self.kcal_spin, self.btn_cancel)
        QWidget.setTabOrder(self.btn_cancel, self.btn_save)

        # 绑定信号
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_save.clicked.connect(self._handle_save)
        self.date_edit.dateChanged.connect(lambda: _set_widget_error(self.date_edit, False))
        self.kind_combo.currentIndexChanged.connect(
            lambda: _set_widget_error(self.kind_combo, False)
        )
        self.minutes_spin.valueChanged.connect(
            lambda: _set_widget_error(self.minutes_spin, False)
        )
        self.km_edit.textChanged.connect(lambda: _set_widget_error(self.km_edit, False))
        self.kcal_spin.valueChanged.connect(lambda: _set_widget_error(self.kcal_spin, False))

    @staticmethod
    def _with_unit(field: QWidget, unit_text: str) -> QWidget:
        wrapper = QWidget()
        layout = QHBoxLayout(wrapper)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        unit_label = QLabel(unit_text)
        unit_label.setObjectName("MetricUnit")
        unit_label.setMinimumWidth(34)
        layout.addWidget(field, 1)
        layout.addWidget(unit_label)
        return wrapper

    def _clear_errors(self) -> None:
        self.error_banner.setVisible(False)
        for widget in self._field_widgets.values():
            _set_widget_error(widget, False)

    def _show_error(self, message: str, field: str | None = None) -> None:
        self._clear_errors()
        self.error_banner.setText(message)
        self.error_banner.setVisible(True)
        target = self._field_widgets.get(field) if field else None
        if target is not None:
            _set_widget_error(target, True)
            target.setFocus()
            if isinstance(target, QLineEdit):
                target.selectAll()
            elif isinstance(target, QSpinBox):
                target.selectAll()

    def _parse_input(self) -> WorkoutInput:
        km_text = self.km_edit.text().strip()
        km_value: float | None = None
        if km_text:
            try:
                km_value = float(km_text)
            except ValueError as exc:
                raise FitPulseError(
                    INVALID_INPUT, "运动距离请填写不小于 0 的有效数字", "km"
                ) from exc
            if not math.isfinite(km_value) or km_value < 0:
                raise FitPulseError(INVALID_INPUT, "运动距离请填写不小于 0 的有效数字", "km")

        kind_data = self.kind_combo.currentData()
        return WorkoutInput(
            day=_qdate_to_date(self.date_edit.date()),
            kind=kind_data,
            minutes=self.minutes_spin.value(),
            km=km_value,
            kcal=self.kcal_spin.value(),
        )

    def _handle_save(self) -> None:
        if not self.btn_save.isEnabled():
            return
        self._clear_errors()
        original_text = self.btn_save.text()
        self.btn_save.setEnabled(False)
        self.btn_save.setText("保存中...")
        try:
            payload = self._parse_input()
            self.saved_workout = self._on_submit(payload)
        except FitPulseError as err:
            self._show_error(err.message, err.field)
            self.btn_save.setText(original_text)
            self.btn_save.setEnabled(True)
            return
        except Exception:
            self._show_error("保存失败，请检查输入或稍后重试。")
            self.btn_save.setText(original_text)
            self.btn_save.setEnabled(True)
            return
        self.accept()


class WorkoutsPage(BasePage):
    """运动记录管理页面（FitPulse 样板页）。"""

    def __init__(
        self,
        db: Database | None = None,
        parent: QWidget | None = None,
        *,
        today_fn: Callable[[], date] = date.today,
    ) -> None:
        super().__init__(db=db, parent=parent)
        self._today_fn = today_fn
        self._service: WorkoutService | None = (
            WorkoutService(db, today_fn=today_fn) if db is not None else None
        )

        # 分页与当前生效筛选状态（默认今天、全部类型，符合 PRODUCT.md）
        today = self._today_fn()
        self._page = 1
        self._size = 20
        self._total = 0
        self._active_use_date = True
        self._active_start: date | None = today
        self._active_end: date | None = today
        self._active_kind: Kind | None = None
        self._current_items: list[Workout] = []

        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        # 1. 页面顶部标题栏
        header = PageHeader(
            title="运动记录",
            subtitle="记录跑步、步行、骑行、游泳与健身明细，支持按日期区间与类型组合筛选",
        )
        self.btn_add = make_button("+ 新增运动", "primary")
        self.btn_add.setEnabled(self._service is not None)
        self.btn_add.clicked.connect(self.open_add_dialog)
        header.add_action(self.btn_add)
        self.body_layout.addWidget(header)

        # 2. 筛选卡片
        self.filter_card = CardFrame(padding=(18, 14, 18, 14), spacing=10)
        filter_row = QHBoxLayout()
        filter_row.setSpacing(10)

        self.chk_date_filter = QCheckBox("日期筛选")
        self.chk_date_filter.setChecked(True)
        self.chk_date_filter.toggled.connect(self._on_date_filter_toggled)

        today_qdate = _date_to_qdate(self._today_fn())
        self.start_date_edit = QDateEdit(today_qdate)
        self.start_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.start_date_edit.setCalendarPopup(True)
        self.start_date_edit.setMinimumWidth(124)

        lbl_to = QLabel("至")
        lbl_to.setObjectName("MetricUnit")

        self.end_date_edit = QDateEdit(today_qdate)
        self.end_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.end_date_edit.setCalendarPopup(True)
        self.end_date_edit.setMinimumWidth(124)

        lbl_kind = QLabel("类型")
        lbl_kind.setObjectName("MetricUnit")

        self.kind_filter_combo = QComboBox()
        self.kind_filter_combo.setMinimumWidth(116)
        self.kind_filter_combo.addItem("全部类型", None)
        for kind_key, label in KIND_LABELS.items():
            self.kind_filter_combo.addItem(label, kind_key)

        self.btn_search = make_button("查询", "primary")
        self.btn_reset = make_button("重置筛选", "secondary")
        self.btn_search.clicked.connect(self.apply_filters)
        self.btn_reset.clicked.connect(self.reset_filters)

        filter_row.addWidget(self.chk_date_filter)
        filter_row.addWidget(self.start_date_edit)
        filter_row.addWidget(lbl_to)
        filter_row.addWidget(self.end_date_edit)
        filter_row.addSpacing(6)
        filter_row.addWidget(lbl_kind)
        filter_row.addWidget(self.kind_filter_combo)
        filter_row.addStretch(1)
        filter_row.addWidget(self.btn_search)
        filter_row.addWidget(self.btn_reset)
        self.filter_card.content_layout.addLayout(filter_row)

        # 快捷日期切换行
        quick_row = QHBoxLayout()
        quick_row.setSpacing(8)
        quick_hint = QLabel("快捷范围：")
        quick_hint.setObjectName("MetricHint")
        quick_row.addWidget(quick_hint)

        self.btn_quick_today = self._make_chip_button("今天", self._filter_today)
        self.btn_quick_7d = self._make_chip_button("最近 7 天", self._filter_recent_7d)
        self.btn_quick_30d = self._make_chip_button("最近 30 天", self._filter_recent_30d)
        self.btn_quick_all = self._make_chip_button("全部日期", self._filter_all_dates)
        for chip in (
            self.btn_quick_today,
            self.btn_quick_7d,
            self.btn_quick_30d,
            self.btn_quick_all,
        ):
            quick_row.addWidget(chip)
        quick_row.addStretch(1)
        self.filter_card.content_layout.addLayout(quick_row)

        # 筛选错误内联提示（例如开始日期晚于结束日期）
        self.filter_error_label = QLabel()
        self.filter_error_label.setWordWrap(True)
        self.filter_error_label.setVisible(False)
        self.filter_error_label.setStyleSheet(
            f"background-color: {COLORS['danger_bg']};"
            f"color: {COLORS['danger_text']};"
            f"border: 1px solid #FECACA;"
            f"border-radius: 8px;"
            f"padding: 7px 12px;"
            f"font-size: 12px;"
            f"font-weight: 600;"
        )
        self.filter_card.content_layout.addWidget(self.filter_error_label)
        self.body_layout.addWidget(self.filter_card)

        self.start_date_edit.dateChanged.connect(self._clear_filter_error)
        self.end_date_edit.dateChanged.connect(self._clear_filter_error)

        # 3. 轻通知横幅（例如记录移出当前筛选范围时告知新日期）
        self.notice_frame = QFrame()
        self.notice_frame.setVisible(False)
        self.notice_frame.setStyleSheet(
            f"QFrame {{"
            f"background-color: {COLORS['info_bg']};"
            f"border: 1px solid #BAE6FD;"
            f"border-radius: 10px;"
            f"}}"
        )
        notice_layout = QHBoxLayout(self.notice_frame)
        notice_layout.setContentsMargins(14, 10, 14, 10)
        notice_layout.setSpacing(10)
        self.notice_label = QLabel()
        self.notice_label.setWordWrap(True)
        self.notice_label.setStyleSheet(
            f"color: {COLORS['info_text']}; font-size: 13px; font-weight: 500;"
        )
        self.btn_notice_show_all = make_button("查看全部记录", "secondary")
        self.btn_notice_show_all.setStyleSheet("padding: 4px 10px; font-size: 12px;")
        self.btn_notice_show_all.clicked.connect(self.reset_filters)
        self.btn_notice_close = make_button("知道了", "secondary")
        self.btn_notice_close.setStyleSheet("padding: 4px 10px; font-size: 12px;")
        self.btn_notice_close.clicked.connect(lambda: self.notice_frame.setVisible(False))
        notice_layout.addWidget(self.notice_label, 1)
        notice_layout.addWidget(self.btn_notice_show_all)
        notice_layout.addWidget(self.btn_notice_close)
        self.body_layout.addWidget(self.notice_frame)

        # 4. 顶部轻摘要条
        summary_row = QHBoxLayout()
        summary_row.setSpacing(10)
        self.summary_label = QLabel("共 0 条记录 · 当前显示第 1 / 1 页")
        self.summary_label.setObjectName("PageSubtitle")
        self.summary_label.setStyleSheet(
            f"color: {COLORS['text_secondary']}; font-size: 13px; font-weight: 600;"
        )
        self.badge_page_minutes = StatusBadge("本页时长 0 分钟", "info")
        self.badge_page_kcal = StatusBadge("本页消耗 0 kcal", "success")

        summary_row.addWidget(self.summary_label)
        summary_row.addStretch(1)
        summary_row.addWidget(self.badge_page_minutes)
        summary_row.addWidget(self.badge_page_kcal)
        self.body_layout.addLayout(summary_row)

        # 5. 数据展示堆叠区（0=空库引导, 1=筛选无结果, 2=表格+分页）
        self.content_stack = QStackedWidget()

        self.empty_db_card = EmptyStateCard(
            title="还没有运动记录",
            description="点击下方按钮记录你的第一条运动数据，支持跑步、步行、骑行、游泳与健身。",
            action_text="+ 新增第一条运动",
            on_action=self.open_add_dialog,
            badge_text="首次录入引导",
        )
        self.empty_filter_card = EmptyStateCard(
            title="当前筛选条件下暂无记录",
            description="可以调整起止日期或运动类型，也可以一键重置筛选查看全部历史记录。",
            action_text="重置筛选",
            on_action=self.reset_filters,
            badge_text="查无结果",
        )

        self.table_card = CardFrame(padding=(14, 14, 14, 14), spacing=12)
        self._build_table_area()

        self.content_stack.addWidget(self.empty_db_card)
        self.content_stack.addWidget(self.empty_filter_card)
        self.content_stack.addWidget(self.table_card)
        self.body_layout.addWidget(self.content_stack, 1)

        # Tab 键顺序（筛选区自然过渡）
        QWidget.setTabOrder(self.chk_date_filter, self.start_date_edit)
        QWidget.setTabOrder(self.start_date_edit, self.end_date_edit)
        QWidget.setTabOrder(self.end_date_edit, self.kind_filter_combo)
        QWidget.setTabOrder(self.kind_filter_combo, self.btn_search)
        QWidget.setTabOrder(self.btn_search, self.btn_reset)

    def _build_table_area(self) -> None:
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            [
                "日期",
                "运动类型",
                "持续时间 (分钟)",
                "运动距离 (km)",
                "消耗热量 (kcal)",
                "操作",
            ]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.setMinimumHeight(320)
        self.table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.table.cellDoubleClicked.connect(self._on_row_double_clicked)

        header = self.table.horizontalHeader()
        header.setHighlightSections(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(5, 148)

        # 数字列表头同步右对齐，与数据列视觉一致
        for col in (2, 3, 4):
            item = self.table.horizontalHeaderItem(col)
            if item is not None:
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )

        self.table_card.content_layout.addWidget(self.table, 1)

        # 底部简洁分页栏
        pager_row = QHBoxLayout()
        pager_row.setSpacing(10)

        lbl_size = QLabel("每页显示")
        lbl_size.setObjectName("MetricHint")
        self.page_size_combo = QComboBox()
        self.page_size_combo.setMinimumWidth(78)
        for opt in PAGE_SIZE_OPTIONS:
            self.page_size_combo.addItem(f"{opt} 条", opt)
        default_idx = self.page_size_combo.findData(self._size)
        if default_idx >= 0:
            self.page_size_combo.setCurrentIndex(default_idx)
        self.page_size_combo.currentIndexChanged.connect(self._on_page_size_changed)

        self.btn_prev_page = make_button("上一页", "secondary")
        self.btn_prev_page.setStyleSheet("padding: 6px 12px; font-size: 12px;")
        self.btn_prev_page.clicked.connect(self._go_prev_page)

        self.page_info_label = QLabel("第 1 / 1 页")
        self.page_info_label.setObjectName("MetricUnit")
        self.page_info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_info_label.setMinimumWidth(84)

        self.btn_next_page = make_button("下一页", "secondary")
        self.btn_next_page.setStyleSheet("padding: 6px 12px; font-size: 12px;")
        self.btn_next_page.clicked.connect(self._go_next_page)

        pager_row.addWidget(lbl_size)
        pager_row.addWidget(self.page_size_combo)
        pager_row.addStretch(1)
        pager_row.addWidget(self.btn_prev_page)
        pager_row.addWidget(self.page_info_label)
        pager_row.addWidget(self.btn_next_page)
        self.table_card.content_layout.addLayout(pager_row)

    @staticmethod
    def _make_chip_button(text: str, handler: Callable[[], None]) -> QPushButton:
        btn = make_button(text, "secondary")
        btn.setStyleSheet("padding: 4px 10px; font-size: 12px; border-radius: 7px;")
        btn.clicked.connect(handler)
        return btn

    def _on_date_filter_toggled(self, checked: bool) -> None:
        self.start_date_edit.setEnabled(checked)
        self.end_date_edit.setEnabled(checked)
        self._clear_filter_error()

    def _clear_filter_error(self) -> None:
        self.filter_error_label.setVisible(False)
        _set_widget_error(self.start_date_edit, False)
        _set_widget_error(self.end_date_edit, False)

    def _show_filter_error(self, message: str, field: str | None = None) -> None:
        self.filter_error_label.setText(message)
        self.filter_error_label.setVisible(True)
        if field in ("start", "end"):
            _set_widget_error(self.start_date_edit, True)
            _set_widget_error(self.end_date_edit, True)
            if field == "end":
                self.end_date_edit.setFocus()
            else:
                self.start_date_edit.setFocus()

    def _filter_today(self) -> None:
        today = self._today_fn()
        self.chk_date_filter.setChecked(True)
        self.start_date_edit.setDate(_date_to_qdate(today))
        self.end_date_edit.setDate(_date_to_qdate(today))
        self.apply_filters()

    def _filter_recent_7d(self) -> None:
        today = self._today_fn()
        self.chk_date_filter.setChecked(True)
        self.start_date_edit.setDate(_date_to_qdate(today - timedelta(days=6)))
        self.end_date_edit.setDate(_date_to_qdate(today))
        self.apply_filters()

    def _filter_recent_30d(self) -> None:
        today = self._today_fn()
        self.chk_date_filter.setChecked(True)
        self.start_date_edit.setDate(_date_to_qdate(today - timedelta(days=29)))
        self.end_date_edit.setDate(_date_to_qdate(today))
        self.apply_filters()

    def _filter_all_dates(self) -> None:
        self.chk_date_filter.setChecked(False)
        self.apply_filters()

    def apply_filters(self) -> None:
        """读取筛选控件状态，校验通过后从第 1 页重新查询。"""
        self._clear_filter_error()
        self.notice_frame.setVisible(False)

        use_date = self.chk_date_filter.isChecked()
        start: date | None = _qdate_to_date(self.start_date_edit.date()) if use_date else None
        end: date | None = _qdate_to_date(self.end_date_edit.date()) if use_date else None
        kind: Kind | None = self.kind_filter_combo.currentData()

        if start is not None and end is not None and start > end:
            self._show_filter_error("开始日期不能晚于结束日期，请重新选择日期区间。", "start")
            return

        self._active_use_date = use_date
        self._active_start = start
        self._active_end = end
        self._active_kind = kind
        self._page = 1
        self.refresh_data()

    def reset_filters(self) -> None:
        """清空所有日期与类型筛选条件，显示全部运动记录。"""
        self._clear_filter_error()
        self.notice_frame.setVisible(False)
        self.chk_date_filter.setChecked(False)
        self.kind_filter_combo.setCurrentIndex(0)

        self._active_use_date = False
        self._active_start = None
        self._active_end = None
        self._active_kind = None
        self._page = 1
        self.refresh_data()

    def _on_page_size_changed(self) -> None:
        new_size = self.page_size_combo.currentData()
        if isinstance(new_size, int) and new_size != self._size:
            self._size = new_size
            self._page = 1
            self.refresh_data()

    def _go_prev_page(self) -> None:
        if self._page > 1:
            self._page -= 1
            self.refresh_data()

    def _go_next_page(self) -> None:
        total_pages = max(1, math.ceil(self._total / self._size))
        if self._page < total_pages:
            self._page += 1
            self.refresh_data()

    def _matches_active_filters(self, workout: Workout) -> bool:
        if self._active_use_date:
            if self._active_start is not None and workout.day < self._active_start:
                return False
            if self._active_end is not None and workout.day > self._active_end:
                return False
        if self._active_kind is not None and workout.kind != self._active_kind:
            return False
        return True

    def _show_out_of_filter_notice(self, workout: Workout, *, action_word: str) -> None:
        kind_label = KIND_LABELS.get(workout.kind, workout.kind)
        self.notice_label.setText(
            f"已{action_word} {workout.day.isoformat()} 的「{kind_label}」记录"
            f"（{workout.minutes} 分钟 / {workout.kcal} kcal）；"
            f"该记录不在当前筛选范围内，已保留当前筛选条件。"
        )
        self.notice_frame.setVisible(True)

    def refresh_data(self) -> None:
        """查询当前筛选条件下的数据并刷新表格、空态与摘要条。"""
        if self._service is None:
            self.content_stack.setCurrentWidget(self.empty_db_card)
            self._update_summary(Page(items=[], total=0))
            return

        try:
            page_result = self._service.list_workouts(
                self._active_start if self._active_use_date else None,
                self._active_end if self._active_use_date else None,
                kind=self._active_kind,
                page=self._page,
                size=self._size,
            )
            # 若删空了最后一页，自动回退至有效末页
            if page_result.total > 0 and not page_result.items and self._page > 1:
                self._page = max(1, math.ceil(page_result.total / self._size))
                page_result = self._service.list_workouts(
                    self._active_start if self._active_use_date else None,
                    self._active_end if self._active_use_date else None,
                    kind=self._active_kind,
                    page=self._page,
                    size=self._size,
                )
            has_any_records = (
                page_result.total > 0
                or self._service.list_workouts(page=1, size=1).total > 0
            )
        except FitPulseError as err:
            self._show_filter_error(err.message, err.field)
            return

        self._total = page_result.total
        self._current_items = list(page_result.items)
        self._update_summary(page_result)

        if not has_any_records:
            self.content_stack.setCurrentWidget(self.empty_db_card)
        elif page_result.total == 0:
            self.content_stack.setCurrentWidget(self.empty_filter_card)
        else:
            self._populate_table(page_result.items)
            self.content_stack.setCurrentWidget(self.table_card)

    def _update_summary(self, page_result: Page[Workout]) -> None:
        total_pages = max(1, math.ceil(page_result.total / self._size))
        current_page = min(self._page, total_pages)
        self.summary_label.setText(
            f"共 {page_result.total} 条记录 · 当前显示第 {current_page} / {total_pages} 页"
        )
        page_minutes = sum(w.minutes for w in page_result.items)
        page_kcal = sum(w.kcal for w in page_result.items)
        self.badge_page_minutes.setText(f"本页时长 {page_minutes} 分钟")
        self.badge_page_kcal.setText(f"本页消耗 {page_kcal} kcal")

        self.page_info_label.setText(f"第 {current_page} / {total_pages} 页")
        self.btn_prev_page.setEnabled(current_page > 1 and page_result.total > 0)
        self.btn_next_page.setEnabled(current_page < total_pages and page_result.total > 0)

    def _populate_table(self, items: list[Workout]) -> None:
        self.table.setRowCount(len(items))
        for row_idx, workout in enumerate(items):
            # 列 0: 日期
            day_item = QTableWidgetItem(workout.day.isoformat())
            day_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row_idx, 0, day_item)

            # 列 1: 运动类型（文字 + 语义色徽章）
            kind_widget = QWidget()
            kind_layout = QHBoxLayout(kind_widget)
            kind_layout.setContentsMargins(6, 4, 6, 4)
            kind_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            kind_badge = StatusBadge(
                KIND_LABELS.get(workout.kind, workout.kind),
                KIND_TONES.get(workout.kind, "neutral"),
            )
            kind_layout.addWidget(kind_badge)
            self.table.setCellWidget(row_idx, 1, kind_widget)

            # 列 2: 持续时间(分钟) - 右对齐
            min_item = QTableWidgetItem(str(workout.minutes))
            min_item.setTextAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            self.table.setItem(row_idx, 2, min_item)

            # 列 3: 运动距离(km) - 右对齐，空值为 "—"
            km_item = QTableWidgetItem(_format_km(workout.km))
            km_item.setTextAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            self.table.setItem(row_idx, 3, km_item)

            # 列 4: 消耗热量(kcal) - 右对齐
            kcal_item = QTableWidgetItem(str(workout.kcal))
            kcal_item.setTextAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            self.table.setItem(row_idx, 4, kcal_item)

            # 列 5: 操作按钮组
            action_widget = QWidget()
            action_layout = QHBoxLayout(action_widget)
            action_layout.setContentsMargins(6, 4, 6, 4)
            action_layout.setSpacing(6)
            action_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

            btn_edit = make_button("编辑", "secondary")
            btn_edit.setStyleSheet("padding: 4px 10px; font-size: 12px;")
            btn_edit.clicked.connect(
                lambda _checked=False, w=workout: self.open_edit_dialog(w)
            )

            btn_delete = make_button("删除", "danger")
            btn_delete.setStyleSheet("padding: 4px 10px; font-size: 12px;")
            btn_delete.clicked.connect(
                lambda _checked=False, w=workout: self.confirm_delete_workout(w)
            )

            action_layout.addWidget(btn_edit)
            action_layout.addWidget(btn_delete)
            self.table.setCellWidget(row_idx, 5, action_widget)

    def _on_row_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._current_items):
            self.open_edit_dialog(self._current_items[row])

    def open_add_dialog(self) -> None:
        """打开新增运动弹窗，保存后保留筛选条件并联动刷新。"""
        if self._service is None:
            return
        dialog = WorkoutDialog(
            on_submit=self._service.add_workout,
            today=self._today_fn(),
            parent=self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.saved_workout is not None:
            saved = dialog.saved_workout
            if self._matches_active_filters(saved):
                self.notice_frame.setVisible(False)
            else:
                self._show_out_of_filter_notice(saved, action_word="新增")
            self.refresh_data()
            self.data_changed.emit()

    def open_edit_dialog(self, workout: Workout) -> None:
        """打开编辑运动弹窗，保存后保留筛选条件并联动刷新。"""
        if self._service is None:
            return

        def _submit(payload: WorkoutInput) -> Workout:
            assert self._service is not None
            try:
                return self._service.update_workout(workout.id, payload)
            except FitPulseError as err:
                if err.code == NOT_FOUND:
                    self.refresh_data()
                raise

        dialog = WorkoutDialog(
            on_submit=_submit,
            today=self._today_fn(),
            workout=workout,
            parent=self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.saved_workout is not None:
            saved = dialog.saved_workout
            if self._matches_active_filters(saved):
                self.notice_frame.setVisible(False)
            else:
                self._show_out_of_filter_notice(saved, action_word="更新")
            self.refresh_data()
            self.data_changed.emit()

    def confirm_delete_workout(self, workout: Workout) -> None:
        """删除前展示日期与运动摘要，确认后删除并刷新。"""
        if self._service is None:
            return
        kind_label = KIND_LABELS.get(workout.kind, workout.kind)
        km_display = f"{_format_km(workout.km)} km" if workout.km is not None else "未填写"
        summary_text = (
            "确定要删除这条运动记录吗？删除后将无法恢复。\n\n"
            f"日期：{workout.day.isoformat()}\n"
            f"运动类型：{kind_label}\n"
            f"持续时间：{workout.minutes} 分钟\n"
            f"运动距离：{km_display}\n"
            f"消耗热量：{workout.kcal} kcal"
        )
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("确认删除运动记录")
        box.setText(summary_text)
        btn_confirm = box.addButton("确认删除", QMessageBox.ButtonRole.DestructiveRole)
        btn_cancel = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(btn_cancel)
        box.exec()

        if box.clickedButton() is not btn_confirm:
            return

        try:
            self._service.delete_workout(workout.id)
        except FitPulseError as err:
            if err.code == NOT_FOUND:
                QMessageBox.information(self, "记录已变更", "该运动记录已不存在，已为您刷新列表。")
                self.refresh_data()
                return
            QMessageBox.warning(self, "删除失败", err.message)
            return

        self.notice_frame.setVisible(False)
        self.refresh_data()
        self.data_changed.emit()
