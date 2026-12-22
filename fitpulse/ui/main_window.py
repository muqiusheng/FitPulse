"""FitPulse 主窗口：现代化左侧图标导航栏 + 多页面容器 + 全局 Toast。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .account_switcher import AccountSwitchCard, AccountSwitcherDialog
from .icons import get_checkable_icon, get_pixmap
from .pages import (
    AnalyticsPage,
    HomePage,
    MealsPage,
    ProfilePage,
    WeightsPage,
    WorkoutsPage,
)
from .pages.base import BasePage
from .theme import COLORS
from .widgets import ToastNotification

if TYPE_CHECKING:
    from fitpulse.accounts import AccountInfo, AccountManager
    from fitpulse.storage import Database


NAV_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("home", "首页", "home"),
    ("workouts", "运动", "activity"),
    ("meals", "饮食", "utensils"),
    ("weights", "体重", "gauge"),
    ("analytics", "统计", "bar-chart"),
    ("profile", "我的", "user"),
)


class MainWindow(QMainWindow):
    """FitPulse 桌面端主窗口。"""

    def __init__(
        self,
        db: Database | None = None,
        parent: QWidget | None = None,
        *,
        account_manager: AccountManager | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.account_manager = account_manager
        self._current_account: AccountInfo | None = (
            account_manager.active_account() if account_manager is not None else None
        )
        self._update_window_title()
        self.resize(1280, 720)
        self.setMinimumSize(1024, 640)

        self._pages: dict[str, BasePage] = {}
        self._nav_buttons: dict[str, QPushButton] = {}
        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._current_key: str | None = None

        self._build_ui()
        if self._current_account is not None:
            home = self._pages.get("home")
            if isinstance(home, HomePage):
                home.set_account_name(self._current_account.name)
            self.account_card.set_account(self._current_account)
        self._toast = ToastNotification(self)
        self.navigate_to("home", force=True)

    def _update_window_title(self) -> None:
        if self._current_account is not None:
            self.setWindowTitle(
                f"FitPulse · 个人健身与健康管理（{self._current_account.name}）"
            )
        else:
            self.setWindowTitle("FitPulse · 个人健身与健康管理")

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("RootContainer")
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        sidebar = self._build_sidebar()
        self.stack = QStackedWidget()

        page_instances: dict[str, BasePage] = {
            "home": HomePage(db=self.db),
            "workouts": WorkoutsPage(db=self.db),
            "meals": MealsPage(db=self.db),
            "weights": WeightsPage(db=self.db),
            "analytics": AnalyticsPage(db=self.db),
            "profile": ProfilePage(db=self.db),
        }

        for key, _label, _icon in NAV_ITEMS:
            page = page_instances[key]
            page.data_changed.connect(
                lambda src=key: self._on_any_data_changed(src)
            )
            page.toast_requested.connect(self.show_toast)
            page.navigate_requested.connect(self.navigate_to)
            page.quick_add_requested.connect(self.quick_add)
            self._pages[key] = page
            self.stack.addWidget(page)

        root_layout.addWidget(sidebar)
        root_layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(216)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(16, 24, 16, 18)
        layout.setSpacing(6)

        # 品牌标识区（心率脉冲 SVG 图标）
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(4, 0, 0, 0)
        brand_row.setSpacing(11)

        logo = QLabel()
        logo.setObjectName("BrandLogo")
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setFixedSize(40, 40)
        logo.setPixmap(get_pixmap("heart-pulse", color="#FFFFFF", size=22, stroke_width=2.1))

        brand_text = QVBoxLayout()
        brand_text.setSpacing(1)
        title = QLabel("FitPulse")
        title.setObjectName("BrandTitle")
        subtitle = QLabel("健康与健身管家")
        subtitle.setObjectName("BrandSubtitle")
        brand_text.addWidget(title)
        brand_text.addWidget(subtitle)

        brand_row.addWidget(logo)
        brand_row.addLayout(brand_text, 1)
        layout.addLayout(brand_row)
        layout.addSpacing(14)

        # 多账号切换入口（仅在注入 AccountManager 时展示，保持单库模式兼容）
        self.account_card = AccountSwitchCard()
        self.account_card.clicked.connect(self.open_account_switcher)
        self.account_card.setVisible(self.account_manager is not None)
        layout.addWidget(self.account_card)
        layout.addSpacing(12 if self.account_manager is not None else 8)

        # 6 个主导航入口（顺序与 PRODUCT.md 完全一致，TabFocus 避免鼠标点击残留焦点框）
        for key, label, icon_name in NAV_ITEMS:
            btn = QPushButton(f"  {label}")
            btn.setProperty("navItem", True)
            btn.setCheckable(True)
            btn.setAutoDefault(False)
            btn.setDefault(False)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setIcon(
                get_checkable_icon(
                    icon_name,
                    normal_color=COLORS["text_muted"],
                    active_color=COLORS["primary_hover"],
                    size=18,
                )
            )
            btn.setIconSize(QSize(18, 18))
            btn.clicked.connect(lambda _c=False, target=key: self.navigate_to(target))
            self._nav_group.addButton(btn)
            self._nav_buttons[key] = btn
            layout.addWidget(btn)

        layout.addStretch(1)

        # 底部轻量隐私提示（不暴露底层数据库路径与技术术语）
        pill = QFrame()
        pill.setObjectName("PrivacyPill")
        pill_layout = QHBoxLayout(pill)
        pill_layout.setContentsMargins(12, 10, 12, 10)
        pill_layout.setSpacing(8)

        shield = QLabel()
        shield.setFixedSize(16, 16)
        shield.setPixmap(get_pixmap("shield-check", color=COLORS["primary"], size=16))

        privacy_label = QLabel("数据仅存本机 · 离线安全")
        privacy_label.setObjectName("PrivacyText")

        pill_layout.addWidget(shield)
        pill_layout.addWidget(privacy_label, 1)
        layout.addWidget(pill)

        return sidebar

    def _on_any_data_changed(self, source_key: str) -> None:
        """某页面写入数据后，仅将其他页面标记为脏，避免后台重复查询与卡顿重绘。"""
        for key, page in self._pages.items():
            if key != source_key:
                page.mark_dirty()

    def show_toast(self, message: str, tone: str = "success") -> None:
        """显示在右侧主内容区底部居中、3 秒自动消失的顶层轻量提示。"""
        self._toast.show_message(message, tone=tone)
        self._toast.reposition(self.stack)
        self._toast.raise_()

    def navigate_to(self, target: str, *, force: bool = False) -> bool:
        """切换到指定功能页面，支持 `page:anchor` 锚点定位与未保存离开确认。"""
        if ":" in target:
            page_key, anchor = target.split(":", 1)
        else:
            page_key, anchor = target, None

        if page_key not in self._pages:
            return False

        if not force and self._current_key is not None and self._current_key != page_key:
            current_page = self._pages[self._current_key]
            if not current_page.can_leave():
                # 还原侧边栏选中态
                self._nav_buttons[self._current_key].setChecked(True)
                return False

        self._current_key = page_key
        btn = self._nav_buttons[page_key]
        if not btn.isChecked():
            btn.setChecked(True)

        page = self._pages[page_key]
        self.stack.setCurrentWidget(page)
        page.on_enter(anchor=anchor)
        if hasattr(self, "_toast") and self._toast.isVisible():
            self._toast.reposition(self.stack)
            self._toast.raise_()
        return True

    def quick_add(self, page_key: str) -> None:
        """切换至目标模块并直接弹出该模块的新增录入弹窗。"""
        if self.navigate_to(page_key):
            page = self._pages[page_key]
            QTimer.singleShot(0, page.open_add_dialog)

    def open_account_switcher(self) -> None:
        """打开测试账号切换与管理弹窗。"""
        if self.account_manager is None or self._current_account is None:
            return
        dlg = AccountSwitcherDialog(
            list_accounts=self.account_manager.list_accounts,
            active_account_id=self._current_account.id,
            on_create=lambda name, sub: self.account_manager.create_account(  # type: ignore[union-attr]
                name, subtitle=sub or "新建本地空白测试账号"
            ),
            on_delete=lambda aid: self.account_manager.delete_account(aid),  # type: ignore[union-attr]
            on_reset_demos=self.reset_demo_accounts,
            parent=self,
        )
        if dlg.exec() == AccountSwitcherDialog.DialogCode.Accepted:
            target_id = dlg.selected_account_id
            if target_id and target_id != self._current_account.id:
                self.switch_account(target_id)

    def switch_account(self, account_id: str, *, force: bool = False) -> bool:
        """切换到指定本地测试账号并刷新全站页面数据源。"""
        if self.account_manager is None:
            return False
        if self._current_account is not None and account_id == self._current_account.id:
            return True

        if not force and self._current_key is not None:
            current_page = self._pages[self._current_key]
            if not current_page.can_leave():
                return False

        from fitpulse.models import FitPulseError

        try:
            new_account, new_db = self.account_manager.switch_account(account_id)
        except FitPulseError as exc:
            self.show_toast(exc.message, tone="error")
            return False

        old_db = self.db
        self._apply_active_database(new_account, new_db)
        if old_db is not None and old_db is not new_db:
            old_db.close()

        self.show_toast(f"已切换账号：{new_account.name}（{new_account.tag}）", tone="success")
        return True

    def reset_demo_accounts(self) -> None:
        """重置全部内置示例账号并安全重连当前数据库（避免 Windows 文件句柄占用）。"""
        if self.account_manager is None:
            return
        if self.db is not None:
            self.db.close()
            self.db = None

        try:
            self.account_manager.reset_all_demo_accounts()
        except Exception:
            # 若重置过程异常，尽量重连当前激活账号避免界面悬空
            active = self.account_manager.active_account()
            reopened = self.account_manager.open_database(active.id)
            self._apply_active_database(active, reopened)
            raise

        active = self.account_manager.active_account()
        reopened = self.account_manager.open_database(active.id)
        self._apply_active_database(active, reopened)
        self.show_toast("全部内置示例账号已重置为初始数据", tone="info")

    def _apply_active_database(self, account: AccountInfo, new_db: Database) -> None:
        self.db = new_db
        self._current_account = account
        self._update_window_title()
        self.account_card.set_account(account)

        for key, page in self._pages.items():
            page.set_database(new_db)
            if key == "home" and isinstance(page, HomePage):
                page.set_account_name(account.name)

        if self._current_key is not None:
            self._pages[self._current_key].on_enter()

    def close_database(self) -> None:
        """应用退出时安全关闭当前正在使用的账号数据库连接。"""
        if self.db is not None:
            self.db.close()
            self.db = None

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        if hasattr(self, "_toast"):
            self._toast.reposition(self.stack)
