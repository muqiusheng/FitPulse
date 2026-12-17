from datetime import date, datetime

import pytest

from fitpulse.models import (
    INVALID_INPUT, STORAGE_ERROR, Analysis, FitPulseError, MealInput, Weight, WorkoutInput,
)
from fitpulse.services.analytics import AnalyticsService
from fitpulse.services.meals import MealService
from fitpulse.services.profile_weight import ProfileWeightService
from fitpulse.services.workouts import WorkoutService
from fitpulse.storage import Database

D13, D14, D15, D16, TODAY = (date(2026, 12, day) for day in range(13, 18))


def today():
    return TODAY


@pytest.fixture
def db(tmp_path):
    with Database(tmp_path / 'analytics.db') as database:
        yield database


@pytest.fixture
def service(db):
    return AnalyticsService(db, today)


@pytest.fixture
def sample(db, service):
    profile = ProfileWeightService(db, today)
    profile.save_weight(D13, 81.0)
    profile.save_profile(22, 180, '规律运动')
    with db.transaction() as conn:
        conn.execute(
            'INSERT INTO goals (id, target_kg, baseline_kg, weekly_sessions, daily_kcal) '
            'VALUES (?, ?, ?, ?, ?)', (1, 79, 81, 4, 2000),
        )
    profile.save_weight(TODAY, 80.0)

    workouts = WorkoutService(db, today)
    workouts.add_workout(WorkoutInput(D13, 'walk', 20, 2, 80))
    workouts.add_workout(WorkoutInput(D14, 'run', 30, 5, 300))
    workouts.add_workout(WorkoutInput(TODAY, 'gym', 40, None, 200))
    workouts.add_workout(WorkoutInput(TODAY, 'run', 20, 3, 180))

    meals = MealService(db, today)
    meals.add_meal(MealInput(TODAY, 'breakfast', '面包', 2, '片', 300))
    meals.add_meal(MealInput(TODAY, 'lunch', '米饭', 1, '份', 500))
    meals.add_meal(MealInput(TODAY, 'dinner', '面条', 1, '碗', 600))
    meals.add_meal(MealInput(TODAY, 'snack', '牛奶', 250, '毫升', 100))
    return service


def test_active_days_are_distinct_and_sorted(sample):
    assert sample.active_days(D13, TODAY) == [D13, D14, TODAY]


MEAL_PCT = {'breakfast': 20.0, 'lunch': 100 / 3, 'dinner': 40.0, 'snack': 20 / 3}


def test_t6_full_range(sample):
    result = sample.analyze(D13, TODAY)
    assert isinstance(result, Analysis)
    assert result.active_pct == 60.0
    assert list(result.minutes_by_kind) == ['run', 'walk', 'cycle', 'swim', 'gym']
    assert result.minutes_by_kind == {'run': 50, 'walk': 20, 'cycle': 0, 'swim': 0, 'gym': 40}
    assert list(result.pace_by_day.items()) == [(D14, 6.0), (TODAY, pytest.approx(20 / 3))]
    assert list(result.intake_by_day.items()) == [
        (D13, None), (D14, None), (D15, None), (D16, None), (TODAY, 1500),
    ]
    assert list(result.meal_pct) == list(MEAL_PCT)
    assert result.meal_pct == pytest.approx(MEAL_PCT)
    assert result.weights == [Weight(D13, 81.0), Weight(TODAY, 80.0)]


def test_t6_single_day(sample):
    result = sample.analyze(TODAY, TODAY)
    assert sample.active_days(TODAY, TODAY) == [TODAY]
    assert result.active_pct == 100.0
    assert result.minutes_by_kind == {'run': 20, 'walk': 0, 'cycle': 0, 'swim': 0, 'gym': 40}
    assert result.pace_by_day == {TODAY: pytest.approx(20 / 3)}
    assert result.intake_by_day == {TODAY: 1500}
    assert result.meal_pct == pytest.approx(MEAL_PCT)
    assert result.weights == [Weight(TODAY, 80.0)]


def test_t6_pace_uses_total_minutes_and_distance(sample, db):
    WorkoutService(db, today).add_workout(WorkoutInput(TODAY, 'run', 10, 1, 60))
    result = sample.analyze(TODAY, TODAY)
    assert result.pace_by_day == {TODAY: 7.5}
    assert result.minutes_by_kind['run'] == 30
    assert sample.analyze(D13, TODAY).minutes_by_kind['run'] == 60


def test_empty_database(service):
    result = service.analyze(D13, TODAY)
    assert service.active_days(D13, TODAY) == []
    assert result.active_pct == 0.0
    assert result.minutes_by_kind == {'run': 0, 'walk': 0, 'cycle': 0, 'swim': 0, 'gym': 0}
    assert result.pace_by_day == {}
    assert result.intake_by_day == {D13: None, D14: None, D15: None, D16: None, TODAY: None}
    assert result.meal_pct == {}
    assert result.weights == []


def test_zero_intake_and_missing_days(service, db):
    meals = MealService(db, today)
    meals.add_meal(MealInput(D16, 'snack', '水', 250, '毫升', 0))
    result = service.analyze(D15, D16)
    assert result.intake_by_day[D15] is None
    assert result.intake_by_day[D16] == 0
    assert result.meal_pct == {}

    meals.add_meal(MealInput(D15, 'lunch', '米饭', 1, '份', 200))
    meals.add_meal(MealInput(D15, 'lunch', '鸡蛋', 1, '个', 100))
    meals.add_meal(MealInput(D16, 'breakfast', '面包', 1, '片', 100))
    result = service.analyze(D15, D16)
    assert result.intake_by_day == {D15: 300, D16: 100}
    assert result.meal_pct == {'breakfast': 25.0, 'lunch': 75.0, 'dinner': 0.0, 'snack': 0.0}


def test_only_runs_with_positive_distance_affect_pace(service, db):
    workouts = WorkoutService(db, today)
    workouts.add_workout(WorkoutInput(D16, 'cycle', 40, 10, 200))
    workouts.add_workout(WorkoutInput(D14, 'run', 10, None, 80))
    workouts.add_workout(WorkoutInput(D14, 'run', 15, 0.0, 100))
    workouts.add_workout(WorkoutInput(D15, 'walk', 20, 2, 80))
    result = service.analyze(D13, TODAY)
    assert result.pace_by_day == {}
    assert result.active_pct == 60.0
    assert service.active_days(D13, TODAY) == [D14, D15, D16]
    assert result.minutes_by_kind == {'run': 25, 'walk': 20, 'cycle': 40, 'swim': 0, 'gym': 0}

    workouts.add_workout(WorkoutInput(D14, 'run', 12, 2, 90))
    assert service.analyze(D13, TODAY).pace_by_day == {D14: 6.0}


def test_inclusive_bounds_exclude_records_on_both_sides(sample, db):
    ProfileWeightService(db, today).save_weight(D15, 80.5)
    WorkoutService(db, today).add_workout(WorkoutInput(D16, 'run', 14, 2, 120))
    meals = MealService(db, today)
    meals.add_meal(MealInput(D13, 'snack', '水', 1, '杯', 0))
    meals.add_meal(MealInput(D14, 'lunch', '米饭', 1, '份', 200))
    meals.add_meal(MealInput(D16, 'dinner', '面条', 1, '碗', 200))
    result = sample.analyze(D14, D16)
    assert sample.active_days(D14, D16) == [D14, D16]
    assert result.active_pct == pytest.approx(200 / 3)
    assert result.minutes_by_kind == {'run': 44, 'walk': 0, 'cycle': 0, 'swim': 0, 'gym': 0}
    assert result.pace_by_day == {D14: 6.0, D16: 7.0}
    assert result.intake_by_day == {D14: 200, D15: None, D16: 200}
    assert result.meal_pct == {'breakfast': 0.0, 'lunch': 50.0, 'dinner': 50.0, 'snack': 0.0}
    assert result.weights == [Weight(D15, 80.5)]


@pytest.mark.parametrize('method', ['analyze', 'active_days'])
@pytest.mark.parametrize('start,end,field,message', [
    (TODAY, D13, 'start', '开始日期不能晚于结束日期'),
    (datetime(2026, 12, 13), TODAY, 'start', '请选择有效的开始日期'),
    (D13, datetime(2026, 12, 17), 'end', '请选择有效的结束日期'),
    (None, TODAY, 'start', '请选择有效的开始日期'),
    (D13, None, 'end', '请选择有效的结束日期'),
    ('2026-12-13', TODAY, 'start', '请选择有效的开始日期'),
    (D13, '2026-12-17', 'end', '请选择有效的结束日期'),
])
def test_invalid_range(service, method, start, end, field, message):
    with pytest.raises(FitPulseError) as error:
        getattr(service, method)(start, end)
    assert error.value.code == INVALID_INPUT
    assert error.value.field == field
    assert error.value.message == message


def test_analysis_survives_reopening(sample, db):
    expected = sample.analyze(D13, TODAY)
    db.close()
    with Database(db.path) as reopened:
        assert AnalyticsService(reopened, today).analyze(D13, TODAY) == expected


@pytest.mark.parametrize('method', ['analyze', 'active_days'])
def test_closed_database(service, db, method):
    db.close()
    with pytest.raises(FitPulseError) as error:
        getattr(service, method)(D13, TODAY)
    assert error.value.code == STORAGE_ERROR
    assert error.value.field is None
    assert error.value.message == '数据库读取失败，请检查存储位置后重试'
