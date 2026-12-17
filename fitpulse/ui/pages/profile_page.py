"""“我的”页面：个人资料、BMI 健康概览与目标设置预留位。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from fitpulse.models import (
    DUPLICATE_DAY,
    STORAGE_ERROR,
    WEIGHT_REQUIRED,
    FitPulseError,
    Goals,
    Profile,
    Weight,
)
from fitpulse.services.goals import GoalService
from fitpulse.services.profile_weight import ProfileWeightService

from ..theme import COLORS
from ..widgets import CardFrame, PageHeader, StatusBadge, make_button
from .base import BasePage

if TYPE_CHECKING:
    from fitpulse.storage import Database


def classify_bmi(bmi: float | None) -> tuple[str, str]:
    """按中国成人常用参考标准划分 BMI 区间，返回 (中文标签, 徽章色调)。"""
    if bmi is None:
        return ("待计算", "neutral")
    if bmi < 18.5:
        return ("偏瘦", "info")
    if bmi < 24.0:
        return ("正常", "success")
    if bmi < 28.0:
        return ("超重", "warning")
    return ("肥胖", "danger")


def _set_widget_error(widget: QWidget, has_error: bool) -> None:
    widget.setProperty("error", has_error)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class ProfilePage(BasePage):
    """个人资料、BMI 实时计算与健身目标管理页面。"""

    def __init__(
        self,
        db: Database | None = None,
        parent: QWidget | None = None,
        *,
        today_fn: Callable[[], date] = date.today,
    ) -> None:
        super().__init__(db=db, parent=parent)
        self._today_fn = today_fn
        self.service: ProfileWeightService | None = (
            ProfileWeightService(db, today_fn=today_fn) if db is not None else None
        )
        self.goal_service: GoalService | None = (
            GoalService(db, today_fn=today_fn) if db is not None else None
        )
        self._current_profile: Profile | None = None
        self._current_goals: Goals = Goals()
        self._has_any_weight = False
        self._latest_weight: Weight | None = None

        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        # 1. 页眉
        header = PageHeader(
            title="个人资料与目标",
            subtitle="管理年龄、身高、健身目标说明与实时 BMI，查看健康参考区间",
        )
        self.profile_status_badge = StatusBadge("待完善档案", "neutral")
        header.add_action(self.profile_status_badge)
        self.body_layout.addWidget(header)

        # 2. 顶部 BMI 与身体概览卡片
        self.bmi_card = CardFrame(padding=(22, 20, 22, 20), spacing=14)
        bmi_top = QHBoxLayout()
        bmi_top.setSpacing(24)

        # 左侧：BMI 数值主视觉
        bmi_left = QVBoxLayout()
        bmi_left.setSpacing(6)

        bmi_caption = QLabel("当前 BMI 身体质量指数")
        bmi_caption.setObjectName("MetricTitle")
        bmi_left.addWidget(bmi_caption)

        bmi_val_row = QHBoxLayout()
        bmi_val_row.setSpacing(12)
        self.bmi_value_label = QLabel("--")
        self.bmi_value_label.setStyleSheet(
            f"color: {COLORS['text_primary']}; font-size: 36px; font-weight: 700;"
        )
        self.bmi_badge = StatusBadge("待计算", "neutral")
        bmi_val_row.addWidget(self.bmi_value_label)
        bmi_val_row.addWidget(self.bmi_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        bmi_val_row.addStretch(1)
        bmi_left.addLayout(bmi_val_row)

        bmi_ref = QLabel("中国成人参考：偏瘦 <18.5 · 正常 18.5–23.9 · 超重 24.0–27.9 · 肥胖 ≥28.0")
        bmi_ref.setObjectName("MetricHint")
        bmi_ref.setWordWrap(True)
        bmi_left.addWidget(bmi_ref)

        bmi_top.addLayout(bmi_left, 3)

        # 竖向分隔线
        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.VLine)
        divider.setStyleSheet(f"color: {COLORS['border']}; background-color: {COLORS['border']};")
        divider.setFixedWidth(1)
        bmi_top.addWidget(divider)

        # 右侧：当前身体摘要
        summary_col = QVBoxLayout()
        summary_col.setSpacing(10)

        self.summary_weight_label = QLabel("当前体重：尚未记录")
        self.summary_weight_label.setStyleSheet(
            f"color: {COLORS['text_primary']}; font-size: 14px; font-weight: 600;"
        )
        self.summary_height_label = QLabel("当前身高：未填写")
        self.summary_height_label.setStyleSheet(
            f"color: {COLORS['text_secondary']}; font-size: 13px;"
        )
        self.summary_meta_label = QLabel("个人档案：尚未建立")
        self.summary_meta_label.setStyleSheet(
            f"color: {COLORS['text_secondary']}; font-size: 13px;"
        )
        self.summary_meta_label.setWordWrap(True)

        summary_col.addWidget(self.summary_weight_label)
        summary_col.addWidget(self.summary_height_label)
        summary_col.addWidget(self.summary_meta_label)
        summary_col.addStretch(1)
        bmi_top.addLayout(summary_col, 2)

        self.bmi_card.content_layout.addLayout(bmi_top)

        # 首次引导或无体重提示条
        self.onboarding_banner = QLabel("")
        self.onboarding_banner.setWordWrap(True)
        self.onboarding_banner.setStyleSheet(
            f"color: {COLORS['primary_hover']}; background-color: {COLORS['primary_soft']}; "
            "border-radius: 9px; padding: 10px 14px; font-size: 12px;"
        )
        self.onboarding_banner.setVisible(False)
        self.bmi_card.content_layout.addWidget(self.onboarding_banner)

        self.body_layout.addWidget(self.bmi_card)

        # 3. 个人基本信息表单卡片
        self.form_card = CardFrame(padding=(22, 20, 22, 20), spacing=14)
        form_title = QLabel("个人基本信息")
        form_title.setObjectName("SectionTitle")
        form_sub = QLabel("修改身高后将立即基于最新体重重新计算 BMI，不会改动历史体重条数。")
        form_sub.setObjectName("PageSubtitle")
        form_sub.setWordWrap(True)
        self.form_card.content_layout.addWidget(form_title)
        self.form_card.content_layout.addWidget(form_sub)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(14)

        # 年龄
        age_row = QHBoxLayout()
        age_row.setSpacing(8)
        self.age_spin = QSpinBox()
        self.age_spin.setRange(0, 150)
        self.age_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.age_spin.setFixedWidth(160)
        self.age_spin.setValue(22)
        age_unit = QLabel("岁")
        age_unit.setObjectName("MetricUnit")
        age_row.addWidget(self.age_spin)
        age_row.addWidget(age_unit)
        age_row.addStretch(1)
        form.addRow("年龄：", age_row)

        # 身高
        height_row = QHBoxLayout()
        height_row.setSpacing(8)
        self.height_spin = QDoubleSpinBox()
        self.height_spin.setRange(0.0, 260.0)
        self.height_spin.setDecimals(1)
        self.height_spin.setSingleStep(0.5)
        self.height_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.height_spin.setFixedWidth(160)
        self.height_spin.setValue(175.0)
        height_unit = QLabel("cm")
        height_unit.setObjectName("MetricUnit")
        height_row.addWidget(self.height_spin)
        height_row.addWidget(height_unit)
        height_row.addStretch(1)
        form.addRow("身高：", height_row)

        # 健身目标说明
        self.goal_edit = QLineEdit()
        self.goal_edit.setPlaceholderText("例如：规律运动、三个月减脂 3 kg、每周跑步 3 次")
        self.goal_edit.setMaxLength(120)
        form.addRow("健身目标说明：", self.goal_edit)

        # 今日体重区域（首次无体重时必填展开；已有体重时默认折叠）
        weight_box = QVBoxLayout()
        weight_box.setSpacing(8)

        self.chk_record_today_weight = QCheckBox("同步录入今日体重（选填）")
        self.chk_record_today_weight.toggled.connect(self._on_today_weight_toggle)
        weight_box.addWidget(self.chk_record_today_weight)

        self.today_weight_row_widget = QWidget()
        today_weight_row = QHBoxLayout(self.today_weight_row_widget)
        today_weight_row.setContentsMargins(0, 0, 0, 0)
        today_weight_row.setSpacing(8)
        self.today_kg_spin = QDoubleSpinBox()
        self.today_kg_spin.setRange(0.0, 500.0)
        self.today_kg_spin.setDecimals(1)
        self.today_kg_spin.setSingleStep(0.1)
        self.today_kg_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.today_kg_spin.setFixedWidth(160)
        self.today_kg_spin.setValue(65.0)
        today_kg_unit = QLabel("kg")
        today_kg_unit.setObjectName("MetricUnit")
        self.today_kg_hint = QLabel("修改资料无需重复填体重，可在体重页记录")
        self.today_kg_hint.setObjectName("MetricHint")
        self.today_kg_hint.setWordWrap(True)
        today_weight_row.addWidget(self.today_kg_spin)
        today_weight_row.addWidget(today_kg_unit)
        today_weight_row.addWidget(self.today_kg_hint, 1)
        weight_box.addWidget(self.today_weight_row_widget)

        self.today_weight_collapsed_hint = QLabel(
            "修改资料无需重复填体重，日常称重可前往“体重”页记录。"
        )
        self.today_weight_collapsed_hint.setObjectName("MetricHint")
        self.today_weight_collapsed_hint.setWordWrap(True)
        weight_box.addWidget(self.today_weight_collapsed_hint)

        form.addRow("今日体重：", weight_box)
        self.form_card.content_layout.addLayout(form)

        # 表单反馈消息区（错误或成功）
        self.form_feedback_label = QLabel("")
        self.form_feedback_label.setWordWrap(True)
        self.form_feedback_label.setVisible(False)
        self.form_card.content_layout.addWidget(self.form_feedback_label)

        # 底部操作按钮
        actions_row = QHBoxLayout()
        actions_row.setSpacing(10)
        self.btn_save = make_button("保存个人资料", "primary")
        self.btn_reset_form = make_button("还原已保存数据", "secondary")
        actions_row.addWidget(self.btn_save)
        actions_row.addWidget(self.btn_reset_form)
        actions_row.addStretch(1)
        self.form_card.content_layout.addLayout(actions_row)

        self.body_layout.addWidget(self.form_card)

        # 4. 下方健身目标设置区（feature/goals）
        self.goals_slot_layout = QVBoxLayout()
        self.goals_slot_layout.setContentsMargins(0, 0, 0, 0)
        self.goals_slot_layout.setSpacing(12)

        self.goals_card = CardFrame(padding=(22, 20, 22, 20), spacing=14)
        goals_header = QHBoxLayout()
        goals_header.setSpacing(12)
        goals_title_col = QVBoxLayout()
        goals_title_col.setSpacing(2)
        goals_title = QLabel("健身目标设置")
        goals_title.setObjectName("SectionTitle")
        goals_desc = QLabel(
            "勾选需要追踪的目标项，取消勾选并保存即清除对应目标；"
            "仅修改每周次数或每日热量时，体重起始基准将保持不变。"
        )
        goals_desc.setObjectName("PageSubtitle")
        goals_desc.setWordWrap(True)
        goals_title_col.addWidget(goals_title)
        goals_title_col.addWidget(goals_desc)

        self.goals_status_badge = StatusBadge("未设置", "neutral")
        goals_header.addLayout(goals_title_col, 1)
        goals_header.addWidget(self.goals_status_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        self.goals_card.content_layout.addLayout(goals_header)

        # 当前目标摘要条
        self.goals_summary_label = QLabel("当前尚未启用任何健身目标。")
        self.goals_summary_label.setWordWrap(True)
        self.goals_summary_label.setStyleSheet(
            f"color: {COLORS['text_secondary']}; background-color: {COLORS['bg_subtle']}; "
            f"border: 1px solid {COLORS['border']}; border-radius: 9px; "
            "padding: 9px 12px; font-size: 12px;"
        )
        self.goals_card.content_layout.addWidget(self.goals_summary_label)

        goals_form = QFormLayout()
        goals_form.setLabelAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        goals_form.setHorizontalSpacing(16)
        goals_form.setVerticalSpacing(14)

        # 目标体重
        weight_goal_col = QVBoxLayout()
        weight_goal_col.setSpacing(6)
        weight_goal_row = QHBoxLayout()
        weight_goal_row.setSpacing(10)
        self.chk_goal_weight = QCheckBox("启用")
        self.goal_weight_spin = QDoubleSpinBox()
        self.goal_weight_spin.setRange(0.0, 500.0)
        self.goal_weight_spin.setDecimals(1)
        self.goal_weight_spin.setSingleStep(0.1)
        self.goal_weight_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.goal_weight_spin.setFixedWidth(160)
        self.goal_weight_spin.setValue(65.0)
        self.goal_weight_spin.setEnabled(False)
        goal_weight_unit = QLabel("kg")
        goal_weight_unit.setObjectName("MetricUnit")
        weight_goal_row.addWidget(self.chk_goal_weight)
        weight_goal_row.addWidget(self.goal_weight_spin)
        weight_goal_row.addWidget(goal_weight_unit)
        weight_goal_row.addStretch(1)
        weight_goal_col.addLayout(weight_goal_row)

        self.goal_baseline_hint = QLabel("起始基准：尚未设置")
        self.goal_baseline_hint.setObjectName("MetricHint")
        self.goal_baseline_hint.setWordWrap(True)
        weight_goal_col.addWidget(self.goal_baseline_hint)
        goals_form.addRow("目标体重：", weight_goal_col)

        # 每周运动次数目标
        weekly_goal_row = QHBoxLayout()
        weekly_goal_row.setSpacing(10)
        self.chk_goal_weekly = QCheckBox("启用")
        self.goal_weekly_spin = QSpinBox()
        self.goal_weekly_spin.setRange(0, 70)
        self.goal_weekly_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.goal_weekly_spin.setFixedWidth(160)
        self.goal_weekly_spin.setValue(4)
        self.goal_weekly_spin.setEnabled(False)
        goal_weekly_unit = QLabel("次/周")
        goal_weekly_unit.setObjectName("MetricUnit")
        weekly_hint = QLabel("按本周一至今日运动记录条数计算")
        weekly_hint.setObjectName("MetricHint")
        weekly_hint.setWordWrap(True)
        weekly_goal_row.addWidget(self.chk_goal_weekly)
        weekly_goal_row.addWidget(self.goal_weekly_spin)
        weekly_goal_row.addWidget(goal_weekly_unit)
        weekly_goal_row.addWidget(weekly_hint, 1)
        goals_form.addRow("每周运动次数：", weekly_goal_row)

        # 每日热量摄入目标
        kcal_goal_row = QHBoxLayout()
        kcal_goal_row.setSpacing(10)
        self.chk_goal_kcal = QCheckBox("启用")
        self.goal_kcal_spin = QSpinBox()
        self.goal_kcal_spin.setRange(0, 20000)
        self.goal_kcal_spin.setSingleStep(50)
        self.goal_kcal_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.goal_kcal_spin.setFixedWidth(160)
        self.goal_kcal_spin.setValue(2000)
        self.goal_kcal_spin.setEnabled(False)
        goal_kcal_unit = QLabel("kcal/天")
        goal_kcal_unit.setObjectName("MetricUnit")
        kcal_hint = QLabel("与当日饮食总热量对比，超出将在首页标红提醒")
        kcal_hint.setObjectName("MetricHint")
        kcal_hint.setWordWrap(True)
        kcal_goal_row.addWidget(self.chk_goal_kcal)
        kcal_goal_row.addWidget(self.goal_kcal_spin)
        kcal_goal_row.addWidget(goal_kcal_unit)
        kcal_goal_row.addWidget(kcal_hint, 1)
        goals_form.addRow("每日热量目标：", kcal_goal_row)

        self.goals_card.content_layout.addLayout(goals_form)

        # 目标表单反馈消息区
        self.goals_feedback_label = QLabel("")
        self.goals_feedback_label.setWordWrap(True)
        self.goals_feedback_label.setVisible(False)
        self.goals_card.content_layout.addWidget(self.goals_feedback_label)

        # 底部操作按钮
        goals_actions_row = QHBoxLayout()
        goals_actions_row.setSpacing(10)
        self.btn_save_goals = make_button("保存目标", "primary")
        self.btn_reset_goals = make_button("重置为已保存值", "secondary")
        self.btn_go_record_weight = make_button("去上方录入今日体重", "secondary")
        self.btn_go_record_weight.setVisible(False)
        goals_actions_row.addWidget(self.btn_save_goals)
        goals_actions_row.addWidget(self.btn_reset_goals)
        goals_actions_row.addWidget(self.btn_go_record_weight)
        goals_actions_row.addStretch(1)
        self.goals_card.content_layout.addLayout(goals_actions_row)

        self.goals_slot_layout.addWidget(self.goals_card)
        self.body_layout.addLayout(self.goals_slot_layout)
        self.body_layout.addStretch(1)

        # 信号绑定与 Tab 顺序
        self.btn_save.clicked.connect(self._on_save_profile)
        self.btn_reset_form.clicked.connect(self.refresh_data)
        self.age_spin.valueChanged.connect(lambda *_: self._clear_field_errors())
        self.height_spin.valueChanged.connect(lambda *_: self._clear_field_errors())
        self.goal_edit.textChanged.connect(lambda *_: self._clear_field_errors())
        self.today_kg_spin.valueChanged.connect(lambda *_: self._clear_field_errors())

        self.setTabOrder(self.age_spin, self.height_spin)
        self.setTabOrder(self.height_spin, self.goal_edit)
        self.setTabOrder(self.goal_edit, self.chk_record_today_weight)
        self.setTabOrder(self.chk_record_today_weight, self.today_kg_spin)
        self.setTabOrder(self.today_kg_spin, self.btn_save)
        self.setTabOrder(self.btn_save, self.btn_reset_form)
        self.setTabOrder(self.btn_reset_form, self.chk_goal_weight)
        self.setTabOrder(self.chk_goal_weight, self.goal_weight_spin)
        self.setTabOrder(self.goal_weight_spin, self.chk_goal_weekly)
        self.setTabOrder(self.chk_goal_weekly, self.goal_weekly_spin)
        self.setTabOrder(self.goal_weekly_spin, self.chk_goal_kcal)
        self.setTabOrder(self.chk_goal_kcal, self.goal_kcal_spin)
        self.setTabOrder(self.goal_kcal_spin, self.btn_save_goals)
        self.setTabOrder(self.btn_save_goals, self.btn_reset_goals)

        # 目标设置信号绑定
        self.chk_goal_weight.toggled.connect(self._on_goal_weight_toggle)
        self.chk_goal_weekly.toggled.connect(self._on_goal_weekly_toggle)
        self.chk_goal_kcal.toggled.connect(self._on_goal_kcal_toggle)
        self.goal_weight_spin.valueChanged.connect(lambda *_: self._clear_goal_errors())
        self.goal_weekly_spin.valueChanged.connect(lambda *_: self._clear_goal_errors())
        self.goal_kcal_spin.valueChanged.connect(lambda *_: self._clear_goal_errors())
        self.btn_save_goals.clicked.connect(self._on_save_goals)
        self.btn_reset_goals.clicked.connect(self._on_reset_goals)
        self.btn_go_record_weight.clicked.connect(self._jump_to_record_today_weight)

    def _is_initial_weight_required(self) -> bool:
        return self._current_profile is None and not self._has_any_weight

    def _configure_today_weight_section(self) -> None:
        required = self._is_initial_weight_required()
        if required:
            self.chk_record_today_weight.setVisible(False)
            self.chk_record_today_weight.setChecked(True)
            self.today_weight_row_widget.setVisible(True)
            self.today_weight_collapsed_hint.setVisible(False)
            self.today_kg_hint.setText("首次建档且尚无体重记录，将同步写入今日体重")
        else:
            self.chk_record_today_weight.setVisible(True)
            self.chk_record_today_weight.setChecked(False)
            self.today_weight_row_widget.setVisible(False)
            self.today_weight_collapsed_hint.setVisible(True)
            self.today_kg_hint.setText(
                f"勾选后将写入今日（{self._today_fn().isoformat()}）体重；若已有记录会先确认覆盖"
            )
            if self._latest_weight is not None:
                self.today_kg_spin.setValue(self._latest_weight.kg)

    def _on_today_weight_toggle(self, checked: bool) -> None:
        if self._is_initial_weight_required():
            self.today_weight_row_widget.setVisible(True)
            self.today_weight_collapsed_hint.setVisible(False)
            return
        self.today_weight_row_widget.setVisible(checked)
        self.today_weight_collapsed_hint.setVisible(not checked)
        self._clear_field_errors()

    def _clear_field_errors(self) -> None:
        for widget in (self.age_spin, self.height_spin, self.goal_edit, self.today_kg_spin):
            _set_widget_error(widget, False)

    def _show_feedback(self, message: str, *, tone: str = "danger") -> None:
        if not message:
            self.form_feedback_label.setVisible(False)
            self.form_feedback_label.setText("")
            return
        if tone == "success":
            fg, bg = COLORS["success_text"], COLORS["success_bg"]
        elif tone == "warning":
            fg, bg = COLORS["warning_text"], COLORS["warning_bg"]
        else:
            fg, bg = COLORS["danger_text"], COLORS["danger_bg"]
        self.form_feedback_label.setStyleSheet(
            f"color: {fg}; background-color: {bg}; "
            "border-radius: 8px; padding: 8px 12px; font-size: 12px;"
        )
        self.form_feedback_label.setText(message)
        self.form_feedback_label.setVisible(True)

    def _focus_error_field(self, field: str | None) -> None:
        self._clear_field_errors()
        mapping: dict[str, QWidget] = {
            "age": self.age_spin,
            "height_cm": self.height_spin,
            "goal_text": self.goal_edit,
            "today_kg": self.today_kg_spin,
        }
        if field == "today_kg" and not self.today_weight_row_widget.isVisible():
            self.chk_record_today_weight.setChecked(True)
            self.today_weight_row_widget.setVisible(True)
            self.today_weight_collapsed_hint.setVisible(False)

        target = mapping.get(field or "")
        if target is not None:
            _set_widget_error(target, True)
            target.setFocus()
            if isinstance(target, QLineEdit):
                target.selectAll()

    def _render_overview(self, profile: Profile | None, latest_weight: Weight | None) -> None:
        if profile is None:
            self.profile_status_badge.setText("首次待完善")
            self.profile_status_badge.set_tone("warning")
            self.bmi_value_label.setText("--")
            self.bmi_badge.setText("待建档")
            self.bmi_badge.set_tone("neutral")

            if latest_weight is not None:
                self.summary_weight_label.setText(
                    f"当前体重：{latest_weight.kg:.1f} kg（{latest_weight.day.isoformat()}）"
                )
                self.onboarding_banner.setText(
                    "检测到您已有体重记录，完善下方的年龄、身高和健身目标后即可自动计算 BMI。"
                )
            else:
                self.summary_weight_label.setText("当前体重：尚未记录")
                self.onboarding_banner.setText(
                    "欢迎使用 FitPulse！请先在下方填写年龄、身高、健身目标及今日体重完成个人建档。"
                )
            self.summary_height_label.setText("当前身高：尚未设置")
            self.summary_meta_label.setText("个人档案：尚未建立")
            self.onboarding_banner.setVisible(True)
            return

        self.profile_status_badge.setText("档案已完善")
        self.profile_status_badge.set_tone("success")

        if profile.bmi is not None and profile.latest is not None:
            bmi_label, bmi_tone = classify_bmi(profile.bmi)
            self.bmi_value_label.setText(f"{profile.bmi:.1f}")
            self.bmi_badge.setText(bmi_label)
            self.bmi_badge.set_tone(bmi_tone)
            self.summary_weight_label.setText(
                f"当前体重：{profile.latest.kg:.1f} kg（{profile.latest.day.isoformat()}）"
            )
            self.onboarding_banner.setVisible(False)
        else:
            self.bmi_value_label.setText("--")
            self.bmi_badge.setText("待录体重")
            self.bmi_badge.set_tone("warning")
            self.summary_weight_label.setText("当前体重：暂无有效记录")
            self.onboarding_banner.setText(
                "当前尚无体重记录，BMI 暂无法计算。您可在“体重”页录入测量数据，或在下方勾选录入今日体重。"
            )
            self.onboarding_banner.setVisible(True)

        self.summary_height_label.setText(f"当前身高：{profile.height_cm:.1f} cm")
        self.summary_meta_label.setText(
            f"年龄与目标：{profile.age} 岁 · {profile.goal_text}"
        )

    def _populate_form(self, profile: Profile | None) -> None:
        if profile is not None:
            self.age_spin.setValue(profile.age)
            self.height_spin.setValue(profile.height_cm)
            self.goal_edit.setText(profile.goal_text)
        self._configure_today_weight_section()

    def refresh_data(self) -> None:
        """从服务层读取最新个人档案与体重状态并刷新页面。"""
        self._clear_field_errors()
        self._show_feedback("")

        if self.service is None:
            self.btn_save.setEnabled(False)
            self.btn_reset_form.setEnabled(False)
            self._current_profile = None
            self._has_any_weight = False
            self._latest_weight = None
            self._render_overview(None, None)
            self._configure_today_weight_section()
            self._refresh_goals()
            return

        self.btn_save.setEnabled(True)
        self.btn_reset_form.setEnabled(True)

        try:
            profile = self.service.get_profile()
            latest_page = self.service.list_weights(page=1, size=1)
        except FitPulseError as exc:
            self._show_feedback(exc.message, tone="danger")
            return

        self._current_profile = profile
        self._has_any_weight = latest_page.total > 0
        self._latest_weight = latest_page.items[0] if latest_page.items else None

        self._render_overview(profile, self._latest_weight)
        self._populate_form(profile)
        self._refresh_goals()

    def _on_save_profile(self) -> None:
        if self.service is None:
            return
        self._clear_field_errors()
        self._show_feedback("")

        age = int(self.age_spin.value())
        height_cm = float(self.height_spin.value())
        goal_text = self.goal_edit.text()

        include_today_weight = (
            self._is_initial_weight_required() or self.chk_record_today_weight.isChecked()
        )
        today_kg = float(self.today_kg_spin.value()) if include_today_weight else None

        self.btn_save.setEnabled(False)
        try:
            saved = self.service.save_profile(
                age=age,
                height_cm=height_cm,
                goal_text=goal_text,
                today_kg=today_kg,
                replace_today_weight=False,
            )
            self._on_save_success(saved)
        except FitPulseError as exc:
            if exc.code == DUPLICATE_DAY:
                box = QMessageBox(self)
                box.setIcon(QMessageBox.Icon.Question)
                box.setWindowTitle("确认覆盖今日体重")
                box.setText(exc.message)
                box.setInformativeText(
                    "选择“取消”将保留原有体重与档案；选择“覆盖并保存”将同步更新档案和今日体重。"
                )
                btn_confirm = box.addButton("覆盖并保存", QMessageBox.ButtonRole.AcceptRole)
                box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
                box.exec()
                if box.clickedButton() is btn_confirm:
                    try:
                        saved = self.service.save_profile(
                            age=age,
                            height_cm=height_cm,
                            goal_text=goal_text,
                            today_kg=today_kg,
                            replace_today_weight=True,
                        )
                        self._on_save_success(saved)
                        return
                    except FitPulseError as retry_exc:
                        self._focus_error_field(retry_exc.field)
                        self._show_feedback(retry_exc.message, tone="danger")
                        return
                return

            if exc.code == WEIGHT_REQUIRED:
                self._focus_error_field("today_kg")
                self._show_feedback(exc.message, tone="warning")
            elif exc.code == STORAGE_ERROR:
                self._show_feedback(
                    f"{exc.message}（已保留当前表单内容，请检查存储位置后重试）",
                    tone="danger",
                )
            else:
                self._focus_error_field(exc.field)
                self._show_feedback(exc.message, tone="danger")
        finally:
            self.btn_save.setEnabled(True)

    def _on_save_success(self, saved: Profile) -> None:
        self._current_profile = saved
        self._has_any_weight = saved.latest is not None
        self._latest_weight = saved.latest
        self._render_overview(saved, saved.latest)
        self._populate_form(saved)

        if saved.bmi is not None:
            bmi_label, _tone = classify_bmi(saved.bmi)
            self._show_feedback(
                f"个人资料已保存！当前 BMI 为 {saved.bmi:.1f}（{bmi_label}）。",
                tone="success",
            )
        else:
            self._show_feedback("个人资料已保存！", tone="success")
        self._update_goal_baseline_hint()
        self.btn_go_record_weight.setVisible(False)
        self.data_changed.emit()

    # ---------- 健身目标设置区（feature/goals） ----------

    def _on_goal_weight_toggle(self, checked: bool) -> None:
        self.goal_weight_spin.setEnabled(checked)
        if not checked:
            _set_widget_error(self.goal_weight_spin, False)
            self.btn_go_record_weight.setVisible(False)
        self._update_goal_baseline_hint()

    def _on_goal_weekly_toggle(self, checked: bool) -> None:
        self.goal_weekly_spin.setEnabled(checked)
        if not checked:
            _set_widget_error(self.goal_weekly_spin, False)

    def _on_goal_kcal_toggle(self, checked: bool) -> None:
        self.goal_kcal_spin.setEnabled(checked)
        if not checked:
            _set_widget_error(self.goal_kcal_spin, False)

    def _clear_goal_errors(self) -> None:
        for widget in (self.goal_weight_spin, self.goal_weekly_spin, self.goal_kcal_spin):
            _set_widget_error(widget, False)

    def _show_goals_feedback(
        self,
        message: str,
        *,
        tone: str = "danger",
        show_record_weight_btn: bool = False,
    ) -> None:
        self.btn_go_record_weight.setVisible(show_record_weight_btn)
        if not message:
            self.goals_feedback_label.setVisible(False)
            self.goals_feedback_label.setText("")
            return
        if tone == "success":
            fg, bg = COLORS["success_text"], COLORS["success_bg"]
        elif tone == "warning":
            fg, bg = COLORS["warning_text"], COLORS["warning_bg"]
        else:
            fg, bg = COLORS["danger_text"], COLORS["danger_bg"]
        self.goals_feedback_label.setStyleSheet(
            f"color: {fg}; background-color: {bg}; "
            "border-radius: 8px; padding: 8px 12px; font-size: 12px;"
        )
        self.goals_feedback_label.setText(message)
        self.goals_feedback_label.setVisible(True)

    def _focus_goal_error_field(self, field: str | None) -> None:
        self._clear_goal_errors()
        mapping: dict[str, tuple[QCheckBox, QWidget]] = {
            "target_kg": (self.chk_goal_weight, self.goal_weight_spin),
            "weekly_sessions": (self.chk_goal_weekly, self.goal_weekly_spin),
            "daily_kcal": (self.chk_goal_kcal, self.goal_kcal_spin),
        }
        entry = mapping.get(field or "")
        if entry is not None:
            chk, widget = entry
            if not chk.isChecked():
                chk.setChecked(True)
            _set_widget_error(widget, True)
            widget.setFocus()
            self.ensureWidgetVisible(widget)

    def _update_goal_baseline_hint(self) -> None:
        goals = self._current_goals
        if goals.target_kg is not None and goals.baseline_kg is not None:
            self.goal_baseline_hint.setText(
                f"起始基准：{goals.baseline_kg:.1f} kg"
                "（保持目标体重不变时基准保留；更换目标体重时将以最新体重重新记录）"
            )
            return
        if self._latest_weight is not None:
            self.goal_baseline_hint.setText(
                f"起始基准：尚未设置（启用并保存后将以当前最新体重 "
                f"{self._latest_weight.kg:.1f} kg 作为基准）"
            )
            return
        self.goal_baseline_hint.setText(
            "起始基准：尚未设置（设置目标体重前需先记录一次体重）"
        )

    def _render_goals_summary(self, goals: Goals) -> None:
        parts: list[str] = []
        if goals.target_kg is not None:
            base = (
                f"，起始基准 {goals.baseline_kg:.1f} kg"
                if goals.baseline_kg is not None
                else ""
            )
            parts.append(f"目标体重 {goals.target_kg:.1f} kg{base}")
        if goals.weekly_sessions is not None:
            parts.append(f"每周运动 {goals.weekly_sessions} 次")
        if goals.daily_kcal is not None:
            parts.append(f"每日热量 {goals.daily_kcal} kcal")

        count = len(parts)
        if count == 0:
            self.goals_status_badge.setText("未设置")
            self.goals_status_badge.set_tone("neutral")
            self.goals_summary_label.setText(
                "当前尚未启用任何健身目标，勾选下方项目并保存即可在首页追踪进度。"
            )
        else:
            self.goals_status_badge.setText(f"已启用 {count}/3 项")
            self.goals_status_badge.set_tone("success")
            self.goals_summary_label.setText("当前生效目标：" + " · ".join(parts))

    def _populate_goals_form(self, goals: Goals) -> None:
        has_weight = goals.target_kg is not None
        self.chk_goal_weight.setChecked(has_weight)
        self.goal_weight_spin.setEnabled(has_weight)
        if has_weight and goals.target_kg is not None:
            self.goal_weight_spin.setValue(goals.target_kg)
        elif self._latest_weight is not None:
            self.goal_weight_spin.setValue(self._latest_weight.kg)

        has_weekly = goals.weekly_sessions is not None
        self.chk_goal_weekly.setChecked(has_weekly)
        self.goal_weekly_spin.setEnabled(has_weekly)
        if has_weekly and goals.weekly_sessions is not None:
            self.goal_weekly_spin.setValue(goals.weekly_sessions)

        has_kcal = goals.daily_kcal is not None
        self.chk_goal_kcal.setChecked(has_kcal)
        self.goal_kcal_spin.setEnabled(has_kcal)
        if has_kcal and goals.daily_kcal is not None:
            self.goal_kcal_spin.setValue(goals.daily_kcal)

        self._render_goals_summary(goals)
        self._update_goal_baseline_hint()

    def _refresh_goals(self) -> None:
        self._clear_goal_errors()
        self._show_goals_feedback("")
        if self.goal_service is None:
            self._current_goals = Goals()
            self.btn_save_goals.setEnabled(False)
            self.btn_reset_goals.setEnabled(False)
            self._populate_goals_form(self._current_goals)
            return

        self.btn_save_goals.setEnabled(True)
        self.btn_reset_goals.setEnabled(True)
        try:
            goals = self.goal_service.get_goals()
        except FitPulseError as exc:
            self._show_goals_feedback(exc.message, tone="danger")
            return

        self._current_goals = goals
        self._populate_goals_form(goals)

    def _on_reset_goals(self) -> None:
        self._clear_goal_errors()
        self._show_goals_feedback("")
        self._populate_goals_form(self._current_goals)

    def _jump_to_record_today_weight(self) -> None:
        if not self.chk_record_today_weight.isChecked():
            self.chk_record_today_weight.setChecked(True)
        self.today_weight_row_widget.setVisible(True)
        self.today_weight_collapsed_hint.setVisible(False)
        self.today_kg_spin.setFocus()
        self.ensureWidgetVisible(self.today_kg_spin)

    def _on_save_goals(self) -> None:
        if self.goal_service is None:
            return
        self._clear_goal_errors()
        self._show_goals_feedback("")

        target_kg = (
            float(self.goal_weight_spin.value())
            if self.chk_goal_weight.isChecked()
            else None
        )
        weekly_sessions = (
            int(self.goal_weekly_spin.value())
            if self.chk_goal_weekly.isChecked()
            else None
        )
        daily_kcal = (
            int(self.goal_kcal_spin.value())
            if self.chk_goal_kcal.isChecked()
            else None
        )

        old_target = self._current_goals.target_kg
        self.btn_save_goals.setEnabled(False)
        try:
            saved = self.goal_service.save_goals(
                target_kg=target_kg,
                weekly_sessions=weekly_sessions,
                daily_kcal=daily_kcal,
            )
        except FitPulseError as exc:
            if exc.code == WEIGHT_REQUIRED:
                self._focus_goal_error_field("target_kg")
                self._show_goals_feedback(
                    f"{exc.message}。您可前往左侧“体重”页录入，"
                    "或点击下方按钮在上方直接录入今日体重。",
                    tone="warning",
                    show_record_weight_btn=True,
                )
            elif exc.code == STORAGE_ERROR:
                self._show_goals_feedback(
                    f"{exc.message}（已保留当前表单内容，请检查存储位置后重试）",
                    tone="danger",
                )
            else:
                self._focus_goal_error_field(exc.field)
                self._show_goals_feedback(exc.message, tone="danger")
            return
        finally:
            self.btn_save_goals.setEnabled(True)

        self._current_goals = saved
        self._populate_goals_form(saved)

        if saved.target_kg is not None and saved.baseline_kg is not None:
            if old_target is not None and old_target == saved.target_kg:
                msg = (
                    f"健身目标已保存！体重起始基准保持为 {saved.baseline_kg:.1f} kg。"
                )
            else:
                msg = (
                    f"健身目标已保存！已记录体重起始基准 {saved.baseline_kg:.1f} kg。"
                )
        else:
            msg = "健身目标已保存！首页进度看板已同步更新。"
        self._show_goals_feedback(msg, tone="success")
        self.data_changed.emit()
