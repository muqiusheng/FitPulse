"""FitPulse 现代桌面主窗口：PySide6 原生窗口壳 + QWebEngineView 内嵌双主题界面。

特点：
- 内部自动拉起零依赖本地 HTTP 服务（127.0.0.1 随机空闲端口），退出时自动释放；
- 使用持久化 QWebEngineProfile 保存用户的白昼/夜间主题偏好（localStorage）；
- 屏蔽浏览器默认右键菜单，呈现纯净的原生桌面应用观感。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path

from PySide6.QtCore import QByteArray, QStandardPaths, Qt, QUrl
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWebEngineCore import (
    QWebEngineDownloadRequest, QWebEnginePage, QWebEngineProfile, QWebEngineSettings,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QFileDialog, QMainWindow

from fitpulse.accounts import AccountManager
from fitpulse.web.server import FitPulseWebServer

_DOWNLOAD_FILTERS = {
    ".xlsx": "Excel 工作簿 (*.xlsx)",
    ".csv": "CSV 表格 (*.csv)",
    ".zip": "ZIP 压缩包 (*.zip)",
    ".json": "JSON 数据 (*.json)",
    ".txt": "文本报告 (*.txt)",
    ".db": "SQLite 数据库 (*.db)",
}

_APP_ICON_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <rect x="4" y="4" width="56" height="56" rx="16" fill="#1F6F5B"/>
  <polyline points="14,34 23,34 28,20 36,44 41,34 50,34"
            fill="none" stroke="#FFFFFF" stroke-width="4.5"
            stroke-linecap="round" stroke-linejoin="round"/>
</svg>
"""


def _build_app_icon() -> QIcon:
    icon_path = Path(__file__).with_name("assets") / "fitpulse.ico"
    if icon_path.is_file():
        return QIcon(str(icon_path))

    renderer = QSvgRenderer(QByteArray(_APP_ICON_SVG.encode("utf-8")))
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)


class WebMainWindow(QMainWindow):
    """基于 PySide6 + QWebEngineView 的现代 FitPulse 桌面主窗口。"""

    def __init__(
        self,
        account_manager: AccountManager | None = None,
        *,
        today_fn: Callable[[], date] = date.today,
        port: int = 0,
    ) -> None:
        super().__init__()
        self._accounts = account_manager or AccountManager()
        self._server = FitPulseWebServer(
            self._accounts,
            host="127.0.0.1",
            port=port,
            today_fn=today_fn,
        )
        self._url = self._server.start()

        self.setWindowTitle("FitPulse · 个人健身与健康管理")
        self.setWindowIcon(_build_app_icon())
        self.resize(1280, 800)
        self.setMinimumSize(1040, 660)

        # 使用本地持久化 Profile，记住用户的白昼/夜间主题选择
        profile_dir = Path(self._accounts.data_dir) / "web_profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        self._profile = QWebEngineProfile("fitpulse", self)
        self._profile.setPersistentStoragePath(str(profile_dir))
        self._profile.setCachePath(str(profile_dir / "cache"))
        self._profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.NoCache)
        self._profile.downloadRequested.connect(self._handle_download)

        self._page = QWebEnginePage(self._profile, self)
        self._page.setBackgroundColor(QColor("#F6F5F0"))

        self._view = QWebEngineView(self)
        self._view.setPage(self._page)
        self._view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)

        settings = self._view.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled, True)

        self.setCentralWidget(self._view)
        self._view.load(QUrl(self._url))

    def _handle_download(self, download: QWebEngineDownloadRequest) -> None:
        directory = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        default_dir = Path(directory) if directory and Path(directory).is_dir() else (
            self._accounts.data_dir / "exports"
        )
        suggested = default_dir / download.downloadFileName()
        file_filter = _DOWNLOAD_FILTERS.get(suggested.suffix.lower(), "所有文件 (*)")
        filename, _ = QFileDialog.getSaveFileName(self, "保存导出文件", str(suggested), file_filter)
        if not filename:
            download.cancel()
            return

        destination = Path(filename)
        download.setDownloadDirectory(str(destination.parent))
        download.setDownloadFileName(destination.name)
        download.accept()

    @property
    def server_url(self) -> str:
        return self._url

    def shutdown_server(self) -> None:
        """停止内置本地服务。"""
        self._server.stop()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.shutdown_server()
        super().closeEvent(event)
