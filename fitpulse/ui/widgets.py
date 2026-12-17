"""FitPulse 通用现代化界面组件库（薄荷健康 + Apple Health 风格）。"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from .icons import get_icon, get_pixmap
from .theme import COLORS


def apply_card_shadow(
    widget: QWidget,
    *,
    blur: int = 18,
    y_offset: int = 3,
    alpha: int = 14,
) -> None:
    """为卡片添加非常柔和的现代浮动投影。"""
    shadow = QGraphicsDropShadowEffect(widget)
    shadow.setBlurRadius(blur)
    shadow.setOffset(0, y_offset)
    shadow.setColor(QColor(15, 23, 42, alpha))
    widget.setGraphicsEffect(shadow)


def make_icon_circle(
    icon_name: str,
    fg_color: str,
    bg_color: str,
    *,
    size: int = 36,
    icon_size: int = 18,
) -> QLabel:
    """创建带柔色圆底的线性图标徽标。"""
    lbl = QLabel()
    lbl.setFixedSize(size, size)
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl.setPixmap(get_pixmap(icon_name, color=fg_color, size=icon_size))
    lbl.setStyleSheet(
        f"background-color: {bg_color}; border-radius: {size // 2}px;"
    )
    return lbl


def make_button(
    text: str,
    variant: str = "primary",
    *,
    icon_name: str | None = None,
    icon_size: int = 15,
    parent: QWidget | None = None,
) -> QPushButton:
    """创建带统一风格与可选线性图标的按钮。"""
    btn = QPushButton(text, parent)
    btn.setProperty("variant", variant)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if icon_name:
        if variant == "primary":
            color = "#FFFFFF"
        elif variant in ("danger", "danger_ghost"):
            color = COLORS["danger_text"]
        elif variant in ("soft", "link"):
            color = COLORS["primary_hover"]
        else:
            color = COLORS["text_secondary"]
        btn.setIcon(get_icon(icon_name, color=color, size=icon_size))
        btn.setIconSize(QSize(icon_size, icon_size))
    return btn


def style_table(table: QTableWidget, *, row_height: int = 46) -> None:
    """统一全站表格视觉：无竖线、宽敞行高、无行号、清晰整行选中。"""
    table.setShowGrid(False)
    table.setAlternatingRowColors(False)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    table.setFrameShape(QFrame.Shape.NoFrame)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(row_height)
    table.horizontalHeader().setHighlightSections(False)
    table.horizontalHeader().setDefaultAlignment(
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    )


class CardFrame(QFrame):
    """统一的纯白圆角卡片容器，可选柔和投影。"""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        padding: tuple[int, int, int, int] = (20, 18, 20, 18),
        spacing: int = 12,
        interactive: bool = False,
        elevated: bool = True,
    ) -> None:
        super().__init__(parent)
        self.setProperty("card", True)
        self.setProperty("interactive", interactive)
        self.setFrameShape(QFrame.Shape.NoFrame)
        if elevated:
            apply_card_shadow(self)

        self.content_layout = QVBoxLayout(self)
        self.content_layout.setContentsMargins(*padding)
        self.content_layout.setSpacing(spacing)


class StatusBadge(QLabel):
    """克制的文字 + 语义颜色圆角徽章。"""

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
        self.setProperty("tone", tone)
        self.style().unpolish(self)
        self.style().polish(self)


class PageHeader(QWidget):
    """页面顶部统一标题栏（主标题 + 副标题 + 右侧操作区）。"""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 2)
        root.setSpacing(12)

        text_col = QVBoxLayout()
        text_col.setSpacing(3)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("PageTitle")
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("PageSubtitle")
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setVisible(bool(subtitle))
        text_col.addWidget(self.title_label)
        text_col.addWidget(self.subtitle_label)

        self.actions_layout = QHBoxLayout()
        self.actions_layout.setSpacing(8)
        self.actions_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        root.addLayout(text_col, 1)
        root.addLayout(self.actions_layout)

    def add_action(self, widget: QWidget) -> None:
        self.actions_layout.addWidget(widget)


class SegmentedControl(QFrame):
    """Apple 风格分段切换器（用于时间区间、视图模式等单选切换）。"""

    changed = Signal(str)

    def __init__(
        self,
        options: list[tuple[str, str]],
        default: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("SegmentedControl")
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[str, QPushButton] = {}
        self._current: str = ""

        for key, label in options:
            btn = QPushButton(label)
            btn.setProperty("segment", True)
            btn.setCheckable(True)
            btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, k=key: self._select(k, emit=True))
            self._group.addButton(btn)
            self._buttons[key] = btn
            layout.addWidget(btn)

        if options:
            initial = default if default in self._buttons else options[0][0]
            self._select(initial, emit=False)

    def _select(self, key: str, *, emit: bool) -> None:
        if key not in self._buttons:
            return
        self._current = key
        self._buttons[key].setChecked(True)
        if emit:
            self.changed.emit(key)

    def set_value(self, key: str) -> None:
        """程序化切换选中项（不触发 changed 信号）。"""
        self._select(key, emit=False)

    def value(self) -> str:
        return self._current


class MetricCard(CardFrame):
    """轻量指标卡片（兼容旧接口并支持可选图标）。"""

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
        icon_name: str | None = None,
        icon_fg: str = COLORS["primary"],
        icon_bg: str = COLORS["primary_soft"],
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
        if icon_name:
            top_row.addWidget(
                make_icon_circle(icon_name, icon_fg, icon_bg, size=30, icon_size=15)
            )
        self.title_label = QLabel(title)
        self.title_label.setObjectName("MetricTitle")
        top_row.addWidget(self.title_label)
        top_row.addStretch(1)

        self.badge = StatusBadge(badge_text, badge_tone)
        self.badge.setVisible(bool(badge_text))
        top_row.addWidget(self.badge)
        self.content_layout.addLayout(top_row)

        value_row = QHBoxLayout()
        value_row.setSpacing(5)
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


class ProgressMetricCard(CardFrame):
    """首页核心卡片：将大数字、目标进度条与可点击状态提示融为一体，消除信息重复。"""

    clicked = Signal()
    action_clicked = Signal()

    def __init__(
        self,
        title: str,
        icon_name: str,
        accent_color: str,
        soft_bg: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            parent,
            padding=(20, 18, 20, 18),
            spacing=10,
            interactive=True,
        )
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(
            make_icon_circle(icon_name, accent_color, soft_bg, size=34, icon_size=17)
        )
        self.title_label = QLabel(title)
        self.title_label.setObjectName("MetricTitle")
        top.addWidget(self.title_label)
        top.addStretch(1)

        self.action_btn = make_button("", "link")
        self.action_btn.setVisible(False)
        self.action_btn.clicked.connect(self.action_clicked.emit)
        top.addWidget(self.action_btn)

        self.status_label = QLabel()
        self.status_label.setStyleSheet(
            f"color: {COLORS['text_muted']}; font-size: 12px; font-weight: 600;"
        )
        self.status_label.setVisible(False)
        top.addWidget(self.status_label)
        self.content_layout.addLayout(top)

        val_row = QHBoxLayout()
        val_row.setSpacing(6)
        self.value_label = QLabel("--")
        self.value_label.setObjectName("MetricValue")
        self.unit_label = QLabel("")
        self.unit_label.setObjectName("MetricUnit")
        val_row.addWidget(self.value_label)
        val_row.addWidget(self.unit_label, 0, Qt.AlignmentFlag.AlignBottom)
        val_row.addStretch(1)
        self.content_layout.addLayout(val_row)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFixedHeight(7)
        self.progress.setTextVisible(False)
        self.content_layout.addWidget(self.progress)

        self.hint_label = QLabel("")
        self.hint_label.setObjectName("MetricHint")
        self.hint_label.setWordWrap(True)
        self.content_layout.addWidget(self.hint_label)

    def set_state(
        self,
        *,
        value: str,
        unit: str = "",
        hint: str = "",
        progress: int | None = None,
        tone: str = "neutral",
        status_text: str = "",
        action_text: str = "",
    ) -> None:
        self.value_label.setText(value)
        self.unit_label.setText(unit)
        self.unit_label.setVisible(bool(unit))
        self.hint_label.setText(hint)

        if progress is None:
            self.progress.setValue(0)
            self.progress.setProperty("tone", "neutral")
        else:
            self.progress.setValue(max(0, min(100, progress)))
            self.progress.setProperty("tone", tone)
        self.progress.style().unpolish(self.progress)
        self.progress.style().polish(self.progress)

        tone_colors = {
            "success": COLORS["success_text"],
            "warning": COLORS["warning_text"],
            "danger": COLORS["danger_text"],
            "info": COLORS["info_text"],
            "neutral": COLORS["text_muted"],
        }
        if action_text:
            self.action_btn.setText(action_text)
            self.action_btn.setVisible(True)
            self.status_label.setVisible(False)
        elif status_text:
            self.status_label.setText(status_text)
            self.status_label.setStyleSheet(
                f"color: {tone_colors.get(tone, COLORS['text_muted'])}; "
                "font-size: 12px; font-weight: 700;"
            )
            self.status_label.setVisible(True)
            self.action_btn.setVisible(False)
        else:
            self.action_btn.setVisible(False)
            self.status_label.setVisible(False)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.position().toPoint())
            if child is not self.action_btn:
                self.clicked.emit()
        super().mouseReleaseEvent(event)


class EmptyStateCard(CardFrame):
    """简洁克制的空态引导卡片（带线性图标圆底，不喧宾夺主）。"""

    def __init__(
        self,
        title: str,
        description: str,
        action_text: str | None = None,
        on_action: Callable[[], None] | None = None,
        badge_text: str | None = None,  # 兼容旧参数，不再渲染冗余胶囊
        icon_name: str = "sparkles",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, padding=(28, 30, 28, 30), spacing=10)
        _ = badge_text

        icon_row = QHBoxLayout()
        icon_row.addStretch(1)
        icon_row.addWidget(
            make_icon_circle(
                icon_name,
                COLORS["primary"],
                COLORS["primary_soft"],
                size=48,
                icon_size=22,
            )
        )
        icon_row.addStretch(1)
        self.content_layout.addLayout(icon_row)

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
            btn_row.setContentsMargins(0, 6, 0, 0)
            btn_row.addStretch(1)
            self.action_btn = make_button(action_text, "primary")
            if on_action is not None:
                self.action_btn.clicked.connect(on_action)
            btn_row.addWidget(self.action_btn)
            btn_row.addStretch(1)
            self.content_layout.addLayout(btn_row)


class BmiScaleBar(QWidget):
    """中国成人 BMI 四段彩色指示条（偏瘦 / 正常 / 超重 / 肥胖）+ 精确游标。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._bmi: float | None = None
        self.setMinimumHeight(44)
        self.setMaximumHeight(44)

    def set_bmi(self, bmi: float | None) -> None:
        self._bmi = bmi
        self.update()

    def paintEvent(self, _event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w = float(self.width())
        if w <= 20:
            return
        bar_y = 14.0
        bar_h = 10.0
        # 展示区间 14.0 ~ 32.0
        vmin, vmax = 14.0, 32.0
        segments = [
            (14.0, 18.5, "#38BDF8"),  # 偏瘦
            (18.5, 24.0, "#10B981"),  # 正常
            (24.0, 28.0, "#F59E0B"),  # 超重
            (28.0, 32.0, "#EF4444"),  # 肥胖
        ]

        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, bar_y, w, bar_h), 5, 5)
        painter.save()
        painter.setClipPath(clip)
        for lo, hi, color in segments:
            x0 = (lo - vmin) / (vmax - vmin) * w
            x1 = (hi - vmin) / (vmax - vmin) * w
            painter.fillRect(QRectF(x0, bar_y, x1 - x0 + 0.5, bar_h), QColor(color))
        painter.restore()

        # 刻度数字
        painter.setPen(QColor(COLORS["text_muted"]))
        font = painter.font()
        font.setPointSize(8)
        painter.setFont(font)
        for mark, label in [(18.5, "18.5"), (24.0, "24.0"), (28.0, "28.0")]:
            mx = (mark - vmin) / (vmax - vmin) * w
            painter.drawText(
                QRectF(mx - 20, bar_y + bar_h + 3, 40, 14),
                Qt.AlignmentFlag.AlignCenter,
                label,
            )

        # 游标圆点
        if self._bmi is not None:
            clamped = max(vmin, min(vmax, self._bmi))
            px = (clamped - vmin) / (vmax - vmin) * w
            px = max(7.0, min(w - 7.0, px))
            cy = bar_y + bar_h / 2.0
            painter.setBrush(QColor("#FFFFFF"))
            painter.setPen(QPen(QColor("#0F172A"), 2.5))
            painter.drawEllipse(QRectF(px - 6.5, cy - 6.5, 13.0, 13.0))


class ToastNotification(QFrame):
    """全局浮动轻提示（3 秒自动消失，替代永久残留的提示横幅）。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("ToastNotification")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        apply_card_shadow(self, blur=24, y_offset=6, alpha=45)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 10, 18, 10)
        layout.setSpacing(10)

        self._icon = QLabel()
        self._icon.setFixedSize(18, 18)
        self._label = QLabel()
        self._label.setObjectName("ToastText")

        layout.addWidget(self._icon)
        layout.addWidget(self._label)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def show_message(
        self,
        message: str,
        tone: str = "success",
        duration_ms: int = 2800,
    ) -> None:
        tone_map = {
            "success": ("check-circle", "#34D399"),
            "info": ("info", "#60A5FA"),
            "warning": ("alert-circle", "#FBBF24"),
            "error": ("alert-circle", "#F87171"),
        }
        icon_name, color = tone_map.get(tone, tone_map["info"])
        self._icon.setPixmap(get_pixmap(icon_name, color=color, size=18))
        self._label.setText(message)
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self._timer.start(duration_ms)

    def reposition(self, anchor: QWidget | None = None) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        if anchor is not None and anchor.isVisible():
            origin = anchor.mapTo(parent, anchor.rect().topLeft())
            x = origin.x() + (anchor.width() - self.width()) // 2
            y = origin.y() + anchor.height() - self.height() - 28
        else:
            x = (parent.width() - self.width()) // 2
            y = parent.height() - self.height() - 28
        x = max(16, min(parent.width() - self.width() - 16, x))
        y = max(16, y)
        self.move(x, y)
