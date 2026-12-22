"""“我的”页面：BMI 概览、个人资料与健身目标管理。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QSizePolicy,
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
from ..widgets import BmiScaleBar, CardFrame, PageHeader, StatusBadge, make_button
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


def _field_label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(
        f"color: {COLORS['text_secondary']}; font-size: 13px; font-weight: 600;"
    )
    return lbl


def _format_height(cm: float) -> str:
    return f"{int(round(cm))} cm" if abs(cm - round(cm)) < 0.05 else f"{cm:.1f} cm"


class ProfilePage(BasePage):
    """个人资料、BMI 概览与健身目标管理页面。"""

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
        self._current_goals = Goals()
        self._has_any_weight = False
        self._latest_weight: Weight | None = None
        self._populating = False
        self._profile_snapshot: tuple[object, ...] = ()
        self._goals_snapshot: tuple[object, ...] = ()

        self._build_ui()
        self.refresh_data()
        self._dirty = False

    def set_database(self, db: Database | None) -> None:
        super().set_database(db)
        self.service = (
            ProfileWeightService(db, today_fn=self._today_fn) if db is not None else None
        )
        self.goal_service = (
            GoalService(db, today_fn=self._today_fn) if db is not None else None
        )
        self._current_profile = None
        self._current_goals = Goals()
        self._has_any_weight = False
        self._latest_weight = None

    def _build_ui(self) -> None:
        # 居中限宽容器，避免超宽屏输入框过长
        wrapper = QWidget()
        wrapper.setMaximumWidth(980)
        wrapper.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        wrap_layout = QVBoxLayout(wrapper)
        wrap_layout.setContentsMargins(0, 0, 0, 0)
        wrap_layout.setSpacing(16)

        # 1. 页眉
        header = PageHeader(title="我的", subtitle="管理个人身体档案与健康目标")
        wrap_layout.addWidget(header)

        # 2. 上方通栏 BMI 概览卡片
        self.bmi_card = CardFrame(padding=(22, 18, 22, 18), spacing=12)
        bmi_row = QHBoxLayout()
        bmi_row.setSpacing(28)

        bmi_left = QVBoxLayout()
        bmi_left.setSpacing(6)
        bmi_caption = QLabel("当前 BMI")
        bmi_caption.setObjectName("MetricTitle")
        bmi_left.addWidget(bmi_caption)

        bmi_val_row = QHBoxLayout()
        bmi_val_row.setSpacing(10)
        self.bmi_value_label = QLabel("--")
        self.bmi_value_label.setStyleSheet(
            f"color: {COLORS['text_primary']}; font-size: 36px; font-weight: 700;"
        )
        self.bmi_badge = StatusBadge("待计算", "neutral")
        bmi_val_row.addWidget(self.bmi_value_label)
        bmi_val_row.addWidget(self.bmi_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        bmi_val_row.addStretch(1)
        bmi_left.addLayout(bmi_val_row)

        self.bmi_summary_label = QLabel("完善下方个人资料后自动计算 BMI")
        self.bmi_summary_label.setObjectName("PageSubtitle")
        self.bmi_summary_label.setWordWrap(True)
        bmi_left.addWidget(self.bmi_summary_label)

        bmi_right = QVBoxLayout()
        bmi_right.setSpacing(6)
        bmi_right.addStretch(1)
        self.bmi_scale = BmiScaleBar()
        self.bmi_scale.setMinimumWidth(220)
        bmi_right.addWidget(self.bmi_scale)

        bmi_ref = QLabel("偏瘦 <18.5  ·  正常 18.5–23.9  ·  超重 24.0–27.9  ·  肥胖 ≥28.0")
        bmi_ref.setObjectName("MetricHint")
        bmi_ref.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bmi_ref.setWordWrap(True)
        bmi_right.addWidget(bmi_ref)
        bmi_right.addStretch(1)

        bmi_row.addLayout(bmi_left, 2)
        bmi_row.addLayout(bmi_right, 3)
        self.bmi_card.content_layout.addLayout(bmi_row)
        wrap_layout.addWidget(self.bmi_card)

        # 3. 下方左右双列：个人资料 | 健身目标
        cols = QHBoxLayout()
        cols.setSpacing(16)
        cols.addWidget(self._build_profile_card(), 1)
        cols.addWidget(self._build_goals_card(), 1)
        wrap_layout.addLayout(cols)

        self.body_layout.addWidget(wrapper)
        self.body_layout.addStretch(1)

    def _build_profile_card(self) -> CardFrame:
        self.form_card = CardFrame(padding=(22, 20, 22, 20), spacing=14)

        title = QLabel("个人资料")
        title.setObjectName("SectionTitle")
        sub = QLabel("修改身高后会按最新体重自动更新 BMI")
        sub.setObjectName("PageSubtitle")
        self.form_card.content_layout.addWidget(title)
        self.form_card.content_layout.addWidget(sub)

        # 年龄与身高并排一行（空库首次建档用 specialValueText 避免预填假数据）
        pair_row = QHBoxLayout()
        pair_row.setSpacing(12)

        age_col = QVBoxLayout()
        age_col.setSpacing(6)
        age_col.addWidget(_field_label("年龄"))
        self.age_spin = QSpinBox()
        self.age_spin.setRange(0, 150)
        self.age_spin.setSpecialValueText("请填写")
        self.age_spin.setSuffix(" 岁")
        self.age_spin.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.age_spin.setValue(0)
        age_col.addWidget(self.age_spin)

        height_col = QVBoxLayout()
        height_col.setSpacing(6)
        height_col.addWidget(_field_label("身高"))
        self.height_spin = QDoubleSpinBox()
        self.height_spin.setRange(0.0, 260.0)
        self.height_spin.setDecimals(1)
        self.height_spin.setSingleStep(0.5)
        self.height_spin.setSpecialValueText("请填写")
        self.height_spin.setSuffix(" cm")
        self.height_spin.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.height_spin.setValue(0.0)
        height_col.addWidget(self.height_spin)

        pair_row.addLayout(age_col, 1)
        pair_row.addLayout(height_col, 1)
        self.form_card.content_layout.addLayout(pair_row)

        # 健身目标说明
        goal_col = QVBoxLayout()
        goal_col.setSpacing(6)
        goal_col.addWidget(_field_label("健身目标说明"))
        self.goal_edit = QLineEdit()
        self.goal_edit.setPlaceholderText("例如：稳步减脂、每周跑步 3 次")
        self.goal_edit.setMaxLength(120)
        goal_col.addWidget(self.goal_edit)
        self.form_card.content_layout.addLayout(goal_col)

        # 今日体重区域（首次无体重时必填展开；已有体重时收起为可选勾选）
        weight_box = QVBoxLayout()
        weight_box.setSpacing(6)

        self.today_weight_title = _field_label("今日体重")
        weight_box.addWidget(self.today_weight_title)

        self.chk_record_today_weight = QCheckBox("同时更新今日体重")
        self.chk_record_today_weight.toggled.connect(self._on_today_weight_toggle)
        weight_box.addWidget(self.chk_record_today_weight)

        self.today_kg_spin = QDoubleSpinBox()
        self.today_kg_spin.setRange(0.0, 500.0)
        self.today_kg_spin.setDecimals(1)
        self.today_kg_spin.setSingleStep(0.1)
        self.today_kg_spin.setSpecialValueText("请填写")
        self.today_kg_spin.setSuffix(" kg")
        self.today_kg_spin.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.today_kg_spin.setValue(0.0)
        weight_box.addWidget(self.today_kg_spin)

        self.today_weight_hint = QLabel("修改资料无需重复填体重")
        self.today_weight_hint.setObjectName("MetricHint")
        self.today_weight_hint.setWordWrap(True)
        weight_box.addWidget(self.today_weight_hint)
        self.form_card.content_layout.addLayout(weight_box)

        self.form_error_label = QLabel("")
        self.form_error_label.setObjectName("FormError")
        self.form_error_label.setWordWrap(True)
        self.form_error_label.setVisible(False)
        self.form_card.content_layout.addWidget(self.form_error_label)

        self.form_card.content_layout.addStretch(1)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.btn_save = make_button("保存资料", "primary")
        self.btn_reset_form = make_button("撤销修改", "secondary")
        actions.addWidget(self.btn_save)
        actions.addWidget(self.btn_reset_form)
        actions.addStretch(1)
        self.form_card.content_layout.addLayout(actions)

        self.btn_save.clicked.connect(self._on_save_profile)
        self.btn_reset_form.clicked.connect(self._on_reset_profile)
        for w in (self.age_spin, self.height_spin, self.today_kg_spin):
            w.valueChanged.connect(lambda *_: self._clear_profile_errors())
        self.goal_edit.textChanged.connect(lambda *_: self._clear_profile_errors())

        return self.form_card

    def _build_goals_card(self) -> CardFrame:
        self.goals_card = CardFrame(padding=(22, 20, 22, 20), spacing=14)
        self.goals_card.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        title = QLabel("健身目标")
        title.setObjectName("SectionTitle")
        sub = QLabel("勾选启用想要追踪的目标，取消勾选保存即清除")
        sub.setObjectName("PageSubtitle")
        sub.setWordWrap(True)
        self.goals_card.content_layout.addWidget(title)
        self.goals_card.content_layout.addWidget(sub)

        # 1. 目标体重
        wg_block = QVBoxLayout()
        wg_block.setSpacing(6)
        self.chk_goal_weight = QCheckBox("目标体重")
        self.goal_weight_spin = QDoubleSpinBox()
        self.goal_weight_spin.setRange(0.0, 500.0)
        self.goal_weight_spin.setDecimals(1)
        self.goal_weight_spin.setSingleStep(0.1)
        self.goal_weight_spin.setSpecialValueText("请填写")
        self.goal_weight_spin.setSuffix(" kg")
        self.goal_weight_spin.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.goal_weight_spin.setEnabled(False)
        self.goal_baseline_hint = QLabel("")
        self.goal_baseline_hint.setObjectName("MetricHint")
        self.goal_baseline_hint.setWordWrap(True)
        wg_block.addWidget(self.chk_goal_weight)
        wg_block.addWidget(self.goal_weight_spin)
        wg_block.addWidget(self.goal_baseline_hint)
        self.goals_card.content_layout.addLayout(wg_block)

        # 2. 每周运动次数
        wk_block = QVBoxLayout()
        wk_block.setSpacing(6)
        self.chk_goal_weekly = QCheckBox("每周运动次数")
        self.goal_weekly_spin = QSpinBox()
        self.goal_weekly_spin.setRange(0, 70)
        self.goal_weekly_spin.setSpecialValueText("请填写")
        self.goal_weekly_spin.setSuffix(" 次/周")
        self.goal_weekly_spin.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.goal_weekly_spin.setEnabled(False)
        wk_block.addWidget(self.chk_goal_weekly)
        wk_block.addWidget(self.goal_weekly_spin)
        self.goals_card.content_layout.addLayout(wk_block)

        # 3. 每日热量摄入
        kc_block = QVBoxLayout()
        kc_block.setSpacing(6)
        self.chk_goal_kcal = QCheckBox("每日热量摄入")
        self.goal_kcal_spin = QSpinBox()
        self.goal_kcal_spin.setRange(0, 20000)
        self.goal_kcal_spin.setSingleStep(50)
        self.goal_kcal_spin.setSpecialValueText("请填写")
        self.goal_kcal_spin.setSuffix(" kcal/天")
        self.goal_kcal_spin.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.goal_kcal_spin.setEnabled(False)
        kc_block.addWidget(self.chk_goal_kcal)
        kc_block.addWidget(self.goal_kcal_spin)
        self.goals_card.content_layout.addLayout(kc_block)

        # 错误提示与快捷引导
        self.goals_error_label = QLabel("")
        self.goals_error_label.setObjectName("FormError")
        self.goals_error_label.setWordWrap(True)
        self.goals_error_label.setVisible(False)
        self.goals_card.content_layout.addWidget(self.goals_error_label)

        self.weight_required_bar = QFrame()
        self.weight_required_bar.setStyleSheet("background: transparent; border: none;")
        wr_layout = QHBoxLayout(self.weight_required_bar)
        wr_layout.setContentsMargins(0, 0, 0, 0)
        wr_layout.setSpacing(8)
        self.btn_focus_today_weight = make_button("填写左侧今日体重", "soft")
        self.btn_goto_weights = make_button("前往体重页 →", "link")
        wr_layout.addWidget(self.btn_focus_today_weight)
        wr_layout.addWidget(self.btn_goto_weights)
        wr_layout.addStretch(1)
        self.weight_required_bar.setVisible(False)
        self.goals_card.content_layout.addWidget(self.weight_required_bar)

        self.goals_card.content_layout.addStretch(1)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.btn_save_goals = make_button("保存目标", "primary")
        self.btn_reset_goals = make_button("撤销修改", "secondary")
        actions.addWidget(self.btn_save_goals)
        actions.addWidget(self.btn_reset_goals)
        actions.addStretch(1)
        self.goals_card.content_layout.addLayout(actions)

        self.chk_goal_weight.toggled.connect(self._on_goal_weight_toggle)
        self.chk_goal_weekly.toggled.connect(self._on_goal_weekly_toggle)
        self.chk_goal_kcal.toggled.connect(self._on_goal_kcal_toggle)
        for w in (self.goal_weight_spin, self.goal_weekly_spin, self.goal_kcal_spin):
            w.valueChanged.connect(lambda *_: self._clear_goal_errors())
        self.btn_save_goals.clicked.connect(self._on_save_goals)
        self.btn_reset_goals.clicked.connect(self._on_reset_goals)
        self.btn_focus_today_weight.clicked.connect(self._jump_to_record_today_weight)
        self.btn_goto_weights.clicked.connect(
            lambda: self.navigate_requested.emit("weights")
        )

        return self.goals_card

    # ------------------------------------------------------------------
    # 未保存状态追踪与生命周期钩子
    # ------------------------------------------------------------------
    def _current_profile_state(self) -> tuple[object, ...]:
        required = self._is_initial_weight_required()
        include_weight = required or self.chk_record_today_weight.isChecked()
        return (
            int(self.age_spin.value()),
            round(float(self.height_spin.value()), 1),
            self.goal_edit.text().strip(),
            include_weight,
            round(float(self.today_kg_spin.value()), 1) if include_weight else None,
        )

    def _current_goals_state(self) -> tuple[object, ...]:
        return (
            round(float(self.goal_weight_spin.value()), 1)
            if self.chk_goal_weight.isChecked()
            else None,
            int(self.goal_weekly_spin.value())
            if self.chk_goal_weekly.isChecked()
            else None,
            int(self.goal_kcal_spin.value())
            if self.chk_goal_kcal.isChecked()
            else None,
        )

    def has_unsaved_profile_changes(self) -> bool:
        return bool(self._profile_snapshot) and (
            self._current_profile_state() != self._profile_snapshot
        )

    def has_unsaved_goals_changes(self) -> bool:
        return bool(self._goals_snapshot) and (
            self._current_goals_state() != self._goals_snapshot
        )

    def has_unsaved_changes(self) -> bool:
        return self.has_unsaved_profile_changes() or self.has_unsaved_goals_changes()

    def can_leave(self) -> bool:
        """离开前若任一表单有未保存改动，弹窗确认防止误丢修改。"""
        if not self.has_unsaved_changes():
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("未保存的修改")
        box.setText("有未保存的修改，确定要离开吗？")
        box.setInformativeText("离开后未保存的内容将不会生效。")
        btn_stay = box.addButton("留在当前页", QMessageBox.ButtonRole.RejectRole)
        btn_leave = box.addButton("放弃并离开", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(btn_stay)
        box.exec()
        if box.clickedButton() is btn_leave:
            self.mark_dirty()
            return True
        return False

    def on_enter(self, anchor: str | None = None) -> None:
        """进入页面后按脏标记刷新，支持 `profile:goals` 锚点平滑定位。"""
        super().on_enter(anchor=anchor)
        if anchor == "goals":
            QTimer.singleShot(0, self._focus_goals_card)

    def _focus_goals_card(self) -> None:
        self.ensureWidgetVisible(self.goals_card, 0, 24)
        self.chk_goal_weight.setFocus()

    # ------------------------------------------------------------------
    # 数据加载与渲染
    # ------------------------------------------------------------------
    def _is_initial_weight_required(self) -> bool:
        return self._current_profile is None and not self._has_any_weight

    def refresh_data(self) -> None:
        """拉取最新个人资料、体重状态与健身目标并刷新整个页面。"""
        self._clear_profile_errors()
        self._clear_goal_errors()

        if self.service is None:
            self.btn_save.setEnabled(False)
            self.btn_reset_form.setEnabled(False)
            self.btn_save_goals.setEnabled(False)
            self.btn_reset_goals.setEnabled(False)
            self._current_profile = None
            self._current_goals = Goals()
            self._has_any_weight = False
            self._latest_weight = None
            self._render_overview(None, None)
            self._populate_profile_form(None)
            self._populate_goals_form(self._current_goals)
            return

        self.btn_save.setEnabled(True)
        self.btn_reset_form.setEnabled(True)
        self.btn_save_goals.setEnabled(self.goal_service is not None)
        self.btn_reset_goals.setEnabled(self.goal_service is not None)

        try:
            profile = self.service.get_profile()
            latest_page = self.service.list_weights(page=1, size=1)
            goals = (
                self.goal_service.get_goals()
                if self.goal_service is not None
                else Goals()
            )
        except FitPulseError as exc:
            self.notify_toast(exc.message, "error")
            return

        self._current_profile = profile
        self._current_goals = goals
        self._has_any_weight = latest_page.total > 0
        self._latest_weight = latest_page.items[0] if latest_page.items else None

        self._render_overview(profile, self._latest_weight)
        self._populate_profile_form(profile)
        self._populate_goals_form(goals)

    def _render_overview(
        self,
        profile: Profile | None,
        latest_weight: Weight | None,
    ) -> None:
        if profile is None:
            self.bmi_value_label.setText("--")
            self.bmi_badge.setText("待建档")
            self.bmi_badge.set_tone("neutral")
            self.bmi_scale.set_bmi(None)
            if latest_weight is not None:
                self.bmi_summary_label.setText(
                    f"已有体重 {latest_weight.kg:.1f} kg，填写身高与年龄即可计算 BMI"
                )
            else:
                self.bmi_summary_label.setText("填写下方个人资料与今日体重即可计算 BMI")
            return

        if profile.bmi is not None and profile.latest is not None:
            label, tone = classify_bmi(profile.bmi)
            self.bmi_value_label.setText(f"{profile.bmi:.1f}")
            self.bmi_badge.setText(label)
            self.bmi_badge.set_tone(tone)
            self.bmi_scale.set_bmi(profile.bmi)
            self.bmi_summary_label.setText(
                f"{_format_height(profile.height_cm)} · {profile.latest.kg:.1f} kg"
            )
        else:
            self.bmi_value_label.setText("--")
            self.bmi_badge.setText("待录体重")
            self.bmi_badge.set_tone("warning")
            self.bmi_scale.set_bmi(None)
            self.bmi_summary_label.setText(
                f"{_format_height(profile.height_cm)} · 暂无体重记录，可在“体重”页录入"
            )

    def _configure_today_weight_section(self) -> None:
        required = self._is_initial_weight_required()
        if required:
            self.today_weight_title.setVisible(True)
            self.chk_record_today_weight.setVisible(False)
            self.chk_record_today_weight.setChecked(True)
            self.today_kg_spin.setVisible(True)
            self.today_kg_spin.setValue(0.0)
            self.today_weight_hint.setText("首次建档需填写今日体重")
        else:
            self.today_weight_title.setVisible(False)
            self.chk_record_today_weight.setVisible(True)
            self.chk_record_today_weight.setChecked(False)
            self.today_kg_spin.setVisible(False)
            self.today_kg_spin.setValue(
                self._latest_weight.kg if self._latest_weight is not None else 0.0
            )
            self.today_weight_hint.setText("修改资料无需重复填体重")

    def _populate_profile_form(self, profile: Profile | None) -> None:
        self._populating = True
        try:
            if profile is not None:
                self.age_spin.setValue(profile.age)
                self.height_spin.setValue(profile.height_cm)
                self.goal_edit.setText(profile.goal_text)
            else:
                self.age_spin.setValue(0)
                self.height_spin.setValue(0.0)
                self.goal_edit.setText("")
            self._configure_today_weight_section()
        finally:
            self._populating = False
        self._profile_snapshot = self._current_profile_state()

    def _populate_goals_form(self, goals: Goals) -> None:
        self._populating = True
        try:
            has_w = goals.target_kg is not None
            self.chk_goal_weight.setChecked(has_w)
            self.goal_weight_spin.setEnabled(has_w)
            if has_w and goals.target_kg is not None:
                self.goal_weight_spin.setValue(goals.target_kg)
            elif self._latest_weight is not None:
                self.goal_weight_spin.setValue(self._latest_weight.kg)
            else:
                self.goal_weight_spin.setValue(0.0)

            has_wk = goals.weekly_sessions is not None
            self.chk_goal_weekly.setChecked(has_wk)
            self.goal_weekly_spin.setEnabled(has_wk)
            self.goal_weekly_spin.setValue(
                goals.weekly_sessions if has_wk and goals.weekly_sessions is not None else 0
            )

            has_kc = goals.daily_kcal is not None
            self.chk_goal_kcal.setChecked(has_kc)
            self.goal_kcal_spin.setEnabled(has_kc)
            self.goal_kcal_spin.setValue(
                goals.daily_kcal if has_kc and goals.daily_kcal is not None else 0
            )
        finally:
            self._populating = False
        self._update_goal_baseline_hint()
        self._goals_snapshot = self._current_goals_state()

    def _update_goal_baseline_hint(self) -> None:
        goals = self._current_goals
        if goals.target_kg is not None and goals.baseline_kg is not None:
            self.goal_baseline_hint.setText(f"当前起始体重 {goals.baseline_kg:.1f} kg")
        elif self._latest_weight is not None:
            self.goal_baseline_hint.setText(
                f"将以当前体重 {self._latest_weight.kg:.1f} kg 作为起点"
            )
        else:
            self.goal_baseline_hint.setText("设置前需先记录一次体重")

    # ------------------------------------------------------------------
    # 个人资料表单交互
    # ------------------------------------------------------------------
    def _on_today_weight_toggle(self, checked: bool) -> None:
        if self._populating or self._is_initial_weight_required():
            return
        self.today_kg_spin.setVisible(checked)
        self.today_weight_hint.setText(
            "保存时将同步更新今日体重，若已有记录会先请您确认"
            if checked
            else "修改资料无需重复填体重"
        )
        self._clear_profile_errors()

    def _clear_profile_errors(self) -> None:
        for w in (self.age_spin, self.height_spin, self.goal_edit, self.today_kg_spin):
            _set_widget_error(w, False)
        self.form_error_label.setVisible(False)
        self.form_error_label.setText("")

    def _show_profile_error(self, message: str, field: str | None = None) -> None:
        self._clear_profile_errors()
        self.form_error_label.setText(message)
        self.form_error_label.setVisible(True)
        mapping: dict[str, QWidget] = {
            "age": self.age_spin,
            "height_cm": self.height_spin,
            "goal_text": self.goal_edit,
            "today_kg": self.today_kg_spin,
        }
        if field == "today_kg" and not self.today_kg_spin.isVisible():
            self.chk_record_today_weight.setChecked(True)
        target = mapping.get(field or "")
        if target is not None:
            _set_widget_error(target, True)
            target.setFocus()
            if isinstance(target, (QLineEdit, QSpinBox, QDoubleSpinBox)):
                target.selectAll()

    def _on_reset_profile(self) -> None:
        """仅重置个人资料表单，不影响右侧未保存的健身目标。"""
        self._clear_profile_errors()
        self._populate_profile_form(self._current_profile)

    def _confirm_overwrite_today_weight(self, message: str) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("确认覆盖今日体重")
        box.setText(message)
        box.setInformativeText("选择“取消”将保留原有记录，选择“覆盖保存”将更新资料和今日体重。")
        btn_ok = box.addButton("覆盖保存", QMessageBox.ButtonRole.AcceptRole)
        btn_cancel = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(btn_cancel)
        box.exec()
        return box.clickedButton() is btn_ok

    def _on_save_profile(self) -> None:
        if self.service is None:
            return
        self._clear_profile_errors()

        age = int(self.age_spin.value())
        height_cm = float(self.height_spin.value())
        goal_text = self.goal_edit.text().strip()
        include_weight = (
            self._is_initial_weight_required() or self.chk_record_today_weight.isChecked()
        )
        today_kg = float(self.today_kg_spin.value()) if include_weight else None

        if age <= 0:
            self._show_profile_error("请填写年龄", "age")
            return
        if height_cm <= 0:
            self._show_profile_error("请填写身高", "height_cm")
            return
        if not goal_text:
            self._show_profile_error("请填写健身目标说明", "goal_text")
            return
        if include_weight and (today_kg is None or today_kg <= 0):
            self._show_profile_error("请填写今日体重", "today_kg")
            return

        self.btn_save.setEnabled(False)
        try:
            saved = self.service.save_profile(
                age=age,
                height_cm=height_cm,
                goal_text=goal_text,
                today_kg=today_kg,
                replace_today_weight=False,
            )
        except FitPulseError as exc:
            if exc.code == DUPLICATE_DAY:
                if not self._confirm_overwrite_today_weight(exc.message):
                    self.btn_save.setEnabled(True)
                    return
                try:
                    saved = self.service.save_profile(
                        age=age,
                        height_cm=height_cm,
                        goal_text=goal_text,
                        today_kg=today_kg,
                        replace_today_weight=True,
                    )
                except FitPulseError as retry_exc:
                    self._show_profile_error(retry_exc.message, retry_exc.field)
                    self.btn_save.setEnabled(True)
                    return
            elif exc.code == WEIGHT_REQUIRED:
                self._show_profile_error(exc.message, "today_kg")
                self.btn_save.setEnabled(True)
                return
            elif exc.code == STORAGE_ERROR:
                self._show_profile_error("保存失败，请稍后重试。")
                self.btn_save.setEnabled(True)
                return
            else:
                self._show_profile_error(exc.message, exc.field)
                self.btn_save.setEnabled(True)
                return
        finally:
            self.btn_save.setEnabled(True)

        self._current_profile = saved
        self._has_any_weight = saved.latest is not None
        self._latest_weight = saved.latest
        self._render_overview(saved, saved.latest)
        self._populate_profile_form(saved)
        self._update_goal_baseline_hint()
        self.weight_required_bar.setVisible(False)
        self.notify_toast("个人资料已保存", "success")
        self.data_changed.emit()

    # ------------------------------------------------------------------
    # 健身目标表单交互
    # ------------------------------------------------------------------
    def _on_goal_weight_toggle(self, checked: bool) -> None:
        self.goal_weight_spin.setEnabled(checked)
        if not self._populating and checked and self.goal_weight_spin.value() == 0.0:
            if self._latest_weight is not None:
                self.goal_weight_spin.setValue(self._latest_weight.kg)
        if not checked:
            _set_widget_error(self.goal_weight_spin, False)
            self.weight_required_bar.setVisible(False)

    def _on_goal_weekly_toggle(self, checked: bool) -> None:
        self.goal_weekly_spin.setEnabled(checked)
        if not checked:
            _set_widget_error(self.goal_weekly_spin, False)

    def _on_goal_kcal_toggle(self, checked: bool) -> None:
        self.goal_kcal_spin.setEnabled(checked)
        if not checked:
            _set_widget_error(self.goal_kcal_spin, False)

    def _clear_goal_errors(self) -> None:
        for w in (self.goal_weight_spin, self.goal_weekly_spin, self.goal_kcal_spin):
            _set_widget_error(w, False)
        self.goals_error_label.setVisible(False)
        self.goals_error_label.setText("")
        self.weight_required_bar.setVisible(False)

    def _show_goals_error(
        self,
        message: str,
        field: str | None = None,
        *,
        show_weight_actions: bool = False,
    ) -> None:
        self._clear_goal_errors()
        self.goals_error_label.setText(message)
        self.goals_error_label.setVisible(True)
        self.weight_required_bar.setVisible(show_weight_actions)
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

    def _on_reset_goals(self) -> None:
        """仅重置健身目标表单，不影响左侧未保存的个人资料。"""
        self._clear_goal_errors()
        self._populate_goals_form(self._current_goals)

    def _jump_to_record_today_weight(self) -> None:
        if not self._is_initial_weight_required():
            self.chk_record_today_weight.setChecked(True)
        self.today_kg_spin.setVisible(True)
        self.today_kg_spin.setFocus()
        self.today_kg_spin.selectAll()
        self.ensureWidgetVisible(self.today_kg_spin)

    def _on_save_goals(self) -> None:
        if self.goal_service is None:
            return
        self._clear_goal_errors()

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

        if target_kg is not None and target_kg <= 0:
            self._show_goals_error("请填写目标体重", "target_kg")
            return
        if weekly_sessions is not None and weekly_sessions <= 0:
            self._show_goals_error("请填写每周运动次数", "weekly_sessions")
            return
        if daily_kcal is not None and daily_kcal <= 0:
            self._show_goals_error("请填写每日热量摄入", "daily_kcal")
            return

        self.btn_save_goals.setEnabled(False)
        try:
            saved = self.goal_service.save_goals(
                target_kg=target_kg,
                weekly_sessions=weekly_sessions,
                daily_kcal=daily_kcal,
            )
        except FitPulseError as exc:
            if exc.code == WEIGHT_REQUIRED:
                self._show_goals_error(
                    "设置目标体重前请先记录一次体重。",
                    "target_kg",
                    show_weight_actions=True,
                )
            elif exc.code == STORAGE_ERROR:
                self._show_goals_error("保存失败，请稍后重试。")
            else:
                self._show_goals_error(exc.message, exc.field)
            return
        finally:
            self.btn_save_goals.setEnabled(True)

        self._current_goals = saved
        self._populate_goals_form(saved)
        self.notify_toast("健身目标已更新", "success")
        self.data_changed.emit()
