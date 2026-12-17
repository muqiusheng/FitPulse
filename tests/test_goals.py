from datetime import date

import pytest

from fitpulse.models import (
    INVALID_INPUT, STORAGE_ERROR, WEIGHT_REQUIRED, FitPulseError, Goals, MealInput,
    Progress, Weight, WorkoutInput,
)
from fitpulse.services.goals import GoalService
from fitpulse.services.meals import MealService
from fitpulse.services.profile_weight import ProfileWeightService
from fitpulse.services.workouts import WorkoutService
from fitpulse.storage import Database

TODAY = date(2026, 12, 17)
SUNDAY = date(2026, 12, 13)
MONDAY = date(2026, 12, 14)


@pytest.fixture
def db(tmp_path):
    with Database(tmp_path / 'fitpulse.db') as database:
        yield database


@pytest.fixture
def svc(db):
    return GoalService(db, lambda: TODAY)


def test_empty_goals(svc):
    assert svc.get_goals() == Goals()


def test_baseline_lifecycle(db, svc):
    other = svc.save_goals(target_kg=None, weekly_sessions=4, daily_kcal=2000)
    assert other == Goals(None, None, 4, 2000)
    with pytest.raises(FitPulseError) as error:
        svc.save_goals(target_kg=79, weekly_sessions=3, daily_kcal=None)
    assert error.value.code == WEIGHT_REQUIRED
    assert error.value.field == 'target_kg'
    assert svc.get_goals() == other

    weights = ProfileWeightService(db, lambda: TODAY)
    weights.save_weight(SUNDAY, 81)
    saved = svc.save_goals(target_kg=79, weekly_sessions=4, daily_kcal=2000)
    assert saved == Goals(79.0, 81.0, 4, 2000)
    assert isinstance(saved.target_kg, float)
    weights.save_weight(TODAY, 80)
    assert svc.save_goals(target_kg=79, weekly_sessions=5, daily_kcal=2000).baseline_kg == 81
    assert svc.save_goals(target_kg=78, weekly_sessions=4, daily_kcal=2000).baseline_kg == 80
    svc.save_goals(target_kg=None, weekly_sessions=4, daily_kcal=2000)
    assert svc.get_goals() == other
    svc.save_goals(target_kg=None, weekly_sessions=None, daily_kcal=None)
    assert svc.get_goals() == Goals()


def test_empty_progress(svc):
    assert svc.get_progress() == Progress(Goals(), None, 0, None, None, None, None)


@pytest.fixture
def sample(db, svc):
    weights = ProfileWeightService(db, lambda: TODAY)
    weights.save_weight(SUNDAY, 81)
    weights.save_profile(22, 180, '规律运动')
    goals = svc.save_goals(target_kg=79.0, weekly_sessions=4, daily_kcal=2000)
    assert goals.baseline_kg == 81.0
    weights.save_weight(TODAY, 80)

    workouts = WorkoutService(db, lambda: TODAY)
    workouts.add_workout(WorkoutInput(SUNDAY, 'walk', 20, 2.0, 80))
    workouts.add_workout(WorkoutInput(MONDAY, 'run', 30, 5.0, 300))
    workouts.add_workout(WorkoutInput(TODAY, 'gym', 40, None, 200))
    workouts.add_workout(WorkoutInput(TODAY, 'run', 20, 3.0, 180))

    meals = MealService(db, lambda: TODAY)
    meals.add_meal(MealInput(TODAY, 'breakfast', '面包', 2, '片', 300))
    meals.add_meal(MealInput(TODAY, 'lunch', '米饭', 1, '份', 500))
    meals.add_meal(MealInput(TODAY, 'dinner', '面条', 1, '碗', 600))
    meals.add_meal(MealInput(TODAY, 'snack', '牛奶', 250, '毫升', 100))
    return svc


def test_t5_progress_and_calorie_change(sample):
    progress = sample.get_progress()
    assert progress.latest == Weight(TODAY, 80.0)
    assert progress.weight_pct == pytest.approx(50.0)
    assert progress.week_count == 3
    assert progress.week_remaining == 1
    assert progress.intake_kcal == 1500
    assert progress.kcal_left == 500

    sample.save_goals(target_kg=79.0, weekly_sessions=4, daily_kcal=1400)
    updated = sample.get_progress()
    assert updated.kcal_left == -100
    assert updated.goals.baseline_kg == 81.0
    assert updated.weight_pct == pytest.approx(50.0)


def test_t4_backfill_replace_and_delete(db, sample):
    weights = ProfileWeightService(db, lambda: TODAY)
    tuesday = date(2026, 12, 15)
    weights.save_weight(tuesday, 80.5)
    progress = sample.get_progress()
    assert progress.latest == Weight(TODAY, 80.0)
    assert progress.goals.baseline_kg == 81.0
    weights.save_weight(TODAY, 79.5, replace=True)
    assert sample.get_progress().weight_pct == pytest.approx(75.0)

    for day in (SUNDAY, tuesday, TODAY):
        weights.delete_weight(day)
    progress = sample.get_progress()
    assert progress.latest is None
    assert progress.weight_pct is None
    saved = sample.save_goals(target_kg=79, weekly_sessions=3, daily_kcal=2000)
    assert saved.baseline_kg == 81.0
    with pytest.raises(FitPulseError) as error:
        sample.save_goals(target_kg=78, weekly_sessions=None, daily_kcal=None)
    assert error.value.code == WEIGHT_REQUIRED
    assert sample.get_goals() == saved


@pytest.mark.parametrize('target,current,expected', [
    (78, 78, 100.0), (78, 77, 100.0), (78, 81, 0.0),
    (84, 81, 25.0), (84, 84, 100.0), (84, 85, 100.0), (84, 79, 0.0),
    (80, 80, 100.0), (80, 81, 0.0), (80, 79, 0.0),
])
def test_weight_progress_bounds(db, svc, target, current, expected):
    weights = ProfileWeightService(db, lambda: TODAY)
    weights.save_weight(SUNDAY, 80)
    svc.save_goals(target_kg=target, weekly_sessions=None, daily_kcal=None)
    weights.save_weight(TODAY, current)
    assert svc.get_progress().weight_pct == pytest.approx(expected)


def test_week_starts_monday_and_remaining_stops_at_zero(db, svc):
    svc.save_goals(target_kg=None, weekly_sessions=1, daily_kcal=None)
    workouts = WorkoutService(db, lambda: TODAY)
    workouts.add_workout(WorkoutInput(SUNDAY, 'walk', 20, 2.0, 80))
    assert svc.get_progress().week_count == 0
    workouts.add_workout(WorkoutInput(MONDAY, 'run', 30, 5.0, 300))
    progress = svc.get_progress()
    assert progress.week_count == 1
    assert progress.week_remaining == 0
    workouts.add_workout(WorkoutInput(TODAY, 'gym', 40, None, 200))
    progress = svc.get_progress()
    assert progress.week_count == 2
    assert progress.week_remaining == 0


def test_missing_zero_and_exact_intake(db, svc):
    meals = MealService(db, lambda: TODAY)
    svc.save_goals(target_kg=None, weekly_sessions=None, daily_kcal=2000)
    meals.add_meal(MealInput(MONDAY, 'lunch', '米饭', 1, '份', 500))
    progress = svc.get_progress()
    assert progress.intake_kcal is None
    assert progress.kcal_left is None
    meals.add_meal(MealInput(TODAY, 'snack', '水', 250, '毫升', 0))
    progress = svc.get_progress()
    assert progress.intake_kcal == 0
    assert progress.kcal_left == 2000
    meals.add_meal(MealInput(TODAY, 'dinner', '套餐', 1, '份', 2000))
    assert svc.get_progress().kcal_left == 0


@pytest.mark.parametrize('field,values', [
    ('target_kg', [0, -1, False, True, float('nan'), float('inf'), float('-inf'), '70', 10**400]),
    ('weekly_sessions', [0, -2, True, False, 3.5, '4']),
    ('daily_kcal', [0, -100, True, False, 1800.5, '2000']),
], ids=['target_kg', 'weekly_sessions', 'daily_kcal'])
def test_invalid_goals(svc, field, values):
    for value in values:
        data = dict(target_kg=None, weekly_sessions=4, daily_kcal=2000)
        data[field] = value
        with pytest.raises(FitPulseError) as error:
            svc.save_goals(**data)
        assert error.value.code == INVALID_INPUT
        assert error.value.field == field
    assert svc.get_goals() == Goals()


def test_t7_reopen(db, sample):
    goals = sample.get_goals()
    progress = sample.get_progress()
    db.close()
    with Database(db.path) as reopened:
        restored = GoalService(reopened, lambda: TODAY)
        assert restored.get_goals() == goals
        assert restored.get_progress() == progress


def test_storage_errors(db, svc):
    db.connection.execute('DROP TABLE meals')
    with pytest.raises(FitPulseError) as error:
        svc.get_progress()
    assert error.value.code == STORAGE_ERROR
    db.close()
    with pytest.raises(FitPulseError) as error:
        svc.get_goals()
    assert error.value.code == STORAGE_ERROR
    assert error.value.message == '读取目标设置失败，请检查存储位置后重试'
