BEGIN;
CREATE TABLE IF NOT EXISTS profile (
    id INTEGER PRIMARY KEY CHECK(id=1),
    age INTEGER NOT NULL CHECK(age>0),
    height_cm REAL NOT NULL CHECK(height_cm>0),
    goal_text TEXT NOT NULL CHECK(length(trim(goal_text))>0)
) STRICT;

CREATE TABLE IF NOT EXISTS weights (
    day TEXT PRIMARY KEY,
    kg REAL NOT NULL CHECK(kg>0)
) STRICT;

CREATE TABLE IF NOT EXISTS workouts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('run','walk','cycle','swim','gym')),
    minutes INTEGER NOT NULL CHECK(minutes>0),
    km REAL CHECK(km>=0),
    kcal INTEGER NOT NULL CHECK(kcal>=0)
) STRICT;
CREATE INDEX IF NOT EXISTS ix_workouts_day ON workouts(day);
CREATE INDEX IF NOT EXISTS ix_workouts_kind_day ON workouts(kind,day);

CREATE TABLE IF NOT EXISTS meals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT NOT NULL,
    slot TEXT NOT NULL CHECK(slot IN ('breakfast','lunch','dinner','snack')),
    food TEXT NOT NULL CHECK(length(trim(food))>0),
    quantity REAL NOT NULL CHECK(quantity>0),
    unit TEXT NOT NULL CHECK(length(trim(unit))>0),
    kcal INTEGER NOT NULL CHECK(kcal>=0)
) STRICT;
CREATE INDEX IF NOT EXISTS ix_meals_day_slot ON meals(day,slot);

CREATE TABLE IF NOT EXISTS goals (
    id INTEGER PRIMARY KEY CHECK(id=1),
    target_kg REAL CHECK(target_kg>0),
    baseline_kg REAL CHECK(baseline_kg>0),
    weekly_sessions INTEGER CHECK(weekly_sessions>0),
    daily_kcal INTEGER CHECK(daily_kcal>0),
    CHECK((target_kg IS NULL) = (baseline_kg IS NULL))
) STRICT;
COMMIT;
