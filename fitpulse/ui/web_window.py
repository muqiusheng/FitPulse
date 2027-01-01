"""FitPulse 现代桌面主窗口：PySide6 原生窗口壳 + QWebEngineView 内嵌双主题界面。

特点：
- 内部自动拉起零依赖本地 HTTP 服务（127.0.0.1 随机空闲端口），退出时自动释放；
- 使用持久化 QWebEngineProfile 保存用户的白昼/夜间主题偏好（localStorage）；
- 屏蔽浏览器默认右键菜单，呈现纯净的原生桌面应用观感。
"""

from __future__ import annotations

import ctypes
import logging
import sys
from collections.abc import Callable
from ctypes import wintypes
from datetime import date
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, QFile, QIODevice, QObject, QStandardPaths, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import (
    QWebEngineDownloadRequest, QWebEnginePage, QWebEngineProfile, QWebEngineScript, QWebEngineSettings,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QFileDialog, QMainWindow

from fitpulse.accounts import AccountManager
from fitpulse.web.server import FitPulseWebServer

_LOGGER = logging.getLogger(__name__)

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

_DESKTOP_SCRIPT = """
(() => {
    const transport = window.qt?.webChannelTransport;
    if (!transport) return;
    new QWebChannel(transport, ({ objects }) => {
        const bridge = objects.fitpulseWindowBridge;
        const root = document.documentElement;
        const syncTheme = () => {
            const theme = root.getAttribute("data-theme");
            bridge.setDarkTheme(theme === "obsidian" || theme === "aurora");
        };
        const syncState = (maximized) => {
            root.setAttribute("data-maximized", String(maximized));
            window.dispatchEvent(new CustomEvent("fitpulse:window-state", { detail: { maximized } }));
        };
        window.fitpulseDesktop = {
            minimize: () => bridge.minimize(),
            toggleMaximize: () => bridge.toggleMaximize(),
            close: () => bridge.closeWindow(),
            startDrag: () => bridge.startDrag(),
            setDarkTheme: (isDark) => bridge.setDarkTheme(Boolean(isDark)),
        };
        root.setAttribute("data-desktop", "true");
        bridge.maximizedChanged.connect(syncState);
        bridge.isMaximized(syncState);
        new MutationObserver(syncTheme).observe(root, { attributes: true, attributeFilter: ["data-theme"] });
        syncTheme();
    });
})();
"""


class _WindowBridge(QObject):
    maximizedChanged = Signal(bool)

    def __init__(self, window: WebMainWindow) -> None:
        super().__init__(window)
        self._window = window

    @Slot()
    def minimize(self) -> None:
        self._window.showMinimized()

    @Slot()
    def toggleMaximize(self) -> None:
        if self._window.isMaximized():
            self._window.showNormal()
        else:
            self._window.showMaximized()

    @Slot()
    def closeWindow(self) -> None:
        self._window.close()

    @Slot()
    def startDrag(self) -> None:
        handle = self._window.windowHandle()
        move = getattr(handle, "startSystemMove", None)
        if move is not None:
            try:
                move()
            except RuntimeError:
                _LOGGER.debug("Could not start native window move", exc_info=True)

    @Slot(bool)
    def setDarkTheme(self, is_dark: bool) -> None:
        self._window._page.setBackgroundColor(QColor("#0B0C0E" if is_dark else "#EFFAF5"))

    @Slot(result=bool)
    def isMaximized(self) -> bool:
        return self._window.isMaximized()


class _MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD),
    ]


class _WindowsFrame:
    WM_NCCALCSIZE = 0x0083
    WM_NCHITTEST = 0x0084
    GWL_STYLE = -16
    NATIVE_STYLES = 0x00CF0000  # WS_CAPTION | WS_SYSMENU | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX
    FRAME_CHANGED = 0x0037  # SWP_FRAMECHANGED | SWP_NOACTIVATE | SWP_NOZORDER | SWP_NOMOVE | SWP_NOSIZE
    HIT_LEFT, HIT_RIGHT, HIT_TOP, HIT_TOP_LEFT, HIT_TOP_RIGHT = 10, 11, 12, 13, 14
    HIT_BOTTOM, HIT_BOTTOM_LEFT, HIT_BOTTOM_RIGHT = 15, 16, 17
    RESIZE_BORDER = 6

    def __init__(self) -> None:
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        hwnd, rect = wintypes.HWND, ctypes.POINTER(wintypes.RECT)
        signatures = (
            ("GetWindowLongW", wintypes.LONG, (hwnd, ctypes.c_int)),
            ("SetWindowLongW", wintypes.LONG, (hwnd, ctypes.c_int, wintypes.LONG)),
            ("SetWindowPos", wintypes.BOOL, (hwnd, hwnd, *(ctypes.c_int,) * 4, wintypes.UINT)),
            ("IsZoomed", wintypes.BOOL, (hwnd,)),
            ("IsIconic", wintypes.BOOL, (hwnd,)),
            ("GetWindowRect", wintypes.BOOL, (hwnd, rect)),
            ("MonitorFromRect", wintypes.HMONITOR, (rect, wintypes.DWORD)),
            ("GetMonitorInfoW", wintypes.BOOL, (wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo))),
        )
        for name, result, arguments in signatures:
            function = getattr(self.user32, name)
            function.restype = result
            function.argtypes = arguments

    def enable(self, hwnd: int) -> None:
        style = self.user32.GetWindowLongW(hwnd, self.GWL_STYLE)
        ctypes.set_last_error(0)
        previous = self.user32.SetWindowLongW(hwnd, self.GWL_STYLE, style | self.NATIVE_STYLES)
        if not previous and ctypes.get_last_error():
            raise ctypes.WinError(ctypes.get_last_error())
        if not self.user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, self.FRAME_CHANGED):
            raise ctypes.WinError(ctypes.get_last_error())

    def handle(self, msg: wintypes.MSG) -> int | None:
        if msg.message == self.WM_NCCALCSIZE and msg.wParam and msg.lParam:
            if self.user32.IsZoomed(msg.hWnd):
                # NCCALCSIZE_PARAMS begins with rgrc[0], the proposed client rectangle.
                bounds = wintypes.RECT.from_address(msg.lParam)
                monitor = self.user32.MonitorFromRect(ctypes.byref(bounds), 2)  # MONITOR_DEFAULTTONEAREST
                info = _MonitorInfo(cbSize=ctypes.sizeof(_MonitorInfo))
                if monitor and self.user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                    bounds.left, bounds.top = info.rcWork.left, info.rcWork.top
                    bounds.right, bounds.bottom = info.rcWork.right, info.rcWork.bottom
            return 0
        if msg.message == self.WM_NCHITTEST:
            return self._resize_hit(msg)
        return None

    def _resize_hit(self, msg: wintypes.MSG) -> int | None:
        if self.user32.IsZoomed(msg.hWnd) or self.user32.IsIconic(msg.hWnd):
            return None
        bounds = wintypes.RECT()
        if not self.user32.GetWindowRect(msg.hWnd, ctypes.byref(bounds)):
            return None
        # LPARAM contains signed screen coordinates, including on monitors left of the primary.
        x = ctypes.c_short(msg.lParam & 0xFFFF).value
        y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
        if not (bounds.left <= x < bounds.right and bounds.top <= y < bounds.bottom):
            return None
        border = self.RESIZE_BORDER
        left = x < bounds.left + border
        right = x >= bounds.right - border
        if y < bounds.top + border:
            return self.HIT_TOP_LEFT if left else self.HIT_TOP_RIGHT if right else self.HIT_TOP
        if y >= bounds.bottom - border:
            return self.HIT_BOTTOM_LEFT if left else self.HIT_BOTTOM_RIGHT if right else self.HIT_BOTTOM
        if left:
            return self.HIT_LEFT
        if right:
            return self.HIT_RIGHT
        return None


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
        flags = Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
        if sys.platform == "win32":
            flags |= (
                Qt.WindowType.WindowSystemMenuHint | Qt.WindowType.WindowMinimizeButtonHint
                | Qt.WindowType.WindowMaximizeButtonHint
            )
        super().__init__(flags=flags)
        self._windows_frame = None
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
        self._page.setBackgroundColor(QColor("#EFFAF5"))
        self._window_bridge = _WindowBridge(self)
        self._install_window_channel()

        self._view = QWebEngineView(self)
        self._view.setPage(self._page)
        self._view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)

        settings = self._view.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled, False)

        self.setCentralWidget(self._view)
        if sys.platform == "win32":
            try:
                self._windows_frame = _WindowsFrame()
                self._windows_frame.enable(int(self.winId()))
            except (OSError, ValueError, TypeError, AttributeError):
                _LOGGER.warning("Could not configure the native window frame", exc_info=True)
        self._view.load(QUrl(self._url))

    def _install_window_channel(self) -> None:
        resource = QFile(":/qtwebchannel/qwebchannel.js")
        if not resource.open(QIODevice.OpenModeFlag.ReadOnly):
            raise RuntimeError(resource.errorString())
        try:
            source = bytes(resource.readAll()).decode("utf-8")
        finally:
            resource.close()

        self._window_channel = QWebChannel(self._page)
        self._window_channel.registerObject("fitpulseWindowBridge", self._window_bridge)
        world = QWebEngineScript.ScriptWorldId.MainWorld
        self._page.setWebChannel(self._window_channel, world)

        script = QWebEngineScript()
        script.setName("fitpulse-desktop")
        script.setWorldId(world)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
        script.setRunsOnSubFrames(False)
        script.setSourceCode(source + "\n" + _DESKTOP_SCRIPT)
        self._page.scripts().insert(script)

    def nativeEvent(self, event_type, message):  # noqa: N802
        frame = getattr(self, "_windows_frame", None)
        if frame is not None and event_type == b"windows_generic_MSG":
            try:
                address = int(message)
                if address:
                    result = frame.handle(wintypes.MSG.from_address(address))
                    if result is not None:
                        return True, result
            except Exception:
                _LOGGER.debug("Could not handle the native window message", exc_info=True)
        return False, 0

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        bridge = getattr(self, "_window_bridge", None)
        if bridge is not None and event.type() == QEvent.Type.WindowStateChange:
            bridge.maximizedChanged.emit(self.isMaximized())

    def _handle_download(self, download: QWebEngineDownloadRequest) -> None:
        try:
            directory = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
            default_dir = Path(directory) if directory and Path(directory).is_dir() else (
                self._accounts.data_dir / "exports"
            )
            suggested = default_dir / (download.downloadFileName() or "FitPulse_export")
            all_files = "所有文件 (*)"
            type_filter = _DOWNLOAD_FILTERS.get(suggested.suffix.lower())
            file_filter = f"{type_filter};;{all_files}" if type_filter else all_files
            filename, _ = QFileDialog.getSaveFileName(self, "保存导出文件", str(suggested), file_filter)
            if filename:
                destination = Path(filename)
                if not destination.suffix and suggested.suffix:
                    destination = destination.with_suffix(suggested.suffix)
                destination.parent.mkdir(parents=True, exist_ok=True)
                download.setDownloadDirectory(str(destination.parent))
                download.setDownloadFileName(destination.name)
                download.accept()
                return
        except Exception:
            _LOGGER.warning("Could not save export download", exc_info=True)

        try:
            download.cancel()
        except Exception:
            _LOGGER.debug("Could not cancel export download", exc_info=True)

    @property
    def server_url(self) -> str:
        return self._url

    def shutdown_server(self) -> None:
        """停止内置本地服务。"""
        self._server.stop()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.shutdown_server()
        super().closeEvent(event)
