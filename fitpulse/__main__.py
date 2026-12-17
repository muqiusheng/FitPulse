"""FitPulse 应用启动入口：运行 `python -m fitpulse` 启动桌面窗口。"""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from fitpulse.models import FitPulseError
from fitpulse.storage import Database
from fitpulse.ui.main_window import MainWindow
from fitpulse.ui.theme import apply_theme


def main() -> int:
    """初始化高分屏策略、本地数据库与主窗口并进入事件循环。"""
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("FitPulse")
    apply_theme(app)

    try:
        db = Database()
    except FitPulseError as exc:
        QMessageBox.critical(
            None,
            "数据库初始化失败",
            f"{exc.message}\n\n请检查本地存储路径权限后重试。",
        )
        return 1

    app.aboutToQuit.connect(db.close)

    window = MainWindow(db=db)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
