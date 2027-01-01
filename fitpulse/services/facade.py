from collections.abc import Callable
from datetime import date
from typing import Any

from ..models import (
    Analysis, Goals, Kind, Meal, MealInput, Page, Profile, Progress, Slot,
    Weight, Workout, WorkoutInput,
)
from ..storage import Database
from .analytics import AnalyticsService
from .goals import GoalService
from .meals import MealService
from .profile_weight import ProfileWeightService
from .workouts import WorkoutService


class FitPulseService:
    """统一调用五个业务服务，共用同一数据库和日期来源。"""

    def __init__(self, db: Database, today_fn: Callable[[], date] = date.today) -> None:
        self.profile_weight = ProfileWeightService(db, today_fn=today_fn)
        self.workouts = WorkoutService(db, today_fn=today_fn)
        self.meals = MealService(db, today_fn=today_fn)
        self.goals = GoalService(db, today_fn=today_fn)
        self.analytics = AnalyticsService(db, today_fn=today_fn)

    def get_profile(self) -> Profile | None:
        return self.profile_weight.get_profile()

    def save_profile(
        self, age: int, height_cm: float, goal_text: str, *,
        today_kg: float | None = None, replace_today_weight: bool = False,
    ) -> Profile:
        return self.profile_weight.save_profile(
            age, height_cm, goal_text, today_kg=today_kg, replace_today_weight=replace_today_weight,
        )

    def save_weight(self, day: date, kg: float, *, replace: bool = False) -> Weight:
        return self.profile_weight.save_weight(day, kg, replace=replace)

    def delete_weight(self, day: date) -> None:
        self.profile_weight.delete_weight(day)

    def list_weights(
        self, start: date | None = None, end: date | None = None, *,
        page: int = 1, size: int = 20,
    ) -> Page[Weight]:
        return self.profile_weight.list_weights(start, end, page=page, size=size)

    def list_weight_series(
        self, start: date | None = None, end: date | None = None,
    ) -> list[Weight]:
        return self.profile_weight.list_weight_series(start, end)

    def add_workout(self, data: WorkoutInput) -> Workout:
        return self.workouts.add_workout(data)

    def update_workout(self, id: int, data: WorkoutInput) -> Workout:
        return self.workouts.update_workout(id, data)

    def delete_workout(self, id: int) -> None:
        self.workouts.delete_workout(id)

    def list_workouts(
        self, start: date | None = None, end: date | None = None, *,
        kind: Kind | None = None, page: int = 1, size: int = 20,
    ) -> Page[Workout]:
        return self.workouts.list_workouts(start, end, kind=kind, page=page, size=size)

    def add_meal(self, data: MealInput) -> Meal:
        return self.meals.add_meal(data)

    def update_meal(self, id: int, data: MealInput) -> Meal:
        return self.meals.update_meal(id, data)

    def delete_meal(self, id: int) -> None:
        self.meals.delete_meal(id)

    def list_meals(
        self, start: date | None = None, end: date | None = None, *,
        slot: Slot | None = None, page: int = 1, size: int = 20,
    ) -> Page[Meal]:
        return self.meals.list_meals(start, end, slot=slot, page=page, size=size)

    def daily_intake(self, day: date) -> int | None:
        return self.meals.daily_intake(day)

    def get_goals(self) -> Goals:
        return self.goals.get_goals()

    def save_goals(
        self, *, target_kg: float | None, weekly_sessions: int | None, daily_kcal: int | None,
    ) -> Goals:
        return self.goals.save_goals(
            target_kg=target_kg, weekly_sessions=weekly_sessions, daily_kcal=daily_kcal,
        )

    def get_progress(self) -> Progress:
        return self.goals.get_progress()

    def analyze(self, start: date, end: date) -> Analysis:
        return self.analytics.analyze(start, end)

    def active_days(self, start: date, end: date) -> list[date]:
        return self.analytics.active_days(start, end)

    def get_honors(self) -> dict[str, Any]:
        return self.analytics.get_honors()

    def deep_analyze(self, start: date, end: date) -> dict[str, Any]:
        return self.analytics.deep_analyze(start, end)

    def get_health_summary(self, start: date, end: date) -> dict[str, Any]:
        return self.analytics.get_health_summary(start, end)
