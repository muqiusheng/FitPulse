"""页面基类：统一提供自适应滚动区域、数据库句柄与刷新通知。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QScrollArea, QVBoxLayout, QWidget

if TYPE_CHECKING:
    from fitpulse.storage import Database


class BasePage(QScrollArea):
    """所有内容页的公共基类，保证在 1280x720 与 125% 缩放下不截断内容。"""

    data_changed = Signal()

    def __init__(
        self,
        db: Database | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)

        self._container = QWidget()
        self.body_layout = QVBoxLayout(self._container)
        self.body_layout.setContentsMargins(28, 24, 28, 28)
        self.body_layout.setSpacing(18)

        self.setWidget(self._container)

    def refresh_data(self) -> None:
        """切换到当前页或数据变化时由主窗口调用，子类按需覆写。"""
