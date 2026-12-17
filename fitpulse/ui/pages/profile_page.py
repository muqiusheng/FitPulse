"""“我的”页面：个人资料、BMI 计算与健身目标设置（M1 骨架）。"""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from ..widgets import EmptyStateCard, PageHeader
from .base import BasePage


class ProfilePage(BasePage):
    """个人资料与健身目标管理页面。"""

    def __init__(self, db=None, parent: QWidget | None = None) -> None:
        super().__init__(db=db, parent=parent)
        header = PageHeader(
            title="个人资料与目标",
            subtitle="管理年龄、身高、健身目标说明与 BMI，设置目标体重、每周运动次数和每日热量上限",
        )
        self.body_layout.addWidget(header)

        self.body_layout.addWidget(
            EmptyStateCard(
                title="个人档案与目标模块已就位",
                description="将在阶段 M3 接入个人信息表单、BMI 实时计算卡片以及三类目标设置与进度预览。",
                badge_text="待接入 M3",
            )
        )
        self.body_layout.addStretch(1)
