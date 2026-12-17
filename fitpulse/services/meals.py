import math
import sqlite3
import sys
from collections.abc import Callable
from datetime import date, datetime

from fitpulse.models import (
    INVALID_INPUT, NOT_FOUND, SLOT_LABELS, STORAGE_ERROR,
    FitPulseError, Meal, MealInput, Page, Slot,
)
from fitpulse.storage import Database

_COLUMNS = 'id, day, slot, food, quantity, unit, kcal'
_READ_ERROR = '读取饮食记录失败，请检查存储位置后重试'
_MISSING = '饮食记录不存在或已被删除'


def _check_date(value: date, field: str) -> None:
    if not isinstance(value, date) or isinstance(value, datetime):
        raise FitPulseError(INVALID_INPUT, '请填写有效日期，不包含时间', field=field)


def _check_slot(slot: Slot) -> None:
    if not isinstance(slot, str) or slot not in SLOT_LABELS:
        raise FitPulseError(INVALID_INPUT, '请选择早餐、午餐、晚餐或加餐', field='slot')


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_id(id: int) -> None:
    if not _is_int(id):
        raise FitPulseError(INVALID_INPUT, '饮食记录编号必须是整数', field='id')


def _meal(row: sqlite3.Row) -> Meal:
    return Meal(
        id=row['id'], day=date.fromisoformat(row['day']), slot=row['slot'],
        food=row['food'], quantity=row['quantity'], unit=row['unit'], kcal=row['kcal'],
    )


class MealService:
    def __init__(self, db: Database, today_fn: Callable[[], date] = date.today) -> None:
        self._db = db
        self._today_fn = today_fn

    def _values(self, data: MealInput) -> tuple[str, Slot, str, float, str, int]:
        if not isinstance(data, MealInput):
            raise FitPulseError(INVALID_INPUT, '请提交完整的饮食记录')
        _check_date(data.day, 'day')
        if data.day > self._today_fn():
            raise FitPulseError(INVALID_INPUT, '饮食日期不能晚于今天', field='day')
        _check_slot(data.slot)
        if not isinstance(data.food, str) or not data.food.strip():
            raise FitPulseError(INVALID_INPUT, '请填写食物名称', field='food')
        quantity = data.quantity
        if (
            not isinstance(quantity, (int, float)) or isinstance(quantity, bool)
            or quantity <= 0 or quantity > sys.float_info.max or not math.isfinite(quantity)
        ):
            raise FitPulseError(INVALID_INPUT, '食物数量必须是大于零的有限数值', field='quantity')
        if not isinstance(data.unit, str) or not data.unit.strip():
            raise FitPulseError(INVALID_INPUT, '请填写食物单位', field='unit')
        if not _is_int(data.kcal) or data.kcal < 0:
            raise FitPulseError(INVALID_INPUT, '热量必须是非负整数', field='kcal')
        return (
            data.day.isoformat(), data.slot, data.food.strip(),
            float(data.quantity), data.unit.strip(), data.kcal,
        )

    def add_meal(self, data: MealInput) -> Meal:
        values = self._values(data)
        with self._db.transaction() as conn:
            row = conn.execute(
                'INSERT INTO meals(day, slot, food, quantity, unit, kcal) '
                f'VALUES (?, ?, ?, ?, ?, ?) RETURNING {_COLUMNS}', values,
            ).fetchone()
            return _meal(row)

    def update_meal(self, id: int, data: MealInput) -> Meal:
        _check_id(id)
        values = self._values(data)
        with self._db.transaction() as conn:
            cursor = conn.execute(
                'UPDATE meals SET day = ?, slot = ?, food = ?, quantity = ?, unit = ?, kcal = ? '
                f'WHERE id = ? RETURNING {_COLUMNS}', (*values, id),
            )
            row = cursor.fetchone()
            if cursor.rowcount == 0:
                raise FitPulseError(NOT_FOUND, _MISSING)
            return _meal(row)

    def delete_meal(self, id: int) -> None:
        _check_id(id)
        with self._db.transaction() as conn:
            cursor = conn.execute('DELETE FROM meals WHERE id = ?', (id,))
            if cursor.rowcount == 0:
                raise FitPulseError(NOT_FOUND, _MISSING)

    def daily_intake(self, day: date) -> int | None:
        _check_date(day, 'day')
        try:
            row = self._db.connection.execute(
                'SELECT SUM(kcal) AS intake_kcal FROM meals WHERE day = ?', (day.isoformat(),),
            ).fetchone()
        except sqlite3.Error as exc:
            raise FitPulseError(STORAGE_ERROR, _READ_ERROR) from exc
        return row['intake_kcal']

    def list_meals(
        self, start: date | None = None, end: date | None = None, *,
        slot: Slot | None = None, page: int = 1, size: int = 20,
    ) -> Page[Meal]:
        conditions = []
        params = []
        if start is not None:
            _check_date(start, 'start')
            conditions.append('day >= ?')
            params.append(start.isoformat())
        if end is not None:
            _check_date(end, 'end')
            if start is not None and start > end:
                raise FitPulseError(INVALID_INPUT, '开始日期不能晚于结束日期', field='start')
            conditions.append('day <= ?')
            params.append(end.isoformat())
        if slot is not None:
            _check_slot(slot)
            conditions.append('slot = ?')
            params.append(slot)

        if not _is_int(page) or page < 1:
            raise FitPulseError(INVALID_INPUT, '页码必须是正整数', field='page')
        if not _is_int(size) or not 1 <= size <= 100:
            raise FitPulseError(INVALID_INPUT, '每页条数必须是1至100的整数', field='size')

        where = ' WHERE ' + ' AND '.join(conditions) if conditions else ''
        offset = (page - 1) * size
        conn = self._db.connection
        try:
            total = conn.execute(f'SELECT COUNT(*) FROM meals{where}', params).fetchone()[0]
            if offset >= total:
                return Page(items=[], total=total)
            rows = conn.execute(
                f'SELECT {_COLUMNS} FROM meals{where} '
                'ORDER BY day DESC, id DESC LIMIT ? OFFSET ?', (*params, size, offset),
            )
            return Page(items=[_meal(row) for row in rows], total=total)
        except sqlite3.Error as exc:
            raise FitPulseError(STORAGE_ERROR, _READ_ERROR) from exc
