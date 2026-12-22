"""FitPulse 预设测试账号定义与多样化示例数据生成器。

所有示例数据均通过正式业务服务（FitPulseService）写入，确保 100% 符合
schema 约束、业务校验与基准体重计算规则；日期统一相对运行当天生成，
保证任何时间打开应用都能完整体验今日、本周、近 7 天与近 30 天视图。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

from fitpulse.models import Kind, MealInput, Slot, WorkoutInput
from fitpulse.services import FitPulseService
from fitpulse.storage import Database


@dataclass(frozen=True)
class PresetAccountSpec:
    """内置测试账号的元信息与场景标签。"""

    id: str
    name: str
    tag: str
    subtitle: str
    avatar_fg: str
    avatar_bg: str
    badge_tone: str


PRESET_ACCOUNTS: tuple[PresetAccountSpec, ...] = (
    PresetAccountSpec(
        id="lin_ran",
        name="林然",
        tag="科学减脂",
        subtitle="BMI 24.3 超重 · 减重进行中 · 热量与配速稳步向好",
        avatar_fg="#0B8C75",
        avatar_bg="#E6F7F3",
        badge_tone="success",
    ),
    PresetAccountSpec(
        id="su_wan",
        name="苏晚",
        tag="增肌塑形",
        subtitle="BMI 18.3 偏瘦 · 增重方向目标 · 今日热量恰好达标",
        avatar_fg="#6D28D9",
        avatar_bg="#F5F3FF",
        badge_tone="violet",
    ),
    PresetAccountSpec(
        id="chen_hao",
        name="陈浩",
        tag="跑步达人",
        subtitle="BMI 20.5 正常 · 体重已达标 · 高频训练与多页历史",
        avatar_fg="#1D4ED8",
        avatar_bg="#EFF6FF",
        badge_tone="info",
    ),
    PresetAccountSpec(
        id="zhou_ming",
        name="周明",
        tag="控卡预警",
        subtitle="BMI 29.1 肥胖 · 今日热量超标 · 体重反弹与缺练预警",
        avatar_fg="#B45309",
        avatar_bg="#FFFBEB",
        badge_tone="warning",
    ),
    PresetAccountSpec(
        id="new_user",
        name="体验新用户",
        tag="空白账号",
        subtitle="全新空白数据 · 适合测试首次建档与空态引导",
        avatar_fg="#475569",
        avatar_bg="#EDF2F0",
        badge_tone="neutral",
    ),
)

PRESET_ACCOUNT_IDS: frozenset[str] = frozenset(spec.id for spec in PRESET_ACCOUNTS)


def _d(today: date, days_ago: int) -> date:
    return today - timedelta(days=days_ago)


def _seed_lin_ran(svc: FitPulseService, today: date) -> None:
    """账号 1：林然 — 科学减脂进行中（BMI 超重 -> 稳步下降，饮食达标，全运动类型覆盖）。"""
    # 先写入最早一次体重，再设定目标以自动锁定起始基准 77.2 kg
    svc.save_weight(_d(today, 29), 77.2)
    svc.save_goals(target_kg=69.0, weekly_sessions=4, daily_kcal=1800)

    weights = [
        (26, 76.8),
        (23, 76.5),
        (20, 76.1),
        (17, 75.9),
        (14, 75.4),
        (11, 75.0),
        (8, 74.7),
        (6, 74.4),
        (4, 74.1),
        (2, 73.8),
        (0, 73.6),
    ]
    for days_ago, kg in weights:
        svc.save_weight(_d(today, days_ago), kg)

    svc.save_profile(
        age=26,
        height_cm=174.0,
        goal_text="稳步减脂至 69kg，养成每周 4 次规律有氧与轻控卡习惯",
    )

    # 动态安排本周运动次数为 2 次（保证周一与周中均呈“进行中·还差 2 次”）
    week_offsets = [0, 0] if today.weekday() == 0 else [0, 1]
    this_week_workouts: list[tuple[int, Kind, int, float | None, int]] = [
        (week_offsets[0], "run", 33, 6.0, 355),
        (week_offsets[1], "walk", 25, 2.2, 115),
    ]

    min_hist = today.weekday() + 1
    history_workouts: list[tuple[int, Kind, int, float | None, int]] = [
        (max(2, min_hist + 1), "gym", 45, None, 260),
        (max(3, min_hist + 2), "run", 34, 6.0, 350),
        (max(5, min_hist + 4), "cycle", 42, 13.5, 340),
        (max(7, min_hist + 6), "run", 31, 5.3, 315),
        (max(9, min_hist + 8), "swim", 35, 1.2, 330),
        (max(11, min_hist + 10), "gym", 50, None, 285),
        (max(13, min_hist + 12), "run", 32, 5.2, 310),
        (max(15, min_hist + 14), "walk", 40, 3.4, 175),
        (max(17, min_hist + 16), "run", 30, 4.8, 295),
        (max(19, min_hist + 18), "cycle", 45, 14.0, 360),
        (max(21, min_hist + 20), "gym", 40, None, 240),
        (max(23, min_hist + 22), "run", 28, 4.4, 275),
        (max(25, min_hist + 24), "walk", 35, 3.0, 150),
        (max(27, min_hist + 26), "run", 26, 4.0, 255),
    ]
    for offset, kind, minutes, km, kcal in this_week_workouts + history_workouts:
        if offset <= 29:
            svc.add_workout(WorkoutInput(_d(today, offset), kind, minutes, km, kcal))

    # 今日饮食合计 1460 kcal（目标 1800 -> 剩余 340 kcal）
    today_meals: list[tuple[Slot, str, float, str, int]] = [
        ("breakfast", "全麦吐司", 2, "片", 180),
        ("breakfast", "水煮鸡蛋", 2, "个", 150),
        ("breakfast", "无糖豆浆", 300, "毫升", 90),
        ("lunch", "杂粮米饭", 150, "克", 180),
        ("lunch", "香煎鸡胸肉", 150, "克", 240),
        ("lunch", "蒜蓉西兰花", 200, "克", 90),
        ("dinner", "清蒸鲈鱼", 160, "克", 210),
        ("dinner", "蒸红薯", 150, "克", 150),
        ("dinner", "凉拌黄瓜", 1, "盘", 60),
        ("snack", "无糖希腊酸奶", 1, "杯", 110),
    ]
    for slot, food, qty, unit, kcal in today_meals:
        svc.add_meal(MealInput(today, slot, food, qty, unit, kcal))

    # 历史饮食（近 14 天，刻意留出 1 天未记录便于图表观察）
    daily_templates: list[list[tuple[Slot, str, float, str, int]]] = [
        [
            ("breakfast", "燕麦牛奶杯", 1, "杯", 340),
            ("lunch", "照烧鸡腿轻食碗", 1, "份", 610),
            ("dinner", "虾仁豆腐汤面", 1, "碗", 520),
            ("snack", "苹果", 1, "个", 95),
        ],
        [
            ("breakfast", "全麦三明治", 1, "份", 380),
            ("lunch", "清炒牛肉配糙米", 1, "份", 640),
            ("dinner", "水煮鸡胸沙拉", 1, "份", 460),
            ("snack", "低脂酸奶", 150, "克", 110),
        ],
        [
            ("breakfast", "紫薯配水煮蛋", 1, "份", 320),
            ("lunch", "番茄龙利鱼饭", 1, "份", 590),
            ("dinner", "冬瓜丸子汤配玉米", 1, "份", 490),
            ("snack", "蓝莓", 100, "克", 60),
        ],
    ]
    for offset in range(1, 15):
        if offset == 9:
            continue
        template = daily_templates[offset % len(daily_templates)]
        for slot, food, qty, unit, kcal in template:
            svc.add_meal(MealInput(_d(today, offset), slot, food, qty, unit, kcal))


def _seed_su_wan(svc: FitPulseService, today: date) -> None:
    """账号 2：苏晚 — 偏瘦增肌（增重方向目标 50%，今日热量恰好 2400 kcal 达标，本周运动已达标）。"""
    svc.save_weight(_d(today, 28), 49.2)
    svc.save_goals(target_kg=54.0, weekly_sessions=2, daily_kcal=2400)

    weights = [
        (24, 49.5),
        (21, 49.8),
        (18, 50.1),
        (14, 50.4),
        (10, 50.8),
        (7, 51.0),
        (4, 51.3),
        (1, 51.5),
        (0, 51.6),
    ]
    for days_ago, kg in weights:
        svc.save_weight(_d(today, days_ago), kg)

    svc.save_profile(
        age=23,
        height_cm=168.0,
        goal_text="规律力量训练并保证高蛋白摄入，健康增重至 54kg",
    )

    # 本周已达标（2/2）：周一安排 2 场（快走热身 + 器械力量），周二起分散到今天与昨天
    if today.weekday() == 0:
        week_workouts: list[tuple[int, Kind, int, float | None, int]] = [
            (0, "walk", 20, 1.8, 85),
            (0, "gym", 55, None, 310),
        ]
    else:
        week_workouts = [
            (0, "gym", 55, None, 310),
            (1, "walk", 25, 2.1, 100),
        ]

    min_hist = today.weekday() + 1
    history_workouts: list[tuple[int, Kind, int, float | None, int]] = [
        (max(2, min_hist + 1), "gym", 60, None, 330),
        (max(4, min_hist + 3), "swim", 40, 1.0, 290),
        (max(6, min_hist + 5), "gym", 50, None, 285),
        (max(9, min_hist + 8), "run", 22, 3.5, 210),
        (max(12, min_hist + 11), "gym", 55, None, 315),
        (max(15, min_hist + 14), "walk", 30, 2.5, 115),
        (max(18, min_hist + 17), "gym", 50, None, 295),
        (max(21, min_hist + 20), "run", 24, 3.8, 225),
        (max(24, min_hist + 23), "gym", 55, None, 305),
        (max(27, min_hist + 26), "swim", 35, 0.9, 260),
    ]
    for offset, kind, minutes, km, kcal in week_workouts + history_workouts:
        if offset <= 28:
            svc.add_workout(WorkoutInput(_d(today, offset), kind, minutes, km, kcal))

    # 今日饮食恰好 2400 kcal（kcal_left == 0 -> “恰好达标”）
    today_meals: list[tuple[Slot, str, float, str, int]] = [
        ("breakfast", "燕麦牛奶坚果粥", 1, "碗", 380),
        ("breakfast", "全蛋煎蛋", 2, "个", 190),
        ("breakfast", "香蕉", 1, "根", 110),
        ("lunch", "香煎黑椒牛排", 200, "克", 460),
        ("lunch", "糙米饭", 200, "克", 260),
        ("lunch", "烤南瓜时蔬", 1, "份", 140),
        ("dinner", "三文鱼牛油果波奇饭", 1, "份", 560),
        ("snack", "乳清蛋白奶昔", 1, "杯", 180),
        ("snack", "每日混合坚果", 1, "份", 120),
    ]
    for slot, food, qty, unit, kcal in today_meals:
        svc.add_meal(MealInput(today, slot, food, qty, unit, kcal))

    # 近 12 天高蛋白增肌饮食
    hist_templates: list[list[tuple[Slot, str, float, str, int]]] = [
        [
            ("breakfast", "花生酱全麦吐司配牛奶", 1, "份", 560),
            ("lunch", "牛肉意面配烤鸡胸", 1, "份", 820),
            ("dinner", "煎三文鱼配土豆泥", 1, "份", 680),
            ("snack", "蛋白棒与酸奶", 1, "份", 310),
        ],
        [
            ("breakfast", "芝士鸡蛋贝果", 1, "个", 590),
            ("lunch", "嫩煎鸡腿饭", 1, "份", 850),
            ("dinner", "鲜虾蛋炒糙米", 1, "份", 640),
            ("snack", "香蕉牛奶昔", 1, "杯", 340),
        ],
    ]
    for offset in range(1, 13):
        template = hist_templates[offset % len(hist_templates)]
        for slot, food, qty, unit, kcal in template:
            svc.add_meal(MealInput(_d(today, offset), slot, food, qty, unit, kcal))


def _seed_chen_hao(svc: FitPulseService, today: date) -> None:
    """账号 3：陈浩 — 跑步达人（BMI 正常，体重 100% 已达标，高频多页记录 + 同日多跑 + 0 kcal 边界）。"""
    svc.save_weight(_d(today, 29), 68.0)
    svc.save_goals(target_kg=65.0, weekly_sessions=5, daily_kcal=2300)

    weights = [
        (27, 67.7),
        (25, 67.4),
        (22, 67.0),
        (20, 66.8),
        (18, 66.5),
        (15, 66.2),
        (13, 65.9),
        (11, 65.7),
        (9, 65.5),
        (7, 65.3),
        (5, 65.2),
        (3, 65.0),
        (1, 64.9),
        (0, 64.8),
    ]
    for days_ago, kg in weights:
        svc.save_weight(_d(today, days_ago), kg)

    svc.save_profile(
        age=31,
        height_cm=178.0,
        goal_text="备战春季半程马拉松，稳固 4′50″ 配速并维持理想体重",
    )

    # 28 条运动记录（测试分页翻页），包含今天同日 2 次跑步（测试同日配速合并计算）
    workouts: list[tuple[int, Kind, int, float | None, int]] = [
        (0, "run", 25, 5.0, 310),
        (0, "run", 35, 7.5, 460),
        (1, "cycle", 55, 22.0, 520),
        (2, "run", 48, 10.0, 610),
        (3, "gym", 40, None, 240),
        (4, "run", 38, 8.0, 485),
        (5, "swim", 45, 1.8, 430),
        (6, "run", 62, 12.8, 760),
        (7, "walk", 30, 3.0, 130),
        (8, "run", 40, 8.2, 495),
        (9, "gym", 35, None, 215),
        (10, "run", 49, 10.0, 605),
        (11, "cycle", 60, 24.5, 560),
        (12, "run", 30, 6.0, 365),
        (13, "swim", 40, 1.6, 390),
        (14, "run", 58, 11.8, 710),
        (15, "gym", 40, None, 235),
        (16, "run", 36, 7.2, 440),
        (17, "walk", 25, 2.4, 105),
        (18, "run", 51, 10.0, 615),
        (19, "cycle", 50, 20.0, 480),
        (20, "run", 28, 5.5, 335),
        (21, "swim", 35, 1.4, 340),
        (22, "run", 46, 9.0, 545),
        (24, "gym", 45, None, 260),
        (25, "run", 52, 10.0, 620),
        (27, "cycle", 45, 18.0, 430),
        (29, "run", 32, 6.2, 375),
    ]
    for offset, kind, minutes, km, kcal in workouts:
        svc.add_workout(WorkoutInput(_d(today, offset), kind, minutes, km, kcal))

    # 今日饮食合计 1980 kcal（目标 2300 -> 剩余 320 kcal）
    today_meals: list[tuple[Slot, str, float, str, int]] = [
        ("breakfast", "全麦贝果", 1, "个", 290),
        ("breakfast", "水煮蛋", 2, "个", 150),
        ("breakfast", "脱脂牛奶", 300, "毫升", 110),
        ("lunch", "番茄肉酱意面", 1, "份", 640),
        ("lunch", "烤鸡胸沙拉", 1, "份", 240),
        ("dinner", "清炖牛肉面", 1, "碗", 470),
        ("snack", "冰美式黑咖啡", 350, "毫升", 0),
        ("snack", "能量香蕉", 1, "根", 80),
    ]
    for slot, food, qty, unit, kcal in today_meals:
        svc.add_meal(MealInput(today, slot, food, qty, unit, kcal))

    # 历史 15 天饮食（60 条以上，覆盖历史分页；第 16 天单独放一条 0 kcal 白开水测试零热量边界）
    hist_templates: list[list[tuple[Slot, str, float, str, int]]] = [
        [
            ("breakfast", "燕麦鸡蛋煎饼", 1, "份", 460),
            ("lunch", "烤鸡腿糙米饭", 1, "份", 760),
            ("dinner", "清蒸鳕鱼配荞麦面", 1, "份", 620),
            ("snack", "无糖酸奶与蓝莓", 1, "杯", 180),
        ],
        [
            ("breakfast", "全麦三明治配黑咖啡", 1, "份", 430),
            ("lunch", "牛肉拌饭", 1, "份", 810),
            ("dinner", "海鲜蔬菜乌冬面", 1, "碗", 650),
            ("snack", "运动补给香蕉", 1, "根", 105),
        ],
        [
            ("breakfast", "紫薯玉米配牛奶", 1, "份", 480),
            ("lunch", "香煎三文鱼米饭套餐", 1, "份", 790),
            ("dinner", "鸡胸肉时蔬意面", 1, "份", 640),
            ("snack", "冰美式黑咖啡", 300, "毫升", 0),
        ],
    ]
    for offset in range(1, 16):
        template = hist_templates[offset % len(hist_templates)]
        for slot, food, qty, unit, kcal in template:
            svc.add_meal(MealInput(_d(today, offset), slot, food, qty, unit, kcal))
    svc.add_meal(MealInput(_d(today, 16), "snack", "白开水", 500, "毫升", 0))


def _seed_zhou_ming(svc: FitPulseService, today: date) -> None:
    """账号 4：周明 — 控卡预警（BMI 肥胖，体重反向反弹 0%，今日超标 +660 kcal，本周 0 练，无跑步配速）。"""
    svc.save_weight(_d(today, 27), 84.5)
    svc.save_goals(target_kg=76.0, weekly_sessions=3, daily_kcal=1900)

    weights = [
        (22, 84.8),
        (18, 85.1),
        (13, 85.0),
        (9, 85.5),
        (5, 85.8),
        (2, 86.0),
        (0, 86.2),
    ]
    for days_ago, kg in weights:
        svc.save_weight(_d(today, days_ago), kg)

    svc.save_profile(
        age=38,
        height_cm=172.0,
        goal_text="减少加班夜宵和久坐，三个月内先减重至 76kg",
    )

    # 刻意不安排本周运动（保证 week_count == 0），且全部为 walk/cycle（无 run 测试配速空态）
    min_hist = today.weekday() + 1
    sparse_workouts: list[tuple[int, Kind, int, float | None, int]] = [
        (min_hist + 2, "walk", 20, 1.5, 75),
        (min_hist + 7, "walk", 25, 1.9, 95),
        (min_hist + 12, "cycle", 22, 6.2, 160),
        (min_hist + 18, "walk", 18, 1.3, 65),
        (min_hist + 23, "walk", 30, 2.2, 110),
    ]
    for offset, kind, minutes, km, kcal in sparse_workouts:
        if offset <= 29:
            svc.add_workout(WorkoutInput(_d(today, offset), kind, minutes, km, kcal))

    # 今日饮食合计 2560 kcal（目标 1900 -> 超出 660 kcal 红色预警）
    today_meals: list[tuple[Slot, str, float, str, int]] = [
        ("breakfast", "豆浆油条套餐", 1, "份", 540),
        ("lunch", "红烧排骨盖浇饭", 1, "份", 860),
        ("lunch", "冰镇可乐", 330, "毫升", 140),
        ("dinner", "麻辣香锅外卖", 1, "份", 740),
        ("snack", "珍珠奶茶（七分糖）", 1, "杯", 280),
    ]
    for slot, food, qty, unit, kcal in today_meals:
        svc.add_meal(MealInput(today, slot, food, qty, unit, kcal))

    # 零星历史饮食（留出大量未记录日测试柱状图断档）
    sparse_meal_days: list[tuple[int, list[tuple[Slot, str, float, str, int]]]] = [
        (
            2,
            [
                ("breakfast", "肉包配豆浆", 1, "份", 490),
                ("lunch", "黄焖鸡米饭", 1, "份", 820),
                ("dinner", "烤串拼盘", 1, "份", 960),
            ],
        ),
        (
            4,
            [
                ("lunch", "卤肉饭套餐", 1, "份", 880),
                ("dinner", "牛肉拉面", 1, "碗", 720),
                ("snack", "薯片", 1, "份", 360),
            ],
        ),
        (
            6,
            [
                ("breakfast", "葱油拌面", 1, "碗", 510),
                ("lunch", "炸鸡汉堡套餐", 1, "份", 1080),
                ("dinner", "清粥小菜", 1, "份", 390),
            ],
        ),
        (
            10,
            [
                ("lunch", "鱼香肉丝盖饭", 1, "份", 840),
                ("dinner", "火锅聚餐", 1, "份", 1250),
            ],
        ),
    ]
    for offset, items in sparse_meal_days:
        for slot, food, qty, unit, kcal in items:
            svc.add_meal(MealInput(_d(today, offset), slot, food, qty, unit, kcal))


def _seed_new_user(_svc: FitPulseService, _today: date) -> None:
    """账号 5：体验新用户 — 保持完全空库，用于测试首次使用引导与空态体验。"""


_SEEDERS: dict[str, Callable[[FitPulseService, date], None]] = {
    "lin_ran": _seed_lin_ran,
    "su_wan": _seed_su_wan,
    "chen_hao": _seed_chen_hao,
    "zhou_ming": _seed_zhou_ming,
    "new_user": _seed_new_user,
}


def seed_preset_account(
    account_id: str,
    db: Database,
    *,
    today_fn: Callable[[], date] = date.today,
) -> None:
    """将指定预设账号的测试数据写入空数据库。"""
    seeder = _SEEDERS.get(account_id)
    if seeder is None:
        raise ValueError(f"未知的预设测试账号：{account_id}")
    svc = FitPulseService(db, today_fn=today_fn)
    seeder(svc, today_fn())
