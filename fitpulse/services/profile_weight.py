import sqlite3
from collections.abc import Callable
from datetime import date, datetime
from math import isfinite

from fitpulse.models import (
    DUPLICATE_DAY, INVALID_INPUT, NOT_FOUND, STORAGE_ERROR, WEIGHT_REQUIRED,
    FitPulseError, Page, Profile, Weight,
)
from fitpulse.storage import Database

_READ_ERROR = '数据库读取失败，请检查存储位置后重试'


def _positive_int(value: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _positive_number(value: float) -> bool:
    return (
        isinstance(value, (int, float)) and not isinstance(value, bool)
        and isfinite(value) and value > 0
    )


def _check_date(day: date, field: str) -> None:
    if not isinstance(day, date) or isinstance(day, datetime):
        raise FitPulseError(INVALID_INPUT, '日期格式无效', field=field)


def _date_bounds(start: date | None, end: date | None) -> tuple[str, str]:
    if start is not None:
        _check_date(start, 'start')
    if end is not None:
        _check_date(end, 'end')
    if start is not None and end is not None and start > end:
        raise FitPulseError(INVALID_INPUT, '开始日期不能晚于结束日期', field='start')
    return (start or date.min).isoformat(), (end or date.max).isoformat()


def _weight(row: sqlite3.Row) -> Weight:
    return Weight(day=date.fromisoformat(row['day']), kg=float(row['kg']))


class ProfileWeightService:
    def __init__(self, db: Database, today_fn: Callable[[], date] = date.today) -> None:
        self._db = db
        self._today_fn = today_fn

    def get_profile(self) -> Profile | None:
        conn = self._db.connection
        try:
            row = conn.execute(
                'SELECT age, height_cm, goal_text FROM profile WHERE id = 1'
            ).fetchone()
            if row is None:
                return None
            last = conn.execute('SELECT day, kg FROM weights ORDER BY day DESC LIMIT 1').fetchone()
        except sqlite3.Error as exc:
            raise FitPulseError(STORAGE_ERROR, _READ_ERROR) from exc

        height_cm = float(row['height_cm'])
        latest = _weight(last) if last else None
        bmi = latest.kg / ((height_cm / 100.0) ** 2) if latest else None
        return Profile(age=row['age'], height_cm=height_cm, goal_text=row['goal_text'],
                       latest=latest, bmi=bmi)

    def save_profile(
        self, age: int, height_cm: float, goal_text: str, *,
        today_kg: float | None = None, replace_today_weight: bool = False,
    ) -> Profile:
        if not _positive_int(age):
            raise FitPulseError(INVALID_INPUT, '年龄请填写正整数', field='age')
        if not _positive_number(height_cm):
            raise FitPulseError(INVALID_INPUT, '身高请填写大于 0 的数字（厘米）', field='height_cm')
        if not isinstance(goal_text, str) or not goal_text.strip():
            raise FitPulseError(INVALID_INPUT, '请填写健身目标说明', field='goal_text')
        if today_kg is not None and not _positive_number(today_kg):
            raise FitPulseError(INVALID_INPUT, '今日体重请填写大于 0 的数字（千克）', field='today_kg')
        if not isinstance(replace_today_weight, bool):
            raise FitPulseError(INVALID_INPUT, '覆盖参数类型无效', field='replace_today_weight')

        with self._db.transaction() as conn:
            profile = conn.execute('SELECT 1 FROM profile WHERE id = 1').fetchone()
            weight = conn.execute('SELECT 1 FROM weights LIMIT 1').fetchone()
            if profile is None and weight is None and today_kg is None:
                raise FitPulseError(WEIGHT_REQUIRED, '请先录入体重或填写今日体重', field='today_kg')
            if today_kg is not None:
                self._write_weight(conn, self._today_fn(), today_kg, replace_today_weight, 'today_kg')
            conn.execute(
                'INSERT INTO profile (id, age, height_cm, goal_text) VALUES (1, ?, ?, ?) '
                'ON CONFLICT(id) DO UPDATE SET age = excluded.age, '
                'height_cm = excluded.height_cm, goal_text = excluded.goal_text',
                (age, float(height_cm), goal_text.strip()),
            )
            saved = self.get_profile()
            assert saved is not None
            return saved

    @staticmethod
    def _write_weight(
        conn: sqlite3.Connection, day: date, kg: float, replace: bool, field: str,
    ) -> Weight:
        day_str = day.isoformat()
        kg = float(kg)
        old = conn.execute('SELECT kg FROM weights WHERE day = ?', (day_str,)).fetchone()
        if old is None:
            conn.execute('INSERT INTO weights (day, kg) VALUES (?, ?)', (day_str, kg))
        elif replace:
            conn.execute('UPDATE weights SET kg = ? WHERE day = ?', (kg, day_str))
        else:
            old_kg = float(old['kg'])
            raise FitPulseError(
                DUPLICATE_DAY, f'{day_str} 已有体重记录（{old_kg:.1f} kg），是否覆盖为 {kg:.1f} kg？',
                field=field,
            )
        return Weight(day=day, kg=kg)

    def save_weight(self, day: date, kg: float, *, replace: bool = False) -> Weight:
        _check_date(day, 'day')
        if day > self._today_fn():
            raise FitPulseError(INVALID_INPUT, '记录日期不能晚于今天', field='day')
        if not _positive_number(kg):
            raise FitPulseError(INVALID_INPUT, '体重请填写大于 0 的数字（千克）', field='kg')
        if not isinstance(replace, bool):
            raise FitPulseError(INVALID_INPUT, '覆盖参数类型无效', field='replace')
        with self._db.transaction() as conn:
            return self._write_weight(conn, day, kg, replace, 'day')

    def list_weights(
        self, start: date | None = None, end: date | None = None, *,
        page: int = 1, size: int = 20,
    ) -> Page[Weight]:
        bounds = _date_bounds(start, end)
        if not _positive_int(page):
            raise FitPulseError(INVALID_INPUT, '页码请填写正整数', field='page')
        if not _positive_int(size) or size > 100:
            raise FitPulseError(INVALID_INPUT, '每页条数请填写 1 至 100 的整数', field='size')
        conn = self._db.connection
        try:
            total = conn.execute(
                'SELECT COUNT(*) FROM weights WHERE day BETWEEN ? AND ?', bounds
            ).fetchone()[0]
            offset = (page - 1) * size
            if offset >= total:
                return Page(items=[], total=total)
            rows = conn.execute(
                'SELECT day, kg FROM weights WHERE day BETWEEN ? AND ? '
                'ORDER BY day DESC LIMIT ? OFFSET ?', (*bounds, size, offset),
            )
            return Page(items=[_weight(row) for row in rows], total=total)
        except sqlite3.Error as exc:
            raise FitPulseError(STORAGE_ERROR, _READ_ERROR) from exc

    def list_weight_series(
        self, start: date | None = None, end: date | None = None,
    ) -> list[Weight]:
        bounds = _date_bounds(start, end)
        try:
            rows = self._db.connection.execute(
                'SELECT day, kg FROM weights WHERE day BETWEEN ? AND ? ORDER BY day ASC',
                bounds,
            )
            return [_weight(row) for row in rows]
        except sqlite3.Error as exc:
            raise FitPulseError(STORAGE_ERROR, _READ_ERROR) from exc

    def delete_weight(self, day: date) -> None:
        _check_date(day, 'day')
        with self._db.transaction() as conn:
            result = conn.execute('DELETE FROM weights WHERE day = ?', (day.isoformat(),))
            if result.rowcount == 0:
                raise FitPulseError(NOT_FOUND, f'未找到 {day.isoformat()} 的体重记录', field='day')
