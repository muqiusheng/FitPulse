import sqlite3
from dataclasses import FrozenInstanceError
from datetime import date
from pathlib import Path

import pytest

from fitpulse import INVALID_INPUT, Database, FitPulseError, Goals, Page, Weight
from fitpulse.storage import default_db_path


def test_readonly_records_and_page():
    weight = Weight(date(2026, 12, 17), 75.5)
    page = Page[Weight](items=[weight], total=12)
    assert page.items == [weight]
    assert page.total == 12
    assert Goals() == Goals(None, None, None, None)
    with pytest.raises(FrozenInstanceError):
        weight.kg = 80.0
    with pytest.raises(FrozenInstanceError):
        page.total = 1


def test_error_attributes():
    error = FitPulseError(INVALID_INPUT, '时长必须为正整数', 'minutes')
    assert error.code == 'INVALID_INPUT'
    assert error.message == str(error) == '时长必须为正整数'
    assert error.field == 'minutes'
    assert FitPulseError(INVALID_INPUT, '输入无效').field is None


def test_default_db_path():
    assert default_db_path() == Path(__file__).resolve().parents[1] / 'data' / 'fitpulse.db'


def test_empty_database(tmp_path):
    path = tmp_path / 'nested' / 'data' / 'fitpulse.db'
    with Database(str(path)) as db:
        assert db.path == path
        assert path.is_file()
        rows = db.connection.execute(
            "SELECT type, name FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'"
        ).fetchall()
        assert {row['name'] for row in rows if row['type'] == 'table'} == {
            'profile', 'weights', 'workouts', 'meals', 'goals',
        }
        assert {row['name'] for row in rows if row['type'] == 'index'} == {
            'ix_workouts_day', 'ix_workouts_kind_day', 'ix_meals_day_slot',
        }
        assert db.integrity_check() is True
    db.close()
    with pytest.raises(sqlite3.ProgrammingError):
        db.connection.execute('SELECT 1')


def test_commit_survives_reinitialization_and_restart(tmp_path):
    path = tmp_path / 'fitpulse.db'
    with Database(path) as db:
        with db.transaction() as connection:
            assert connection.in_transaction
            connection.execute('INSERT INTO weights VALUES (?, ?)', ('2026-12-17', 75.5))
        assert not connection.in_transaction
        db.initialize()
        assert connection.execute('SELECT kg FROM weights').fetchone()['kg'] == 75.5
    with Database(path) as reopened:
        rows = reopened.connection.execute('SELECT day, kg FROM weights').fetchall()
        assert [tuple(row) for row in rows] == [('2026-12-17', 75.5)]


def test_exception_rolls_back(tmp_path):
    with Database(tmp_path / 'rollback.db') as db:
        with pytest.raises(RuntimeError, match='取消保存'):
            with db.transaction() as connection:
                connection.execute('INSERT INTO weights VALUES (?, ?)', ('2026-12-17', 75))
                raise RuntimeError('取消保存')
        assert not db.connection.in_transaction
        assert db.connection.execute('SELECT * FROM weights').fetchall() == []


def test_business_error_is_preserved():
    error = FitPulseError(INVALID_INPUT, '体重必须为正数', 'kg')
    with Database(':memory:') as db:
        assert db.path == ':memory:'
        with pytest.raises(FitPulseError) as caught:
            with db.transaction() as connection:
                connection.execute('INSERT INTO weights VALUES (?, ?)', ('2026-12-17', 75))
                raise error
        assert caught.value is error
        assert caught.value.code == 'INVALID_INPUT'
        assert caught.value.field == 'kg'
        assert db.connection.execute('SELECT * FROM weights').fetchall() == []


def test_nested_operations_cannot_commit_outer_transaction():
    with Database(':memory:') as db:
        with pytest.raises(RuntimeError, match='取消保存'):
            with db.transaction() as connection:
                connection.execute('INSERT INTO weights VALUES (?, ?)', ('2026-12-17', 75))
                with pytest.raises(FitPulseError, match='嵌套'):
                    with db.transaction():
                        pytest.fail('不应进入嵌套事务')
                with pytest.raises(FitPulseError, match='初始化'):
                    db.initialize()
                assert connection.in_transaction
                assert connection.execute('SELECT kg FROM weights').fetchone()[0] == 75
                raise RuntimeError('取消保存')
        assert db.connection.execute('SELECT * FROM weights').fetchall() == []


@pytest.mark.parametrize('minutes', ['abc', 0, -1])
def test_strict_type_and_minutes_check_roll_back_prior_write(tmp_path, minutes):
    with Database(tmp_path / 'workouts.db') as db:
        with pytest.raises(FitPulseError) as caught:
            with db.transaction() as connection:
                connection.execute('INSERT INTO weights VALUES (?, ?)', ('2026-12-17', 75))
                connection.execute(
                    'INSERT INTO workouts(day, kind, minutes, kcal) VALUES (?, ?, ?, ?)',
                    ('2026-12-17', 'run', minutes, 300),
                )
        assert caught.value.code == 'STORAGE_ERROR'
        assert isinstance(caught.value.__cause__, sqlite3.IntegrityError)
        assert db.connection.execute('SELECT * FROM weights').fetchall() == []
        assert db.connection.execute('SELECT * FROM workouts').fetchall() == []


@pytest.mark.parametrize('pair', [(70, None), (None, 75)])
def test_goals_require_paired_weights(pair):
    with Database(':memory:') as db:
        with db.transaction() as connection:
            connection.execute('INSERT INTO goals(id) VALUES (1)')
        update = 'UPDATE goals SET target_kg = ?, baseline_kg = ? WHERE id = 1'
        with pytest.raises(FitPulseError) as caught:
            with db.transaction() as connection:
                connection.execute(update, pair)
        assert caught.value.code == 'STORAGE_ERROR'
        assert isinstance(caught.value.__cause__, sqlite3.IntegrityError)
        with db.transaction() as connection:
            connection.execute(update, (70, 75))
        row = db.connection.execute('SELECT target_kg, baseline_kg FROM goals').fetchone()
        assert tuple(row) == (70, 75)


def test_parent_is_a_file(tmp_path):
    blocked = tmp_path / 'blocked'
    blocked.touch()
    with pytest.raises(FitPulseError) as caught:
        Database(blocked / 'fitpulse.db')
    assert caught.value.code == 'STORAGE_ERROR'
    assert isinstance(caught.value.__cause__, OSError)


def test_missing_schema(tmp_path):
    with pytest.raises(FitPulseError) as caught:
        Database(tmp_path / 'empty.db', schema_path=tmp_path / 'missing.sql')
    assert caught.value.code == 'STORAGE_ERROR'
    assert caught.value.message == '数据库初始化失败，请检查存储位置后重试'
    assert isinstance(caught.value.__cause__, FileNotFoundError)


def test_invalid_schema_rolls_back(tmp_path):
    schema = tmp_path / 'schema.sql'
    schema.write_text('BEGIN; CREATE TABLE partial(id INTEGER); INVALID; COMMIT;', encoding='utf-8')
    path = tmp_path / 'invalid.db'
    with pytest.raises(FitPulseError) as caught:
        Database(path, schema_path=schema)
    assert caught.value.code == 'STORAGE_ERROR'
    assert isinstance(caught.value.__cause__, sqlite3.Error)
    with Database(path) as db:
        assert db.connection.execute(
            'SELECT name FROM sqlite_schema WHERE name = ?', ('partial',)
        ).fetchone() is None


def test_old_sqlite_is_rejected(monkeypatch):
    monkeypatch.setattr(sqlite3, 'sqlite_version_info', (3, 36, 0))
    with pytest.raises(FitPulseError) as caught:
        Database(':memory:')
    assert caught.value.code == 'STORAGE_ERROR'
