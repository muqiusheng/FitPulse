"""FitPulse 应用启动入口。

支持三种启动模式：
- `python -m fitpulse`（默认）：启动 PySide6 + QWebEngineView 现代双主题原生桌面窗口；
- `python -m fitpulse --web [--port 8765]`：启动本地 Web 服务，可在任意浏览器打开预览；
- `python -m fitpulse --classic`：启动经典纯 Qt 控件界面（保留向后兼容）。
"""

from __future__ import annotations

import argparse
import os
import sys
import time

# Windows 下 QtWebEngine 使用 DirectComposition 在双显卡/遮罩切换时偶发棋盘格或三角撕裂闪烁，
# 在初始化 Qt 之前显式禁用 DirectComposition，改用稳定交换链渲染。
if sys.platform == "win32":
    _existing_flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
    if "--disable-direct-composition" not in _existing_flags:
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (
            f"{_existing_flags} --disable-direct-composition".strip()
        )

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from fitpulse.accounts import AccountManager
from fitpulse.models import FitPulseError
from fitpulse.ui.main_window import MainWindow
from fitpulse.ui.theme import apply_theme
from fitpulse.web.server import FitPulseWebServer


def _run_web_server(host: str, port: int) -> int:
    try:
        account_manager = AccountManager()
    except FitPulseError as exc:
        print(f"数据库初始化失败：{exc.message}", file=sys.stderr)
        return 1

    server = FitPulseWebServer(account_manager, host=host, port=port)
    url = server.start()
    print(f"FitPulse 本地服务已启动：{url}", flush=True)
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\n正在关闭 FitPulse 本地服务...", flush=True)
    finally:
        server.stop()
    return 0


def _run_classic_desktop(qt_args: list[str]) -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(qt_args)
    app.setApplicationName("FitPulse")
    apply_theme(app)

    try:
        account_manager = AccountManager()
        db = account_manager.open_database()
    except FitPulseError as exc:
        QMessageBox.critical(
            None,
            "数据库初始化失败",
            f"{exc.message}\n\n请检查本地存储路径权限后重试。",
        )
        return 1

    window = MainWindow(db=db, account_manager=account_manager)
    app.aboutToQuit.connect(window.close_database)
    window.show()
    return app.exec()


def _run_modern_desktop(qt_args: list[str]) -> int:
    try:
        from fitpulse.ui.web_window import WebMainWindow
    except Exception:
        # 若环境未安装 QtWebEngine，自动回退经典 Qt 桌面窗口
        return _run_classic_desktop(qt_args)

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(qt_args)
    app.setApplicationName("FitPulse")

    try:
        account_manager = AccountManager()
        window = WebMainWindow(account_manager=account_manager)
    except FitPulseError as exc:
        QMessageBox.critical(
            None,
            "数据库初始化失败",
            f"{exc.message}\n\n请检查本地存储路径权限后重试。",
        )
        return 1

    app.aboutToQuit.connect(window.shutdown_server)
    window.show()
    return app.exec()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FitPulse 个人健身与健康管理系统")
    parser.add_argument("--web", action="store_true", help="仅启动本地 HTTP 服务，在浏览器中打开")
    parser.add_argument("--classic", action="store_true", help="使用经典纯 Qt 控件界面启动")
    parser.add_argument("--host", default="127.0.0.1", help="--web 模式监听地址（默认 127.0.0.1）")
    parser.add_argument("--port", type=int, default=8765, help="--web 模式监听端口（默认 8765）")
    args, unknown = parser.parse_known_args(argv)
    qt_args = [sys.argv[0], *unknown]

    if args.web:
        return _run_web_server(args.host, args.port)
    if args.classic:
        return _run_classic_desktop(qt_args)
    return _run_modern_desktop(qt_args)


if __name__ == "__main__":
    raise SystemExit(main())
