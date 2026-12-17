"""饮食记录管理页：四餐总览、筛选分页列表与新增/编辑/删除交互。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import TYPE_CHECKING

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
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
    NOT_FOUND,
    SLOT_LABELS,
    FitPulseError,
    Meal,
    MealInput,
    Slot,
)
from fitpulse.services.meals import MealService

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

SLOT_ORDER: tuple[Slot, ...] = ("breakfast", "lunch", "dinner", "snack")
SLOT_TONES: dict[Slot, str] = {
    "breakfast": "warning",
    "lunch": "success",
    "dinner": "info",
    "snack": "neutral",
}
COMMON_UNITS: tuple[str, ...] = ("份", "克", "毫升", "碗", "片", "个", "杯", "根", "盘")
PAGE_SIZES: tuple[int, ...] = (10, 20, 50)


def _to_qdate(value: date) -> QDate:
    return QDate(value.year, value.month, value.day)


def _from_qdate(value: QDate) -> date:
    return date(value.year(), value.month(), value.day())


def _format_quantity(value: float) -> str:
    return f"{value:g}"


def _set_widget_error(widget: QWidget, has_error: bool) -> None:
    widget.setProperty("error", has_error)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class SlotSummaryCard(CardFrame):
    """单个餐次（早/午/晚/加餐）当日热量小计卡片，支持点击快捷筛选。"""

    slot_clicked = Signal(str)

    def __init__(self, slot: Slot, parent: QWidget | None = None) -> None:
        super().__init__(
            parent,
            padding=(14, 12, 14, 12),
            spacing=6,
            interactive=True,
        )
        self.slot: Slot = slot
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        top_row = QHBoxLayout()
        top_row.setSpacing(6)
        self.badge = StatusBadge(SLOT_LABELS[slot], SLOT_TONES[slot])
        top_row.addWidget(self.badge)
        top_row.addStretch(1)

        self.count_label = QLabel("0 项")
        self.count_label.setObjectName("MetricHint")
        top_row.addWidget(self.count_label)
        self.content_layout.addLayout(top_row)

        val_row = QHBoxLayout()
        val_row.setSpacing(4)
        self.kcal_label = QLabel("未记录")
        self.kcal_label.setStyleSheet(
            f"color: {COLORS['text_muted']}; font-size: 18px; font-weight: 700;"
        )
        self.kcal_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.unit_label = QLabel("kcal")
        self.unit_label.setObjectName("MetricUnit")
        self.unit_label.setVisible(False)
        val_row.addStretch(1)
        val_row.addWidget(self.kcal_label)
        val_row.addWidget(self.unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        self.content_layout.addLayout(val_row)

        self.active_indicator = QLabel("点击仅看该餐")
        self.active_indicator.setObjectName("MetricHint")
        self.content_layout.addWidget(self.active_indicator)

    def set_summary(self, *, kcal: int | None, count: int, active: bool) -> None:
        self.count_label.setText(f"{count} 项")
        if kcal is None:
            self.kcal_label.setText("未记录")
            self.kcal_label.setStyleSheet(
                f"color: {COLORS['text_muted']}; font-size: 16px; font-weight: 600;"
            )
            self.unit_label.setVisible(False)
        else:
            self.kcal_label.setText(str(kcal))
            self.kcal_label.setStyleSheet(
                f"color: {COLORS['text_primary']}; font-size: 20px; font-weight: 700;"
            )
            self.unit_label.setVisible(True)

        if active:
            self.active_indicator.setText("当前筛选 · 再次点击取消")
            self.setStyleSheet(
                f"QFrame[card='true'] {{ background-color: {COLORS['primary_soft']}; "
                f"border: 1.5px solid {COLORS['primary']}; border-radius: 14px; }}"
            )
        else:
            self.active_indicator.setText("点击筛选该餐")
            self.setStyleSheet("")

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.slot_clicked.emit(self.slot)
        super().mouseReleaseEvent(event)


class MealDialog(QDialog):
    """新增或编辑饮食记录的表单弹窗。"""

    def __init__(
        self,
        *,
        on_submit: Callable[[MealInput], Meal],
        default_day: date,
        meal: Meal | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._on_submit = on_submit
        self._editing_meal = meal
        self.saved_meal: Meal | None = None
        self.needs_refresh: bool = False
        self._submitting = False

        is_edit = meal is not None
        self.setWindowTitle("编辑饮食记录" if is_edit else "新增饮食记录")
        self.setModal(True)
        self.setMinimumWidth(460)
        self.setStyleSheet(f"QDialog {{ background-color: {COLORS['bg_surface']}; }}")

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)

        title_lbl = QLabel("编辑饮食记录" if is_edit else "新增饮食记录")
        title_lbl.setObjectName("SectionTitle")
        desc_lbl = QLabel("填写食物名称、数量与该份总热量；白开水等零热量饮食可填写 0 kcal。")
        desc_lbl.setObjectName("PageSubtitle")
        desc_lbl.setWordWrap(True)
        root.addWidget(title_lbl)
        root.addWidget(desc_lbl)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(12)

        # 1. 日期
        self.day_edit = QDateEdit()
        self.day_edit.setCalendarPopup(True)
        self.day_edit.setDisplayFormat("yyyy-MM-dd")
        self.day_edit.setDate(_to_qdate(meal.day if meal is not None else default_day))
        form.addRow("饮食日期：", self.day_edit)

        # 2. 餐次
        self.slot_combo = QComboBox()
        for slot_key in SLOT_ORDER:
            self.slot_combo.addItem(SLOT_LABELS[slot_key], slot_key)
        if meal is not None:
            idx = self.slot_combo.findData(meal.slot)
            if idx >= 0:
                self.slot_combo.setCurrentIndex(idx)
        form.addRow("所属餐次：", self.slot_combo)

        # 3. 食物名称
        self.food_edit = QLineEdit()
        self.food_edit.setPlaceholderText("例如：全麦面包、米饭、白开水")
        if meal is not None:
            self.food_edit.setText(meal.food)
        form.addRow("食物名称：", self.food_edit)

        # 4. 食用数量
        self.quantity_spin = QDoubleSpinBox()
        self.quantity_spin.setRange(0.0, 999999.0)
        self.quantity_spin.setDecimals(2)
        self.quantity_spin.setSingleStep(0.5)
        self.quantity_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.quantity_spin.setValue(meal.quantity if meal is not None else 1.0)
        form.addRow("食用数量：", self.quantity_spin)

        # 5. 数量单位
        self.unit_combo = QComboBox()
        self.unit_combo.setEditable(True)
        for unit_opt in COMMON_UNITS:
            self.unit_combo.addItem(unit_opt)
        if self.unit_combo.lineEdit() is not None:
            self.unit_combo.lineEdit().setPlaceholderText("例如：份 / 片 / 碗 / 毫升 / 克")
        if meal is not None:
            self.unit_combo.setCurrentText(meal.unit)
        else:
            self.unit_combo.setCurrentText("份")
        form.addRow("数量单位：", self.unit_combo)

        # 6. 摄入热量（允许 0）
        kcal_row = QHBoxLayout()
        kcal_row.setSpacing(8)
        self.kcal_spin = QSpinBox()
        self.kcal_spin.setRange(0, 99999)
        self.kcal_spin.setSingleStep(10)
        self.kcal_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.kcal_spin.setValue(meal.kcal if meal is not None else 0)
        kcal_unit = QLabel("kcal")
        kcal_unit.setObjectName("MetricUnit")
        kcal_row.addWidget(self.kcal_spin, 1)
        kcal_row.addWidget(kcal_unit)
        form.addRow("摄入热量：", kcal_row)

        root.addLayout(form)

        # 行内错误提示区
        self.error_label = QLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        self.error_label.setStyleSheet(
            f"background-color: {COLORS['danger_bg']}; "
            f"color: {COLORS['danger_text']}; "
            "border: 1px solid #FECACA; "
            "border-radius: 8px; padding: 8px 12px; font-size: 12px; font-weight: 600;"
        )
        root.addWidget(self.error_label)

        # 底部操作按钮
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)
        self.btn_cancel = make_button("取消", "secondary")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_save = make_button("保存修改" if is_edit else "保存记录", "primary")
        self.btn_save.setDefault(True)
        self.btn_save.clicked.connect(self._handle_save)
        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_save)
        root.addLayout(btn_row)

        self._field_widgets: dict[str, QWidget] = {
            "day": self.day_edit,
            "slot": self.slot_combo,
            "food": self.food_edit,
            "quantity": self.quantity_spin,
            "unit": self.unit_combo,
            "kcal": self.kcal_spin,
        }

        # 输入变更时自动清除该字段的错误高亮
        self.day_edit.dateChanged.connect(lambda _d: self._clear_field_error("day"))
        self.slot_combo.currentIndexChanged.connect(lambda _i: self._clear_field_error("slot"))
        self.food_edit.textChanged.connect(lambda _t: self._clear_field_error("food"))
        self.quantity_spin.valueChanged.connect(lambda _v: self._clear_field_error("quantity"))
        self.unit_combo.editTextChanged.connect(lambda _t: self._clear_field_error("unit"))
        self.kcal_spin.valueChanged.connect(lambda _v: self._clear_field_error("kcal"))

        # 显式设定 Tab 切换顺序，保障键盘操作顺畅
        self.setTabOrder(self.day_edit, self.slot_combo)
        self.setTabOrder(self.slot_combo, self.food_edit)
        self.setTabOrder(self.food_edit, self.quantity_spin)
        self.setTabOrder(self.quantity_spin, self.unit_combo)
        self.setTabOrder(self.unit_combo, self.kcal_spin)
        self.setTabOrder(self.kcal_spin, self.btn_save)
        self.setTabOrder(self.btn_save, self.btn_cancel)

        self.food_edit.setFocus()

    def build_input(self) -> MealInput:
        slot_data = self.slot_combo.currentData()
        return MealInput(
            day=_from_qdate(self.day_edit.date()),
            slot=slot_data,
            food=self.food_edit.text(),
            quantity=float(self.quantity_spin.value()),
            unit=self.unit_combo.currentText(),
            kcal=int(self.kcal_spin.value()),
        )

    def _clear_all_errors(self) -> None:
        for widget in self._field_widgets.values():
            _set_widget_error(widget, False)
        self.error_label.clear()
        self.error_label.setVisible(False)

    def _clear_field_error(self, field: str) -> None:
        widget = self._field_widgets.get(field)
        if widget is not None:
            _set_widget_error(widget, False)

    def _show_error(self, message: str, field: str | None) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(True)
        if field and field in self._field_widgets:
            target = self._field_widgets[field]
            _set_widget_error(target, True)
            target.setFocus()
            if isinstance(target, QLineEdit):
                target.selectAll()
            elif isinstance(target, QComboBox) and target.lineEdit() is not None:
                target.lineEdit().selectAll()

    def _handle_save(self) -> None:
        if self._submitting:
            return
        self._submitting = True
        self.btn_save.setEnabled(False)
        self.btn_cancel.setEnabled(False)
        self._clear_all_errors()

        try:
            payload = self.build_input()
            self.saved_meal = self._on_submit(payload)
        except FitPulseError as exc:
            if exc.code == NOT_FOUND:
                self.needs_refresh = True
                QMessageBox.warning(self, "记录不存在", exc.message)
                self.reject()
                return
            self._show_error(exc.message, exc.field)
            return
        finally:
            self._submitting = False
            self.btn_save.setEnabled(True)
            self.btn_cancel.setEnabled(True)

        self.accept()


class MealsPage(BasePage):
    """饮食记录管理页面。"""

    def __init__(
        self,
        db: Database | None = None,
        parent: QWidget | None = None,
        *,
        today_fn: Callable[[], date] = date.today,
    ) -> None:
        super().__init__(db=db, parent=parent)
        self._today_fn = today_fn
        self._service: MealService | None = (
            MealService(db, today_fn=today_fn) if db is not None else None
        )
        self._page: int = 1
        self._page_size: int = 20
        self._total: int = 0
        self._notice_target_day: date | None = None

        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        # 1. 页面页眉
        header = PageHeader(
            title="饮食记录",
            subtitle="按早餐、午餐、晚餐、加餐记录每日食物明细，自动统计当日摄入总热量",
        )
        self.btn_add = make_button("+ 新增饮食", "primary")
        self.btn_add.setEnabled(self._service is not None)
        self.btn_add.clicked.connect(self.open_add_dialog)
        header.add_action(self.btn_add)
        self.body_layout.addWidget(header)

        # 2. 当日热量总览区：左侧总摄入卡 + 右侧四餐分布小计卡
        overview_row = QHBoxLayout()
        overview_row.setSpacing(14)

        self.total_intake_card = MetricCard(
            title="当日摄入总热量",
            value="未记录",
            hint="暂无饮食记录",
            badge_text="未记录",
            badge_tone="neutral",
        )
        self.total_intake_card.setMinimumWidth(250)
        overview_row.addWidget(self.total_intake_card, 2)

        slots_panel = QWidget()
        slots_layout = QHBoxLayout(slots_panel)
        slots_layout.setContentsMargins(0, 0, 0, 0)
        slots_layout.setSpacing(10)
        self._slot_cards: dict[Slot, SlotSummaryCard] = {}
        for slot_key in SLOT_ORDER:
            card = SlotSummaryCard(slot_key)
            card.slot_clicked.connect(self._on_slot_card_clicked)
            self._slot_cards[slot_key] = card
            slots_layout.addWidget(card, 1)

        overview_row.addWidget(slots_panel, 4)
        self.body_layout.addLayout(overview_row)

        # 3. 日期与餐次筛选卡片
        filter_card = CardFrame(padding=(18, 14, 18, 14), spacing=10)
        filter_row = QHBoxLayout()
        filter_row.setSpacing(10)

        today_qdate = _to_qdate(self._today_fn())

        self.chk_start = QCheckBox("开始日期")
        self.chk_start.setChecked(True)
        self.start_date_edit = QDateEdit(today_qdate)
        self.start_date_edit.setCalendarPopup(True)
        self.start_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.start_date_edit.setFixedWidth(134)
        self.chk_start.toggled.connect(self._on_date_toggle)

        self.chk_end = QCheckBox("结束日期")
        self.chk_end.setChecked(True)
        self.end_date_edit = QDateEdit(today_qdate)
        self.end_date_edit.setCalendarPopup(True)
        self.end_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.end_date_edit.setFixedWidth(134)
        self.chk_end.toggled.connect(self._on_date_toggle)

        self.start_date_edit.dateChanged.connect(lambda _d: _set_widget_error(self.start_date_edit, False))
        self.end_date_edit.dateChanged.connect(lambda _d: _set_widget_error(self.end_date_edit, False))

        slot_lbl = QLabel("餐次")
        slot_lbl.setObjectName("MetricTitle")
        self.slot_filter = QComboBox()
        self.slot_filter.setFixedWidth(112)
        self.slot_filter.addItem("全部餐次", None)
        for slot_key in SLOT_ORDER:
            self.slot_filter.addItem(SLOT_LABELS[slot_key], slot_key)

        self.btn_query = make_button("查询", "primary")
        self.btn_query.clicked.connect(self._on_query_clicked)
        self.btn_today = make_button("今天", "secondary")
        self.btn_today.clicked.connect(self.filter_today)
        self.btn_reset = make_button("重置筛选", "secondary")
        self.btn_reset.clicked.connect(self.reset_filters)

        filter_row.addWidget(self.chk_start)
        filter_row.addWidget(self.start_date_edit)
        filter_row.addSpacing(4)
        filter_row.addWidget(self.chk_end)
        filter_row.addWidget(self.end_date_edit)
        filter_row.addSpacing(4)
        filter_row.addWidget(slot_lbl)
        filter_row.addWidget(self.slot_filter)
        filter_row.addStretch(1)
        filter_row.addWidget(self.btn_query)
        filter_row.addWidget(self.btn_today)
        filter_row.addWidget(self.btn_reset)
        filter_card.content_layout.addLayout(filter_row)

        # 筛选提示/错误条（默认隐藏）
        self.notice_frame = QFrame()
        self.notice_frame.setVisible(False)
        notice_layout = QHBoxLayout(self.notice_frame)
        notice_layout.setContentsMargins(12, 8, 12, 8)
        notice_layout.setSpacing(10)
        self.notice_label = QLabel("")
        self.notice_label.setWordWrap(True)
        self.btn_jump_day = make_button("切换到该日", "secondary")
        self.btn_jump_day.setVisible(False)
        self.btn_jump_day.clicked.connect(self._jump_to_notice_day)
        self.btn_dismiss_notice = make_button("知道了", "secondary")
        self.btn_dismiss_notice.clicked.connect(self._hide_notice)
        notice_layout.addWidget(self.notice_label, 1)
        notice_layout.addWidget(self.btn_jump_day)
        notice_layout.addWidget(self.btn_dismiss_notice)
        filter_card.content_layout.addWidget(self.notice_frame)

        self.body_layout.addWidget(filter_card)

        # 4. 四餐食物明细展示区（表格 + 分页 / 空态切换）
        self.list_stack = QStackedWidget()

        # 页面 0：表格 + 分页栏
        table_card = CardFrame(padding=(18, 16, 18, 16), spacing=12)
        list_header = QHBoxLayout()
        self.list_title = QLabel("饮食明细")
        self.list_title.setObjectName("SectionTitle")
        self.list_meta_badge = StatusBadge("共 0 条", "neutral")
        list_header.addWidget(self.list_title)
        list_header.addStretch(1)
        list_header.addWidget(self.list_meta_badge)
        table_card.content_layout.addLayout(list_header)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["日期", "餐次", "食物名称", "食用数量", "摄入热量 (kcal)", "操作"]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.setMinimumHeight(260)

        h_header = self.table.horizontalHeader()
        h_header.setStretchLastSection(False)
        h_header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        h_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        h_header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        h_header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        h_header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        h_header.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 90)
        self.table.setColumnWidth(5, 152)
        table_card.content_layout.addWidget(self.table)

        # 分页栏
        pager_row = QHBoxLayout()
        pager_row.setSpacing(10)
        self.page_info_label = QLabel("共 0 条记录")
        self.page_info_label.setObjectName("MetricHint")
        pager_row.addWidget(self.page_info_label)
        pager_row.addStretch(1)

        size_lbl = QLabel("每页")
        size_lbl.setObjectName("MetricHint")
        self.page_size_combo = QComboBox()
        for size_opt in PAGE_SIZES:
            self.page_size_combo.addItem(f"{size_opt} 条", size_opt)
        self.page_size_combo.setCurrentIndex(1)  # 默认 20 条
        self.page_size_combo.currentIndexChanged.connect(self._on_page_size_changed)

        self.btn_prev = make_button("上一页", "secondary")
        self.btn_prev.clicked.connect(self._on_prev_page)
        self.btn_next = make_button("下一页", "secondary")
        self.btn_next.clicked.connect(self._on_next_page)

        pager_row.addWidget(size_lbl)
        pager_row.addWidget(self.page_size_combo)
        pager_row.addWidget(self.btn_prev)
        pager_row.addWidget(self.btn_next)
        table_card.content_layout.addLayout(pager_row)

        self.list_stack.addWidget(table_card)

        # 页面 1：首次无记录空态引导
        self.empty_first_card = EmptyStateCard(
            title="还没有任何饮食记录",
            description="记录早餐、午餐、晚餐和加餐，系统会自动统计每日摄入总热量与四餐分布。",
            action_text="+ 记一笔饮食",
            on_action=self.open_add_dialog,
            badge_text="首次使用引导",
        )
        self.list_stack.addWidget(self.empty_first_card)

        # 页面 2：当前筛选无结果空态
        self.empty_filter_card = EmptyStateCard(
            title="当前筛选条件下暂无饮食记录",
            description="尝试调整开始/结束日期或切换餐次，也可以一键重置筛选查看全部历史饮食记录。",
            action_text="重置筛选",
            on_action=self.reset_filters,
            badge_text="查无结果",
        )
        self.list_stack.addWidget(self.empty_filter_card)

        self.body_layout.addWidget(self.list_stack, 1)

        # 设定清晰 Tab 顺序
        self.setTabOrder(self.chk_start, self.start_date_edit)
        self.setTabOrder(self.start_date_edit, self.chk_end)
        self.setTabOrder(self.chk_end, self.end_date_edit)
        self.setTabOrder(self.end_date_edit, self.slot_filter)
        self.setTabOrder(self.slot_filter, self.btn_query)
        self.setTabOrder(self.btn_query, self.btn_today)
        self.setTabOrder(self.btn_today, self.btn_reset)

    # ------------------------------------------------------------------
    # 筛选状态读写
    # ------------------------------------------------------------------
    def _current_filters(self) -> tuple[date | None, date | None, Slot | None]:
        start = _from_qdate(self.start_date_edit.date()) if self.chk_start.isChecked() else None
        end = _from_qdate(self.end_date_edit.date()) if self.chk_end.isChecked() else None
        slot = self.slot_filter.currentData()
        return start, end, slot

    def _summary_target_day(self, start: date | None, end: date | None) -> tuple[date, str]:
        today = self._today_fn()
        if start is not None and end is not None and start == end:
            if start == today:
                return start, f"今日（{start.isoformat()}）整天合计"
            return start, f"{start.isoformat()} 整天合计"
        if end is not None:
            return end, f"按截止日期 {end.isoformat()} 统计当日整天热量"
        if start is not None:
            return start, f"按开始日期 {start.isoformat()} 统计当日整天热量"
        return today, f"今日（{today.isoformat()}）整天合计"

    def _matches_current_filter(self, meal: Meal) -> bool:
        start, end, slot = self._current_filters()
        if start is not None and meal.day < start:
            return False
        if end is not None and meal.day > end:
            return False
        if slot is not None and meal.slot != slot:
            return False
        return True

    def _on_date_toggle(self) -> None:
        self.start_date_edit.setEnabled(self.chk_start.isChecked())
        self.end_date_edit.setEnabled(self.chk_end.isChecked())
        _set_widget_error(self.start_date_edit, False)
        _set_widget_error(self.end_date_edit, False)

    def _on_query_clicked(self) -> None:
        self._hide_notice()
        self._page = 1
        self.refresh_data()

    def filter_today(self) -> None:
        """切换回今日单日筛选并清除餐次限定。"""
        today_q = _to_qdate(self._today_fn())
        self.chk_start.setChecked(True)
        self.chk_end.setChecked(True)
        self.start_date_edit.setDate(today_q)
        self.end_date_edit.setDate(today_q)
        self.slot_filter.setCurrentIndex(0)
        self._hide_notice()
        self._page = 1
        self.refresh_data()

    def reset_filters(self) -> None:
        """清空日期与餐次筛选，查看全部历史饮食记录。"""
        self.chk_start.setChecked(False)
        self.chk_end.setChecked(False)
        self.slot_filter.setCurrentIndex(0)
        self._hide_notice()
        self._page = 1
        self.refresh_data()

    def _on_slot_card_clicked(self, slot_key: str) -> None:
        current = self.slot_filter.currentData()
        if current == slot_key:
            self.slot_filter.setCurrentIndex(0)
        else:
            idx = self.slot_filter.findData(slot_key)
            if idx >= 0:
                self.slot_filter.setCurrentIndex(idx)
        self._page = 1
        self.refresh_data()

    def _on_page_size_changed(self) -> None:
        size = self.page_size_combo.currentData()
        if isinstance(size, int) and size > 0:
            self._page_size = size
            self._page = 1
            self.refresh_data()

    def _on_prev_page(self) -> None:
        if self._page > 1:
            self._page -= 1
            self.refresh_data()

    def _on_next_page(self) -> None:
        max_page = max(1, (self._total + self._page_size - 1) // self._page_size)
        if self._page < max_page:
            self._page += 1
            self.refresh_data()

    # ------------------------------------------------------------------
    # 提示横幅控制
    # ------------------------------------------------------------------
    def _show_notice(
        self,
        message: str,
        *,
        tone: str = "info",
        jump_day: date | None = None,
    ) -> None:
        bg = COLORS["danger_bg"] if tone == "danger" else COLORS["info_bg"]
        fg = COLORS["danger_text"] if tone == "danger" else COLORS["info_text"]
        border = "#FECACA" if tone == "danger" else "#BAE6FD"
        self.notice_frame.setStyleSheet(
            f"QFrame {{ background-color: {bg}; border: 1px solid {border}; border-radius: 10px; }}"
        )
        self.notice_label.setStyleSheet(f"color: {fg}; font-size: 12px; font-weight: 600;")
        self.notice_label.setText(message)
        self._notice_target_day = jump_day
        self.btn_jump_day.setVisible(jump_day is not None)
        if jump_day is not None:
            self.btn_jump_day.setText(f"查看 {jump_day.isoformat()}")
        self.notice_frame.setVisible(True)

    def _hide_notice(self) -> None:
        self._notice_target_day = None
        self.notice_frame.setVisible(False)
        _set_widget_error(self.start_date_edit, False)
        _set_widget_error(self.end_date_edit, False)

    def _jump_to_notice_day(self) -> None:
        target = self._notice_target_day
        if target is None:
            return
        q_target = _to_qdate(target)
        self.chk_start.setChecked(True)
        self.chk_end.setChecked(True)
        self.start_date_edit.setDate(q_target)
        self.end_date_edit.setDate(q_target)
        self.slot_filter.setCurrentIndex(0)
        self._hide_notice()
        self._page = 1
        self.refresh_data()

    # ------------------------------------------------------------------
    # 数据加载与渲染
    # ------------------------------------------------------------------
    def _fetch_all_meals_for_day(self, day: date) -> list[Meal]:
        assert self._service is not None
        collected: list[Meal] = []
        page_num = 1
        while True:
            page = self._service.list_meals(day, day, page=page_num, size=100)
            collected.extend(page.items)
            if len(collected) >= page.total or not page.items:
                break
            page_num += 1
        return collected

    def _refresh_summary(self, summary_day: date, hint_prefix: str, active_slot: Slot | None) -> None:
        assert self._service is not None
        intake = self._service.daily_intake(summary_day)
        day_meals = self._fetch_all_meals_for_day(summary_day)

        self.total_intake_card.title_label.setText(f"{summary_day.isoformat()} 当日摄入总热量")
        if intake is None:
            self.total_intake_card.set_data(
                value="未记录",
                unit="",
                hint=f"{hint_prefix} · 该日暂无饮食记录",
                badge_text="未记录",
                badge_tone="neutral",
            )
        elif intake == 0:
            self.total_intake_card.set_data(
                value="0",
                unit="kcal",
                hint=f"{hint_prefix} · 已记录 {len(day_meals)} 条（零热量）",
                badge_text="已记录",
                badge_tone="info",
            )
        else:
            self.total_intake_card.set_data(
                value=str(intake),
                unit="kcal",
                hint=f"{hint_prefix} · 共 {len(day_meals)} 项食物",
                badge_text="已记录",
                badge_tone="success",
            )

        slot_totals: dict[Slot, int | None] = {k: None for k in SLOT_ORDER}
        slot_counts: dict[Slot, int] = {k: 0 for k in SLOT_ORDER}
        for item in day_meals:
            slot_counts[item.slot] += 1
            prev = slot_totals[item.slot]
            slot_totals[item.slot] = item.kcal if prev is None else prev + item.kcal

        for slot_key in SLOT_ORDER:
            self._slot_cards[slot_key].set_summary(
                kcal=slot_totals[slot_key],
                count=slot_counts[slot_key],
                active=(active_slot == slot_key),
            )

    def refresh_data(self) -> None:
        """从 MealService 拉取当日总览和当前筛选列表并更新界面。"""
        if self._service is None:
            self.list_stack.setCurrentWidget(self.empty_first_card)
            return

        _set_widget_error(self.start_date_edit, False)
        _set_widget_error(self.end_date_edit, False)

        start, end, slot = self._current_filters()
        try:
            page_result = self._service.list_meals(
                start=start,
                end=end,
                slot=slot,
                page=self._page,
                size=self._page_size,
            )
            # 若删除末页最后一条导致当前页越界，自动回退到最后一有效页
            if page_result.total > 0 and not page_result.items and self._page > 1:
                self._page = max(1, (page_result.total + self._page_size - 1) // self._page_size)
                page_result = self._service.list_meals(
                    start=start,
                    end=end,
                    slot=slot,
                    page=self._page,
                    size=self._page_size,
                )

            summary_day, summary_hint = self._summary_target_day(start, end)
            self._refresh_summary(summary_day, summary_hint, slot)

            any_record_total = (
                page_result.total
                if (start is None and end is None and slot is None)
                else self._service.list_meals(page=1, size=1).total
            )
        except FitPulseError as exc:
            if exc.field == "start":
                _set_widget_error(self.start_date_edit, True)
                self.start_date_edit.setFocus()
            elif exc.field == "end":
                _set_widget_error(self.end_date_edit, True)
                self.end_date_edit.setFocus()
            self._show_notice(exc.message, tone="danger")
            return

        self._total = page_result.total
        self._render_list_state(page_result.items, page_result.total, any_record_total, start, end, slot)

    def _render_list_state(
        self,
        items: list[Meal],
        total: int,
        any_record_total: int,
        start: date | None,
        end: date | None,
        slot: Slot | None,
    ) -> None:
        if any_record_total == 0:
            self.list_stack.setCurrentWidget(self.empty_first_card)
            return
        if total == 0:
            self.list_stack.setCurrentWidget(self.empty_filter_card)
            return

        self.list_stack.setCurrentIndex(0)

        # 描述当前筛选范围
        scope_parts: list[str] = []
        if start and end:
            scope_parts.append(start.isoformat() if start == end else f"{start.isoformat()} 至 {end.isoformat()}")
        elif start:
            scope_parts.append(f"{start.isoformat()} 起")
        elif end:
            scope_parts.append(f"截至 {end.isoformat()}")
        else:
            scope_parts.append("全部日期")
        if slot is not None:
            scope_parts.append(SLOT_LABELS[slot])
        self.list_meta_badge.setText(f"{' · '.join(scope_parts)} · 共 {total} 条")

        self.table.setRowCount(len(items))
        for row_idx, meal in enumerate(items):
            day_item = QTableWidgetItem(meal.day.isoformat())
            day_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row_idx, 0, day_item)

            # 餐次彩色标签
            badge_wrap = QWidget()
            badge_layout = QHBoxLayout(badge_wrap)
            badge_layout.setContentsMargins(6, 4, 6, 4)
            badge_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge_layout.addWidget(StatusBadge(SLOT_LABELS[meal.slot], SLOT_TONES[meal.slot]))
            self.table.setCellWidget(row_idx, 1, badge_wrap)

            food_item = QTableWidgetItem(meal.food)
            food_item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            self.table.setItem(row_idx, 2, food_item)

            qty_item = QTableWidgetItem(f"{_format_quantity(meal.quantity)} {meal.unit}")
            qty_item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
            self.table.setItem(row_idx, 3, qty_item)

            kcal_item = QTableWidgetItem(str(meal.kcal))
            kcal_item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
            self.table.setItem(row_idx, 4, kcal_item)

            # 操作列：编辑 + 删除
            actions_wrap = QWidget()
            actions_layout = QHBoxLayout(actions_wrap)
            actions_layout.setContentsMargins(6, 4, 6, 4)
            actions_layout.setSpacing(6)
            actions_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

            btn_edit = make_button("编辑", "secondary")
            btn_edit.setFixedHeight(28)
            btn_edit.setStyleSheet("padding: 2px 10px; font-size: 12px;")
            btn_edit.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            btn_edit.clicked.connect(lambda _checked=False, m=meal: self.open_edit_dialog(m))

            btn_del = make_button("删除", "danger")
            btn_del.setFixedHeight(28)
            btn_del.setStyleSheet("padding: 2px 10px; font-size: 12px;")
            btn_del.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            btn_del.clicked.connect(lambda _checked=False, m=meal: self._confirm_delete(m))

            actions_layout.addWidget(btn_edit)
            actions_layout.addWidget(btn_del)
            self.table.setCellWidget(row_idx, 5, actions_wrap)

        max_page = max(1, (total + self._page_size - 1) // self._page_size)
        self.page_info_label.setText(f"共 {total} 条记录 · 第 {self._page} / {max_page} 页")
        self.btn_prev.setEnabled(self._page > 1)
        self.btn_next.setEnabled(self._page < max_page)

    # ------------------------------------------------------------------
    # 新增 / 编辑 / 删除交互
    # ------------------------------------------------------------------
    def open_add_dialog(self) -> None:
        if self._service is None:
            return
        start, end, _slot = self._current_filters()
        default_day = end if (start is not None and end is not None and start == end) else self._today_fn()
        if default_day > self._today_fn():
            default_day = self._today_fn()

        dlg = MealDialog(
            on_submit=self._service.add_meal,
            default_day=default_day,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.saved_meal is not None:
            self._after_mutation(dlg.saved_meal, action="新增")

    def open_edit_dialog(self, meal: Meal) -> None:
        if self._service is None:
            return
        dlg = MealDialog(
            on_submit=lambda payload: self._service.update_meal(meal.id, payload),  # type: ignore[union-attr]
            default_day=meal.day,
            meal=meal,
            parent=self,
        )
        result = dlg.exec()
        if result == QDialog.DialogCode.Accepted and dlg.saved_meal is not None:
            self._after_mutation(dlg.saved_meal, action="修改")
        elif dlg.needs_refresh:
            self.refresh_data()

    def _after_mutation(self, saved: Meal, *, action: str) -> None:
        self.refresh_data()
        self.data_changed.emit()
        if not self._matches_current_filter(saved):
            self._show_notice(
                f"已{action}「{saved.food}」（{saved.day.isoformat()} · "
                f"{SLOT_LABELS[saved.slot]} · {saved.kcal} kcal），"
                f"该记录不在当前筛选范围内，已为你保留当前筛选条件。",
                tone="info",
                jump_day=saved.day,
            )
        else:
            self._hide_notice()

    def _confirm_delete(self, meal: Meal) -> None:
        if self._service is None:
            return
        box = QMessageBox(self)
        box.setWindowTitle("确认删除饮食记录")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText("确定要删除这条饮食记录吗？删除后将立即重新计算当日热量合计。")
        box.setInformativeText(
            f"日期：{meal.day.isoformat()}\n"
            f"餐次：{SLOT_LABELS[meal.slot]}\n"
            f"食物：{meal.food}（{_format_quantity(meal.quantity)} {meal.unit}）\n"
            f"热量：{meal.kcal} kcal"
        )
        btn_confirm = box.addButton("确认删除", QMessageBox.ButtonRole.AcceptRole)
        btn_cancel = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(btn_cancel)
        box.exec()
        if box.clickedButton() is not btn_confirm:
            return

        try:
            self._service.delete_meal(meal.id)
        except FitPulseError as exc:
            if exc.code == NOT_FOUND:
                QMessageBox.information(self, "记录已不存在", exc.message)
                self.refresh_data()
                self.data_changed.emit()
            else:
                QMessageBox.critical(self, "删除失败", exc.message)
            return

        self._hide_notice()
        self.refresh_data()
        self.data_changed.emit()
