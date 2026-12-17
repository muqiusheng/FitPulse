import sqlite3
from dataclasses import replace
from datetime import date, datetime

import pytest

from fitpulse.models import (
    INVALID_INPUT, NOT_FOUND, STORAGE_ERROR, FitPulseError, Meal, MealInput, Page,
)
from fitpulse.services.meals import MealService
from fitpulse.storage import Database

TODAY = date(2026, 12, 17)
YESTERDAY = date(2026, 12, 16)
EARLIER = date(2026, 12, 15)
TOMORROW = date(2026, 12, 18)
BREAD = MealInput(TODAY, 'breakfast', '面包', 2, '片', 300)


@pytest.fixture
def service():
    with Database(':memory:') as db:
        yield MealService(db, today_fn=lambda: TODAY)


def test_t3_daily_intake(service):
    breakfast = service.add_meal(BREAD)
    service.add_meal(MealInput(TODAY, 'lunch', '米饭', 1, '份', 500))
    service.add_meal(MealInput(TODAY, 'dinner', '面条', 1, '碗', 600))
    snack = service.add_meal(MealInput(TODAY, 'snack', '牛奶', 250, '毫升', 100))
    assert service.daily_intake(TODAY) == 1500

    assert service.delete_meal(snack.id) is None
    assert service.daily_intake(TODAY) == 1400
    updated = service.update_meal(breakfast.id, replace(BREAD, kcal=350))
    assert updated == replace(breakfast, kcal=350)
    assert service.daily_intake(TODAY) == 1450

    service.add_meal(MealInput(YESTERDAY, 'snack', '水', 1, '杯', 0))
    assert service.daily_intake(YESTERDAY) == 0
    assert service.daily_intake(EARLIER) is None


@pytest.mark.parametrize('keep_other', [False, True])
def test_move_meal_between_days(service, keep_other):
    previous = service.add_meal(replace(BREAD, day=YESTERDAY, kcal=200))
    original = service.add_meal(BREAD)
    other = service.add_meal(BREAD) if keep_other else None
    moved = service.update_meal(
        original.id, MealInput(YESTERDAY, 'lunch', ' 鸡蛋 ', 1.5, ' 个 ', 120),
    )
    assert moved == Meal(original.id, YESTERDAY, 'lunch', '鸡蛋', 1.5, '个', 120)
    assert service.daily_intake(TODAY) == (300 if keep_other else None)
    assert service.daily_intake(YESTERDAY) == 320
    assert service.list_meals(TODAY, TODAY) == (Page([other], 1) if keep_other else Page([], 0))
    assert service.list_meals(YESTERDAY, YESTERDAY) == Page([moved, previous], 2)


def test_duplicate_food_and_full_day_sum_across_pages(service):
    rows = [service.add_meal(BREAD) for _ in range(21)]
    assert len({row.id for row in rows}) == 21
    assert service.list_meals() == Page(rows[:0:-1], 21)
    assert service.list_meals(page=2) == Page([rows[0]], 21)
    assert service.daily_intake(TODAY) == 6300


def test_filter_and_paginate(service):
    first = service.add_meal(BREAD)
    old = service.add_meal(replace(BREAD, day=EARLIER))
    middle = service.add_meal(replace(BREAD, day=YESTERDAY))
    last = service.add_meal(replace(BREAD, slot='lunch'))
    assert service.list_meals(size=100) == Page([last, first, middle, old], 4)
    assert service.list_meals(TODAY, TODAY) == Page([last, first], 2)
    assert service.list_meals(EARLIER, YESTERDAY) == Page([middle, old], 2)
    assert service.list_meals(start=YESTERDAY) == Page([last, first, middle], 3)
    assert service.list_meals(end=YESTERDAY) == Page([middle, old], 2)
    assert service.list_meals(slot='breakfast') == Page([first, middle, old], 3)
    filters = dict(start=YESTERDAY, end=TODAY, slot='breakfast', size=1)
    assert service.list_meals(**filters) == Page([first], 2)
    assert service.list_meals(page=2, **filters) == Page([middle], 2)
    assert service.list_meals(page=3, **filters) == Page([], 2)
    assert service.list_meals(start=TOMORROW) == Page([], 0)
    assert service.daily_intake(TOMORROW) is None


def test_trim_and_normalize_quantity(service):
    saved = service.add_meal(replace(BREAD, food="  O'Brien 面包 ", unit=' 片\t'))
    assert saved == Meal(saved.id, TODAY, 'breakfast', "O'Brien 面包", 2.0, '片', 300)
    assert type(saved.quantity) is float
    assert service.list_meals() == Page([saved], 1)


@pytest.mark.parametrize('field,value', [
    (None, None),
    ('day', TOMORROW), ('day', datetime(2026, 12, 16)), ('day', '2026-12-17'),
    ('slot', 'brunch'), ('slot', []), ('slot', None),
    ('food', ' \t'), ('food', 1), ('unit', '\n '), ('unit', None),
    ('quantity', 10**400), ('quantity', 0), ('quantity', -1), ('quantity', float('nan')),
    ('quantity', float('inf')), ('quantity', True), ('quantity', '1'),
    ('kcal', -1), ('kcal', 1.0), ('kcal', False),
])
def test_invalid_writes_leave_record_unchanged(service, field, value):
    saved = service.add_meal(BREAD)
    data = replace(BREAD, **{field: value}) if field else value
    for write in (service.add_meal, lambda data: service.update_meal(saved.id, data)):
        with pytest.raises(FitPulseError) as caught:
            write(data)
        assert caught.value.code == INVALID_INPUT
        assert caught.value.field == field
    assert service.list_meals() == Page([saved], 1)


@pytest.mark.parametrize('record_id,code,field', [
    (True, INVALID_INPUT, 'id'), (1.0, INVALID_INPUT, 'id'), ('1', INVALID_INPUT, 'id'),
    (999, NOT_FOUND, None),
])
def test_invalid_or_missing_id(service, record_id, code, field):
    saved = service.add_meal(BREAD)
    for write in (service.delete_meal, lambda key: service.update_meal(key, BREAD)):
        with pytest.raises(FitPulseError) as caught:
            write(record_id)
        assert caught.value.code == code
        assert caught.value.field == field
        if code == NOT_FOUND:
            assert caught.value.message == '饮食记录不存在或已被删除'
    assert service.list_meals() == Page([saved], 1)


@pytest.mark.parametrize('day', [datetime(2026, 12, 17), '2026-12-17', None])
def test_invalid_intake_day(service, day):
    with pytest.raises(FitPulseError) as caught:
        service.daily_intake(day)
    assert (caught.value.code, caught.value.field) == (INVALID_INPUT, 'day')


@pytest.mark.parametrize('field,value', [
    ('start', datetime(2026, 12, 17)), ('end', datetime(2026, 12, 17)),
    ('start', '2026-12-16'), ('end', 17), ('slot', 'other'), ('slot', []),
    ('page', 0), ('page', True), ('page', 1.0),
    ('size', 0), ('size', 101), ('size', True), ('size', 1.0),
])
def test_invalid_filters(service, field, value):
    with pytest.raises(FitPulseError) as caught:
        service.list_meals(**{field: value})
    assert (caught.value.code, caught.value.field) == (INVALID_INPUT, field)


def test_reversed_dates(service):
    with pytest.raises(FitPulseError, match='开始日期不能晚于结束日期') as caught:
        service.list_meals(TODAY, YESTERDAY)
    assert (caught.value.code, caught.value.field) == (INVALID_INPUT, 'start')


def test_read_errors_are_translated():
    with Database(':memory:') as db:
        service = MealService(db, today_fn=lambda: TODAY)
    for read in (service.list_meals, lambda: service.daily_intake(TODAY)):
        with pytest.raises(FitPulseError, match='读取饮食记录失败，请检查存储位置后重试') as caught:
            read()
        assert caught.value.code == STORAGE_ERROR
        assert isinstance(caught.value.__cause__, sqlite3.Error)


def test_restart(tmp_path):
    path = tmp_path / 'meals.db'
    with Database(path) as db:
        service = MealService(db, today_fn=lambda: TODAY)
        bread = service.add_meal(BREAD)
        milk = service.add_meal(MealInput(TODAY, 'snack', '牛奶', 250, '毫升', 100))
    with Database(path) as reopened:
        service = MealService(reopened, today_fn=lambda: TODAY)
        assert service.list_meals() == Page([milk, bread], 2)
        assert service.daily_intake(TODAY) == 400
