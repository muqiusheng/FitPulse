"""数据统计分析页（M1 骨架，M3 接入 6 项差异化统计指标与 Matplotlib 图表）。"""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from ..widgets import EmptyStateCard, PageHeader
from .base import BasePage


class AnalyticsPage(BasePage):
    """数据统计与可视化分析页面。"""

    def __init__(self, db=None, parent: QWidget | None = None) -> None:
        super().__init__(db=db, parent=parent)
        header = PageHeader(
            title="数据统计分析",
            subtitle="从活跃频率、训练构成、跑步配速、每日摄入、餐次占比与体重趋势 6 个维度洞察健康规律",
        )
        self.body_layout.addWidget(header)

        self.body_layout.addWidget(
            EmptyStateCard(
                title="6 项可视化统计模块已就位",
                description="将在阶段 M3 接入最近 7 天 / 30 天 / 自定义区间选择与 6 张中文图表及文字解读摘要。",
                badge_text="待接入 M3",
            )
        )
        self.body_layout.addStretch(1)
