"""运动记录管理页（M1 骨架，M3 接入完整筛选、分页与增删改交互）。"""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from ..widgets import EmptyStateCard, PageHeader, make_button
from .base import BasePage


class WorkoutsPage(BasePage):
    """运动记录管理页面。"""

    def __init__(self, db=None, parent: QWidget | None = None) -> None:
        super().__init__(db=db, parent=parent)
        header = PageHeader(
            title="运动记录",
            subtitle="记录跑步、步行、骑行、游泳与健身明细，支持日期与类型组合筛选",
        )
        self.btn_add = make_button("+ 新增运动", "primary")
        self.btn_add.setEnabled(False)
        header.add_action(self.btn_add)
        self.body_layout.addWidget(header)

        self.body_layout.addWidget(
            EmptyStateCard(
                title="运动记录模块已就位",
                description="将在阶段 M2 后端服务完成并通过测试后，接入日期/类型筛选、分页列表与增删改弹窗。",
                badge_text="M3 样板页",
            )
        )
        self.body_layout.addStretch(1)
