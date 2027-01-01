"""FitPulse 本地 REST API 业务路由层。

设计要点：
- 完全复用既有 `AccountManager` 与 `FitPulseService`，不绕过任何业务校验；
- 每次请求在线程锁内按需打开并关闭 SQLite 连接，既避免多线程共享连接报错，
  也确保 Windows 下删除/重置测试账号数据库文件时不会出现文件占用锁；
- 将全部 `FitPulseError` 统一映射为结构化 JSON 错误响应，便于前端精准定位字段与弹窗确认。
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from fitpulse.accounts import AccountInfo, AccountManager
from fitpulse.models import (
    DUPLICATE_DAY,
    INVALID_INPUT,
    KIND_LABELS,
    NOT_FOUND,
    SLOT_LABELS,
    STORAGE_ERROR,
    WEIGHT_REQUIRED,
    FitPulseError,
    Goals,
    Meal,
    MealInput,
    Profile,
    Progress,
    Weight,
    Workout,
    WorkoutInput,
)
from fitpulse.services import FitPulseService
from fitpulse.services.export import (
    ExportPayload, build_export, export_metadata, reveal_export_file, save_export_file,
)

_ERROR_HTTP_STATUS: dict[str, int] = {
    INVALID_INPUT: 400,
    NOT_FOUND: 404,
    DUPLICATE_DAY: 409,
    WEIGHT_REQUIRED: 422,
    STORAGE_ERROR: 500,
}

_SLOT_ORDER: tuple[str, ...] = ("breakfast", "lunch", "dinner", "snack")


# ---------------------------------------------------------------------------
# 序列化与输入解析辅助函数
# ---------------------------------------------------------------------------
def _serialize_account(acc: AccountInfo) -> dict[str, Any]:
    return {
        "id": acc.id,
        "name": acc.name,
        "tag": acc.tag,
        "subtitle": acc.subtitle,
        "avatar_char": acc.avatar_char,
        "avatar_fg": acc.avatar_fg,
        "avatar_bg": acc.avatar_bg,
        "badge_tone": acc.badge_tone,
        "is_demo": acc.is_demo,
    }


def _serialize_weight(weight: Weight | None) -> dict[str, Any] | None:
    if weight is None:
        return None
    return {"day": weight.day.isoformat(), "kg": round(weight.kg, 2)}


def _serialize_profile(profile: Profile | None) -> dict[str, Any] | None:
    if profile is None:
        return None
    return {
        "age": profile.age,
        "height_cm": round(profile.height_cm, 2),
        "goal_text": profile.goal_text,
        "latest": _serialize_weight(profile.latest),
        "bmi": round(profile.bmi, 2) if profile.bmi is not None else None,
    }


def _serialize_workout(workout: Workout) -> dict[str, Any]:
    pace = None
    if workout.kind == "run" and workout.km and workout.km > 0:
        pace = round(workout.minutes / workout.km, 2)
    return {
        "id": workout.id,
        "day": workout.day.isoformat(),
        "kind": workout.kind,
        "kind_label": KIND_LABELS.get(workout.kind, workout.kind),
        "minutes": workout.minutes,
        "km": round(workout.km, 2) if workout.km is not None else None,
        "kcal": workout.kcal,
        "pace": pace,
    }


def _serialize_meal(meal: Meal) -> dict[str, Any]:
    return {
        "id": meal.id,
        "day": meal.day.isoformat(),
        "slot": meal.slot,
        "slot_label": SLOT_LABELS.get(meal.slot, meal.slot),
        "food": meal.food,
        "quantity": round(meal.quantity, 2),
        "unit": meal.unit,
        "kcal": meal.kcal,
    }


def _serialize_goals(goals: Goals) -> dict[str, Any]:
    return {
        "target_kg": round(goals.target_kg, 2) if goals.target_kg is not None else None,
        "baseline_kg": round(goals.baseline_kg, 2) if goals.baseline_kg is not None else None,
        "weekly_sessions": goals.weekly_sessions,
        "daily_kcal": goals.daily_kcal,
    }


def _serialize_progress(progress: Progress) -> dict[str, Any]:
    return {
        "goals": _serialize_goals(progress.goals),
        "latest": _serialize_weight(progress.latest),
        "week_count": progress.week_count,
        "intake_kcal": progress.intake_kcal,
        "weight_pct": round(progress.weight_pct, 1) if progress.weight_pct is not None else None,
        "week_remaining": progress.week_remaining,
        "kcal_left": progress.kcal_left,
    }


def _parse_date(value: Any, field: str, *, required: bool = False) -> date | None:
    if value is None or value == "":
        if required:
            raise FitPulseError(INVALID_INPUT, "请选择有效日期", field=field)
        return None
    if not isinstance(value, str):
        raise FitPulseError(INVALID_INPUT, "日期格式必须为 YYYY-MM-DD", field=field)
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise FitPulseError(INVALID_INPUT, "日期格式必须为 YYYY-MM-DD", field=field) from exc


def _parse_int(value: Any, field: str, *, required: bool = False, default: int | None = None) -> int | None:
    if value is None or value == "":
        if required:
            raise FitPulseError(INVALID_INPUT, "请填写整数数值", field=field)
        return default
    if isinstance(value, bool):
        raise FitPulseError(INVALID_INPUT, "数值格式无效", field=field)
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError as exc:
            raise FitPulseError(INVALID_INPUT, "请填写有效整数", field=field) from exc
    raise FitPulseError(INVALID_INPUT, "请填写有效整数", field=field)


def _parse_float(value: Any, field: str, *, required: bool = False) -> float | None:
    if value is None or value == "":
        if required:
            raise FitPulseError(INVALID_INPUT, "请填写有效数字", field=field)
        return None
    if isinstance(value, bool):
        raise FitPulseError(INVALID_INPUT, "数值格式无效", field=field)
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError as exc:
            raise FitPulseError(INVALID_INPUT, "请填写有效数字", field=field) from exc
    raise FitPulseError(INVALID_INPUT, "请填写有效数字", field=field)


def _parse_bool(value: Any, field: str, *, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    raise FitPulseError(INVALID_INPUT, "布尔参数类型无效", field=field)


def _query_one(query: dict[str, list[str]], key: str) -> str | None:
    values = query.get(key)
    if not values:
        return None
    val = values[0].strip()
    return val if val else None


class FitPulseApiApp:
    """线程安全的 FitPulse JSON API 调度器。"""

    def __init__(
        self,
        account_manager: AccountManager,
        *,
        today_fn: Callable[[], date] = date.today,
        export_opener: Callable[[Path], None] | None = None,
    ) -> None:
        self._accounts = account_manager
        self._today_fn = today_fn
        self._export_opener = export_opener
        self._lock = threading.RLock()

    @property
    def account_manager(self) -> AccountManager:
        return self._accounts

    def _with_service(self, fn: Callable[[FitPulseService], Any]) -> Any:
        """在互斥锁内短暂打开当前激活账号的数据库并执行回调。"""
        with self._lock:
            with self._accounts.open_database() as db:
                svc = FitPulseService(db, today_fn=self._today_fn)
                return fn(svc)

    # ------------------------------------------------------------------
    # 统一分发入口
    # ------------------------------------------------------------------
    def handle(
        self,
        method: str,
        path: str,
        query: dict[str, list[str]] | None = None,
        body: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any] | ExportPayload]:
        """分发 REST 请求，返回 JSON 数据或下载文件。"""
        query = query or {}
        body = body or {}
        clean_path = path.rstrip("/") or "/"
        parts = [p for p in clean_path.split("/") if p]

        try:
            return self._dispatch(method.upper(), parts, query, body)
        except FitPulseError as exc:
            status = _ERROR_HTTP_STATUS.get(exc.code, 400)
            return status, {
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "field": exc.field,
                }
            }
        except Exception as exc:  # pragma: no cover - 兜底保护，防止服务端异常裸露
            return 500, {
                "error": {
                    "code": STORAGE_ERROR,
                    "message": f"服务内部异常：{exc}",
                    "field": None,
                }
            }

    def _dispatch(
        self,
        method: str,
        parts: list[str],
        query: dict[str, list[str]],
        body: dict[str, Any],
    ) -> tuple[int, dict[str, Any] | ExportPayload]:
        if len(parts) < 2 or parts[0] != "api":
            raise FitPulseError(NOT_FOUND, "未找到对应的 API 接口")

        resource = parts[1]

        # /api/meta
        if resource == "meta" and len(parts) == 2 and method == "GET":
            return 200, {
                "today": self._today_fn().isoformat(),
                "kind_labels": dict(KIND_LABELS),
                "slot_labels": dict(SLOT_LABELS),
                "version": "2.0",
            }

        # /api/accounts...
        if resource == "accounts":
            return self._handle_accounts(method, parts[2:], body)

        # /api/overview
        if resource == "overview" and len(parts) == 2 and method == "GET":
            return 200, self._get_overview()

        # /api/profile
        if resource == "profile" and len(parts) == 2:
            if method == "GET":
                return 200, self._get_profile()
            if method == "PUT":
                return 200, self._save_profile(body)

        # /api/goals
        if resource == "goals" and len(parts) == 2:
            if method == "GET":
                return 200, self._get_goals()
            if method == "PUT":
                return 200, self._save_goals(body)

        # /api/progress
        if resource == "progress" and len(parts) == 2 and method == "GET":
            return 200, self._with_service(lambda svc: {"progress": _serialize_progress(svc.get_progress())})

        # /api/weights...
        if resource == "weights":
            return self._handle_weights(method, parts[2:], query, body)

        # /api/workouts...
        if resource == "workouts":
            return self._handle_workouts(method, parts[2:], query, body)

        # /api/meals...
        if resource == "meals":
            return self._handle_meals(method, parts[2:], query, body)

        # /api/analytics
        if resource == "analytics" and len(parts) == 2 and method == "GET":
            return 200, self._get_analytics(query)

        if resource == "export":
            return self._handle_export(method, parts[2:], query, body)

        raise FitPulseError(NOT_FOUND, f"不支持的接口请求：{method} /{'/'.join(parts)}")

    def _handle_export(
        self, method: str, sub: list[str], query: dict[str, list[str]], body: dict[str, Any],
    ) -> tuple[int, dict[str, Any] | ExportPayload]:
        directory = self._accounts.data_dir / "exports"
        if sub == ["reveal"] and method == "POST":
            path = reveal_export_file(directory, body.get("filename"), self._export_opener)
            return 200, {"ok": True, "path": str(path)}

        with self._lock:
            if sub == ["meta"] and method == "GET":
                account = self._accounts.active_account()
                with self._accounts.open_database(account.id) as db:
                    return 200, export_metadata(db, account, directory)

            download = not sub and method == "GET"
            if not download and not (sub == ["save"] and method == "POST"):
                raise FitPulseError(NOT_FOUND, "未找到对应的导出接口")
            options = {key: values[0] for key, values in query.items() if values} if download else body
            start = _parse_date(options.get("start"), "start")
            end = _parse_date(options.get("end"), "end")
            account = self._accounts.active_account()
            with self._accounts.open_database(account.id) as db:
                payload = build_export(
                    db, account, options.get("format", "xlsx"), today=self._today_fn(),
                    start=start, end=end, modules=options.get("modules"),
                )
            if download:
                return 200, payload
            path = save_export_file(payload, directory)
            return 200, {
                "path": str(path), "filename": path.name, "size_bytes": len(payload.data),
                "format": payload.format, "record_counts": payload.record_counts,
            }

    # ------------------------------------------------------------------
    # 账号管理
    # ------------------------------------------------------------------
    def _handle_accounts(
        self, method: str, sub: list[str], body: dict[str, Any]
    ) -> tuple[int, dict[str, Any]]:
        with self._lock:
            if not sub and method == "GET":
                active = self._accounts.active_account()
                return 200, {
                    "active_id": active.id,
                    "active": _serialize_account(active),
                    "accounts": [_serialize_account(acc) for acc in self._accounts.list_accounts()],
                }

            if not sub and method == "POST":
                name = str(body.get("name", ""))
                tag = str(body.get("tag", "自定义账号"))
                subtitle = str(body.get("subtitle", "新建本地空白测试账号"))
                switch_to = _parse_bool(body.get("switch_to"), "switch_to", default=True)
                created = self._accounts.create_account(name, tag=tag, subtitle=subtitle)
                if switch_to:
                    _, db = self._accounts.switch_account(created.id)
                    db.close()
                active = self._accounts.active_account()
                return 201, {
                    "account": _serialize_account(created),
                    "active_id": active.id,
                    "accounts": [_serialize_account(acc) for acc in self._accounts.list_accounts()],
                }

            if sub == ["switch"] and method == "POST":
                account_id = str(body.get("id", "")).strip()
                if not account_id:
                    raise FitPulseError(INVALID_INPUT, "请指定要切换的账号编号", field="id")
                acc, db = self._accounts.switch_account(account_id)
                db.close()
                return 200, {
                    "active_id": acc.id,
                    "account": _serialize_account(acc),
                }

            if sub == ["reset-demos"] and method == "POST":
                target_id = body.get("id")
                if target_id:
                    self._accounts.reset_demo_account(str(target_id).strip())
                else:
                    self._accounts.reset_all_demo_accounts()
                active = self._accounts.active_account()
                return 200, {
                    "active_id": active.id,
                    "active": _serialize_account(active),
                    "accounts": [_serialize_account(acc) for acc in self._accounts.list_accounts()],
                }

            if len(sub) == 1 and method == "DELETE":
                account_id = sub[0]
                active = self._accounts.delete_account(account_id)
                return 200, {
                    "deleted": account_id,
                    "active_id": active.id,
                    "active": _serialize_account(active),
                    "accounts": [_serialize_account(acc) for acc in self._accounts.list_accounts()],
                }

        raise FitPulseError(NOT_FOUND, "未找到对应的账号操作接口")

    # ------------------------------------------------------------------
    # 概览仪表盘
    # ------------------------------------------------------------------
    def _get_overview(self) -> dict[str, Any]:
        today = self._today_fn()
        week_start = today - timedelta(days=today.weekday())
        start_7 = today - timedelta(days=6)
        start_30 = today - timedelta(days=29)

        def _collect(svc: FitPulseService) -> dict[str, Any]:
            profile = svc.get_profile()
            progress = svc.get_progress()
            today_meals_page = svc.list_meals(today, today, page=1, size=100)
            recent_workouts_page = svc.list_workouts(page=1, size=8)
            week_workouts_page = svc.list_workouts(week_start, today, page=1, size=100)
            series_7 = svc.list_weight_series(start_7, today)
            series_30 = svc.list_weight_series(start_30, today)
            all_weights = svc.list_weights(page=1, size=1)
            all_meals = svc.list_meals(page=1, size=1)
            all_workouts = svc.list_workouts(page=1, size=1)
            recent_meals = svc.list_meals(page=1, size=30).items

            by_slot: dict[str, dict[str, Any]] = {
                slot: {
                    "slot": slot,
                    "label": SLOT_LABELS[slot],
                    "kcal": 0,
                    "count": 0,
                    "items": [],
                }
                for slot in _SLOT_ORDER
            }
            for meal in today_meals_page.items:
                bucket = by_slot[meal.slot]
                bucket["kcal"] += meal.kcal
                bucket["count"] += 1
                bucket["items"].append(_serialize_meal(meal))

            week_kcal = sum(w.kcal for w in week_workouts_page.items)
            week_minutes = sum(w.minutes for w in week_workouts_page.items)
            has_any_data = bool(
                profile is not None
                or all_weights.total > 0
                or all_workouts.total > 0
                or all_meals.total > 0
            )
            recent_foods = self._extract_recent_foods(recent_meals)
            deep_30 = svc.deep_analyze(start_30, today)

            active_account = self._accounts.active_account()
            return {
                "today": today.isoformat(),
                "weekday": today.weekday(),
                "account": _serialize_account(active_account),
                "profile": _serialize_profile(profile),
                "progress": _serialize_progress(progress),
                "today_meals": [_serialize_meal(m) for m in today_meals_page.items],
                "today_meals_by_slot": [by_slot[s] for s in _SLOT_ORDER],
                "recent_workouts": [_serialize_workout(w) for w in recent_workouts_page.items],
                "week_summary": {
                    "count": progress.week_count,
                    "minutes": week_minutes,
                    "kcal": week_kcal,
                },
                "weight_series_7d": [_serialize_weight(w) for w in series_7],
                "weight_series_30d": [_serialize_weight(w) for w in series_30],
                "has_any_data": has_any_data,
                "recent_foods": recent_foods,
                "vitality": {
                    "start": start_30.isoformat(),
                    "end": today.isoformat(),
                    "total_days": 30,
                    "health_score": deep_30["health_score"],
                    "metabolism": deep_30["metabolism"],
                    "summary": deep_30["summary"],
                },
            }

        return self._with_service(_collect)

    # ------------------------------------------------------------------
    # 个人档案与健身目标
    # ------------------------------------------------------------------
    def _get_profile(self) -> dict[str, Any]:
        def _collect(svc: FitPulseService) -> dict[str, Any]:
            profile = svc.get_profile()
            weights = svc.list_weights(page=1, size=1)
            goals = svc.get_goals()
            progress = svc.get_progress()
            honors = svc.get_honors()
            return {
                "today": self._today_fn().isoformat(),
                "profile": _serialize_profile(profile),
                "has_weights": weights.total > 0,
                "goals": _serialize_goals(goals),
                "progress": _serialize_progress(progress),
                "personal_records": honors["personal_records"],
                "achievements": honors["achievements"],
            }

        return self._with_service(_collect)

    def _save_profile(self, body: dict[str, Any]) -> dict[str, Any]:
        age = _parse_int(body.get("age"), "age", required=True)
        height_cm = _parse_float(body.get("height_cm"), "height_cm", required=True)
        goal_text = str(body.get("goal_text", ""))
        today_kg = _parse_float(body.get("today_kg"), "today_kg", required=False)
        replace_today = _parse_bool(body.get("replace_today_weight"), "replace_today_weight", default=False)

        assert age is not None and height_cm is not None

        def _run(svc: FitPulseService) -> dict[str, Any]:
            saved = svc.save_profile(
                age=age,
                height_cm=height_cm,
                goal_text=goal_text,
                today_kg=today_kg,
                replace_today_weight=replace_today,
            )
            return {
                "profile": _serialize_profile(saved),
                "progress": _serialize_progress(svc.get_progress()),
            }

        return self._with_service(_run)

    def _get_goals(self) -> dict[str, Any]:
        return self._with_service(
            lambda svc: {
                "goals": _serialize_goals(svc.get_goals()),
                "progress": _serialize_progress(svc.get_progress()),
            }
        )

    def _save_goals(self, body: dict[str, Any]) -> dict[str, Any]:
        target_kg = _parse_float(body.get("target_kg"), "target_kg", required=False)
        weekly_sessions = _parse_int(body.get("weekly_sessions"), "weekly_sessions", required=False)
        daily_kcal = _parse_int(body.get("daily_kcal"), "daily_kcal", required=False)

        def _run(svc: FitPulseService) -> dict[str, Any]:
            saved = svc.save_goals(
                target_kg=target_kg,
                weekly_sessions=weekly_sessions,
                daily_kcal=daily_kcal,
            )
            return {
                "goals": _serialize_goals(saved),
                "progress": _serialize_progress(svc.get_progress()),
            }

        return self._with_service(_run)

    # ------------------------------------------------------------------
    # 体重管理
    # ------------------------------------------------------------------
    def _handle_weights(
        self,
        method: str,
        sub: list[str],
        query: dict[str, list[str]],
        body: dict[str, Any],
    ) -> tuple[int, dict[str, Any]]:
        if not sub and method == "GET":
            start = _parse_date(_query_one(query, "start"), "start")
            end = _parse_date(_query_one(query, "end"), "end")
            page = _parse_int(_query_one(query, "page"), "page", default=1) or 1
            size = _parse_int(_query_one(query, "size"), "size", default=20) or 20

            def _collect(svc: FitPulseService) -> dict[str, Any]:
                paged = svc.list_weights(start, end, page=page, size=size)
                series = svc.list_weight_series(start, end)
                goals = svc.get_goals()
                profile = svc.get_profile()
                return {
                    "items": [_serialize_weight(w) for w in paged.items],
                    "total": paged.total,
                    "page": page,
                    "size": size,
                    "series": [_serialize_weight(w) for w in series],
                    "goals": _serialize_goals(goals),
                    "profile": _serialize_profile(profile),
                    "today": self._today_fn().isoformat(),
                }

            return 200, self._with_service(_collect)

        if not sub and method == "POST":
            day = _parse_date(body.get("day"), "day", required=True)
            kg = _parse_float(body.get("kg"), "kg", required=True)
            replace = _parse_bool(body.get("replace"), "replace", default=False)
            assert day is not None and kg is not None

            def _save(svc: FitPulseService) -> dict[str, Any]:
                saved = svc.save_weight(day, kg, replace=replace)
                return {
                    "weight": _serialize_weight(saved),
                    "progress": _serialize_progress(svc.get_progress()),
                }

            return 201, self._with_service(_save)

        if len(sub) == 1 and method == "DELETE":
            day = _parse_date(sub[0], "day", required=True)
            assert day is not None

            def _delete(svc: FitPulseService) -> dict[str, Any]:
                svc.delete_weight(day)
                return {"deleted": day.isoformat()}

            return 200, self._with_service(_delete)

        raise FitPulseError(NOT_FOUND, "未找到对应的体重操作接口")

    # ------------------------------------------------------------------
    # 运动记录
    # ------------------------------------------------------------------
    def _handle_workouts(
        self,
        method: str,
        sub: list[str],
        query: dict[str, list[str]],
        body: dict[str, Any],
    ) -> tuple[int, dict[str, Any]]:
        if not sub and method == "GET":
            start = _parse_date(_query_one(query, "start"), "start")
            end = _parse_date(_query_one(query, "end"), "end")
            kind = _query_one(query, "kind")
            page = _parse_int(_query_one(query, "page"), "page", default=1) or 1
            size = _parse_int(_query_one(query, "size"), "size", default=15) or 15

            def _collect(svc: FitPulseService) -> dict[str, Any]:
                paged = svc.list_workouts(start, end, kind=kind, page=page, size=size)  # type: ignore[arg-type]
                # 计算当前筛选条件下的完整汇总（分页外也准确）
                all_matching: list[Workout] = []
                if paged.total > 0:
                    total_pages = (paged.total + 99) // 100
                    for p in range(1, total_pages + 1):
                        all_matching.extend(
                            svc.list_workouts(start, end, kind=kind, page=p, size=100).items  # type: ignore[arg-type]
                        )
                return {
                    "items": [_serialize_workout(w) for w in paged.items],
                    "total": paged.total,
                    "page": page,
                    "size": size,
                    "summary": {
                        "count": paged.total,
                        "total_minutes": sum(w.minutes for w in all_matching),
                        "total_kcal": sum(w.kcal for w in all_matching),
                        "total_km": round(sum(w.km for w in all_matching if w.km is not None), 2),
                    },
                    "today": self._today_fn().isoformat(),
                }

            return 200, self._with_service(_collect)

        if not sub and method == "POST":
            payload = self._parse_workout_input(body)
            return 201, self._with_service(
                lambda svc: {"workout": _serialize_workout(svc.add_workout(payload))}
            )

        if len(sub) == 1 and method == "PUT":
            workout_id = _parse_int(sub[0], "id", required=True)
            payload = self._parse_workout_input(body)
            assert workout_id is not None
            return 200, self._with_service(
                lambda svc: {"workout": _serialize_workout(svc.update_workout(workout_id, payload))}
            )

        if len(sub) == 1 and method == "DELETE":
            workout_id = _parse_int(sub[0], "id", required=True)
            assert workout_id is not None

            def _delete(svc: FitPulseService) -> dict[str, Any]:
                svc.delete_workout(workout_id)
                return {"deleted": workout_id}

            return 200, self._with_service(_delete)

        raise FitPulseError(NOT_FOUND, "未找到对应的运动操作接口")

    def _parse_workout_input(self, body: dict[str, Any]) -> WorkoutInput:
        day = _parse_date(body.get("day"), "day", required=True)
        kind = str(body.get("kind", "")).strip()
        minutes = _parse_int(body.get("minutes"), "minutes", required=True)
        km = _parse_float(body.get("km"), "km", required=False)
        kcal = _parse_int(body.get("kcal"), "kcal", required=True)
        assert day is not None and minutes is not None and kcal is not None
        return WorkoutInput(day=day, kind=kind, minutes=minutes, km=km, kcal=kcal)  # type: ignore[arg-type]

    # ------------------------------------------------------------------
    # 饮食记录
    # ------------------------------------------------------------------
    def _handle_meals(
        self,
        method: str,
        sub: list[str],
        query: dict[str, list[str]],
        body: dict[str, Any],
    ) -> tuple[int, dict[str, Any]]:
        if sub == ["daily"] and method == "GET":
            day = _parse_date(_query_one(query, "day"), "day") or self._today_fn()

            def _collect_daily(svc: FitPulseService) -> dict[str, Any]:
                page_items = svc.list_meals(day, day, page=1, size=100).items
                intake_kcal = svc.daily_intake(day)
                goals = svc.get_goals()
                recent = svc.list_meals(page=1, size=40).items

                by_slot: dict[str, dict[str, Any]] = {
                    slot: {
                        "slot": slot,
                        "label": SLOT_LABELS[slot],
                        "kcal": 0,
                        "count": 0,
                        "items": [],
                    }
                    for slot in _SLOT_ORDER
                }
                for meal in page_items:
                    bucket = by_slot[meal.slot]
                    bucket["kcal"] += meal.kcal
                    bucket["count"] += 1
                    bucket["items"].append(_serialize_meal(meal))

                kcal_left = None
                if goals.daily_kcal is not None and intake_kcal is not None:
                    kcal_left = goals.daily_kcal - intake_kcal

                return {
                    "day": day.isoformat(),
                    "today": self._today_fn().isoformat(),
                    "items": [_serialize_meal(m) for m in page_items],
                    "by_slot": [by_slot[s] for s in _SLOT_ORDER],
                    "intake_kcal": intake_kcal,
                    "daily_kcal_goal": goals.daily_kcal,
                    "kcal_left": kcal_left,
                    "recent_foods": self._extract_recent_foods(recent),
                }

            return 200, self._with_service(_collect_daily)

        if not sub and method == "GET":
            start = _parse_date(_query_one(query, "start"), "start")
            end = _parse_date(_query_one(query, "end"), "end")
            slot = _query_one(query, "slot")
            page = _parse_int(_query_one(query, "page"), "page", default=1) or 1
            size = _parse_int(_query_one(query, "size"), "size", default=15) or 15

            def _collect_list(svc: FitPulseService) -> dict[str, Any]:
                paged = svc.list_meals(start, end, slot=slot, page=page, size=size)  # type: ignore[arg-type]
                return {
                    "items": [_serialize_meal(m) for m in paged.items],
                    "total": paged.total,
                    "page": page,
                    "size": size,
                    "today": self._today_fn().isoformat(),
                }

            return 200, self._with_service(_collect_list)

        if not sub and method == "POST":
            payload = self._parse_meal_input(body)
            return 201, self._with_service(
                lambda svc: {"meal": _serialize_meal(svc.add_meal(payload))}
            )

        if len(sub) == 1 and method == "PUT":
            meal_id = _parse_int(sub[0], "id", required=True)
            payload = self._parse_meal_input(body)
            assert meal_id is not None
            return 200, self._with_service(
                lambda svc: {"meal": _serialize_meal(svc.update_meal(meal_id, payload))}
            )

        if len(sub) == 1 and method == "DELETE":
            meal_id = _parse_int(sub[0], "id", required=True)
            assert meal_id is not None

            def _delete(svc: FitPulseService) -> dict[str, Any]:
                svc.delete_meal(meal_id)
                return {"deleted": meal_id}

            return 200, self._with_service(_delete)

        raise FitPulseError(NOT_FOUND, "未找到对应的饮食操作接口")

    def _parse_meal_input(self, body: dict[str, Any]) -> MealInput:
        day = _parse_date(body.get("day"), "day", required=True)
        slot = str(body.get("slot", "")).strip()
        food = str(body.get("food", ""))
        quantity = _parse_float(body.get("quantity"), "quantity", required=True)
        unit = str(body.get("unit", ""))
        kcal = _parse_int(body.get("kcal"), "kcal", required=True)
        assert day is not None and quantity is not None and kcal is not None
        return MealInput(
            day=day,
            slot=slot,  # type: ignore[arg-type]
            food=food,
            quantity=quantity,
            unit=unit,
            kcal=kcal,
        )

    @staticmethod
    def _extract_recent_foods(meals: list[Meal], limit: int = 6) -> list[dict[str, Any]]:
        """提炼用户最近记录的去重食物列表，用于一键快填芯片。"""
        seen: set[str] = set()
        results: list[dict[str, Any]] = []
        for meal in meals:
            key = f"{meal.food}|{meal.unit}"
            if key in seen:
                continue
            seen.add(key)
            results.append({
                "food": meal.food,
                "quantity": round(meal.quantity, 2),
                "unit": meal.unit,
                "kcal": meal.kcal,
                "slot": meal.slot,
            })
            if len(results) >= limit:
                break
        return results

    # ------------------------------------------------------------------
    # 六维趋势分析
    # ------------------------------------------------------------------
    def _get_analytics(self, query: dict[str, list[str]]) -> dict[str, Any]:
        today = self._today_fn()
        end = _parse_date(_query_one(query, "end"), "end") or today
        start = _parse_date(_query_one(query, "start"), "start") or date.fromordinal(
            max(1, end.toordinal() - 29)
        )

        def _collect(svc: FitPulseService) -> dict[str, Any]:
            analysis = svc.analyze(start, end)
            active = svc.active_days(start, end)
            goals = svc.get_goals()
            profile = svc.get_profile()
            total_days = (end - start).days + 1
            total_minutes = sum(analysis.minutes_by_kind.values())

            recorded_intakes = [v for v in analysis.intake_by_day.values() if v is not None]
            avg_intake = (
                round(sum(recorded_intakes) / len(recorded_intakes))
                if recorded_intakes
                else None
            )
            avg_pace = (
                round(sum(analysis.pace_by_day.values()) / len(analysis.pace_by_day), 2)
                if analysis.pace_by_day
                else None
            )

            return {
                "start": start.isoformat(),
                "end": end.isoformat(),
                "today": today.isoformat(),
                "total_days": total_days,
                "active_days": [d.isoformat() for d in active],
                "active_count": len(active),
                "active_pct": round(analysis.active_pct, 1),
                "minutes_by_kind": dict(analysis.minutes_by_kind),
                "total_minutes": total_minutes,
                "pace_by_day": [
                    {"day": d.isoformat(), "pace": round(v, 2)}
                    for d, v in sorted(analysis.pace_by_day.items())
                ],
                "avg_pace": avg_pace,
                "intake_by_day": [
                    {"day": d.isoformat(), "kcal": v}
                    for d, v in sorted(analysis.intake_by_day.items())
                ],
                "recorded_meal_days": len(recorded_intakes),
                "avg_intake_kcal": avg_intake,
                "meal_pct": {k: round(v, 1) for k, v in analysis.meal_pct.items()},
                "weights": [_serialize_weight(w) for w in analysis.weights],
                "goals": _serialize_goals(goals),
                "profile": _serialize_profile(profile),
                "deep": svc.deep_analyze(start, end),
            }

        return self._with_service(_collect)
