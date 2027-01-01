"""Behavioral coverage for deep analytics and the five preset accounts."""

from datetime import date, timedelta

import pytest

from fitpulse.accounts import AccountManager
from fitpulse.models import MealInput, WorkoutInput
from fitpulse.services.facade import FitPulseService


TODAY = date(2026, 6, 15)
DEEP_KEYS = {
    "summary", "energy_by_day", "weekday_distribution", "kind_stats", "weekly_stats",
    "slot_stats", "top_foods", "weight_ma7", "metabolism", "health_score",
    "personal_records", "achievements", "health_summary",
}
DIMENSIONS = {"activity", "nutrition", "balance", "weight_trend"}
BADGES = {
    "first_step", "streak_5", "runner_50k", "pace_sub5", "all_rounder",
    "diet_logger", "burn_5000", "goal_master",
}


@pytest.fixture
def accounts(tmp_path):
    return AccountManager(tmp_path / "data", today_fn=lambda: TODAY)


@pytest.fixture
def service(accounts):
    with accounts.open_database("new_user") as db:
        yield FitPulseService(db, today_fn=lambda: TODAY)


@pytest.mark.parametrize(("account_id", "name", "direction"), [
    ("lin_ran", "林然", "lose"),
    ("su_wan", "苏晚", "gain"),
    ("chen_hao", "陈浩", "maintain"),
    ("zhou_ming", "周明", "lose"),
    ("new_user", "体验新用户", "unknown"),
])
def test_deep_analysis_for_each_preset(accounts, account_id, name, direction):
    assert accounts.get_account(account_id).name == name
    start = TODAY - timedelta(days=29)
    with accounts.open_database(account_id) as db:
        service = FitPulseService(db, today_fn=lambda: TODAY)
        deep = service.deep_analyze(start, TODAY)
        workouts = service.list_workouts(start, TODAY, size=100)
        meals = service.list_meals(start, TODAY, size=100)
        weights = service.list_weight_series(start, TODAY)
    assert set(deep) == DEEP_KEYS
    assert deep["metabolism"]["goal_direction"] == direction
    summary = deep["summary"]
    assert summary["total_days"] == len(deep["energy_by_day"]) == 30
    assert summary["total_workouts"] == workouts.total
    assert summary["weight_count"] == len(weights) == len(deep["weight_ma7"])
    assert sum(row["count"] for row in deep["slot_stats"]) == meals.total
    assert sum(row["total_kcal"] for row in deep["slot_stats"]) == summary["total_intake_kcal"]

    weeks = deep["weekly_stats"]
    assert weeks[0]["start"] == start.isoformat()
    assert weeks[-1]["end"] == TODAY.isoformat()
    for previous, following in zip(weeks, weeks[1:]):
        assert date.fromisoformat(following["start"]) - date.fromisoformat(previous["end"]) == timedelta(days=1)
    assert sum(week["days"] for week in weeks) == summary["total_days"]
    assert sum(week["active_days"] for week in weeks) == summary["active_count"]
    assert sum(week["meal_days"] for week in weeks) == summary["recorded_meal_days"]
    for field, metric in (("sessions", "total_workouts"), ("minutes", "total_minutes")):
        for groups in (weeks, deep["kind_stats"], deep["weekday_distribution"]["days"]):
            assert sum(row[field] for row in groups) == summary[metric]
    assert sum(row["burn_kcal"] for row in weeks) == summary["total_burn_kcal"]
    assert sum(row["kcal"] for row in deep["kind_stats"]) == summary["total_burn_kcal"]

    health = deep["health_score"]
    assert 0 <= health["total"] <= 100
    assert health["grade"] and health["insights"]
    assert len(health["dimensions"]) == 4
    assert {item["key"] for item in health["dimensions"]} == DIMENSIONS
    assert all(0 <= item["score"] <= 100 and item["detail"] for item in health["dimensions"])
    assert len(deep["achievements"]) == 8
    assert {badge["id"] for badge in deep["achievements"]} == BADGES
    assert all(badge["unlocked"] == (badge["progress_pct"] == 100) for badge in deep["achievements"])


def test_empty_analysis_is_safe(service):
    deep = service.deep_analyze(TODAY, TODAY)
    summary = deep["summary"]
    assert summary["total_workouts"] == summary["recorded_meal_days"] == summary["weight_count"] == 0
    assert summary["weight_delta"] is summary["avg_intake_kcal"] is summary["avg_net_kcal"] is None
    assert deep["energy_by_day"] == [{
        "day": TODAY.isoformat(), "intake_kcal": None, "burn_kcal": 0, "net_kcal": None,
        "workout_minutes": 0, "workout_count": 0,
    }]
    assert deep["weight_ma7"] == deep["top_foods"] == []
    assert deep["weekday_distribution"]["peak_weekday"] is None
    assert deep["health_score"]["total"] == 0
    records = deep["personal_records"]
    assert records["all_time_workouts"] == 0
    for field in ("fastest_pace", "longest_distance", "longest_duration", "highest_burn"):
        assert records[field] is None
    assert all(not badge["unlocked"] for badge in deep["achievements"])


def test_zero_intake_counts_as_recorded(service):
    service.save_goals(target_kg=None, weekly_sessions=None, daily_kcal=1800)
    service.add_meal(MealInput(TODAY, "breakfast", "黑咖啡", 1, "杯", 0))
    service.add_workout(WorkoutInput(TODAY, "run", 20, 4, 200))
    deep = service.deep_analyze(TODAY - timedelta(days=1), TODAY)
    missing, recorded = deep["energy_by_day"]
    assert (missing["intake_kcal"], missing["net_kcal"]) == (None, None)
    assert (recorded["intake_kcal"], recorded["net_kcal"]) == (0, -200)
    summary = deep["summary"]
    assert summary["avg_intake_kcal"] == 0
    assert summary["avg_net_kcal"] == -200
    assert summary["recorded_meal_days"] == summary["calorie_goal_hit_days"] == 1
    assert summary["calorie_goal_hit_pct"] == 100


def test_weight_delta_requires_two_samples_per_period(service):
    service.save_weight(TODAY - timedelta(days=2), 80)
    service.save_weight(TODAY, 80)
    single = service.deep_analyze(TODAY, TODAY)
    assert single["summary"]["weight_count"] == 1
    assert single["summary"]["weight_delta"] is None
    assert single["summary"]["weight_weekly_rate"] is None
    both = service.deep_analyze(TODAY - timedelta(days=2), TODAY)
    assert both["summary"]["weight_delta"] == 0
    assert [week["weight_delta"] for week in both["weekly_stats"]] == [None, None]
    service.save_weight(TODAY - timedelta(days=1), 81)
    deep = service.deep_analyze(TODAY - timedelta(days=2), TODAY)
    assert [week["weight_delta"] for week in deep["weekly_stats"]] == [1, None]


def test_seven_day_mean_and_regression_goal_prediction(service):
    for day, kg in ((1, 90), (4, 87), (8, 83), (11, 80)):
        service.save_weight(TODAY.replace(day=day), kg)
    service.save_goals(target_kg=75, weekly_sessions=None, daily_kcal=None)
    deep = service.deep_analyze(TODAY.replace(day=1), TODAY)
    assert deep["weight_ma7"] == [
        {"day": "2026-06-01", "ma7": 90},
        {"day": "2026-06-04", "ma7": 88.5},
        {"day": "2026-06-08", "ma7": 85},
        {"day": "2026-06-11", "ma7": 81.5},
    ]
    summary = deep["summary"]
    assert summary["weight_delta"] == -10
    assert summary["weight_weekly_rate"] == -7
    assert summary["projected_goal_days"] == 5
    assert summary["projected_goal_date"] == "2026-06-20"
    service.save_goals(target_kg=95, weekly_sessions=None, daily_kcal=None)
    summary = service.deep_analyze(TODAY.replace(day=1), TODAY)["summary"]
    assert summary["projected_goal_days"] is summary["projected_goal_date"] is None


def test_personal_records_and_all_badges_use_full_history(service):
    first = TODAY - timedelta(days=10)
    service.save_weight(first, 82)
    service.save_goals(target_kg=80, weekly_sessions=None, daily_kcal=None)
    service.save_weight(TODAY, 80)
    for offset in range(10):
        day = first + timedelta(days=offset)
        service.add_meal(MealInput(day, "lunch", "米饭", 1, "碗", 200))
        service.add_workout(WorkoutInput(day, "run", 36, 8, 500))
    service.add_workout(WorkoutInput(first, "run", 12, 2, 100))
    service.add_workout(WorkoutInput(first, "walk", 60, 5, 200))
    service.add_workout(WorkoutInput(first, "cycle", 45, 20, 600))
    service.add_workout(WorkoutInput(first, "gym", 30, None, 200))

    deep = service.deep_analyze(TODAY, TODAY)
    assert deep["summary"]["total_workouts"] == 0
    records = deep["personal_records"]
    assert records["all_time_workouts"] == 14
    assert records["all_time_km"] == 107
    assert records["all_time_burn_kcal"] == 6100
    assert records["current_streak"] == records["longest_streak"] == 10
    assert records["fastest_pace"] == {"day": (first + timedelta(days=1)).isoformat(), "pace": 4.5}
    assert records["longest_distance"]["km"] == 20
    assert records["longest_duration"]["minutes"] == 60
    assert records["highest_burn"]["kcal"] == 600
    assert all(badge["unlocked"] and badge["progress_pct"] == 100 for badge in deep["achievements"])
    assert service.get_honors() == {
        "personal_records": deep["personal_records"],
        "achievements": deep["achievements"],
    }
    labels = {badge["id"]: badge["current_label"] for badge in deep["achievements"]}
    assert labels["goal_master"] == "100%"
    assert labels["runner_50k"] == "107 km"


def test_fractional_achievement_labels(service):
    service.save_weight(TODAY - timedelta(days=1), 88.2)
    service.save_goals(target_kg=80, weekly_sessions=None, daily_kcal=None)
    service.save_weight(TODAY, 84.6)
    service.add_workout(WorkoutInput(TODAY, "run", 40, 7.28, 300))

    labels = {badge["id"]: badge["current_label"] for badge in service.get_honors()["achievements"]}
    assert labels["goal_master"] == "43.9%"
    assert labels["runner_50k"] == "7.3 km"

@pytest.mark.parametrize(("account_id", "name"), [
    ("lin_ran", "林然"),
    ("su_wan", "苏晚"),
    ("chen_hao", "陈浩"),
    ("zhou_ming", "周明"),
    ("new_user", "体验新用户"),
])
def test_health_summary_for_each_preset(accounts, account_id, name):
    assert accounts.get_account(account_id).name == name
    start = TODAY - timedelta(days=29)
    with accounts.open_database(account_id) as db:
        service = FitPulseService(db, today_fn=lambda: TODAY)
        result = service.get_health_summary(start, TODAY)
        assert result == service.deep_analyze(start, TODAY)["health_summary"]
    assert set(result) == {
        "updated_at", "start", "end", "recent_label", "baseline_label", "total_changes",
        "attention_count", "good_count", "ai_summary", "items",
    }
    assert (result["updated_at"], result["start"], result["end"]) == (
        TODAY.isoformat(), start.isoformat(), TODAY.isoformat(),
    )
    assert (result["recent_label"], result["baseline_label"]) == ("近 7 天", "前 23 天")
    items = result["items"]
    attention = result["attention_count"]
    assert result["total_changes"] == attention + result["good_count"] == len(items)
    assert [item["status"] for item in items] == ["attention"] * attention + ["good"] * result["good_count"]
    for item in items:
        assert set(item) == {
            "id", "category", "icon", "color", "status", "status_label", "headline",
            "chart_type", "unit", "baseline_value", "recent_value", "delta_value",
            "baseline_label", "recent_label", "series",
        }
        assert item["status_label"] == {"attention": "要留意", "good": "还不错"}[item["status"]]
        assert item["headline"]
    assert result["ai_summary"]
    if account_id == "new_user":
        assert items == []
    elif account_id == "zhou_ming":
        assert attention >= 1
        assert all(item["id"] != "run_pace" for item in items)
    elif account_id == "chen_hao":
        assert any(item["id"] == "run_pace" for item in items)


@pytest.mark.parametrize(("days", "recent_days"), [(1, 1), (2, 2), (3, 3), (4, 2), (5, 2), (7, 3), (13, 6), (14, 7), (30, 7), (90, 7), (365, 7)])
def test_health_summary_window_and_missing_record_days(service, days, recent_days):
    start = TODAY - timedelta(days=days - 1)
    service.save_goals(target_kg=None, weekly_sessions=None, daily_kcal=1800)
    service.add_meal(MealInput(TODAY, "breakfast", "黑咖啡", 1, "杯", 0))
    service.add_workout(WorkoutInput(TODAY, "run", 20, 4, 200))
    result = service.get_health_summary(start, TODAY)
    assert result["recent_label"] == f"近 {recent_days} 天"
    assert result["baseline_label"] == (f"前 {days - recent_days} 天" if days > recent_days else "")
    items = {item["id"]: item for item in result["items"]}
    assert items["active_freq"]["recent_value"] == pytest.approx(7 / recent_days, abs=0.005)
    assert items["workout_minutes"]["recent_value"] == pytest.approx(20 / recent_days, abs=0.005)
    assert items["workout_minutes"]["baseline_value"] == (0 if days > recent_days else None)
    assert items["calorie_hit"]["recent_value"] == 100
    assert items["energy_net"]["recent_value"] == -200
    intake = items["daily_intake"]
    assert intake["baseline_value"] is intake["delta_value"] is None
    assert intake["recent_value"] == 0
    assert [point["value"] for point in intake["series"]] == [None] * (days - 1) + [0]
    assert [point["is_recent"] for point in intake["series"]] == (
        [False] * (days - recent_days) + [True] * recent_days
    )


@pytest.mark.parametrize("days", [1, 2, 3, 7, 30, 90, 365])
def test_deep_analysis_with_zero_intake_every_day_and_one_weight(service, days):
    start = TODAY - timedelta(days=days - 1)
    service.save_goals(target_kg=None, weekly_sessions=None, daily_kcal=1800)
    for offset in range(days):
        service.add_meal(MealInput(start + timedelta(days=offset), "breakfast", "黑咖啡", 1, "杯", 0))
    service.save_weight(TODAY, 80)

    deep = service.deep_analyze(start, TODAY)
    summary = deep["summary"]
    assert summary["total_days"] == summary["recorded_meal_days"] == summary["calorie_goal_hit_days"] == days
    assert summary["avg_intake_kcal"] == summary["avg_net_kcal"] == summary["total_intake_kcal"] == 0
    assert summary["weight_count"] == 1
    assert summary["weight_delta"] is summary["weight_weekly_rate"] is None
    assert all(slot["pct"] == 0 for slot in deep["slot_stats"])
    health = deep["health_score"]
    scores = {item["key"]: item["score"] for item in health["dimensions"]}
    assert scores == {"activity": 0, "nutrition": 100, "balance": 0, "weight_trend": 50}
    assert health["total"] == 35


def test_deep_analysis_with_a_profile_but_no_weight(service):
    service.save_profile(22, 175, "保持健康", today_kg=70)
    service.delete_weight(TODAY)
    deep = service.deep_analyze(TODAY, TODAY)
    assert deep["summary"]["weight_count"] == 0
    assert deep["metabolism"]["goal_direction"] == "unknown"
    assert deep["metabolism"]["bmr_est"] is None
    assert deep["health_score"]["total"] == 0
    assert deep["health_summary"]["items"] == []


@pytest.mark.parametrize(("minutes", "expected_status"), [(29, "good"), (30, "good"), (31, "good"), (32, "attention")])
def test_health_summary_lower_running_pace_is_better(service, minutes, expected_status):
    start = TODAY - timedelta(days=3)
    service.add_workout(WorkoutInput(start, "run", 30, 5, 250))
    service.add_workout(WorkoutInput(TODAY, "run", minutes, 5, 250))
    result = service.get_health_summary(start, TODAY)
    pace = next(item for item in result["items"] if item["id"] == "run_pace")
    assert pace["status"] == expected_status
    assert pace["baseline_value"] == 6
    assert pace["recent_value"] == minutes / 5
    assert pace["delta_value"] == pytest.approx(minutes / 5 - 6)
    assert pace["series"] == [
        {"day": start.isoformat(), "value": 6.0, "is_recent": False},
        {"day": TODAY.isoformat(), "value": minutes / 5, "is_recent": True},
    ]
