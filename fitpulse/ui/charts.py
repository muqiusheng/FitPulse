"""FitPulse Matplotlib 嵌入式中文画布组件。

封装 PySide6 嵌入 Matplotlib 的标准方式，并统一配置中文字体与负号显示，
供体重折线图与 6 项统计分析图表直接复用。
"""

from __future__ import annotations

from matplotlib import rcParams
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6.QtWidgets import QSizePolicy, QWidget

from .theme import COLORS


def configure_matplotlib_chinese() -> None:
    """配置 Matplotlib 使用常见中文字体，并修复负号显示为方块的问题。"""
    rcParams["font.sans-serif"] = [
        "Microsoft YaHei",
        "SimHei",
        "PingFang SC",
        "Noto Sans CJK SC",
        "DejaVu Sans",
    ]
    rcParams["axes.unicode_minus"] = False
    rcParams["axes.edgecolor"] = COLORS["border_strong"]
    rcParams["axes.labelcolor"] = COLORS["text_secondary"]
    rcParams["xtick.color"] = COLORS["text_secondary"]
    rcParams["ytick.color"] = COLORS["text_secondary"]
    rcParams["text.color"] = COLORS["text_primary"]


class MplCanvas(FigureCanvasQTAgg):
    """可嵌入 PySide6 布局的 Matplotlib 图表画布。"""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        width: float = 6.0,
        height: float = 3.2,
        dpi: int = 100,
    ) -> None:
        configure_matplotlib_chinese()
        self.figure = Figure(
            figsize=(width, height),
            dpi=dpi,
            facecolor=COLORS["bg_surface"],
        )
        self.axes = self.figure.add_subplot(111)
        self.axes.set_facecolor(COLORS["bg_surface"])
        super().__init__(self.figure)
        self.setParent(parent)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self.updateGeometry()

    def reset_axes(self):
        """清空并重置单个坐标系，供重绘图表使用。"""
        self.figure.clear()
        self.axes = self.figure.add_subplot(111)
        self.axes.set_facecolor(COLORS["bg_surface"])
        return self.axes
