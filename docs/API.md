# FitPulse Python接口 v1

本页定义GUI和业务层共同使用的公开方法。下列签名为开发约定。界面负责输入转换、弹窗与刷新，服务负责校验、计算和事务。一个服务实例绑定一个数据库。

## 公共类型

采用Python 3.12类型标注。日期用 `datetime.date`，下文简写为 `date`。记录对象按字段名构造，可用只读dataclass。类型别名Kind和Slot用Literal限定。

| 类型 | 字段或允许值 |
| --- | --- |
| Kind | run 跑步、walk 步行、cycle 骑行、swim 游泳、gym 健身 |
| Slot | breakfast 早餐、lunch 午餐、dinner 晚餐、snack 加餐 |
| Weight | day: date, kg: float |
| Profile | age: int, height_cm: float, goal_text: str, latest: Weight或None, bmi: float或None |
| WorkoutInput | day: date, kind: Kind, minutes: int, km: float或None, kcal: int |
| MealInput | day: date, slot: Slot, food: str, quantity: float, unit: str, kcal: int |
| Workout、Meal | 对应Input的全部字段，另加数据库生成的id: int |
| Goals | target_kg: float或None, baseline_kg: float或None, weekly_sessions: int或None, daily_kcal: int或None |
| Page[T] | items: list[T], total: int，total为筛选后未分页的总条数 |

- 日期使用本机自然日。记录日期不得晚于今天。查询包含起止两天，None表示该侧不限，起日不得晚于止日。多条件同时满足才返回。分页从1开始，size取1至100，越界页返回空列表和真实总数。历史列表按日期降序，同日按id降序。
- 年龄、分钟、每周次数和每日目标千卡为正整数，摄入和消耗千卡为非负整数。身高用厘米，体重用千克，数量、身高和体重均大于0。距离用千米，允许0或None。拒绝非有限数值、空白文字和非法枚举。
- 食物数量与单位分开，例如150和“克”。kcal由用户填写该份食物的总热量。运动消耗单独记录。数值计算使用原值，BMI、百分比展示到一位小数。

## 1 个人信息

```python
get_profile() -> Profile | None
save_profile(age: int, height_cm: float, goal_text: str, *, today_kg: float | None = None) -> Profile
```

首次保存需已有体重记录或传入today_kg。传入体重时同步写入今天的测量，覆盖已有值前界面须确认。仅修改资料时省略体重。BMI = 最新体重 ÷ (身高厘米 / 100)²。删除最后一次测量后latest和bmi都为None。

## 2 运动

```python
add_workout(data: WorkoutInput) -> Workout
update_workout(id: int, data: WorkoutInput) -> Workout
delete_workout(id: int) -> None
list_workouts(start: date | None = None, end: date | None = None, *, kind: Kind | None = None, page: int = 1, size: int = 20) -> Page[Workout]
```

## 3 饮食

```python
add_meal(data: MealInput) -> Meal
update_meal(id: int, data: MealInput) -> Meal
delete_meal(id: int) -> None
list_meals(start: date | None = None, end: date | None = None, *, slot: Slot | None = None, page: int = 1, size: int = 20) -> Page[Meal]
daily_intake(day: date) -> int | None
```

两类更新都提交完整表单并保留原id。更换日期后刷新新旧两天的汇总。新增允许同日同内容多条，保存期间禁用按钮，结果不确定时先查列表再决定是否重试。删除成功返回None。无饮食记录时daily_intake返回None。

## 4 体重

```python
save_weight(day: date, kg: float, *, replace: bool = False) -> Weight
delete_weight(day: date) -> None
list_weights(start: date | None = None, end: date | None = None, *, page: int = 1, size: int = 20) -> Page[Weight]
```

同一天重复保存时抛出DUPLICATE_DAY，用户确认后传replace=True覆盖。补录较早日期只影响相应历史数据。折线图使用第6节的完整序列。

## 5 目标与首页

```python
get_goals() -> Goals
save_goals(*, target_kg: float | None, weekly_sessions: int | None, daily_kcal: int | None) -> Goals
get_progress() -> Progress
```

初始Goals各字段为None。保存时提交三项完整值，None清除对应目标。新设或更换目标体重需要已有测量，基准由服务生成。当前目标立即用于本周和今日，不回算历史目标。

Progress包含goals: Goals、latest: Weight或None、week_count: int、intake_kcal: int或None，以及以下三个可空字段。目标未设返回None并提示“设置目标”，缺少所需记录时提示“待记录”。

| 字段 | 计算和提示 |
| --- | --- |
| weight_pct: float | 起始B、当前C、目标T。100×(C−B)/(T−B)，限制在0到100。B=T时，C=T返回100，否则返回0并显示偏差。达到100提示已达标 |
| week_remaining: int | 本周一至今天按运动记录条数计，返回max(目标−week_count, 0)。为0提示已完成 |
| kcal_left: int | 每日目标减今日饮食总量。正数显示剩余，0显示恰好达到，负数显示超出绝对值。无饮食记录返回None |

## 6 统计

```python
analyze(start: date, end: date) -> Analysis
```

取区间全部记录，按日期升序。Analysis的六个字段和空值规则见[统计验收表](ACCEPTANCE.md)。界面可选择最近7天、30天或自定义日期，最近7天含今天和前6天。

## 异常和调用示例

统一抛出 `FitPulseError(code: str, message: str, field: str | None)`。界面按code分支，显示中文message。字段无关时field为None。

| code | 触发条件 | 界面处理 |
| --- | --- | --- |
| INVALID_INPUT | 分钟为0、日期反向等 | 定位字段并解释，如“运动时长请填写正整数分钟” |
| NOT_FOUND | 修改或删除的记录已不存在 | 刷新列表 |
| DUPLICATE_DAY | 重复录入体重 | 展示旧值与新值，允许取消 |
| WEIGHT_REQUIRED | 缺少必要的起始测量 | 引导录入体重 |
| STORAGE_ERROR | 数据库写入或读取失败 | 保留输入，提示检查存储位置后重试 |

以下为独立空库中的预期调用，假设服务对象为svc，测试日期为2026年12月17日。

```python
d = date(2026, 12, 17)
row = svc.add_workout(WorkoutInput(day=d, kind="run", minutes=30, km=5.0, kcal=300))
result = svc.list_workouts(d, d, kind="run")
assert result.total == 1 and result.items[0].id == row.id
svc.delete_workout(row.id)
assert svc.list_workouts(d, d).total == 0
```
