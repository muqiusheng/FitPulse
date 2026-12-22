"""FitPulse 清新薄荷浅色系设计系统与全局 QSS 样式表。

对标薄荷健康 + Apple Health 桌面端视觉规范：
- 强制启用 Qt Fusion 风格与完整浅色 QPalette，彻底免疫 Windows 11 深色模式下的“白字白底”问题
- 显式定制 QSpinBox / QDoubleSpinBox / QDateEdit / QComboBox / QCheckBox / QCalendarWidget / QDialog
- 统一餐次（MEAL_COLORS）与运动类型（KIND_COLORS）语义配色，保证全站页面与图表一致
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

ASSETS_DIR = Path(__file__).resolve().parent / "assets"

COLORS = {
    "bg_canvas": "#F4F7F6",
    "bg_surface": "#FFFFFF",
    "bg_subtle": "#F8FAF9",
    "bg_muted": "#EDF2F0",
    "bg_hover": "#EFF5F3",
    "border": "#E3EAE7",
    "border_strong": "#CBD7D2",
    "text_primary": "#0F172A",
    "text_secondary": "#334155",
    "text_muted": "#64748B",
    "text_placeholder": "#94A3B8",
    # 薄荷健康风主色（清新、通透、答辩投影清晰）
    "primary": "#0EA58A",
    "primary_hover": "#0B8C75",
    "primary_pressed": "#097461",
    "primary_soft": "#E6F7F3",
    "primary_border": "#AEE6D9",
    "primary_focus": "#14B89B",
    # 语义状态色
    "success": "#10B981",
    "success_text": "#047857",
    "success_bg": "#ECFDF5",
    "warning": "#F59E0B",
    "warning_text": "#B45309",
    "warning_bg": "#FFFBEB",
    "danger": "#EF4444",
    "danger_solid": "#EF4444",
    "danger_text": "#B91C1C",
    "danger_bg": "#FEF2F2",
    "info": "#3B82F6",
    "info_text": "#1D4ED8",
    "info_bg": "#EFF6FF",
    "violet": "#8B5CF6",
    "violet_text": "#6D28D9",
    "violet_bg": "#F5F3FF",
}

# 全站统一餐次配色（饮食页与统计页严格共用）
MEAL_COLORS: dict[str, tuple[str, str, str, str]] = {
    # slot: (主色, 浅背景, 深文字, 图标名)
    "breakfast": ("#F59E0B", "#FFFBEB", "#B45309", "coffee"),
    "lunch": ("#0EA58A", "#E6F7F3", "#047857", "sun"),
    "dinner": ("#3B82F6", "#EFF6FF", "#1D4ED8", "moon"),
    "snack": ("#8B5CF6", "#F5F3FF", "#6D28D9", "sparkles"),
}

# 全站统一运动类型配色（运动页与统计页严格共用）
KIND_COLORS: dict[str, tuple[str, str, str]] = {
    # kind: (主色, 浅背景, 深文字)
    "run": ("#0EA58A", "#E6F7F3", "#047857"),
    "walk": ("#10B981", "#ECFDF5", "#047857"),
    "cycle": ("#3B82F6", "#EFF6FF", "#1D4ED8"),
    "swim": ("#06B6D4", "#ECFEFF", "#0E7490"),
    "gym": ("#F59E0B", "#FFFBEB", "#B45309"),
}

FONT_FAMILY = "Microsoft YaHei UI"


def _asset_url(filename: str) -> str:
    return (ASSETS_DIR / filename).as_posix()


def build_light_palette() -> QPalette:
    """构造完整的浅色 QPalette，确保 Windows 11 深色模式下所有控件文字清晰可读。"""
    p = QPalette()
    c = COLORS

    window = QColor(c["bg_canvas"])
    surface = QColor(c["bg_surface"])
    subtle = QColor(c["bg_subtle"])
    text = QColor(c["text_primary"])
    muted = QColor(c["text_muted"])
    placeholder = QColor(c["text_placeholder"])
    primary = QColor(c["primary"])
    primary_soft = QColor(c["primary_soft"])
    border = QColor(c["border_strong"])

    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        p.setColor(group, QPalette.ColorRole.Window, window)
        p.setColor(group, QPalette.ColorRole.WindowText, text)
        p.setColor(group, QPalette.ColorRole.Base, surface)
        p.setColor(group, QPalette.ColorRole.AlternateBase, subtle)
        p.setColor(group, QPalette.ColorRole.ToolTipBase, QColor("#1E293B"))
        p.setColor(group, QPalette.ColorRole.ToolTipText, QColor("#FFFFFF"))
        p.setColor(group, QPalette.ColorRole.Text, text)
        p.setColor(group, QPalette.ColorRole.Button, surface)
        p.setColor(group, QPalette.ColorRole.ButtonText, text)
        p.setColor(group, QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
        p.setColor(group, QPalette.ColorRole.Link, primary)
        p.setColor(group, QPalette.ColorRole.Highlight, primary_soft)
        p.setColor(group, QPalette.ColorRole.HighlightedText, text)
        p.setColor(group, QPalette.ColorRole.PlaceholderText, placeholder)
        p.setColor(group, QPalette.ColorRole.Mid, border)
        p.setColor(group, QPalette.ColorRole.Dark, border)
        p.setColor(group, QPalette.ColorRole.Light, surface)

    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, muted)
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, muted)
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, muted)
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Base, subtle)
    p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Button, subtle)
    return p


def build_stylesheet() -> str:
    """生成清新薄荷浅色系全局 QSS 样式表。"""
    c = COLORS
    up_svg = _asset_url("chevron-up.svg")
    down_svg = _asset_url("chevron-down.svg")
    cal_svg = _asset_url("calendar.svg")
    check_svg = _asset_url("check.svg")

    return f"""
    QWidget {{
        color: {c["text_primary"]};
        font-family: "{FONT_FAMILY}", "Segoe UI", sans-serif;
        font-size: 13px;
    }}

    QMainWindow, QWidget#RootContainer {{
        background-color: {c["bg_canvas"]};
    }}

    QDialog, QMessageBox {{
        background-color: {c["bg_surface"]};
        color: {c["text_primary"]};
    }}

    QMessageBox QLabel {{
        color: {c["text_primary"]};
        background-color: transparent;
    }}

    QLabel {{
        color: {c["text_primary"]};
        background-color: transparent;
    }}

    QToolTip {{
        background-color: #1E293B;
        color: #FFFFFF;
        border: none;
        border-radius: 6px;
        padding: 5px 9px;
        font-size: 12px;
    }}

    /* ===== 左侧导航栏 ===== */
    QFrame#Sidebar {{
        background-color: {c["bg_surface"]};
        border-right: 1px solid {c["border"]};
    }}

    QLabel#BrandLogo {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
            stop:0 #14B89B, stop:1 #0B8C75);
        border-radius: 11px;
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
        outline: none;
    }}

    QPushButton[navItem="true"]:hover {{
        background-color: {c["bg_hover"]};
        color: {c["text_primary"]};
    }}

    QPushButton[navItem="true"]:checked {{
        background-color: {c["primary_soft"]};
        color: {c["primary_hover"]};
        font-weight: 700;
        border: 1px solid transparent;
    }}

    QPushButton[navItem="true"]:focus {{
        border: 1px solid transparent;
        outline: none;
    }}

    QFrame#PrivacyPill {{
        background-color: {c["bg_subtle"]};
        border: 1px solid {c["border"]};
        border-radius: 10px;
    }}

    QLabel#PrivacyText {{
        color: {c["text_muted"]};
        font-size: 12px;
    }}

    /* ===== 侧边栏与弹窗账号切换组件 ===== */
    QFrame#AccountSwitchCard {{
        background-color: {c["bg_subtle"]};
        border: 1px solid {c["border"]};
        border-radius: 12px;
    }}
    QFrame#AccountSwitchCard:hover {{
        background-color: #F4FBF9;
        border: 1px solid {c["primary_border"]};
    }}

    QFrame#AccountOptionCard {{
        background-color: {c["bg_surface"]};
        border: 1px solid {c["border"]};
        border-radius: 12px;
    }}
    QFrame#AccountOptionCard:hover {{
        background-color: #F4FBF9;
        border: 1px solid {c["primary_border"]};
    }}
    QFrame#AccountOptionCard[active="true"] {{
        background-color: {c["primary_soft"]};
        border: 1.5px solid {c["primary"]};
    }}

    /* ===== 通用卡片 ===== */
    QFrame[card="true"] {{
        background-color: {c["bg_surface"]};
        border: 1px solid {c["border"]};
        border-radius: 16px;
    }}

    QFrame[card="true"][interactive="true"]:hover {{
        border: 1px solid {c["primary_border"]};
        background-color: #FAFFFD;
    }}

    /* ===== 分段切换器（Apple 风格） ===== */
    QFrame#SegmentedControl {{
        background-color: {c["bg_muted"]};
        border: none;
        border-radius: 10px;
        padding: 2px;
    }}

    QPushButton[segment="true"] {{
        background-color: transparent;
        color: {c["text_secondary"]};
        border: none;
        border-radius: 8px;
        padding: 6px 14px;
        font-size: 13px;
        font-weight: 500;
        outline: none;
    }}

    QPushButton[segment="true"]:hover {{
        color: {c["text_primary"]};
    }}

    QPushButton[segment="true"]:checked {{
        background-color: {c["bg_surface"]};
        color: {c["primary_hover"]};
        font-weight: 700;
        border: 1px solid {c["border"]};
    }}

    /* ===== 快捷筛选 Chip ===== */
    QPushButton[chip="true"] {{
        background-color: {c["bg_surface"]};
        color: {c["text_secondary"]};
        border: 1px solid {c["border_strong"]};
        border-radius: 15px;
        padding: 5px 13px;
        font-size: 12px;
        font-weight: 500;
        outline: none;
    }}

    QPushButton[chip="true"]:hover {{
        background-color: {c["bg_hover"]};
        border-color: {c["primary"]};
        color: {c["primary_hover"]};
    }}

    QPushButton[chip="true"]:checked {{
        background-color: {c["primary_soft"]};
        color: {c["primary_hover"]};
        border: 1px solid {c["primary"]};
        font-weight: 700;
    }}

    /* ===== 标题与指标排版 ===== */
    QLabel#PageTitle {{
        color: {c["text_primary"]};
        font-size: 23px;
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

    QLabel#MetricTitle {{
        color: {c["text_muted"]};
        font-size: 13px;
        font-weight: 600;
    }}

    QLabel#MetricValue {{
        color: {c["text_primary"]};
        font-size: 28px;
        font-weight: 700;
    }}

    QLabel#MetricUnit {{
        color: {c["text_muted"]};
        font-size: 13px;
        font-weight: 500;
    }}

    QLabel#MetricHint {{
        color: {c["text_muted"]};
        font-size: 12px;
    }}

    QLabel#FormError {{
        color: {c["danger_text"]};
        background-color: {c["danger_bg"]};
        border: 1px solid #FECACA;
        border-radius: 8px;
        padding: 8px 12px;
        font-size: 12px;
    }}

    /* ===== 状态徽章（精简克制） ===== */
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
    QLabel[badge="true"][tone="violet"] {{
        background-color: {c["violet_bg"]};
        color: {c["violet_text"]};
    }}
    QLabel[badge="true"][tone="neutral"] {{
        background-color: {c["bg_muted"]};
        color: {c["text_secondary"]};
    }}

    /* ===== 按钮体系 ===== */
    QPushButton {{
        outline: none;
    }}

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
        background-color: #9EDBD0;
        border-color: #9EDBD0;
        color: #FFFFFF;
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
    QPushButton[variant="secondary"]:disabled {{
        color: {c["text_placeholder"]};
        background-color: {c["bg_subtle"]};
        border-color: {c["border"]};
    }}

    QPushButton[variant="soft"] {{
        background-color: {c["primary_soft"]};
        color: {c["primary_hover"]};
        border: 1px solid transparent;
        border-radius: 8px;
        padding: 6px 12px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton[variant="soft"]:hover {{
        background-color: #D2F1E9;
    }}

    QPushButton[variant="ghost"] {{
        background-color: transparent;
        color: {c["text_secondary"]};
        border: none;
        border-radius: 7px;
        padding: 5px 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton[variant="ghost"]:hover {{
        background-color: {c["bg_muted"]};
        color: {c["text_primary"]};
    }}

    QPushButton[variant="link"] {{
        background-color: transparent;
        color: {c["primary_hover"]};
        border: none;
        padding: 2px 4px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton[variant="link"]:hover {{
        color: {c["primary_pressed"]};
        text-decoration: underline;
    }}

    QPushButton[variant="danger"] {{
        background-color: {c["danger_bg"]};
        color: {c["danger_text"]};
        border: 1px solid #FECACA;
        border-radius: 9px;
        padding: 7px 14px;
        font-size: 13px;
        font-weight: 600;
    }}
    QPushButton[variant="danger"]:hover {{
        background-color: #FEE2E2;
        border-color: {c["danger"]};
    }}

    QPushButton[variant="danger_ghost"] {{
        background-color: transparent;
        color: {c["danger_text"]};
        border: none;
        border-radius: 7px;
        padding: 5px 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton[variant="danger_ghost"]:hover {{
        background-color: {c["danger_bg"]};
    }}

    QPushButton[variant="primary"]:focus,
    QPushButton[variant="secondary"]:focus,
    QPushButton[variant="danger"]:focus {{
        border: 2px solid {c["primary_focus"]};
    }}

    /* ===== 输入控件（完整自定义子控件，彻底消除黑线与无箭头） ===== */
    QLineEdit, QTextEdit {{
        background-color: {c["bg_surface"]};
        color: {c["text_primary"]};
        border: 1px solid {c["border_strong"]};
        border-radius: 9px;
        padding: 7px 11px;
        min-height: 20px;
        selection-background-color: {c["primary_soft"]};
        selection-color: {c["text_primary"]};
    }}

    QSpinBox, QDoubleSpinBox {{
        background-color: {c["bg_surface"]};
        color: {c["text_primary"]};
        border: 1px solid {c["border_strong"]};
        border-radius: 9px;
        padding: 6px 26px 6px 10px;
        min-height: 22px;
        selection-background-color: {c["primary_soft"]};
        selection-color: {c["text_primary"]};
    }}

    QSpinBox::up-button, QDoubleSpinBox::up-button {{
        subcontrol-origin: border;
        subcontrol-position: top right;
        width: 24px;
        margin: 2px 2px 0px 0px;
        border-left: 1px solid {c["border"]};
        border-bottom: 1px solid {c["border"]};
        border-top-right-radius: 6px;
        background-color: {c["bg_subtle"]};
    }}
    QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover {{
        background-color: {c["bg_muted"]};
    }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
        image: url("{up_svg}");
        width: 10px;
        height: 10px;
    }}

    QSpinBox::down-button, QDoubleSpinBox::down-button {{
        subcontrol-origin: border;
        subcontrol-position: bottom right;
        width: 24px;
        margin: 0px 2px 2px 0px;
        border-left: 1px solid {c["border"]};
        border-bottom-right-radius: 6px;
        background-color: {c["bg_subtle"]};
    }}
    QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
        background-color: {c["bg_muted"]};
    }}
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
        image: url("{down_svg}");
        width: 10px;
        height: 10px;
    }}

    QComboBox, QDateEdit {{
        background-color: {c["bg_surface"]};
        color: {c["text_primary"]};
        border: 1px solid {c["border_strong"]};
        border-radius: 9px;
        padding: 6px 30px 6px 10px;
        min-height: 22px;
    }}

    QComboBox::drop-down, QDateEdit::drop-down {{
        subcontrol-origin: border;
        subcontrol-position: top right;
        width: 26px;
        margin: 2px 2px 2px 0px;
        border-left: 1px solid {c["border"]};
        border-top-right-radius: 6px;
        border-bottom-right-radius: 6px;
        background-color: {c["bg_subtle"]};
    }}
    QComboBox::drop-down:hover, QDateEdit::drop-down:hover {{
        background-color: {c["bg_muted"]};
    }}
    QComboBox::down-arrow {{
        image: url("{down_svg}");
        width: 11px;
        height: 11px;
    }}
    QDateEdit::down-arrow {{
        image: url("{cal_svg}");
        width: 13px;
        height: 13px;
    }}

    QComboBox QAbstractItemView {{
        background-color: {c["bg_surface"]};
        color: {c["text_primary"]};
        border: 1px solid {c["border_strong"]};
        border-radius: 8px;
        padding: 4px;
        outline: none;
        selection-background-color: {c["primary_soft"]};
        selection-color: {c["primary_hover"]};
    }}
    QComboBox QAbstractItemView::item {{
        min-height: 28px;
        padding: 4px 10px;
        border-radius: 6px;
        color: {c["text_primary"]};
    }}

    QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
    QDateEdit:focus, QComboBox:focus, QTextEdit:focus {{
        border: 2px solid {c["primary_focus"]};
    }}

    QLineEdit[error="true"], QSpinBox[error="true"],
    QDoubleSpinBox[error="true"], QDateEdit[error="true"], QComboBox[error="true"] {{
        border: 2px solid {c["danger"]};
        background-color: {c["danger_bg"]};
    }}

    /* 复选框（自定义清晰勾选框 + 深色文字） */
    QCheckBox {{
        color: {c["text_primary"]};
        spacing: 8px;
        font-size: 13px;
        background-color: transparent;
    }}
    QCheckBox::indicator {{
        width: 17px;
        height: 17px;
        border-radius: 5px;
        border: 1.5px solid {c["border_strong"]};
        background-color: {c["bg_surface"]};
    }}
    QCheckBox::indicator:hover {{
        border-color: {c["primary"]};
    }}
    QCheckBox::indicator:checked {{
        background-color: {c["primary"]};
        border-color: {c["primary"]};
        image: url("{check_svg}");
    }}

    /* 日历弹窗 */
    QCalendarWidget QWidget {{
        background-color: {c["bg_surface"]};
        color: {c["text_primary"]};
        alternate-background-color: {c["bg_subtle"]};
    }}
    QCalendarWidget QWidget#qt_calendar_navigationbar {{
        background-color: {c["primary_soft"]};
        padding: 4px;
    }}
    QCalendarWidget QToolButton {{
        color: {c["text_primary"]};
        background-color: transparent;
        font-weight: 600;
        border-radius: 6px;
        padding: 4px 8px;
    }}
    QCalendarWidget QToolButton:hover {{
        background-color: #D2F1E9;
    }}
    QCalendarWidget QAbstractItemView:enabled {{
        color: {c["text_primary"]};
        background-color: {c["bg_surface"]};
        selection-background-color: {c["primary"]};
        selection-color: #FFFFFF;
    }}

    /* ===== 进度条 ===== */
    QProgressBar {{
        background-color: {c["bg_muted"]};
        border: none;
        border-radius: 4px;
        text-align: center;
        color: transparent;
    }}
    QProgressBar::chunk {{
        background-color: {c["primary"]};
        border-radius: 4px;
    }}
    QProgressBar[tone="success"]::chunk {{
        background-color: {c["success"]};
    }}
    QProgressBar[tone="warning"]::chunk {{
        background-color: {c["warning"]};
    }}
    QProgressBar[tone="danger"]::chunk {{
        background-color: {c["danger"]};
    }}
    QProgressBar[tone="info"]::chunk {{
        background-color: {c["info"]};
    }}
    QProgressBar[tone="neutral"]::chunk {{
        background-color: {c["border_strong"]};
    }}

    /* ===== 现代表格（无竖线、显式深色文字、轻量底分隔） ===== */
    QTableWidget, QTableView {{
        background-color: {c["bg_surface"]};
        color: {c["text_primary"]};
        alternate-background-color: #FAFDFC;
        gridline-color: transparent;
        border: none;
        selection-background-color: {c["primary_soft"]};
        selection-color: {c["text_primary"]};
        outline: none;
    }}
    QTableWidget::item, QTableView::item {{
        color: {c["text_primary"]};
        border-bottom: 1px solid #EEF3F1;
        padding: 6px 10px;
    }}
    QTableWidget::item:selected, QTableView::item:selected {{
        background-color: {c["primary_soft"]};
        color: {c["text_primary"]};
    }}
    QHeaderView {{
        background-color: {c["bg_subtle"]};
        border: none;
    }}
    QHeaderView::section {{
        background-color: {c["bg_subtle"]};
        color: {c["text_muted"]};
        padding: 10px 10px;
        border: none;
        border-bottom: 1px solid {c["border"]};
        font-size: 12px;
        font-weight: 700;
    }}

    /* ===== Toast 轻提示 ===== */
    QFrame#ToastNotification {{
        background-color: #0F172A;
        border-radius: 12px;
    }}
    QLabel#ToastText {{
        color: #FFFFFF;
        font-size: 13px;
        font-weight: 500;
    }}

    /* ===== 滚动区域与轻量滚动条 ===== */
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
    """强制启用 Fusion 浅色风格、完整 QPalette、字体与全局 QSS。"""
    app.setStyle("Fusion")
    app.setPalette(build_light_palette())
    font = QFont(FONT_FAMILY, 10)
    app.setFont(font)
    app.setStyleSheet(build_stylesheet())
