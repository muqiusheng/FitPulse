"""Export file formats, HTTP downloads, native save handling and shortcut tooling."""

import csv
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, timedelta
import io
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from PIL import Image

from fitpulse.accounts import AccountManager
from fitpulse.models import MealInput, WorkoutInput
from fitpulse.services.export import ExportPayload, _worksheet, build_export, save_export_file
from fitpulse.services.facade import FitPulseService
from fitpulse.web.server import FitPulseWebServer
from scripts import create_desktop_shortcut as shortcut


TODAY = date(2026, 6, 15)
ODD_FOOD = "=1+1 <茶&咖啡> _x0041_"
SHEET_NAMES = ("档案与目标", "运动记录", "饮食记录", "体重记录", "统计分析汇总", "健康摘要")
CSV_FILES = ("profile_goals.csv", "workouts.csv", "meals.csv", "weights.csv", "analytics_summary.csv", "health_summary.csv")
WORKOUT_HEADERS = ("编号", "日期", "运动类型", "时长（分钟）", "距离（km）", "消耗（kcal）")
MEAL_HEADERS = ("编号", "日期", "餐次", "食物名称", "数量", "单位", "热量（kcal）")
WEIGHT_HEADERS = ("日期", "体重（kg）")
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


@pytest.fixture(params=[False, True], ids=["empty", "populated"])
def account_data(tmp_path, request):
    accounts = AccountManager(tmp_path / "data", today_fn=lambda: TODAY)
    account = accounts.get_account("new_user")
    with accounts.open_database(account.id) as db:
        if request.param:
            service = FitPulseService(db, today_fn=lambda: TODAY)
            service.save_profile(22, 175, "健康减脂", today_kg=70)
            service.save_weight(TODAY - timedelta(days=1), 71)
            service.add_workout(WorkoutInput(TODAY, "run", 30, 5, 300))
            service.add_meal(MealInput(TODAY, "breakfast", ODD_FOOD, 1, "杯", 0))
        yield db, account, request.param


def csv_rows(data):
    assert data.startswith(b"\xef\xbb\xbf")
    return list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline="")))


def test_csv_single_and_zip(account_data):
    db, account, populated = account_data
    single = build_export(db, account, "csv", today=TODAY, modules=["meals"])
    assert single.filename.endswith(".csv")
    assert single.media_type == "text/csv; charset=utf-8"
    rows = csv_rows(single.data)
    assert rows[0] == list(MEAL_HEADERS)
    assert len(rows) == 1 + populated
    if populated:
        assert rows[1][2:] == ["早餐", "'" + ODD_FOOD, "1.0", "杯", "0"]

    archive = build_export(db, account, "csv", today=TODAY)
    assert archive.filename.endswith(".zip")
    assert archive.media_type == "application/zip"
    with ZipFile(io.BytesIO(archive.data)) as zipped:
        assert tuple(zipped.namelist()) == CSV_FILES
        assert zipped.testzip() is None
        tables = {name: csv_rows(zipped.read(name)) for name in CSV_FILES}
    assert tables["meals.csv"] == rows
    assert tables["workouts.csv"][0] == list(WORKOUT_HEADERS)
    assert tables["weights.csv"][0] == list(WEIGHT_HEADERS)
    assert len(tables["workouts.csv"]) == 1 + populated
    assert len(tables["weights.csv"]) == 1 + 2 * populated
    if populated:
        assert tables["workouts.csv"][1][2:] == ["跑步", "30", "5.0", "300"]


def test_xlsx_ooxml_structure_and_localized_values(account_data):
    db, account, populated = account_data
    payload = build_export(db, account, "xlsx", today=TODAY)
    with ZipFile(io.BytesIO(payload.data)) as archive:
        assert archive.testzip() is None
        parts = {name: ET.fromstring(archive.read(name)) for name in archive.namelist()}
    assert {"[Content_Types].xml", "_rels/.rels", "xl/workbook.xml",
            "xl/_rels/workbook.xml.rels", "xl/styles.xml"} <= parts.keys()
    workbook = parts["xl/workbook.xml"]
    assert tuple(e.attrib["name"] for e in workbook.findall("m:sheets/m:sheet", NS)) == SHEET_NAMES
    sheets = [parts[f"xl/worksheets/sheet{i}.xml"] for i in range(1, len(SHEET_NAMES) + 1)]
    assert all(sheet.tag == f"{{{NS['m']}}}worksheet" for sheet in sheets)
    for sheet, columns, count in zip(
        sheets[1:4], (WORKOUT_HEADERS, MEAL_HEADERS, WEIGHT_HEADERS), (1, 1, 2),
    ):
        rows = sheet.findall("m:sheetData/m:row", NS)
        assert tuple(cell.text for cell in rows[0].findall("m:c/m:is/m:t", NS)) == columns
        assert len(rows) == 1 + count * populated

    analytics_rows = sheets[4].findall("m:sheetData/m:row", NS)
    labels = [row.find("m:c/m:is/m:t", NS).text for row in analytics_rows[1:]]
    summary = json.loads(build_export(db, account, "json", today=TODAY).data)["analytics"]["summary"]
    assert len(labels) == len(set(labels)) == len(summary)
    assert set(labels).isdisjoint(summary)
    assert {"日均运动时长（分钟）", "体重标准差（kg）", "预计达标日期"} <= set(labels)
    if populated:
        cell = lambda sheet, address: sheet.find(f".//m:c[@r='{address}']/m:is/m:t", NS).text
        assert cell(sheets[1], "C2") == "跑步"
        assert cell(sheets[2], "C2") == "早餐"
        assert cell(sheets[2], "D2") == ODD_FOOD.replace("_x0041_", "_x005F_x0041_")
    for sheet in sheets:
        assert not sheet.findall(".//m:f", NS)
        for cell in sheet.findall(".//m:c[@t='n']/m:v", NS):
            float(cell.text)


def test_xlsx_boolean_is_written_as_inline_text():
    sheet = _worksheet([("指标", "值"), ("布尔值", True), ("数值", 0)])
    flag, number = [sheet.find(f".//c[@r='{address}']") for address in ("B2", "B3")]
    assert flag.attrib["t"] == "inlineStr"
    assert flag.findtext("is/t") == "True"
    assert number.attrib["t"] == "n"
    assert number.findtext("v") == "0"


def test_xlsx_summary_wrap_handles_blank_and_short_conclusions():
    sheet = _worksheet(
        [("维度", "状态", "变化结论"), ("运动", None, None), ("饮食", None, "持平"), ("体重", None)],
        wrap_summary=True,
    )
    assert len(sheet.findall("cols/col")) == 3
    rows = sheet.findall("sheetData/row")
    assert [row.get("ht") for row in rows[1:]] == ["16", "16", "16"]
    assert rows[1].find("c[@r='C2']") is None
    assert rows[2].findtext("c[@r='C3']/is/t") == "持平"


def test_concurrent_export_saves_preserve_existing_file_in_chinese_directory(tmp_path):
    directory = tmp_path / "导出报告" / "十二月"
    filename = "健康摘要.txt"
    original = ExportPayload("已有内容".encode(), filename, "text/plain", "txt", {})
    first = save_export_file(original, directory)
    payloads = [ExportPayload(f"摘要 {i}".encode(), filename, "text/plain", "txt", {}) for i in range(8)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        paths = list(pool.map(lambda payload: save_export_file(payload, directory), payloads))

    assert first.name == filename
    assert first.read_bytes() == original.data
    assert {path.name for path in paths} == {f"健康摘要_{i}.txt" for i in range(2, 10)}
    assert [path.read_bytes() for path in paths] == [payload.data for payload in payloads]


def test_json_maintains_machine_keys(account_data):
    db, account, populated = account_data
    payload = build_export(db, account, "json", today=TODAY)
    data = json.loads(payload.data)
    assert set(data) == {"meta", "profile", "goals", "workouts", "meals", "weights", "analytics", "health_summary"}
    assert data["health_summary"] == data["analytics"]["health_summary"]
    assert data["meta"]["account_id"] == "new_user"
    assert data["meta"]["format_version"] == 1
    assert len(data["workouts"]) == len(data["meals"]) == populated
    assert len(data["weights"]) == 2 * populated
    if populated:
        assert data["workouts"][0]["kind"] == "run"
        assert data["meals"][0]["slot"] == "breakfast"
        assert data["meals"][0]["food"] == ODD_FOOD
        assert data["meals"][0]["kcal"] == 0
        assert data["profile"]["latest"] == {"day": TODAY.isoformat(), "kg": 70}
    else:
        assert data["profile"] is None


def test_text_report(account_data):
    db, account, populated = account_data
    report = build_export(db, account, "txt", today=TODAY).data.decode("utf-8")
    assert report.startswith("FitPulse 健康数据报告")
    assert "体验新用户" in report
    assert all(f"【{section}】" in report for section in SHEET_NAMES)
    if populated:
        assert ODD_FOOD in report and "早餐" in report and "跑步" in report
    else:
        assert report.count("暂无记录") == 3


def test_sqlite_backup_integrity_and_source_rows(account_data, tmp_path):
    db, account, populated = account_data
    payload = build_export(db, account, "sqlite", today=TODAY)
    assert payload.filename.endswith(".db")
    copy = tmp_path / payload.filename
    copy.write_bytes(payload.data)
    assert payload.record_counts == {
        "workouts": int(populated), "meals": int(populated),
        "weights": 2 * populated, "profile": int(populated),
    }
    with closing(sqlite3.connect(copy)) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        for table in ("workouts", "meals", "weights", "profile", "goals"):
            query = f"SELECT * FROM {table} ORDER BY rowid"
            assert connection.execute(query).fetchall() == [
                tuple(row) for row in db.connection.execute(query)
            ]


@pytest.fixture
def export_server(tmp_path):
    accounts = AccountManager(tmp_path / "data", today_fn=lambda: TODAY)
    server = FitPulseWebServer(accounts, host="127.0.0.1", port=0, today_fn=lambda: TODAY)
    server.start()
    try:
        yield server.url, accounts.data_dir / "exports"
    finally:
        server.stop()


def post_json(base, route, payload):
    request = Request(base + route, data=json.dumps(payload).encode("utf-8"),
                      headers={"Content-Type": "application/json"}, method="POST")
    return urlopen(request, timeout=5)


@pytest.mark.parametrize(("query", "media_type", "extension"), [
    ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
    ("csv&modules=workouts", "text/csv; charset=utf-8", "csv"),
    ("csv&modules=summary", "text/csv; charset=utf-8", "csv"),
    ("csv", "application/zip", "zip"),
    ("json", "application/json; charset=utf-8", "json"),
    ("txt", "text/plain; charset=utf-8", "txt"),
    ("sqlite", "application/vnd.sqlite3", "db"),
])
def test_http_export_download(export_server, query, media_type, extension):
    base, _ = export_server
    with urlopen(f"{base}/api/export?format={query}", timeout=5) as response:
        assert response.status == 200
        assert response.headers["Content-Type"] == media_type
        filename = f"FitPulse_lin_ran_20260615.{extension}"
        assert response.headers["Content-Disposition"] == (
            f'attachment; filename="{filename}"; filename*=UTF-8\'\'{filename}'
        )
        assert len(response.read()) == int(response.headers["Content-Length"]) > 0


def test_http_export_meta_and_save(export_server):
    base, directory = export_server
    with urlopen(base + "/api/export/meta", timeout=5) as response:
        assert response.status == 200
        meta = json.load(response)
    assert meta["account_id"] == "lin_ran"
    assert meta["account_name"] == "林然"
    assert set(meta["formats"]) == {"xlsx", "csv", "json", "txt", "sqlite"}
    assert Path(meta["default_dir"]) == directory.resolve()
    assert meta["modules"] == ["profile", "workouts", "meals", "weights", "analytics", "summary"]
    assert meta["record_counts"]["has_profile"] is True
    assert meta["record_counts"]["workouts"] > 0
    options = {"format": "json", "modules": ["workouts"], "start": TODAY.isoformat(),
               "end": TODAY.isoformat(), "filename": "../outside.json", "directory": str(directory.parent)}
    paths = []
    for _ in range(2):
        with post_json(base, "/api/export/save", options) as response:
            assert response.status == 200
            saved = json.load(response)
        path = Path(saved["path"])
        assert path.parent == directory.resolve()
        assert path.name == saved["filename"]
        assert path.stat().st_size == saved["size_bytes"]
        data = json.loads(path.read_bytes())
        assert set(data) == {"meta", "workouts"}
        assert data["meta"]["start"] == data["meta"]["end"] == TODAY.isoformat()
        assert all(workout["day"] == TODAY.isoformat() for workout in data["workouts"])
        assert len(data["workouts"]) == saved["record_counts"]["workouts"]
        paths.append(path)
    assert paths[0] != paths[1]
    assert not (directory.parent / "outside.json").exists()


@pytest.mark.parametrize(("query", "field"), [
    ("format=pdf", "format"),
    ("modules=%2E%2E%2Fworkouts", "modules"),
    ("start=not-a-date", "start"),
    ("start=2026-06-15&end=2026-06-14", "start"),
])
def test_http_download_rejects_invalid_parameters(export_server, query, field):
    base, _ = export_server
    with pytest.raises(HTTPError) as error:
        urlopen(f"{base}/api/export?{query}", timeout=5)
    with error.value as response:
        assert response.code == 400
        assert json.load(response)["error"]["field"] == field


@pytest.mark.parametrize("filename", ["../outside.json", r"..\outside.json", r"C:\outside.json"])
def test_http_reveal_rejects_path_traversal(export_server, filename):
    base, directory = export_server
    (directory.parent / "outside.json").write_text("{}", encoding="utf-8")
    with pytest.raises(HTTPError) as error:
        post_json(base, "/api/export/reveal", {"filename": filename})
    with error.value as response:
        assert response.code == 400
        assert json.load(response)["error"]["field"] == "filename"


def test_http_save_rejects_invalid_modules(export_server):
    base, directory = export_server
    with pytest.raises(HTTPError) as error:
        post_json(base, "/api/export/save", {"format": "json", "modules": []})
    with error.value as response:
        assert response.code == 400
        assert json.load(response)["error"]["field"] == "modules"
    assert not directory.exists()


@pytest.mark.parametrize(("suggested", "entered", "expected", "file_filter"), [
    ("健康摘要.XLSX", "自定义", "自定义.XLSX", "Excel 工作簿 (*.xlsx);;所有文件 (*)"),
    ("健康摘要.xlsx", "自定义.csv", "自定义.csv", "Excel 工作簿 (*.xlsx);;所有文件 (*)"),
    ("", "自定义", "自定义", "所有文件 (*)"),
])
def test_native_download_saves_to_chosen_path(tmp_path, monkeypatch, suggested, entered, expected, file_filter):
    from fitpulse.ui import web_window

    directory = tmp_path / "导出位置"
    selected = directory / "新建目录" / entered
    window = SimpleNamespace(_accounts=SimpleNamespace(data_dir=tmp_path))
    download = Mock()
    download.downloadFileName.return_value = suggested
    save_dialog = Mock(return_value=(str(selected), file_filter))
    monkeypatch.setattr(web_window.QFileDialog, "getSaveFileName", save_dialog)
    monkeypatch.setattr(web_window.QStandardPaths, "writableLocation", lambda _: str(directory))

    web_window.WebMainWindow._handle_download(window, download)

    save_dialog.assert_called_once_with(
        window, "保存导出文件", str(tmp_path / "exports" / (suggested or "FitPulse_export")), file_filter,
    )
    assert selected.parent.is_dir()
    download.setDownloadDirectory.assert_called_once_with(str(selected.parent))
    download.setDownloadFileName.assert_called_once_with(expected)
    download.accept.assert_called_once_with()
    download.cancel.assert_not_called()


@pytest.mark.parametrize("failure", ["cancelled", "directory", "accept"])
def test_native_download_cancels_on_cancel_or_failure(tmp_path, monkeypatch, failure):
    from fitpulse.ui import web_window

    window = SimpleNamespace(_accounts=SimpleNamespace(data_dir=tmp_path))
    download = Mock()
    download.downloadFileName.return_value = "摘要.xlsx"
    blocker = tmp_path / "已有文件"
    blocker.touch()
    filename = {
        "cancelled": "",
        "directory": str(blocker / "摘要.xlsx"),
        "accept": str(tmp_path / "摘要.xlsx"),
    }[failure]
    if failure == "accept":
        download.accept.side_effect = RuntimeError("download interrupted")
        download.cancel.side_effect = RuntimeError("download already closed")
    monkeypatch.setattr(web_window.QFileDialog, "getSaveFileName", lambda *args: (filename, ""))
    monkeypatch.setattr(web_window.QStandardPaths, "writableLocation", lambda _: str(tmp_path))

    web_window.WebMainWindow._handle_download(window, download)

    assert download.accept.call_count == (1 if failure == "accept" else 0)
    download.cancel.assert_called_once_with()


def test_shortcut_icon_regeneration(tmp_path, monkeypatch):
    icon = tmp_path / "assets" / "fitpulse.ico"
    monkeypatch.setattr(shortcut, "ICON", icon)
    assert shortcut.main(["--regenerate-icon"]) == 0
    with Image.open(icon) as image:
        assert image.format == "ICO"
        assert image.ico.sizes() == {(size, size) for size in (16, 32, 48, 64, 128, 256)}
        for size in shortcut.ICON_SIZES:
            frame = image.ico.getimage((size, size)).convert("RGBA")
            assert frame.getpixel((0, 0))[3] == 0
            assert frame.getpixel((size // 2, size // 4)) == (31, 111, 91, 255)
            pixels = list(frame.get_flattened_data()) if hasattr(frame, "get_flattened_data") else list(frame.getdata())
            assert any(min(pixel[:3]) > 240 and pixel[3] == 255 for pixel in pixels)


def test_shortcut_dry_run_uses_desktop_default_without_writes(tmp_path, monkeypatch, capsys):
    desktop = tmp_path / "desktop"
    pythonw = tmp_path / "pythonw.exe"
    icon = tmp_path / "assets" / "fitpulse.ico"
    monkeypatch.setattr(shortcut, "ICON", icon)
    monkeypatch.setattr(shortcut, "desktop_directory", lambda: desktop)
    monkeypatch.setattr(shortcut, "find_pythonw", lambda *_: pythonw)
    assert shortcut.main(["--dry-run", "--regenerate-icon"]) == 0
    config = capsys.readouterr().out
    for value in (desktop / "FitPulse.lnk", pythonw, "-m fitpulse", shortcut.ROOT, f"{icon},0",
                  "FitPulse 个人健身与健康管理系统"):
        assert str(value) in config
    assert list(tmp_path.iterdir()) == []


def test_shortcut_explicit_output_and_wscript_fields(tmp_path, monkeypatch):
    output = tmp_path / "我的快捷方式" / "FitPulse.lnk"
    icon = tmp_path / "fitpulse.ico"
    pythonw = tmp_path / "pythonw.exe"
    icon.touch()
    powershell = Mock()
    monkeypatch.setattr(shortcut, "_powershell", powershell)
    monkeypatch.setattr(shortcut, "ICON", icon)
    monkeypatch.setattr(shortcut, "find_pythonw", lambda *_: pythonw)
    assert shortcut.main(["--output", str(output)]) == 0
    (command,), kwargs = powershell.call_args
    env = kwargs["env"]
    assert env["FITPULSE_LINK"] == str(output)
    assert env["FITPULSE_TARGET"] == str(pythonw)
    assert env["FITPULSE_ARGUMENTS"] == "-m fitpulse"
    assert env["FITPULSE_WORKDIR"] == str(shortcut.ROOT)
    assert env["FITPULSE_ICON"] == f"{icon},0"
    assert env["FITPULSE_DESCRIPTION"] == "FitPulse 个人健身与健康管理系统"
    assert "WScript.Shell" in command and "$link.Save()" in command
    with pytest.raises(SystemExit) as error:
        shortcut.main(["--output", str(output.with_suffix(".txt"))])
    assert error.value.code == 2


def test_shortcut_interpreter_probe_uses_order_and_checks_import(tmp_path, monkeypatch):
    root = tmp_path / "charybdis"
    interpreter = tmp_path / "python" / "python.exe"
    current = interpreter.with_name("pythonw.exe")
    local = root / ".venv" / "Scripts" / "pythonw.exe"
    other = tmp_path / "timingila" / ".venv" / "Scripts" / "pythonw.exe"
    for exe in (current, local, other):
        exe.parent.mkdir(parents=True)
        exe.touch()
    probe = Mock(side_effect=[SimpleNamespace(returncode=1), SimpleNamespace(returncode=1),
                              SimpleNamespace(returncode=0)])
    monkeypatch.setattr(shortcut.subprocess, "run", probe)
    assert shortcut.find_pythonw(root, interpreter) == other
    assert [call.args[0] for call in probe.call_args_list] == [
        [str(exe), "-c", "import PySide6"] for exe in (current, local, other)
    ]


@pytest.mark.parametrize("fmt", ["txt", "xlsx", "csv", "json"])
def test_health_summary_can_be_exported_on_its_own(account_data, fmt):
    db, account, populated = account_data
    service = FitPulseService(db, today_fn=lambda: TODAY)
    start = TODAY - timedelta(days=6)
    expected = service.get_health_summary(start, TODAY)
    payload = build_export(db, account, fmt, today=TODAY, start=start, end=TODAY, modules=["summary"])
    assert payload.filename.endswith(f".{fmt}")
    assert payload.record_counts == {"summary": expected["total_changes"]}
    headers = ["维度", "状态", "变化结论", "前期均值", "近期均值", "变化幅度", "单位"]
    if fmt == "json":
        data = json.loads(payload.data)
        assert set(data) == {"meta", "health_summary"}
        assert data["health_summary"] == expected
    elif fmt == "csv":
        rows = csv_rows(payload.data)
        assert rows[0] == headers
        assert [row[0] for row in rows[1:4]] == ["统计区间", "变化统计", "综合状态总结"]
        assert rows[3][2] == expected["ai_summary"]
        assert [row[:3] for row in rows[4:]] == [
            [item["category"], item["status_label"], item["headline"]] for item in expected["items"]
        ]
    elif fmt == "xlsx":
        with ZipFile(io.BytesIO(payload.data)) as archive:
            assert archive.testzip() is None
            workbook = ET.fromstring(archive.read("xl/workbook.xml"))
            assert [sheet.attrib["name"] for sheet in workbook.findall("m:sheets/m:sheet", NS)] == ["健康摘要"]
            sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        rows = sheet.findall("m:sheetData/m:row", NS)
        assert [cell.text for cell in rows[0].findall("m:c/m:is/m:t", NS)] == headers
        assert rows[3].findtext("m:c[@r='C4']/m:is/m:t", namespaces=NS) == expected["ai_summary"]
        assert [row.findtext("m:c/m:is/m:t", namespaces=NS) for row in rows[4:]] == [
            item["category"] for item in expected["items"]
        ]
        if populated:
            assert rows[4].find("m:c[@t='n']/m:v", NS) is not None
    else:
        report = payload.data.decode("utf-8")
        assert "【健康摘要】" in report
        assert all(f"【{section}】" not in report for section in SHEET_NAMES[:-1])
        assert f"{expected['attention_count']} 项要留意，{expected['good_count']} 项还不错" in report
        assert expected["ai_summary"] in report
        assert all(item["headline"] in report for item in expected["items"])
        if populated:
            assert expected["recent_label"] in report
