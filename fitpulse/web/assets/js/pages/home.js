/**
 * 概览页（Home）：
 * - 第一主视觉（C 位）：4 维多维健康活力评估（4 圈精密放射刻度同心活力环 + 2×2 四大核心指标 + 代谢参考）
 * - 超紧凑 6 栏近 30 天汇总横条
 * - 今日 3 项实时进度 KPI 卡（今日热量 / 本周训练 / 当前体重与目标）
 * - 7 天 / 30 天平滑体重趋势图 + 今日饮食速记 + 近期运动动态
 * - 空白新账号专属温柔引导卡片
 */

import {
  COMMON_FOOD_PRESETS,
  KIND_LABELS,
  SLOT_LABELS,
  api,
  bmiCategory,
  escapeHtml,
  fmtKg,
  fmtNum,
  fmtPace,
  getTimeGreeting,
} from "../api.js";
import {
  getVitalityStyle,
  renderConcentricActivityRings,
  renderWeightChart,
} from "../charts.js";
import {
  createSegmented,
  openQuickLogDrawer,
  openWorkoutTimerModal,
  showToast,
} from "../components.js";
import { icon } from "../icons.js";

function fmtSigned(val, suffix = "", digits = 1) {
  if (val === null || val === undefined) return "—";
  const num = Number(val);
  const sign = num > 0 ? "+" : "";
  return `${sign}${num.toFixed(digits)}${suffix}`;
}

export async function renderHomePage(root, app) {
  const data = await api.getOverview();
  const { account, profile, progress, today, week_summary: weekSum } = data;
  const goals = progress.goals;

  const vitality = data.vitality || {};
  const health = vitality.health_score || { total: 0, grade: "待建档", dimensions: [], insights: [] };
  const meta = vitality.metabolism || {};
  const vSum = vitality.summary || {};
  // 只取最重要的 4 个维度（后端已返回 4 维，前端再做兜底限制）
  const topDims = (health.dimensions || []).slice(0, 4);

  const dirLabelMap = { lose: "减脂", gain: "增肌", maintain: "维持", unknown: "待建档" };
  const dirLabel = dirLabelMap[meta.goal_direction] || "待建档";
  let predictBadge = "";
  if (vSum.projected_goal_days === 0) {
    predictBadge = `<span class="pill pill-accent">已达成目标体重</span>`;
  } else if (vSum.projected_goal_days > 0 && vSum.projected_goal_date) {
    predictBadge = `<span class="pill pill-info num">预计 ${vSum.projected_goal_date} 达标（约 ${vSum.projected_goal_days} 天）</span>`;
  }

  // KPI 1: 今日热量
  const intake = progress.intake_kcal;
  const dailyGoal = goals.daily_kcal;
  let kcalBadge = `<span class="pill pill-muted">未设目标</span>`;
  let kcalPct = 0;
  let kcalBarClass = "";
  let kcalFoot = intake === null ? "今日尚未记录饮食" : `已记录 ${data.today_meals.length} 项饮食`;
  if (dailyGoal) {
    if (intake === null) {
      kcalBadge = `<span class="pill pill-muted">待记录</span>`;
      kcalFoot = `每日目标 ${fmtNum(dailyGoal)} kcal`;
    } else {
      kcalPct = Math.min(100, Math.round((intake / dailyGoal) * 100));
      const left = progress.kcal_left;
      if (left > 0) {
        kcalBadge = `<span class="pill pill-accent">剩余 ${fmtNum(left)}</span>`;
      } else if (left === 0) {
        kcalBadge = `<span class="pill pill-accent">恰好达标</span>`;
      } else {
        kcalBadge = `<span class="pill pill-warn">超出 ${fmtNum(Math.abs(left))}</span>`;
        kcalBarClass = "warn";
      }
      kcalFoot = `已记录 ${data.today_meals.length} 项 · 达成率 ${kcalPct}%`;
    }
  }

  // KPI 2: 本周训练
  const weekCount = progress.week_count;
  const weekGoal = goals.weekly_sessions;
  let weekBadge = `<span class="pill pill-muted">自由节奏</span>`;
  let weekPct = weekCount > 0 ? 100 : 0;
  if (weekGoal) {
    weekPct = Math.min(100, Math.round((weekCount / weekGoal) * 100));
    if (progress.week_remaining === 0) {
      weekBadge = `<span class="pill pill-accent">本周已达标</span>`;
    } else {
      weekBadge = `<span class="pill pill-muted">还差 ${progress.week_remaining} 次</span>`;
    }
  }
  const weekFoot =
    weekSum.minutes > 0
      ? `累计 ${fmtNum(weekSum.minutes)} 分钟 · 消耗 ${fmtNum(weekSum.kcal)} kcal`
      : "本周还没有训练记录，动起来吧";

  // KPI 3: 当前体重 & BMI
  const latest = progress.latest;
  const weightPct = progress.weight_pct;
  const bmiInfo = bmiCategory(profile?.bmi);
  let weightBadge = `<span class="pill pill-muted">${bmiInfo.label}</span>`;
  if (weightPct !== null) {
    if (weightPct >= 100) {
      weightBadge = `<span class="pill pill-accent">已达目标 100%</span>`;
    } else if (weightPct <= 0) {
      weightBadge = `<span class="pill pill-warn">进度 0.0%</span>`;
    } else {
      weightBadge = `<span class="pill pill-accent">进度 ${weightPct.toFixed(1)}%</span>`;
    }
  }
  let weightFoot = "暂未录入体重";
  if (latest) {
    const bmiPart = profile?.bmi ? `BMI ${profile.bmi.toFixed(1)} (${bmiInfo.label})` : "未完善身高";
    const targetPart = goals.target_kg ? ` · 目标 ${fmtKg(goals.target_kg)} kg` : "";
    weightFoot = `${latest.day} · ${bmiPart}${targetPart}`;
  }

  const quickFoods =
    data.recent_foods && data.recent_foods.length >= 3
      ? data.recent_foods.slice(0, 4)
      : COMMON_FOOD_PRESETS.slice(0, 4);

  const weightDeltaTxt =
    vSum.weight_delta !== null && vSum.weight_delta !== undefined
      ? fmtSigned(vSum.weight_delta, " kg", 1)
      : "—";

  root.innerHTML = `
    <div class="page-enter" style="display:flex;flex-direction:column;gap:18px;">
      <header class="page-header">
        <div>
          <h1 class="page-title">${getTimeGreeting()}，${escapeHtml(account.name)}</h1>
        </div>
        <div class="header-actions">
          <button type="button" class="btn" id="btnHomeTimer">${icon("timer", 15)} 训练计时</button>
          <button type="button" class="btn" id="btnQuickWeight">${icon("scale", 15)} 记体重</button>
          <button type="button" class="btn" id="btnQuickWorkout">${icon("activity", 15)} 记运动</button>
          <button type="button" class="btn btn-primary" id="btnQuickAny">${icon("plus", 15)} 快速记一笔</button>
        </div>
      </header>

      ${
        !data.has_any_data
          ? `
          <section class="onboarding-banner">
            <div style="max-width:560px;">
              <div class="pill pill-accent" style="margin-bottom:10px;">${icon("sparkles", 13)} 新账号启程</div>
              <h2 style="font-size:18px;font-weight:700;letter-spacing:-0.02em;margin-bottom:6px;">欢迎来到 FitPulse，先用 30 秒建好你的专属档案</h2>
              <p class="muted" style="font-size:13px;">填写年龄、身高和初始体重后，系统会自动计算 BMI 并追踪你的体重、饮食与训练进度；也可以直接点击右上角先记第一笔数据。</p>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button type="button" class="btn btn-primary" id="btnGoProfile">去完善档案与目标 ${icon("arrowRight", 14)}</button>
              <button type="button" class="btn" id="btnFirstLog">先记第一笔运动</button>
            </div>
          </section>`
          : ""
      }

      <!-- 4 维多维健康活力评估（概览首屏 C 位，4 圈精密放射刻度圆环 + 2×2 四项核心指标） -->
      <section class="card vitality-hero-card">
        <div class="card-head" style="margin-bottom:0;">
          <h2 class="card-title card-title-row">
            <span class="card-title-icon">${icon("heartPulse", 15)}</span>
            <span>多维健康活力评估</span>
          </h2>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            ${predictBadge}
            <span class="pill ${health.total >= 70 ? "pill-accent" : health.total >= 50 ? "pill-info" : "pill-warn"} num">
              近 30 天 · ${health.total} 分 · ${escapeHtml(health.grade)}
            </span>
            <button type="button" class="btn btn-sm btn-ghost" id="btnGoAnalytics">健康摘要 →</button>
          </div>
        </div>

        <div class="vitality-main-grid">
          <div class="vitality-ring-stage" id="homeVitalityRings"></div>

          <div class="vitality-dims-panel">
            <div class="vitality-dim-grid" id="homeDimTiles">
              ${topDims
                .map((d, idx) => {
                  const st = getVitalityStyle(d, idx);
                  return `
                  <div class="vitality-dim-tile" data-dim-idx="${idx}" style="--ring-color:${st.solid};" title="${escapeHtml(d.detail)}">
                    <div class="vitality-dim-head">
                      <span class="vitality-dim-name">
                        <span class="vitality-dim-dot" style="background:linear-gradient(135deg,${st.from},${st.to});">${icon(st.icon, 12)}</span>
                        <span>${escapeHtml(d.label)}</span>
                      </span>
                    </div>
                    <div class="vitality-dim-val-row num">
                      <span class="vitality-dim-num">${d.score}</span>
                      <span class="vitality-dim-max">/ 100</span>
                    </div>
                    <div class="progress-track" style="height:4px;">
                      <div class="progress-fill" style="width:${d.score}%;background:linear-gradient(90deg,${st.from},${st.to});"></div>
                    </div>
                    <div class="vitality-dim-detail">${escapeHtml(d.detail)}</div>
                  </div>`;
                })
                .join("")}
            </div>

            <div class="vitality-meta-bar num">
              <div class="vitality-meta-items">
                <span class="vitality-meta-kv"><span class="subtle">基础代谢 BMR</span><strong>${meta.bmr_est ? `${fmtNum(meta.bmr_est)} kcal` : "—"}</strong></span>
                <span class="vitality-meta-kv"><span class="subtle">日均总耗 TDEE</span><strong>${meta.tdee_est ? `${fmtNum(meta.tdee_est)} kcal` : "—"}</strong></span>
                <span class="vitality-meta-kv"><span class="subtle">建议日摄入</span><strong style="color:var(--accent);">${
                  meta.suggested_kcal_min && meta.suggested_kcal_max
                    ? `${fmtNum(meta.suggested_kcal_min)}–${fmtNum(meta.suggested_kcal_max)} kcal`
                    : "—"
                }</strong></span>
              </div>
              <span class="pill pill-muted">${escapeHtml(dirLabel)}</span>
            </div>
          </div>
        </div>
      </section>

      <!-- 近 30 天紧凑一体化 6 栏汇总横条 -->
      <section class="card compact-kpi-strip num">
        <div class="compact-kpi-item">
          <span class="compact-kpi-lbl">近 30 天活跃率</span>
          <span class="compact-kpi-val">${Number(vSum.active_pct || 0).toFixed(1)}<span class="compact-kpi-unit">%</span></span>
          <span class="compact-kpi-sub">${vSum.active_count || 0}/${vSum.total_days || 30} 天 · 连击 ${fmtNum(vSum.current_streak || 0)} 天</span>
        </div>
        <div class="compact-kpi-item">
          <span class="compact-kpi-lbl">累计运动时长</span>
          <span class="compact-kpi-val">${fmtNum(vSum.total_minutes || 0)}<span class="compact-kpi-unit">分</span></span>
          <span class="compact-kpi-sub">共 ${fmtNum(vSum.total_workouts || 0)} 次 · 日均 ${vSum.avg_daily_minutes ?? 0} 分</span>
        </div>
        <div class="compact-kpi-item">
          <span class="compact-kpi-lbl">累计运动消耗</span>
          <span class="compact-kpi-val">${fmtNum(vSum.total_burn_kcal || 0)}<span class="compact-kpi-unit">kcal</span></span>
          <span class="compact-kpi-sub">次均 ${fmtNum(Math.round(vSum.avg_workout_kcal || 0))} kcal</span>
        </div>
        <div class="compact-kpi-item">
          <span class="compact-kpi-lbl">累计里程与均速</span>
          <span class="compact-kpi-val">${Number(vSum.total_km || 0).toFixed(1)}<span class="compact-kpi-unit">km</span></span>
          <span class="compact-kpi-sub">${vSum.avg_pace ? `跑步均速 ${fmtPace(vSum.avg_pace)}` : "暂无跑步配速"}</span>
        </div>
        <div class="compact-kpi-item">
          <span class="compact-kpi-lbl">日均饮食与净值</span>
          <span class="compact-kpi-val">${vSum.avg_intake_kcal !== null && vSum.avg_intake_kcal !== undefined ? fmtNum(vSum.avg_intake_kcal) : "—"}<span class="compact-kpi-unit">kcal</span></span>
          <span class="compact-kpi-sub">${
            vSum.calorie_goal_hit_pct !== null && vSum.calorie_goal_hit_pct !== undefined
              ? `达标 ${vSum.calorie_goal_hit_pct.toFixed(0)}% · 净值 ${vSum.avg_net_kcal !== null ? fmtNum(vSum.avg_net_kcal) : "—"}`
              : `共记 ${vSum.recorded_meal_days || 0} 天饮食`
          }</span>
        </div>
        <div class="compact-kpi-item">
          <span class="compact-kpi-lbl">近 30 天体重变化</span>
          <span class="compact-kpi-val">${weightDeltaTxt}</span>
          <span class="compact-kpi-sub">${
            vSum.weight_weekly_rate !== null && vSum.weight_weekly_rate !== undefined
              ? `周均 ${fmtSigned(vSum.weight_weekly_rate, " kg", 2)}`
              : vSum.weight_count
                ? `测重 ${vSum.weight_count} 次`
                : "暂无测重"
          }</span>
        </div>
      </section>

      <!-- 今日 3 项实时进度卡 -->
      <section class="grid-3">
        <article class="card card-interactive kpi-card" data-jump="meals">
          <div class="kpi-top">
            <span class="kpi-label">今日饮食摄入</span>
            ${kcalBadge}
          </div>
          <div class="kpi-value-row num">
            <span class="kpi-num">${intake === null ? "—" : fmtNum(intake)}</span>
            <span class="kpi-unit">${dailyGoal ? `/ ${fmtNum(dailyGoal)} kcal` : "kcal"}</span>
          </div>
          <div class="progress-track">
            <div class="progress-fill ${kcalBarClass}" style="width:${kcalPct}%;"></div>
          </div>
          <div class="kpi-foot num">
            <span>${escapeHtml(kcalFoot)}</span>
            <span>饮食 →</span>
          </div>
        </article>

        <article class="card card-interactive kpi-card" data-jump="workouts">
          <div class="kpi-top">
            <span class="kpi-label">本周训练频次</span>
            ${weekBadge}
          </div>
          <div class="kpi-value-row num">
            <span class="kpi-num">${weekCount}</span>
            <span class="kpi-unit">${weekGoal ? `/ ${weekGoal} 次` : "次"}</span>
          </div>
          <div class="progress-track">
            <div class="progress-fill" style="width:${weekPct}%;"></div>
          </div>
          <div class="kpi-foot num">
            <span>${escapeHtml(weekFoot)}</span>
            <span>运动 →</span>
          </div>
        </article>

        <article class="card card-interactive kpi-card" data-jump="weights">
          <div class="kpi-top">
            <span class="kpi-label">最近体重</span>
            ${weightBadge}
          </div>
          <div class="kpi-value-row num">
            <span class="kpi-num">${latest ? fmtKg(latest.kg) : "—"}</span>
            <span class="kpi-unit">kg</span>
          </div>
          <div class="progress-track">
            <div class="progress-fill ${weightPct !== null && weightPct <= 0 ? "warn" : ""}" style="width:${weightPct !== null ? Math.max(4, weightPct) : 0}%;"></div>
          </div>
          <div class="kpi-foot num">
            <span>${escapeHtml(weightFoot)}</span>
            <span>体重 →</span>
          </div>
        </article>
      </section>

      <section class="grid-home-bottom">
        <article class="card">
          <div class="card-head">
            <h2 class="card-title card-title-row">
              <span class="card-title-icon">${icon("trendingDown", 15)}</span>
              <span>体重平滑趋势</span>
            </h2>
            <div id="homeRangeSeg"></div>
          </div>
          <div id="homeWeightChart"></div>
        </article>

        <article class="card" style="display:flex;flex-direction:column;">
          <div class="card-head" style="margin-bottom:10px;">
            <h2 class="card-title card-title-row">
              <span class="card-title-icon warn">${icon("utensils", 15)}</span>
              <span>今日饮食速记</span>
            </h2>
            <button type="button" class="btn btn-sm btn-ghost" id="btnViewMeals">全部 →</button>
          </div>
          <div class="chip-row" style="margin-bottom:12px;">
            ${quickFoods
              .map(
                (f, idx) =>
                  `<button type="button" class="quick-chip" data-quick-food="${idx}">+ ${escapeHtml(f.food)} ${f.kcal}</button>`
              )
              .join("")}
          </div>
          <div class="stream-list" id="homeMealsStream" style="flex:1;"></div>
        </article>
      </section>

      <section class="card">
        <div class="card-head">
          <h2 class="card-title card-title-row">
            <span class="card-title-icon info">${icon("activity", 15)}</span>
            <span>近期运动动态</span>
          </h2>
          <button type="button" class="btn btn-sm btn-ghost" id="btnViewWorkouts">查看全部运动 →</button>
        </div>
        <div id="homeWorkoutsList"></div>
      </section>
    </div>
  `;

  // 4 圈多维活力环 + 2×2 卡片双向悬停联动
  const dimTiles = Array.from(root.querySelectorAll("#homeDimTiles [data-dim-idx]"));
  const syncTiles = (idx) => {
    dimTiles.forEach((tile, i) => tile.classList.toggle("active", i === idx));
  };
  const ringsCtrl = renderConcentricActivityRings(
    root.querySelector("#homeVitalityRings"),
    topDims,
    health.total,
    health.grade,
    { onHover: syncTiles }
  );
  dimTiles.forEach((tile) => {
    const idx = Number(tile.dataset.dimIdx);
    const highlight = () => ringsCtrl.highlight(idx);
    tile.addEventListener("mouseenter", highlight);
    tile.addEventListener("mousemove", highlight);
    tile.addEventListener("mouseleave", () => ringsCtrl.highlight(-1));
  });

  // 快捷按钮绑定
  root.querySelector("#btnHomeTimer")?.addEventListener("click", () =>
    openWorkoutTimerModal(app)
  );
  root.querySelector("#btnGoAnalytics")?.addEventListener("click", () =>
    app.navigate("analytics")
  );
  root.querySelector("#btnQuickWeight")?.addEventListener("click", () =>
    openQuickLogDrawer(app, { tab: "weight", recentFoods: data.recent_foods })
  );
  root.querySelector("#btnQuickWorkout")?.addEventListener("click", () =>
    openQuickLogDrawer(app, { tab: "workout", recentFoods: data.recent_foods })
  );
  root.querySelector("#btnQuickAny")?.addEventListener("click", () =>
    openQuickLogDrawer(app, { tab: "meal", recentFoods: data.recent_foods })
  );
  root.querySelector("#btnGoProfile")?.addEventListener("click", () => app.navigate("profile"));
  root.querySelector("#btnFirstLog")?.addEventListener("click", () =>
    openQuickLogDrawer(app, { tab: "workout" })
  );
  root.querySelector("#btnViewMeals")?.addEventListener("click", () => app.navigate("meals"));
  root.querySelector("#btnViewWorkouts")?.addEventListener("click", () => app.navigate("workouts"));
  root.querySelectorAll("[data-jump]").forEach((el) => {
    el.addEventListener("click", () => app.navigate(el.dataset.jump));
  });

  // 体重 7天/30天 滑动分段器 + 交互图表
  const chartHost = root.querySelector("#homeWeightChart");
  const segHost = root.querySelector("#homeRangeSeg");
  let activeRange = "30";
  const drawWeight = () => {
    const series = activeRange === "7" ? data.weight_series_7d : data.weight_series_30d;
    renderWeightChart(chartHost, series, {
      targetKg: goals.target_kg,
      height: 205,
      emptyTitle: activeRange === "7" ? "近 7 天暂无体重记录" : "近 30 天暂无体重记录",
      emptyDesc: "点击右上角「记体重」录入今日体重，即可生成平滑趋势曲线。",
    });
  };
  segHost.appendChild(
    createSegmented(
      [
        { value: "7", label: "近 7 天" },
        { value: "30", label: "近 30 天" },
      ],
      activeRange,
      (val) => {
        activeRange = val;
        drawWeight();
      }
    )
  );
  chartHost.addEventListener("fitpulse:resize", drawWeight);
  drawWeight();

  // 一键快记食物芯片
  root.querySelectorAll("[data-quick-food]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const f = quickFoods[Number(btn.dataset.quickFood)];
      btn.disabled = true;
      try {
        await api.addMeal({
          day: today,
          slot: f.slot || "snack",
          food: f.food,
          quantity: f.quantity || 1,
          unit: f.unit || "份",
          kcal: f.kcal,
        });
        showToast(`已快速记录「${f.food}」+${f.kcal} kcal`);
        await app.refreshCurrentPage();
      } catch (err) {
        showToast(err.message || "快速记录失败");
        btn.disabled = false;
      }
    });
  });

  // 今日饮食流
  const mealsStream = root.querySelector("#homeMealsStream");
  if (!data.today_meals.length) {
    mealsStream.innerHTML = `
      <div class="empty-state" style="padding:26px 12px;">
        <div class="empty-state-desc">今天还没有记饮食，点上方芯片试试 1 秒速记。</div>
      </div>
    `;
  } else {
    mealsStream.innerHTML = data.today_meals
      .slice(0, 6)
      .map(
        (m) => `
        <div class="stream-row">
          <div class="stream-main">
            <span class="stream-title">${escapeHtml(m.food)}</span>
            <span class="stream-meta">${escapeHtml(SLOT_LABELS[m.slot] || m.slot)} · ${m.quantity} ${escapeHtml(m.unit)}</span>
          </div>
          <div class="stream-right num">
            <span class="stream-val">${fmtNum(m.kcal)} <span class="subtle" style="font-weight:400;font-size:11.5px;">kcal</span></span>
            <div class="row-actions">
              <button type="button" class="action-icon-btn danger" data-del-meal="${m.id}" title="删除">${icon("trash", 14)}</button>
            </div>
          </div>
        </div>`
      )
      .join("");

    mealsStream.querySelectorAll("[data-del-meal]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        if (btn.disabled) return;
        btn.disabled = true;
        const mealId = Number(btn.dataset.delMeal);
        const backup = data.today_meals.find((m) => m.id === mealId);
        try {
          await api.deleteMeal(mealId);
          await app.refreshCurrentPage();
          showToast(`已删除「${backup?.food || "饮食记录"}」`, {
            undoLabel: "撤销",
            onUndo: async () => {
              if (!backup) return;
              await api.addMeal({
                day: backup.day,
                slot: backup.slot,
                food: backup.food,
                quantity: backup.quantity,
                unit: backup.unit,
                kcal: backup.kcal,
              });
              await app.refreshCurrentPage();
              showToast("已恢复该饮食记录");
            },
          });
        } catch (err) {
          btn.disabled = false;
          showToast(err.message || "删除失败", { tone: "warn" });
        }
      });
    });
  }

  // 近期运动动态
  const workoutsHost = root.querySelector("#homeWorkoutsList");
  const recentW = data.recent_workouts.slice(0, 6);
  if (!recentW.length) {
    workoutsHost.innerHTML = `
      <div class="empty-state" style="padding:24px 12px;">
        <div class="empty-state-icon">${icon("activity", 19)}</div>
        <div class="empty-state-title">还没有运动记录</div>
        <div class="empty-state-desc">记录一次跑步、步行或健身后，这里会汇总你的训练轨迹。</div>
      </div>
    `;
  } else {
    workoutsHost.innerHTML = `
      <div class="data-table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>日期</th>
              <th>类型</th>
              <th class="right">时长</th>
              <th class="right">距离</th>
              <th class="right">消耗</th>
              <th class="right" style="width:84px;"></th>
            </tr>
          </thead>
          <tbody>
            ${recentW
              .map(
                (w) => `
                <tr>
                  <td class="num muted">${escapeHtml(w.day)}</td>
                  <td><span class="pill pill-muted">${escapeHtml(KIND_LABELS[w.kind] || w.kind)}</span></td>
                  <td class="right num"><strong>${w.minutes}</strong> 分钟</td>
                  <td class="right num muted">${w.km !== null ? `${w.km.toFixed(1)} km` : "—"}</td>
                  <td class="right num"><strong>${fmtNum(w.kcal)}</strong> kcal</td>
                  <td class="right">
                    <div class="row-actions">
                      <button type="button" class="action-icon-btn" data-edit-w="${w.id}" title="编辑">${icon("edit", 14)}</button>
                      <button type="button" class="action-icon-btn danger" data-del-w="${w.id}" title="删除">${icon("trash", 14)}</button>
                    </div>
                  </td>
                </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
    `;

    workoutsHost.querySelectorAll("[data-edit-w]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = recentW.find((w) => w.id === Number(btn.dataset.editW));
        if (target) openQuickLogDrawer(app, { tab: "workout", workout: target });
      });
    });

    workoutsHost.querySelectorAll("[data-del-w]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        if (btn.disabled) return;
        btn.disabled = true;
        const wid = Number(btn.dataset.delW);
        const backup = recentW.find((w) => w.id === wid);
        try {
          await api.deleteWorkout(wid);
          await app.refreshCurrentPage();
          showToast(`已删除 ${backup?.day || ""} ${KIND_LABELS[backup?.kind] || "运动"}记录`, {
            undoLabel: "撤销",
            onUndo: async () => {
              if (!backup) return;
              await api.addWorkout({
                day: backup.day,
                kind: backup.kind,
                minutes: backup.minutes,
                km: backup.km,
                kcal: backup.kcal,
              });
              await app.refreshCurrentPage();
              showToast("已恢复该运动记录");
            },
          });
        } catch (err) {
          btn.disabled = false;
          showToast(err.message || "删除失败", { tone: "warn" });
        }
      });
    });
  }
}
