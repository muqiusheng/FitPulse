from datetime import date, datetime

import pytest

from fitpulse.models import (
    DUPLICATE_DAY, INVALID_INPUT, NOT_FOUND, STORAGE_ERROR, WEIGHT_REQUIRED,
    FitPulseError, Page, Profile, Weight,
)
from fitpulse.services.profile_weight import ProfileWeightService
from fitpulse.storage import Database

TODAY = date(2026, 12, 17)
FIRST = date(2026, 12, 13)
MIDDLE = date(2026, 12, 15)


@pytest.fixture
def service():
    with Database(':memory:') as db:
        yield ProfileWeightService(db, lambda: TODAY)


def test_first_profile_requires_weight(service):
    assert service.get_profile() is None
    with pytest.raises(FitPulseError) as caught:
        service.save_profile(22, 180, '规律运动')
    assert caught.value.code == WEIGHT_REQUIRED
    assert caught.value.field == 'today_kg'
    assert service.get_profile() is None


def test_profile_with_today_weight_and_confirmation(service):
    original = service.save_profile(22, 180, ' 规律运动 ', today_kg=80)
    assert original == service.get_profile()
    assert original.goal_text == '规律运动'
    assert original.latest == Weight(TODAY, 80.0)
    with pytest.raises(FitPulseError) as caught:
        service.save_profile(23, 175, '跑步', today_kg=79, replace_today_weight=False)
    assert caught.value.code == DUPLICATE_DAY
    assert caught.value.field == 'today_kg'
    assert caught.value.message == '2026-12-17 已有体重记录（80.0 kg），是否覆盖为 79.0 kg？'
    assert service.get_profile() == original
    updated = service.save_profile(23, 175, '跑步', today_kg=79, replace_today_weight=True)
    assert updated == Profile(23, 175, '跑步', Weight(TODAY, 79.0), pytest.approx(25.795918367))
    assert service.get_profile() == updated


def test_t1_height_change_recalculates_bmi_without_changing_weights(service):
    assert service.save_weight(FIRST, 81) == Weight(FIRST, 81.0)
    assert service.save_profile(22, 180, '规律运动').latest == Weight(FIRST, 81.0)
    service.save_weight(TODAY, 80)
    profile = service.get_profile()
    assert profile.latest == Weight(TODAY, 80.0)
    assert profile.bmi == pytest.approx(24.6913580247)
    assert round(profile.bmi, 1) == 24.7
    updated = service.save_profile(22, 175, '规律运动', today_kg=None)
    assert round(updated.bmi, 1) == 26.1
    assert service.list_weights() == Page([Weight(TODAY, 80), Weight(FIRST, 81)], 2)


def test_t4_backfill_and_replace(service):
    service.save_weight(FIRST, 81)
    service.save_profile(22, 180, '规律运动', today_kg=80)
    service.save_weight(MIDDLE, 80.5)
    assert service.get_profile().latest == Weight(TODAY, 80)
    with pytest.raises(FitPulseError) as caught:
        service.save_weight(TODAY, 79.5, replace=False)
    assert caught.value.code == DUPLICATE_DAY
    assert caught.value.field == 'day'
    assert caught.value.message == '2026-12-17 已有体重记录（80.0 kg），是否覆盖为 79.5 kg？'
    assert service.get_profile().latest == Weight(TODAY, 80)
    assert service.save_weight(TODAY, 79.5, replace=True) == Weight(TODAY, 79.5)
    assert service.get_profile().latest == Weight(TODAY, 79.5)
    assert service.list_weights().total == 3
    assert service.list_weight_series() == [
        Weight(FIRST, 81), Weight(MIDDLE, 80.5), Weight(TODAY, 79.5),
    ]


def test_delete_weights_keeps_profile(service):
    service.save_weight(FIRST, 81)
    service.save_profile(22, 180, '规律运动', today_kg=80)
    assert service.delete_weight(TODAY) is None
    assert service.get_profile().latest == Weight(FIRST, 81)
    service.delete_weight(FIRST)
    assert service.get_profile() == Profile(22, 180, '规律运动', None, None)
    assert service.list_weight_series() == []
    assert service.save_profile(23, 175, '跑步') == Profile(23, 175, '跑步', None, None)
    with pytest.raises(FitPulseError) as caught:
        service.delete_weight(FIRST)
    assert caught.value.code == NOT_FOUND
    assert caught.value.field == 'day'
    assert caught.value.message == '未找到 2026-12-13 的体重记录'


def assert_invalid(error, field):
    assert error.code == INVALID_INPUT
    assert error.field == field


BAD_NUMBERS = [0, -1, float('nan'), float('inf'), float('-inf'), True, '80']


@pytest.mark.parametrize('field, values', [
    ('age', [0, -1, 22.0, True, '22']),
    ('height_cm', BAD_NUMBERS + [None]),
    ('goal_text', ['', ' \t\n', None, 1]),
    ('today_kg', BAD_NUMBERS),
    ('replace_today_weight', [0, 1, None]),
])
def test_invalid_profile_fields(service, field, values):
    for value in values:
        data = dict(age=22, height_cm=180, goal_text='规律运动', today_kg=80)
        data[field] = value
        with pytest.raises(FitPulseError) as caught:
            service.save_profile(**data)
        assert_invalid(caught.value, field)
    assert service.get_profile() is None
    assert service.list_weights().total == 0


@pytest.mark.parametrize('kg', BAD_NUMBERS + [None])
def test_invalid_weight(service, kg):
    with pytest.raises(FitPulseError) as caught:
        service.save_weight(TODAY, kg)
    assert_invalid(caught.value, 'kg')


def test_invalid_replace(service):
    with pytest.raises(FitPulseError) as caught:
        service.save_weight(TODAY, 80, replace=1)
    assert_invalid(caught.value, 'replace')


@pytest.mark.parametrize('day', [datetime(2026, 12, 17), '2026-12-17', None])
def test_invalid_measurement_date(service, day):
    for method, args in [(service.save_weight, (day, 80)), (service.delete_weight, (day,))]:
        with pytest.raises(FitPulseError) as caught:
            method(*args)
        assert_invalid(caught.value, 'day')
        assert caught.value.message == '日期格式无效'


def test_future_measurement(service):
    with pytest.raises(FitPulseError) as caught:
        service.save_weight(date(2026, 12, 18), 80)
    assert_invalid(caught.value, 'day')
    assert caught.value.message == '记录日期不能晚于今天'


@pytest.mark.parametrize('kwargs, field', [
    ({'start': datetime(2026, 12, 13)}, 'start'),
    ({'end': datetime(2026, 12, 17)}, 'end'),
    ({'start': '2026-12-13'}, 'start'),
    ({'end': False}, 'end'),
    ({'start': TODAY, 'end': FIRST}, 'start'),
])
def test_invalid_range(service, kwargs, field):
    for query in (service.list_weights, service.list_weight_series):
        with pytest.raises(FitPulseError) as caught:
            query(**kwargs)
        assert_invalid(caught.value, field)


@pytest.mark.parametrize('field, value', [
    ('page', 0), ('page', -1), ('page', True), ('page', 1.0),
    ('size', 0), ('size', 101), ('size', True), ('size', 1.0),
])
def test_invalid_pagination(service, field, value):
    with pytest.raises(FitPulseError) as caught:
        service.list_weights(**{field: value})
    assert_invalid(caught.value, field)


def test_inclusive_filters_and_pagination(service):
    first = service.save_weight(FIRST, 81)
    last = service.save_weight(TODAY, 80)
    middle = service.save_weight(MIDDLE, 80.5)
    assert service.list_weights(MIDDLE, TODAY) == Page([last, middle], 2)
    assert service.list_weights(start=MIDDLE, page=2, size=1) == Page([middle], 2)
    assert service.list_weights(end=MIDDLE, page=3, size=1) == Page([], 2)
    assert service.list_weights(page=2, size=2) == Page([first], 3)
    assert service.list_weights(MIDDLE, MIDDLE, size=100) == Page([middle], 1)
    assert service.list_weight_series(FIRST, MIDDLE) == [first, middle]
    assert service.list_weight_series(start=MIDDLE) == [middle, last]
    assert service.list_weight_series(end=FIRST) == [first]
    assert service.list_weight_series(TODAY, TODAY) == [last]


def test_profile_write_failure_rolls_back_weight():
    with Database(':memory:') as db:
        service = ProfileWeightService(db, lambda: TODAY)
        db.connection.execute(
            "CREATE TRIGGER reject_profile BEFORE INSERT ON profile "
            "BEGIN SELECT RAISE(ABORT, '拒绝写入'); END"
        )
        with pytest.raises(FitPulseError) as caught:
            service.save_profile(22, 180, '规律运动', today_kg=80)
        assert caught.value.code == STORAGE_ERROR
        assert service.get_profile() is None
        assert service.list_weight_series() == []


def test_read_errors():
    with Database(':memory:') as db:
        service = ProfileWeightService(db, lambda: TODAY)
    for query in (service.get_profile, service.list_weights, service.list_weight_series):
        with pytest.raises(FitPulseError) as caught:
            query()
        assert caught.value.code == STORAGE_ERROR
        assert caught.value.message == '数据库读取失败，请检查存储位置后重试'


def test_profile_and_history_survive_restart(tmp_path):
    path = tmp_path / 'fitpulse.db'
    with Database(path) as db:
        service = ProfileWeightService(db, lambda: TODAY)
        service.save_weight(FIRST, 81)
        saved = service.save_profile(22, 180, '规律运动', today_kg=80)
    with Database(path) as db:
        reopened = ProfileWeightService(db, lambda: TODAY)
        profile = reopened.get_profile()
        assert profile == saved
        assert profile.latest == Weight(TODAY, 80)
        assert profile.bmi == pytest.approx(24.6913580247)
        assert reopened.list_weight_series() == [Weight(FIRST, 81), Weight(TODAY, 80)]
