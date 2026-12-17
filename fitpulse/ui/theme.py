"""FitPulse 统一浅色系视觉主题与 QSS 样式表。

设计原则（对应 PRODUCT.md GUI 验收要求）：
- 浅色柔和背景 + 纯白圆角卡片 + 深色高对比度文字 + 青绿色主按钮
- 所有可聚焦控件带清晰的青绿色焦点框，方便 Tab 键盘切换
- 使用 Windows 清晰的中文界面字体，兼容 1280x720 与 125% 显示缩放
"""

from __future__ import annotations

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

# 颜色常量（供页面组件与 Matplotlib 图表复用，保证视觉统一）
COLORS = {
    "bg_canvas": "#F3F7F6",
    "bg_surface": "#FFFFFF",
    "bg_subtle": "#F8FAFC",
    "bg_hover": "#EEF4F3",
    "border": "#DCE6E4",
    "border_strong": "#C3D4D0",
    "text_primary": "#0F172A",
    "text_secondary": "#475569",
    "text_muted": "#64748B",
    "primary": "#0D9488",
    "primary_hover": "#0F766E",
    "primary_pressed": "#115E59",
    "primary_soft": "#E6F7F5",
    "primary_focus": "#14B8A6",
    "success_text": "#047857",
    "success_bg": "#ECFDF5",
    "warning_text": "#B45309",
    "warning_bg": "#FFFBEB",
    "danger_text": "#B91C1C",
    "danger_bg": "#FEF2F2",
    "danger_solid": "#DC2626",
    "info_text": "#0369A1",
    "info_bg": "#F0F9FF",
}

FONT_FAMILY = "Microsoft YaHei UI"


def build_stylesheet() -> str:
    """生成全局 QSS 样式表。"""
    c = COLORS
    return f"""
    QMainWindow, QWidget#RootContainer {{
        background-color: {c["bg_canvas"]};
        color: {c["text_primary"]};
        font-family: "{FONT_FAMILY}", "Segoe UI", sans-serif;
        font-size: 13px;
    }}

    /* 左侧导航栏 */
    QFrame#Sidebar {{
        background-color: {c["bg_surface"]};
        border-right: 1px solid {c["border"]};
    }}

    QLabel#BrandLogo {{
        background-color: {c["primary"]};
        color: #FFFFFF;
        font-size: 16px;
        font-weight: 700;
        border-radius: 10px;
    }}

    QLabel#BrandTitle {{
        color: {c["text_primary"]};
        font-size: 18px;
        font-weight: 700;
    }}

    QLabel#BrandSubtitle {{
        color: {c["text_muted"]};
        font-size: 11px;
    }}

    QPushButton[navItem="true"] {{
        text-align: left;
        padding: 10px 14px;
        border-radius: 10px;
        border: 1px solid transparent;
        background-color: transparent;
        color: {c["text_secondary"]};
        font-size: 14px;
        font-weight: 500;
    }}

    QPushButton[navItem="true"]:hover {{
        background-color: {c["bg_hover"]};
        color: {c["text_primary"]};
    }}

    QPushButton[navItem="true"]:checked {{
        background-color: {c["primary_soft"]};
        color: {c["primary_hover"]};
        font-weight: 700;
        border: 1px solid #B7E7E1;
    }}

    QPushButton[navItem="true"]:focus {{
        border: 2px solid {c["primary_focus"]};
    }}

    QFrame#StoragePill {{
        background-color: {c["bg_subtle"]};
        border: 1px solid {c["border"]};
        border-radius: 10px;
    }}

    QLabel#StorageDot {{
        background-color: #10B981;
        border-radius: 4px;
    }}

    QLabel#StorageText {{
        color: {c["text_secondary"]};
        font-size: 12px;
    }}

    /* 通用卡片容器 */
    QFrame[card="true"] {{
        background-color: {c["bg_surface"]};
        border: 1px solid {c["border"]};
        border-radius: 14px;
    }}

    QFrame[card="true"][interactive="true"]:hover {{
        border: 1px solid {c["primary_focus"]};
        background-color: #FAFFFE;
    }}

    /* 页面标题区 */
    QLabel#PageTitle {{
        color: {c["text_primary"]};
        font-size: 22px;
        font-weight: 700;
    }}

    QLabel#PageSubtitle {{
        color: {c["text_muted"]};
        font-size: 13px;
    }}

    QLabel#SectionTitle {{
        color: {c["text_primary"]};
        font-size: 15px;
        font-weight: 700;
    }}

    /* 指标数字卡片 */
    QLabel#MetricTitle {{
        color: {c["text_muted"]};
        font-size: 12px;
        font-weight: 600;
    }}

    QLabel#MetricValue {{
        color: {c["text_primary"]};
        font-size: 26px;
        font-weight: 700;
    }}

    QLabel#MetricUnit {{
        color: {c["text_secondary"]};
        font-size: 13px;
        font-weight: 500;
    }}

    QLabel#MetricHint {{
        color: {c["text_muted"]};
        font-size: 12px;
    }}

    /* 状态徽章（文字 + 颜色双重区分） */
    QLabel[badge="true"] {{
        padding: 3px 10px;
        border-radius: 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QLabel[badge="true"][tone="success"] {{
        background-color: {c["success_bg"]};
        color: {c["success_text"]};
    }}
    QLabel[badge="true"][tone="warning"] {{
        background-color: {c["warning_bg"]};
        color: {c["warning_text"]};
    }}
    QLabel[badge="true"][tone="danger"] {{
        background-color: {c["danger_bg"]};
        color: {c["danger_text"]};
    }}
    QLabel[badge="true"][tone="info"] {{
        background-color: {c["info_bg"]};
        color: {c["info_text"]};
    }}
    QLabel[badge="true"][tone="neutral"] {{
        background-color: {c["bg_hover"]};
        color: {c["text_secondary"]};
    }}

    /* 按钮体系 */
    QPushButton[variant="primary"] {{
        background-color: {c["primary"]};
        color: #FFFFFF;
        border: 1px solid {c["primary"]};
        border-radius: 9px;
        padding: 8px 16px;
        font-size: 13px;
        font-weight: 600;
    }}
    QPushButton[variant="primary"]:hover {{
        background-color: {c["primary_hover"]};
        border-color: {c["primary_hover"]};
    }}
    QPushButton[variant="primary"]:pressed {{
        background-color: {c["primary_pressed"]};
    }}
    QPushButton[variant="primary"]:disabled {{
        background-color: #99D5CE;
        border-color: #99D5CE;
    }}

    QPushButton[variant="secondary"] {{
        background-color: {c["bg_surface"]};
        color: {c["text_primary"]};
        border: 1px solid {c["border_strong"]};
        border-radius: 9px;
        padding: 8px 14px;
        font-size: 13px;
        font-weight: 600;
    }}
    QPushButton[variant="secondary"]:hover {{
        background-color: {c["bg_hover"]};
        border-color: {c["primary"]};
        color: {c["primary_hover"]};
    }}

    QPushButton[variant="danger"] {{
        background-color: {c["danger_bg"]};
        color: {c["danger_text"]};
        border: 1px solid #FECACA;
        border-radius: 9px;
        padding: 8px 14px;
        font-size: 13px;
        font-weight: 600;
    }}
    QPushButton[variant="danger"]:hover {{
        background-color: #FEE2E2;
        border-color: {c["danger_solid"]};
    }}

    QPushButton:focus {{
        outline: none;
        border: 2px solid {c["primary_focus"]};
    }}

    /* 输入控件与清晰焦点 */
    QLineEdit, QSpinBox, QDoubleSpinBox, QDateEdit, QComboBox, QTextEdit {{
        background-color: {c["bg_surface"]};
        color: {c["text_primary"]};
        border: 1px solid {c["border_strong"]};
        border-radius: 8px;
        padding: 6px 10px;
        min-height: 20px;
    }}
    QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
    QDateEdit:focus, QComboBox:focus, QTextEdit:focus {{
        border: 2px solid {c["primary_focus"]};
    }}
    QLineEdit[error="true"], QSpinBox[error="true"],
    QDoubleSpinBox[error="true"], QDateEdit[error="true"], QComboBox[error="true"] {{
        border: 2px solid {c["danger_solid"]};
        background-color: {c["danger_bg"]};
    }}

    /* 表格样式 */
    QTableWidget, QTableView {{
        background-color: {c["bg_surface"]};
        alternate-background-color: {c["bg_subtle"]};
        gridline-color: {c["border"]};
        border: 1px solid {c["border"]};
        border-radius: 10px;
        selection-background-color: {c["primary_soft"]};
        selection-color: {c["text_primary"]};
    }}
    QHeaderView::section {{
        background-color: {c["bg_subtle"]};
        color: {c["text_secondary"]};
        padding: 8px 10px;
        border: none;
        border-bottom: 1px solid {c["border"]};
        font-weight: 600;
    }}

    /* 滚动区域与轻量滚动条 */
    QScrollArea {{
        border: none;
        background-color: transparent;
    }}
    QScrollArea > QWidget > QWidget {{
        background-color: transparent;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 2px 0;
    }}
    QScrollBar::handle:vertical {{
        background: #CBD5E1;
        border-radius: 4px;
        min-height: 28px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: #94A3B8;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 8px;
        margin: 0 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: #CBD5E1;
        border-radius: 4px;
        min-width: 28px;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0px;
    }}
    """


def apply_theme(app: QApplication) -> None:
    """将 FitPulse 统一字体与样式应用到 QApplication。"""
    app.setFont(QFont(FONT_FAMILY, 10))
    app.setStyleSheet(build_stylesheet())
