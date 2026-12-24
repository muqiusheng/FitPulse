/**
 * FitPulse API 客户端与通用日期、数值格式化工具。
 */

export class ApiError extends Error {
  constructor(status, code, message, field = null) {
    super(message || "请求失败");
    this.status = status;
    this.code = code || "UNKNOWN";
    this.field = field;
  }
}

async function request(method, path, body = null) {
  const opts = {
    method,
    headers: { Accept: "application/json" },
    cache: "no-store",
  };
  if (body !== null) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const resp = await fetch(path, opts);
  let data = null;
  try {
    data = await resp.json();
  } catch {
    data = null;
  }
  if (!resp.ok) {
    const err = data && data.error ? data.error : {};
    throw new ApiError(
      resp.status,
      err.code || "HTTP_ERROR",
      err.message || `服务返回错误 (${resp.status})`,
      err.field || null
    );
  }
  return data;
}

function buildQuery(params = {}) {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== null && v !== undefined && v !== "") {
      sp.set(k, String(v));
    }
  }
  const qs = sp.toString();
  return qs ? `?${qs}` : "";
}

export const api = {
  meta: () => request("GET", "/api/meta"),
  getAccounts: () => request("GET", "/api/accounts"),
  switchAccount: (id) => request("POST", "/api/accounts/switch", { id }),
  createAccount: (payload) => request("POST", "/api/accounts", payload),
  deleteAccount: (id) => request("DELETE", `/api/accounts/${encodeURIComponent(id)}`),
  resetDemos: (id = null) =>
    request("POST", "/api/accounts/reset-demos", id ? { id } : {}),

  getOverview: () => request("GET", "/api/overview"),
  getProfile: () => request("GET", "/api/profile"),
  saveProfile: (payload) => request("PUT", "/api/profile", payload),
  getGoals: () => request("GET", "/api/goals"),
  saveGoals: (payload) => request("PUT", "/api/goals", payload),

  listWeights: (params) => request("GET", `/api/weights${buildQuery(params)}`),
  saveWeight: (payload) => request("POST", "/api/weights", payload),
  deleteWeight: (day) => request("DELETE", `/api/weights/${encodeURIComponent(day)}`),

  listWorkouts: (params) => request("GET", `/api/workouts${buildQuery(params)}`),
  addWorkout: (payload) => request("POST", "/api/workouts", payload),
  updateWorkout: (id, payload) => request("PUT", `/api/workouts/${id}`, payload),
  deleteWorkout: (id) => request("DELETE", `/api/workouts/${id}`),

  getDailyMeals: (day) => request("GET", `/api/meals/daily${buildQuery({ day })}`),
  listMeals: (params) => request("GET", `/api/meals${buildQuery(params)}`),
  addMeal: (payload) => request("POST", "/api/meals", payload),
  updateMeal: (id, payload) => request("PUT", `/api/meals/${id}`, payload),
  deleteMeal: (id) => request("DELETE", `/api/meals/${id}`),

  getAnalytics: (params) => request("GET", `/api/analytics${buildQuery(params)}`),

  getExportMeta: () => request("GET", "/api/export/meta"),
  saveExport: (payload) => request("POST", "/api/export/save", payload),
  revealExport: (filename) => request("POST", "/api/export/reveal", { filename }),
  buildExportUrl: (params) => `/api/export${buildQuery(params)}`,
};

// ---------------------------------------------------------------------------
// 通用常量、安全转义与领域辅助函数
// ---------------------------------------------------------------------------
export const KIND_LABELS = {
  run: "跑步",
  walk: "步行",
  cycle: "骑行",
  swim: "游泳",
  gym: "健身",
};

export const SLOT_LABELS = {
  breakfast: "早餐",
  lunch: "午餐",
  dinner: "晚餐",
  snack: "加餐",
};

export const KCAL_PER_MIN = {
  run: 10.0,
  walk: 4.5,
  cycle: 8.0,
  swim: 9.5,
  gym: 6.5,
};

export const WORKOUT_PRESETS = [
  { label: "慢跑 30m · 5km", kind: "run", minutes: 30, km: 5.0, kcal: 300 },
  { label: "快走 25m · 2.2km", kind: "walk", minutes: 25, km: 2.2, kcal: 115 },
  { label: "力量健身 45m", kind: "gym", minutes: 45, km: null, kcal: 290 },
  { label: "骑行 40m · 12km", kind: "cycle", minutes: 40, km: 12.0, kcal: 320 },
  { label: "游泳 35m · 1.2km", kind: "swim", minutes: 35, km: 1.2, kcal: 330 },
];

export const COMMON_FOOD_PRESETS = [
  { label: "无糖黑咖啡 0", food: "无糖黑咖啡", quantity: 1, unit: "杯", kcal: 0, slot: "snack" },
  { label: "水煮鸡蛋 75", food: "水煮鸡蛋", quantity: 1, unit: "个", kcal: 75, slot: "breakfast" },
  { label: "脱脂牛奶 110", food: "脱脂牛奶", quantity: 250, unit: "ml", kcal: 110, slot: "breakfast" },
  { label: "鸡胸肉沙拉 280", food: "鸡胸肉藜麦沙拉", quantity: 1, unit: "份", kcal: 280, slot: "lunch" },
  { label: "杂粮米饭 180", food: "杂粮米饭", quantity: 150, unit: "g", kcal: 180, slot: "lunch" },
  { label: "清蒸鱼配时蔬 320", food: "清蒸鲈鱼配时蔬", quantity: 1, unit: "份", kcal: 320, slot: "dinner" },
  { label: "香蕉 90", food: "香蕉", quantity: 1, unit: "根", kcal: 90, slot: "snack" },
];

export function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function fmtNum(n) {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return "—";
  return Number(n).toLocaleString("zh-CN");
}

export function fmtKg(v) {
  if (v === null || v === undefined) return "—";
  return Number(v).toFixed(1);
}

export function fmtPace(minPerKm) {
  if (minPerKm === null || minPerKm === undefined || !Number.isFinite(minPerKm)) return "—";
  const mins = Math.floor(minPerKm);
  const secs = Math.round((minPerKm - mins) * 60);
  if (secs === 60) return `${mins + 1}'00"/km`;
  return `${mins}'${String(secs).padStart(2, "0")}"/km`;
}

export function shiftIsoDate(iso, deltaDays) {
  const [y, m, d] = iso.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + deltaDays));
  return dt.toISOString().slice(0, 10);
}

export function shortDay(iso) {
  if (!iso || iso.length < 10) return iso || "";
  return `${iso.slice(5, 7)}/${iso.slice(8, 10)}`;
}

export function formatChineseDate(iso) {
  if (!iso) return "";
  const [y, m, d] = iso.split("-").map(Number);
  const dt = new Date(y, m - 1, d);
  const weekdays = ["星期日", "星期一", "星期二", "星期三", "星期四", "星期五", "星期六"];
  return `${m} 月 ${d} 日 ${weekdays[dt.getDay()]}`;
}

export function getTimeGreeting() {
  const h = new Date().getHours();
  if (h < 6) return "夜深了";
  if (h < 11) return "早上好";
  if (h < 14) return "中午好";
  if (h < 18) return "下午好";
  return "晚上好";
}

export function bmiCategory(bmi) {
  if (bmi === null || bmi === undefined) {
    return { label: "待建档", tone: "muted", pct: 0 };
  }
  let label = "正常";
  let tone = "accent";
  if (bmi < 18.5) {
    label = "偏瘦";
    tone = "info";
  } else if (bmi < 24.0) {
    label = "正常";
    tone = "accent";
  } else if (bmi < 28.0) {
    label = "超重";
    tone = "warn";
  } else {
    label = "肥胖";
    tone = "danger";
  }
  // 将 BMI [13..36] 映射到标尺百分比
  const clamped = Math.max(13, Math.min(36, bmi));
  const pct = ((clamped - 13) / (36 - 13)) * 100;
  return { label, tone, pct };
}

export function estimateWorkoutKcal(kind, minutes) {
  const factor = KCAL_PER_MIN[kind] || 6.0;
  const mins = Number(minutes) || 0;
  if (mins <= 0) return 0;
  return Math.round(mins * factor);
}
