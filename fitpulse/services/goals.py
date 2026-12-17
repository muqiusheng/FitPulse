import sqlite3
from collections.abc import Callable
from datetime import date, timedelta
from sys import float_info

from fitpulse.models import (
    INVALID_INPUT, STORAGE_ERROR, WEIGHT_REQUIRED, FitPulseError, Goals, Progress, Weight,
)
from fitpulse.storage import Database

_LATEST_WEIGHT = 'SELECT day, kg FROM weights ORDER BY day DESC LIMIT 1'


class GoalService:
    def __init__(self, db: Database, today_fn: Callable[[], date] = date.today) -> None:
        self._db = db
        self._today_fn = today_fn

    def get_goals(self) -> Goals:
        try:
            row = self._db.connection.execute(
                'SELECT target_kg, baseline_kg, weekly_sessions, daily_kcal FROM goals WHERE id = 1'
            ).fetchone()
        except sqlite3.Error as exc:
            raise FitPulseError(STORAGE_ERROR, '读取目标设置失败，请检查存储位置后重试') from exc

        if row is None:
            return Goals()
        return Goals(
            target_kg=float(row['target_kg']) if row['target_kg'] is not None else None,
            baseline_kg=float(row['baseline_kg']) if row['baseline_kg'] is not None else None,
            weekly_sessions=row['weekly_sessions'], daily_kcal=row['daily_kcal'],
        )

    def save_goals(
        self, *, target_kg: float | None, weekly_sessions: int | None, daily_kcal: int | None,
    ) -> Goals:
        if target_kg is not None:
            if (isinstance(target_kg, bool) or not isinstance(target_kg, (int, float))
                    or not 0 < target_kg <= float_info.max):
                raise FitPulseError(INVALID_INPUT, '目标体重请填写大于 0 的有限数字', field='target_kg')
            target_kg = float(target_kg)
        for field, value, label in (
            ('weekly_sessions', weekly_sessions, '每周运动次数'),
            ('daily_kcal', daily_kcal, '每日目标热量'),
        ):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value <= 0
            ):
                raise FitPulseError(INVALID_INPUT, f'{label}请填写正整数', field=field)

        with self._db.transaction() as conn:
            old = conn.execute('SELECT target_kg, baseline_kg FROM goals WHERE id = 1').fetchone()
            if target_kg is None:
                baseline_kg = None
            elif (old is not None and old['target_kg'] is not None
                  and float(old['target_kg']) == target_kg):
                baseline_kg = float(old['baseline_kg'])
            else:
                latest = conn.execute(_LATEST_WEIGHT).fetchone()
                if latest is None:
                    raise FitPulseError(
                        WEIGHT_REQUIRED, '设置目标体重前请先记录一次体重', field='target_kg',
                    )
                baseline_kg = float(latest['kg'])

            conn.execute(
                'INSERT INTO goals (id, target_kg, baseline_kg, weekly_sessions, daily_kcal) '
                'VALUES (1, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET '
                'target_kg = excluded.target_kg, baseline_kg = excluded.baseline_kg, '
                'weekly_sessions = excluded.weekly_sessions, daily_kcal = excluded.daily_kcal',
                (target_kg, baseline_kg, weekly_sessions, daily_kcal),
            )
        return Goals(target_kg=target_kg, baseline_kg=baseline_kg,
                     weekly_sessions=weekly_sessions, daily_kcal=daily_kcal)

    def get_progress(self) -> Progress:
        today = self._today_fn()
        week_start = today - timedelta(days=today.weekday())
        goals = self.get_goals()
        conn = self._db.connection
        try:
            row = conn.execute(_LATEST_WEIGHT).fetchone()
            week_count = conn.execute(
                'SELECT COUNT(*) FROM workouts WHERE day BETWEEN ? AND ?',
                (week_start.isoformat(), today.isoformat()),
            ).fetchone()[0]
            intake_kcal = conn.execute(
                'SELECT SUM(kcal) AS intake_kcal FROM meals WHERE day = ?', (today.isoformat(),),
            ).fetchone()['intake_kcal']
        except sqlite3.Error as exc:
            raise FitPulseError(STORAGE_ERROR, '读取目标进度失败，请检查存储位置后重试') from exc

        latest = Weight(day=date.fromisoformat(row['day']), kg=float(row['kg'])) if row else None
        baseline, target = goals.baseline_kg, goals.target_kg
        weight_pct = None
        if baseline is not None and target is not None and latest is not None:
            if baseline == target:
                weight_pct = 100.0 if latest.kg == target else 0.0
            else:
                raw = 100.0 * (latest.kg - baseline) / (target - baseline)
                weight_pct = max(0.0, min(100.0, raw))

        week_remaining = None
        if goals.weekly_sessions is not None:
            week_remaining = max(goals.weekly_sessions - week_count, 0)
        kcal_left = None
        if goals.daily_kcal is not None and intake_kcal is not None:
            kcal_left = goals.daily_kcal - intake_kcal
        return Progress(
            goals=goals, latest=latest, week_count=week_count, intake_kcal=intake_kcal,
            weight_pct=weight_pct, week_remaining=week_remaining, kcal_left=kcal_left,
        )
