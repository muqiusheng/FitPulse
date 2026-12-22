"""数据统计页：紧凑 6 维度健康分析图表与按需重绘。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from math import hypot
from typing import TYPE_CHECKING

import matplotlib.dates as mdates
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch, Patch
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QDateEdit,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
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
    Goals,
    Kind,
    Slot,
    Weight,
)
from fitpulse.services.analytics import AnalyticsService
from fitpulse.services.goals import GoalService

from ..charts import MplCanvas, format_date_axis, style_axes
from ..theme import COLORS, KIND_COLORS, MEAL_COLORS
from ..widgets import CardFrame, MetricCard, PageHeader, SegmentedControl
from .base import BasePage

if TYPE_CHECKING:
    from fitpulse.storage import Database

_WEEKDAY_LABELS: tuple[str, ...] = ("一", "二", "三", "四", "五", "六", "日")


def _to_qdate(value: date) -> QDate:
    return QDate(value.year, value.month, value.day)


def _from_qdate(value: QDate) -> date:
    return date(value.year(), value.month(), value.day())


def _set_widget_error(widget: QWidget, has_error: bool) -> None:
    widget.setProperty("error", has_error)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def _weight_delta_tone(
    delta: float,
    goals: Goals,
    start_kg: float | None = None,
) -> tuple[str, str]:
    """根据用户目标体重方向返回 (badge_tone, text_color)。"""
    if abs(delta) < 1e-9:
        return ("neutral", COLORS["text_primary"])
    if goals.target_kg is None:
        return ("info", COLORS["info_text"])
    ref = goals.baseline_kg if goals.baseline_kg is not None else start_kg
    if ref is None or abs(goals.target_kg - ref) < 1e-9:
        return ("neutral", COLORS["text_primary"])
    favorable = (delta < 0) if goals.target_kg < ref else (delta > 0)
    return (
        ("success", COLORS["success_text"])
        if favorable
        else ("warning", COLORS["warning_text"])
    )


def _detach_hover(canvas: MplCanvas) -> None:
    old_cid = getattr(canvas, "_hover_cid", None)
    if old_cid is not None:
        canvas.mpl_disconnect(old_cid)
        setattr(canvas, "_hover_cid", None)


def _attach_hover(
    canvas: MplCanvas,
    ax,
    points: list[tuple[float, float, str]],
    *,
    radius_px: float = 16.0,
) -> None:
    """为折线图/柱状图挂载轻量鼠标悬停提示。"""
    _detach_hover(canvas)
    if not points:
        return

    annot = ax.annotate(
        "",
        xy=(0, 0),
        xytext=(0, 12),
        textcoords="offset points",
        ha="center",
        va="bottom",
        fontsize=8.5,
        color="#FFFFFF",
        bbox={
            "boxstyle": "round,pad=0.35,rounding_size=0.25",
            "facecolor": "#0F172A",
            "edgecolor": "none",
            "alpha": 0.92,
        },
        zorder=10,
    )
    annot.set_visible(False)

    def _on_move(event) -> None:
        if event.inaxes is not ax or event.x is None or event.y is None:
            if annot.get_visible():
                annot.set_visible(False)
                canvas.draw_idle()
            return
        best_dist = radius_px + 1.0
        best_pt: tuple[float, float, str] | None = None
        for px, py, text in points:
            dx, dy = ax.transData.transform((px, py))
            dist = hypot(event.x - dx, event.y - dy)
            if dist < best_dist:
                best_dist = dist
                best_pt = (px, py, text)
        if best_pt is not None:
            annot.xy = (best_pt[0], best_pt[1])
            annot.set_text(best_pt[2])
            if not annot.get_visible():
                annot.set_visible(True)
            canvas.draw_idle()
        elif annot.get_visible():
            annot.set_visible(False)
            canvas.draw_idle()

    setattr(canvas, "_hover_cid", canvas.mpl_connect("motion_notify_event", _on_move))


class _ChartEmptyPanel(QFrame):
    """图表卡片内部的简洁空态面板。"""

    def __init__(self, height: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMinimumWidth(0)
        self.setFixedHeight(height)
        self.setStyleSheet(
            f"background-color: {COLORS['bg_subtle']}; "
            f"border: 1px dashed {COLORS['border_strong']}; "
            "border-radius: 10px;"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(4)
        layout.addStretch(1)

        self.title_label = QLabel("暂无数据")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setStyleSheet(
            f"color: {COLORS['text_secondary']}; font-size: 13px; font-weight: 600; "
            "border: none; background: transparent;"
        )
        self.desc_label = QLabel("")
        self.desc_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.desc_label.setWordWrap(True)
        self.desc_label.setStyleSheet(
            f"color: {COLORS['text_muted']}; font-size: 12px; "
            "border: none; background: transparent;"
        )
        layout.addWidget(self.title_label)
        layout.addWidget(self.desc_label)
        layout.addStretch(1)

    def set_content(self, title: str, description: str) -> None:
        self.title_label.setText(title)
        self.desc_label.setText(description)
        self.desc_label.setVisible(bool(description))


class _ChartCard(CardFrame):
    """紧凑统计图表卡片：简洁标题 + 单句人话摘要 + 图表/空态。"""

    def __init__(
        self,
        title: str,
        *,
        canvas_height: int = 185,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, padding=(16, 14, 16, 12), spacing=8)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("SectionTitle")
        self.summary_label = QLabel("")
        self.summary_label.setObjectName("MetricHint")
        self.summary_label.setWordWrap(True)
        self.summary_label.setMinimumWidth(0)

        head_col = QVBoxLayout()
        head_col.setSpacing(2)
        head_col.addWidget(self.title_label)
        head_col.addWidget(self.summary_label)
        self.content_layout.addLayout(head_col)

        self.stack = QStackedWidget()
        self.stack.setMinimumWidth(0)
        self.stack.setFixedHeight(canvas_height)

        self.canvas = MplCanvas(
            width=4.4,
            height=canvas_height / 100.0,
            dpi=100,
            min_height=canvas_height,
        )
        self.empty_panel = _ChartEmptyPanel(canvas_height)
        self.stack.addWidget(self.canvas)
        self.stack.addWidget(self.empty_panel)
        self.content_layout.addWidget(self.stack)

    def show_empty(self, summary: str, title: str, description: str = "") -> None:
        _detach_hover(self.canvas)
        self.summary_label.setText(summary)
        self.empty_panel.set_content(title, description)
        self.stack.setCurrentIndex(1)

    def show_chart(self, summary: str) -> None:
        self.summary_label.setText(summary)
        self.stack.setCurrentIndex(0)


class AnalyticsPage(BasePage):
    """数据统计与 6 维度可视化分析页面。"""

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
        self.goal_service: GoalService | None = (
            GoalService(db, today_fn=today_fn) if db is not None else None
        )
        self._preset_mode = "7d"
        self._syncing_dates = False
        self._last_analysis: Analysis | None = None
        self._last_active_days: list[date] = []
        self._last_range: tuple[date, date] | None = None
        self._render_count = 0

        self.body_layout.setContentsMargins(24, 20, 24, 24)
        self.body_layout.setSpacing(14)

        self._build_ui()
        self._apply_preset("7d")
        self.refresh_data()
        self._dirty = False

    def set_database(self, db: Database | None) -> None:
        super().set_database(db)
        self.service = (
            AnalyticsService(db, today_fn=self._today_fn) if db is not None else None
        )
        self.goal_service = (
            GoalService(db, today_fn=self._today_fn) if db is not None else None
        )
        self._last_analysis = None
        self._last_active_days = []
        self._last_range = None

    def _build_ui(self) -> None:
        # 1. 页眉 + 右侧时间切换与按需显示的自定义日期
        header = PageHeader(
            title="数据统计",
            subtitle="从活跃频率、训练构成、配速、摄入与体重多维度洞察变化趋势",
        )

        self.range_segment = SegmentedControl(
            [("7d", "近 7 天"), ("30d", "近 30 天"), ("custom", "自定义")],
            default="7d",
        )
        self.range_segment.changed.connect(self._on_preset_changed)
        header.add_action(self.range_segment)

        self.custom_range_wrap = QWidget()
        custom_layout = QHBoxLayout(self.custom_range_wrap)
        custom_layout.setContentsMargins(4, 0, 0, 0)
        custom_layout.setSpacing(6)

        self.start_date_edit = QDateEdit()
        self.start_date_edit.setCalendarPopup(True)
        self.start_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.start_date_edit.setMinimumWidth(132)
        self.start_date_edit.setMaximumWidth(142)

        sep = QLabel("至")
        sep.setObjectName("MetricHint")

        self.end_date_edit = QDateEdit()
        self.end_date_edit.setCalendarPopup(True)
        self.end_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.end_date_edit.setMinimumWidth(132)
        self.end_date_edit.setMaximumWidth(142)

        custom_layout.addWidget(self.start_date_edit)
        custom_layout.addWidget(sep)
        custom_layout.addWidget(self.end_date_edit)
        self.custom_range_wrap.setVisible(False)
        header.add_action(self.custom_range_wrap)

        self.start_date_edit.dateChanged.connect(self._on_custom_date_changed)
        self.end_date_edit.dateChanged.connect(self._on_custom_date_changed)
        self.body_layout.addWidget(header)

        # 2. 顶部 4 张紧凑指标卡
        summary_row = QHBoxLayout()
        summary_row.setSpacing(12)

        self.card_active = MetricCard(
            title="运动活跃度",
            value="0.0%",
            hint="0 / 7 天",
            icon_name="activity",
            icon_fg=COLORS["primary"],
            icon_bg=COLORS["primary_soft"],
        )
        self.card_minutes = MetricCard(
            title="累计运动",
            value="0",
            unit="分钟",
            hint="暂无记录",
            icon_name="flame",
            icon_fg=COLORS["warning"],
            icon_bg=COLORS["warning_bg"],
        )
        self.card_intake = MetricCard(
            title="日均摄入",
            value="暂无记录",
            hint="当前区间无饮食",
            icon_name="utensils",
            icon_fg=COLORS["info"],
            icon_bg=COLORS["info_bg"],
        )
        self.card_weight = MetricCard(
            title="体重变化",
            value="暂无记录",
            hint="当前区间无称重",
            icon_name="gauge",
            icon_fg=COLORS["violet"],
            icon_bg=COLORS["violet_bg"],
        )
        for card in (self.card_active, self.card_minutes, self.card_intake, self.card_weight):
            card.setMinimumWidth(0)
            card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            card.content_layout.setContentsMargins(14, 12, 14, 12)
            card.content_layout.setSpacing(6)
            summary_row.addWidget(card, 1)
        self.body_layout.addLayout(summary_row)

        # 3. 2 列 × 3 行紧凑图表网格
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(14)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        self.chart_active = _ChartCard("运动活跃频率", canvas_height=185)
        self.chart_minutes = _ChartCard("训练项目时长", canvas_height=185)
        self.chart_pace = _ChartCard("跑步配速趋势", canvas_height=185)
        self.chart_intake = _ChartCard("每日热量摄入", canvas_height=185)
        self.chart_meal_pct = _ChartCard("餐次热量占比", canvas_height=185)
        self.chart_weight = _ChartCard("体重变化趋势", canvas_height=185)

        grid.addWidget(self.chart_active, 0, 0)
        grid.addWidget(self.chart_minutes, 0, 1)
        grid.addWidget(self.chart_pace, 1, 0)
        grid.addWidget(self.chart_intake, 1, 1)
        grid.addWidget(self.chart_meal_pct, 2, 0)
        grid.addWidget(self.chart_weight, 2, 1)

        self.body_layout.addLayout(grid)
        self.body_layout.addStretch(1)

    # ------------------------------------------------------------------
    # 生命周期与区间控制
    # ------------------------------------------------------------------
    def _apply_preset(self, mode: str) -> None:
        today = self._today_fn()
        start = today - timedelta(days=29 if mode == "30d" else 6)
        self._syncing_dates = True
        try:
            self.start_date_edit.setDate(_to_qdate(start))
            self.end_date_edit.setDate(_to_qdate(today))
        finally:
            self._syncing_dates = False

    def _on_preset_changed(self, mode: str) -> None:
        self._preset_mode = mode
        self.custom_range_wrap.setVisible(mode == "custom")
        _set_widget_error(self.start_date_edit, False)
        _set_widget_error(self.end_date_edit, False)
        if mode in ("7d", "30d"):
            self._apply_preset(mode)
        self.refresh_data()

    def _on_custom_date_changed(self) -> None:
        if self._syncing_dates or self._preset_mode != "custom":
            return
        self.refresh_data()

    def set_date_range(
        self,
        start: date,
        end: date,
        *,
        trigger_refresh: bool = True,
    ) -> None:
        """程序化设置自定义分析区间并按需刷新图表。"""
        self._preset_mode = "custom"
        self.range_segment.set_value("custom")
        self.custom_range_wrap.setVisible(True)
        self._syncing_dates = True
        try:
            self.start_date_edit.setDate(_to_qdate(start))
            self.end_date_edit.setDate(_to_qdate(end))
        finally:
            self._syncing_dates = False
        if trigger_refresh:
            self.refresh_data()

    def current_range(self) -> tuple[date, date]:
        return (
            _from_qdate(self.start_date_edit.date()),
            _from_qdate(self.end_date_edit.date()),
        )

    def on_enter(self, anchor: str | None = None) -> None:
        """仅在数据变化或时间区间变化时重绘 6 张图。"""
        _ = anchor
        if self._preset_mode in ("7d", "30d"):
            self._apply_preset(self._preset_mode)
        if self._dirty or self.current_range() != self._last_range:
            self.refresh_data()
            self._dirty = False

    def refresh_data(self) -> None:
        """查询当前区间的 6 项统计指标并重绘全部摘要卡与图表。"""
        _set_widget_error(self.start_date_edit, False)
        _set_widget_error(self.end_date_edit, False)
        if self.service is None:
            return

        if self._preset_mode in ("7d", "30d"):
            self._apply_preset(self._preset_mode)

        start, end = self.current_range()
        if start > end:
            _set_widget_error(self.start_date_edit, True)
            _set_widget_error(self.end_date_edit, True)
            self.notify_toast("开始日期不能晚于结束日期", "error")
            return

        try:
            analysis = self.service.analyze(start, end)
            active_days = self.service.active_days(start, end)
            goals = self.goal_service.get_goals() if self.goal_service is not None else Goals()
        except FitPulseError as exc:
            if exc.code == INVALID_INPUT:
                _set_widget_error(self.start_date_edit, exc.field == "start")
                _set_widget_error(self.end_date_edit, exc.field == "end")
            self.notify_toast(exc.message, "error")
            return

        self._last_analysis = analysis
        self._last_active_days = active_days
        self._last_range = (start, end)
        self._render_count += 1
        self._dirty = False

        total_days = (end - start).days + 1
        self._update_summary_cards(analysis, active_days, total_days, goals)
        self._render_active_chart(analysis, active_days, start, end)
        self._render_minutes_chart(analysis)
        self._render_pace_chart(analysis, start, end)
        self._render_intake_chart(analysis, start, end, goals)
        self._render_meal_pct_chart(analysis)
        self._render_weight_chart(analysis, start, end, goals)

    # ------------------------------------------------------------------
    # 顶部 4 张摘要卡
    # ------------------------------------------------------------------
    def _update_summary_cards(
        self,
        analysis: Analysis,
        active_days: list[date],
        total_days: int,
        goals: Goals,
    ) -> None:
        # 1. 运动活跃度
        active_count = len(active_days)
        self.card_active.set_data(
            value=f"{analysis.active_pct:.1f}%",
            hint=f"{active_count} / {total_days} 天",
        )
        self.card_active.value_label.setStyleSheet(
            f"color: {COLORS['text_primary']}; font-size: 24px; font-weight: 700;"
        )

        # 2. 累计运动
        total_minutes = sum(analysis.minutes_by_kind.values())
        active_kinds = [(k, m) for k, m in analysis.minutes_by_kind.items() if m > 0]
        if total_minutes > 0:
            top_kind, _ = max(active_kinds, key=lambda item: item[1])
            self.card_minutes.set_data(
                value=str(total_minutes),
                unit="分钟",
                hint=f"主力：{KIND_LABELS[top_kind]}",
            )
        else:
            self.card_minutes.set_data(value="0", unit="分钟", hint="暂无记录")
        self.card_minutes.value_label.setStyleSheet(
            f"color: {COLORS['text_primary']}; font-size: 24px; font-weight: 700;"
        )

        # 3. 日均摄入
        recorded = [v for v in analysis.intake_by_day.values() if v is not None]
        if recorded:
            avg_kcal = sum(recorded) / len(recorded)
            avg_text = (
                str(round(avg_kcal))
                if abs(avg_kcal - round(avg_kcal)) < 0.05
                else f"{avg_kcal:.1f}"
            )
            self.card_intake.set_data(
                value=avg_text,
                unit="kcal",
                hint=f"已记 {len(recorded)} / {total_days} 天",
            )
            self.card_intake.value_label.setStyleSheet(
                f"color: {COLORS['text_primary']}; font-size: 24px; font-weight: 700;"
            )
        else:
            self.card_intake.set_data(value="暂无记录", hint="当前区间无饮食")
            self.card_intake.value_label.setStyleSheet(
                f"color: {COLORS['text_muted']}; font-size: 18px; font-weight: 700;"
            )

        # 4. 体重变化（按目标方向智能配色）
        weights = analysis.weights
        if len(weights) >= 2:
            delta = weights[-1].kg - weights[0].kg
            _, fg = _weight_delta_tone(delta, goals, start_kg=weights[0].kg)
            val_text = "持平" if abs(delta) < 1e-9 else f"{delta:+.1f}"
            unit_text = "" if abs(delta) < 1e-9 else "kg"
            self.card_weight.set_data(
                value=val_text,
                unit=unit_text,
                hint=f"{weights[0].kg:.1f} → {weights[-1].kg:.1f} kg",
            )
            self.card_weight.value_label.setStyleSheet(
                f"color: {fg}; font-size: 24px; font-weight: 700;"
            )
        elif len(weights) == 1:
            only = weights[0]
            self.card_weight.set_data(
                value=f"{only.kg:.1f}",
                unit="kg",
                hint="仅 1 次称重",
            )
            self.card_weight.value_label.setStyleSheet(
                f"color: {COLORS['text_primary']}; font-size: 24px; font-weight: 700;"
            )
        else:
            self.card_weight.set_data(value="暂无记录", hint="当前区间无称重")
            self.card_weight.value_label.setStyleSheet(
                f"color: {COLORS['text_muted']}; font-size: 18px; font-weight: 700;"
            )

    # ------------------------------------------------------------------
    # 图 1：运动活跃频率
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
            self.chart_active.show_empty(
                f"{total_days} 天内暂无运动记录",
                "暂无运动日",
                "前往“运动”页记录训练后会在此点亮。",
            )
            return

        self.chart_active.show_chart(
            f"运动 {active_count} / {total_days} 天（活跃度 {analysis.active_pct:.1f}%）"
        )
        ax = self.chart_active.canvas.reset_axes()
        ax.axis("off")
        all_days = [start + timedelta(days=i) for i in range(total_days)]

        if total_days <= 7:
            # 1–7 天：横向居中、固定舒适宽高比的圆角方格，避免拉成细长条
            ax.set_aspect("equal")
            cell = 0.86
            gap = 0.22
            step = cell + gap
            total_w = total_days * cell + (total_days - 1) * gap
            x0 = -total_w / 2.0
            y0 = -cell / 2.0 + 0.12
            for idx, day in enumerate(all_days):
                is_active = day in active_set
                face = COLORS["primary"] if is_active else "#EEF4F3"
                edge = COLORS["primary"] if is_active else COLORS["border"]
                fg = "#FFFFFF" if is_active else COLORS["text_muted"]
                cx = x0 + idx * step
                patch = FancyBboxPatch(
                    (cx, y0),
                    cell,
                    cell,
                    boxstyle="round,pad=0.02,rounding_size=0.16",
                    facecolor=face,
                    edgecolor=edge,
                    linewidth=1.0,
                )
                ax.add_patch(patch)
                ax.text(
                    cx + cell / 2.0,
                    y0 + cell * 0.64,
                    f"{day.month}/{day.day}",
                    ha="center",
                    va="center",
                    fontsize=8.2,
                    fontweight="bold" if is_active else "normal",
                    color=fg,
                )
                if is_active:
                    # 使用矢量折线绘制白色对勾，避免 Microsoft YaHei 缺少 ✓ 字形警告
                    mid_x = cx + cell * 0.50
                    mid_y = y0 + cell * 0.28
                    ax.plot(
                        [mid_x - 0.13, mid_x - 0.03, mid_x + 0.15],
                        [mid_y + 0.01, mid_y - 0.09, mid_y + 0.09],
                        color="#FFFFFF",
                        linewidth=2.0,
                        solid_capstyle="round",
                        solid_joinstyle="round",
                        zorder=4,
                    )
                else:
                    ax.text(
                        cx + cell / 2.0,
                        y0 + cell * 0.28,
                        "·",
                        ha="center",
                        va="center",
                        fontsize=13,
                        fontweight="bold",
                        color=fg,
                    )
            half_span = max(total_w / 2.0 + 0.45, 3.9)
            ax.set_xlim(-half_span, half_span)
            ax.set_ylim(-1.1, 1.15)
        elif total_days <= 35:
            # 8–35 天：7 列日历块
            first_monday = start - timedelta(days=start.weekday())
            last_sunday = end + timedelta(days=6 - end.weekday())
            num_weeks = ((last_sunday - first_monday).days + 1) // 7
            for col, label in enumerate(_WEEKDAY_LABELS):
                ax.text(
                    col + 0.5,
                    num_weeks + 0.22,
                    label,
                    ha="center",
                    va="center",
                    fontsize=8.0,
                    color=COLORS["text_muted"],
                )
            for day in all_days:
                offset = (day - first_monday).days
                row, col = offset // 7, offset % 7
                yb = num_weeks - 1 - row
                is_active = day in active_set
                patch = FancyBboxPatch(
                    (col + 0.12, yb + 0.14),
                    0.76,
                    0.72,
                    boxstyle="round,pad=0.02,rounding_size=0.14",
                    facecolor=COLORS["primary"] if is_active else "#EEF4F3",
                    edgecolor="none",
                )
                ax.add_patch(patch)
                ax.text(
                    col + 0.5,
                    yb + 0.5,
                    str(day.day),
                    ha="center",
                    va="center",
                    fontsize=7.8,
                    fontweight="bold" if is_active else "normal",
                    color="#FFFFFF" if is_active else COLORS["text_secondary"],
                )
            ax.set_xlim(-0.1, 7.1)
            ax.set_ylim(-0.35, num_weeks + 0.6)
        else:
            # >35 天：按周紧凑热力格
            first_monday = start - timedelta(days=start.weekday())
            last_sunday = end + timedelta(days=6 - end.weekday())
            num_weeks = ((last_sunday - first_monday).days + 1) // 7
            for r in (0, 3, 6):
                ax.text(
                    -0.35,
                    6 - r + 0.5,
                    _WEEKDAY_LABELS[r],
                    ha="right",
                    va="center",
                    fontsize=7.2,
                    color=COLORS["text_muted"],
                )
            for day in all_days:
                offset = (day - first_monday).days
                col, row = offset // 7, offset % 7
                yb = 6 - row
                is_active = day in active_set
                patch = FancyBboxPatch(
                    (col + 0.1, yb + 0.1),
                    0.8,
                    0.8,
                    boxstyle="round,pad=0.01,rounding_size=0.12",
                    facecolor=COLORS["primary"] if is_active else "#EEF4F3",
                    edgecolor="none",
                )
                ax.add_patch(patch)
            ax.set_xlim(-1.1, num_weeks + 0.3)
            ax.set_ylim(-0.6, 7.4)

        handles = [
            Patch(facecolor=COLORS["primary"], edgecolor="none", label="已运动"),
            Patch(facecolor="#EEF4F3", edgecolor=COLORS["border"], label="休息"),
        ]
        ax.legend(
            handles=handles,
            loc="lower center",
            bbox_to_anchor=(0.5, -0.02),
            ncol=2,
            frameon=False,
            fontsize=8.2,
            handlelength=1.1,
            columnspacing=1.5,
        )
        self.chart_active.canvas.figure.subplots_adjust(left=0.04, right=0.96, top=0.95, bottom=0.12)
        self.chart_active.canvas.draw_idle()

    # ------------------------------------------------------------------
    # 图 2：训练项目时长
    # ------------------------------------------------------------------
    def _render_minutes_chart(self, analysis: Analysis) -> None:
        total_minutes = sum(analysis.minutes_by_kind.values())
        if total_minutes == 0:
            self.chart_minutes.show_empty(
                "当前区间暂无运动时长",
                "暂无训练时长",
                "记录跑步、步行、骑行、游泳或健身后显示。",
            )
            return

        kind_order = list(KIND_LABELS.keys())
        ordered: list[tuple[Kind, int]] = sorted(
            ((k, analysis.minutes_by_kind.get(k, 0)) for k in kind_order),
            key=lambda item: (-item[1], kind_order.index(item[0])),
        )
        top_kind, top_min = ordered[0]
        self.chart_minutes.show_chart(
            f"共 {total_minutes} 分钟，{KIND_LABELS[top_kind]}最多（{top_min} 分钟）"
        )

        ax = self.chart_minutes.canvas.reset_axes()
        style_axes(ax, grid_axis="x")
        ax.spines["bottom"].set_visible(False)

        labels = [KIND_LABELS[k] for k, _ in ordered]
        values = [m for _, m in ordered]
        colors = [
            KIND_COLORS[k][0] if m > 0 else "#E2E8F0"
            for k, m in ordered
        ]
        y_pos = list(range(len(ordered)))
        bars = ax.barh(y_pos, values, height=0.52, color=colors, edgecolor="none", zorder=3)
        ax.set_yticks(y_pos)
        ax.set_yticklabels(labels, fontsize=9.0, color=COLORS["text_primary"])
        ax.set_xticks([])
        ax.invert_yaxis()

        max_val = max(values)
        ax.set_xlim(0, max_val * 1.32)
        pad = max(1.0, max_val * 0.035)
        for bar, val in zip(bars, values):
            ax.text(
                val + pad,
                bar.get_y() + bar.get_height() / 2.0,
                f"{val} 分钟",
                va="center",
                ha="left",
                fontsize=8.3,
                color=COLORS["text_primary"] if val > 0 else COLORS["text_muted"],
            )
        self.chart_minutes.canvas.figure.subplots_adjust(left=0.14, right=0.95, top=0.93, bottom=0.07)
        self.chart_minutes.canvas.draw_idle()

    # ------------------------------------------------------------------
    # 图 3：跑步配速趋势（Y 轴反转，数值越低越快，完整时间轴对齐）
    # ------------------------------------------------------------------
    def _render_pace_chart(self, analysis: Analysis, start: date, end: date) -> None:
        items = sorted(analysis.pace_by_day.items(), key=lambda item: item[0])
        if not items:
            self.chart_pace.show_empty(
                "数值越低越快 · 暂无含距离的跑步记录",
                "暂无跑步配速",
                "录入跑步并填写距离（> 0 km）后自动计算。",
            )
            return

        days = [d for d, _ in items]
        paces = [p for _, p in items]
        best_pace = min(paces)
        avg_pace = sum(paces) / len(paces)
        if len(items) == 1:
            summary = f"数值越低越快 · {days[0].month}/{days[0].day} 配速 {paces[0]:.2f} 分/千米"
        else:
            summary = f"数值越低越快 · 最快 {best_pace:.2f} / 均速 {avg_pace:.2f} 分/千米"
        self.chart_pace.show_chart(summary)

        ax = self.chart_pace.canvas.reset_axes()
        style_axes(ax, grid_axis="y")

        x_vals = [mdates.date2num(d) for d in days]
        line_color = "#0891B2"

        y_min, y_max = min(paces), max(paces)
        y_span = max(0.8, y_max - y_min)
        pad = max(0.45, y_span * 0.28)
        low_limit = max(0.0, y_min - pad)
        high_limit = y_max + pad
        ax.set_ylim(low_limit, high_limit)
        ax.invert_yaxis()  # 更快（数值更低）的配速在上方

        if len(items) == 1:
            ax.plot(
                x_vals,
                paces,
                marker="o",
                markersize=7.5,
                color=line_color,
                markerfacecolor=line_color,
                markeredgecolor="#FFFFFF",
                markeredgewidth=1.6,
                linestyle="None",
                zorder=4,
            )
        else:
            ax.plot(
                x_vals,
                paces,
                color=line_color,
                linewidth=2.2,
                marker="o",
                markersize=6.0,
                markerfacecolor=line_color,
                markeredgecolor="#FFFFFF",
                markeredgewidth=1.4,
                zorder=4,
            )
            ax.fill_between(x_vals, paces, high_limit, color=line_color, alpha=0.09, zorder=2)

        if len(items) <= 8:
            for xv, yv in zip(x_vals, paces):
                ax.annotate(
                    f"{yv:.2f}",
                    xy=(xv, yv),
                    xytext=(0, 7),
                    textcoords="offset points",
                    ha="center",
                    fontsize=8.0,
                    color=COLORS["text_primary"],
                )

        span_days = max(1, (end - start).days + 1)
        x_margin = 0.6 if span_days <= 14 else max(0.8, span_days * 0.03)
        ax.set_xlim(mdates.date2num(start) - x_margin, mdates.date2num(end) + x_margin)
        format_date_axis(ax, start, end, max_ticks=6)
        ax.set_ylabel("分/千米", fontsize=8.5, labelpad=4)

        hover_pts = [
            (xv, yv, f"{d.month}/{d.day} · {yv:.2f} 分/千米")
            for d, xv, yv in zip(days, x_vals, paces)
        ]
        _attach_hover(self.chart_pace.canvas, ax, hover_pts)
        self.chart_pace.canvas.figure.subplots_adjust(left=0.14, right=0.96, top=0.90, bottom=0.18)
        self.chart_pace.canvas.draw_idle()

    # ------------------------------------------------------------------
    # 图 4：每日热量摄入（完整时间轴、缺测留空、0 kcal 圆点、目标虚线）
    # ------------------------------------------------------------------
    def _render_intake_chart(
        self,
        analysis: Analysis,
        start: date,
        end: date,
        goals: Goals,
    ) -> None:
        items = sorted(analysis.intake_by_day.items(), key=lambda item: item[0])
        recorded = [(d, v) for d, v in items if v is not None]
        if not recorded:
            self.chart_intake.show_empty(
                "当前区间暂无饮食记录",
                "暂无热量摄入",
                "前往“饮食”页记录餐食后显示每日柱状图。",
            )
            return

        avg_kcal = sum(v for _, v in recorded) / len(recorded)
        max_kcal = max(v for _, v in recorded)
        self.chart_intake.show_chart(
            f"已记 {len(recorded)} 天，日均 {avg_kcal:.0f} kcal（空白为未记录）"
        )

        ax = self.chart_intake.canvas.reset_axes()
        style_axes(ax, grid_axis="y")

        positive = [(d, v) for d, v in recorded if v > 0]
        zeros = [(d, v) for d, v in recorded if v == 0]
        span_days = max(1, (end - start).days + 1)
        bar_w = 0.44 if span_days <= 3 else (0.56 if span_days <= 14 else 0.72)

        hover_pts: list[tuple[float, float, str]] = []
        if positive:
            px = [mdates.date2num(d) for d, _ in positive]
            py = [v for _, v in positive]
            ax.bar(px, py, width=bar_w, color="#14B8A6", edgecolor="none", zorder=3)
            if len(recorded) <= 8:
                for xv, yv in zip(px, py):
                    ax.annotate(
                        str(yv),
                        xy=(xv, yv),
                        xytext=(0, 4),
                        textcoords="offset points",
                        ha="center",
                        fontsize=7.8,
                        color=COLORS["text_primary"],
                    )
            hover_pts.extend(
                (xv, float(yv), f"{d.month}/{d.day} · {yv} kcal")
                for d, xv, yv in zip([i[0] for i in positive], px, py)
            )

        if zeros:
            zx = [mdates.date2num(d) for d, _ in zeros]
            ax.scatter(
                zx,
                [0] * len(zx),
                s=36,
                color=COLORS["info"],
                edgecolors="#FFFFFF",
                linewidths=1.2,
                zorder=5,
                clip_on=False,
            )
            hover_pts.extend(
                (xv, 0.0, f"{d.month}/{d.day} · 0 kcal（已记录）")
                for d, xv in zip([i[0] for i in zeros], zx)
            )

        target_kcal = goals.daily_kcal
        top_ref = max(max_kcal, target_kcal or 0, 100)
        ax.set_ylim(0, top_ref * 1.24)

        x_margin = 0.6 if span_days <= 14 else max(0.8, span_days * 0.03)
        x_lo = mdates.date2num(start) - x_margin
        x_hi = mdates.date2num(end) + x_margin
        ax.set_xlim(x_lo, x_hi)

        if target_kcal is not None:
            ax.axhline(
                target_kcal,
                color=COLORS["warning"],
                linestyle="--",
                linewidth=1.2,
                alpha=0.85,
                zorder=4,
            )
            ax.text(
                x_hi - (x_hi - x_lo) * 0.015,
                target_kcal,
                f" 目标 {target_kcal} kcal ",
                va="bottom",
                ha="right",
                fontsize=7.8,
                color=COLORS["warning_text"],
                bbox={"facecolor": "#FFFFFF", "edgecolor": "none", "alpha": 0.85, "pad": 1.0},
                zorder=6,
            )

        if zeros:
            legend_handles = [
                Line2D(
                    [0], [0], marker="o", color="none",
                    markerfacecolor=COLORS["info"], markeredgecolor="#FFFFFF",
                    markersize=6, label="0 kcal（已记录）",
                ),
                Patch(facecolor="#FFFFFF", edgecolor=COLORS["border_strong"], label="空白：未记录"),
            ]
            ax.legend(
                handles=legend_handles,
                loc="upper left",
                frameon=False,
                fontsize=7.5,
                ncol=2,
                handlelength=1.0,
                columnspacing=1.0,
            )

        format_date_axis(ax, start, end, max_ticks=6)
        ax.set_ylabel("kcal", fontsize=8.5, labelpad=4)
        _attach_hover(self.chart_intake.canvas, ax, hover_pts)
        self.chart_intake.canvas.figure.subplots_adjust(left=0.14, right=0.96, top=0.90, bottom=0.18)
        self.chart_intake.canvas.draw_idle()

    # ------------------------------------------------------------------
    # 图 5：餐次热量占比（MEAL_COLORS，圆润堆叠条 + 单行图例，不重复百分比）
    # ------------------------------------------------------------------
    def _render_meal_pct_chart(self, analysis: Analysis) -> None:
        total_kcal = sum(v for v in analysis.intake_by_day.values() if v is not None)
        if not analysis.meal_pct or total_kcal <= 0:
            self.chart_meal_pct.show_empty(
                "暂无有效热量摄入",
                "暂无餐次占比",
                "有大于 0 kcal 的饮食记录后自动展示。",
            )
            return

        self.chart_meal_pct.show_chart(f"区间总摄入 {total_kcal} kcal")
        ax = self.chart_meal_pct.canvas.reset_axes()
        ax.axis("off")

        slot_order: list[Slot] = list(SLOT_LABELS.keys())
        ordered = [(s, analysis.meal_pct.get(s, 0.0)) for s in slot_order]

        bar_y = 0.08
        bar_h = 0.44
        clip_patch = FancyBboxPatch(
            (0.0, bar_y),
            100.0,
            bar_h,
            boxstyle="round,pad=0.0,rounding_size=1.6",
            mutation_aspect=0.04,
            transform=ax.transData,
        )
        ax.add_patch(
            FancyBboxPatch(
                (0.0, bar_y),
                100.0,
                bar_h,
                boxstyle="round,pad=0.0,rounding_size=1.6",
                mutation_aspect=0.04,
                facecolor=COLORS["bg_muted"],
                edgecolor="none",
                zorder=1,
            )
        )

        left = 0.0
        legend_handles: list[Patch] = []
        for slot, pct in ordered:
            color = MEAL_COLORS[slot][0]
            legend_handles.append(
                Patch(facecolor=color, edgecolor="none", label=f"{SLOT_LABELS[slot]} {pct:.1f}%")
            )
            if pct <= 0.0:
                continue
            bars = ax.barh(
                [bar_y + bar_h / 2.0],
                [pct],
                left=[left],
                height=bar_h,
                color=color,
                edgecolor="#FFFFFF",
                linewidth=1.2,
                zorder=3,
            )
            for b in bars:
                b.set_clip_path(clip_patch)
            if pct >= 12.0:
                ax.text(
                    left + pct / 2.0,
                    bar_y + bar_h / 2.0,
                    f"{pct:.0f}%",
                    ha="center",
                    va="center",
                    fontsize=8.2,
                    fontweight="bold",
                    color="#FFFFFF",
                    zorder=4,
                )
            left += pct

        ax.set_xlim(0, 100)
        ax.set_ylim(-0.48, 0.72)
        ax.legend(
            handles=legend_handles,
            loc="lower center",
            bbox_to_anchor=(0.5, 0.02),
            ncol=4,
            frameon=False,
            fontsize=8.0,
            handlelength=1.0,
            columnspacing=1.0,
            handletextpad=0.4,
        )
        self.chart_meal_pct.canvas.figure.subplots_adjust(left=0.03, right=0.97, top=0.92, bottom=0.06)
        self.chart_meal_pct.canvas.draw_idle()

    # ------------------------------------------------------------------
    # 图 6：体重变化趋势（完整时间轴对齐 + 目标虚线）
    # ------------------------------------------------------------------
    def _render_weight_chart(
        self,
        analysis: Analysis,
        start: date,
        end: date,
        goals: Goals,
    ) -> None:
        series: list[Weight] = analysis.weights
        if not series:
            self.chart_weight.show_empty(
                "当前区间暂无体重记录",
                "暂无体重数据",
                "前往“体重”页记录测量后显示变化趋势。",
            )
            return

        if len(series) == 1:
            only = series[0]
            self.chart_weight.show_chart(
                f"{only.day.month}/{only.day.day} · {only.kg:.1f} kg，再记录一次即可查看变化趋势"
            )
        else:
            self.chart_weight.show_chart(
                f"{series[0].kg:.1f} → {series[-1].kg:.1f} kg，共 {len(series)} 次记录"
            )

        ax = self.chart_weight.canvas.reset_axes()
        style_axes(ax, grid_axis="y")

        days = [w.day for w in series]
        kgs = [w.kg for w in series]
        x_vals = [mdates.date2num(d) for d in days]
        target = goals.target_kg

        all_y = list(kgs) + ([target] if target is not None else [])
        y_min, y_max = min(all_y), max(all_y)
        y_span = max(1.0, y_max - y_min)
        pad = max(0.55, y_span * 0.28)
        bottom_limit = max(0.0, y_min - pad)
        ax.set_ylim(bottom_limit, y_max + pad)

        if len(series) == 1:
            ax.plot(
                x_vals,
                kgs,
                marker="o",
                markersize=7.5,
                color=COLORS["primary"],
                markerfacecolor=COLORS["primary"],
                markeredgecolor="#FFFFFF",
                markeredgewidth=1.6,
                linestyle="None",
                zorder=4,
            )
        else:
            ax.plot(
                x_vals,
                kgs,
                color=COLORS["primary"],
                linewidth=2.2,
                marker="o",
                markersize=6.0,
                markerfacecolor=COLORS["primary"],
                markeredgecolor="#FFFFFF",
                markeredgewidth=1.4,
                zorder=4,
            )
            ax.fill_between(x_vals, kgs, bottom_limit, color=COLORS["primary"], alpha=0.09, zorder=2)

        if len(series) <= 8:
            for xv, yv in zip(x_vals, kgs):
                ax.annotate(
                    f"{yv:.1f}",
                    xy=(xv, yv),
                    xytext=(0, 7),
                    textcoords="offset points",
                    ha="center",
                    fontsize=8.0,
                    color=COLORS["text_primary"],
                )

        span_days = max(1, (end - start).days + 1)
        x_margin = 0.6 if span_days <= 14 else max(0.8, span_days * 0.03)
        x_lo = mdates.date2num(start) - x_margin
        x_hi = mdates.date2num(end) + x_margin
        ax.set_xlim(x_lo, x_hi)

        if target is not None:
            ax.axhline(
                target,
                color=COLORS["warning"],
                linestyle="--",
                linewidth=1.2,
                alpha=0.85,
                zorder=3,
            )
            ax.text(
                x_hi - (x_hi - x_lo) * 0.015,
                target,
                f" 目标 {target:.1f} kg ",
                va="bottom",
                ha="right",
                fontsize=7.8,
                color=COLORS["warning_text"],
                bbox={"facecolor": "#FFFFFF", "edgecolor": "none", "alpha": 0.85, "pad": 1.0},
                zorder=5,
            )

        format_date_axis(ax, start, end, max_ticks=6)
        ax.set_ylabel("kg", fontsize=8.5, labelpad=4)

        hover_pts = [
            (xv, yv, f"{d.month}/{d.day} · {yv:.1f} kg")
            for d, xv, yv in zip(days, x_vals, kgs)
        ]
        _attach_hover(self.chart_weight.canvas, ax, hover_pts)
        self.chart_weight.canvas.figure.subplots_adjust(left=0.14, right=0.96, top=0.90, bottom=0.18)
        self.chart_weight.canvas.draw_idle()
