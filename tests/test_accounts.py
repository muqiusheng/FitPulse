from datetime import date, timedelta

import pytest

from fitpulse.accounts import AccountManager
from fitpulse.models import INVALID_INPUT, FitPulseError, WorkoutInput
from fitpulse.services import FitPulseService
from fitpulse.storage import Database

MONDAY = date(2026, 12, 21)
WEDNESDAY = date(2026, 12, 23)
SUNDAY = date(2026, 12, 27)


@pytest.mark.parametrize("today_val", [MONDAY, WEDNESDAY, SUNDAY])
def test_preset_accounts_cover_all_health_scenarios(tmp_path, today_val):
    today_fn = lambda: today_val
    mgr = AccountManager(tmp_path, today_fn=today_fn)

    accounts = mgr.list_accounts()
    assert [acc.id for acc in accounts] == [
        "lin_ran",
        "su_wan",
        "chen_hao",
        "zhou_ming",
        "new_user",
    ]
    assert mgr.active_account().id == "lin_ran"

    # 1. 林然：超重减脂进行中，热量有余量，本周运动进行中
    with mgr.open_database("lin_ran") as db:
        assert db.integrity_check() is True
        svc = FitPulseService(db, today_fn=today_fn)
        prof = svc.get_profile()
        assert prof is not None and prof.bmi is not None
        assert 24.0 <= prof.bmi < 28.0
        prog = svc.get_progress()
        assert prog.weight_pct is not None and 0 < prog.weight_pct < 100
        assert prog.kcal_left == 340
        assert prog.week_count == 2 and prog.week_remaining == 2
        analysis = svc.analyze(today_val - timedelta(days=29), today_val)
        assert len(analysis.pace_by_day) >= 5
        assert all(minutes > 0 for minutes in analysis.minutes_by_kind.values())

    # 2. 苏晚：偏瘦增肌，增重方向 50%，今日热量恰好达标，本周运动已达标
    with mgr.open_database("su_wan") as db:
        assert db.integrity_check() is True
        svc = FitPulseService(db, today_fn=today_fn)
        prof = svc.get_profile()
        assert prof is not None and prof.bmi is not None
        assert prof.bmi < 18.5
        prog = svc.get_progress()
        assert prog.goals.target_kg is not None and prog.goals.baseline_kg is not None
        assert prog.goals.target_kg > prog.goals.baseline_kg
        assert prog.weight_pct == pytest.approx(50.0)
        assert prog.kcal_left == 0
        assert prog.week_remaining == 0

    # 3. 陈浩：BMI 正常，体重目标 100% 达标，多页运动与饮食，同日双跑配速合并 + 0 kcal 边界
    with mgr.open_database("chen_hao") as db:
        assert db.integrity_check() is True
        svc = FitPulseService(db, today_fn=today_fn)
        prof = svc.get_profile()
        assert prof is not None and prof.bmi is not None
        assert 18.5 <= prof.bmi < 24.0
        prog = svc.get_progress()
        assert prog.weight_pct == pytest.approx(100.0)
        assert prog.kcal_left == 320
        assert svc.list_workouts(size=20).total > 20
        assert svc.list_meals(size=20).total > 60
        assert svc.daily_intake(today_val - timedelta(days=16)) == 0
        analysis = svc.analyze(today_val, today_val)
        # 今天两场跑步：25m/5km + 35m/7.5km => 60 / 12.5 = 4.8 min/km
        assert analysis.pace_by_day[today_val] == pytest.approx(4.8)

    # 4. 周明：BMI 肥胖，体重反向反弹 0%，热量超标，本周 0 练，无跑步配速
    with mgr.open_database("zhou_ming") as db:
        assert db.integrity_check() is True
        svc = FitPulseService(db, today_fn=today_fn)
        prof = svc.get_profile()
        assert prof is not None and prof.bmi is not None
        assert prof.bmi >= 28.0
        prog = svc.get_progress()
        assert prog.weight_pct == pytest.approx(0.0)
        assert prog.kcal_left == -660
        assert prog.week_count == 0 and prog.week_remaining == 3
        analysis = svc.analyze(today_val - timedelta(days=29), today_val)
        assert analysis.pace_by_day == {}

    # 5. 体验新用户：全新空白库
    with mgr.open_database("new_user") as db:
        assert db.integrity_check() is True
        svc = FitPulseService(db, today_fn=today_fn)
        assert svc.get_profile() is None
        assert svc.list_weights().total == 0
        assert svc.list_workouts().total == 0
        assert svc.list_meals().total == 0
        prog = svc.get_progress()
        assert prog.intake_kcal is None and prog.weight_pct is None


def test_account_isolation_persistence_and_lifecycle(tmp_path):
    today_fn = lambda: MONDAY
    mgr = AccountManager(tmp_path, today_fn=today_fn)

    # 切换到空白账号并写入数据，确认不影响其他账号
    acc, db = mgr.switch_account("new_user")
    try:
        assert acc.id == "new_user"
        svc = FitPulseService(db, today_fn=today_fn)
        svc.add_workout(WorkoutInput(MONDAY, "walk", 15, 1.2, 60))
        assert svc.list_workouts().total == 1
    finally:
        db.close()

    # 重启后应记住上次选中的账号与写入的数据
    reopened_mgr = AccountManager(tmp_path, today_fn=today_fn)
    assert reopened_mgr.active_account().id == "new_user"
    with reopened_mgr.open_database() as db:
        assert FitPulseService(db, today_fn=today_fn).list_workouts().total == 1

    # 新建自定义账号与校验
    with pytest.raises(FitPulseError) as exc:
        reopened_mgr.create_account("   ")
    assert exc.value.code == INVALID_INPUT

    with pytest.raises(FitPulseError) as exc:
        reopened_mgr.create_account("林然")
    assert exc.value.code == INVALID_INPUT

    custom = reopened_mgr.create_account("测试员A", subtitle="自定义空白测试")
    assert custom.is_demo is False
    assert reopened_mgr.db_path(custom.id).is_file()

    # 不允许删除内置示例账号
    with pytest.raises(FitPulseError) as exc:
        reopened_mgr.delete_account("lin_ran")
    assert exc.value.code == INVALID_INPUT

    # 重置内置示例账号：new_user 恢复空白，自定义账号不受影响
    reopened_mgr.reset_all_demo_accounts()
    with reopened_mgr.open_database("new_user") as db:
        assert FitPulseService(db, today_fn=today_fn).list_workouts().total == 0
    assert any(a.id == custom.id for a in reopened_mgr.list_accounts())

    # 删除自定义账号同时清理数据库文件
    custom_db = reopened_mgr.db_path(custom.id)
    reopened_mgr.delete_account(custom.id)
    assert not custom_db.exists()
    assert all(a.id != custom.id for a in reopened_mgr.list_accounts())


def test_main_window_account_switching_and_reset(tmp_path):
    from PySide6.QtWidgets import QApplication

    from fitpulse.ui.main_window import MainWindow
    from fitpulse.ui.pages import HomePage, ProfilePage

    app = QApplication.instance() or QApplication([])
    _ = app
    today_fn = lambda: MONDAY
    mgr = AccountManager(tmp_path, today_fn=today_fn)
    initial_db = mgr.open_database()

    win = MainWindow(db=initial_db, account_manager=mgr)
    try:
        assert win.account_card.isHidden() is False
        assert "林然" in win.windowTitle()
        home = win._pages["home"]
        profile = win._pages["profile"]
        assert isinstance(home, HomePage)
        assert isinstance(profile, ProfilePage)
        assert "林然" in home.header.title_label.text()
        assert home.onboarding_card.isHidden() is True

        # 依次切换所有 5 个账号并遍历全部 6 个页面，确保数据同步且无异常
        expected_bmi = {
            "su_wan": "偏瘦",
            "chen_hao": "正常",
            "zhou_ming": "肥胖",
            "new_user": "待建档",
            "lin_ran": "超重",
        }
        for aid, bmi_text in expected_bmi.items():
            assert win.switch_account(aid) is True
            assert win.navigate_to("home") is True
            assert home.onboarding_card.isHidden() is (aid != "new_user")
            for page_key in ("workouts", "meals", "weights", "analytics", "profile"):
                assert win.navigate_to(page_key) is True
            assert profile.bmi_badge.text() == bmi_text

        # 在当前已打开示例账号的情况下执行重置，验证 Windows 下无文件占用报错
        svc = FitPulseService(win.db, today_fn=today_fn)
        svc.save_profile(99, 174.0, "临时修改测试")
        win.reset_demo_accounts()
        assert FitPulseService(win.db, today_fn=today_fn).get_profile().age == 26
    finally:
        win.close_database()
        win.close()


def test_main_window_single_db_backward_compatible(tmp_path):
    from PySide6.QtWidgets import QApplication

    from fitpulse.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    _ = app
    with Database(tmp_path / "single.db") as db:
        win = MainWindow(db=db)
        try:
            assert win.account_card.isHidden() is True
            assert win.windowTitle() == "FitPulse · 个人健身与健康管理"
        finally:
            win.close()
