"""饮食记录页：薄荷健康风格四餐分组卡片（按日记录）与历史查询。"""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import date, timedelta
from typing import TYPE_CHECKING

from PySide6.QtCore import QDate, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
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
from fitpulse.services.facade import FitPulseService

from ..icons import get_icon
from ..theme import COLORS, MEAL_COLORS
from ..widgets import (
    CardFrame,
    EmptyStateCard,
    PageHeader,
    SegmentedControl,
    make_button,
    make_icon_circle,
    style_table,
)
from .base import BasePage

if TYPE_CHECKING:
    from fitpulse.storage import Database

SLOT_ORDER: tuple[Slot, ...] = ("breakfast", "lunch", "dinner", "snack")
COMMON_UNITS: tuple[str, ...] = ("份", "克", "毫升", "碗", "片", "个", "杯", "根", "盘")
PAGE_SIZES: tuple[int, ...] = (10, 20, 50)
_WEEKDAY_CN = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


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
    widget.update()


def _set_progress_tone(bar: QProgressBar, tone: str) -> None:
    bar.setProperty("tone", tone)
    bar.style().unpolish(bar)
    bar.style().polish(bar)


class _AutoHeightStack(QStackedWidget):
    """高度始终贴合当前可见子页，避免被其他较高子页撑出空白。"""

    def sizeHint(self) -> QSize:  # type: ignore[override]
        current = self.currentWidget()
        return current.sizeHint() if current is not None else super().sizeHint()

    def minimumSizeHint(self) -> QSize:  # type: ignore[override]
        current = self.currentWidget()
        return current.minimumSizeHint() if current is not None else super().minimumSizeHint()


class MealDialog(QDialog):
    """新增或编辑饮食记录的表单弹窗。"""

    def __init__(
        self,
        *,
        on_submit: Callable[[MealInput], Meal],
        default_day: date,
        default_slot: Slot | None = None,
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
        self.setWindowTitle("编辑饮食记录" if is_edit else "记一笔饮食")
        self.setModal(True)
        self.setMinimumWidth(450)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)

        title_lbl = QLabel("编辑饮食记录" if is_edit else "记一笔饮食")
        title_lbl.setObjectName("SectionTitle")
        desc_lbl = QLabel("记录食物名称、份量与该份总热量，保存后自动同步当日预算。")
        desc_lbl.setObjectName("PageSubtitle")
        desc_lbl.setWordWrap(True)
        root.addWidget(title_lbl)
        root.addWidget(desc_lbl)

        self.error_label = QLabel("")
        self.error_label.setObjectName("FormError")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(12)

        # 1. 日期
        self.day_edit = QDateEdit()
        self.day_edit.setCalendarPopup(True)
        self.day_edit.setDisplayFormat("yyyy-MM-dd")
        self.day_edit.setDate(_to_qdate(meal.day if meal is not None else default_day))
        form.addRow("饮食日期", self.day_edit)

        # 2. 餐次
        self.slot_combo = QComboBox()
        for slot_key in SLOT_ORDER:
            self.slot_combo.addItem(SLOT_LABELS[slot_key], slot_key)
        target_slot = meal.slot if meal is not None else default_slot
        if target_slot is not None:
            idx = self.slot_combo.findData(target_slot)
            if idx >= 0:
                self.slot_combo.setCurrentIndex(idx)
        form.addRow("所属餐次", self.slot_combo)

        # 3. 食物名称
        self.food_edit = QLineEdit()
        self.food_edit.setPlaceholderText("例如：全麦面包、鸡胸肉沙拉、白开水")
        if meal is not None:
            self.food_edit.setText(meal.food)
        form.addRow("食物名称", self.food_edit)

        # 4. 数量与单位合并为同一行
        qty_row = QHBoxLayout()
        qty_row.setSpacing(8)
        self.quantity_spin = QDoubleSpinBox()
        self.quantity_spin.setRange(0.0, 999999.0)
        self.quantity_spin.setDecimals(2)
        self.quantity_spin.setSingleStep(0.5)
        self.quantity_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.quantity_spin.setValue(meal.quantity if meal is not None else 1.0)

        self.unit_combo = QComboBox()
        self.unit_combo.setEditable(True)
        self.unit_combo.setMinimumWidth(96)
        for unit_opt in COMMON_UNITS:
            self.unit_combo.addItem(unit_opt)
        if self.unit_combo.lineEdit() is not None:
            self.unit_combo.lineEdit().setPlaceholderText("单位")
        self.unit_combo.setCurrentText(meal.unit if meal is not None else "份")

        qty_row.addWidget(self.quantity_spin, 3)
        qty_row.addWidget(self.unit_combo, 2)
        form.addRow("食用份量", qty_row)

        # 5. 摄入热量（0..20000，新增默认 0 并提示可填 0）
        kcal_col = QVBoxLayout()
        kcal_col.setSpacing(4)
        kcal_row = QHBoxLayout()
        kcal_row.setSpacing(8)
        self.kcal_spin = QSpinBox()
        self.kcal_spin.setRange(0, 20000)
        self.kcal_spin.setSingleStep(10)
        self.kcal_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.kcal_spin.setValue(meal.kcal if meal is not None else 0)
        kcal_unit = QLabel("kcal")
        kcal_unit.setObjectName("MetricUnit")
        kcal_row.addWidget(self.kcal_spin, 1)
        kcal_row.addWidget(kcal_unit)
        kcal_hint = QLabel("白开水等零热量饮品可填 0")
        kcal_hint.setObjectName("MetricHint")
        kcal_col.addLayout(kcal_row)
        kcal_col.addWidget(kcal_hint)
        form.addRow("摄入热量", kcal_col)

        root.addLayout(form)

        # 底部操作按钮
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 6, 0, 0)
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

        self.day_edit.dateChanged.connect(lambda _d: self._clear_field_error("day"))
        self.slot_combo.currentIndexChanged.connect(lambda _i: self._clear_field_error("slot"))
        self.food_edit.textChanged.connect(lambda _t: self._clear_field_error("food"))
        self.quantity_spin.valueChanged.connect(lambda _v: self._clear_field_error("quantity"))
        self.unit_combo.editTextChanged.connect(lambda _t: self._clear_field_error("unit"))
        self.kcal_spin.valueChanged.connect(lambda _v: self._clear_field_error("kcal"))

        self.setTabOrder(self.day_edit, self.slot_combo)
        self.setTabOrder(self.slot_combo, self.food_edit)
        self.setTabOrder(self.food_edit, self.quantity_spin)
        self.setTabOrder(self.quantity_spin, self.unit_combo)
        self.setTabOrder(self.unit_combo, self.kcal_spin)
        self.setTabOrder(self.kcal_spin, self.btn_save)
        self.setTabOrder(self.btn_save, self.btn_cancel)

        self.food_edit.setFocus()

    def build_input(self) -> MealInput:
        return MealInput(
            day=_from_qdate(self.day_edit.date()),
            slot=self.slot_combo.currentData(),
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
            elif isinstance(target, (QSpinBox, QDoubleSpinBox)):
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


class MealSlotCard(CardFrame):
    """按日记录模式下的单个餐次分组卡片（早/午/晚/加餐）。"""

    add_requested = Signal(str)
    edit_requested = Signal(object)
    delete_requested = Signal(object)

    def __init__(self, slot: Slot, parent: QWidget | None = None) -> None:
        super().__init__(parent, padding=(18, 16, 18, 14), spacing=10)
        self.slot: Slot = slot
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        fg, bg, dark_text, icon_name = MEAL_COLORS[slot]

        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(make_icon_circle(icon_name, fg, bg, size=34, icon_size=16))

        title_lbl = QLabel(SLOT_LABELS[slot])
        title_lbl.setStyleSheet(
            f"color: {COLORS['text_primary']}; font-size: 15px; font-weight: 700;"
        )
        head.addWidget(title_lbl)

        self.total_label = QLabel("未记录")
        self.total_label.setStyleSheet(
            f"color: {COLORS['text_placeholder']}; font-size: 13px; font-weight: 600;"
        )
        head.addWidget(self.total_label)
        head.addStretch(1)

        self.btn_add = make_button("+ 添加", "soft")
        self.btn_add.setStyleSheet(
            f"QPushButton {{ background-color: {bg}; color: {dark_text}; "
            "border: none; border-radius: 8px; padding: 5px 11px; "
            "font-size: 12px; font-weight: 600; }"
            f"QPushButton:hover {{ background-color: {bg}; border: 1px solid {fg}; }}"
        )
        self.btn_add.clicked.connect(lambda: self.add_requested.emit(self.slot))
        head.addWidget(self.btn_add)
        self.content_layout.addLayout(head)

        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background-color: {COLORS['border']}; border: none;")
        self.content_layout.addWidget(divider)

        self._items_layout = QVBoxLayout()
        self._items_layout.setContentsMargins(0, 0, 0, 0)
        self._items_layout.setSpacing(0)
        self.content_layout.addLayout(self._items_layout)
        self.content_layout.addStretch(1)

        self.set_meals([])

    def set_meals(self, meals: list[Meal]) -> None:
        while self._items_layout.count():
            item = self._items_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        if not meals:
            self.total_label.setText("未记录")
            self.total_label.setStyleSheet(
                f"color: {COLORS['text_placeholder']}; font-size: 13px; font-weight: 500;"
            )
            empty_lbl = QLabel("暂未记录")
            empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_lbl.setStyleSheet(
                f"color: {COLORS['text_placeholder']}; font-size: 13px; padding: 22px 0;"
            )
            self._items_layout.addWidget(empty_lbl)
            return

        total_kcal = sum(m.kcal for m in meals)
        self.total_label.setText(f"{total_kcal} kcal")
        self.total_label.setStyleSheet(
            f"color: {COLORS['text_secondary']}; font-size: 13px; font-weight: 700;"
        )

        for idx, meal in enumerate(meals):
            row_frame = QFrame()
            border_rule = (
                "border-bottom: 1px solid #EEF3F1;" if idx < len(meals) - 1 else "border: none;"
            )
            row_frame.setStyleSheet(f"QFrame {{ background: transparent; {border_rule} }}")

            row = QHBoxLayout(row_frame)
            row.setContentsMargins(2, 9, 0, 9)
            row.setSpacing(8)

            info_col = QVBoxLayout()
            info_col.setSpacing(1)
            food_lbl = QLabel(meal.food)
            food_lbl.setStyleSheet(
                f"color: {COLORS['text_primary']}; font-size: 13px; font-weight: 600;"
            )
            qty_lbl = QLabel(f"{_format_quantity(meal.quantity)} {meal.unit}")
            qty_lbl.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 12px;")
            info_col.addWidget(food_lbl)
            info_col.addWidget(qty_lbl)
            row.addLayout(info_col, 1)

            kcal_lbl = QLabel(f"{meal.kcal} kcal")
            kcal_lbl.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            kcal_lbl.setStyleSheet(
                f"color: {COLORS['text_primary']}; font-size: 13px; font-weight: 700;"
            )
            row.addWidget(kcal_lbl)

            btn_edit = make_button("", "ghost")
            btn_edit.setIcon(get_icon("edit", color=COLORS["text_muted"], size=14))
            btn_edit.setIconSize(QSize(14, 14))
            btn_edit.setFixedSize(28, 28)
            btn_edit.setToolTip("编辑")
            btn_edit.clicked.connect(lambda _c=False, m=meal: self.edit_requested.emit(m))

            btn_del = make_button("", "danger_ghost")
            btn_del.setIcon(get_icon("trash", color=COLORS["danger_text"], size=14))
            btn_del.setIconSize(QSize(14, 14))
            btn_del.setFixedSize(28, 28)
            btn_del.setToolTip("删除")
            btn_del.clicked.connect(lambda _c=False, m=meal: self.delete_requested.emit(m))

            row.addWidget(btn_edit)
            row.addWidget(btn_del)
            self._items_layout.addWidget(row_frame)


class MealsPage(BasePage):
    """饮食记录管理页面（按日记录 / 历史查询双视图）。"""

    def __init__(
        self,
        db: Database | None = None,
        parent: QWidget | None = None,
        *,
        today_fn: Callable[[], date] = date.today,
    ) -> None:
        super().__init__(db=db, parent=parent)
        self._today_fn = today_fn
        self._service: FitPulseService | None = (
            FitPulseService(db, today_fn=today_fn) if db is not None else None
        )

        today = self._today_fn()
        self._last_today: date = today
        self._mode: str = "daily"
        self._selected_day: date = today

        # 历史查询筛选与分页状态
        self._range_mode: str = "7d"
        self._custom_start: date = today - timedelta(days=6)
        self._custom_end: date = today
        self._history_slot: Slot | None = None
        self._page: int = 1
        self._page_size: int = 20
        self._total: int = 0
        self._history_items: list[Meal] = []

        self._build_ui()
        self.refresh_data()

    def set_database(self, db: Database | None) -> None:
        super().set_database(db)
        self._service = (
            FitPulseService(db, today_fn=self._today_fn) if db is not None else None
        )
        self._selected_day = self._today_fn()
        self._page = 1
        self._total = 0
        self._history_items = []
        self.btn_add.setEnabled(self._service is not None)

    def _build_ui(self) -> None:
        # 1. 顶部页眉：标题 + 模式分段切换器 + 主按钮
        header = PageHeader(
            title="饮食记录",
            subtitle="按餐次轻松记录每日食物，实时掌握热量预算",
        )
        self.mode_switch = SegmentedControl(
            [("daily", "按日记录"), ("history", "历史查询")],
            default="daily",
        )
        self.mode_switch.changed.connect(self._on_mode_changed)

        self.btn_add = make_button("+ 记饮食", "primary", icon_name="utensils")
        self.btn_add.setEnabled(self._service is not None)
        self.btn_add.clicked.connect(lambda _c=False: self.open_add_dialog())

        header.add_action(self.mode_switch)
        header.add_action(self.btn_add)
        self.body_layout.addWidget(header)

        # 2. 双视图切换容器
        self.view_stack = _AutoHeightStack()
        self.daily_view = self._build_daily_view()
        self.history_view = self._build_history_view()
        self.view_stack.addWidget(self.daily_view)
        self.view_stack.addWidget(self.history_view)
        self.body_layout.addWidget(self.view_stack)
        self.body_layout.addStretch(1)

    def _build_daily_view(self) -> QWidget:
        view = QWidget()
        layout = QVBoxLayout(view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        # 轻量切日栏 + 当日热量预算卡片
        budget_card = CardFrame(padding=(20, 16, 22, 16), spacing=0)
        bar_row = QHBoxLayout()
        bar_row.setSpacing(12)

        # 左侧日期切换
        self.btn_prev_day = make_button("", "secondary")
        self.btn_prev_day.setIcon(get_icon("chevron-left", color=COLORS["text_secondary"], size=16))
        self.btn_prev_day.setIconSize(QSize(16, 16))
        self.btn_prev_day.setFixedSize(34, 34)
        self.btn_prev_day.setToolTip("前一天")
        self.btn_prev_day.clicked.connect(lambda: self._shift_day(-1))

        self.btn_day_label = make_button("", "ghost", icon_name="calendar", icon_size=16)
        self.btn_day_label.setStyleSheet(
            f"QPushButton {{ color: {COLORS['text_primary']}; font-size: 16px; "
            "font-weight: 700; padding: 6px 12px; border-radius: 9px; border: none; "
            "background: transparent; }"
            f"QPushButton:hover {{ background-color: {COLORS['bg_muted']}; }}"
        )
        self.btn_day_label.setToolTip("点击回到今天")
        self.btn_day_label.clicked.connect(self.go_today)

        self.btn_next_day = make_button("", "secondary")
        self.btn_next_day.setIcon(get_icon("chevron-right", color=COLORS["text_secondary"], size=16))
        self.btn_next_day.setIconSize(QSize(16, 16))
        self.btn_next_day.setFixedSize(34, 34)
        self.btn_next_day.setToolTip("后一天")
        self.btn_next_day.clicked.connect(lambda: self._shift_day(1))

        bar_row.addWidget(self.btn_prev_day)
        bar_row.addWidget(self.btn_day_label)
        bar_row.addWidget(self.btn_next_day)
        bar_row.addStretch(1)

        # 右侧当日总摄入与进度条
        right_col = QVBoxLayout()
        right_col.setSpacing(6)
        right_col.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        val_row = QHBoxLayout()
        val_row.setSpacing(8)
        val_row.addStretch(1)
        intake_caption = QLabel("当日总摄入")
        intake_caption.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 13px;")
        self.daily_value_label = QLabel("未记录")
        self.daily_value_label.setStyleSheet(
            f"color: {COLORS['text_primary']}; font-size: 24px; font-weight: 700;"
        )
        val_row.addWidget(intake_caption, 0, Qt.AlignmentFlag.AlignBottom)
        val_row.addWidget(self.daily_value_label)
        right_col.addLayout(val_row)

        goal_row = QHBoxLayout()
        goal_row.setSpacing(10)
        goal_row.addStretch(1)
        self.daily_progress = QProgressBar()
        self.daily_progress.setRange(0, 100)
        self.daily_progress.setValue(0)
        self.daily_progress.setFixedSize(190, 7)
        self.daily_progress.setTextVisible(False)

        self.daily_goal_label = QLabel("")
        self.daily_goal_label.setStyleSheet(
            f"color: {COLORS['text_muted']}; font-size: 12px; font-weight: 600;"
        )
        self.btn_set_goal = make_button("去设置目标", "link")
        self.btn_set_goal.setVisible(False)
        self.btn_set_goal.clicked.connect(
            lambda: self.navigate_requested.emit("profile:goals")
        )
        goal_row.addWidget(self.daily_progress)
        goal_row.addWidget(self.daily_goal_label)
        goal_row.addWidget(self.btn_set_goal)
        right_col.addLayout(goal_row)

        bar_row.addLayout(right_col)
        budget_card.content_layout.addLayout(bar_row)
        layout.addWidget(budget_card)

        # 错误提示（极少触发，用于存储读取异常）
        self.daily_error_label = QLabel("")
        self.daily_error_label.setObjectName("FormError")
        self.daily_error_label.setWordWrap(True)
        self.daily_error_label.setVisible(False)
        layout.addWidget(self.daily_error_label)

        # 四餐 2×2 分组卡片（早餐 → 午餐 → 晚餐 → 加餐）
        grid = QGridLayout()
        grid.setSpacing(16)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        self._slot_cards: dict[Slot, MealSlotCard] = {}
        positions = [(0, 0), (0, 1), (1, 0), (1, 1)]
        for slot_key, (r, c) in zip(SLOT_ORDER, positions, strict=True):
            card = MealSlotCard(slot_key)
            card.add_requested.connect(self._on_slot_add_requested)
            card.edit_requested.connect(self.open_edit_dialog)
            card.delete_requested.connect(self._confirm_delete)
            card.btn_add.setEnabled(self._service is not None)
            self._slot_cards[slot_key] = card
            grid.addWidget(card, r, c)

        layout.addLayout(grid)
        return view

    def _build_history_view(self) -> QWidget:
        view = QWidget()
        layout = QVBoxLayout(view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        # 简洁单行筛选卡片（即时生效）
        filter_card = CardFrame(padding=(16, 12, 16, 12), spacing=10)
        filter_row = QHBoxLayout()
        filter_row.setSpacing(10)

        self.history_range_seg = SegmentedControl(
            [("7d", "近 7 天"), ("30d", "近 30 天"), ("all", "全部"), ("custom", "自定义")],
            default="7d",
        )
        self.history_range_seg.changed.connect(self._on_range_mode_changed)

        self.start_date_edit = QDateEdit(_to_qdate(self._custom_start))
        self.start_date_edit.setCalendarPopup(True)
        self.start_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.start_date_edit.setMinimumWidth(128)
        self.start_date_edit.dateChanged.connect(self._on_custom_date_changed)

        self.lbl_date_to = QLabel("至")
        self.lbl_date_to.setObjectName("MetricUnit")

        self.end_date_edit = QDateEdit(_to_qdate(self._custom_end))
        self.end_date_edit.setCalendarPopup(True)
        self.end_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.end_date_edit.setMinimumWidth(128)
        self.end_date_edit.dateChanged.connect(self._on_custom_date_changed)

        self._set_custom_dates_visible(False)

        self.slot_filter = QComboBox()
        self.slot_filter.setMinimumWidth(110)
        self.slot_filter.addItem("全部餐次", None)
        for slot_key in SLOT_ORDER:
            self.slot_filter.addItem(SLOT_LABELS[slot_key], slot_key)
        self.slot_filter.currentIndexChanged.connect(self._on_slot_filter_changed)

        self.btn_reset_history = make_button("重置", "ghost")
        self.btn_reset_history.clicked.connect(self.reset_filters)

        filter_row.addWidget(self.history_range_seg)
        filter_row.addWidget(self.start_date_edit)
        filter_row.addWidget(self.lbl_date_to)
        filter_row.addWidget(self.end_date_edit)
        filter_row.addStretch(1)
        filter_row.addWidget(self.slot_filter)
        filter_row.addWidget(self.btn_reset_history)
        filter_card.content_layout.addLayout(filter_row)

        self.history_error_label = QLabel("")
        self.history_error_label.setObjectName("FormError")
        self.history_error_label.setWordWrap(True)
        self.history_error_label.setVisible(False)
        filter_card.content_layout.addWidget(self.history_error_label)

        layout.addWidget(filter_card)

        # 数据展示堆叠区（表格 / 空库 / 查无结果）
        self.history_stack = _AutoHeightStack()

        self.table_card = CardFrame(padding=(0, 0, 0, 12), spacing=8)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["日期", "餐次", "食物", "数量", "热量 (kcal)", "操作"]
        )
        style_table(self.table, row_height=46)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.cellDoubleClicked.connect(self._on_history_row_double_clicked)

        alignments = (
            Qt.AlignmentFlag.AlignLeft,
            Qt.AlignmentFlag.AlignLeft,
            Qt.AlignmentFlag.AlignLeft,
            Qt.AlignmentFlag.AlignRight,
            Qt.AlignmentFlag.AlignRight,
            Qt.AlignmentFlag.AlignCenter,
        )
        for col, align in enumerate(alignments):
            item = self.table.horizontalHeaderItem(col)
            if item is not None:
                item.setTextAlignment(align | Qt.AlignmentFlag.AlignVCenter)

        h_header = self.table.horizontalHeader()
        h_header.setStretchLastSection(False)
        h_header.setMinimumSectionSize(72)
        h_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        h_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        h_header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        h_header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        h_header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        h_header.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 118)
        self.table.setColumnWidth(1, 96)
        self.table.setColumnWidth(5, 100)
        self.table_card.content_layout.addWidget(self.table)

        pager_wrap = QWidget()
        pager_row = QHBoxLayout(pager_wrap)
        pager_row.setContentsMargins(18, 4, 18, 0)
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
        self.page_size_combo.setCurrentIndex(1)
        self.page_size_combo.currentIndexChanged.connect(self._on_page_size_changed)

        self.btn_prev = make_button("上一页", "secondary")
        self.btn_prev.clicked.connect(self._on_prev_page)
        self.page_num_label = QLabel("第 1 / 1 页")
        self.page_num_label.setObjectName("MetricUnit")
        self.page_num_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_num_label.setMinimumWidth(78)
        self.btn_next = make_button("下一页", "secondary")
        self.btn_next.clicked.connect(self._on_next_page)

        pager_row.addWidget(size_lbl)
        pager_row.addWidget(self.page_size_combo)
        pager_row.addWidget(self.btn_prev)
        pager_row.addWidget(self.page_num_label)
        pager_row.addWidget(self.btn_next)
        self.table_card.content_layout.addWidget(pager_wrap)
        self.history_stack.addWidget(self.table_card)

        self.empty_first_card = EmptyStateCard(
            title="还没有饮食记录",
            description="记录早餐、午餐、晚餐与加餐，系统会自动统计每日热量与四餐分布。",
            action_text="+ 记饮食",
            on_action=lambda: self.open_add_dialog(),
            icon_name="utensils",
        )
        self.history_stack.addWidget(self.empty_first_card)

        self.empty_filter_card = EmptyStateCard(
            title="当前筛选条件下暂无饮食记录",
            description="可以调整日期范围或餐次，也可以一键查看全部历史记录。",
            action_text="查看全部记录",
            on_action=self.show_all_history,
            icon_name="utensils",
        )
        self.history_stack.addWidget(self.empty_filter_card)

        layout.addWidget(self.history_stack)
        return view

    # ------------------------------------------------------------------
    # 视图与筛选交互
    # ------------------------------------------------------------------
    def _on_mode_changed(self, mode: str) -> None:
        self._mode = mode
        self.view_stack.setCurrentWidget(
            self.daily_view if mode == "daily" else self.history_view
        )
        self.view_stack.updateGeometry()
        self.refresh_data()

    def set_mode(self, mode: str) -> None:
        """程序化切换按日记录（daily）与历史查询（history）视图。"""
        if mode not in ("daily", "history"):
            return
        self.mode_switch.set_value(mode)
        self._on_mode_changed(mode)

    def _shift_day(self, delta: int) -> None:
        today = self._today_fn()
        candidate = self._selected_day + timedelta(days=delta)
        if candidate > today:
            candidate = today
        self._selected_day = candidate
        self.refresh_data()

    def go_today(self) -> None:
        self._selected_day = self._today_fn()
        self.refresh_data()

    def _set_custom_dates_visible(self, visible: bool) -> None:
        self.start_date_edit.setVisible(visible)
        self.lbl_date_to.setVisible(visible)
        self.end_date_edit.setVisible(visible)

    def _on_range_mode_changed(self, mode: str) -> None:
        self._range_mode = mode
        self._set_custom_dates_visible(mode == "custom")
        if mode == "custom":
            today = self._today_fn()
            if self._custom_end > today:
                self._custom_end = today
            if self._custom_start > self._custom_end:
                self._custom_start = self._custom_end
            self.start_date_edit.blockSignals(True)
            self.end_date_edit.blockSignals(True)
            self.start_date_edit.setDate(_to_qdate(self._custom_start))
            self.end_date_edit.setDate(_to_qdate(self._custom_end))
            self.start_date_edit.blockSignals(False)
            self.end_date_edit.blockSignals(False)
        self._page = 1
        self.refresh_data()

    def _on_custom_date_changed(self) -> None:
        self._custom_start = _from_qdate(self.start_date_edit.date())
        self._custom_end = _from_qdate(self.end_date_edit.date())
        self._page = 1
        self.refresh_data()

    def _on_slot_filter_changed(self) -> None:
        self._history_slot = self.slot_filter.currentData()
        self._page = 1
        self.refresh_data()

    def reset_filters(self) -> None:
        """重置历史查询筛选为默认（近 7 天、全部餐次）。"""
        self._range_mode = "7d"
        self._history_slot = None
        self._page = 1
        self.history_range_seg.set_value("7d")
        self._set_custom_dates_visible(False)
        self.slot_filter.blockSignals(True)
        self.slot_filter.setCurrentIndex(0)
        self.slot_filter.blockSignals(False)
        self.refresh_data()

    def show_all_history(self) -> None:
        """一键查看全部历史饮食记录。"""
        self._range_mode = "all"
        self._history_slot = None
        self._page = 1
        self.history_range_seg.set_value("all")
        self._set_custom_dates_visible(False)
        self.slot_filter.blockSignals(True)
        self.slot_filter.setCurrentIndex(0)
        self.slot_filter.blockSignals(False)
        self.refresh_data()

    def _history_date_bounds(self) -> tuple[date | None, date | None]:
        today = self._today_fn()
        if self._range_mode == "7d":
            return today - timedelta(days=6), today
        if self._range_mode == "30d":
            return today - timedelta(days=29), today
        if self._range_mode == "custom":
            return self._custom_start, self._custom_end
        return None, None

    def _matches_history_filter(self, meal: Meal) -> bool:
        start, end = self._history_date_bounds()
        if start is not None and meal.day < start:
            return False
        if end is not None and meal.day > end:
            return False
        if self._history_slot is not None and meal.slot != self._history_slot:
            return False
        return True

    def _on_page_size_changed(self) -> None:
        size = self.page_size_combo.currentData()
        if isinstance(size, int) and size > 0 and size != self._page_size:
            self._page_size = size
            self._page = 1
            self.refresh_data()

    def _on_prev_page(self) -> None:
        if self._page > 1:
            self._page -= 1
            self.refresh_data()

    def _on_next_page(self) -> None:
        max_page = max(1, math.ceil(self._total / self._page_size))
        if self._page < max_page:
            self._page += 1
            self.refresh_data()

    # ------------------------------------------------------------------
    # 数据加载与渲染
    # ------------------------------------------------------------------
    def _sync_today_rollover(self) -> date:
        today = self._today_fn()
        if today != self._last_today:
            if self._selected_day == self._last_today or self._selected_day > today:
                self._selected_day = today
            self._last_today = today
        return today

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

    def refresh_data(self) -> None:
        """根据当前视图模式刷新按日卡片或历史查询表格。"""
        today = self._sync_today_rollover()
        if self._mode == "daily":
            self._refresh_daily(today)
        else:
            self._refresh_history()
        self.view_stack.updateGeometry()

    def _format_day_button_text(self, day: date, today: date) -> str:
        base = f"{day.year}年{day.month}月{day.day}日"
        if day == today:
            return f" {base} · 今天"
        if day == today - timedelta(days=1):
            return f" {base} · 昨天"
        return f" {base} · {_WEEKDAY_CN[day.weekday()]}"

    def _refresh_daily(self, today: date) -> None:
        self.daily_error_label.setVisible(False)
        self.btn_day_label.setText(self._format_day_button_text(self._selected_day, today))
        self.btn_next_day.setEnabled(self._selected_day < today)

        if self._service is None:
            self.daily_value_label.setText("未记录")
            self.daily_progress.setVisible(False)
            self.daily_goal_label.setText("")
            self.btn_set_goal.setVisible(False)
            for card in self._slot_cards.values():
                card.set_meals([])
            return

        try:
            intake = self._service.daily_intake(self._selected_day)
            day_meals = self._fetch_all_meals_for_day(self._selected_day)
            daily_target = self._service.get_goals().daily_kcal
        except FitPulseError as exc:
            self.daily_error_label.setText(exc.message)
            self.daily_error_label.setVisible(True)
            return

        if intake is None:
            self.daily_value_label.setText("未记录")
            self.daily_value_label.setStyleSheet(
                f"color: {COLORS['text_muted']}; font-size: 22px; font-weight: 700;"
            )
        else:
            self.daily_value_label.setText(f"{intake} kcal")
            self.daily_value_label.setStyleSheet(
                f"color: {COLORS['text_primary']}; font-size: 24px; font-weight: 700;"
            )

        if daily_target is None:
            self.daily_progress.setVisible(False)
            self.daily_goal_label.setText("未设置每日热量目标")
            self.daily_goal_label.setStyleSheet(
                f"color: {COLORS['text_muted']}; font-size: 12px;"
            )
            self.btn_set_goal.setVisible(True)
        else:
            self.btn_set_goal.setVisible(False)
            self.daily_progress.setVisible(True)
            if intake is None:
                self.daily_progress.setValue(0)
                _set_progress_tone(self.daily_progress, "neutral")
                self.daily_goal_label.setText(f"目标 {daily_target} kcal · 待记录")
                self.daily_goal_label.setStyleSheet(
                    f"color: {COLORS['text_muted']}; font-size: 12px; font-weight: 600;"
                )
            else:
                left = daily_target - intake
                pct = min(100, int(round(100.0 * intake / daily_target)))
                self.daily_progress.setValue(100 if left < 0 else pct)
                if left > 0:
                    _set_progress_tone(self.daily_progress, "success")
                    self.daily_goal_label.setText(f"目标 {daily_target} kcal · 剩余 {left} kcal")
                    self.daily_goal_label.setStyleSheet(
                        f"color: {COLORS['success_text']}; font-size: 12px; font-weight: 600;"
                    )
                elif left == 0:
                    _set_progress_tone(self.daily_progress, "success")
                    self.daily_goal_label.setText(f"目标 {daily_target} kcal · 恰好达标")
                    self.daily_goal_label.setStyleSheet(
                        f"color: {COLORS['success_text']}; font-size: 12px; font-weight: 600;"
                    )
                else:
                    over = abs(left)
                    _set_progress_tone(self.daily_progress, "danger")
                    self.daily_goal_label.setText(f"目标 {daily_target} kcal · 超出 {over} kcal")
                    self.daily_goal_label.setStyleSheet(
                        f"color: {COLORS['danger_text']}; font-size: 12px; font-weight: 700;"
                    )

        grouped: dict[Slot, list[Meal]] = {slot: [] for slot in SLOT_ORDER}
        for meal in day_meals:
            grouped[meal.slot].append(meal)
        for slot_key in SLOT_ORDER:
            # 保持录入先后顺序展示
            self._slot_cards[slot_key].set_meals(list(reversed(grouped[slot_key])))

    def _refresh_history(self) -> None:
        self.history_error_label.setVisible(False)
        _set_widget_error(self.start_date_edit, False)
        _set_widget_error(self.end_date_edit, False)

        if self._service is None:
            self.history_stack.setCurrentWidget(self.empty_first_card)
            self.history_stack.updateGeometry()
            return

        start, end = self._history_date_bounds()
        if start is not None and end is not None and start > end:
            _set_widget_error(self.start_date_edit, True)
            _set_widget_error(self.end_date_edit, True)
            self.history_error_label.setText("开始日期不能晚于结束日期，请重新选择日期区间。")
            self.history_error_label.setVisible(True)
            return

        try:
            page_result = self._service.list_meals(
                start=start,
                end=end,
                slot=self._history_slot,
                page=self._page,
                size=self._page_size,
            )
            if page_result.total > 0 and not page_result.items and self._page > 1:
                self._page = max(1, math.ceil(page_result.total / self._page_size))
                page_result = self._service.list_meals(
                    start=start,
                    end=end,
                    slot=self._history_slot,
                    page=self._page,
                    size=self._page_size,
                )
            any_total = (
                page_result.total
                if (start is None and end is None and self._history_slot is None)
                else self._service.list_meals(page=1, size=1).total
            )
        except FitPulseError as exc:
            self.history_error_label.setText(exc.message)
            self.history_error_label.setVisible(True)
            return

        self._total = page_result.total
        self._history_items = list(page_result.items)

        if any_total == 0:
            self.history_stack.setCurrentWidget(self.empty_first_card)
            self.history_stack.updateGeometry()
            return
        if page_result.total == 0:
            self.history_stack.setCurrentWidget(self.empty_filter_card)
            self.history_stack.updateGeometry()
            return

        self._populate_history_table(page_result.items, page_result.total)
        self.history_stack.setCurrentWidget(self.table_card)
        self.history_stack.updateGeometry()

    def _populate_history_table(self, items: list[Meal], total: int) -> None:
        self.table.setRowCount(len(items))
        for row_idx, meal in enumerate(items):
            day_item = QTableWidgetItem(meal.day.isoformat())
            day_item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row_idx, 0, day_item)

            fg, bg, dark_text, _icon = MEAL_COLORS[meal.slot]
            slot_wrap = QWidget()
            slot_wrap.setStyleSheet("background: transparent;")
            slot_layout = QHBoxLayout(slot_wrap)
            slot_layout.setContentsMargins(10, 0, 6, 0)
            slot_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            pill = QLabel(
                f"<span style='color:{fg};'>●</span>&nbsp;&nbsp;{SLOT_LABELS[meal.slot]}"
            )
            pill.setTextFormat(Qt.TextFormat.RichText)
            pill.setStyleSheet(
                f"background-color: {bg}; color: {dark_text}; "
                "border-radius: 10px; padding: 3px 10px; font-size: 12px; font-weight: 600;"
            )
            slot_layout.addWidget(pill)
            self.table.setCellWidget(row_idx, 1, slot_wrap)

            food_item = QTableWidgetItem(meal.food)
            food_item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row_idx, 2, food_item)

            qty_item = QTableWidgetItem(f"{_format_quantity(meal.quantity)} {meal.unit}")
            qty_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row_idx, 3, qty_item)

            kcal_item = QTableWidgetItem(str(meal.kcal))
            kcal_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row_idx, 4, kcal_item)

            actions_wrap = QWidget()
            actions_wrap.setStyleSheet("background: transparent;")
            actions_layout = QHBoxLayout(actions_wrap)
            actions_layout.setContentsMargins(4, 0, 4, 0)
            actions_layout.setSpacing(4)
            actions_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

            btn_edit = make_button("", "ghost")
            btn_edit.setIcon(get_icon("edit", color=COLORS["text_muted"], size=15))
            btn_edit.setIconSize(QSize(15, 15))
            btn_edit.setFixedSize(30, 30)
            btn_edit.setToolTip("编辑")
            btn_edit.clicked.connect(lambda _c=False, m=meal: self.open_edit_dialog(m))

            btn_del = make_button("", "danger_ghost")
            btn_del.setIcon(get_icon("trash", color=COLORS["danger_text"], size=15))
            btn_del.setIconSize(QSize(15, 15))
            btn_del.setFixedSize(30, 30)
            btn_del.setToolTip("删除")
            btn_del.clicked.connect(lambda _c=False, m=meal: self._confirm_delete(m))

            actions_layout.addWidget(btn_edit)
            actions_layout.addWidget(btn_del)
            self.table.setCellWidget(row_idx, 5, actions_wrap)

        header_h = max(38, self.table.horizontalHeader().sizeHint().height())
        self.table.setFixedHeight(header_h + len(items) * 46 + 2)

        max_page = max(1, math.ceil(total / self._page_size))
        self.page_info_label.setText(f"共 {total} 条记录")
        self.page_num_label.setText(f"第 {self._page} / {max_page} 页")
        self.btn_prev.setEnabled(self._page > 1)
        self.btn_next.setEnabled(self._page < max_page)

    def _on_history_row_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._history_items):
            self.open_edit_dialog(self._history_items[row])

    # ------------------------------------------------------------------
    # 新增 / 编辑 / 删除交互
    # ------------------------------------------------------------------
    def _on_slot_add_requested(self, slot_key: str) -> None:
        if slot_key in SLOT_LABELS:
            self.open_add_dialog(slot=slot_key)  # type: ignore[arg-type]

    def open_add_dialog(self, slot: Slot | None = None) -> None:
        """打开新增饮食弹窗；支持预填餐次，供首页快捷按钮与四餐卡片调用。"""
        if self._service is None:
            return
        if not isinstance(slot, str) or slot not in SLOT_LABELS:
            slot = None

        today = self._sync_today_rollover()
        default_day = self._selected_day if self._mode == "daily" else today
        if default_day > today:
            default_day = today

        dlg = MealDialog(
            on_submit=self._service.add_meal,
            default_day=default_day,
            default_slot=slot,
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
            self._after_mutation(dlg.saved_meal, action="更新")
        elif dlg.needs_refresh:
            self.refresh_data()
            self.data_changed.emit()

    def _after_mutation(self, saved: Meal, *, action: str) -> None:
        self.refresh_data()
        self.data_changed.emit()
        slot_name = SLOT_LABELS[saved.slot]
        if self._mode == "daily" and saved.day != self._selected_day:
            self.notify_toast(
                f"已{action} {saved.day.isoformat()} 的{slot_name}「{saved.food}」（非当前查看日期）",
                "info",
            )
        elif self._mode == "history" and not self._matches_history_filter(saved):
            self.notify_toast(
                f"已{action} {saved.day.isoformat()} 的饮食记录（不在当前筛选范围内）",
                "info",
            )
        else:
            self.notify_toast(
                f"已{action}{slot_name}「{saved.food}」· {saved.kcal} kcal",
                "success",
            )

    def _confirm_delete(self, meal: Meal) -> None:
        if self._service is None:
            return
        box = QMessageBox(self)
        box.setWindowTitle("确认删除饮食记录")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText("确定要删除这条饮食记录吗？删除后将立即更新当日热量。")
        box.setInformativeText(
            f"日期：{meal.day.isoformat()}\n"
            f"餐次：{SLOT_LABELS[meal.slot]}\n"
            f"食物：{meal.food}（{_format_quantity(meal.quantity)} {meal.unit}）\n"
            f"热量：{meal.kcal} kcal"
        )
        btn_confirm = box.addButton("确认删除", QMessageBox.ButtonRole.DestructiveRole)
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
                QMessageBox.warning(self, "删除失败", exc.message)
            return

        self.refresh_data()
        self.data_changed.emit()
        self.notify_toast(f"已删除「{meal.food}」", "info")
