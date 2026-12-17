"""体重监测页（M1 骨架，M3 接入称重录入、同日覆盖确认与折线图）。"""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from ..widgets import EmptyStateCard, PageHeader, make_button
from .base import BasePage


class WeightsPage(BasePage):
    """体重变化管理页面。"""

    def __init__(self, db=None, parent: QWidget | None = None) -> None:
        super().__init__(db=db, parent=parent)
        header = PageHeader(
            title="体重监测",
            subtitle="按日期记录体重数据，查看历史记录并通过折线图直观掌握变化趋势",
        )
        self.btn_add = make_button("+ 记录体重", "primary")
        self.btn_add.setEnabled(False)
        header.add_action(self.btn_add)
        self.body_layout.addWidget(header)

        self.body_layout.addWidget(
            EmptyStateCard(
                title="体重监测模块已就位",
                description="将在阶段 M3 接入称重录入、重复日期覆盖提示、历史明细与 Matplotlib 体重趋势折线图。",
                badge_text="待接入 M3",
            )
        )
        self.body_layout.addStretch(1)
