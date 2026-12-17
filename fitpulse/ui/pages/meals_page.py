"""饮食记录管理页（M1 骨架，M3 接入四餐分组与当日热量统计）。"""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from ..widgets import EmptyStateCard, PageHeader, make_button
from .base import BasePage


class MealsPage(BasePage):
    """饮食记录管理页面。"""

    def __init__(self, db=None, parent: QWidget | None = None) -> None:
        super().__init__(db=db, parent=parent)
        header = PageHeader(
            title="饮食记录",
            subtitle="按早餐、午餐、晚餐、加餐记录每日饮食明细，自动统计当日摄入总热量",
        )
        self.btn_add = make_button("+ 新增饮食", "primary")
        self.btn_add.setEnabled(False)
        header.add_action(self.btn_add)
        self.body_layout.addWidget(header)

        self.body_layout.addWidget(
            EmptyStateCard(
                title="饮食管理模块已就位",
                description="将在阶段 M3 接入四餐分组展示、当日总热量统计与食物增删改功能。",
                badge_text="待接入 M3",
            )
        )
        self.body_layout.addStretch(1)
