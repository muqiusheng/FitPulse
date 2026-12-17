"""FitPulse Matplotlib 嵌入式中文画布组件。

封装 PySide6 嵌入 Matplotlib 的标准方式，并统一配置中文字体、负号与清爽坐标轴样式。
设置 minimumWidth=0，彻底避免两列图表在 1280x720 / 125% 缩放下宽度溢出。
"""

from __future__ import annotations

from datetime import date

from matplotlib import rcParams
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.dates import AutoDateLocator, DateFormatter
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
    rcParams["axes.edgecolor"] = COLORS["border"]
    rcParams["axes.labelcolor"] = COLORS["text_muted"]
    rcParams["xtick.color"] = COLORS["text_muted"]
    rcParams["ytick.color"] = COLORS["text_muted"]
    rcParams["text.color"] = COLORS["text_primary"]
    rcParams["font.size"] = 9.5


def style_axes(ax, *, grid_axis: str = "y") -> None:
    """应用 Apple Health 风格的极简无冗余边框坐标系。"""
    ax.set_facecolor(COLORS["bg_surface"])
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color(COLORS["border"])
    ax.tick_params(axis="both", which="both", length=0, pad=6, labelsize=9)
    if grid_axis:
        ax.grid(axis=grid_axis, color="#EEF3F1", linestyle="-", linewidth=1.0)
        ax.set_axisbelow(True)


def format_date_axis(ax, start: date, end: date, *, max_ticks: int = 7) -> None:
    """按完整日期区间统一横轴刻度格式，避免不同图表时间轴错位或重叠。"""
    span = (end - start).days + 1
    if span <= 1:
        ax.set_xticks([start])
        ax.xaxis.set_major_formatter(DateFormatter("%m/%d"))
    else:
        locator = AutoDateLocator(minticks=2, maxticks=max_ticks)
        ax.xaxis.set_major_locator(locator)
        ax.xaxis.set_major_formatter(DateFormatter("%m/%d"))


class MplCanvas(FigureCanvasQTAgg):
    """可嵌入 PySide6 布局且自适应宽度的 Matplotlib 图表画布。"""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        width: float = 4.6,
        height: float = 2.2,
        dpi: int = 100,
        min_height: int = 190,
    ) -> None:
        configure_matplotlib_chinese()
        self.figure = Figure(
            figsize=(width, height),
            dpi=dpi,
            facecolor=COLORS["bg_surface"],
        )
        self.axes = self.figure.add_subplot(111)
        style_axes(self.axes)
        super().__init__(self.figure)
        self.setParent(parent)
        self.setMinimumWidth(0)
        self.setMinimumHeight(min_height)
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Fixed if min_height > 0 else QSizePolicy.Policy.Expanding,
        )
        self.setFixedHeight(min_height)
        self.updateGeometry()

    def reset_axes(self):
        """清空并重置单个坐标系，供重绘图表使用。"""
        self.figure.clear()
        self.axes = self.figure.add_subplot(111)
        style_axes(self.axes)
        return self.axes
