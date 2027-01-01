"""Derived statistics for the selected dates and the account's full history."""

from collections import Counter, defaultdict, deque
from datetime import date, timedelta
from math import ceil
from statistics import mean, pstdev
from typing import Any

from ..models import KIND_LABELS, SLOT_LABELS, Analysis, Profile, Progress, Weight

_WEEKDAYS = ('周一', '周二', '周三', '周四', '周五', '周六', '周日')


def _mean_int(values):
    return round(mean(values)) if values else None


def _pct(part, total) -> float:
    return round(100 * part / total, 1) if total else 0.0


def _longest_streak(days: set[date]) -> int:
    previous = None
    longest = current = 0
    for day in sorted(days):
        current = current + 1 if previous and (day - previous).days == 1 else 1
        longest = max(longest, current)
        previous = day
    return longest


def _current_streak(days: set[date], today: date) -> int:
    ordinal = today.toordinal() - (today not in days)
    count = 0
    while ordinal >= 1 and date.fromordinal(ordinal) in days:
        count += 1
        ordinal -= 1
    return count


def _weight_summary(weights: list[Weight], target: float | None, today: date) -> dict:
    values = [w.kg for w in weights]
    rate = None
    if len(weights) >= 2:
        offsets = [(w.day - weights[0].day).days for w in weights]
        x_mean, y_mean = mean(offsets), mean(values)
        rate = 7 * (sum((x - x_mean) * (y - y_mean) for x, y in zip(offsets, values))
                    / sum((x - x_mean) ** 2 for x in offsets))
    projected = None
    if values and target is not None:
        gap = target - values[-1]
        if abs(gap) <= 0.1 + 1e-9:
            projected = 0
        elif rate is not None and abs(rate) >= 0.05 and gap * rate > 0:
            days = gap / rate * 7
            if days <= min(730, (date.max - today).days):
                projected = ceil(days)
    return {
        'weight_count': len(values),
        'weight_start': round(values[0], 2) if values else None,
        'weight_end': round(values[-1], 2) if values else None,
        'weight_delta': round(values[-1] - values[0], 2) if len(values) >= 2 else None,
        'weight_min': round(min(values), 2) if values else None,
        'weight_max': round(max(values), 2) if values else None,
        'weight_avg': round(mean(values), 2) if values else None,
        'weight_std': round(pstdev(values), 2) if len(values) >= 2 else None,
        'weight_weekly_rate': round(rate, 2) if rate is not None else None,
        'projected_goal_days': projected,
        'projected_goal_date': (today + timedelta(days=projected)).isoformat()
        if projected is not None else None,
    }


def _moving_average(weights: list[Weight]) -> list[dict]:
    window = deque()
    result = []
    for point in weights:
        while window and (point.day - window[0].day).days >= 7:
            window.popleft()
        window.append(point)
        result.append({'day': point.day.isoformat(), 'ma7': round(mean(w.kg for w in window), 2)})
    return result


def _weekly_stats(energy: list[dict], weights: list[Weight]) -> list[dict]:
    weights_by_day = {w.day.isoformat(): w.kg for w in weights}
    weeks = []
    offset = 0
    while offset < len(energy):
        start = date.fromisoformat(energy[offset]['day'])
        days = energy[offset:offset + 7 - start.weekday()]
        end = date.fromisoformat(days[-1]['day'])
        intakes = [d['intake_kcal'] for d in days if d['intake_kcal'] is not None]
        kg = [weights_by_day[d['day']] for d in days if d['day'] in weights_by_day]
        weeks.append({
            'week_label': f'{start:%m/%d}–{end:%m/%d}',
            'start': start.isoformat(), 'end': end.isoformat(), 'days': len(days),
            'active_days': sum(d['workout_count'] > 0 for d in days),
            'sessions': sum(d['workout_count'] for d in days),
            'minutes': sum(d['workout_minutes'] for d in days),
            'burn_kcal': sum(d['burn_kcal'] for d in days),
            'meal_days': len(intakes), 'avg_intake_kcal': _mean_int(intakes),
            'avg_weight': round(mean(kg), 2) if kg else None,
            'weight_delta': round(kg[-1] - kg[0], 2) if len(kg) >= 2 else None,
        })
        offset += len(days)
    return weeks


def _nutrition_stats(meals, meal_days: int, calories: int) -> tuple[list[dict], list[dict]]:
    slot_counts, slot_kcal, food_kcal = Counter(), Counter(), Counter()
    food_slots = defaultdict(Counter)
    for meal in meals:
        slot, food, kcal = meal['slot'], meal['food'], meal['kcal']
        slot_counts[slot] += 1
        slot_kcal[slot] += kcal
        food_kcal[food] += kcal
        food_slots[food][slot] += 1
    slots = [{
        'slot': slot, 'label': label, 'count': slot_counts[slot], 'total_kcal': slot_kcal[slot],
        'avg_per_recorded_day': round(slot_kcal[slot] / meal_days) if meal_days else 0,
        'pct': _pct(slot_kcal[slot], calories),
    } for slot, label in SLOT_LABELS.items()]
    counts = {food: sum(slots.values()) for food, slots in food_slots.items()}
    foods = sorted(counts, key=lambda food: (-counts[food], -food_kcal[food], food))[:8]
    top_foods = []
    for food in foods:
        slot = max(SLOT_LABELS, key=food_slots[food].__getitem__)
        top_foods.append({
            'food': food, 'count': counts[food], 'total_kcal': food_kcal[food],
            'avg_kcal': round(food_kcal[food] / counts[food]),
            'primary_slot': slot, 'primary_slot_label': SLOT_LABELS[slot],
        })
    return slots, top_foods


def _training_stats(workouts, minutes: int) -> tuple[dict, list[dict]]:
    weekdays = [
        {'weekday': i, 'label': label, 'sessions': 0, 'minutes': 0, 'kcal': 0}
        for i, label in enumerate(_WEEKDAYS)
    ]
    kinds = {
        kind: {'kind': kind, 'label': label, 'sessions': 0, 'minutes': 0, 'kcal': 0, 'km': 0.0}
        for kind, label in KIND_LABELS.items()
    }
    for row in workouts:
        kind = kinds[row['kind']]
        for group in (weekdays[date.fromisoformat(row['day']).weekday()], kind):
            group['sessions'] += 1
            group['minutes'] += row['minutes']
            group['kcal'] += row['kcal']
        kind['km'] += row['km'] or 0.0
    peak = max(weekdays, key=lambda day: (day['sessions'], day['minutes']))
    for kind in kinds.values():
        kind['minute_pct'] = _pct(kind['minutes'], minutes)
        kind['avg_kcal'] = round(kind['kcal'] / kind['sessions'], 1) if kind['sessions'] else 0.0
        kind['kcal_per_min'] = round(kind['kcal'] / kind['minutes'], 1) if kind['minutes'] else 0.0
        kind['km'] = round(kind['km'], 2)
    return (
        {'days': weekdays, 'peak_weekday': peak['label'] if peak['sessions'] else None},
        sorted(kinds.values(), key=lambda kind: -kind['minutes']),
    )


def _personal_records(workouts, days: set[date], current: int) -> tuple[dict, float | None]:
    runs = defaultdict(lambda: [0, 0.0])
    for row in workouts:
        if row['kind'] == 'run' and row['km']:
            runs[row['day']][0] += row['minutes']
            runs[row['day']][1] += row['km']
    fastest = pace = None
    if runs:
        day = min(runs, key=lambda day: runs[day][0] / runs[day][1])
        pace = runs[day][0] / runs[day][1]
        fastest = {'day': day, 'pace': round(pace, 2)}

    records = {
        'fastest_pace': fastest, 'all_time_workouts': len(workouts),
        'all_time_minutes': sum(w['minutes'] for w in workouts),
        'all_time_km': round(sum((w['km'] or 0.0 for w in workouts), 0.0), 2),
        'all_time_burn_kcal': sum(w['kcal'] for w in workouts),
        'current_streak': current, 'longest_streak': _longest_streak(days),
    }
    for key, field in (
        ('longest_distance', 'km'), ('longest_duration', 'minutes'), ('highest_burn', 'kcal'),
    ):
        row = max((w for w in workouts if w[field] is not None),
                  key=lambda w: w[field], default=None)
        records[key] = {
            field: round(row[field], 2) if field == 'km' else row[field],
            'day': row['day'], 'kind': row['kind'], 'kind_label': KIND_LABELS[row['kind']],
        } if row is not None else None
    return records, pace


def _achievements(records, workouts, meal_days, pace, weight_pct) -> list[dict]:
    km = sum((row['km'] or 0.0 for row in workouts), 0.0)
    kinds = len({row['kind'] for row in workouts})
    badges = (
        ('first_step', '启程打卡', '完成第 1 次运动记录', 'flag', records['all_time_workouts'], 1, '次'),
        ('streak_5', '热力连击', '连续运动打卡 5 天', 'flame', records['longest_streak'], 5, '天'),
        ('runner_50k', '五十公里跑者', '累计运动里程达到 50 km', 'route', km, 50, ' km'),
        ('pace_sub5', '破五配速达人', '单日跑步配速快于 5 分钟/公里', 'timer',
         int(pace is not None and pace < 5), 1, ''),
        ('all_rounder', '全能运动家', '体验至少 4 种运动', 'layers', kinds, 4, '种'),
        ('diet_logger', '自律饮食官', '累计记录 10 天饮食', 'utensils', meal_days, 10, '天'),
        ('burn_5000', '燃脂熔炉', '累计运动消耗达到 5,000 kcal', 'zap',
         records['all_time_burn_kcal'], 5000, ' kcal'),
        ('goal_master', '目标达成者', '体重目标进度达到 100%', 'target', weight_pct or 0, 100, '%'),
    )
    result = []
    for id_, title, desc, icon, current, target, unit in badges:
        unlocked = current >= target
        value = f'{current:.1f}'.rstrip('0').rstrip('.') if isinstance(current, float) else str(current)
        current_label, target_label = f'{value}{unit}', f'{target}{unit}'
        if id_ == 'pace_sub5':
            current_label = f'{pace:.2f} 分钟/公里' if pace is not None else '暂无配速'
            target_label = '< 5.00 分钟/公里'
        result.append({
            'id': id_, 'title': title, 'desc': desc, 'icon': icon, 'unlocked': unlocked,
            'progress_pct': 100 if unlocked else min(99, int(current / target * 100)),
            'current_label': current_label, 'target_label': target_label,
        })
    return result


def build_honors(workouts, meal_days: int, weight_pct: float | None, today: date) -> dict[str, Any]:
    days = {date.fromisoformat(row['day']) for row in workouts}
    records, pace = _personal_records(workouts, days, _current_streak(days, today))
    return {
        'personal_records': records,
        'achievements': _achievements(records, workouts, meal_days, pace, weight_pct),
    }


def _metabolism(profile: Profile | None, progress: Progress, summary: dict) -> dict:
    latest = progress.latest
    if profile is None or latest is None:
        return dict.fromkeys(('bmr_est', 'avg_daily_burn', 'tdee_est', 'suggested_kcal_min',
                              'suggested_kcal_max')) | {'goal_direction': 'unknown'}
    bmr = max(800, round(10 * latest.kg + 6.25 * profile.height_cm - 5 * profile.age - 78))
    burn = summary['total_burn_kcal'] / summary['total_days']
    tdee = round(bmr * 1.25 + burn)
    target = progress.goals.target_kg
    gap = target - latest.kg if target is not None else 0
    if gap < -0.3 - 1e-9:
        direction, low, high = 'lose', -450, -250
    elif gap > 0.3 + 1e-9:
        direction, low, high = 'gain', 200, 400
    else:
        direction, low, high = 'maintain', -100, 100
    return {
        'bmr_est': bmr, 'avg_daily_burn': round(burn), 'tdee_est': tdee,
        'goal_direction': direction,
        'suggested_kcal_min': max(1200, tdee + low), 'suggested_kcal_max': max(1200, tdee + high),
    }


def _health_score(summary, kinds, metabolism, progress, profile) -> dict:
    def score(value):
        return max(0, min(100, round(value)))

    goals = progress.goals
    sessions, days = summary['total_workouts'], summary['total_days']
    active = summary['active_pct']
    coverage = _pct(summary['recorded_meal_days'], days)
    weekly = sessions * 7 / days
    hit, intake = summary['calorie_goal_hit_pct'], summary['avg_intake_kcal']
    target = goals.daily_kcal
    if target is None and metabolism['tdee_est'] is not None:
        target = (metabolism['suggested_kcal_min'] + metabolism['suggested_kcal_max']) / 2
    balance = score(100 - 200 * abs(intake - target) / target) if intake is not None and target else 0

    bmi = profile.bmi if profile else None
    direction, rate = metabolism['goal_direction'], summary['weight_weekly_rate']
    bmi_points = 0 if bmi is None else score(100 - 8 * max(18.5 - bmi, bmi - 24.9, 0))
    trend = 0
    if summary['weight_count']:
        if direction in ('lose', 'gain'):
            trend = 100 if rate is not None and rate * (-1 if direction == 'lose' else 1) > 0 else 40
        else:
            trend = score(100 - 40 * abs(rate)) if rate is not None else 50
    if summary['projected_goal_days'] == 0:
        trend = 100

    activity = score(0.6 * active + 0.4 * min(100, 100 * weekly / goals.weekly_sessions)
                     if goals.weekly_sessions else active)
    dimensions = [
        {'key': 'activity', 'label': '运动活跃', 'score': activity,
         'detail': f"运动覆盖 {summary['active_count']}/{days} 天，折合每周 {weekly:.1f} 次"
                   + (f'，目标 {goals.weekly_sessions} 次' if goals.weekly_sessions else '')},
        {'key': 'nutrition', 'label': '饮食自律',
         'score': score(0.6 * coverage + 0.4 * hit if hit is not None else coverage),
         'detail': f'饮食记录覆盖 {coverage:.1f}%'
                   + (f'，已记录日期控卡达标 {hit:.1f}%' if hit is not None else '')},
        {'key': 'balance', 'label': '能量平衡', 'score': balance,
         'detail': f'日均摄入 {intake} kcal，参考目标 {target:.0f} kcal'
                   if intake is not None and target else '需有饮食记录及热量参考目标'},
        {'key': 'weight_trend', 'label': '体重趋势',
         'score': score((bmi_points + trend) / 2) if bmi is not None else trend,
         'detail': f'体重变化 {rate:+.2f} kg/周' if rate is not None else '至少两个体重测量点才能计算趋势'},
    ]
    if not (sessions or summary['weight_count'] or summary['recorded_meal_days']):
        for dimension in dimensions:
            dimension['score'] = 0
    total = score(sum(d['score'] * w for d, w in zip(dimensions, (0.30, 0.25, 0.25, 0.20))))
    grade = ('卓越' if total >= 85 else '良好' if total >= 70 else '稳步提升' if total >= 50
             else '需关注' if total else '待建档')

    run = next(kind for kind in kinds if kind['kind'] == 'run')
    if run['sessions'] >= 3 and run['sessions'] * 7 / days >= 3:
        movement = ('accent', '跑步记录活跃', f"区间跑步 {run['sessions']} 次，共 {run['km']:.2f} km。")
    elif sessions:
        movement = ('info', '区间运动', dimensions[0]['detail'] + '。')
    else:
        movement = ('info', '开始记录运动', '该区间暂无运动记录。')
    if hit is not None and hit < 50:
        food = ('warn', '留意热量目标', f'有饮食记录的日期中，{100 - hit:.1f}% 超过每日热量目标。')
    elif intake is not None:
        food = ('info', '饮食记录', f'有记录的日期平均摄入 {intake} kcal，覆盖区间的 {coverage:.1f}%。')
    else:
        food = ('info', '开始记录饮食', '该区间暂无饮食记录。')
    if direction in ('lose', 'gain'):
        title = '减重目标' if direction == 'lose' else '增重目标'
        weight = ('info', title, f'当前目标为 {goals.target_kg:.2f} kg。' + dimensions[-1]['detail'] + '。')
    elif summary['weight_count']:
        weight = ('info', '体重记录', dimensions[-1]['detail'] + '。')
    else:
        weight = ('info', '开始记录体重', '该区间暂无体重测量记录。')
    insights = [{'tone': tone, 'title': title, 'detail': detail}
                for tone, title, detail in (movement, food, weight)]
    return {'total': total, 'grade': grade, 'dimensions': dimensions, 'insights': insights}


_HEALTH_METRICS = {
    'workout_minutes': ('运动时长', 'activity', 'green', '分钟', 'trend_bars',
                        '检查训练安排，给接下来一周留出运动时间。'),
    'workout_burn': ('运动消耗', 'flame', 'orange', 'kcal', 'trend_bars',
                     '核对训练时长和消耗记录是否完整。'),
    'active_freq': ('活跃频次', 'calendarCheck', 'blue', '次/周', 'compare_bars',
                    '提前安排下一周的训练日期。'),
    'run_pace': ('跑步配速', 'gauge', 'blue', '分/km', 'trend_line',
                 '下次在相近路线和强度下记录配速，便于比较。'),
    'daily_intake': ('饮食摄入', 'utensils', 'amber', 'kcal', 'trend_bars',
                     '连续记录几天的完整饮食，再核对日均摄入与目标。'),
    'calorie_hit': ('控卡达标', 'target', 'green', '%', 'compare_bars',
                    '回看超出目标那几天的饮食记录。'),
    'energy_net': ('能量净值', 'zap', 'orange', 'kcal', 'compare_bars',
                   '核对同一天的饮食和运动记录，再观察净值趋势。'),
    'weight_trend': ('体重趋势', 'trendingDown', 'purple', 'kg', 'trend_line',
                     '在相近条件下继续称重，用多次记录观察趋势。'),
}


def build_health_summary(
    analysis: Analysis, energy: list[dict], profile: Profile | None,
    progress: Progress, metabolism: dict, today: date,
) -> dict[str, Any]:
    """Compare observed health metrics across two parts of the selected interval."""
    days = len(energy)
    recent_days = 7 if days >= 14 else days // 2 if days >= 4 else days
    baseline_days = days - recent_days
    recent_start = energy[baseline_days]['day']
    recent_label = f'近 {recent_days} 天'
    baseline_label = f'前 {baseline_days} 天' if baseline_days else ''
    items = []

    def window_values(points):
        before = [value for day, value in points if day < recent_start and value is not None]
        after = [value for day, value in points if day >= recent_start and value is not None]
        return before, after

    def averages(points):
        return tuple(mean(values) if values else None for values in window_values(points))

    def add(metric, values, good, points=(), detail=''):
        baseline, recent = values
        category, icon, color, unit, chart_type, _ = _HEALTH_METRICS[metric]
        delta = recent - baseline if recent is not None and baseline is not None else None
        if recent is None:
            headline = f'{recent_label}暂无{category}记录'
            if baseline is not None:
                headline += f'，{baseline_label}为 {baseline:.2f} {unit}'
        else:
            label = f'日均{category}' if chart_type == 'trend_bars' or metric == 'energy_net' else category
            headline = f'{recent_label}，{label}为 {recent:.2f} {unit}'
            if delta is not None:
                change = f'{abs(delta):.2f}'
                delta_unit = '个百分点' if unit == '%' else unit
                comparison = ('持平' if round(delta, 2) == 0 else
                              f'{"上升" if delta > 0 else "下降"} {change} {delta_unit}')
                headline += f'，较{baseline_label}{comparison}'
        if detail:
            headline += f'，{detail}'
        items.append({
            'id': metric, 'category': category, 'icon': icon, 'color': color,
            'status': 'good' if good else 'attention',
            'status_label': '还不错' if good else '要留意',
            'headline': headline + '。', 'chart_type': chart_type, 'unit': unit,
            'baseline_value': round(float(baseline), 2) if baseline is not None else None,
            'recent_value': round(float(recent), 2) if recent is not None else None,
            'delta_value': round(float(delta), 2) if delta is not None else None,
            'baseline_label': baseline_label, 'recent_label': recent_label,
            'series': [{'day': day, 'value': round(value, 2) if value is not None else None,
                        'is_recent': day >= recent_start} for day, value in points],
        })

    goals = progress.goals
    if any(row['workout_count'] for row in energy):
        for metric, field, minimum in (
            ('workout_minutes', 'workout_minutes', 15), ('workout_burn', 'burn_kcal', 0),
        ):
            points = [(row['day'], row[field]) for row in energy]
            baseline, recent = averages(points)
            # Treat a drop of 20% or more as significant when recent training continues.
            good = recent > 0 and (
                (baseline is not None and recent > baseline)
                or (recent >= minimum and (not baseline or recent > baseline * 0.8))
            )
            add(metric, (baseline, recent), good, points, detail='按窗口内全部日期计算日均值')

        before, after = window_values([(row['day'], row['workout_count']) for row in energy])
        baseline = 7 * mean(before) if before else None
        recent = 7 * mean(after)
        target = goals.weekly_sessions
        good = recent > 0 and (
            (target is not None and recent >= target)
            or (baseline is not None and recent > baseline)
            or (target is None and (baseline is None or recent >= baseline))
        )
        add('active_freq', (baseline, recent), good,
            detail=f'每周目标 {target} 次' if target is not None else '')

    pace = [(day.isoformat(), value) for day, value in sorted(analysis.pace_by_day.items())]
    if pace:
        baseline, recent = averages(pace)
        add('run_pace', (baseline, recent),
            recent is not None and (baseline is None or recent - baseline <= 0.25 + 1e-9), pace)

    # A recorded zero remains a real intake. Days without meals have unknown intake and net energy.
    intake = [(row['day'], row['intake_kcal']) for row in energy]
    direction = metabolism['goal_direction']
    if direction == 'unknown' and progress.latest is not None and goals.target_kg is not None:
        gap = goals.target_kg - progress.latest.kg
        direction = 'lose' if gap < -0.3 else 'gain' if gap > 0.3 else 'maintain'
    if any(value is not None for _, value in intake):
        baseline, recent = averages(intake)
        target = goals.daily_kcal
        low, high = metabolism['suggested_kcal_min'], metabolism['suggested_kcal_max']
        detail = ''
        good = recent is not None
        if target is not None:
            good = recent is not None and (recent >= target if direction == 'gain' else recent <= target)
            detail = f'每日摄入目标 {target} kcal'
        elif low is not None and high is not None:
            good = recent is not None and low <= recent <= high
            detail = f'建议摄入范围 {low}–{high} kcal'
        add('daily_intake', (baseline, recent), good, intake, detail)

        if target is not None:
            rates = tuple(_pct(sum(v <= target for v in values), len(values)) if values else None
                          for values in window_values(intake))
            add('calorie_hit', rates, rates[1] is not None and rates[1] >= 70,
                detail=f'按有记录且摄入不超过 {target} kcal 的日期统计')

        net = [(row['day'], row['net_kcal']) for row in energy]
        baseline, recent = averages(net)
        good = recent is not None
        if baseline is not None and recent is not None:
            if direction == 'lose':
                good = recent <= baseline
            elif direction == 'gain':
                good = recent >= baseline
        add('energy_net', (baseline, recent), good, detail='仅统计有饮食记录的日期')

    weights = [(point.day.isoformat(), point.kg) for point in analysis.weights]
    if weights:
        baseline, recent = averages(weights)
        _, recent_weights = window_values(weights)
        reference = baseline if baseline is not None else (
            recent_weights[0] if len(recent_weights) > 1 else None
        )
        observed = recent if baseline is not None else (recent_weights[-1] if recent_weights else None)
        good = recent is not None
        target = goals.target_kg
        detail = f'目标体重 {target:.2f} kg' if target is not None else ''
        if observed is not None:
            if target is not None:
                gap = abs(observed - target)
                good = gap <= 0.3 or (reference is not None and gap < abs(reference - target))
            elif profile is not None:
                height_squared = (profile.height_cm / 100) ** 2
                bmi = observed / height_squared
                distance = max(18.5 - bmi, bmi - 24.9, 0)
                reference_bmi = reference / height_squared if reference is not None else bmi
                good = distance == 0 or distance < max(18.5 - reference_bmi, reference_bmi - 24.9, 0)
                detail = f'用于判断的 BMI 为 {bmi:.1f}'
        if len(weights) >= 2:
            change = weights[-1][1] - weights[0][1]
            endpoint = f'区间末次较首次变化 {change:+.2f} kg'
            detail = f'{detail}，{endpoint}' if detail else endpoint
        add('weight_trend', (baseline, recent), good, weights, detail)

    items.sort(key=lambda item: item['status'] != 'attention')
    attention = sum(item['status'] == 'attention' for item in items)
    good = len(items) - attention
    if items:
        focus = items[0]
        suggestion = (_HEALTH_METRICS[focus['id']][-1] if attention
                      else '继续按相近的频率记录，便于下次比较。')
        ai_summary = f'这个区间有 {attention} 项要留意、{good} 项还不错。{focus["headline"]}{suggestion}'
    else:
        ai_summary = '这个区间还没有健康记录。可以先完善档案，记录一次运动、一餐饮食或一次体重。'
    return {
        'updated_at': today.isoformat(), 'start': energy[0]['day'], 'end': energy[-1]['day'],
        'recent_label': recent_label, 'baseline_label': baseline_label,
        'total_changes': len(items), 'attention_count': attention, 'good_count': good,
        'ai_summary': ai_summary, 'items': items,
    }


def build_deep_analysis(
    analysis: Analysis, workouts, meals, historical_meal_days: int, profile: Profile | None,
    progress: Progress, today: date,
) -> dict[str, Any]:
    daily_workouts = defaultdict(list)
    for row in workouts:
        daily_workouts[row['day']].append(row)
    honors = build_honors(workouts, historical_meal_days, progress.weight_pct, today)
    interval_workouts, energy, active = [], [], set()
    for day, intake in analysis.intake_by_day.items():
        iso = day.isoformat()
        sessions = daily_workouts.get(iso, ())
        interval_workouts.extend(sessions)
        if sessions:
            active.add(day)
        burn = sum(row['kcal'] for row in sessions)
        energy.append({
            'day': iso, 'intake_kcal': intake, 'burn_kcal': burn,
            'net_kcal': intake - burn if intake is not None else None,
            'workout_minutes': sum(row['minutes'] for row in sessions), 'workout_count': len(sessions),
        })
    intakes = [row['intake_kcal'] for row in energy if row['intake_kcal'] is not None]
    minutes = sum(analysis.minutes_by_kind.values())
    burn = sum(row['burn_kcal'] for row in energy)
    target = progress.goals.daily_kcal
    hit = sum(value <= target for value in intakes) if target is not None and intakes else None
    summary = {
        'total_days': len(energy), 'active_count': len(active), 'active_pct': round(analysis.active_pct, 1),
        'total_workouts': len(interval_workouts), 'total_minutes': minutes,
        'avg_daily_minutes': round(minutes / len(energy), 1), 'total_burn_kcal': burn,
        'avg_workout_kcal': round(burn / len(interval_workouts), 1) if interval_workouts else 0.0,
        'total_km': round(sum((row['km'] or 0.0 for row in interval_workouts), 0.0), 2),
        'avg_pace': round(mean(analysis.pace_by_day.values()), 2) if analysis.pace_by_day else None,
        'recorded_meal_days': len(intakes), 'avg_intake_kcal': _mean_int(intakes),
        'total_intake_kcal': sum(intakes), 'calorie_goal_hit_days': hit,
        'calorie_goal_hit_pct': _pct(hit, len(intakes)) if hit is not None else None,
        'avg_net_kcal': _mean_int([d['net_kcal'] for d in energy if d['net_kcal'] is not None]),
        'current_streak': honors['personal_records']['current_streak'],
        'longest_streak_in_range': _longest_streak(active),
        **_weight_summary(analysis.weights, progress.goals.target_kg, today),
    }
    weekday, kinds = _training_stats(interval_workouts, minutes)
    slots, foods = _nutrition_stats(meals, len(intakes), sum(intakes))
    metabolism = _metabolism(profile, progress, summary)
    return {
        'summary': summary, 'energy_by_day': energy, 'weekday_distribution': weekday,
        'kind_stats': kinds, 'weekly_stats': _weekly_stats(energy, analysis.weights),
        'slot_stats': slots, 'top_foods': foods, 'weight_ma7': _moving_average(analysis.weights),
        'metabolism': metabolism, 'health_score': _health_score(summary, kinds, metabolism, progress, profile),
        'health_summary': build_health_summary(analysis, energy, profile, progress, metabolism, today),
        **honors,
    }
