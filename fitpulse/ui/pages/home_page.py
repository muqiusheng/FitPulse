"""首页：展示今日热量、本周运动、最新体重与快捷入口。"""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QWidget

from ..widgets import CardFrame, EmptyStateCard, MetricCard, PageHeader, make_button
from .base import BasePage


class HomePage(BasePage):
    """FitPulse 首页总览看板。"""

    navigate_requested = Signal(str)

    def __init__(self, db=None, parent: QWidget | None = None) -> None:
        super().__init__(db=db, parent=parent)

        today_str = date.today().strftime("%Y年%m月%d日")
        header = PageHeader(
            title="今日健康总览",
            subtitle=f"{today_str} · 一眼掌握饮食热量、本周运动与体重变化",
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

        header.add_action(self.btn_quick_workout)
        header.add_action(self.btn_quick_meal)
        header.add_action(self.btn_quick_weight)
        self.body_layout.addWidget(header)

        # 三大核心状态卡片（点击可直接进入对应模块）
        metrics_grid = QGridLayout()
        metrics_grid.setSpacing(16)

        self.card_intake = MetricCard(
            title="今日饮食摄入",
            value="--",
            unit="kcal",
            hint="待记录 · 点击进入饮食记录页",
            badge_text="未记录",
            badge_tone="neutral",
            clickable=True,
        )
        self.card_intake.clicked.connect(lambda: self.navigate_requested.emit("meals"))

        self.card_week_workouts = MetricCard(
            title="本周运动次数",
            value="0",
            unit="次",
            hint="本周一至今日累计 · 点击记录运动",
            badge_text="待设置目标",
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

        # 首次使用引导卡片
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

        # 快捷提示条
        tip_card = CardFrame(padding=(18, 14, 18, 14))
        tip_row = QHBoxLayout()
        tip_title = QLabel("使用提示")
        tip_title.setObjectName("SectionTitle")
        tip_desc = QLabel(
            "所有记录均保存在本机 data/fitpulse.db，完全离线运行；修改任意页面记录后，返回首页即可同步看到最新统计。"
        )
        tip_desc.setObjectName("PageSubtitle")
        tip_desc.setWordWrap(True)
        tip_row.addWidget(tip_title)
        tip_row.addSpacing(12)
        tip_row.addWidget(tip_desc, 1)
        tip_card.content_layout.addLayout(tip_row)
        self.body_layout.addWidget(tip_card)

        self.body_layout.addStretch(1)
