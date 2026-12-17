from .models import (
    DUPLICATE_DAY, INVALID_INPUT, KIND_LABELS, NOT_FOUND, SLOT_LABELS,
    STORAGE_ERROR, WEIGHT_REQUIRED, Analysis, FitPulseError, Goals, Kind,
    Meal, MealInput, Page, Profile, Progress, Slot, Weight, Workout, WorkoutInput,
)
from .storage import Database

__version__ = '0.1.0'
