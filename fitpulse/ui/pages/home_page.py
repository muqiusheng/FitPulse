"""首页：展示今日热量、本周运动、最新体重、目标进度看板与快捷入口。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from fitpulse.models import FitPulseError, Progress
from fitpulse.services.goals import GoalService
from fitpulse.services.meals import MealService
from fitpulse.services.profile_weight import ProfileWeightService
from fitpulse.services.workouts import WorkoutService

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

_WEEKDAY_CN = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")


def _progress_bar_style(tone: str) -> str:
    """按语义色调生成 QProgressBar 样式表。"""
    chunk_colors = {
        "primary": COLORS["primary"],
        "success": COLORS["success_text"],
        "warning": COLORS["warning_text"],
        "danger": COLORS["danger_solid"],
        "neutral": COLORS["border_strong"],
    }
    chunk = chunk_colors.get(tone, COLORS["primary"])
    track = COLORS["danger_bg"] if tone == "danger" else COLORS["bg_hover"]
    return (
        "QProgressBar {"
        f" background-color: {track};"
        " border: none;"
        " border-radius: 5px;"
        "}"
        "QProgressBar::chunk {"
        f" background-color: {chunk};"
        " border-radius: 5px;"
        "}"
    )


class _GoalProgressRow(QWidget):
    """目标进度看板中的单条进度行（标题 + 徽章 + 右对齐数值 + 进度条 + 说明）。"""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 2, 0, 2)
        root.setSpacing(6)

        header_row = QHBoxLayout()
        header_row.setSpacing(10)

        self.title_label = QLabel(title)
        self.title_label.setStyleSheet(
            f"color: {COLORS['text_primary']}; font-size: 13px; font-weight: 600;"
        )
        self.badge = StatusBadge("设置目标", "info")
        self.value_label = QLabel("--")
        self.value_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.value_label.setStyleSheet(
            f"color: {COLORS['text_primary']}; font-size: 13px; font-weight: 700;"
        )

        header_row.addWidget(self.title_label)
        header_row.addWidget(self.badge)
        header_row.addStretch(1)
        header_row.addWidget(self.value_label)
        root.addLayout(header_row)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(10)
        self.bar.setStyleSheet(_progress_bar_style("neutral"))
        root.addWidget(self.bar)

        self.detail_label = QLabel("")
        self.detail_label.setWordWrap(True)
        self.detail_label.setObjectName("MetricHint")
        root.addWidget(self.detail_label)

    def update_state(
        self,
        *,
        value_text: str,
        percent: int,
        bar_tone: str,
        badge_text: str,
        badge_tone: str,
        detail_text: str,
        alert: bool = False,
    ) -> None:
        self.value_label.setText(value_text)
        value_color = COLORS["danger_text"] if alert else COLORS["text_primary"]
        self.value_label.setStyleSheet(
            f"color: {value_color}; font-size: 13px; font-weight: 700;"
        )

        self.bar.setValue(max(0, min(100, percent)))
        self.bar.setStyleSheet(_progress_bar_style(bar_tone))

        self.badge.setText(badge_text)
        self.badge.set_tone(badge_tone)

        self.detail_label.setText(detail_text)
        detail_color = COLORS["danger_text"] if alert else COLORS["text_muted"]
        self.detail_label.setStyleSheet(f"color: {detail_color}; font-size: 12px;")


class HomePage(BasePage):
    """FitPulse 首页总览动态看板。"""

    navigate_requested = Signal(str)

    def __init__(
        self,
        db: Database | None = None,
        parent: QWidget | None = None,
        *,
        today_fn: Callable[[], date] = date.today,
    ) -> None:
        super().__init__(db=db, parent=parent)
        self._today_fn = today_fn
        self.goal_service: GoalService | None = (
            GoalService(db, today_fn=today_fn) if db is not None else None
        )
        self.profile_service: ProfileWeightService | None = (
            ProfileWeightService(db, today_fn=today_fn) if db is not None else None
        )
        self.workout_service: WorkoutService | None = (
            WorkoutService(db, today_fn=today_fn) if db is not None else None
        )
        self.meal_service: MealService | None = (
            MealService(db, today_fn=today_fn) if db is not None else None
        )
        self._latest_progress: Progress | None = None

        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        # 1. 页眉与三个快捷入口
        self.header = PageHeader(
            title="今日健康总览",
            subtitle=self._format_subtitle(self._today_fn()),
        )
        self.btn_quick_workout = make_button("+ 记运动", "primary")
        self.btn_quick_meal = make_button("+ 记饮食", "secondary")
        self.btn_quick_weight = make_button("+ 记体重", "secondary")

        self.btn_quick_workout.clicked.connect(
            lambda: self.navigate_requested.emit("workouts")
        )
        self.btn_quick_meal.clicked.connect(
            lambda: self.navigate_requested.emit("meals")
        )
        self.btn_quick_weight.clicked.connect(
            lambda: self.navigate_requested.emit("weights")
        )

        self.header.add_action(self.btn_quick_workout)
        self.header.add_action(self.btn_quick_meal)
        self.header.add_action(self.btn_quick_weight)
        self.body_layout.addWidget(self.header)

        # 读取异常提示条
        self.error_banner = QLabel("")
        self.error_banner.setWordWrap(True)
        self.error_banner.setStyleSheet(
            f"color: {COLORS['danger_text']}; background-color: {COLORS['danger_bg']}; "
            "border-radius: 9px; padding: 10px 14px; font-size: 12px;"
        )
        self.error_banner.setVisible(False)
        self.body_layout.addWidget(self.error_banner)

        # 2. 三大核心状态卡片（点击可直接进入对应模块）
        metrics_grid = QGridLayout()
        metrics_grid.setSpacing(16)
        for col in range(3):
            metrics_grid.setColumnStretch(col, 1)

        self.card_intake = MetricCard(
            title="今日饮食摄入",
            value="--",
            unit="kcal",
            hint="待记录 · 点击进入饮食记录页",
            badge_text="待记录",
            badge_tone="neutral",
            clickable=True,
        )
        self.card_intake.clicked.connect(lambda: self.navigate_requested.emit("meals"))

        self.card_week_workouts = MetricCard(
            title="本周运动次数",
            value="0",
            unit="次",
            hint="本周一至今日累计 · 点击记录运动",
            badge_text="设置目标",
            badge_tone="info",
            clickable=True,
        )
        self.card_week_workouts.clicked.connect(
            lambda: self.navigate_requested.emit("workouts")
        )

        self.card_weight = MetricCard(
            title="最近一次体重",
            value="--",
            unit="kg",
            hint="暂无称重记录 · 点击记录体重",
            badge_text="待记录",
            badge_tone="neutral",
            clickable=True,
        )
        self.card_weight.clicked.connect(
            lambda: self.navigate_requested.emit("weights")
        )

        metrics_grid.addWidget(self.card_intake, 0, 0)
        metrics_grid.addWidget(self.card_week_workouts, 0, 1)
        metrics_grid.addWidget(self.card_weight, 0, 2)
        self.body_layout.addLayout(metrics_grid)

        # 3. 目标完成进度看板卡片
        self.progress_card = CardFrame(padding=(22, 18, 22, 20), spacing=14)
        progress_header = QHBoxLayout()
        progress_header.setSpacing(12)

        progress_title_col = QVBoxLayout()
        progress_title_col.setSpacing(2)
        progress_title = QLabel("目标完成进度")
        progress_title.setObjectName("SectionTitle")
        progress_subtitle = QLabel("结合当前目标与本周、今日真实记录实时计算")
        progress_subtitle.setObjectName("PageSubtitle")
        progress_title_col.addWidget(progress_title)
        progress_title_col.addWidget(progress_subtitle)

        self.btn_adjust_goals = make_button("调整目标", "secondary")
        self.btn_adjust_goals.clicked.connect(
            lambda: self.navigate_requested.emit("profile")
        )

        progress_header.addLayout(progress_title_col, 1)
        progress_header.addWidget(self.btn_adjust_goals, 0, Qt.AlignmentFlag.AlignVCenter)
        self.progress_card.content_layout.addLayout(progress_header)

        self.row_weight_progress = _GoalProgressRow("体重目标进度")
        self.row_week_progress = _GoalProgressRow("本周运动完成进度")
        self.row_kcal_progress = _GoalProgressRow("今日热量进度")

        # 保留直观的 QProgressBar 引用，便于外部或测试检查
        self.pb_weight = self.row_weight_progress.bar
        self.pb_week = self.row_week_progress.bar
        self.pb_kcal = self.row_kcal_progress.bar

        self.progress_card.content_layout.addWidget(self.row_weight_progress)
        self.progress_card.content_layout.addWidget(self.row_week_progress)
        self.progress_card.content_layout.addWidget(self.row_kcal_progress)
        self.body_layout.addWidget(self.progress_card)

        # 4. 智能首次引导卡片（仅在既无档案又无任何运动/饮食/体重记录时显示）
        self.onboarding_card = EmptyStateCard(
            title="欢迎使用 FitPulse 个人健身与健康管理系统",
            description=(
                "基础框架与本地 SQLite 存储已就绪。先完善个人资料并记录一次体重，"
                "即可自动计算 BMI 并开启目标追踪与 6 项可视化统计分析。"
            ),
            action_text="前往“我的”完善资料",
            on_action=lambda: self.navigate_requested.emit("profile"),
            badge_text="首次使用引导",
        )
        self.body_layout.addWidget(self.onboarding_card)

        # 5. 快捷提示条
        tip_card = CardFrame(padding=(18, 14, 18, 14))
        tip_row = QHBoxLayout()
        tip_title = QLabel("使用提示")
        tip_title.setObjectName("SectionTitle")
        tip_desc = QLabel(
            "所有记录均保存在本机 data/fitpulse.db，完全离线运行；"
            "修改任意页面记录或目标后，首页看板将立即同步更新。"
        )
        tip_desc.setObjectName("PageSubtitle")
        tip_desc.setWordWrap(True)
        tip_row.addWidget(tip_title)
        tip_row.addSpacing(12)
        tip_row.addWidget(tip_desc, 1)
        tip_card.content_layout.addLayout(tip_row)
        self.body_layout.addWidget(tip_card)

        self.body_layout.addStretch(1)

        # Tab 键顺序
        self.setTabOrder(self.btn_quick_workout, self.btn_quick_meal)
        self.setTabOrder(self.btn_quick_meal, self.btn_quick_weight)
        self.setTabOrder(self.btn_quick_weight, self.btn_adjust_goals)

    @staticmethod
    def _format_subtitle(today: date) -> str:
        weekday = _WEEKDAY_CN[today.weekday()]
        return f"{today.strftime('%Y年%m月%d日')} {weekday} · 一眼掌握饮食热量、本周运动与体重变化"

    def _has_any_user_data(self) -> bool:
        """判断是否已存在个人档案或任意一条运动/饮食/体重记录。"""
        assert self.profile_service is not None
        assert self.workout_service is not None
        assert self.meal_service is not None

        if self.profile_service.get_profile() is not None:
            return True
        if self.profile_service.list_weights(page=1, size=1).total > 0:
            return True
        if self.workout_service.list_workouts(page=1, size=1).total > 0:
            return True
        if self.meal_service.list_meals(page=1, size=1).total > 0:
            return True
        return False

    def _render_intake(self, progress: Progress) -> None:
        intake = progress.intake_kcal
        daily_target = progress.goals.daily_kcal
        kcal_left = progress.kcal_left

        # 顶部指标卡
        if intake is None:
            hint = (
                f"待记录 · 每日目标 {daily_target} kcal"
                if daily_target is not None
                else "待记录 · 去设置目标"
            )
            self.card_intake.set_data(
                value="--",
                unit="kcal",
                hint=hint,
                badge_text="待记录",
                badge_tone="neutral",
            )
        elif daily_target is None or kcal_left is None:
            self.card_intake.set_data(
                value=str(intake),
                unit="kcal",
                hint="今日已记录 · 去设置目标以跟踪热量上限",
                badge_text="去设置目标",
                badge_tone="info",
            )
        elif kcal_left > 0:
            self.card_intake.set_data(
                value=str(intake),
                unit="kcal",
                hint=f"目标 {daily_target} kcal · 剩余 {kcal_left} kcal",
                badge_text=f"剩余 {kcal_left} kcal",
                badge_tone="success",
            )
        elif kcal_left == 0:
            self.card_intake.set_data(
                value=str(intake),
                unit="kcal",
                hint=f"目标 {daily_target} kcal · 恰好达到每日目标",
                badge_text="恰好达到",
                badge_tone="success",
            )
        else:
            over = abs(kcal_left)
            self.card_intake.set_data(
                value=str(intake),
                unit="kcal",
                hint=f"目标 {daily_target} kcal · 超出 {over} kcal",
                badge_text=f"超出 {over} kcal",
                badge_tone="danger",
            )

        # 进度条行
        if daily_target is None:
            val_text = f"{intake} kcal" if intake is not None else "-- kcal"
            self.row_kcal_progress.update_state(
                value_text=val_text,
                percent=0,
                bar_tone="neutral",
                badge_text="设置目标",
                badge_tone="info",
                detail_text="尚未设置每日热量目标，点击右上角“调整目标”即可配置。",
            )
            return

        if intake is None or kcal_left is None:
            self.row_kcal_progress.update_state(
                value_text=f"-- / {daily_target} kcal",
                percent=0,
                bar_tone="neutral",
                badge_text="待记录",
                badge_tone="neutral",
                detail_text="今日尚未记录饮食 · 待记录，点击“+ 记饮食”添加首餐。",
            )
            return

        ratio = 100.0 * intake / daily_target
        bar_pct = min(100, int(round(ratio)))
        if kcal_left < 0:
            over = abs(kcal_left)
            self.row_kcal_progress.update_state(
                value_text=f"{intake} / {daily_target} kcal",
                percent=100,
                bar_tone="danger",
                badge_text=f"超出 {over} kcal",
                badge_tone="danger",
                detail_text=f"已摄入 {ratio:.1f}%，超出每日目标 {over} kcal，请注意控制后续摄入。",
                alert=True,
            )
        elif kcal_left == 0:
            self.row_kcal_progress.update_state(
                value_text=f"{intake} / {daily_target} kcal",
                percent=100,
                bar_tone="success",
                badge_text="恰好达到",
                badge_tone="success",
                detail_text="已摄入 100.0%，今日热量恰好达到每日目标。",
            )
        else:
            self.row_kcal_progress.update_state(
                value_text=f"{intake} / {daily_target} kcal",
                percent=bar_pct,
                bar_tone="primary",
                badge_text=f"剩余 {kcal_left} kcal",
                badge_tone="success",
                detail_text=f"已摄入 {ratio:.1f}%，距离每日上限还剩 {kcal_left} kcal。",
            )

    def _render_workouts(self, progress: Progress, today: date) -> None:
        count = progress.week_count
        target = progress.goals.weekly_sessions
        remaining = progress.week_remaining
        week_start = today - timedelta(days=today.weekday())
        week_range = f"{week_start.strftime('%m-%d')} 至 {today.strftime('%m-%d')}"

        # 顶部指标卡
        if target is None or remaining is None:
            self.card_week_workouts.set_data(
                value=str(count),
                unit="次",
                hint=f"本周一至今（{week_range}）· 设置目标追踪进度",
                badge_text="设置目标",
                badge_tone="info",
            )
            self.row_week_progress.update_state(
                value_text=f"{count} 次",
                percent=0,
                bar_tone="neutral",
                badge_text="设置目标",
                badge_tone="info",
                detail_text=f"本周统计区间 {week_range}（不含上周日），尚未设置每周运动次数目标。",
            )
            return

        ratio = min(100.0, 100.0 * count / target)
        bar_pct = int(round(ratio))

        if remaining == 0:
            self.card_week_workouts.set_data(
                value=str(count),
                unit="次",
                hint=f"目标 {target} 次 · 已完成本周目标",
                badge_text="已完成本周目标",
                badge_tone="success",
            )
            self.row_week_progress.update_state(
                value_text=f"{count} / {target} 次",
                percent=100,
                bar_tone="success",
                badge_text="已完成",
                badge_tone="success",
                detail_text=f"本周统计区间 {week_range}，已完成本周运动目标（{count}/{target} 次）。",
            )
        else:
            self.card_week_workouts.set_data(
                value=str(count),
                unit="次",
                hint=f"目标 {target} 次 · 还差 {remaining} 次",
                badge_text=f"还差 {remaining} 次",
                badge_tone="info",
            )
            self.row_week_progress.update_state(
                value_text=f"{count} / {target} 次",
                percent=bar_pct,
                bar_tone="primary",
                badge_text=f"还差 {remaining} 次",
                badge_tone="info",
                detail_text=f"本周统计区间 {week_range}，已完成 {ratio:.1f}%，距离目标还差 {remaining} 次。",
            )

    def _render_weight(self, progress: Progress) -> None:
        latest = progress.latest
        target = progress.goals.target_kg
        baseline = progress.goals.baseline_kg
        pct = progress.weight_pct

        # 顶部指标卡
        if latest is None:
            hint = (
                f"暂无称重记录 · 目标 {target:.1f} kg"
                if target is not None
                else "暂无称重记录 · 点击记录体重"
            )
            self.card_weight.set_data(
                value="--",
                unit="kg",
                hint=hint,
                badge_text="待记录",
                badge_tone="neutral",
            )
        elif target is None or baseline is None or pct is None:
            self.card_weight.set_data(
                value=f"{latest.kg:.1f}",
                unit="kg",
                hint=f"{latest.kg:.1f} kg · {latest.day.isoformat()}",
                badge_text="设置目标",
                badge_tone="info",
            )
        elif pct >= 100.0:
            self.card_weight.set_data(
                value=f"{latest.kg:.1f}",
                unit="kg",
                hint=f"{latest.kg:.1f} kg · {latest.day.isoformat()} · 目标 {target:.1f} kg",
                badge_text="已达标",
                badge_tone="success",
            )
        elif baseline == target and latest.kg != target:
            self.card_weight.set_data(
                value=f"{latest.kg:.1f}",
                unit="kg",
                hint=f"{latest.kg:.1f} kg · {latest.day.isoformat()} · 目标 {target:.1f} kg",
                badge_text="进度 0.0%",
                badge_tone="warning",
            )
        else:
            self.card_weight.set_data(
                value=f"{latest.kg:.1f}",
                unit="kg",
                hint=f"{latest.kg:.1f} kg · {latest.day.isoformat()} · 目标 {target:.1f} kg",
                badge_text=f"进度 {pct:.1f}%",
                badge_tone="info",
            )

        # 进度条行
        if target is None or baseline is None:
            self.row_weight_progress.update_state(
                value_text="未设置",
                percent=0,
                bar_tone="neutral",
                badge_text="设置目标",
                badge_tone="info",
                detail_text="尚未设置目标体重；设置时将自动以当前最新体重作为起始基准。",
            )
            return

        if latest is None or pct is None:
            self.row_weight_progress.update_state(
                value_text=f"目标 {target:.1f} kg",
                percent=0,
                bar_tone="neutral",
                badge_text="待记录",
                badge_tone="neutral",
                detail_text=f"起始 {baseline:.1f} kg → 目标 {target:.1f} kg · 当前缺少称重记录，待记录。",
            )
            return

        current = latest.kg
        chain = f"起始 {baseline:.1f} kg → 当前 {current:.1f} kg → 目标 {target:.1f} kg"
        if baseline == target:
            if current == target:
                self.row_weight_progress.update_state(
                    value_text="100.0%",
                    percent=100,
                    bar_tone="success",
                    badge_text="已达标",
                    badge_tone="success",
                    detail_text=f"{chain} · 恰好维持在目标体重。",
                )
            else:
                diff = current - target
                self.row_weight_progress.update_state(
                    value_text="0.0%",
                    percent=0,
                    bar_tone="warning",
                    badge_text=f"偏差 {diff:+.1f} kg",
                    badge_tone="warning",
                    detail_text=f"{chain} · 当前与维持目标偏差 {diff:+.1f} kg。",
                )
            return

        if pct >= 100.0:
            self.row_weight_progress.update_state(
                value_text="100.0%",
                percent=100,
                bar_tone="success",
                badge_text="已达标",
                badge_tone="success",
                detail_text=f"{chain} · 恭喜，已达到目标体重！",
            )
        else:
            self.row_weight_progress.update_state(
                value_text=f"{pct:.1f}%",
                percent=int(round(pct)),
                bar_tone="primary",
                badge_text="进行中",
                badge_tone="info",
                detail_text=f"{chain} · 当前完成 {pct:.1f}%。",
            )

    def refresh_data(self) -> None:
        """从服务层读取最新目标进度与数据状态并刷新首页看板。"""
        today = self._today_fn()
        self.header.subtitle_label.setText(self._format_subtitle(today))
        self.error_banner.setVisible(False)
        self.error_banner.setText("")

        if self.goal_service is None:
            self._latest_progress = None
            self.onboarding_card.setVisible(True)
            return

        try:
            progress = self.goal_service.get_progress()
            has_data = self._has_any_user_data()
        except FitPulseError as exc:
            self.error_banner.setText(exc.message)
            self.error_banner.setVisible(True)
            return

        self._latest_progress = progress
        self._render_intake(progress)
        self._render_workouts(progress, today)
        self._render_weight(progress)
        self.onboarding_card.setVisible(not has_data)
