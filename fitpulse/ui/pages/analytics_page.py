"""数据统计分析页：时间区间选择、关键摘要卡片与 6 维度中文可视化图表。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from typing import TYPE_CHECKING

import matplotlib.dates as mdates
from matplotlib.patches import FancyBboxPatch, Patch
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QDateEdit,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from fitpulse.models import (
    INVALID_INPUT,
    KIND_LABELS,
    SLOT_LABELS,
    Analysis,
    FitPulseError,
    Kind,
    Slot,
    Weight,
)
from fitpulse.services.analytics import AnalyticsService

from ..charts import MplCanvas
from ..theme import COLORS
from ..widgets import CardFrame, MetricCard, PageHeader, StatusBadge, make_button
from .base import BasePage

if TYPE_CHECKING:
    from fitpulse.storage import Database

_KIND_COLORS: tuple[str, ...] = (
    "#0D9488",
    "#14B8A6",
    "#2DD4BF",
    "#5EEAD4",
    "#99F6E4",
)

_MEAL_COLORS: dict[Slot, str] = {
    "breakfast": "#0D9488",
    "lunch": "#F59E0B",
    "dinner": "#3B82F6",
    "snack": "#8B5CF6",
}

_WEEKDAY_LABELS: tuple[str, ...] = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def _to_qdate(value: date) -> QDate:
    return QDate(value.year, value.month, value.day)


def _from_qdate(value: QDate) -> date:
    return date(value.year(), value.month(), value.day())


def _set_widget_error(widget: QWidget, has_error: bool) -> None:
    widget.setProperty("error", has_error)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def _style_clean_axes(ax, *, grid_axis: str = "y") -> None:
    """统一图表坐标轴的极简浅色风格。"""
    ax.set_facecolor(COLORS["bg_surface"])
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(COLORS["border_strong"])
    ax.spines["bottom"].set_color(COLORS["border_strong"])
    if grid_axis in ("x", "y", "both"):
        ax.grid(
            True,
            axis=grid_axis,
            linestyle="--",
            linewidth=0.8,
            color=COLORS["border"],
            alpha=0.9,
        )
        ax.set_axisbelow(True)


def _format_date_axis(ax, start: date, end: date, points: list[date] | None = None) -> None:
    """智能设置日期横轴刻度，避免中文与日期标签在窄屏或 125% 缩放下拥挤重叠。"""
    include_year = start.year != end.year
    fmt = "%y-%m-%d" if include_year else "%m-%d"

    if points is not None and 1 <= len(points) <= 6:
        ax.set_xticks([mdates.date2num(d) for d in points])
    else:
        span_days = (end - start).days
        if span_days <= 6:
            all_days = [start + timedelta(days=i) for i in range(span_days + 1)]
            ax.set_xticks([mdates.date2num(d) for d in all_days])
        else:
            locator = mdates.AutoDateLocator(minticks=3, maxticks=6)
            ax.xaxis.set_major_locator(locator)

    ax.xaxis.set_major_formatter(mdates.DateFormatter(fmt))
    ax.tick_params(axis="x", labelsize=8.5)
    ax.tick_params(axis="y", labelsize=8.5)


class _ChartEmptyPanel(QFrame):
    """图表卡片内部的轻量友好空态面板。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setStyleSheet(
            f"background-color: {COLORS['bg_subtle']}; "
            f"border: 1px dashed {COLORS['border_strong']}; "
            "border-radius: 10px;"
        )
        self.setMinimumHeight(250)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 24, 20, 24)
        layout.setSpacing(8)
        layout.addStretch(1)

        badge_row = QHBoxLayout()
        badge_row.addStretch(1)
        self.badge = StatusBadge("暂无数据", "neutral")
        badge_row.addWidget(self.badge)
        badge_row.addStretch(1)
        layout.addLayout(badge_row)

        self.title_label = QLabel("当前区间暂无可视化数据")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setStyleSheet(
            f"color: {COLORS['text_primary']}; font-size: 14px; font-weight: 600; "
            "border: none; background: transparent;"
        )
        layout.addWidget(self.title_label)

        self.desc_label = QLabel("")
        self.desc_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.desc_label.setWordWrap(True)
        self.desc_label.setStyleSheet(
            f"color: {COLORS['text_muted']}; font-size: 12px; "
            "border: none; background: transparent;"
        )
        layout.addWidget(self.desc_label)
        layout.addStretch(1)

    def set_content(self, title: str, description: str, badge_text: str = "暂无数据") -> None:
        self.badge.setText(badge_text)
        self.title_label.setText(title)
        self.desc_label.setText(description)


class _ChartCard(CardFrame):
    """统一的统计图表卡片：标题 + 状态徽章 + 人话文字摘要 + 图表/空态视图。"""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent, padding=(18, 16, 18, 16), spacing=10)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        header = QHBoxLayout()
        header.setSpacing(8)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("SectionTitle")
        self.badge = StatusBadge("待统计", "neutral")
        header.addWidget(self.title_label)
        header.addStretch(1)
        header.addWidget(self.badge)
        self.content_layout.addLayout(header)

        self.summary_label = QLabel("")
        self.summary_label.setObjectName("PageSubtitle")
        self.summary_label.setWordWrap(True)
        self.summary_label.setMinimumHeight(34)
        self.content_layout.addWidget(self.summary_label)

        self.stack = QStackedWidget()

        chart_wrap = QWidget()
        chart_layout = QVBoxLayout(chart_wrap)
        chart_layout.setContentsMargins(0, 0, 0, 0)
        chart_layout.setSpacing(6)

        self.canvas = MplCanvas(width=5.2, height=2.75, dpi=100)
        self.canvas.setMinimumHeight(250)
        self.canvas.setMaximumHeight(270)
        chart_layout.addWidget(self.canvas)

        self.footer_note = QLabel("")
        self.footer_note.setWordWrap(True)
        self.footer_note.setStyleSheet(
            f"color: {COLORS['info_text']}; background-color: {COLORS['info_bg']}; "
            "border-radius: 8px; padding: 6px 10px; font-size: 12px;"
        )
        self.footer_note.setVisible(False)
        chart_layout.addWidget(self.footer_note)

        self.empty_panel = _ChartEmptyPanel()

        self.stack.addWidget(chart_wrap)        # index 0
        self.stack.addWidget(self.empty_panel)  # index 1
        self.content_layout.addWidget(self.stack)

    def set_header_info(self, *, summary: str, badge_text: str, badge_tone: str) -> None:
        self.summary_label.setText(summary)
        self.badge.setText(badge_text)
        self.badge.set_tone(badge_tone)

    def show_empty(self, *, title: str, description: str, badge_text: str = "暂无数据") -> None:
        self.footer_note.setVisible(False)
        self.empty_panel.set_content(title, description, badge_text)
        self.stack.setCurrentIndex(1)

    def show_chart(self, *, footer_note: str = "") -> None:
        self.footer_note.setText(footer_note)
        self.footer_note.setVisible(bool(footer_note))
        self.stack.setCurrentIndex(0)


class AnalyticsPage(BasePage):
    """数据统计与 6 项可视化分析页面。"""

    def __init__(
        self,
        db: Database | None = None,
        parent: QWidget | None = None,
        *,
        today_fn: Callable[[], date] = date.today,
    ) -> None:
        super().__init__(db=db, parent=parent)
        self._today_fn = today_fn
        self.service: AnalyticsService | None = (
            AnalyticsService(db, today_fn=today_fn) if db is not None else None
        )
        self._preset_mode: str = "7d"
        self._syncing_dates: bool = False
        self._last_analysis: Analysis | None = None
        self._last_active_days: list[date] = []
        self._last_range: tuple[date, date] | None = None

        self._build_ui()
        self._apply_preset("7d", trigger_refresh=False)
        self.refresh_data()

    def _build_ui(self) -> None:
        # 1. 页面页眉
        header = PageHeader(
            title="数据统计分析",
            subtitle="从活跃频率、训练构成、跑步配速、每日摄入、餐次占比与体重趋势 6 个维度洞察健康规律",
        )
        self.range_span_badge = StatusBadge("最近 7 天 · 共 7 天", "info")
        header.add_action(self.range_span_badge)
        self.body_layout.addWidget(header)

        # 2. 顶部区间工具栏卡片
        toolbar_card = CardFrame(padding=(18, 14, 18, 14), spacing=10)
        toolbar_row = QHBoxLayout()
        toolbar_row.setSpacing(10)

        self._preset_group = QButtonGroup(self)
        self._preset_group.setExclusive(True)

        self.btn_preset_7d = self._make_preset_button("最近 7 天", "7d")
        self.btn_preset_30d = self._make_preset_button("最近 30 天", "30d")
        self.btn_preset_custom = self._make_preset_button("自定义", "custom")

        toolbar_row.addWidget(self.btn_preset_7d)
        toolbar_row.addWidget(self.btn_preset_30d)
        toolbar_row.addWidget(self.btn_preset_custom)
        toolbar_row.addStretch(1)

        lbl_start = QLabel("开始")
        lbl_start.setObjectName("MetricTitle")
        self.start_date_edit = QDateEdit()
        self.start_date_edit.setCalendarPopup(True)
        self.start_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.start_date_edit.setMinimumWidth(128)

        lbl_end = QLabel("至")
        lbl_end.setObjectName("MetricTitle")
        self.end_date_edit = QDateEdit()
        self.end_date_edit.setCalendarPopup(True)
        self.end_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.end_date_edit.setMinimumWidth(128)

        self.btn_analyze = make_button("生成分析", "primary")
        self.btn_analyze.clicked.connect(self.refresh_data)

        toolbar_row.addWidget(lbl_start)
        toolbar_row.addWidget(self.start_date_edit)
        toolbar_row.addWidget(lbl_end)
        toolbar_row.addWidget(self.end_date_edit)
        toolbar_row.addSpacing(4)
        toolbar_row.addWidget(self.btn_analyze)
        toolbar_card.content_layout.addLayout(toolbar_row)

        self.error_banner = QLabel("")
        self.error_banner.setWordWrap(True)
        self.error_banner.setStyleSheet(
            f"color: {COLORS['danger_text']}; background-color: {COLORS['danger_bg']}; "
            "border: 1px solid #FECACA; border-radius: 8px; padding: 8px 12px; font-size: 12px;"
        )
        self.error_banner.setVisible(False)
        toolbar_card.content_layout.addWidget(self.error_banner)
        self.body_layout.addWidget(toolbar_card)

        self.start_date_edit.dateChanged.connect(self._on_manual_date_changed)
        self.end_date_edit.dateChanged.connect(self._on_manual_date_changed)

        # 3. 顶部 4 张轻指标摘要卡
        summary_row = QHBoxLayout()
        summary_row.setSpacing(14)

        self.card_active = MetricCard(
            title="运动活跃比例",
            value="0.0%",
            hint="区间内暂无运动记录",
            badge_text="待运动",
            badge_tone="neutral",
        )
        self.card_minutes = MetricCard(
            title="区间总运动时长",
            value="0",
            unit="分钟",
            hint="暂无运动时长记录",
            badge_text="暂无记录",
            badge_tone="neutral",
        )
        self.card_intake = MetricCard(
            title="有记录日均摄入",
            value="暂无记录",
            hint="区间内暂无饮食记录",
            badge_text="待记录",
            badge_tone="neutral",
        )
        self.card_weight = MetricCard(
            title="区间体重变化",
            value="暂无称重",
            hint="区间内暂无体重测量",
            badge_text="待记录",
            badge_tone="neutral",
        )

        summary_row.addWidget(self.card_active, 1)
        summary_row.addWidget(self.card_minutes, 1)
        summary_row.addWidget(self.card_intake, 1)
        summary_row.addWidget(self.card_weight, 1)
        self.body_layout.addLayout(summary_row)

        # 4. 6 张可视化图表卡片（2 列 × 3 行网格）
        charts_grid = QGridLayout()
        charts_grid.setHorizontalSpacing(16)
        charts_grid.setVerticalSpacing(16)
        charts_grid.setColumnStretch(0, 1)
        charts_grid.setColumnStretch(1, 1)

        self.chart_active = _ChartCard("1. 运动活跃频率")
        self.chart_minutes = _ChartCard("2. 训练项目时长分布")
        self.chart_pace = _ChartCard("3. 跑步配速变化趋势")
        self.chart_intake = _ChartCard("4. 每日饮食热量摄入")
        self.chart_meal_pct = _ChartCard("5. 餐次热量占比构成")
        self.chart_weight = _ChartCard("6. 体重变化趋势")

        charts_grid.addWidget(self.chart_active, 0, 0)
        charts_grid.addWidget(self.chart_minutes, 0, 1)
        charts_grid.addWidget(self.chart_pace, 1, 0)
        charts_grid.addWidget(self.chart_intake, 1, 1)
        charts_grid.addWidget(self.chart_meal_pct, 2, 0)
        charts_grid.addWidget(self.chart_weight, 2, 1)

        self.body_layout.addLayout(charts_grid)
        self.body_layout.addStretch(1)

        # 键盘 Tab 顺序
        self.setTabOrder(self.btn_preset_7d, self.btn_preset_30d)
        self.setTabOrder(self.btn_preset_30d, self.btn_preset_custom)
        self.setTabOrder(self.btn_preset_custom, self.start_date_edit)
        self.setTabOrder(self.start_date_edit, self.end_date_edit)
        self.setTabOrder(self.end_date_edit, self.btn_analyze)

    def _make_preset_button(self, text: str, mode: str) -> QPushButton:
        btn = QPushButton(text)
        btn.setCheckable(True)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {COLORS['bg_surface']};
                color: {COLORS['text_secondary']};
                border: 1px solid {COLORS['border_strong']};
                border-radius: 9px;
                padding: 7px 14px;
                font-size: 13px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: {COLORS['bg_hover']};
                color: {COLORS['primary_hover']};
                border-color: {COLORS['primary']};
            }}
            QPushButton:checked {{
                background-color: {COLORS['primary_soft']};
                color: {COLORS['primary_hover']};
                border: 1px solid {COLORS['primary']};
            }}
            QPushButton:focus {{
                border: 2px solid {COLORS['primary_focus']};
            }}
            """
        )
        btn.clicked.connect(lambda _checked=False, target=mode: self._on_preset_clicked(target))
        self._preset_group.addButton(btn)
        return btn

    def _on_preset_clicked(self, mode: str) -> None:
        if mode == "custom":
            self._preset_mode = "custom"
            self.btn_preset_custom.setChecked(True)
            self.start_date_edit.setFocus()
            return
        self._apply_preset(mode, trigger_refresh=True)

    def _apply_preset(self, mode: str, *, trigger_refresh: bool) -> None:
        today = self._today_fn()
        self._preset_mode = mode
        if mode == "7d":
            start = today - timedelta(days=6)
            end = today
            self.btn_preset_7d.setChecked(True)
        elif mode == "30d":
            start = today - timedelta(days=29)
            end = today
            self.btn_preset_30d.setChecked(True)
        else:
            self.btn_preset_custom.setChecked(True)
            return

        self._syncing_dates = True
        try:
            self.start_date_edit.setDate(_to_qdate(start))
            self.end_date_edit.setDate(_to_qdate(end))
        finally:
            self._syncing_dates = False

        if trigger_refresh:
            self.refresh_data()

    def _on_manual_date_changed(self) -> None:
        if self._syncing_dates:
            return
        self._preset_mode = "custom"
        self.btn_preset_custom.setChecked(True)
        self._clear_error()

    def set_date_range(
        self,
        start: date,
        end: date,
        *,
        trigger_refresh: bool = True,
    ) -> None:
        """程序化设置自定义分析区间并按需刷新图表。"""
        self._syncing_dates = True
        try:
            self.start_date_edit.setDate(_to_qdate(start))
            self.end_date_edit.setDate(_to_qdate(end))
        finally:
            self._syncing_dates = False
        self._preset_mode = "custom"
        self.btn_preset_custom.setChecked(True)
        if trigger_refresh:
            self.refresh_data()

    def current_range(self) -> tuple[date, date]:
        """返回当前界面选择的起止日期。"""
        return (
            _from_qdate(self.start_date_edit.date()),
            _from_qdate(self.end_date_edit.date()),
        )

    def _clear_error(self) -> None:
        _set_widget_error(self.start_date_edit, False)
        _set_widget_error(self.end_date_edit, False)
        self.error_banner.setVisible(False)
        self.error_banner.setText("")

    def _show_error(self, message: str, field: str | None = None) -> None:
        self._clear_error()
        self.error_banner.setText(f"无法生成分析：{message}")
        self.error_banner.setVisible(True)
        if field == "start":
            _set_widget_error(self.start_date_edit, True)
            self.start_date_edit.setFocus()
        elif field == "end":
            _set_widget_error(self.end_date_edit, True)
            self.end_date_edit.setFocus()

    def _update_range_badge(self, start: date, end: date) -> None:
        total_days = (end - start).days + 1
        if self._preset_mode == "7d":
            prefix = "最近 7 天"
        elif self._preset_mode == "30d":
            prefix = "最近 30 天"
        else:
            prefix = f"{start.isoformat()} 至 {end.isoformat()}"
        self.range_span_badge.setText(f"{prefix} · 共 {total_days} 天")
        self.range_span_badge.set_tone("info")

    def refresh_data(self) -> None:
        """查询当前区间的 6 项统计指标并重绘全部摘要卡与图表。"""
        self._clear_error()
        if self.service is None:
            self._show_error("当前未连接数据库，暂时无法读取统计数据。")
            return

        # 处于预设模式且自然日推进时，自动对齐今天
        if self._preset_mode in ("7d", "30d"):
            self._apply_preset(self._preset_mode, trigger_refresh=False)

        start, end = self.current_range()
        try:
            analysis = self.service.analyze(start, end)
            active_days = self.service.active_days(start, end)
        except FitPulseError as exc:
            self._show_error(exc.message, exc.field if exc.code == INVALID_INPUT else None)
            return

        self._last_analysis = analysis
        self._last_active_days = active_days
        self._last_range = (start, end)

        total_days = (end - start).days + 1
        self._update_range_badge(start, end)
        self._update_summary_cards(analysis, active_days, total_days)

        self._render_active_chart(analysis, active_days, start, end)
        self._render_minutes_chart(analysis)
        self._render_pace_chart(analysis, start, end)
        self._render_intake_chart(analysis, start, end)
        self._render_meal_pct_chart(analysis)
        self._render_weight_chart(analysis, start, end)

    # ------------------------------------------------------------------
    # 顶部 4 张摘要卡更新
    # ------------------------------------------------------------------
    def _update_summary_cards(
        self,
        analysis: Analysis,
        active_days: list[date],
        total_days: int,
    ) -> None:
        # 1. 运动活跃比例
        active_count = len(active_days)
        if analysis.active_pct >= 60.0:
            active_badge = ("节律良好", "success")
        elif active_count > 0:
            active_badge = ("保持推进", "info")
        else:
            active_badge = ("待运动", "neutral")
        self.card_active.set_data(
            value=f"{analysis.active_pct:.1f}%",
            unit="",
            hint=(
                f"{active_count} / {total_days} 天有运动记录"
                if active_count > 0
                else f"区间 {total_days} 天内暂无运动记录"
            ),
            badge_text=active_badge[0],
            badge_tone=active_badge[1],
        )

        # 2. 区间总运动时长
        total_minutes = sum(analysis.minutes_by_kind.values())
        active_kinds = [(k, m) for k, m in analysis.minutes_by_kind.items() if m > 0]
        if total_minutes > 0:
            top_kind, top_min = max(active_kinds, key=lambda item: item[1])
            self.card_minutes.set_data(
                value=str(total_minutes),
                unit="分钟",
                hint=f"主力项目：{KIND_LABELS[top_kind]} {top_min} 分钟",
                badge_text=f"涉及 {len(active_kinds)} 类项目",
                badge_tone="info",
            )
        else:
            self.card_minutes.set_data(
                value="0",
                unit="分钟",
                hint="区间内暂无运动时长数据",
                badge_text="暂无记录",
                badge_tone="neutral",
            )

        # 3. 有记录日均摄入
        recorded_intakes = [v for v in analysis.intake_by_day.values() if v is not None]
        if recorded_intakes:
            avg_kcal = sum(recorded_intakes) / len(recorded_intakes)
            avg_text = (
                f"{round(avg_kcal)}"
                if abs(avg_kcal - round(avg_kcal)) < 0.05
                else f"{avg_kcal:.1f}"
            )
            self.card_intake.set_data(
                value=avg_text,
                unit="kcal",
                hint=f"已记录 {len(recorded_intakes)} / {total_days} 天饮食",
                badge_text="日均热量",
                badge_tone="info",
            )
        else:
            self.card_intake.set_data(
                value="暂无记录",
                unit="",
                hint="区间内暂无饮食热量记录",
                badge_text="待记录",
                badge_tone="neutral",
            )

        # 4. 区间体重变化
        weights = analysis.weights
        if len(weights) >= 2:
            delta = weights[-1].kg - weights[0].kg
            span_hint = f"{weights[0].kg:.1f} → {weights[-1].kg:.1f} kg（{len(weights)} 次称重）"
            if abs(delta) < 1e-9:
                self.card_weight.set_data(
                    value="0.0",
                    unit="kg",
                    hint=span_hint,
                    badge_text="区间持平",
                    badge_tone="neutral",
                )
            elif delta < 0:
                self.card_weight.set_data(
                    value=f"{delta:+.1f}",
                    unit="kg",
                    hint=span_hint,
                    badge_text=f"下降 {abs(delta):.1f} kg",
                    badge_tone="success",
                )
            else:
                self.card_weight.set_data(
                    value=f"{delta:+.1f}",
                    unit="kg",
                    hint=span_hint,
                    badge_text=f"上升 {delta:.1f} kg",
                    badge_tone="warning",
                )
        elif len(weights) == 1:
            only = weights[0]
            self.card_weight.set_data(
                value="仅1次称重",
                unit="",
                hint=f"{only.day.isoformat()} 测得 {only.kg:.1f} kg",
                badge_text="单点记录",
                badge_tone="info",
            )
        else:
            self.card_weight.set_data(
                value="暂无称重",
                unit="",
                hint="区间内暂无体重测量记录",
                badge_text="待记录",
                badge_tone="neutral",
            )

    # ------------------------------------------------------------------
    # 图表 1：运动活跃频率（日期活跃块 / 日历矩阵）
    # ------------------------------------------------------------------
    def _render_active_chart(
        self,
        analysis: Analysis,
        active_days: list[date],
        start: date,
        end: date,
    ) -> None:
        total_days = (end - start).days + 1
        active_set = set(active_days)
        active_count = len(active_set)

        if active_count == 0:
            self.chart_active.set_header_info(
                summary=f"区间 {total_days} 天中运动 0 天，活跃度 0.0%。",
                badge_text="0.0%",
                badge_tone="neutral",
            )
            self.chart_active.show_empty(
                title="区间活跃度 0.0%（暂无运动日）",
                description="前往“运动”页新增训练记录后，这里将用日历块点亮每个活跃日期。",
                badge_text="0 / " + str(total_days) + " 天",
            )
            return

        tone = "success" if analysis.active_pct >= 60.0 else "info"
        self.chart_active.set_header_info(
            summary=f"区间 {total_days} 天中运动 {active_count} 天，活跃度 {analysis.active_pct:.1f}%。",
            badge_text=f"{active_count}/{total_days} 天 · {analysis.active_pct:.1f}%",
            badge_tone=tone,
        )
        self.chart_active.show_chart()

        ax = self.chart_active.canvas.reset_axes()
        ax.set_facecolor(COLORS["bg_surface"])
        ax.axis("off")

        all_days = [start + timedelta(days=i) for i in range(total_days)]

        if total_days <= 7:
            # 1~7 天：精致横向日期卡片矩阵
            cols = total_days
            box_w = 0.82
            box_h = 0.72
            for idx, day in enumerate(all_days):
                is_active = day in active_set
                face = COLORS["primary"] if is_active else "#EEF4F3"
                edge = COLORS["primary_hover"] if is_active else COLORS["border"]
                txt_color = "#FFFFFF" if is_active else COLORS["text_secondary"]
                sub_color = "#CCFBF1" if is_active else COLORS["text_muted"]

                patch = FancyBboxPatch(
                    (idx + (1 - box_w) / 2, 0.20),
                    box_w,
                    box_h,
                    boxstyle="round,pad=0.02,rounding_size=0.10",
                    facecolor=face,
                    edgecolor=edge,
                    linewidth=1.1,
                )
                ax.add_patch(patch)
                cx = idx + 0.5
                ax.text(
                    cx,
                    0.71,
                    f"{day.month}/{day.day}",
                    ha="center",
                    va="center",
                    fontsize=10 if cols <= 5 else 9,
                    fontweight="bold",
                    color=txt_color,
                )
                ax.text(
                    cx,
                    0.50,
                    _WEEKDAY_LABELS[day.weekday()],
                    ha="center",
                    va="center",
                    fontsize=8.5,
                    color=sub_color,
                )
                ax.text(
                    cx,
                    0.32,
                    "已运动" if is_active else "休息",
                    ha="center",
                    va="center",
                    fontsize=8,
                    fontweight="bold" if is_active else "normal",
                    color=txt_color,
                )

            ax.set_xlim(-0.15, cols + 0.15)
            ax.set_ylim(-0.08, 1.15)

        elif total_days <= 42:
            # 8~42 天（含最近 30 天）：标准周一至周日 7 列日历块矩阵
            first_monday = start - timedelta(days=start.weekday())
            last_sunday = end + timedelta(days=6 - end.weekday())
            num_weeks = ((last_sunday - first_monday).days + 1) // 7

            for col, label in enumerate(_WEEKDAY_LABELS):
                ax.text(
                    col + 0.5,
                    num_weeks + 0.25,
                    label,
                    ha="center",
                    va="center",
                    fontsize=8.5,
                    fontweight="bold",
                    color=COLORS["text_muted"],
                )

            for day in all_days:
                offset = (day - first_monday).days
                week_idx = offset // 7
                col = offset % 7
                y_bottom = num_weeks - 1 - week_idx
                is_active = day in active_set

                face = COLORS["primary"] if is_active else "#EEF4F3"
                edge = COLORS["primary_hover"] if is_active else COLORS["border"]
                txt_color = "#FFFFFF" if is_active else COLORS["text_secondary"]

                patch = FancyBboxPatch(
                    (col + 0.08, y_bottom + 0.10),
                    0.84,
                    0.80,
                    boxstyle="round,pad=0.02,rounding_size=0.14",
                    facecolor=face,
                    edgecolor=edge,
                    linewidth=0.9,
                )
                ax.add_patch(patch)
                day_text = f"{day.month}/{day.day}" if (day.day == 1 or day == start) else str(day.day)
                ax.text(
                    col + 0.5,
                    y_bottom + 0.50,
                    day_text,
                    ha="center",
                    va="center",
                    fontsize=8.2,
                    fontweight="bold" if is_active else "normal",
                    color=txt_color,
                )

            ax.set_xlim(-0.1, 7.1)
            ax.set_ylim(-0.35, num_weeks + 0.65)

        else:
            # 超过 42 天：按周展开的 GitHub 风格热力格子矩阵
            first_monday = start - timedelta(days=start.weekday())
            last_sunday = end + timedelta(days=6 - end.weekday())
            num_weeks = ((last_sunday - first_monday).days + 1) // 7

            for row_idx in (0, 2, 4, 6):
                ax.text(
                    -0.35,
                    6 - row_idx + 0.5,
                    _WEEKDAY_LABELS[row_idx],
                    ha="right",
                    va="center",
                    fontsize=7.5,
                    color=COLORS["text_muted"],
                )

            last_month_label_col = -99
            for day in all_days:
                offset = (day - first_monday).days
                col = offset // 7
                row = offset % 7
                y_bottom = 6 - row
                is_active = day in active_set

                face = COLORS["primary"] if is_active else "#EEF4F3"
                patch = FancyBboxPatch(
                    (col + 0.10, y_bottom + 0.10),
                    0.80,
                    0.80,
                    boxstyle="round,pad=0.01,rounding_size=0.12",
                    facecolor=face,
                    edgecolor=COLORS["bg_surface"],
                    linewidth=0.5,
                )
                ax.add_patch(patch)

                if (day.day == 1 or day == start) and col - last_month_label_col >= 2:
                    ax.text(
                        col + 0.5,
                        7.35,
                        f"{day.month}月",
                        ha="center",
                        va="center",
                        fontsize=7.5,
                        color=COLORS["text_muted"],
                    )
                    last_month_label_col = col

            ax.set_xlim(-1.4, num_weeks + 0.3)
            ax.set_ylim(-0.6, 7.8)

        legend_handles = [
            Patch(facecolor=COLORS["primary"], edgecolor=COLORS["primary_hover"], label="已运动"),
            Patch(facecolor="#EEF4F3", edgecolor=COLORS["border"], label="休息日"),
        ]
        ax.legend(
            handles=legend_handles,
            loc="lower center",
            bbox_to_anchor=(0.5, -0.02),
            ncol=2,
            frameon=False,
            fontsize=8.5,
            handlelength=1.2,
            columnspacing=1.6,
        )

        self.chart_active.canvas.figure.subplots_adjust(left=0.04, right=0.96, top=0.95, bottom=0.11)
        self.chart_active.canvas.draw_idle()

    # ------------------------------------------------------------------
    # 图表 2：训练项目时长分布（水平条形图）
    # ------------------------------------------------------------------
    def _render_minutes_chart(self, analysis: Analysis) -> None:
        total_minutes = sum(analysis.minutes_by_kind.values())
        if total_minutes == 0:
            self.chart_minutes.set_header_info(
                summary="区间内暂无运动时长记录，记录运动后将自动统计各项目时间分配。",
                badge_text="0 分钟",
                badge_tone="neutral",
            )
            self.chart_minutes.show_empty(
                title="暂无运动项目时长分布",
                description="支持跑步、步行、骑行、游泳与健身 5 类项目，录入后自动生成水平条形图。",
                badge_text="0 分钟",
            )
            return

        # 按时长降序，同值保持 KIND_LABELS 顺序
        kind_order = list(KIND_LABELS.keys())
        ordered: list[tuple[Kind, int]] = sorted(
            ((k, analysis.minutes_by_kind.get(k, 0)) for k in kind_order),
            key=lambda item: (-item[1], kind_order.index(item[0])),
        )
        top_kind, top_min = ordered[0]
        top_pct = top_min / total_minutes * 100.0
        self.chart_minutes.set_header_info(
            summary=(
                f"区间累计运动 {total_minutes} 分钟，"
                f"以{KIND_LABELS[top_kind]}为主（{top_min} 分钟，占 {top_pct:.1f}%）。"
            ),
            badge_text=f"共 {total_minutes} 分钟",
            badge_tone="info",
        )
        self.chart_minutes.show_chart()

        ax = self.chart_minutes.canvas.reset_axes()
        _style_clean_axes(ax, grid_axis="x")

        labels = [KIND_LABELS[k] for k, _ in ordered]
        values = [m for _, m in ordered]
        y_pos = list(range(len(ordered)))
        bar_colors = [
            _KIND_COLORS[idx] if val > 0 else "#E2E8F0"
            for idx, val in enumerate(values)
        ]

        bars = ax.barh(y_pos, values, height=0.56, color=bar_colors, edgecolor="none", zorder=3)
        ax.set_yticks(y_pos)
        ax.set_yticklabels(labels, fontsize=9.5, color=COLORS["text_primary"])
        ax.invert_yaxis()

        max_val = max(values)
        ax.set_xlim(0, max_val * 1.28)
        ax.set_xlabel("运动时长 (分钟)", fontsize=9, labelpad=6)
        ax.tick_params(axis="x", labelsize=8.5)

        pad = max(1.0, max_val * 0.03)
        for bar, val in zip(bars, values):
            y_center = bar.get_y() + bar.get_height() / 2
            ax.text(
                val + pad,
                y_center,
                f"{val} 分钟",
                va="center",
                ha="left",
                fontsize=8.8,
                fontweight="bold" if val > 0 else "normal",
                color=COLORS["text_primary"] if val > 0 else COLORS["text_muted"],
            )

        self.chart_minutes.canvas.figure.tight_layout(pad=1.0)
        self.chart_minutes.canvas.draw_idle()

    # ------------------------------------------------------------------
    # 图表 3：跑步配速变化趋势（按真实日期折线图）
    # ------------------------------------------------------------------
    def _render_pace_chart(self, analysis: Analysis, start: date, end: date) -> None:
        pace_items = sorted(analysis.pace_by_day.items(), key=lambda item: item[0])
        if not pace_items:
            self.chart_pace.set_header_info(
                summary="区间内暂无含距离的跑步记录（仅纳入距离大于 0 km 的跑步）。",
                badge_text="暂无数据",
                badge_tone="neutral",
            )
            self.chart_pace.show_empty(
                title="区间内暂无含距离的跑步记录",
                description="录入跑步记录并填写大于 0 km 的距离后，这里将按日计算总时长÷总距离配速趋势。",
                badge_text="需含距离跑步",
            )
            return

        days = [d for d, _ in pace_items]
        paces = [p for _, p in pace_items]
        best_day, best_pace = min(pace_items, key=lambda item: item[1])
        avg_pace = sum(paces) / len(paces)

        if len(pace_items) == 1:
            summary = (
                f"{days[0].isoformat()} 有效跑步配速 {paces[0]:.2f} 分/千米"
                "（再记录一次含距离跑步即可对比趋势）。"
            )
        else:
            summary = (
                f"共 {len(pace_items)} 天有效跑步，最快配速 {best_pace:.2f} 分/千米"
                f"（{best_day.month}月{best_day.day}日），日均 {avg_pace:.2f} 分/千米。"
            )

        self.chart_pace.set_header_info(
            summary=summary,
            badge_text=f"最快 {best_pace:.2f} 分/千米",
            badge_tone="success",
        )
        self.chart_pace.show_chart()

        ax = self.chart_pace.canvas.reset_axes()
        _style_clean_axes(ax, grid_axis="y")

        x_vals = [mdates.date2num(d) for d in days]
        line_color = "#0891B2"

        if len(pace_items) == 1:
            ax.plot(
                x_vals,
                paces,
                marker="o",
                markersize=8.5,
                color=line_color,
                markerfacecolor=line_color,
                markeredgecolor="#FFFFFF",
                markeredgewidth=1.8,
                linestyle="None",
                zorder=4,
            )
            ax.annotate(
                f"{paces[0]:.2f} 分/千米",
                xy=(x_vals[0], paces[0]),
                xytext=(0, 11),
                textcoords="offset points",
                ha="center",
                fontsize=9,
                fontweight="bold",
                color=line_color,
            )
            ax.set_xlim(x_vals[0] - 1.5, x_vals[0] + 1.5)
            y_pad = max(0.8, paces[0] * 0.20)
            ax.set_ylim(max(0.0, paces[0] - y_pad), paces[0] + y_pad)
            _format_date_axis(ax, days[0], days[0], points=days)
        else:
            ax.plot(
                x_vals,
                paces,
                color=line_color,
                linewidth=2.3,
                marker="o",
                markersize=6.5,
                markerfacecolor=line_color,
                markeredgecolor="#FFFFFF",
                markeredgewidth=1.5,
                zorder=4,
            )
            y_min, y_max = min(paces), max(paces)
            y_span = max(0.8, y_max - y_min)
            pad = max(0.45, y_span * 0.28)
            bottom_limit = max(0.0, y_min - pad)
            top_limit = y_max + pad
            ax.set_ylim(bottom_limit, top_limit)
            ax.fill_between(
                x_vals,
                paces,
                bottom_limit,
                color=line_color,
                alpha=0.09,
                zorder=2,
            )

            if len(pace_items) <= 10:
                for x_v, y_v in zip(x_vals, paces):
                    ax.annotate(
                        f"{y_v:.2f}",
                        xy=(x_v, y_v),
                        xytext=(0, 8),
                        textcoords="offset points",
                        ha="center",
                        fontsize=8.5,
                        color=COLORS["text_primary"],
                    )

            span_days = max(1, (days[-1] - days[0]).days)
            x_pad = max(0.35, span_days * 0.08)
            ax.set_xlim(x_vals[0] - x_pad, x_vals[-1] + x_pad)
            _format_date_axis(ax, days[0], days[-1], points=days)

        ax.set_ylabel("配速 (分/千米)", fontsize=9, labelpad=6)
        self.chart_pace.canvas.figure.tight_layout(pad=1.0)
        self.chart_pace.canvas.draw_idle()

    # ------------------------------------------------------------------
    # 图表 4：每日饮食热量摄入（按真实日期柱状图，缺测留空）
    # ------------------------------------------------------------------
    def _render_intake_chart(self, analysis: Analysis, start: date, end: date) -> None:
        items = sorted(analysis.intake_by_day.items(), key=lambda item: item[0])
        total_days = len(items)
        recorded = [(d, v) for d, v in items if v is not None]

        if not recorded:
            self.chart_intake.set_header_info(
                summary=f"区间 {total_days} 天内暂无饮食记录，缺测日不补零。",
                badge_text="暂无记录",
                badge_tone="neutral",
            )
            self.chart_intake.show_empty(
                title="当前区间暂无饮食摄入记录",
                description="前往“饮食”页记录每日餐食后，这里将按真实日期绘制热量柱状图，未记录日期自动留空。",
                badge_text="0 / " + str(total_days) + " 天",
            )
            return

        avg_kcal = sum(v for _, v in recorded) / len(recorded)
        max_day, max_kcal = max(recorded, key=lambda item: item[1])
        self.chart_intake.set_header_info(
            summary=(
                f"已记录 {len(recorded)} / {total_days} 天，有记录日均 {avg_kcal:.0f} kcal，"
                f"单日最高 {max_day.month}月{max_day.day}日 {max_kcal} kcal（未记录日期留空）。"
            ),
            badge_text=f"已记 {len(recorded)}/{total_days} 天",
            badge_tone="info",
        )
        self.chart_intake.show_chart()

        ax = self.chart_intake.canvas.reset_axes()
        _style_clean_axes(ax, grid_axis="y")

        positive_items = [(d, v) for d, v in recorded if v > 0]
        zero_items = [(d, v) for d, v in recorded if v == 0]

        span_days = max(1, (end - start).days + 1)
        bar_width = 0.45 if span_days <= 3 else (0.58 if span_days <= 14 else 0.72)

        if positive_items:
            pos_x = [mdates.date2num(d) for d, _ in positive_items]
            pos_y = [v for _, v in positive_items]
            ax.bar(
                pos_x,
                pos_y,
                width=bar_width,
                color="#14B8A6",
                edgecolor=COLORS["primary_hover"],
                linewidth=0.7,
                zorder=3,
            )
            if len(recorded) <= 10:
                for x_v, y_v in zip(pos_x, pos_y):
                    ax.annotate(
                        str(y_v),
                        xy=(x_v, y_v),
                        xytext=(0, 5),
                        textcoords="offset points",
                        ha="center",
                        fontsize=8.3,
                        fontweight="bold",
                        color=COLORS["text_primary"],
                    )

        # 0 kcal 记录日清晰区分于缺测日（None）：画底轴标记点与 "0" 标签
        if zero_items:
            zero_x = [mdates.date2num(d) for d, _ in zero_items]
            ax.scatter(
                zero_x,
                [0] * len(zero_x),
                s=42,
                color=COLORS["primary_hover"],
                edgecolors="#FFFFFF",
                linewidths=1.2,
                zorder=5,
                clip_on=False,
            )
            if len(recorded) <= 14:
                for x_v in zero_x:
                    ax.annotate(
                        "0",
                        xy=(x_v, 0),
                        xytext=(0, 7),
                        textcoords="offset points",
                        ha="center",
                        fontsize=8.3,
                        fontweight="bold",
                        color=COLORS["primary_hover"],
                    )

        top_limit = max(100.0, max_kcal * 1.25) if max_kcal > 0 else 100.0
        ax.set_ylim(0, top_limit)

        x_start = mdates.date2num(start)
        x_end = mdates.date2num(end)
        x_margin = 0.65 if span_days <= 14 else max(0.8, span_days * 0.03)
        ax.set_xlim(x_start - x_margin, x_end + x_margin)

        _format_date_axis(ax, start, end)
        ax.set_ylabel("热量摄入 (kcal)", fontsize=9, labelpad=6)

        self.chart_intake.canvas.figure.tight_layout(pad=1.0)
        self.chart_intake.canvas.draw_idle()

    # ------------------------------------------------------------------
    # 图表 5：餐次热量占比构成（100% 横向百分比堆叠条形图）
    # ------------------------------------------------------------------
    def _render_meal_pct_chart(self, analysis: Analysis) -> None:
        if not analysis.meal_pct:
            self.chart_meal_pct.set_header_info(
                summary="区间内暂无有效热量摄入（无饮食记录或总热量为 0 时不计算餐次占比）。",
                badge_text="暂无占比",
                badge_tone="neutral",
            )
            self.chart_meal_pct.show_empty(
                title="暂无餐次热量占比数据",
                description="当区间内存在大于 0 kcal 的饮食记录时，将自动按早/午/晚/加餐展示 100% 堆叠占比。",
                badge_text="无有效热量",
            )
            return

        slot_order: list[Slot] = list(SLOT_LABELS.keys())
        ordered_slots = [(slot, analysis.meal_pct.get(slot, 0.0)) for slot in slot_order]
        top_slot, top_pct = max(ordered_slots, key=lambda item: item[1])

        parts = [f"{SLOT_LABELS[s]} {pct:.1f}%" for s, pct in ordered_slots]
        self.chart_meal_pct.set_header_info(
            summary=" · ".join(parts),
            badge_text=f"占比最高：{SLOT_LABELS[top_slot]} {top_pct:.1f}%",
            badge_tone="info",
        )
        self.chart_meal_pct.show_chart()

        ax = self.chart_meal_pct.canvas.reset_axes()
        ax.set_facecolor(COLORS["bg_surface"])
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_visible(False)
        ax.spines["bottom"].set_color(COLORS["border_strong"])

        left = 0.0
        legend_handles: list[Patch] = []
        for slot, pct in ordered_slots:
            color = _MEAL_COLORS[slot]
            label = f"{SLOT_LABELS[slot]} {pct:.1f}%"
            legend_handles.append(Patch(facecolor=color, edgecolor="none", label=label))
            if pct <= 0.0:
                continue
            ax.barh(
                [0],
                [pct],
                left=[left],
                height=0.44,
                color=color,
                edgecolor="#FFFFFF",
                linewidth=1.5,
                zorder=3,
            )
            if pct >= 9.5:
                ax.text(
                    left + pct / 2.0,
                    0,
                    f"{pct:.1f}%",
                    ha="center",
                    va="center",
                    fontsize=9,
                    fontweight="bold",
                    color="#FFFFFF",
                    zorder=4,
                )
            left += pct

        ax.set_xlim(0, 100)
        ax.set_ylim(-0.52, 0.52)
        ax.set_yticks([])
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.set_xticklabels(["0%", "25%", "50%", "75%", "100%"], fontsize=8.5)
        ax.set_xlabel("热量占比 (%)", fontsize=9, labelpad=6)
        ax.grid(True, axis="x", linestyle="--", linewidth=0.8, color=COLORS["border"], alpha=0.8)
        ax.set_axisbelow(True)

        ax.legend(
            handles=legend_handles,
            loc="upper center",
            bbox_to_anchor=(0.5, -0.34),
            ncol=2,
            frameon=False,
            fontsize=8.8,
            handlelength=1.2,
            columnspacing=1.8,
        )

        self.chart_meal_pct.canvas.figure.subplots_adjust(
            left=0.06, right=0.96, top=0.88, bottom=0.42
        )
        self.chart_meal_pct.canvas.draw_idle()

    # ------------------------------------------------------------------
    # 图表 6：体重变化趋势（按真实日期折线图）
    # ------------------------------------------------------------------
    def _render_weight_chart(self, analysis: Analysis, start: date, end: date) -> None:
        series: list[Weight] = analysis.weights
        if not series:
            self.chart_weight.set_header_info(
                summary="区间内暂无体重记录，可前往“体重”页录入测量数据。",
                badge_text="暂无记录",
                badge_tone="neutral",
            )
            self.chart_weight.show_empty(
                title="当前区间暂无体重记录",
                description="录入体重测量后，这里将按真实日期绘制实测点趋势折线，并自动计算首末变化。",
                badge_text="0 次称重",
            )
            return

        if len(series) == 1:
            only = series[0]
            self.chart_weight.set_header_info(
                summary=f"{only.day.isoformat()} 测得 {only.kg:.1f} kg，再记录一次即可查看变化趋势。",
                badge_text="仅 1 次称重",
                badge_tone="info",
            )
            self.chart_weight.show_chart(
                footer_note="提示：区间内仅 1 次称重，再记录一次即可查看变化趋势。"
            )
        else:
            first, last = series[0], series[-1]
            delta = last.kg - first.kg
            if abs(delta) < 1e-9:
                delta_text = "持平（0.0 kg）"
                badge = ("持平 0.0 kg", "neutral")
            elif delta < 0:
                delta_text = f"变化 {delta:+.1f} kg"
                badge = (f"{delta:+.1f} kg", "success")
            else:
                delta_text = f"变化 {delta:+.1f} kg"
                badge = (f"{delta:+.1f} kg", "warning")
            self.chart_weight.set_header_info(
                summary=(
                    f"{first.kg:.1f} → {last.kg:.1f} kg，{delta_text}"
                    f"（{first.day.month}月{first.day.day}日 至 {last.day.month}月{last.day.day}日）。"
                ),
                badge_text=badge[0],
                badge_tone=badge[1],
            )
            self.chart_weight.show_chart()

        ax = self.chart_weight.canvas.reset_axes()
        _style_clean_axes(ax, grid_axis="y")

        days = [w.day for w in series]
        kgs = [w.kg for w in series]
        x_vals = [mdates.date2num(d) for d in days]

        if len(series) == 1:
            ax.plot(
                x_vals,
                kgs,
                marker="o",
                markersize=8.5,
                color=COLORS["primary"],
                markerfacecolor=COLORS["primary"],
                markeredgecolor="#FFFFFF",
                markeredgewidth=1.8,
                linestyle="None",
                zorder=4,
            )
            ax.annotate(
                f"{kgs[0]:.1f} kg",
                xy=(x_vals[0], kgs[0]),
                xytext=(0, 11),
                textcoords="offset points",
                ha="center",
                fontsize=9.2,
                fontweight="bold",
                color=COLORS["primary_hover"],
            )
            ax.set_xlim(x_vals[0] - 1.5, x_vals[0] + 1.5)
            ax.set_ylim(max(0.0, kgs[0] - 2.0), kgs[0] + 2.0)
            _format_date_axis(ax, days[0], days[0], points=days)
        else:
            ax.plot(
                x_vals,
                kgs,
                color=COLORS["primary"],
                linewidth=2.3,
                marker="o",
                markersize=6.5,
                markerfacecolor=COLORS["primary"],
                markeredgecolor="#FFFFFF",
                markeredgewidth=1.5,
                zorder=4,
            )
            y_min, y_max = min(kgs), max(kgs)
            y_span = max(1.0, y_max - y_min)
            pad = max(0.55, y_span * 0.28)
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

            if len(series) <= 10:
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
            x_pad = max(0.35, span_days * 0.08)
            ax.set_xlim(x_vals[0] - x_pad, x_vals[-1] + x_pad)
            _format_date_axis(ax, days[0], days[-1], points=days)

        ax.set_ylabel("体重 (kg)", fontsize=9, labelpad=6)
        self.chart_weight.canvas.figure.tight_layout(pad=1.0)
        self.chart_weight.canvas.draw_idle()
