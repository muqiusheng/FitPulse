/**
 * 概览页（Home）：
 * - 个性化问候 + 日期 + 目标距离摘要
 * - 3 张高质感 KPI 卡（今日热量 / 本周训练 / 当前体重与目标进度）
 * - 原地快速记一笔（滑出抽屉，不跳页打断心流）
 * - 7 天 / 30 天交互式平滑体重趋势图 + 今日记录流（支持一键快记与悬停删除撤销）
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
  formatChineseDate,
  getTimeGreeting,
} from "../api.js";
import { renderWeightChart } from "../charts.js";
import { createSegmented, openQuickLogDrawer, showToast } from "../components.js";
import { icon } from "../icons.js";

export async function renderHomePage(root, app) {
  const data = await api.getOverview();
  const { account, profile, progress, today, week_summary: weekSum } = data;
  const goals = progress.goals;

  // 副标题目标摘要
  let subParts = [formatChineseDate(today)];
  if (profile?.goal_text) {
    subParts.push(profile.goal_text);
  }
  if (goals.target_kg !== null && progress.latest) {
    const diff = progress.latest.kg - goals.target_kg;
    if (Math.abs(diff) < 0.05) {
      subParts.push("已达成目标体重");
    } else if (diff > 0) {
      subParts.push(`距目标体重还差 ${diff.toFixed(1)} kg`);
    } else {
      subParts.push(`距目标体重还差 ${Math.abs(diff).toFixed(1)} kg`);
    }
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

  // 快速饮食芯片（优先用户最近常吃）
  const quickFoods =
    data.recent_foods && data.recent_foods.length >= 3
      ? data.recent_foods.slice(0, 4)
      : COMMON_FOOD_PRESETS.slice(0, 4);

  root.innerHTML = `
    <div class="page-enter" style="display:flex;flex-direction:column;gap:20px;">
      <header class="page-header">
        <div>
          <h1 class="page-title">${getTimeGreeting()}，${escapeHtml(account.name)}</h1>
          <p class="page-subtitle">${escapeHtml(subParts.join(" · "))}</p>
        </div>
        <div class="header-actions">
          <button type="button" class="btn" id="btnQuickWeight">${icon("scale", 15)} 记体重</button>
          <button type="button" class="btn" id="btnQuickWorkout">${icon("activity", 15)} 记运动</button>
          <button type="button" class="btn btn-primary" id="btnQuickAny">${icon("plus", 15)} 原地记一笔</button>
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
            <div>
              <h2 class="card-title">体重平滑趋势</h2>
              <p class="card-subtitle">鼠标悬停曲线查看每日精确体重与目标差值</p>
            </div>
            <div id="homeRangeSeg"></div>
          </div>
          <div id="homeWeightChart"></div>
        </article>

        <article class="card" style="display:flex;flex-direction:column;">
          <div class="card-head" style="margin-bottom:10px;">
            <div>
              <h2 class="card-title">今日饮食速记</h2>
              <p class="card-subtitle">点芯片一键录入，悬停记录可删除并 4 秒内撤销</p>
            </div>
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
          <div>
            <h2 class="card-title">近期运动动态</h2>
            <p class="card-subtitle">最近 6 条训练记录，悬停可直接编辑或删除</p>
          </div>
          <button type="button" class="btn btn-sm btn-ghost" id="btnViewWorkouts">查看全部运动 →</button>
        </div>
        <div id="homeWorkoutsList"></div>
      </section>
    </div>
  `;

  // 快捷按钮绑定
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
        const mealId = Number(btn.dataset.delMeal);
        const backup = data.today_meals.find((m) => m.id === mealId);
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
        const wid = Number(btn.dataset.delW);
        const backup = recentW.find((w) => w.id === wid);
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
      });
    });
  }
}
