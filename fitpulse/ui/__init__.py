"""FitPulse 桌面图形界面（PySide6）模块包。"""

__all__ = ["MainWindow"]


def __getattr__(name: str):
    # 保留原有导入接口，现代窗口无需加载经典图表和 Matplotlib。
    if name == "MainWindow":
        from .main_window import MainWindow

        return MainWindow
    raise AttributeError(name)
