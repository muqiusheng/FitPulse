import math
import sqlite3
import sys
from collections.abc import Callable
from datetime import date, datetime

from ..models import (
    INVALID_INPUT, KIND_LABELS, NOT_FOUND, STORAGE_ERROR,
    FitPulseError, Kind, Page, Workout, WorkoutInput,
)
from ..storage import Database


def _is_integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_date(value: object) -> bool:
    return isinstance(value, date) and not isinstance(value, datetime)


def _check_kind(kind: Kind) -> None:
    if not isinstance(kind, str) or kind not in KIND_LABELS:
        raise FitPulseError(INVALID_INPUT, '请选择有效的运动类型', 'kind')


def _check_id(id: int) -> None:
    if not _is_integer(id):
        raise FitPulseError(INVALID_INPUT, '运动记录编号无效', 'id')


class WorkoutService:
    def __init__(self, db: Database, today_fn: Callable[[], date] = date.today) -> None:
        self.db = db
        self._today_fn = today_fn

    def _validate(self, data: WorkoutInput) -> WorkoutInput:
        if not isinstance(data, WorkoutInput):
            raise FitPulseError(INVALID_INPUT, '运动记录数据无效')
        if not _is_date(data.day):
            raise FitPulseError(INVALID_INPUT, '请选择有效的运动日期', 'day')
        if data.day > self._today_fn():
            raise FitPulseError(INVALID_INPUT, '运动日期不能晚于今天', 'day')
        _check_kind(data.kind)
        if not _is_integer(data.minutes) or data.minutes <= 0:
            raise FitPulseError(INVALID_INPUT, '运动时长请填写正整数分钟', 'minutes')
        km = data.km
        if km is not None:
            if (
                isinstance(km, bool) or not isinstance(km, (int, float))
                or km < 0 or km > sys.float_info.max or not math.isfinite(km)
            ):
                raise FitPulseError(INVALID_INPUT, '运动距离请填写不小于 0 的有效数字', 'km')
            km = float(km)
        if not _is_integer(data.kcal) or data.kcal < 0:
            raise FitPulseError(INVALID_INPUT, '消耗热量请填写不小于 0 的整数千卡', 'kcal')
        return WorkoutInput(data.day, data.kind, data.minutes, km, data.kcal)

    def add_workout(self, data: WorkoutInput) -> Workout:
        data = self._validate(data)
        with self.db.transaction() as conn:
            cursor = conn.execute(
                'INSERT INTO workouts (day, kind, minutes, km, kcal) VALUES (?, ?, ?, ?, ?)',
                (data.day.isoformat(), data.kind, data.minutes, data.km, data.kcal),
            )
        return Workout(cursor.lastrowid, data.day, data.kind, data.minutes, data.km, data.kcal)

    def update_workout(self, id: int, data: WorkoutInput) -> Workout:
        _check_id(id)
        data = self._validate(data)
        with self.db.transaction() as conn:
            cursor = conn.execute(
                'UPDATE workouts SET day = ?, kind = ?, minutes = ?, km = ?, kcal = ? WHERE id = ?',
                (data.day.isoformat(), data.kind, data.minutes, data.km, data.kcal, id),
            )
            if cursor.rowcount == 0:
                raise FitPulseError(NOT_FOUND, '运动记录不存在或已被删除')
        return Workout(id, data.day, data.kind, data.minutes, data.km, data.kcal)

    def delete_workout(self, id: int) -> None:
        _check_id(id)
        with self.db.transaction() as conn:
            cursor = conn.execute('DELETE FROM workouts WHERE id = ?', (id,))
            if cursor.rowcount == 0:
                raise FitPulseError(NOT_FOUND, '运动记录不存在或已被删除')

    def list_workouts(
        self, start: date | None = None, end: date | None = None, *,
        kind: Kind | None = None, page: int = 1, size: int = 20,
    ) -> Page[Workout]:
        if start is not None and not _is_date(start):
            raise FitPulseError(INVALID_INPUT, '请选择有效的开始日期', 'start')
        if end is not None and not _is_date(end):
            raise FitPulseError(INVALID_INPUT, '请选择有效的结束日期', 'end')
        if start is not None and end is not None and start > end:
            raise FitPulseError(INVALID_INPUT, '开始日期不能晚于结束日期', 'start')
        if kind is not None:
            _check_kind(kind)
        if not _is_integer(page) or page < 1:
            raise FitPulseError(INVALID_INPUT, '页码请填写正整数', 'page')
        if not _is_integer(size) or not 1 <= size <= 100:
            raise FitPulseError(INVALID_INPUT, '每页条数请填写 1 到 100 之间的整数', 'size')

        conditions = []
        params = []
        if start is not None:
            conditions.append('day >= ?')
            params.append(start.isoformat())
        if end is not None:
            conditions.append('day <= ?')
            params.append(end.isoformat())
        if kind is not None:
            conditions.append('kind = ?')
            params.append(kind)
        where = ' WHERE ' + ' AND '.join(conditions) if conditions else ''
        try:
            conn = self.db.connection
            total = conn.execute('SELECT COUNT(*) FROM workouts' + where, params).fetchone()[0]
            offset = (page - 1) * size
            if offset >= total:
                return Page(items=[], total=total)
            rows = conn.execute(
                'SELECT id, day, kind, minutes, km, kcal FROM workouts' + where
                + ' ORDER BY day DESC, id DESC LIMIT ? OFFSET ?',
                [*params, size, offset],
            )
            items = [
                Workout(
                    id=row['id'], day=date.fromisoformat(row['day']), kind=row['kind'],
                    minutes=row['minutes'], km=row['km'], kcal=row['kcal'],
                )
                for row in rows
            ]
            return Page(items=items, total=total)
        except sqlite3.Error as exc:
            raise FitPulseError(STORAGE_ERROR, '数据库读取失败，请检查存储位置后重试') from exc
