from datetime import date

import pytest

from fitpulse.models import (
    DUPLICATE_DAY, INVALID_INPUT, FitPulseError, Goals, MealInput, Weight, WorkoutInput,
)
from fitpulse.services import FitPulseService
from fitpulse.storage import Database

TODAY = date(2026, 12, 17)


def today():
    return TODAY


def test_api_doc_example(tmp_path):
    with Database(tmp_path / 'example.db') as db:
        svc = FitPulseService(db, today_fn=today)
        d = date(2026, 12, 17)
        row = svc.add_workout(WorkoutInput(day=d, kind="run", minutes=30, km=5.0, kcal=300))
        result = svc.list_workouts(d, d, kind="run")
        assert result.total == 1 and result.items[0].id == row.id
        svc.delete_workout(row.id)
        assert svc.list_workouts(d, d).total == 0


D13, D14, D15, D16 = (date(2026, 12, day) for day in range(13, 17))


def seed_acceptance_data(svc: FitPulseService) -> None:
    svc.save_weight(D13, 81.0)
    svc.save_goals(target_kg=79.0, weekly_sessions=4, daily_kcal=2000)
    svc.save_profile(22, 180.0, '规律运动', today_kg=80.0)

    svc.add_workout(WorkoutInput(D13, 'walk', 20, 2.0, 80))
    svc.add_workout(WorkoutInput(D14, 'run', 30, 5.0, 300))
    svc.add_workout(WorkoutInput(TODAY, 'gym', 40, None, 200))
    svc.add_workout(WorkoutInput(TODAY, 'run', 20, 3.0, 180))

    svc.add_meal(MealInput(TODAY, 'breakfast', '面包', 2, '片', 300))
    svc.add_meal(MealInput(TODAY, 'lunch', '米饭', 1, '份', 500))
    svc.add_meal(MealInput(TODAY, 'dinner', '面条', 1, '碗', 600))
    svc.add_meal(MealInput(TODAY, 'snack', '牛奶', 250, '毫升', 100))


@pytest.fixture
def svc(tmp_path):
    with Database(tmp_path / 'acceptance.db') as db:
        service = FitPulseService(db, today_fn=today)
        seed_acceptance_data(service)
        yield service


def test_t1_profile_and_bmi(svc):
    assert round(svc.get_profile().bmi, 1) == 24.7
    profile = svc.save_profile(22, 175.0, '规律运动')
    assert round(profile.bmi, 1) == 26.1
    assert svc.list_weights().total == 2


def test_t2_workouts_flow(svc):
    runs = svc.list_workouts(D14, TODAY, kind='run', size=1)
    assert runs.total == 2
    assert len(runs.items) == 1
    run = runs.items[0]
    assert run.day == TODAY
    svc.update_workout(run.id, WorkoutInput(TODAY, 'cycle', 20, 3.0, 180))
    assert svc.list_workouts(D14, TODAY, kind='run').total == 1
    svc.delete_workout(run.id)
    assert svc.get_progress().week_count == 2
    with pytest.raises(FitPulseError) as exc:
        svc.add_workout(WorkoutInput(TODAY, 'run', 0, 3.0, 180))
    assert exc.value.code == INVALID_INPUT


def test_t3_meals_flow(svc):
    assert svc.daily_intake(TODAY) == 1500
    snack = svc.list_meals(TODAY, TODAY, slot='snack').items[0]
    svc.delete_meal(snack.id)
    assert svc.daily_intake(TODAY) == 1400
    breakfast = svc.list_meals(TODAY, TODAY, slot='breakfast').items[0]
    svc.update_meal(breakfast.id, MealInput(TODAY, 'breakfast', '面包', 2, '片', 350))
    assert svc.daily_intake(TODAY) == 1450
    svc.add_meal(MealInput(D16, 'snack', '白开水', 250, '毫升', 0))
    assert svc.daily_intake(D16) == 0
    assert svc.daily_intake(D15) is None


def test_t4_weight_flow(svc):
    svc.save_weight(D15, 80.5)
    assert svc.get_profile().latest == Weight(TODAY, 80.0)
    with pytest.raises(FitPulseError) as exc:
        svc.save_weight(TODAY, 79.5)
    assert exc.value.code == DUPLICATE_DAY
    assert svc.get_profile().latest == Weight(TODAY, 80.0)
    svc.save_weight(TODAY, 79.5, replace=True)
    assert svc.list_weights().total == 3
    assert svc.get_profile().latest == Weight(TODAY, 79.5)
    assert svc.get_progress().weight_pct == pytest.approx(75.0)


def test_t5_goals_flow(svc):
    progress = svc.get_progress()
    assert progress.weight_pct == pytest.approx(50.0)
    assert progress.week_count == 3
    assert progress.week_remaining == 1
    assert progress.kcal_left == 500
    svc.save_goals(target_kg=79.0, weekly_sessions=4, daily_kcal=1400)
    progress = svc.get_progress()
    assert progress.kcal_left == -100
    assert progress.goals.baseline_kg == 81.0
    assert progress.weight_pct == pytest.approx(50.0)


def test_t6_analytics_flow(svc):
    result = svc.analyze(D13, TODAY)
    assert result.active_pct == pytest.approx(60.0)
    assert svc.active_days(D13, TODAY) == [D13, D14, TODAY]
    assert result.minutes_by_kind == {'run': 50, 'walk': 20, 'cycle': 0, 'swim': 0, 'gym': 40}
    assert result.pace_by_day == pytest.approx({D14: 6.0, TODAY: 20 / 3})
    assert result.intake_by_day == {D13: None, D14: None, D15: None, D16: None, TODAY: 1500}
    assert result.meal_pct == pytest.approx({
        'breakfast': 20, 'lunch': 100 / 3, 'dinner': 40, 'snack': 20 / 3,
    })
    assert result.weights == [Weight(D13, 81.0), Weight(TODAY, 80.0)]

    single = svc.analyze(TODAY, TODAY)
    assert single.active_pct == 100.0
    assert single.minutes_by_kind['run'] == 20
    assert len(single.weights) == 1
    svc.add_workout(WorkoutInput(TODAY, 'run', 10, 1.0, 100))
    assert svc.analyze(TODAY, TODAY).pace_by_day[TODAY] == pytest.approx(7.5)


def test_t7_persistence_and_blank_db(tmp_path):
    path = tmp_path / 'saved.db'
    with Database(path) as db:
        svc = FitPulseService(db, today_fn=today)
        seed_acceptance_data(svc)
        profile = svc.get_profile()
        assert profile is not None
        workouts = svc.list_workouts(TODAY, TODAY)
        meals = svc.list_meals(TODAY, TODAY)
        assert workouts.total == 2
        assert meals.total == 4

    with Database(path) as db:
        svc = FitPulseService(db, today_fn=today)
        assert svc.get_profile() == profile
        assert svc.get_goals() == Goals(
            target_kg=79.0, baseline_kg=81.0, weekly_sessions=4, daily_kcal=2000,
        )
        assert svc.list_workouts(TODAY, TODAY) == workouts
        assert svc.list_meals(TODAY, TODAY) == meals
        assert svc.list_weights(TODAY, TODAY).total == 1
        assert svc.list_weight_series(TODAY, TODAY) == [Weight(TODAY, 80.0)]
        with pytest.raises(FitPulseError) as exc:
            svc.analyze(TODAY, D13)
        assert exc.value.code == INVALID_INPUT

    with Database(tmp_path / 'blank.db') as db:
        svc = FitPulseService(db, today_fn=today)
        assert svc.get_profile() is None
        assert svc.get_goals() == Goals()
        assert svc.list_workouts().total == 0
