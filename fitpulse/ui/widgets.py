"""FitPulse 通用界面组件库。

封装卡片、指标卡、页面页眉、状态徽章和空状态引导，
让 6 个功能页面保持高度统一的视觉风格与交互手感。
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class CardFrame(QFrame):
    """统一的纯白圆角卡片容器。"""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        padding: tuple[int, int, int, int] = (20, 18, 20, 18),
        spacing: int = 12,
        interactive: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setProperty("card", True)
        self.setProperty("interactive", interactive)
        self.setFrameShape(QFrame.Shape.NoFrame)

        self.content_layout = QVBoxLayout(self)
        self.content_layout.setContentsMargins(*padding)
        self.content_layout.setSpacing(spacing)


class StatusBadge(QLabel):
    """同时用文字和语义颜色区分状态的圆角徽章。"""

    def __init__(
        self,
        text: str,
        tone: str = "neutral",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(text, parent)
        self.setProperty("badge", True)
        self.set_tone(tone)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    def set_tone(self, tone: str) -> None:
        """更新徽章色调（success / warning / danger / info / neutral）。"""
        self.setProperty("tone", tone)
        self.style().unpolish(self)
        self.style().polish(self)


class PageHeader(QWidget):
    """页面顶部统一标题栏（主标题 + 副标题 + 右侧操作区）。"""

    def __init__(
        self,
        title: str,
        subtitle: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 4)
        root.setSpacing(12)

        text_col = QVBoxLayout()
        text_col.setSpacing(4)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("PageTitle")
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("PageSubtitle")
        self.subtitle_label.setWordWrap(True)
        text_col.addWidget(self.title_label)
        text_col.addWidget(self.subtitle_label)

        self.actions_layout = QHBoxLayout()
        self.actions_layout.setSpacing(10)

        root.addLayout(text_col, 1)
        root.addLayout(self.actions_layout)

    def add_action(self, widget: QWidget) -> None:
        """向页眉右侧添加操作按钮或控件。"""
        self.actions_layout.addWidget(widget)


class MetricCard(CardFrame):
    """首页及各模块顶部的关键指标卡片（支持点击跳转）。"""

    clicked = Signal()

    def __init__(
        self,
        title: str,
        value: str,
        unit: str = "",
        hint: str = "",
        badge_text: str = "",
        badge_tone: str = "neutral",
        clickable: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            parent,
            padding=(18, 16, 18, 16),
            spacing=8,
            interactive=clickable,
        )
        self._clickable = clickable
        if clickable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("MetricTitle")
        top_row.addWidget(self.title_label)
        top_row.addStretch(1)

        self.badge = StatusBadge(badge_text, badge_tone)
        self.badge.setVisible(bool(badge_text))
        top_row.addWidget(self.badge)
        self.content_layout.addLayout(top_row)

        value_row = QHBoxLayout()
        value_row.setSpacing(6)
        self.value_label = QLabel(value)
        self.value_label.setObjectName("MetricValue")
        self.unit_label = QLabel(unit)
        self.unit_label.setObjectName("MetricUnit")
        self.unit_label.setVisible(bool(unit))
        value_row.addWidget(self.value_label)
        value_row.addWidget(self.unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        value_row.addStretch(1)
        self.content_layout.addLayout(value_row)

        self.hint_label = QLabel(hint)
        self.hint_label.setObjectName("MetricHint")
        self.hint_label.setWordWrap(True)
        self.hint_label.setVisible(bool(hint))
        self.content_layout.addWidget(self.hint_label)

    def set_data(
        self,
        *,
        value: str,
        unit: str = "",
        hint: str = "",
        badge_text: str = "",
        badge_tone: str = "neutral",
    ) -> None:
        """动态更新卡片展示内容。"""
        self.value_label.setText(value)
        self.unit_label.setText(unit)
        self.unit_label.setVisible(bool(unit))
        self.hint_label.setText(hint)
        self.hint_label.setVisible(bool(hint))
        self.badge.setText(badge_text)
        self.badge.set_tone(badge_tone)
        self.badge.setVisible(bool(badge_text))

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self._clickable and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class EmptyStateCard(CardFrame):
    """首次使用引导或筛选无结果时的友好空态卡片。"""

    def __init__(
        self,
        title: str,
        description: str,
        action_text: str | None = None,
        on_action: Callable[[], None] | None = None,
        badge_text: str = "待接入业务数据",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, padding=(28, 30, 28, 30), spacing=12)

        badge_row = QHBoxLayout()
        badge_row.addStretch(1)
        badge_row.addWidget(StatusBadge(badge_text, "info"))
        badge_row.addStretch(1)
        self.content_layout.addLayout(badge_row)

        title_lbl = QLabel(title)
        title_lbl.setObjectName("SectionTitle")
        title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.content_layout.addWidget(title_lbl)

        desc_lbl = QLabel(description)
        desc_lbl.setObjectName("PageSubtitle")
        desc_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc_lbl.setWordWrap(True)
        self.content_layout.addWidget(desc_lbl)

        if action_text:
            btn_row = QHBoxLayout()
            btn_row.addStretch(1)
            self.action_btn = QPushButton(action_text)
            self.action_btn.setProperty("variant", "primary")
            if on_action is not None:
                self.action_btn.clicked.connect(on_action)
            btn_row.addWidget(self.action_btn)
            btn_row.addStretch(1)
            self.content_layout.addLayout(btn_row)


def make_button(
    text: str,
    variant: str = "primary",
    parent: QWidget | None = None,
) -> QPushButton:
    """快速创建带统一风格（primary / secondary / danger）的按钮。"""
    btn = QPushButton(text, parent)
    btn.setProperty("variant", variant)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn
