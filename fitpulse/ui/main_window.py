"""FitPulse 主窗口：左侧导航栏 + 右侧多页面堆叠容器。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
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

from .pages import (
    AnalyticsPage,
    HomePage,
    MealsPage,
    ProfilePage,
    WeightsPage,
    WorkoutsPage,
)
from .pages.base import BasePage

if TYPE_CHECKING:
    from fitpulse.storage import Database


NAV_ITEMS: tuple[tuple[str, str], ...] = (
    ("home", "首页"),
    ("workouts", "运动"),
    ("meals", "饮食"),
    ("weights", "体重"),
    ("analytics", "统计"),
    ("profile", "我的"),
)


class MainWindow(QMainWindow):
    """FitPulse 桌面端主窗口。"""

    def __init__(
        self,
        db: Database | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("FitPulse · 个人健身与健康管理系统")
        self.resize(1280, 720)
        self.setMinimumSize(1024, 640)

        self._pages: dict[str, BasePage] = {}
        self._nav_buttons: dict[str, QPushButton] = {}
        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)

        self._build_ui()
        self.navigate_to("home")

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("RootContainer")
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        sidebar = self._build_sidebar()
        self.stack = QStackedWidget()

        home_page = HomePage(db=self.db)
        home_page.navigate_requested.connect(self.navigate_to)

        page_instances: dict[str, BasePage] = {
            "home": home_page,
            "workouts": WorkoutsPage(db=self.db),
            "meals": MealsPage(db=self.db),
            "weights": WeightsPage(db=self.db),
            "analytics": AnalyticsPage(db=self.db),
            "profile": ProfilePage(db=self.db),
        }

        for key, _label in NAV_ITEMS:
            page = page_instances[key]
            page.data_changed.connect(self._on_any_data_changed)
            self._pages[key] = page
            self.stack.addWidget(page)

        root_layout.addWidget(sidebar)
        root_layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(16, 22, 16, 18)
        layout.setSpacing(8)

        # 品牌标题区
        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)

        logo = QLabel("FP")
        logo.setObjectName("BrandLogo")
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setFixedSize(38, 38)

        brand_text = QVBoxLayout()
        brand_text.setSpacing(2)
        title = QLabel("FitPulse")
        title.setObjectName("BrandTitle")
        subtitle = QLabel("个人健身与健康管理")
        subtitle.setObjectName("BrandSubtitle")
        brand_text.addWidget(title)
        brand_text.addWidget(subtitle)

        brand_row.addWidget(logo)
        brand_row.addLayout(brand_text, 1)
        layout.addLayout(brand_row)
        layout.addSpacing(18)

        # 6 个主导航入口（顺序与 PRODUCT.md 完全一致）
        for key, label in NAV_ITEMS:
            btn = QPushButton(label)
            btn.setProperty("navItem", True)
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, target=key: self.navigate_to(target))
            self._nav_group.addButton(btn)
            self._nav_buttons[key] = btn
            layout.addWidget(btn)

        layout.addStretch(1)

        # 底部本地数据库状态提示条
        pill = QFrame()
        pill.setObjectName("StoragePill")
        pill_layout = QHBoxLayout(pill)
        pill_layout.setContentsMargins(12, 10, 12, 10)
        pill_layout.setSpacing(8)

        dot = QLabel()
        dot.setObjectName("StorageDot")
        dot.setFixedSize(8, 8)

        storage_label = QLabel("SQLite 本地存储已就绪")
        storage_label.setObjectName("StorageText")
        if self.db is not None:
            db_path = getattr(self.db, "path", None)
            if isinstance(db_path, (Path, str)):
                pill.setToolTip(f"数据库位置：{db_path}")

        pill_layout.addWidget(dot)
        pill_layout.addWidget(storage_label, 1)
        layout.addWidget(pill)

        return sidebar

    def _on_any_data_changed(self) -> None:
        """任意模块完成写入后，刷新首页汇总并保持当前页同步。"""
        home = self._pages.get("home")
        if home is not None and self.stack.currentWidget() is not home:
            home.refresh_data()

    def navigate_to(self, page_key: str) -> None:
        """切换到指定功能页面，并刷新该页数据。"""
        if page_key not in self._pages:
            return
        btn = self._nav_buttons[page_key]
        if not btn.isChecked():
            btn.setChecked(True)
        page = self._pages[page_key]
        self.stack.setCurrentWidget(page)
        page.refresh_data()
