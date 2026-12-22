"""页面基类：统一提供自适应滚动、脏标记按需刷新、Toast、导航与未保存拦截。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QScrollArea, QVBoxLayout, QWidget

if TYPE_CHECKING:
    from fitpulse.storage import Database


class BasePage(QScrollArea):
    """所有内容页的公共基类，保证在 1280x720 与 125% 缩放下不截断内容。"""

    data_changed = Signal()
    toast_requested = Signal(str, str)  # (message, tone)
    navigate_requested = Signal(str)  # "workouts" / "profile:goals"
    quick_add_requested = Signal(str)  # "workouts" / "meals" / "weights"

    def __init__(
        self,
        db: Database | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self._dirty = True
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)

        self._container = QWidget()
        self.body_layout = QVBoxLayout(self._container)
        self.body_layout.setContentsMargins(28, 24, 28, 28)
        self.body_layout.setSpacing(18)

        self.setWidget(self._container)

    def set_database(self, db: Database | None) -> None:
        """切换底层数据库连接并标记当前页待刷新。"""
        self.db = db
        self._dirty = True

    def mark_dirty(self) -> None:
        """标记当前页数据已过期，下次进入时自动刷新。"""
        self._dirty = True

    def notify_toast(self, message: str, tone: str = "success") -> None:
        """向主窗口请求显示 3 秒自动消失的轻量提示。"""
        self.toast_requested.emit(message, tone)

    def can_leave(self) -> bool:
        """离开当前页前由主窗口调用；若有未保存表单修改可弹窗确认。"""
        return True

    def on_enter(self, anchor: str | None = None) -> None:
        """进入当前页时调用；默认按脏标记刷新，子类可覆盖处理锚点滚动。"""
        _ = anchor
        if self._dirty:
            self.refresh_data()
            self._dirty = False

    def refresh_data(self) -> None:
        """重新从服务层拉取数据并刷新页面，子类按需覆写。"""

    def open_add_dialog(self) -> None:
        """响应首页快捷 `+ 记...` 按钮，直接弹出本页的新增录入框。"""
