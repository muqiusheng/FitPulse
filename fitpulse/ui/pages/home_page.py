"""首页：Apple Health + 薄荷健康风格 Bento 总览看板。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from fitpulse.models import (
    KIND_LABELS,
    SLOT_LABELS,
    FitPulseError,
    Meal,
    Progress,
    Slot,
    Workout,
)
from fitpulse.services.facade import FitPulseService

from ..icons import get_icon
from ..theme import COLORS, KIND_COLORS, MEAL_COLORS
from ..widgets import (
    CardFrame,
    PageHeader,
    ProgressMetricCard,
    apply_card_shadow,
    make_button,
    make_icon_circle,
)
from .base import BasePage

if TYPE_CHECKING:
    from fitpulse.storage import Database

_WEEKDAY_CN = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")
_SLOT_ORDER: tuple[Slot, ...] = ("breakfast", "lunch", "dinner", "snack")


def _greeting_for_hour(hour: int) -> str:
    if hour < 12:
        return "早上好"
    if hour < 18:
        return "下午好"
    return "晚上好"


def _clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout() is not None:
            _clear_layout(item.layout())


class _WelcomeBanner(QFrame):
    """空库首次使用的置顶轻量欢迎卡片，兼顾首屏紧凑度与引导感。"""

    def __init__(
        self,
        *,
        on_profile: Callable[[], None],
        on_workout: Callable[[], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("WelcomeBanner")
        self.setStyleSheet(
            "QFrame#WelcomeBanner {"
            "  background: qlineargradient(x1:0, y1:0, x2:1, y2:1, "
            "    stop:0 #E6F7F3, stop:1 #F4FBF9);"
            "  border: 1px solid #AEE6D9;"
            "  border-radius: 16px;"
            "}"
        )
        apply_card_shadow(self, blur=16, y_offset=2, alpha=12)

        row = QHBoxLayout(self)
        row.setContentsMargins(22, 18, 22, 18)
        row.setSpacing(16)

        row.addWidget(
            make_icon_circle("sparkles", COLORS["primary"], "#FFFFFF", size=44, icon_size=21)
        )

        text_col = QVBoxLayout()
        text_col.setSpacing(3)
        title = QLabel("欢迎来到 FitPulse，开启你的健康记录")
        title.setStyleSheet(
            f"color: {COLORS['text_primary']}; font-size: 16px; font-weight: 700;"
        )
        desc = QLabel("先完善个人资料与目标，或直接记下第一笔运动，首页将为你实时呈现进度。")
        desc.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 13px;")
        desc.setWordWrap(True)
        text_col.addWidget(title)
        text_col.addWidget(desc)
        row.addLayout(text_col, 1)

        btn_profile = make_button("完善个人资料", "primary", icon_name="user")
        btn_profile.clicked.connect(on_profile)
        btn_workout = make_button("先记一笔运动", "secondary", icon_name="plus")
        btn_workout.clicked.connect(on_workout)

        row.addWidget(btn_profile)
        row.addWidget(btn_workout)


class _MealOverviewRow(QFrame):
    """首页「今日饮食概览」中的单餐行。"""

    def __init__(
        self,
        slot: Slot,
        *,
        on_quick_add: Callable[[], None],
        show_divider: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.slot = slot
        self.setObjectName("MealOverviewRow")
        border_rule = "border-bottom: 1px solid #EEF3F1;" if show_divider else "border: none;"
        self.setStyleSheet(f"QFrame#MealOverviewRow {{ background: transparent; {border_rule} }}")

        fg, bg, _dark, icon_name = MEAL_COLORS[slot]
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 10, 2, 10)
        row.setSpacing(12)

        row.addWidget(make_icon_circle(icon_name, fg, bg, size=34, icon_size=16))

        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        name_lbl = QLabel(SLOT_LABELS[slot])
        name_lbl.setStyleSheet(
            f"color: {COLORS['text_primary']}; font-size: 14px; font-weight: 600;"
        )
        self.summary_label = QLabel("未记录")
        self.summary_label.setStyleSheet(
            f"color: {COLORS['text_placeholder']}; font-size: 12px;"
        )
        info_col.addWidget(name_lbl)
        info_col.addWidget(self.summary_label)
        row.addLayout(info_col, 1)

        self.kcal_label = QLabel("—")
        self.kcal_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.kcal_label.setStyleSheet(
            f"color: {COLORS['text_muted']}; font-size: 13px; font-weight: 600;"
        )
        self.kcal_label.setMinimumWidth(72)
        row.addWidget(self.kcal_label)

        self.btn_add = make_button("", "ghost")
        self.btn_add.setIcon(get_icon("plus", color=COLORS["text_muted"], size=15))
        self.btn_add.setIconSize(QSize(15, 15))
        self.btn_add.setFixedSize(30, 30)
        self.btn_add.setToolTip(f"记录{SLOT_LABELS[slot]}")
        self.btn_add.clicked.connect(on_quick_add)
        row.addWidget(self.btn_add)

    def set_meals(self, meals: list[Meal]) -> None:
        if not meals:
            self.summary_label.setText("未记录")
            self.summary_label.setStyleSheet(
                f"color: {COLORS['text_placeholder']}; font-size: 12px;"
            )
            self.kcal_label.setText("—")
            self.kcal_label.setStyleSheet(
                f"color: {COLORS['text_placeholder']}; font-size: 13px; font-weight: 500;"
            )
            return

        names = [m.food for m in meals[:3]]
        summary = "、".join(names)
        if len(meals) > 3:
            summary += f" 等 {len(meals)} 项"
        total_kcal = sum(m.kcal for m in meals)

        self.summary_label.setText(summary)
        self.summary_label.setStyleSheet(
            f"color: {COLORS['text_muted']}; font-size: 12px;"
        )
        self.kcal_label.setText(f"{total_kcal} kcal")
        self.kcal_label.setStyleSheet(
            f"color: {COLORS['text_primary']}; font-size: 13px; font-weight: 700;"
        )


class HomePage(BasePage):
    """FitPulse 首页总览动态看板。"""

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
        self._account_name: str | None = None
        self._latest_progress: Progress | None = None

        self._build_ui()
        self.refresh_data()

    def set_account_name(self, name: str | None) -> None:
        """设置当前展示的账号名称，使首页问候语随账号切换同步更新。"""
        self._account_name = name
        self.header.title_label.setText(self._format_greeting(self._today_fn()))

    def set_database(self, db: Database | None) -> None:
        super().set_database(db)
        self._service = (
            FitPulseService(db, today_fn=self._today_fn) if db is not None else None
        )
        self._latest_progress = None

    def _build_ui(self) -> None:
        today = self._today_fn()

        # 1. 顶部自然问候页眉 + 3 个带线性图标的快捷录入按钮（直接弹窗）
        self.header = PageHeader(
            title=self._format_greeting(today),
            subtitle="保持节奏，轻松记录每日饮食、运动与体重变化",
        )
        self.btn_quick_workout = make_button("+ 记运动", "primary", icon_name="activity")
        self.btn_quick_meal = make_button("+ 记饮食", "secondary", icon_name="utensils")
        self.btn_quick_weight = make_button("+ 记体重", "secondary", icon_name="gauge")

        self.btn_quick_workout.clicked.connect(
            lambda: self.quick_add_requested.emit("workouts")
        )
        self.btn_quick_meal.clicked.connect(
            lambda: self.quick_add_requested.emit("meals")
        )
        self.btn_quick_weight.clicked.connect(
            lambda: self.quick_add_requested.emit("weights")
        )

        self.header.add_action(self.btn_quick_workout)
        self.header.add_action(self.btn_quick_meal)
        self.header.add_action(self.btn_quick_weight)
        self.body_layout.addWidget(self.header)

        # 读取异常提示条（默认隐藏）
        self.error_banner = QLabel("")
        self.error_banner.setObjectName("FormError")
        self.error_banner.setWordWrap(True)
        self.error_banner.setVisible(False)
        self.body_layout.addWidget(self.error_banner)

        # 2. 空库首次引导置顶（有任意数据后自动隐藏）
        self.onboarding_card = _WelcomeBanner(
            on_profile=lambda: self.navigate_requested.emit("profile"),
            on_workout=lambda: self.quick_add_requested.emit("workouts"),
        )
        self.onboarding_card.setVisible(False)
        self.body_layout.addWidget(self.onboarding_card)

        # 3. 顶部 3 张融合进度条的核心指标卡片（消除冗余的重复进度看板）
        metrics_grid = QGridLayout()
        metrics_grid.setSpacing(16)
        for col in range(3):
            metrics_grid.setColumnStretch(col, 1)

        self.card_intake = ProgressMetricCard(
            title="今日饮食",
            icon_name="utensils",
            accent_color=COLORS["warning"],
            soft_bg=COLORS["warning_bg"],
        )
        self.card_intake.clicked.connect(lambda: self.navigate_requested.emit("meals"))
        self.card_intake.action_clicked.connect(
            lambda: self.navigate_requested.emit("profile:goals")
        )

        self.card_week_workouts = ProgressMetricCard(
            title="本周运动",
            icon_name="activity",
            accent_color=COLORS["primary"],
            soft_bg=COLORS["primary_soft"],
        )
        self.card_week_workouts.clicked.connect(
            lambda: self.navigate_requested.emit("workouts")
        )
        self.card_week_workouts.action_clicked.connect(
            lambda: self.navigate_requested.emit("profile:goals")
        )

        self.card_weight = ProgressMetricCard(
            title="当前体重",
            icon_name="gauge",
            accent_color=COLORS["info"],
            soft_bg=COLORS["info_bg"],
        )
        self.card_weight.clicked.connect(lambda: self.navigate_requested.emit("weights"))
        self.card_weight.action_clicked.connect(
            lambda: self.navigate_requested.emit("profile:goals")
        )

        # 保留便捷进度条引用，便于外部与测试检查
        self.pb_kcal: QProgressBar = self.card_intake.progress
        self.pb_week: QProgressBar = self.card_week_workouts.progress
        self.pb_weight: QProgressBar = self.card_weight.progress

        metrics_grid.addWidget(self.card_intake, 0, 0)
        metrics_grid.addWidget(self.card_week_workouts, 0, 1)
        metrics_grid.addWidget(self.card_weight, 0, 2)
        self.body_layout.addLayout(metrics_grid)

        # 4. 下方 Bento 双列「今日动态」区
        bento_row = QHBoxLayout()
        bento_row.setSpacing(16)

        # 左列：今日饮食概览（早/午/晚/加餐 4 行）
        self.meals_card = CardFrame(padding=(20, 18, 20, 14), spacing=8)
        self.meals_card.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        meals_head = QHBoxLayout()
        meals_title = QLabel("今日饮食概览")
        meals_title.setObjectName("SectionTitle")
        self.btn_meals_all = make_button("查看全部", "link")
        self.btn_meals_all.clicked.connect(lambda: self.navigate_requested.emit("meals"))
        meals_head.addWidget(meals_title)
        meals_head.addStretch(1)
        meals_head.addWidget(self.btn_meals_all)
        self.meals_card.content_layout.addLayout(meals_head)

        self._meal_rows: dict[Slot, _MealOverviewRow] = {}
        meals_list_box = QVBoxLayout()
        meals_list_box.setContentsMargins(0, 4, 0, 0)
        meals_list_box.setSpacing(0)
        for idx, slot in enumerate(_SLOT_ORDER):
            item_row = _MealOverviewRow(
                slot,
                on_quick_add=lambda: self.quick_add_requested.emit("meals"),
                show_divider=(idx < len(_SLOT_ORDER) - 1),
            )
            self._meal_rows[slot] = item_row
            meals_list_box.addWidget(item_row)
        self.meals_card.content_layout.addLayout(meals_list_box)
        self.meals_card.content_layout.addStretch(1)

        # 右列：最近运动记录（最近 4 条）
        self.workouts_card = CardFrame(padding=(20, 18, 20, 14), spacing=8)
        self.workouts_card.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        workouts_head = QHBoxLayout()
        workouts_title = QLabel("最近运动记录")
        workouts_title.setObjectName("SectionTitle")
        self.btn_workouts_all = make_button("查看全部", "link")
        self.btn_workouts_all.clicked.connect(
            lambda: self.navigate_requested.emit("workouts")
        )
        workouts_head.addWidget(workouts_title)
        workouts_head.addStretch(1)
        workouts_head.addWidget(self.btn_workouts_all)
        self.workouts_card.content_layout.addLayout(workouts_head)

        self._workouts_list_layout = QVBoxLayout()
        self._workouts_list_layout.setContentsMargins(0, 4, 0, 0)
        self._workouts_list_layout.setSpacing(0)
        self.workouts_card.content_layout.addLayout(self._workouts_list_layout)
        self.workouts_card.content_layout.addStretch(1)

        bento_row.addWidget(self.meals_card, 1)
        bento_row.addWidget(self.workouts_card, 1)
        self.body_layout.addLayout(bento_row)

        self.body_layout.addStretch(1)

        # Tab 键顺序
        self.setTabOrder(self.btn_quick_workout, self.btn_quick_meal)
        self.setTabOrder(self.btn_quick_meal, self.btn_quick_weight)

    def _format_greeting(self, today: date) -> str:
        greeting = _greeting_for_hour(datetime.now().hour)
        weekday = _WEEKDAY_CN[today.weekday()]
        if self._account_name:
            return f"{greeting}，{self._account_name} · {today.month} 月 {today.day} 日 {weekday}"
        return f"{greeting}，今天是 {today.month} 月 {today.day} 日 {weekday}"

    def _has_any_user_data(self) -> bool:
        assert self._service is not None
        if self._service.get_profile() is not None:
            return True
        if self._service.list_weights(page=1, size=1).total > 0:
            return True
        if self._service.list_workouts(page=1, size=1).total > 0:
            return True
        if self._service.list_meals(page=1, size=1).total > 0:
            return True
        return False

    def _fetch_today_meals(self, today: date) -> list[Meal]:
        assert self._service is not None
        collected: list[Meal] = []
        page_num = 1
        while True:
            page = self._service.list_meals(today, today, page=page_num, size=100)
            collected.extend(page.items)
            if len(collected) >= page.total or not page.items:
                break
            page_num += 1
        return collected

    def _render_intake(self, progress: Progress) -> None:
        intake = progress.intake_kcal
        daily_target = progress.goals.daily_kcal
        kcal_left = progress.kcal_left

        if intake is None:
            if daily_target is None:
                self.card_intake.set_state(
                    value="--",
                    unit="kcal",
                    hint="今日待记录 · 点击记录首餐",
                    progress=None,
                    tone="neutral",
                    action_text="去设置目标",
                )
            else:
                self.card_intake.set_state(
                    value="--",
                    unit="kcal",
                    hint=f"今日待记录 · 每日目标 {daily_target} kcal",
                    progress=0,
                    tone="neutral",
                    status_text="待记录",
                )
            return

        if daily_target is None or kcal_left is None:
            self.card_intake.set_state(
                value=str(intake),
                unit="kcal",
                hint="今日已记录饮食",
                progress=None,
                tone="neutral",
                action_text="去设置目标",
            )
            return

        pct = min(100, int(round(100.0 * intake / daily_target)))
        if kcal_left > 0:
            self.card_intake.set_state(
                value=str(intake),
                unit="kcal",
                hint=f"目标 {daily_target} kcal · 已摄入 {pct}%",
                progress=pct,
                tone="success",
                status_text=f"剩余 {kcal_left} kcal",
            )
        elif kcal_left == 0:
            self.card_intake.set_state(
                value=str(intake),
                unit="kcal",
                hint=f"目标 {daily_target} kcal · 已摄入 100%",
                progress=100,
                tone="success",
                status_text="恰好达标",
            )
        else:
            over = abs(kcal_left)
            self.card_intake.set_state(
                value=str(intake),
                unit="kcal",
                hint=f"目标 {daily_target} kcal · 请注意控制后续摄入",
                progress=100,
                tone="danger",
                status_text=f"超出 {over} kcal",
            )

    def _render_workouts(self, progress: Progress, today: date) -> None:
        count = progress.week_count
        target = progress.goals.weekly_sessions
        remaining = progress.week_remaining
        week_start = today - timedelta(days=today.weekday())
        range_text = f"{week_start.month}月{week_start.day}日至今"

        if target is None or remaining is None:
            self.card_week_workouts.set_state(
                value=str(count),
                unit="次",
                hint=f"{range_text}累计 · 保持运动习惯",
                progress=None,
                tone="neutral",
                action_text="去设置目标",
            )
            return

        pct = min(100, int(round(100.0 * count / target)))
        if remaining == 0:
            self.card_week_workouts.set_state(
                value=str(count),
                unit="次",
                hint=f"目标 {target} 次 · 已完成本周计划",
                progress=100,
                tone="success",
                status_text="已达标",
            )
        else:
            self.card_week_workouts.set_state(
                value=str(count),
                unit="次",
                hint=f"目标 {target} 次 · 已完成 {count}/{target} 次",
                progress=pct,
                tone="info",
                status_text=f"还差 {remaining} 次",
            )

    def _render_weight(self, progress: Progress) -> None:
        latest = progress.latest
        target = progress.goals.target_kg
        baseline = progress.goals.baseline_kg
        pct = progress.weight_pct

        if latest is None:
            if target is None:
                self.card_weight.set_state(
                    value="--",
                    unit="kg",
                    hint="暂无称重记录 · 点击记录体重",
                    progress=None,
                    tone="neutral",
                    action_text="去设置目标",
                )
            else:
                self.card_weight.set_state(
                    value="--",
                    unit="kg",
                    hint=f"目标 {target:.1f} kg · 暂无称重记录",
                    progress=None,
                    tone="neutral",
                    status_text="待记录",
                )
            return

        day_text = f"{latest.day.month}月{latest.day.day}日"
        if target is None or baseline is None or pct is None:
            self.card_weight.set_state(
                value=f"{latest.kg:.1f}",
                unit="kg",
                hint=f"{day_text} 记录",
                progress=None,
                tone="neutral",
                action_text="去设置目标",
            )
            return

        if baseline == target:
            if latest.kg == target:
                self.card_weight.set_state(
                    value=f"{latest.kg:.1f}",
                    unit="kg",
                    hint=f"{day_text} · 维持目标 {target:.1f} kg",
                    progress=100,
                    tone="success",
                    status_text="已达标",
                )
            else:
                diff = latest.kg - target
                self.card_weight.set_state(
                    value=f"{latest.kg:.1f}",
                    unit="kg",
                    hint=f"{day_text} · 维持目标 {target:.1f} kg",
                    progress=0,
                    tone="warning",
                    status_text=f"偏差 {diff:+.1f} kg",
                )
            return

        if pct >= 100.0:
            self.card_weight.set_state(
                value=f"{latest.kg:.1f}",
                unit="kg",
                hint=f"{day_text} · {baseline:.1f} → {target:.1f} kg",
                progress=100,
                tone="success",
                status_text="已达标",
            )
        else:
            self.card_weight.set_state(
                value=f"{latest.kg:.1f}",
                unit="kg",
                hint=f"{day_text} · {baseline:.1f} → {target:.1f} kg",
                progress=int(round(pct)),
                tone="info",
                status_text=f"进度 {pct:.1f}%",
            )

    def _render_today_meals(self, meals: list[Meal]) -> None:
        grouped: dict[Slot, list[Meal]] = {slot: [] for slot in _SLOT_ORDER}
        for meal in meals:
            grouped[meal.slot].append(meal)
        for slot in _SLOT_ORDER:
            # 保持录入先后顺序（list_meals 返回倒序）
            self._meal_rows[slot].set_meals(list(reversed(grouped[slot])))

    def _render_recent_workouts(self, workouts: list[Workout]) -> None:
        _clear_layout(self._workouts_list_layout)
        if not workouts:
            empty_wrap = QWidget()
            empty_layout = QVBoxLayout(empty_wrap)
            empty_layout.setContentsMargins(0, 42, 0, 36)
            empty_layout.setSpacing(8)
            empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

            icon_lbl = make_icon_circle(
                "activity", COLORS["text_placeholder"], COLORS["bg_muted"], size=40, icon_size=18
            )
            icon_row = QHBoxLayout()
            icon_row.addStretch(1)
            icon_row.addWidget(icon_lbl)
            icon_row.addStretch(1)
            empty_layout.addLayout(icon_row)

            tip = QLabel("最近还没有运动记录")
            tip.setAlignment(Qt.AlignmentFlag.AlignCenter)
            tip.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 13px;")
            empty_layout.addWidget(tip)

            btn_row = QHBoxLayout()
            btn_row.addStretch(1)
            btn_add = make_button("记一笔", "link")
            btn_add.clicked.connect(lambda: self.quick_add_requested.emit("workouts"))
            btn_row.addWidget(btn_add)
            btn_row.addStretch(1)
            empty_layout.addLayout(btn_row)

            self._workouts_list_layout.addWidget(empty_wrap)
            return

        for idx, workout in enumerate(workouts):
            fg, bg, _dark = KIND_COLORS.get(
                workout.kind, (COLORS["primary"], COLORS["primary_soft"], COLORS["primary_hover"])
            )
            row_frame = QFrame()
            row_frame.setObjectName("WorkoutOverviewRow")
            border_rule = (
                "border-bottom: 1px solid #EEF3F1;" if idx < len(workouts) - 1 else "border: none;"
            )
            row_frame.setStyleSheet(
                f"QFrame#WorkoutOverviewRow {{ background: transparent; {border_rule} }}"
            )

            row = QHBoxLayout(row_frame)
            row.setContentsMargins(2, 10, 2, 10)
            row.setSpacing(12)

            row.addWidget(make_icon_circle("activity", fg, bg, size=34, icon_size=16))

            info_col = QVBoxLayout()
            info_col.setSpacing(2)
            kind_lbl = QLabel(KIND_LABELS.get(workout.kind, workout.kind))
            kind_lbl.setStyleSheet(
                f"color: {COLORS['text_primary']}; font-size: 14px; font-weight: 600;"
            )
            date_lbl = QLabel(f"{workout.day.month}月{workout.day.day}日")
            date_lbl.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 12px;")
            info_col.addWidget(kind_lbl)
            info_col.addWidget(date_lbl)
            row.addLayout(info_col, 1)

            parts = [f"{workout.minutes} 分钟"]
            if workout.km is not None:
                parts.append(f"{workout.km:.2f} km")
            parts.append(f"{workout.kcal} kcal")
            meta_lbl = QLabel(" · ".join(parts))
            meta_lbl.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            meta_lbl.setStyleSheet(
                f"color: {COLORS['text_secondary']}; font-size: 13px; font-weight: 600;"
            )
            row.addWidget(meta_lbl)

            self._workouts_list_layout.addWidget(row_frame)

    def refresh_data(self) -> None:
        """动态获取当前日期并刷新首页指标卡片与今日动态。"""
        today = self._today_fn()
        self.header.title_label.setText(self._format_greeting(today))
        self.error_banner.setVisible(False)
        self.error_banner.setText("")

        if self._service is None:
            self._latest_progress = None
            self.onboarding_card.setVisible(True)
            self._render_today_meals([])
            self._render_recent_workouts([])
            return

        try:
            progress = self._service.get_progress()
            has_data = self._has_any_user_data()
            today_meals = self._fetch_today_meals(today)
            recent_workouts = self._service.list_workouts(page=1, size=4).items
        except FitPulseError as exc:
            self.error_banner.setText(exc.message)
            self.error_banner.setVisible(True)
            return

        self._latest_progress = progress
        self.onboarding_card.setVisible(not has_data)
        self._render_intake(progress)
        self._render_workouts(progress, today)
        self._render_weight(progress)
        self._render_today_meals(today_meals)
        self._render_recent_workouts(recent_workouts)
