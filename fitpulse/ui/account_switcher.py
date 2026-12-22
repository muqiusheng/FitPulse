"""侧边栏账号切换卡片与测试账号管理弹窗。"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from fitpulse.accounts import AccountInfo
from fitpulse.models import FitPulseError

from .icons import get_icon, get_pixmap
from .theme import COLORS
from .widgets import StatusBadge, make_button


def _make_avatar_label(
    account: AccountInfo,
    *,
    size: int = 34,
    font_size: int = 14,
    elevated_on_active: bool = False,
) -> QLabel:
    lbl = QLabel(account.avatar_char)
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl.setFixedSize(size, size)
    if elevated_on_active:
        bg = "#FFFFFF"
        border = f"border: 1px solid {COLORS['primary_border']}; "
    else:
        bg = account.avatar_bg
        border = ""
    lbl.setStyleSheet(
        f"background-color: {bg}; "
        f"{border}"
        f"color: {account.avatar_fg}; "
        f"border-radius: {size // 2}px; "
        f"font-size: {font_size}px; "
        "font-weight: 700;"
    )
    return lbl


class AccountSwitchCard(QFrame):
    """侧边栏顶部的当前账号卡片，点击即可呼出账号切换面板。"""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AccountSwitchCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("点击切换测试账号、新建空白账号或重置示例数据")

        row = QHBoxLayout(self)
        row.setContentsMargins(10, 9, 10, 9)
        row.setSpacing(10)

        self._avatar = QLabel("账")
        self._avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._avatar.setFixedSize(34, 34)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)

        self._name_label = QLabel("未选择账号")
        self._name_label.setStyleSheet(
            f"color: {COLORS['text_primary']}; font-size: 13px; font-weight: 700;"
        )
        self._tag_label = QLabel("点击切换")
        self._tag_label.setStyleSheet(
            f"color: {COLORS['text_muted']}; font-size: 11px; font-weight: 500;"
        )
        text_col.addWidget(self._name_label)
        text_col.addWidget(self._tag_label)

        chevron = QLabel()
        chevron.setFixedSize(16, 16)
        chevron.setPixmap(get_pixmap("chevrons-up-down", color=COLORS["text_muted"], size=15))

        row.addWidget(self._avatar)
        row.addLayout(text_col, 1)
        row.addWidget(chevron)

    def set_account(self, account: AccountInfo) -> None:
        self._avatar.setText(account.avatar_char)
        self._avatar.setStyleSheet(
            f"background-color: {account.avatar_bg}; "
            f"color: {account.avatar_fg}; "
            "border-radius: 17px; "
            "font-size: 14px; "
            "font-weight: 700;"
        )
        self._name_label.setText(account.name)
        self._tag_label.setText(f"{account.tag} · 切换")

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class _CreateAccountDialog(QDialog):
    """新建自定义空白测试账号弹窗。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("新建空白测试账号")
        self.setModal(True)
        self.setFixedWidth(380)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(14)

        title = QLabel("新建空白测试账号")
        title.setObjectName("SectionTitle")
        desc = QLabel("新账号使用独立的本地空白数据库，不会影响其他测试账号的数据。")
        desc.setObjectName("MetricHint")
        desc.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(desc)

        self.error_label = QLabel("")
        self.error_label.setObjectName("FormError")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        layout.addWidget(self.error_label)

        form = QFormLayout()
        form.setSpacing(10)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("例如：测试账号A / 小明")
        self.name_edit.setMaxLength(20)
        self.subtitle_edit = QLineEdit()
        self.subtitle_edit.setPlaceholderText("选填，如：自定义减脂测试")
        self.subtitle_edit.setMaxLength(40)
        form.addRow("账号名称 *", self.name_edit)
        form.addRow("备注说明", self.subtitle_edit)
        layout.addLayout(form)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_cancel = make_button("取消", "secondary")
        btn_cancel.clicked.connect(self.reject)
        self.btn_confirm = make_button("创建并切换", "primary")
        self.btn_confirm.clicked.connect(self._on_submit)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(self.btn_confirm)
        layout.addLayout(btn_row)

        self.name_edit.setFocus()

    def _on_submit(self) -> None:
        if not self.name_edit.text().strip():
            self.error_label.setText("请填写账号名称")
            self.error_label.setVisible(True)
            self.name_edit.setFocus()
            return
        self.accept()

    def values(self) -> tuple[str, str]:
        return self.name_edit.text().strip(), self.subtitle_edit.text().strip()


class _AccountOptionCard(QFrame):
    """弹窗中的单个可点击账号卡片。"""

    selected = Signal(str)
    delete_requested = Signal(str)

    def __init__(
        self,
        account: AccountInfo,
        *,
        is_active: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._account = account
        self._delete_btn = None
        self.setObjectName("AccountOptionCard")
        self.setProperty("active", is_active)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        row = QHBoxLayout(self)
        row.setContentsMargins(14, 12, 14, 12)
        row.setSpacing(12)

        row.addWidget(
            _make_avatar_label(
                account,
                size=38,
                font_size=15,
                elevated_on_active=is_active,
            )
        )

        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(4)

        head_row = QHBoxLayout()
        head_row.setContentsMargins(0, 0, 0, 0)
        head_row.setSpacing(8)

        name_lbl = QLabel(account.name)
        name_lbl.setStyleSheet(
            f"color: {COLORS['text_primary']}; font-size: 14px; font-weight: 700;"
        )
        tag_badge = StatusBadge(account.tag, account.badge_tone)
        head_row.addWidget(name_lbl)
        head_row.addWidget(tag_badge)
        head_row.addStretch(1)

        sub_lbl = QLabel(account.subtitle)
        sub_lbl.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 12px;")
        sub_lbl.setWordWrap(True)

        info_col.addLayout(head_row)
        info_col.addWidget(sub_lbl)
        row.addLayout(info_col, 1)

        if is_active:
            active_wrap = QHBoxLayout()
            active_wrap.setSpacing(4)
            check_lbl = QLabel()
            check_lbl.setFixedSize(16, 16)
            check_lbl.setPixmap(get_pixmap("check", color=COLORS["primary_hover"], size=16))
            curr_lbl = QLabel("当前")
            curr_lbl.setStyleSheet(
                f"color: {COLORS['primary_hover']}; font-size: 12px; font-weight: 700;"
            )
            active_wrap.addWidget(check_lbl)
            active_wrap.addWidget(curr_lbl)
            row.addLayout(active_wrap)
        elif not account.is_demo:
            btn_del = make_button("", "danger_ghost")
            btn_del.setIcon(get_icon("trash", color=COLORS["danger_text"], size=14))
            btn_del.setIconSize(QSize(14, 14))
            btn_del.setFixedSize(28, 28)
            btn_del.setToolTip("删除此自定义账号")
            btn_del.clicked.connect(
                lambda _c=False, aid=account.id: self.delete_requested.emit(aid)
            )
            self._delete_btn = btn_del
            row.addWidget(btn_del)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.position().toPoint())
            if child is None or child is not self._delete_btn:
                self.selected.emit(self._account.id)
        super().mouseReleaseEvent(event)


class AccountSwitcherDialog(QDialog):
    """多账号切换与测试数据管理对话框。"""

    def __init__(
        self,
        *,
        list_accounts: Callable[[], list[AccountInfo]],
        active_account_id: str,
        on_create: Callable[[str, str], AccountInfo],
        on_delete: Callable[[str], None],
        on_reset_demos: Callable[[], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._list_accounts = list_accounts
        self._active_id = active_account_id
        self._on_create = on_create
        self._on_delete = on_delete
        self._on_reset_demos = on_reset_demos
        self.selected_account_id: str | None = None

        self.setWindowTitle("切换测试账号")
        self.setModal(True)
        self.resize(510, 590)
        self.setMinimumWidth(470)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(14)

        title = QLabel("切换测试账号")
        title.setObjectName("PageTitle")
        title.setStyleSheet(
            f"color: {COLORS['text_primary']}; font-size: 19px; font-weight: 700;"
        )
        subtitle = QLabel(
            "每个账号拥有独立的本地数据库，点击任意账号即可即时切换并查看对应页面表现。"
        )
        subtitle.setObjectName("PageSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._list_host = QWidget()
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(0, 2, 4, 2)
        self._list_layout.setSpacing(10)
        scroll.setWidget(self._list_host)
        root.addWidget(scroll, 1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.btn_create = make_button("+ 新建空白账号", "secondary", icon_name="plus")
        self.btn_create.clicked.connect(self._handle_create)
        self.btn_reset = make_button("重置示例数据", "ghost", icon_name="refresh")
        self.btn_reset.setToolTip("将 5 个内置测试账号恢复为初始示例数据（不影响自定义账号）")
        self.btn_reset.clicked.connect(self._handle_reset)
        btn_close = make_button("关闭", "secondary")
        btn_close.clicked.connect(self.reject)

        footer.addWidget(self.btn_create)
        footer.addWidget(self.btn_reset)
        footer.addStretch(1)
        footer.addWidget(btn_close)
        root.addLayout(footer)

        self._rebuild_list()

    def _rebuild_list(self) -> None:
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        for account in self._list_accounts():
            card = _AccountOptionCard(
                account,
                is_active=(account.id == self._active_id),
            )
            card.selected.connect(self._handle_select)
            card.delete_requested.connect(self._handle_delete)
            self._list_layout.addWidget(card)

        self._list_layout.addStretch(1)

    def _handle_select(self, account_id: str) -> None:
        self.selected_account_id = account_id
        self.accept()

    def _handle_create(self) -> None:
        dlg = _CreateAccountDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        name, subtitle = dlg.values()
        try:
            created = self._on_create(name, subtitle)
        except FitPulseError as exc:
            QMessageBox.warning(self, "无法创建账号", exc.message)
            return
        self.selected_account_id = created.id
        self.accept()

    def _handle_delete(self, account_id: str) -> None:
        target = next((a for a in self._list_accounts() if a.id == account_id), None)
        if target is None:
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("删除自定义账号")
        box.setText(f"确定要删除账号“{target.name}”吗？")
        box.setInformativeText("该账号下的运动、饮食、体重与目标数据将被永久移除。")
        btn_cancel = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        btn_delete = box.addButton("确认删除", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(btn_cancel)
        box.exec()
        if box.clickedButton() is not btn_delete:
            return
        try:
            self._on_delete(account_id)
        except FitPulseError as exc:
            QMessageBox.warning(self, "删除失败", exc.message)
            return
        self._rebuild_list()

    def _handle_reset(self) -> None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("重置内置示例数据")
        box.setText("将 5 个内置测试账号恢复为初始示例数据？")
        box.setInformativeText("您在内置账号中修改或删除的测试记录将被重置，自定义新建账号不受影响。")
        btn_cancel = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        btn_ok = box.addButton("确认重置", QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(btn_cancel)
        box.exec()
        if box.clickedButton() is not btn_ok:
            return
        try:
            self._on_reset_demos()
        except FitPulseError as exc:
            QMessageBox.warning(self, "重置失败", exc.message)
            return
        self.accept()
