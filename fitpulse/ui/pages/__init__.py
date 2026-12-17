"""FitPulse 左侧导航对应的 6 个功能页面。"""

from .analytics_page import AnalyticsPage
from .home_page import HomePage
from .meals_page import MealsPage
from .profile_page import ProfilePage
from .weights_page import WeightsPage
from .workouts_page import WorkoutsPage

__all__ = [
    "HomePage",
    "WorkoutsPage",
    "MealsPage",
    "WeightsPage",
    "AnalyticsPage",
    "ProfilePage",
]
