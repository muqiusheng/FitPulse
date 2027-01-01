import sqlite3
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from ..models import (
    INVALID_INPUT, KIND_LABELS, SLOT_LABELS, STORAGE_ERROR, Analysis, FitPulseError,
)
from ..storage import Database
from .deep_analytics import build_deep_analysis, build_honors
from .goals import GoalService
from .profile_weight import ProfileWeightService

_READ_ERROR = '数据库读取失败，请检查存储位置后重试'


def _date_bounds(start: date, end: date) -> tuple[str, str]:
    if type(start) is not date:
        raise FitPulseError(INVALID_INPUT, '请选择有效的开始日期', field='start')
    if type(end) is not date:
        raise FitPulseError(INVALID_INPUT, '请选择有效的结束日期', field='end')
    if start > end:
        raise FitPulseError(INVALID_INPUT, '开始日期不能晚于结束日期', field='start')
    return start.isoformat(), end.isoformat()


class AnalyticsService:
    def __init__(self, db: Database, today_fn: Callable[[], date] = date.today) -> None:
        self.db = db
        self._today_fn = today_fn

    def active_days(self, start: date, end: date) -> list[date]:
        bounds = _date_bounds(start, end)
        try:
            rows = self.db.connection.execute(
                'SELECT DISTINCT day FROM workouts WHERE day BETWEEN ? AND ? ORDER BY day ASC',
                bounds,
            )
            return [date.fromisoformat(row['day']) for row in rows]
        except sqlite3.Error as exc:
            raise FitPulseError(STORAGE_ERROR, _READ_ERROR) from exc

    def analyze(self, start: date, end: date) -> Analysis:
        bounds = _date_bounds(start, end)
        total_days = (end - start).days + 1
        minutes_by_kind = dict.fromkeys(KIND_LABELS, 0)
        intake_by_day: dict[date, int | None] = {
            start + timedelta(days=i): None for i in range(total_days)
        }
        kcal_by_slot = dict.fromkeys(SLOT_LABELS, 0)
        conn = self.db.connection
        try:
            workouts = conn.execute(
                'SELECT day, kind, SUM(minutes) AS minutes FROM workouts '
                'WHERE day BETWEEN ? AND ? GROUP BY day, kind ORDER BY day ASC', bounds,
            )
            active = set()
            for row in workouts:
                active.add(row['day'])
                minutes_by_kind[row['kind']] += row['minutes']

            runs = conn.execute(
                'SELECT day, SUM(minutes) AS minutes, SUM(km) AS km FROM workouts '
                'WHERE day BETWEEN ? AND ? AND kind = ? AND km IS NOT NULL AND km > 0 '
                'GROUP BY day ORDER BY day ASC', (*bounds, 'run'),
            )
            pace_by_day = {
                date.fromisoformat(row['day']): row['minutes'] / row['km'] for row in runs
            }

            meals = conn.execute(
                'SELECT day, slot, SUM(kcal) AS kcal FROM meals '
                'WHERE day BETWEEN ? AND ? GROUP BY day, slot ORDER BY day ASC', bounds,
            )
            for row in meals:
                day = date.fromisoformat(row['day'])
                intake_by_day[day] = (intake_by_day[day] or 0) + row['kcal']
                kcal_by_slot[row['slot']] += row['kcal']
        except sqlite3.Error as exc:
            raise FitPulseError(STORAGE_ERROR, _READ_ERROR) from exc

        total_kcal = sum(kcal_by_slot.values())
        meal_pct = {
            slot: kcal / total_kcal * 100.0 for slot, kcal in kcal_by_slot.items()
        } if total_kcal else {}
        return Analysis(
            active_pct=len(active) / total_days * 100.0,
            minutes_by_kind=minutes_by_kind,
            pace_by_day=pace_by_day,
            intake_by_day=intake_by_day,
            meal_pct=meal_pct,
            weights=ProfileWeightService(self.db, self._today_fn).list_weight_series(start, end),
        )

    def _honors_history(self) -> tuple[list[sqlite3.Row], int]:
        conn = self.db.connection
        try:
            workouts = conn.execute(
                'SELECT day, kind, minutes, km, kcal FROM workouts ORDER BY day, id'
            ).fetchall()
            meal_days = conn.execute('SELECT COUNT(DISTINCT day) FROM meals').fetchone()[0]
        except sqlite3.Error as exc:
            raise FitPulseError(STORAGE_ERROR, _READ_ERROR) from exc
        return workouts, meal_days

    def get_honors(self) -> dict[str, Any]:
        today = self._today_fn()
        workouts, meal_days = self._honors_history()
        progress = GoalService(self.db, lambda: today).get_progress()
        return build_honors(workouts, meal_days, progress.weight_pct, today)

    def deep_analyze(self, start: date, end: date) -> dict[str, Any]:
        bounds = _date_bounds(start, end)
        today = self._today_fn()
        analysis = self.analyze(start, end)
        workouts, meal_days = self._honors_history()
        try:
            meals = self.db.connection.execute(
                'SELECT slot, food, kcal FROM meals WHERE day BETWEEN ? AND ?', bounds
            ).fetchall()
        except sqlite3.Error as exc:
            raise FitPulseError(STORAGE_ERROR, _READ_ERROR) from exc
        profile = ProfileWeightService(self.db, lambda: today).get_profile()
        progress = GoalService(self.db, lambda: today).get_progress()
        return build_deep_analysis(analysis, workouts, meals, meal_days, profile, progress, today)

    def get_health_summary(self, start: date, end: date) -> dict[str, Any]:
        return self.deep_analyze(start, end)['health_summary']
