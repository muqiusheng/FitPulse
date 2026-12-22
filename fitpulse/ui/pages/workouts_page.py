"""运动记录页：清爽现代筛选、自适应表格与增删改弹窗交互。"""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import date, timedelta
from typing import TYPE_CHECKING

from PySide6.QtCore import QDate, QSize, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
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
from fitpulse.services.facade import FitPulseService

from ..icons import get_icon
from ..theme import COLORS, KIND_COLORS
from ..widgets import (
    CardFrame,
    EmptyStateCard,
    PageHeader,
    SegmentedControl,
    make_button,
    style_table,
)
from .base import BasePage

if TYPE_CHECKING:
    from fitpulse.storage import Database

PAGE_SIZE_OPTIONS: tuple[int, ...] = (10, 20, 50)


def _to_qdate(value: date) -> QDate:
    return QDate(value.year, value.month, value.day)


def _from_qdate(value: QDate) -> date:
    return date(value.year(), value.month(), value.day())


def _format_km(km: float | None) -> str:
    return "—" if km is None else f"{km:.2f}"


def _set_widget_error(widget: QWidget, has_error: bool) -> None:
    widget.setProperty("error", has_error)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


class _AutoHeightStack(QStackedWidget):
    """高度贴合当前可见子页，避免空态或少量数据时出现多余空白。"""

    def sizeHint(self) -> QSize:  # type: ignore[override]
        current = self.currentWidget()
        return current.sizeHint() if current is not None else super().sizeHint()

    def minimumSizeHint(self) -> QSize:  # type: ignore[override]
        current = self.currentWidget()
        return current.minimumSizeHint() if current is not None else super().minimumSizeHint()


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
        self._editing = workout
        self.saved_workout: Workout | None = None
        self.needs_refresh: bool = False
        self._submitting = False

        is_edit = workout is not None
        self.setWindowTitle("编辑运动记录" if is_edit else "记一笔运动")
        self.setModal(True)
        self.setMinimumWidth(450)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)

        title = QLabel("编辑运动记录" if is_edit else "记一笔运动")
        title.setObjectName("SectionTitle")
        subtitle = QLabel(
            "修改后将自动同步至首页进度与统计分析。"
            if is_edit
            else "填写本次运动的日期、类型、时长与热量，距离可按需选填。"
        )
        subtitle.setObjectName("PageSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        self.error_banner = QLabel("")
        self.error_banner.setObjectName("FormError")
        self.error_banner.setWordWrap(True)
        self.error_banner.setVisible(False)
        root.addWidget(self.error_banner)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(12)

        # 1. 日期（允许选任意日期以便验证后端未来日期校验）
        self.date_edit = QDateEdit()
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDate(_to_qdate(workout.day if workout is not None else today))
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

        # 3. 持续时间（默认 30，允许填 0 演示校验）
        self.minutes_spin = QSpinBox()
        self.minutes_spin.setRange(0, 1440)
        self.minutes_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.minutes_spin.setValue(workout.minutes if workout is not None else 30)
        form.addRow("运动时长", self._with_unit(self.minutes_spin, "分钟"))

        # 4. 运动距离（选填，留空为 None；选择健身时温和提示）
        self.km_edit = QLineEdit()
        self.km_edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        if workout is not None and workout.km is not None:
            self.km_edit.setText(f"{workout.km:g}")
        form.addRow("运动距离", self._with_unit(self.km_edit, "km"))

        # 5. 消耗热量（默认 200）
        self.kcal_spin = QSpinBox()
        self.kcal_spin.setRange(0, 20000)
        self.kcal_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.kcal_spin.setValue(workout.kcal if workout is not None else 200)
        form.addRow("消耗热量", self._with_unit(self.kcal_spin, "kcal"))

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
            "day": self.date_edit,
            "kind": self.kind_combo,
            "minutes": self.minutes_spin,
            "km": self.km_edit,
            "kcal": self.kcal_spin,
        }

        self.date_edit.dateChanged.connect(lambda: _set_widget_error(self.date_edit, False))
        self.kind_combo.currentIndexChanged.connect(self._on_kind_changed)
        self.minutes_spin.valueChanged.connect(
            lambda: _set_widget_error(self.minutes_spin, False)
        )
        self.km_edit.textChanged.connect(lambda: _set_widget_error(self.km_edit, False))
        self.kcal_spin.valueChanged.connect(lambda: _set_widget_error(self.kcal_spin, False))

        self._update_km_placeholder()

        QWidget.setTabOrder(self.date_edit, self.kind_combo)
        QWidget.setTabOrder(self.kind_combo, self.minutes_spin)
        QWidget.setTabOrder(self.minutes_spin, self.km_edit)
        QWidget.setTabOrder(self.km_edit, self.kcal_spin)
        QWidget.setTabOrder(self.kcal_spin, self.btn_save)
        QWidget.setTabOrder(self.btn_save, self.btn_cancel)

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

    def _on_kind_changed(self) -> None:
        _set_widget_error(self.kind_combo, False)
        self._update_km_placeholder()

    def _update_km_placeholder(self) -> None:
        if self.kind_combo.currentData() == "gym":
            self.km_edit.setPlaceholderText("选填，留空即可")
        else:
            self.km_edit.setPlaceholderText("选填，留空表示未记录")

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
            if isinstance(target, (QLineEdit, QSpinBox)):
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

        return WorkoutInput(
            day=_from_qdate(self.date_edit.date()),
            kind=self.kind_combo.currentData(),
            minutes=self.minutes_spin.value(),
            km=km_value,
            kcal=self.kcal_spin.value(),
        )

    def _handle_save(self) -> None:
        if self._submitting:
            return
        self._submitting = True
        self._clear_errors()
        original_text = self.btn_save.text()
        self.btn_save.setEnabled(False)
        self.btn_cancel.setEnabled(False)
        self.btn_save.setText("保存中...")
        try:
            payload = self._parse_input()
            self.saved_workout = self._on_submit(payload)
        except FitPulseError as err:
            if err.code == NOT_FOUND:
                self.needs_refresh = True
                QMessageBox.warning(self, "记录不存在", err.message)
                self.reject()
                return
            self._show_error(err.message, err.field)
            return
        finally:
            self._submitting = False
            self.btn_save.setText(original_text)
            self.btn_save.setEnabled(True)
            self.btn_cancel.setEnabled(True)

        self.accept()


class WorkoutsPage(BasePage):
    """运动记录管理页面。"""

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
        self._page = 1
        self._size = 20
        self._total = 0
        self._range_mode: str = "7d"
        self._custom_start: date = today - timedelta(days=6)
        self._custom_end: date = today
        self._active_kind: Kind | None = None
        self._current_items: list[Workout] = []

        self._build_ui()
        self.refresh_data()

    def set_database(self, db: Database | None) -> None:
        super().set_database(db)
        self._service = (
            FitPulseService(db, today_fn=self._today_fn) if db is not None else None
        )
        self._page = 1
        self._total = 0
        self._current_items = []
        self._range_mode = "7d"
        self._active_kind = None
        self.range_seg.set_value("7d")
        self._set_custom_dates_visible(False)
        self.kind_filter_combo.blockSignals(True)
        self.kind_filter_combo.setCurrentIndex(0)
        self.kind_filter_combo.blockSignals(False)
        self.btn_add.setEnabled(self._service is not None)

    def _build_ui(self) -> None:
        # 1. 顶部页眉
        header = PageHeader(
            title="运动记录",
            subtitle="记录跑步、步行、骑行、游泳与健身明细，轻松回顾近期节奏",
        )
        self.btn_add = make_button("+ 记运动", "primary", icon_name="activity")
        self.btn_add.setEnabled(self._service is not None)
        self.btn_add.clicked.connect(lambda _c=False: self.open_add_dialog())
        header.add_action(self.btn_add)
        self.body_layout.addWidget(header)

        # 2. 简洁单行筛选卡片（默认近 7 天，即时生效）
        filter_card = CardFrame(padding=(16, 12, 16, 12), spacing=10)
        filter_row = QHBoxLayout()
        filter_row.setSpacing(10)

        self.range_seg = SegmentedControl(
            [
                ("7d", "近 7 天"),
                ("today", "今天"),
                ("30d", "近 30 天"),
                ("all", "全部"),
                ("custom", "自定义"),
            ],
            default="7d",
        )
        self.range_seg.changed.connect(self._on_range_mode_changed)

        self.start_date_edit = QDateEdit(_to_qdate(self._custom_start))
        self.start_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.start_date_edit.setCalendarPopup(True)
        self.start_date_edit.setMinimumWidth(128)
        self.start_date_edit.dateChanged.connect(self._on_custom_date_changed)

        self.lbl_to = QLabel("至")
        self.lbl_to.setObjectName("MetricUnit")

        self.end_date_edit = QDateEdit(_to_qdate(self._custom_end))
        self.end_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.end_date_edit.setCalendarPopup(True)
        self.end_date_edit.setMinimumWidth(128)
        self.end_date_edit.dateChanged.connect(self._on_custom_date_changed)

        self._set_custom_dates_visible(False)

        self.kind_filter_combo = QComboBox()
        self.kind_filter_combo.setMinimumWidth(112)
        self.kind_filter_combo.addItem("全部类型", None)
        for kind_key, label in KIND_LABELS.items():
            self.kind_filter_combo.addItem(label, kind_key)
        self.kind_filter_combo.currentIndexChanged.connect(self._on_kind_filter_changed)

        self.btn_reset = make_button("重置", "ghost")
        self.btn_reset.clicked.connect(self.reset_filters)

        filter_row.addWidget(self.range_seg)
        filter_row.addWidget(self.start_date_edit)
        filter_row.addWidget(self.lbl_to)
        filter_row.addWidget(self.end_date_edit)
        filter_row.addStretch(1)
        filter_row.addWidget(self.kind_filter_combo)
        filter_row.addWidget(self.btn_reset)
        filter_card.content_layout.addLayout(filter_row)

        self.filter_error_label = QLabel("")
        self.filter_error_label.setObjectName("FormError")
        self.filter_error_label.setWordWrap(True)
        self.filter_error_label.setVisible(False)
        filter_card.content_layout.addWidget(self.filter_error_label)

        self.body_layout.addWidget(filter_card)

        # 3. 轻量统计条（清晰区分总计与本页，避免满屏胶囊徽章）
        self.summary_label = QLabel("共 0 条记录")
        self.summary_label.setStyleSheet(
            f"color: {COLORS['text_secondary']}; font-size: 13px; font-weight: 600; "
            "padding-left: 2px;"
        )
        self.body_layout.addWidget(self.summary_label)

        # 4. 数据展示堆叠区（空库 / 筛选无结果 / 表格卡片）
        self.content_stack = _AutoHeightStack()

        self.empty_db_card = EmptyStateCard(
            title="还没有运动记录",
            description="点击下方按钮记下你的第一笔运动，支持跑步、步行、骑行、游泳与健身。",
            action_text="+ 记运动",
            on_action=lambda: self.open_add_dialog(),
            icon_name="activity",
        )
        self.empty_filter_card = EmptyStateCard(
            title="当前筛选条件下暂无记录",
            description="可以调整日期范围或运动类型，也可以一键查看全部历史记录。",
            action_text="查看全部记录",
            on_action=self.show_all_records,
            icon_name="activity",
        )

        self.table_card = CardFrame(padding=(0, 0, 0, 12), spacing=8)
        self._build_table_area()

        self.content_stack.addWidget(self.empty_db_card)
        self.content_stack.addWidget(self.empty_filter_card)
        self.content_stack.addWidget(self.table_card)
        self.body_layout.addWidget(self.content_stack)
        self.body_layout.addStretch(1)

    def _build_table_area(self) -> None:
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["日期", "运动类型", "时长 (分钟)", "距离 (km)", "消耗 (kcal)", "操作"]
        )
        style_table(self.table, row_height=46)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.cellDoubleClicked.connect(self._on_row_double_clicked)

        alignments = (
            Qt.AlignmentFlag.AlignLeft,
            Qt.AlignmentFlag.AlignLeft,
            Qt.AlignmentFlag.AlignRight,
            Qt.AlignmentFlag.AlignRight,
            Qt.AlignmentFlag.AlignRight,
            Qt.AlignmentFlag.AlignCenter,
        )
        for col, align in enumerate(alignments):
            item = self.table.horizontalHeaderItem(col)
            if item is not None:
                item.setTextAlignment(align | Qt.AlignmentFlag.AlignVCenter)

        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(76)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 124)
        self.table.setColumnWidth(5, 112)

        self.table_card.content_layout.addWidget(self.table)

        # 紧凑分页栏
        pager_wrap = QWidget()
        pager_row = QHBoxLayout(pager_wrap)
        pager_row.setContentsMargins(18, 4, 18, 0)
        pager_row.setSpacing(10)

        lbl_size = QLabel("每页")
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
        self.btn_prev_page.clicked.connect(self._go_prev_page)

        self.page_info_label = QLabel("第 1 / 1 页")
        self.page_info_label.setObjectName("MetricUnit")
        self.page_info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_info_label.setMinimumWidth(78)

        self.btn_next_page = make_button("下一页", "secondary")
        self.btn_next_page.clicked.connect(self._go_next_page)

        pager_row.addWidget(lbl_size)
        pager_row.addWidget(self.page_size_combo)
        pager_row.addStretch(1)
        pager_row.addWidget(self.btn_prev_page)
        pager_row.addWidget(self.page_info_label)
        pager_row.addWidget(self.btn_next_page)
        self.table_card.content_layout.addWidget(pager_wrap)

    # ------------------------------------------------------------------
    # 筛选与分页交互
    # ------------------------------------------------------------------
    def _set_custom_dates_visible(self, visible: bool) -> None:
        self.start_date_edit.setVisible(visible)
        self.lbl_to.setVisible(visible)
        self.end_date_edit.setVisible(visible)

    def _active_date_bounds(self) -> tuple[date | None, date | None]:
        today = self._today_fn()
        if self._range_mode == "today":
            return today, today
        if self._range_mode == "7d":
            return today - timedelta(days=6), today
        if self._range_mode == "30d":
            return today - timedelta(days=29), today
        if self._range_mode == "custom":
            return self._custom_start, self._custom_end
        return None, None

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

    def _on_kind_filter_changed(self) -> None:
        self._active_kind = self.kind_filter_combo.currentData()
        self._page = 1
        self.refresh_data()

    def reset_filters(self) -> None:
        """重置为默认筛选（近 7 天、全部类型）。"""
        self._range_mode = "7d"
        self._active_kind = None
        self._page = 1
        self.range_seg.set_value("7d")
        self._set_custom_dates_visible(False)
        self.kind_filter_combo.blockSignals(True)
        self.kind_filter_combo.setCurrentIndex(0)
        self.kind_filter_combo.blockSignals(False)
        self.refresh_data()

    def show_all_records(self) -> None:
        """一键查看全部历史运动记录。"""
        self._range_mode = "all"
        self._active_kind = None
        self._page = 1
        self.range_seg.set_value("all")
        self._set_custom_dates_visible(False)
        self.kind_filter_combo.blockSignals(True)
        self.kind_filter_combo.setCurrentIndex(0)
        self.kind_filter_combo.blockSignals(False)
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
        start, end = self._active_date_bounds()
        if start is not None and workout.day < start:
            return False
        if end is not None and workout.day > end:
            return False
        if self._active_kind is not None and workout.kind != self._active_kind:
            return False
        return True

    def _clear_filter_error(self) -> None:
        self.filter_error_label.setVisible(False)
        _set_widget_error(self.start_date_edit, False)
        _set_widget_error(self.end_date_edit, False)

    # ------------------------------------------------------------------
    # 数据加载与渲染
    # ------------------------------------------------------------------
    def _sync_filter_widgets(self) -> None:
        """确保切页返回后界面筛选控件与缓存状态严格一致。"""
        if self.range_seg.value() != self._range_mode:
            self.range_seg.set_value(self._range_mode)
        self._set_custom_dates_visible(self._range_mode == "custom")
        idx = self.kind_filter_combo.findData(self._active_kind)
        if idx >= 0 and self.kind_filter_combo.currentIndex() != idx:
            self.kind_filter_combo.blockSignals(True)
            self.kind_filter_combo.setCurrentIndex(idx)
            self.kind_filter_combo.blockSignals(False)

    def refresh_data(self) -> None:
        """按当前筛选条件拉取运动记录并刷新摘要、表格或空态。"""
        self._sync_filter_widgets()
        self._clear_filter_error()

        if self._service is None:
            self._update_summary(Page(items=[], total=0))
            self.content_stack.setCurrentWidget(self.empty_db_card)
            self.content_stack.updateGeometry()
            return

        start, end = self._active_date_bounds()
        if start is not None and end is not None and start > end:
            _set_widget_error(self.start_date_edit, True)
            _set_widget_error(self.end_date_edit, True)
            self.filter_error_label.setText("开始日期不能晚于结束日期，请重新选择日期区间。")
            self.filter_error_label.setVisible(True)
            return

        try:
            page_result = self._service.list_workouts(
                start=start,
                end=end,
                kind=self._active_kind,
                page=self._page,
                size=self._size,
            )
            if page_result.total > 0 and not page_result.items and self._page > 1:
                self._page = max(1, math.ceil(page_result.total / self._size))
                page_result = self._service.list_workouts(
                    start=start,
                    end=end,
                    kind=self._active_kind,
                    page=self._page,
                    size=self._size,
                )
            has_any_records = (
                page_result.total > 0
                or self._service.list_workouts(page=1, size=1).total > 0
            )
        except FitPulseError as err:
            self.filter_error_label.setText(err.message)
            self.filter_error_label.setVisible(True)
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
        self.content_stack.updateGeometry()

    def _update_summary(self, page_result: Page[Workout]) -> None:
        total = page_result.total
        total_pages = max(1, math.ceil(total / self._size))
        current_page = min(self._page, total_pages)

        if total == 0:
            self.summary_label.setText("共 0 条记录")
        else:
            page_minutes = sum(w.minutes for w in page_result.items)
            page_kcal = sum(w.kcal for w in page_result.items)
            if total <= self._size:
                self.summary_label.setText(
                    f"共 {total} 条记录 · 累计 {page_minutes} 分钟 · {page_kcal} kcal"
                )
            else:
                self.summary_label.setText(
                    f"共 {total} 条记录 · 本页 {len(page_result.items)} 条"
                    f"（累计 {page_minutes} 分钟 · {page_kcal} kcal）"
                )

        self.page_info_label.setText(f"第 {current_page} / {total_pages} 页")
        self.btn_prev_page.setEnabled(current_page > 1 and total > 0)
        self.btn_next_page.setEnabled(current_page < total_pages and total > 0)

    def _populate_table(self, items: list[Workout]) -> None:
        self.table.setRowCount(len(items))
        for row_idx, workout in enumerate(items):
            day_item = QTableWidgetItem(workout.day.isoformat())
            day_item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row_idx, 0, day_item)

            fg, bg, dark_text = KIND_COLORS.get(
                workout.kind, (COLORS["primary"], COLORS["primary_soft"], COLORS["primary_hover"])
            )
            kind_wrap = QWidget()
            kind_wrap.setStyleSheet("background: transparent;")
            kind_layout = QHBoxLayout(kind_wrap)
            kind_layout.setContentsMargins(10, 0, 6, 0)
            kind_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            pill = QLabel(
                f"<span style='color:{fg};'>●</span>&nbsp;&nbsp;"
                f"{KIND_LABELS.get(workout.kind, workout.kind)}"
            )
            pill.setTextFormat(Qt.TextFormat.RichText)
            pill.setStyleSheet(
                f"background-color: {bg}; color: {dark_text}; "
                "border-radius: 10px; padding: 3px 10px; font-size: 12px; font-weight: 600;"
            )
            kind_layout.addWidget(pill)
            self.table.setCellWidget(row_idx, 1, kind_wrap)

            min_item = QTableWidgetItem(str(workout.minutes))
            min_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row_idx, 2, min_item)

            km_item = QTableWidgetItem(_format_km(workout.km))
            km_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row_idx, 3, km_item)

            kcal_item = QTableWidgetItem(str(workout.kcal))
            kcal_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row_idx, 4, kcal_item)

            action_wrap = QWidget()
            action_wrap.setStyleSheet("background: transparent;")
            action_layout = QHBoxLayout(action_wrap)
            action_layout.setContentsMargins(4, 0, 4, 0)
            action_layout.setSpacing(4)
            action_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

            btn_edit = make_button("", "ghost")
            btn_edit.setIcon(get_icon("edit", color=COLORS["text_muted"], size=15))
            btn_edit.setIconSize(QSize(15, 15))
            btn_edit.setFixedSize(30, 30)
            btn_edit.setToolTip("编辑")
            btn_edit.clicked.connect(lambda _c=False, w=workout: self.open_edit_dialog(w))

            btn_del = make_button("", "danger_ghost")
            btn_del.setIcon(get_icon("trash", color=COLORS["danger_text"], size=15))
            btn_del.setIconSize(QSize(15, 15))
            btn_del.setFixedSize(30, 30)
            btn_del.setToolTip("删除")
            btn_del.clicked.connect(
                lambda _c=False, w=workout: self.confirm_delete_workout(w)
            )

            action_layout.addWidget(btn_edit)
            action_layout.addWidget(btn_del)
            self.table.setCellWidget(row_idx, 5, action_wrap)

        header_h = max(38, self.table.horizontalHeader().sizeHint().height())
        self.table.setFixedHeight(header_h + len(items) * 46 + 2)

    def _on_row_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._current_items):
            self.open_edit_dialog(self._current_items[row])

    # ------------------------------------------------------------------
    # 新增 / 编辑 / 删除交互
    # ------------------------------------------------------------------
    def open_add_dialog(self) -> None:
        """打开新增运动弹窗，保存后刷新列表并通过 Toast 反馈。"""
        if self._service is None:
            return
        dialog = WorkoutDialog(
            on_submit=self._service.add_workout,
            today=self._today_fn(),
            parent=self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.saved_workout is not None:
            self._after_mutation(dialog.saved_workout, action="保存")

    def open_edit_dialog(self, workout: Workout) -> None:
        """打开编辑运动弹窗，保存后刷新列表并通过 Toast 反馈。"""
        if self._service is None:
            return
        dialog = WorkoutDialog(
            on_submit=lambda payload: self._service.update_workout(workout.id, payload),  # type: ignore[union-attr]
            today=self._today_fn(),
            workout=workout,
            parent=self,
        )
        result = dialog.exec()
        if result == QDialog.DialogCode.Accepted and dialog.saved_workout is not None:
            self._after_mutation(dialog.saved_workout, action="更新")
        elif dialog.needs_refresh:
            self.refresh_data()
            self.data_changed.emit()

    def _after_mutation(self, saved: Workout, *, action: str) -> None:
        self.refresh_data()
        self.data_changed.emit()
        kind_label = KIND_LABELS.get(saved.kind, saved.kind)
        if self._matches_active_filters(saved):
            self.notify_toast(
                f"已{action}{kind_label}记录 · {saved.minutes} 分钟 / {saved.kcal} kcal",
                "success",
            )
        else:
            self.notify_toast(
                f"已{action} {saved.day.isoformat()} 的运动记录（不在当前筛选范围内）",
                "info",
            )

    def confirm_delete_workout(self, workout: Workout) -> None:
        """删除前展示摘要确认框，确认后删除并同步刷新。"""
        if self._service is None:
            return
        kind_label = KIND_LABELS.get(workout.kind, workout.kind)
        km_display = f"{_format_km(workout.km)} km" if workout.km is not None else "未填写"

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("确认删除运动记录")
        box.setText("确定要删除这条运动记录吗？删除后将无法恢复。")
        box.setInformativeText(
            f"日期：{workout.day.isoformat()}\n"
            f"运动类型：{kind_label}\n"
            f"运动时长：{workout.minutes} 分钟\n"
            f"运动距离：{km_display}\n"
            f"消耗热量：{workout.kcal} kcal"
        )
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
                QMessageBox.information(self, "记录已不存在", err.message)
                self.refresh_data()
                self.data_changed.emit()
            else:
                QMessageBox.warning(self, "删除失败", err.message)
            return

        self.refresh_data()
        self.data_changed.emit()
        self.notify_toast(f"已删除 {workout.day.isoformat()} 的{kind_label}记录", "info")
