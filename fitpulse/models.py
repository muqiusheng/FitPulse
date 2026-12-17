from dataclasses import dataclass
from datetime import date
from typing import Generic, Literal, TypeVar

Kind = Literal['run', 'walk', 'cycle', 'swim', 'gym']
Slot = Literal['breakfast', 'lunch', 'dinner', 'snack']

KIND_LABELS: dict[Kind, str] = {
    'run': '跑步', 'walk': '步行', 'cycle': '骑行', 'swim': '游泳', 'gym': '健身',
}
SLOT_LABELS: dict[Slot, str] = {
    'breakfast': '早餐', 'lunch': '午餐', 'dinner': '晚餐', 'snack': '加餐',
}


@dataclass(frozen=True)
class Weight:
    day: date
    kg: float


@dataclass(frozen=True)
class Profile:
    age: int
    height_cm: float
    goal_text: str
    latest: Weight | None
    bmi: float | None


@dataclass(frozen=True)
class WorkoutInput:
    day: date
    kind: Kind
    minutes: int
    km: float | None
    kcal: int


@dataclass(frozen=True)
class Workout:
    id: int
    day: date
    kind: Kind
    minutes: int
    km: float | None
    kcal: int


@dataclass(frozen=True)
class MealInput:
    day: date
    slot: Slot
    food: str
    quantity: float
    unit: str
    kcal: int


@dataclass(frozen=True)
class Meal:
    id: int
    day: date
    slot: Slot
    food: str
    quantity: float
    unit: str
    kcal: int


@dataclass(frozen=True)
class Goals:
    target_kg: float | None = None
    baseline_kg: float | None = None
    weekly_sessions: int | None = None
    daily_kcal: int | None = None


@dataclass(frozen=True)
class Progress:
    goals: Goals
    latest: Weight | None
    week_count: int
    intake_kcal: int | None
    weight_pct: float | None
    week_remaining: int | None
    kcal_left: int | None


@dataclass(frozen=True)
class Analysis:
    active_pct: float
    minutes_by_kind: dict[Kind, int]
    pace_by_day: dict[date, float]
    intake_by_day: dict[date, int | None]
    meal_pct: dict[Slot, float]
    weights: list[Weight]


T = TypeVar('T')


@dataclass(frozen=True)
class Page(Generic[T]):
    items: list[T]
    total: int


INVALID_INPUT = 'INVALID_INPUT'
NOT_FOUND = 'NOT_FOUND'
DUPLICATE_DAY = 'DUPLICATE_DAY'
WEIGHT_REQUIRED = 'WEIGHT_REQUIRED'
STORAGE_ERROR = 'STORAGE_ERROR'


class FitPulseError(Exception):
    def __init__(self, code: str, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.field = field
