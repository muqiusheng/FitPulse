from dataclasses import replace
from datetime import date, datetime

import pytest

from fitpulse.models import (
    INVALID_INPUT, NOT_FOUND, STORAGE_ERROR, FitPulseError, Page, Workout, WorkoutInput,
)
from fitpulse.services.workouts import WorkoutService
from fitpulse.storage import Database

TODAY = date(2026, 12, 17)
MONDAY = date(2026, 12, 14)
RUN = WorkoutInput(TODAY, 'run', 30, 5.0, 300)


@pytest.fixture
def svc():
    with Database(':memory:') as db:
        yield WorkoutService(db, lambda: TODAY)


def test_api_example(svc):
    row = svc.add_workout(RUN)
    assert row == Workout(row.id, TODAY, 'run', 30, 5.0, 300)
    assert svc.list_workouts(TODAY, TODAY, kind='run') == Page([row], 1)
    assert svc.delete_workout(row.id) is None
    assert svc.list_workouts(TODAY, TODAY) == Page([], 0)


def test_t2_workout_management(svc):
    sunday_walk = svc.add_workout(WorkoutInput(date(2026, 12, 13), 'walk', 20, 2.0, 80))
    monday_run = svc.add_workout(replace(RUN, day=MONDAY))
    gym = svc.add_workout(WorkoutInput(TODAY, 'gym', 40, None, 200))
    today_run = svc.add_workout(WorkoutInput(TODAY, 'run', 20, 3.0, 180))

    assert svc.list_workouts(MONDAY, TODAY, kind='run', page=1, size=1) == Page([today_run], 2)
    assert svc.list_workouts(MONDAY, TODAY, kind='run', page=2, size=1) == Page([monday_run], 2)
    cycle = svc.update_workout(today_run.id, WorkoutInput(TODAY, 'cycle', 20, 3.0, 180))
    assert cycle == replace(today_run, kind='cycle')
    assert svc.list_workouts(MONDAY, TODAY, kind='run') == Page([monday_run], 1)
    svc.delete_workout(cycle.id)
    assert svc.list_workouts(MONDAY, TODAY) == Page([gym, monday_run], 2)

    with pytest.raises(FitPulseError) as caught:
        svc.add_workout(replace(RUN, minutes=0))
    assert (caught.value.code, caught.value.field) == (INVALID_INPUT, 'minutes')
    assert svc.list_workouts() == Page([gym, monday_run, sunday_walk], 3)


def test_update_replaces_all_fields_and_moves_record(svc):
    row = svc.add_workout(RUN)
    updated = svc.update_workout(row.id, WorkoutInput(MONDAY, 'swim', 15, None, 0))
    assert updated == Workout(row.id, MONDAY, 'swim', 15, None, 0)
    assert svc.list_workouts(TODAY, TODAY) == Page([], 0)
    assert svc.list_workouts(MONDAY, MONDAY) == Page([updated], 1)


def test_duplicate_entries_order_and_filters(svc):
    first = svc.add_workout(RUN)
    second = svc.add_workout(RUN)
    earlier = svc.add_workout(replace(RUN, day=MONDAY))
    assert first.id < second.id < earlier.id
    assert svc.list_workouts() == Page([second, first, earlier], 3)
    assert svc.list_workouts(start=TODAY) == Page([second, first], 2)
    assert svc.list_workouts(end=MONDAY) == Page([earlier], 1)
    assert svc.list_workouts(TODAY, TODAY, kind='run', size=100) == Page([second, first], 2)
    assert svc.list_workouts(start=TODAY, page=5, size=1) == Page([], 2)


@pytest.mark.parametrize('operation', ['update', 'delete'])
def test_missing_record(svc, operation):
    with pytest.raises(FitPulseError, match='运动记录不存在或已被删除') as caught:
        if operation == 'update':
            svc.update_workout(99, RUN)
        else:
            svc.delete_workout(99)
    assert (caught.value.code, caught.value.field) == (NOT_FOUND, None)


@pytest.mark.parametrize(('field', 'value'), [
    ('day', date(2026, 12, 18)), ('day', datetime(2026, 12, 17)), ('day', '2026-12-17'),
    ('kind', 'yoga'), ('kind', ''), ('kind', []), ('kind', None),
    ('minutes', 0), ('minutes', -5), ('minutes', True), ('minutes', False), ('minutes', 30.5),
    ('km', -0.1), ('km', float('nan')), ('km', float('inf')), ('km', float('-inf')),
    ('km', True), ('km', False), ('km', '5'),
    ('kcal', -1), ('kcal', True), ('kcal', False), ('kcal', 10.5),
    (None, None),
])
def test_invalid_form_leaves_records_unchanged(svc, field, value):
    row = svc.add_workout(RUN)
    data = replace(RUN, **{field: value}) if field else value
    with pytest.raises(FitPulseError) as added:
        svc.add_workout(data)
    with pytest.raises(FitPulseError) as updated:
        svc.update_workout(row.id, data)
    for error in (added.value, updated.value):
        assert (error.code, error.field) == (INVALID_INPUT, field)
    assert svc.list_workouts() == Page([row], 1)


@pytest.mark.parametrize('km', [None, 0, 0.0, 5.25])
def test_valid_distance_and_zero_calories(svc, km):
    data = replace(RUN, minutes=1, km=km, kcal=0)
    row = svc.add_workout(data)
    updated = svc.update_workout(row.id, data)
    for result in (row, updated, svc.list_workouts().items[0]):
        assert result.kcal == 0
        assert result.km == km
        assert result.km is None or isinstance(result.km, float)


@pytest.mark.parametrize('bad_id', [True, False, '1', 1.0, None])
def test_invalid_id(svc, bad_id):
    row = svc.add_workout(RUN)
    with pytest.raises(FitPulseError) as updated:
        svc.update_workout(bad_id, RUN)
    with pytest.raises(FitPulseError) as deleted:
        svc.delete_workout(bad_id)
    for error in (updated.value, deleted.value):
        assert (error.code, error.field) == (INVALID_INPUT, 'id')
    assert svc.list_workouts() == Page([row], 1)


@pytest.mark.parametrize(('options', 'field'), [
    ({'start': TODAY, 'end': MONDAY}, 'start'),
    ({'start': datetime(2026, 12, 14)}, 'start'), ({'start': '2026-12-14'}, 'start'),
    ({'end': datetime(2026, 12, 17)}, 'end'), ({'end': 17}, 'end'),
    ({'kind': 'yoga'}, 'kind'), ({'kind': ''}, 'kind'), ({'kind': []}, 'kind'),
    ({'page': 0}, 'page'), ({'page': -1}, 'page'), ({'page': True}, 'page'),
    ({'page': 1.5}, 'page'), ({'size': 0}, 'size'), ({'size': 101}, 'size'),
    ({'size': False}, 'size'), ({'size': True}, 'size'), ({'size': 2.5}, 'size'),
])
def test_invalid_query(svc, options, field):
    with pytest.raises(FitPulseError) as caught:
        svc.list_workouts(**options)
    assert (caught.value.code, caught.value.field) == (INVALID_INPUT, field)


def test_t7_restart_preserves_missing_and_zero_distance(tmp_path):
    path = tmp_path / 'workouts.db'
    with Database(path) as db:
        svc = WorkoutService(db, lambda: TODAY)
        gym = svc.add_workout(WorkoutInput(TODAY, 'gym', 40, None, 200))
        walk = svc.add_workout(WorkoutInput(TODAY, 'walk', 10, 0.0, 0))
    with Database(path) as reopened:
        result = WorkoutService(reopened, lambda: TODAY).list_workouts(TODAY, TODAY)
        assert result == Page([walk, gym], 2)
        assert result.items[0].km == 0.0
        assert result.items[1].km is None


def test_closed_database_reports_storage_error():
    with Database(':memory:') as db:
        svc = WorkoutService(db, lambda: TODAY)
    with pytest.raises(FitPulseError, match='数据库读取失败，请检查存储位置后重试') as read:
        svc.list_workouts()
    with pytest.raises(FitPulseError) as write:
        svc.add_workout(RUN)
    assert read.value.code == write.value.code == STORAGE_ERROR
