"""Generate portable exports from the active account using the standard library."""

from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from itertools import count, zip_longest
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
from typing import Any
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from ..accounts import AccountInfo
from ..models import INVALID_INPUT, KIND_LABELS, NOT_FOUND, SLOT_LABELS, STORAGE_ERROR, FitPulseError
from ..storage import Database
from .facade import FitPulseService

FORMATS = {
    'xlsx': ('xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
    'csv': ('csv', 'text/csv; charset=utf-8'),
    'json': ('json', 'application/json; charset=utf-8'),
    'txt': ('txt', 'text/plain; charset=utf-8'),
    'sqlite': ('db', 'application/vnd.sqlite3'),
}
_SHEETS = {
    'profile': ('档案与目标', 'profile_goals', ('字段', '值')),
    'workouts': ('运动记录', 'workouts', ('id', 'day', 'kind', 'minutes', 'km', 'kcal')),
    'meals': ('饮食记录', 'meals', ('id', 'day', 'slot', 'food', 'quantity', 'unit', 'kcal')),
    'weights': ('体重记录', 'weights', ('day', 'kg')),
    'analytics': ('统计分析汇总', 'analytics_summary', ('指标', '值')),
    'summary': ('健康摘要', 'health_summary', ('维度', '状态', '变化结论', '前期均值', '近期均值', '变化幅度', '单位')),
}
_DETAIL_HEADERS = {
    'workouts': ('编号', '日期', '运动类型', '时长（分钟）', '距离（km）', '消耗（kcal）'),
    'meals': ('编号', '日期', '餐次', '食物名称', '数量', '单位', '热量（kcal）'),
    'weights': ('日期', '体重（kg）'),
}
_DETAIL_LABELS = {'kind': KIND_LABELS, 'slot': SLOT_LABELS}
_SUMMARY_LABELS = {
    'total_days': '区间天数', 'active_count': '运动天数', 'active_pct': '活跃比例（%）',
    'total_workouts': '运动次数', 'total_minutes': '运动总分钟', 'total_burn_kcal': '运动总消耗（kcal）',
    'total_intake_kcal': '饮食总热量（kcal）', 'recorded_meal_days': '饮食记录天数',
    'avg_daily_minutes': '日均运动时长（分钟）',
    'avg_workout_kcal': '次均运动消耗（kcal）',
    'total_km': '累计运动里程（km）',
    'avg_pace': '平均配速（分钟/公里）',
    'avg_intake_kcal': '有记录日均饮食（kcal）',
    'calorie_goal_hit_days': '控卡达标天数',
    'calorie_goal_hit_pct': '控卡达标率（%）',
    'avg_net_kcal': '日均能量净值（kcal）',
    'current_streak': '当前连续运动天数',
    'longest_streak_in_range': '区间最长连击天数',
    'weight_count': '体重测量次数',
    'weight_start': '区间起始体重（kg）',
    'weight_end': '区间最新体重（kg）',
    'weight_delta': '体重变化（kg）',
    'weight_min': '区间最低体重（kg）',
    'weight_max': '区间最高体重（kg）',
    'weight_avg': '区间平均体重（kg）',
    'weight_std': '体重标准差（kg）',
    'weight_weekly_rate': '周均体重变化率（kg/周）',
    'projected_goal_days': '预计达标天数',
    'projected_goal_date': '预计达标日期',
}
_MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
_REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
_PACKAGE_REL = 'http://schemas.openxmlformats.org/package/2006/relationships'
_TYPES = 'http://schemas.openxmlformats.org/package/2006/content-types'
_XML_TEXT = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]')
_OOXML_ESCAPE = re.compile(r'_x[0-9A-Fa-f]{4}_')


@dataclass(frozen=True)
class ExportPayload:
    data: bytes
    filename: str
    media_type: str
    format: str
    record_counts: dict[str, int]


def _modules(value: Any) -> tuple[str, ...]:
    if value is None:
        return tuple(_SHEETS)
    if isinstance(value, str):
        value = value.split(',')
    if not isinstance(value, (list, tuple)) or not value:
        raise FitPulseError(INVALID_INPUT, '请至少选择一个有效的导出模块', field='modules')
    selected = set()
    for item in value:
        if not isinstance(item, str) or item.strip() not in _SHEETS:
            raise FitPulseError(INVALID_INPUT, '存在未知的导出模块', field='modules')
        selected.add(item.strip())
    return tuple(module for module in _SHEETS if module in selected)


def _counts(conn: sqlite3.Connection) -> dict[str, int]:
    return {table: conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
            for table in ('workouts', 'meals', 'weights', 'profile')}


def export_metadata(db: Database, account: AccountInfo, directory: Path) -> dict[str, Any]:
    counts = _counts(db.connection)
    has_profile = bool(counts.pop('profile'))
    return {
        'account_name': account.name, 'account_id': account.id,
        'record_counts': {**counts, 'has_profile': has_profile},
        'default_dir': str(directory.resolve()), 'formats': list(FORMATS), 'modules': list(_SHEETS),
    }


def _detail_rows(conn, table, start, end) -> list[dict]:
    columns = ', '.join(_SHEETS[table][2])
    order = 'day, id' if table != 'weights' else 'day'
    return [dict(row) for row in conn.execute(
        f'SELECT {columns} FROM {table} WHERE day BETWEEN ? AND ? ORDER BY {order}',
        (start.isoformat(), end.isoformat()),
    )]


def _tables(data: dict, modules: tuple[str, ...]) -> dict[str, list[tuple]]:
    tables = {}
    for module in modules:
        headers = _SHEETS[module][2]
        rows = [_DETAIL_HEADERS.get(module, headers)]
        if module == 'profile':
            profile = data['profile']
            if profile is not None:
                latest = profile['latest']
                rows.extend((('年龄', profile['age']), ('身高（cm）', profile['height_cm']),
                             ('健身目标', profile['goal_text']), ('BMI', profile['bmi']),
                             ('最新体重（kg）', latest['kg'] if latest else None),
                             ('最新体重日期', latest['day'] if latest else None)))
            goals = data['goals']
            for key, label in (('target_kg', '目标体重（kg）'), ('baseline_kg', '起始体重（kg）'),
                               ('weekly_sessions', '每周运动次数目标'), ('daily_kcal', '每日热量目标（kcal）')):
                rows.append((label, goals[key]))
        elif module == 'analytics':
            rows.extend((_SUMMARY_LABELS.get(key, key), value)
                        for key, value in data['analytics']['summary'].items())
        elif module == 'summary':
            summary = data['health_summary']
            rows.extend((
                ('统计区间', None, f"{summary['start']} 至 {summary['end']}", None, None, None, None),
                ('变化统计', None, _change_counts(summary), None, None, None, None),
                ('综合状态总结', None, summary['ai_summary'], None, None, None, None),
            ))
            fields = ('category', 'status_label', 'headline', 'baseline_value', 'recent_value', 'delta_value', 'unit')
            rows.extend(tuple(item[field] for field in fields) for item in summary['items'])
        else:
            rows.extend(
                tuple(_DETAIL_LABELS[key].get(row[key], row[key]) if key in _DETAIL_LABELS
                      else row[key] for key in headers)
                for row in data[module]
            )
        tables[module] = rows
    return tables


def _change_counts(summary: dict) -> str:
    return (f"共 {summary['total_changes']} 项变化（{summary['attention_count']} 项要留意，"
            f"{summary['good_count']} 项还不错）")


def _csv_cell(value):
    # Excel interprets leading formula markers in CSV strings on open.
    if isinstance(value, str) and (value.startswith(('\t', '\r', '\n'))
                                   or value.lstrip().startswith(('=', '+', '-', '@'))):
        return "'" + value
    return value


def _csv(rows) -> bytes:
    output = io.StringIO(newline='')
    csv.writer(output).writerows([_csv_cell(value) for value in row] for row in rows)
    return output.getvalue().encode('utf-8-sig')


def _csv_payload(tables: dict) -> tuple[bytes, str, str]:
    if len(tables) == 1:
        return _csv(next(iter(tables.values()))), *FORMATS['csv']
    output = io.BytesIO()
    with ZipFile(output, 'w', ZIP_DEFLATED) as archive:
        for key, rows in tables.items():
            archive.writestr(f'{_SHEETS[key][1]}.csv', _csv(rows))
    return output.getvalue(), 'zip', 'application/zip'


def _worksheet(rows: list[tuple], *, wrap_summary: bool = False) -> ET.Element:
    sheet = ET.Element('worksheet', xmlns=_MAIN)
    columns = ET.SubElement(sheet, 'cols')
    for col, values in enumerate(zip_longest(*rows), 1):
        width = min(55, max(12, *(len(str(v)) * (2 if not str(v).isascii() else 1) + 2
                                  for v in values)))
        ET.SubElement(columns, 'col', min=str(col), max=str(col), width=str(width), customWidth='1')
    data = ET.SubElement(sheet, 'sheetData')
    for number, values in enumerate(rows, 1):
        row = ET.SubElement(data, 'row', r=str(number))
        if wrap_summary and number > 1:
            conclusion = values[2] if len(values) > 2 else None
            length = len(str(conclusion)) if conclusion is not None else 0
            row.set('ht', str(min(409, 16 * (1 + length // 25))))
            row.set('customHeight', '1')
        for col, value in enumerate(values):
            if value is None:
                continue
            cell = ET.SubElement(row, 'c', r=f'{chr(65 + col)}{number}')
            if number == 1:
                cell.set('s', '1')
            elif wrap_summary and col == 2:
                cell.set('s', '2')
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                cell.set('t', 'n')
                ET.SubElement(cell, 'v').text = str(value)
            else:
                cell.set('t', 'inlineStr')
                text = ET.SubElement(ET.SubElement(cell, 'is'), 't', {'xml:space': 'preserve'})
                literal = _OOXML_ESCAPE.sub(lambda m: '_x005F_' + m[0][1:], str(value))
                text.text = _XML_TEXT.sub(lambda m: f'_x{ord(m[0]):04X}_', literal)
    return sheet


_STYLES = f'''<styleSheet xmlns="{_MAIN}">
  <fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>
    <font><b/><sz val="11"/><name val="Calibri"/></font></fonts>
  <fills count="3"><fill><patternFill patternType="none"/></fill>
    <fill><patternFill patternType="gray125"/></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFE0F0EA"/><bgColor indexed="64"/></patternFill></fill></fills>
  <borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
  <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
  <cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
    <xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>
    <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment wrapText="1"/></xf></cellXfs>
  <cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>'''


def _xlsx(tables: dict) -> bytes:
    types = ET.Element('Types', xmlns=_TYPES)
    ET.SubElement(types, 'Default', Extension='rels',
                  ContentType='application/vnd.openxmlformats-package.relationships+xml')
    ET.SubElement(types, 'Default', Extension='xml', ContentType='application/xml')
    root_rels = ET.Element('Relationships', xmlns=_PACKAGE_REL)
    ET.SubElement(root_rels, 'Relationship', Id='rId1', Type=f'{_REL}/officeDocument',
                  Target='xl/workbook.xml')
    workbook = ET.Element('workbook', {'xmlns': _MAIN, 'xmlns:r': _REL})
    sheets = ET.SubElement(workbook, 'sheets')
    relationships = ET.Element('Relationships', xmlns=_PACKAGE_REL)
    prefix = 'application/vnd.openxmlformats-officedocument.spreadsheetml'
    ET.SubElement(types, 'Override', PartName='/xl/workbook.xml',
                  ContentType=f'{prefix}.sheet.main+xml')
    ET.SubElement(types, 'Override', PartName='/xl/styles.xml', ContentType=f'{prefix}.styles+xml')
    ET.SubElement(relationships, 'Relationship', Id='styles', Type=f'{_REL}/styles', Target='styles.xml')
    output = io.BytesIO()
    with ZipFile(output, 'w', ZIP_DEFLATED) as archive:
        for i, (module, rows) in enumerate(tables.items(), 1):
            target = f'worksheets/sheet{i}.xml'
            rel_id = f'rId{i}'
            ET.SubElement(sheets, 'sheet', {'name': _SHEETS[module][0], 'sheetId': str(i), 'r:id': rel_id})
            ET.SubElement(relationships, 'Relationship', Id=rel_id, Type=f'{_REL}/worksheet', Target=target)
            ET.SubElement(types, 'Override', PartName=f'/xl/{target}',
                          ContentType=f'{prefix}.worksheet+xml')
            sheet = _worksheet(rows, wrap_summary=module == 'summary')
            archive.writestr(f'xl/{target}', ET.tostring(sheet, encoding='utf-8'))
        for path, element in (('[Content_Types].xml', types), ('_rels/.rels', root_rels),
                              ('xl/workbook.xml', workbook), ('xl/_rels/workbook.xml.rels', relationships)):
            archive.writestr(path, ET.tostring(element, encoding='utf-8'))
        archive.writestr('xl/styles.xml', _STYLES)
    return output.getvalue()


def _text_report(meta: dict, tables: dict, summary: dict | None = None) -> bytes:
    lines = ['FitPulse 健康数据报告', '=' * 32, f"账号  {meta['account_name']}",
             f"区间  {meta['start']} 至 {meta['end']}", f"导出时间  {meta['exported_at']}"]
    for module, rows in tables.items():
        lines.extend(('', f'【{_SHEETS[module][0]}】'))
        if len(rows) == 1:
            lines.append('暂无记录')
        elif module in ('profile', 'analytics'):
            lines.extend(f'{label}  {value if value is not None else "—"}' for label, value in rows[1:])
        elif module == 'summary':
            lines.extend((_change_counts(summary), summary['ai_summary']))
            for item in summary['items']:
                unit = item['unit']
                lines.extend(('', f"{item['category']} · {item['status_label']}", item['headline']))
                values = []
                for key in ('baseline', 'recent'):
                    value = item[f'{key}_value']
                    label = item[f'{key}_label'] or '前期'
                    values.append(f'{label} {value:g} {unit}' if value is not None else f'{label} —')
                delta = item['delta_value']
                if delta is not None:
                    delta_unit = '个百分点' if unit == '%' else unit
                    values.append(f'变化 {delta:+g} {delta_unit}')
                lines.append('  |  '.join(values))
        else:
            buffer = io.StringIO(newline='')
            csv.writer(buffer, delimiter='\t', lineterminator='\n').writerows(rows)
            lines.append(buffer.getvalue().rstrip('\n'))
    return ('\n'.join(lines) + '\n').encode('utf-8')


def _backup(db: Database) -> tuple[bytes, dict[str, int]]:
    with TemporaryDirectory(prefix='fitpulse-export-') as directory:
        path = Path(directory) / 'backup.db'
        with closing(sqlite3.connect(path)) as destination:
            db.connection.backup(destination)
            counts = _counts(destination)
        return path.read_bytes(), counts


def build_export(
    db: Database, account: AccountInfo, fmt: Any, *, today: date,
    start: date | None = None, end: date | None = None, modules: Any = None,
) -> ExportPayload:
    if not isinstance(fmt, str) or fmt not in FORMATS:
        raise FitPulseError(INVALID_INPUT, '不支持的导出格式', field='format')
    if start is not None and type(start) is not date:
        raise FitPulseError(INVALID_INPUT, '开始日期无效', field='start')
    if end is not None and type(end) is not date:
        raise FitPulseError(INVALID_INPUT, '结束日期无效', field='end')
    if start is not None and end is not None and start > end:
        raise FitPulseError(INVALID_INPUT, '开始日期不能晚于结束日期', field='start')
    selected = _modules(modules)
    ext, media_type = FORMATS[fmt]
    if fmt == 'sqlite':
        raw, counts = _backup(db)
    else:
        conn = db.connection
        earliest, latest = conn.execute(
            'SELECT MIN(day), MAX(day) FROM ('
            'SELECT MIN(day) AS day FROM workouts UNION ALL SELECT MAX(day) FROM workouts '
            'UNION ALL SELECT MIN(day) FROM meals UNION ALL SELECT MAX(day) FROM meals '
            'UNION ALL SELECT MIN(day) FROM weights UNION ALL SELECT MAX(day) FROM weights)'
        ).fetchone()
        end = end or max(today, start or today, date.fromisoformat(latest) if latest else today)
        start = start or min(end, date.fromisoformat(earliest) if earliest else end)
        meta = {
            'exported_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'account_name': account.name, 'account_id': account.id, 'start': start.isoformat(),
            'end': end.isoformat(), 'format_version': 1,
        }
        data: dict[str, Any] = {'meta': meta}
        counts = {}
        service = FitPulseService(db, today_fn=lambda: today)
        for module in selected:
            if module == 'profile':
                profile = service.get_profile()
                data['profile'] = asdict(profile) if profile else None
                if profile and profile.latest:
                    data['profile']['latest']['day'] = profile.latest.day.isoformat()
                data['goals'] = asdict(service.get_goals())
                counts[module] = int(profile is not None)
            elif module == 'analytics':
                data[module] = service.deep_analyze(start, end)
                counts[module] = 1
            elif module == 'summary':
                summary = (data['analytics']['health_summary'] if 'analytics' in data
                           else service.get_health_summary(start, end))
                data['health_summary'] = summary
                counts[module] = summary['total_changes']
            else:
                data[module] = _detail_rows(conn, module, start, end)
                counts[module] = len(data[module])
        if fmt == 'json':
            raw = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode('utf-8')
        else:
            tables = _tables(data, selected)
            if fmt == 'xlsx':
                raw = _xlsx(tables)
            elif fmt == 'csv':
                raw, ext, media_type = _csv_payload(tables)
            else:
                raw = _text_report(meta, tables, data.get('health_summary'))

    safe_id = re.sub(r'[^a-zA-Z0-9_-]', '_', account.id)[:80] or 'account'
    filename = f'FitPulse_{safe_id}_{today:%Y%m%d}.{ext}'
    return ExportPayload(raw, filename, media_type, fmt, counts)


def save_export_file(payload: ExportPayload, target_dir: Path) -> Path:
    directory = target_dir.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    filename = PureWindowsPath(payload.filename)
    if filename.name != payload.filename or filename.drive or ':' in payload.filename:
        raise FitPulseError(INVALID_INPUT, '导出文件名无效', field='filename')
    for number in count(1):
        name = filename.name if number == 1 else f'{filename.stem}_{number}{filename.suffix}'
        path = directory / name
        try:
            stream = path.open('xb')
        except FileExistsError:
            continue
        try:
            with stream:
                stream.write(payload.data)
        except OSError:
            path.unlink(missing_ok=True)
            raise
        return path


def reveal_export_file(directory: Path, filename: Any, opener=None) -> Path:
    if (not isinstance(filename, str) or not filename or filename in {'.', '..'}
            or filename != filename.rstrip(' .') or any(c in filename for c in '/\\:\0')):
        raise FitPulseError(INVALID_INPUT, '请提供导出文件名', field='filename')
    try:
        directory = directory.resolve()
        path = (directory / filename).resolve()
        path.relative_to(directory)
    except (ValueError, RuntimeError, OSError) as exc:
        raise FitPulseError(INVALID_INPUT, '文件必须位于导出目录内', field='filename') from exc
    if not path.is_file():
        raise FitPulseError(NOT_FOUND, '导出文件不存在', field='filename')
    try:
        if opener is not None:
            opener(path)
        elif sys.platform == 'win32':
            subprocess.Popen(['explorer.exe', f'/select,{path}'])
    except OSError as exc:
        raise FitPulseError(STORAGE_ERROR, '无法打开导出目录') from exc
    return path
