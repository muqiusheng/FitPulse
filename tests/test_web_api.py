"""FitPulse 本地 Web API 与静态资源服务自动化测试。"""

from __future__ import annotations

import io
import json
from datetime import date
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile

import pytest

from fitpulse.accounts import AccountManager
from fitpulse.web.api import FitPulseApiApp
from fitpulse.web.server import FitPulseWebServer

FIXED_TODAY = date(2026, 6, 15)


def _fixed_today() -> date:
    return FIXED_TODAY


@pytest.fixture()
def api_app(tmp_path: Path) -> FitPulseApiApp:
    manager = AccountManager(tmp_path / "data", today_fn=_fixed_today)
    return FitPulseApiApp(manager, today_fn=_fixed_today)


@pytest.fixture()
def live_server(tmp_path: Path):
    manager = AccountManager(tmp_path / "data", today_fn=_fixed_today)
    server = FitPulseWebServer(manager, host="127.0.0.1", port=0, today_fn=_fixed_today)
    server.start()
    try:
        yield server
    finally:
        server.stop()


def _http_json(url: str, method: str = "GET", payload: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


# ---------------------------------------------------------------------------
# 1. 元信息与 5 个内置测试账号场景验证
# ---------------------------------------------------------------------------
def test_profile_includes_full_history_honors(live_server: FitPulseWebServer) -> None:
    status, profile = _http_json(f"{live_server.url}/api/profile")
    assert status == 200
    assert {"today", "profile", "has_weights", "goals", "progress"} <= profile.keys()
    assert profile["personal_records"]["all_time_workouts"] > 0
    labels = {badge["id"]: badge["current_label"] for badge in profile["achievements"]}
    assert len(labels) == 8
    assert labels["goal_master"] == "43.9%"


def test_desktop_window_bridge(tmp_path: Path) -> None:
    from PySide6.QtCore import QCoreApplication, QEvent, Qt
    from PySide6.QtWebEngineCore import QWebEngineSettings
    from PySide6.QtWidgets import QApplication

    from fitpulse.ui.web_window import WebMainWindow

    app = QApplication.instance() or QApplication([])
    manager = AccountManager(tmp_path / "data", today_fn=_fixed_today)
    window = WebMainWindow(manager, today_fn=_fixed_today)
    try:
        assert window.windowFlags() & Qt.WindowType.FramelessWindowHint
        bridge = window._page.webChannel().registeredObjects()["fitpulseWindowBridge"]
        for signature in (
            "minimize()", "toggleMaximize()", "closeWindow()", "startDrag()", "isMaximized()", "setDarkTheme(bool)",
        ):
            assert bridge.metaObject().indexOfSlot(signature) >= 0
        script, = window._page.scripts().find("fitpulse-desktop")
        assert "setDarkTheme: (isDark) => bridge.setDarkTheme(Boolean(isDark))" in script.sourceCode()
        assert not window._page.settings().testAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled)
        assert window._page.backgroundColor().name() == "#effaf5"
        bridge.setDarkTheme(True)
        assert window._page.backgroundColor().name() == "#0b0c0e"
        bridge.setDarkTheme(False)
        assert window._page.backgroundColor().name() == "#effaf5"

        states = []
        bridge.maximizedChanged.connect(states.append)
        window.show()
        app.processEvents()
        assert not bridge.isMaximized()
        bridge.toggleMaximize()
        assert bridge.isMaximized()
        bridge.toggleMaximize()
        assert not bridge.isMaximized()
        assert states[-2:] == [True, False]
        bridge.minimize()
        assert window.isMinimized()
        bridge.closeWindow()
        assert not window.isVisible()
    finally:
        window.close()
        window._page.deleteLater()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_meta_and_five_demo_accounts_overview(api_app: FitPulseApiApp) -> None:
    status, meta = api_app.handle("GET", "/api/meta")
    assert status == 200
    assert meta["today"] == "2026-06-15"
    assert meta["kind_labels"]["run"] == "跑步"
    assert meta["slot_labels"]["breakfast"] == "早餐"

    status, acct_res = api_app.handle("GET", "/api/accounts")
    assert status == 200
    ids = [a["id"] for a in acct_res["accounts"]]
    assert ids == ["lin_ran", "su_wan", "chen_hao", "zhou_ming", "new_user"]
    assert acct_res["active_id"] == "lin_ran"

    # lin_ran: 减脂进行中
    status, ov = api_app.handle("GET", "/api/overview")
    assert status == 200
    assert ov["has_any_data"] is True
    vitality = ov["vitality"]
    assert set(vitality) == {"start", "end", "total_days", "health_score", "metabolism", "summary"}
    assert (vitality["start"], vitality["end"], vitality["total_days"]) == ("2026-05-17", "2026-06-15", 30)
    dimensions = vitality["health_score"]["dimensions"]
    assert [item["key"] for item in dimensions] == ["activity", "nutrition", "balance", "weight_trend"]
    assert vitality["health_score"]["total"] == round(sum(
        item["score"] * weight for item, weight in zip(dimensions, (0.30, 0.25, 0.25, 0.20))
    ))
    assert vitality["metabolism"]["goal_direction"] == "lose"
    assert vitality["summary"]["total_days"] == 30
    assert ov["progress"]["intake_kcal"] == 1460
    assert ov["progress"]["kcal_left"] == 340
    assert ov["progress"]["weight_pct"] == pytest.approx(43.9, abs=0.2)

    # su_wan: 增肌方向 + 今日恰好达标
    status, _ = api_app.handle("POST", "/api/accounts/switch", body={"id": "su_wan"})
    assert status == 200
    status, ov = api_app.handle("GET", "/api/overview")
    assert status == 200
    assert ov["progress"]["kcal_left"] == 0
    assert ov["progress"]["week_remaining"] == 0
    assert ov["progress"]["weight_pct"] == pytest.approx(50.0, abs=0.2)

    # chen_hao: 分页大样本 + 同日合并配速 + 体重已达成 100%
    api_app.handle("POST", "/api/accounts/switch", body={"id": "chen_hao"})
    status, wk = api_app.handle("GET", "/api/workouts", query={"page": ["1"], "size": ["10"]})
    assert status == 200
    assert wk["total"] >= 25
    assert len(wk["items"]) == 10
    assert wk["summary"]["count"] == wk["total"]

    status, ml = api_app.handle("GET", "/api/meals", query={"page": ["1"], "size": ["15"]})
    assert status == 200
    assert ml["total"] >= 60

    # zhou_ming: 无跑步记录 + 热量超标 + 体重反弹
    api_app.handle("POST", "/api/accounts/switch", body={"id": "zhou_ming"})
    status, an = api_app.handle(
        "GET",
        "/api/analytics",
        query={"start": ["2026-05-17"], "end": ["2026-06-15"]},
    )
    assert status == 200
    assert set(an) == {
        "start", "end", "today", "total_days", "active_days", "active_count", "active_pct",
        "minutes_by_kind", "total_minutes", "pace_by_day", "avg_pace", "intake_by_day",
        "recorded_meal_days", "avg_intake_kcal", "meal_pct", "weights", "goals", "profile", "deep",
    }
    assert an["pace_by_day"] == []
    assert any(item["kcal"] is None for item in an["intake_by_day"])
    deep = an["deep"]
    health_summary = deep["health_summary"]
    assert (health_summary["start"], health_summary["end"]) == (an["start"], an["end"])
    assert health_summary["attention_count"] >= 1
    assert health_summary["total_changes"] == len(health_summary["items"])
    assert deep["summary"]["total_days"] == an["total_days"]
    assert deep["summary"]["total_minutes"] == an["total_minutes"]
    assert deep["summary"]["active_count"] == an["active_count"]
    assert [(item["day"], item["intake_kcal"]) for item in deep["energy_by_day"]] == [
        (item["day"], item["kcal"]) for item in an["intake_by_day"]
    ]
    assert 0 <= deep["health_score"]["total"] <= 100

    # new_user: 完全空白账号
    api_app.handle("POST", "/api/accounts/switch", body={"id": "new_user"})
    status, ov = api_app.handle("GET", "/api/overview")
    assert status == 200
    assert ov["has_any_data"] is False
    assert ov["profile"] is None
    assert ov["vitality"]["health_score"]["total"] == 0
    assert ov["vitality"]["health_score"]["grade"] == "待建档"
    assert all(item["score"] == 0 for item in ov["vitality"]["health_score"]["dimensions"])


# ---------------------------------------------------------------------------
# 2. 档案、目标、体重、运动、饮食完整 CRUD 与错误码校验
# ---------------------------------------------------------------------------
def test_profile_goals_and_weight_duplicate_flow(api_app: FitPulseApiApp) -> None:
    api_app.handle("POST", "/api/accounts/switch", body={"id": "new_user"})

    # 空白账号首次建档不填今日体重 → 422 WEIGHT_REQUIRED
    status, err = api_app.handle(
        "PUT",
        "/api/profile",
        body={"age": 22, "height_cm": 175, "goal_text": "健康减脂"},
    )
    assert status == 422
    assert err["error"]["code"] == "WEIGHT_REQUIRED"
    assert err["error"]["field"] == "today_kg"

    # 携带今日体重成功建档并自动算 BMI
    status, saved = api_app.handle(
        "PUT",
        "/api/profile",
        body={"age": 22, "height_cm": 175, "goal_text": "健康减脂", "today_kg": 70.0},
    )
    assert status == 200
    assert saved["profile"]["bmi"] == pytest.approx(22.86, abs=0.05)

    # 同日重复录体重不传 replace → 409 DUPLICATE_DAY
    status, dup = api_app.handle(
        "POST",
        "/api/weights",
        body={"day": "2026-06-15", "kg": 69.5, "replace": False},
    )
    assert status == 409
    assert dup["error"]["code"] == "DUPLICATE_DAY"

    # 确认覆盖成功
    status, replaced = api_app.handle(
        "POST",
        "/api/weights",
        body={"day": "2026-06-15", "kg": 69.5, "replace": True},
    )
    assert status == 201
    assert replaced["weight"]["kg"] == 69.5

    # 设置目标并检查进度的基线自动锁定
    status, goals_res = api_app.handle(
        "PUT",
        "/api/goals",
        body={"target_kg": 65.0, "weekly_sessions": 4, "daily_kcal": 1900},
    )
    assert status == 200
    assert goals_res["goals"]["baseline_kg"] == 69.5
    assert goals_res["goals"]["daily_kcal"] == 1900

    # 删除体重记录
    status, del_res = api_app.handle("DELETE", "/api/weights/2026-06-15")
    assert status == 200
    assert del_res["deleted"] == "2026-06-15"


def test_workout_and_meal_crud_with_zero_kcal(api_app: FitPulseApiApp) -> None:
    api_app.handle("POST", "/api/accounts/switch", body={"id": "new_user"})

    # 运动增改删
    status, created = api_app.handle(
        "POST",
        "/api/workouts",
        body={"day": "2026-06-15", "kind": "run", "minutes": 30, "km": 5.0, "kcal": 310},
    )
    assert status == 201
    wid = created["workout"]["id"]
    assert created["workout"]["pace"] == 6.0

    status, updated = api_app.handle(
        "PUT",
        f"/api/workouts/{wid}",
        body={"day": "2026-06-15", "kind": "gym", "minutes": 45, "km": None, "kcal": 290},
    )
    assert status == 200
    assert updated["workout"]["kind"] == "gym"
    assert updated["workout"]["km"] is None

    status, _ = api_app.handle("DELETE", f"/api/workouts/{wid}")
    assert status == 200

    # 饮食 0 kcal 支持 + 按日汇总
    status, m1 = api_app.handle(
        "POST",
        "/api/meals",
        body={"day": "2026-06-15", "slot": "breakfast", "food": "无糖黑咖啡", "quantity": 1, "unit": "杯", "kcal": 0},
    )
    assert status == 201
    mid = m1["meal"]["id"]

    status, daily = api_app.handle("GET", "/api/meals/daily", query={"day": ["2026-06-15"]})
    assert status == 200
    assert daily["intake_kcal"] == 0
    assert len(daily["items"]) == 1

    status, updated_m = api_app.handle(
        "PUT",
        f"/api/meals/{mid}",
        body={"day": "2026-06-15", "slot": "lunch", "food": "鸡胸肉沙拉", "quantity": 1, "unit": "份", "kcal": 320},
    )
    assert status == 200
    assert updated_m["meal"]["kcal"] == 320

    status, _ = api_app.handle("DELETE", f"/api/meals/{mid}")
    assert status == 200


def test_account_create_delete_and_reset_demos(api_app: FitPulseApiApp) -> None:
    status, created = api_app.handle(
        "POST",
        "/api/accounts",
        body={"name": "临时测试号", "switch_to": True},
    )
    assert status == 201
    custom_id = created["account"]["id"]
    assert created["active_id"] == custom_id

    # 内置示例账号禁止删除
    status, err = api_app.handle("DELETE", "/api/accounts/lin_ran")
    assert status == 400
    assert err["error"]["code"] == "INVALID_INPUT"

    # 重置示例账号保留自定义账号
    status, reset_res = api_app.handle("POST", "/api/accounts/reset-demos", body={})
    assert status == 200
    assert any(a["id"] == custom_id for a in reset_res["accounts"])

    # 删除自定义账号成功并自动回切
    status, del_res = api_app.handle("DELETE", f"/api/accounts/{custom_id}")
    assert status == 200
    assert del_res["active_id"] != custom_id


# ---------------------------------------------------------------------------
# 3. 真实本地 HTTP 服务器端到端测试（静态资源 + API + 安全防护）
# ---------------------------------------------------------------------------
def test_live_http_export_accepts_empty_dates(live_server: FitPulseWebServer) -> None:
    with urlopen(f"{live_server.url}/api/export?format=xlsx&start=&end=", timeout=5) as response:
        assert response.status == 200
        assert response.headers.get_content_type() == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        assert response.headers.get_content_disposition() == "attachment"
        assert response.headers.get_filename().endswith(".xlsx")
        with ZipFile(io.BytesIO(response.read())) as workbook:
            assert workbook.testzip() is None
            assert "xl/workbook.xml" in workbook.namelist()


def test_live_http_server_static_and_api(live_server: FitPulseWebServer) -> None:
    base = live_server.url

    # 静态首页与关键前端资源（含离线 Inter 字体）
    for rel, expected_mime in [
        ("/", "text/html"),
        ("/styles/tokens.css", "text/css"),
        ("/styles/app.css", "text/css"),
        ("/js/app.js", "application/javascript"),
        ("/js/charts.js", "application/javascript"),
        ("/fonts/inter-latin-var.woff2", "font/woff2"),
    ]:
        with urlopen(f"{base}{rel}", timeout=5) as resp:
            assert resp.status == 200
            assert expected_mime in resp.headers.get("Content-Type", "")
            assert len(resp.read()) > 100

    # API 真实 HTTP 读写
    status, body = _http_json(f"{base}/api/overview")
    assert status == 200
    assert body["account"]["id"] == "lin_ran"

    # 非法 JSON 请求体返回 400
    req = Request(
        f"{base}/api/accounts/switch",
        data=b"{bad json",
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with pytest.raises(HTTPError) as exc_info:
        urlopen(req, timeout=5)
    assert exc_info.value.code == 400

    # 防路径穿越
    with pytest.raises(HTTPError) as exc_info2:
        urlopen(f"{base}/../../pyproject.toml", timeout=5)
    assert exc_info2.value.code in (403, 404)
