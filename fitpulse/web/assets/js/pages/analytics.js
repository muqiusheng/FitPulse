/**
 * 趋势分析页（Analytics）：
 * 深度健康数据科学看板：
 * - 8 项核心统计 KPI 卡片
 * - 健康五维综合评分雷达 + 代谢估算（BMR/TDEE）与目标预测 + 智能洞察
 * - 8 张交互式 SVG 矢量图表（全部采用语义图标标题，无多余序号与副标题小字）
 * - 4 张专业多维统计数据表（运动项目统计、按周趋势汇总、四餐结构明细、高频食物排行）
 * - 个人最佳纪录（PR）与 8 枚健身成就徽章墙
 */

import { api, escapeHtml, fmtKg, fmtNum, fmtPace, shiftIsoDate } from "../api.js";
import {
  renderActiveMatrix,
  renderEnergyBalanceChart,
  renderHealthRadar,
  renderIntakeBars,
  renderKindBars,
  renderMealDonut,
  renderPaceChart,
  renderWeekdayChart,
  renderWeightChart,
} from "../charts.js";
import { createSegmented, openExportModal, showToast } from "../components.js";
import { icon } from "../icons.js";

const state = {
  range: "30d",
  start: "",
  end: "",
};

function resolveBounds(today) {
  if (state.range === "7d") return { start: shiftIsoDate(today, -6), end: today };
  if (state.range === "30d") return { start: shiftIsoDate(today, -29), end: today };
  if (state.range === "90d") return { start: shiftIsoDate(today, -89), end: today };
  return {
    start: state.start || shiftIsoDate(today, -29),
    end: state.end || today,
  };
}

function titleWithIcon(iconName, text, tone = "") {
  return `
    <h2 class="card-title card-title-row">
      <span class="card-title-icon ${tone}">${icon(iconName, 15)}</span>
      <span>${escapeHtml(text)}</span>
    </h2>
  `;
}

function fmtSigned(val, suffix = "", digits = 1) {
  if (val === null || val === undefined) return "—";
  const num = Number(val);
  const sign = num > 0 ? "+" : "";
  return `${sign}${num.toFixed(digits)}${suffix}`;
}

export async function renderAnalyticsPage(root, app) {
  const bounds = resolveBounds(app.today);
  const data = await api.getAnalytics({ start: bounds.start, end: bounds.end });

  const deep = data.deep || {};
  const sum = deep.summary || {};
  const health = deep.health_score || { total: 0, grade: "待建档", dimensions: [], insights: [] };
  const meta = deep.metabolism || {};
  const kindStats = deep.kind_stats || [];
  const weeklyStats = deep.weekly_stats || [];
  const slotStats = deep.slot_stats || [];
  const topFoods = deep.top_foods || [];
  const pr = deep.personal_records || {};
  const badges = deep.achievements || [];

  const dailyGoal = data.goals?.daily_kcal ?? null;
  const targetKg = data.goals?.target_kg ?? null;

  // 代谢与预测文案
  const dirLabelMap = { lose: "减脂方向", gain: "增肌方向", maintain: "稳态维持", unknown: "待建档" };
  const dirLabel = dirLabelMap[meta.goal_direction] || "待建档";
  let predictBadge = "";
  if (sum.projected_goal_days === 0) {
    predictBadge = `<span class="pill pill-accent">已达成目标体重</span>`;
  } else if (sum.projected_goal_days > 0 && sum.projected_goal_date) {
    predictBadge = `<span class="pill pill-info num">预计 ${sum.projected_goal_date} 达标（约 ${sum.projected_goal_days} 天）</span>`;
  } else if (meta.goal_direction && meta.goal_direction !== "unknown") {
    predictBadge = `<span class="pill pill-muted">${dirLabel}</span>`;
  }

  // 体重区间变化汇总
  const weightDeltaTxt =
    sum.weight_delta !== null && sum.weight_delta !== undefined
      ? fmtSigned(sum.weight_delta, " kg", 1)
      : "—";
  const weightRateSub =
    sum.weight_weekly_rate !== null && sum.weight_weekly_rate !== undefined
      ? `周均 ${fmtSigned(sum.weight_weekly_rate, " kg/周", 2)}${sum.weight_std !== null ? ` · 波动 ±${sum.weight_std.toFixed(2)}` : ""}`
      : sum.weight_count
        ? `区间测重 ${sum.weight_count} 次`
        : "区间暂无体重记录";

  // 运动项目统计表合计
  const totalKindSessions = kindStats.reduce((acc, r) => acc + r.sessions, 0);
  const totalKindMinutes = kindStats.reduce((acc, r) => acc + r.minutes, 0);
  const totalKindKcal = kindStats.reduce((acc, r) => acc + r.kcal, 0);
  const totalKindKm = kindStats.reduce((acc, r) => acc + r.km, 0);
  const overallAvgKcal = totalKindSessions > 0 ? totalKindKcal / totalKindSessions : 0;
  const overallKcalMin = totalKindMinutes > 0 ? totalKindKcal / totalKindMinutes : 0;

  // 四餐汇总合计
  const totalSlotCount = slotStats.reduce((acc, r) => acc + r.count, 0);
  const totalSlotKcal = slotStats.reduce((acc, r) => acc + r.total_kcal, 0);

  const unlockedCount = badges.filter((b) => b.unlocked).length;

  root.innerHTML = `
    <div class="page-enter" style="display:flex;flex-direction:column;gap:18px;">
      <header class="page-header">
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
          <h1 class="page-title">趋势分析</h1>
          <span class="pill pill-muted num">${escapeHtml(data.start)} 至 ${escapeHtml(data.end)} · ${data.total_days} 天</span>
        </div>
        <div class="header-actions">
          <div id="anRangeSeg"></div>
          ${
            state.range === "custom"
              ? `
              <input type="date" class="input input-sm num" id="anStart" max="${app.today}" value="${escapeHtml(bounds.start)}" style="width:136px;" />
              <span class="subtle">至</span>
              <input type="date" class="input input-sm num" id="anEnd" max="${app.today}" value="${escapeHtml(bounds.end)}" style="width:136px;" />
              <button type="button" class="btn btn-sm btn-primary" id="anApply">统计</button>`
              : ""
          }
          <button type="button" class="btn" id="btnAnExport">${icon("download", 15)} 导出数据</button>
        </div>
      </header>

      <!-- 核心 8 项统计 KPI（2×4） -->
      <section class="grid-4">
        <div class="card kpi-card">
          <span class="kpi-label">运动活跃率</span>
          <div class="kpi-value-row num">
            <span class="kpi-num">${data.active_pct.toFixed(1)}</span>
            <span class="kpi-unit">%</span>
          </div>
          <div class="kpi-foot num"><span>活跃 ${data.active_count} / ${data.total_days} 天</span></div>
        </div>

        <div class="card kpi-card">
          <span class="kpi-label">累计运动时长</span>
          <div class="kpi-value-row num">
            <span class="kpi-num">${fmtNum(data.total_minutes)}</span>
            <span class="kpi-unit">分钟</span>
          </div>
          <div class="kpi-foot num"><span>共 ${fmtNum(sum.total_workouts || 0)} 次 · 日均 ${sum.avg_daily_minutes ?? 0} 分</span></div>
        </div>

        <div class="card kpi-card">
          <span class="kpi-label">累计运动消耗</span>
          <div class="kpi-value-row num">
            <span class="kpi-num">${fmtNum(sum.total_burn_kcal || 0)}</span>
            <span class="kpi-unit">kcal</span>
          </div>
          <div class="kpi-foot num"><span>次均 ${fmtNum(Math.round(sum.avg_workout_kcal || 0))} kcal</span></div>
        </div>

        <div class="card kpi-card">
          <span class="kpi-label">累计里程与均速</span>
          <div class="kpi-value-row num">
            <span class="kpi-num">${Number(sum.total_km || 0).toFixed(1)}</span>
            <span class="kpi-unit">km</span>
          </div>
          <div class="kpi-foot num"><span>${data.avg_pace ? `跑步均速 ${fmtPace(data.avg_pace)}` : "暂无跑步配速"}</span></div>
        </div>

        <div class="card kpi-card">
          <span class="kpi-label">有记录日均摄入</span>
          <div class="kpi-value-row num">
            <span class="kpi-num">${data.avg_intake_kcal !== null ? fmtNum(data.avg_intake_kcal) : "—"}</span>
            <span class="kpi-unit">kcal</span>
          </div>
          <div class="kpi-foot num">
            <span>${
              sum.calorie_goal_hit_pct !== null && sum.calorie_goal_hit_pct !== undefined
                ? `控卡达标 ${sum.calorie_goal_hit_pct.toFixed(1)}% (${sum.calorie_goal_hit_days}/${data.recorded_meal_days}天)`
                : `共记录 ${data.recorded_meal_days} 天饮食`
            }</span>
          </div>
        </div>

        <div class="card kpi-card">
          <span class="kpi-label">日均能量净值</span>
          <div class="kpi-value-row num">
            <span class="kpi-num">${sum.avg_net_kcal !== null && sum.avg_net_kcal !== undefined ? fmtNum(sum.avg_net_kcal) : "—"}</span>
            <span class="kpi-unit">kcal</span>
          </div>
          <div class="kpi-foot num"><span>总摄入 ${fmtNum(sum.total_intake_kcal || 0)} kcal</span></div>
        </div>

        <div class="card kpi-card">
          <span class="kpi-label">区间体重变化</span>
          <div class="kpi-value-row num">
            <span class="kpi-num" style="font-size:26px;">${weightDeltaTxt}</span>
          </div>
          <div class="kpi-foot num"><span>${escapeHtml(weightRateSub)}</span></div>
        </div>

        <div class="card kpi-card">
          <span class="kpi-label">连续运动打卡</span>
          <div class="kpi-value-row num">
            <span class="kpi-num">${fmtNum(sum.current_streak || 0)}</span>
            <span class="kpi-unit">天</span>
          </div>
          <div class="kpi-foot num"><span>区间最长连击 ${fmtNum(sum.longest_streak_in_range || 0)} 天</span></div>
        </div>
      </section>

      <!-- 健康综合评分雷达 + 代谢估算与智能洞察 -->
      <section class="analytics-hero-grid">
        <article class="card">
          <div class="card-head">
            ${titleWithIcon("heartPulse", "健康综合评分")}
            <span class="pill ${health.total >= 70 ? "pill-accent" : health.total >= 50 ? "pill-info" : "pill-warn"} num">
              ${health.total} 分 · ${escapeHtml(health.grade)}
            </span>
          </div>
          <div class="score-panel-grid">
            <div id="chHealthRadar"></div>
            <div class="score-dim-list">
              ${(health.dimensions || [])
                .map(
                  (d) => `
                  <div class="score-dim-row" title="${escapeHtml(d.detail)}">
                    <div class="score-dim-top">
                      <span style="font-weight:500;">${escapeHtml(d.label)}</span>
                      <span class="num"><strong style="color:var(--text-1);">${d.score}</strong> <span class="subtle">/ 100</span></span>
                    </div>
                    <div class="progress-track">
                      <div class="progress-fill ${d.score < 50 ? "warn" : ""}" style="width:${d.score}%;"></div>
                    </div>
                  </div>`
                )
                .join("")}
            </div>
          </div>
        </article>

        <article class="card">
          <div class="card-head">
            ${titleWithIcon("sparkles", "代谢估算与数据洞察", "info")}
            ${predictBadge}
          </div>
          <div class="meta-metric-grid">
            <div class="meta-metric-box">
              <span class="meta-metric-lbl">基础代谢 BMR</span>
              <span class="meta-metric-val num">${meta.bmr_est ? fmtNum(meta.bmr_est) : "—"}</span>
              <span class="meta-metric-sub">kcal / 天</span>
            </div>
            <div class="meta-metric-box">
              <span class="meta-metric-lbl">日均总耗 TDEE</span>
              <span class="meta-metric-val num">${meta.tdee_est ? fmtNum(meta.tdee_est) : "—"}</span>
              <span class="meta-metric-sub num">${meta.avg_daily_burn !== null && meta.avg_daily_burn !== undefined ? `含运动 ${fmtNum(meta.avg_daily_burn)}` : "需完善档案"}</span>
            </div>
            <div class="meta-metric-box">
              <span class="meta-metric-lbl">建议日摄入</span>
              <span class="meta-metric-val num" style="font-size:16px;">${
                meta.suggested_kcal_min && meta.suggested_kcal_max
                  ? `${fmtNum(meta.suggested_kcal_min)}–${fmtNum(meta.suggested_kcal_max)}`
                  : "—"
              }</span>
              <span class="meta-metric-sub">${escapeHtml(dirLabel)}</span>
            </div>
          </div>
          <div class="insight-list">
            ${(health.insights || [])
              .map(
                (ins) => `
                <div class="insight-item">
                  <span class="insight-dot ${escapeHtml(ins.tone || "accent")}"></span>
                  <div style="min-width:0;">
                    <div class="insight-title">${escapeHtml(ins.title)}</div>
                    <div class="insight-detail">${escapeHtml(ins.detail)}</div>
                  </div>
                </div>`
              )
              .join("")}
          </div>
        </article>
      </section>

      <!-- 8 张交互式数据图表（全部采用语义图标标题，无序号与副标题） -->
      <section class="grid-2">
        <article class="card">
          <div class="card-head">
            ${titleWithIcon("calendarCheck", "运动活跃打卡矩阵")}
            <span class="pill pill-accent num">${data.active_pct.toFixed(1)}%</span>
          </div>
          <div id="chActive"></div>
        </article>

        <article class="card">
          <div class="card-head">
            ${titleWithIcon("barChart", "各类型运动时长分布", "info")}
            <span class="subtle num" style="font-size:12px;">总计 ${fmtNum(data.total_minutes)} 分钟</span>
          </div>
          <div id="chKind"></div>
        </article>

        <article class="card">
          <div class="card-head">
            ${titleWithIcon("zap", "每日能量平衡对比", "warn")}
            ${
              sum.avg_net_kcal !== null && sum.avg_net_kcal !== undefined
                ? `<span class="pill pill-muted num">日均净值 ${fmtNum(sum.avg_net_kcal)} kcal</span>`
                : ""
            }
          </div>
          <div id="chEnergy"></div>
        </article>

        <article class="card">
          <div class="card-head">
            ${titleWithIcon("calendar", "星期训练规律分布", "info")}
            ${
              deep.weekday_distribution?.peak_weekday
                ? `<span class="pill pill-accent">最常训练 ${escapeHtml(deep.weekday_distribution.peak_weekday)}</span>`
                : ""
            }
          </div>
          <div id="chWeekday"></div>
        </article>

        <article class="card">
          <div class="card-head">
            ${titleWithIcon("gauge", "跑步配速走势", "info")}
            ${data.avg_pace ? `<span class="pill pill-info num">均速 ${fmtPace(data.avg_pace)}</span>` : ""}
          </div>
          <div id="chPace"></div>
        </article>

        <article class="card">
          <div class="card-head">
            ${titleWithIcon("flame", "每日饮食热量摄入", "warn")}
            ${dailyGoal ? `<span class="pill pill-muted num">目标 ${fmtNum(dailyGoal)} kcal</span>` : ""}
          </div>
          <div id="chIntake"></div>
        </article>

        <article class="card">
          <div class="card-head">
            ${titleWithIcon("pieChart", "四餐热量占比结构")}
            <span class="subtle num" style="font-size:12px;">共 ${fmtNum(totalSlotCount)} 项</span>
          </div>
          <div id="chMealDonut"></div>
        </article>

        <article class="card">
          <div class="card-head">
            ${titleWithIcon("trendingDown", "区间体重变化与 7 日均线")}
            <div style="display:flex;align-items:center;gap:6px;">
              ${sum.weight_min !== null && sum.weight_max !== null ? `<span class="subtle num" style="font-size:11.5px;">${fmtKg(sum.weight_min)}–${fmtKg(sum.weight_max)} kg</span>` : ""}
              ${targetKg ? `<span class="pill pill-muted num">目标 ${targetKg.toFixed(1)} kg</span>` : ""}
            </div>
          </div>
          <div id="chWeight"></div>
        </article>
      </section>

      <!-- 数据表 1：各运动项目多维统计表 -->
      <section class="card">
        <div class="card-head">
          ${titleWithIcon("table", "各运动项目多维统计表")}
          <span class="pill pill-muted num">${fmtNum(totalKindSessions)} 次训练 · ${fmtNum(totalKindKcal)} kcal</span>
        </div>
        ${
          totalKindSessions > 0
            ? `
            <div class="data-table-wrap">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>运动项目</th>
                    <th class="right">训练次数</th>
                    <th class="right">累计时长</th>
                    <th class="right">时长占比</th>
                    <th class="right">累计消耗</th>
                    <th class="right">次均消耗</th>
                    <th class="right">累计里程</th>
                    <th class="right">燃脂效率</th>
                  </tr>
                </thead>
                <tbody>
                  ${kindStats
                    .map(
                      (r) => `
                      <tr>
                        <td><span class="pill ${r.sessions > 0 ? "pill-accent" : "pill-muted"}">${escapeHtml(r.label)}</span></td>
                        <td class="right num">${fmtNum(r.sessions)} 次</td>
                        <td class="right num"><strong>${fmtNum(r.minutes)}</strong> 分钟</td>
                        <td class="right num muted">${r.minute_pct.toFixed(1)}%</td>
                        <td class="right num"><strong>${fmtNum(r.kcal)}</strong> kcal</td>
                        <td class="right num muted">${r.sessions ? `${r.avg_kcal.toFixed(0)} kcal` : "—"}</td>
                        <td class="right num muted">${r.km > 0 ? `${r.km.toFixed(1)} km` : "—"}</td>
                        <td class="right num subtle">${r.minutes ? `${r.kcal_per_min.toFixed(1)} kcal/分` : "—"}</td>
                      </tr>`
                    )
                    .join("")}
                </tbody>
                <tfoot>
                  <tr class="stat-table-foot">
                    <td>合计 / 均值</td>
                    <td class="right num">${fmtNum(totalKindSessions)} 次</td>
                    <td class="right num">${fmtNum(totalKindMinutes)} 分钟</td>
                    <td class="right num">100.0%</td>
                    <td class="right num">${fmtNum(totalKindKcal)} kcal</td>
                    <td class="right num">${overallAvgKcal.toFixed(0)} kcal</td>
                    <td class="right num">${totalKindKm > 0 ? `${totalKindKm.toFixed(1)} km` : "—"}</td>
                    <td class="right num">${overallKcalMin.toFixed(1)} kcal/分</td>
                  </tr>
                </tfoot>
              </table>
            </div>`
            : `<div class="empty-state" style="padding:24px;"><div class="empty-state-desc">此区间暂无运动明细统计</div></div>`
        }
      </section>

      <!-- 数据表 2：按周趋势汇总对比表 -->
      <section class="card">
        <div class="card-head">
          ${titleWithIcon("calendar", "按周趋势汇总对比表", "info")}
          <span class="subtle num" style="font-size:12px;">共 ${weeklyStats.length} 个统计周期</span>
        </div>
        <div class="data-table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>统计周期</th>
                <th class="right">活跃天数</th>
                <th class="right">训练次数</th>
                <th class="right">运动时长</th>
                <th class="right">运动消耗</th>
                <th class="right">饮食记录</th>
                <th class="right">日均摄入</th>
                <th class="right">周均体重</th>
                <th class="right">周内变化</th>
              </tr>
            </thead>
            <tbody>
              ${weeklyStats
                .map(
                  (w) => `
                  <tr>
                    <td class="num" style="font-weight:500;">${escapeHtml(w.week_label)}</td>
                    <td class="right num">${w.active_days} / ${w.days} 天</td>
                    <td class="right num">${w.sessions} 次</td>
                    <td class="right num"><strong>${fmtNum(w.minutes)}</strong> 分</td>
                    <td class="right num">${fmtNum(w.burn_kcal)} kcal</td>
                    <td class="right num muted">${w.meal_days} 天</td>
                    <td class="right num">${w.avg_intake_kcal !== null ? `${fmtNum(w.avg_intake_kcal)} kcal` : "—"}</td>
                    <td class="right num">${w.avg_weight !== null ? `${w.avg_weight.toFixed(1)} kg` : "—"}</td>
                    <td class="right num ${w.weight_delta !== null ? "" : "subtle"}">${fmtSigned(w.weight_delta, " kg", 1)}</td>
                  </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </section>

      <!-- 数据表 3 & 4：四餐结构统计表 + 高频食物 TOP 8 -->
      <section class="grid-2">
        <article class="card">
          <div class="card-head">
            ${titleWithIcon("utensils", "四餐饮食结构统计表", "warn")}
            <span class="subtle num" style="font-size:12px;">总计 ${fmtNum(totalSlotKcal)} kcal</span>
          </div>
          <div class="data-table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>餐次</th>
                  <th class="right">记录条目</th>
                  <th class="right">区间总热量</th>
                  <th class="right">有记录日均</th>
                  <th class="right">热量占比</th>
                </tr>
              </thead>
              <tbody>
                ${slotStats
                  .map(
                    (s) => `
                    <tr>
                      <td><span class="pill pill-muted">${escapeHtml(s.label)}</span></td>
                      <td class="right num">${fmtNum(s.count)} 项</td>
                      <td class="right num"><strong>${fmtNum(s.total_kcal)}</strong> kcal</td>
                      <td class="right num muted">${fmtNum(s.avg_per_recorded_day)} kcal</td>
                      <td class="right num"><strong>${s.pct.toFixed(1)}%</strong></td>
                    </tr>`
                  )
                  .join("")}
              </tbody>
              <tfoot>
                <tr class="stat-table-foot">
                  <td>合计</td>
                  <td class="right num">${fmtNum(totalSlotCount)} 项</td>
                  <td class="right num">${fmtNum(totalSlotKcal)} kcal</td>
                  <td class="right num">${data.avg_intake_kcal !== null ? `${fmtNum(data.avg_intake_kcal)} kcal` : "—"}</td>
                  <td class="right num">${totalSlotKcal > 0 ? "100.0%" : "0.0%"}</td>
                </tr>
              </tfoot>
            </table>
          </div>
        </article>

        <article class="card">
          <div class="card-head">
            ${titleWithIcon("flame", "高频食物 TOP 8 统计表")}
            <span class="subtle num" style="font-size:12px;">按出现频次排序</span>
          </div>
          ${
            topFoods.length
              ? `
              <div class="data-table-wrap">
                <table class="data-table">
                  <thead>
                    <tr>
                      <th>食物名称</th>
                      <th>主餐次</th>
                      <th class="right">次数</th>
                      <th class="right">单次均热</th>
                      <th class="right">累计热量</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${topFoods
                      .map(
                        (f) => `
                        <tr>
                          <td style="font-weight:500;">${escapeHtml(f.food)}</td>
                          <td><span class="pill pill-muted">${escapeHtml(f.primary_slot_label)}</span></td>
                          <td class="right num">${fmtNum(f.count)} 次</td>
                          <td class="right num muted">${fmtNum(f.avg_kcal)} kcal</td>
                          <td class="right num"><strong>${fmtNum(f.total_kcal)}</strong> kcal</td>
                        </tr>`
                      )
                      .join("")}
                  </tbody>
                </table>
              </div>`
              : `<div class="empty-state" style="padding:24px;"><div class="empty-state-desc">此区间暂无饮食记录</div></div>`
          }
        </article>
      </section>

      <!-- 个人最佳纪录（PR）与健身成就徽章墙 -->
      <section class="card">
        <div class="card-head">
          ${titleWithIcon("trophy", "个人最佳纪录与成就徽章", "warn")}
          <span class="pill pill-accent num">已解锁 ${unlockedCount} / ${badges.length} · 历史累计 ${fmtNum(pr.all_time_workouts || 0)} 次训练</span>
        </div>

        <div class="pr-strip">
          <div class="pr-card">
            <span class="pr-lbl">${icon("gauge", 13)} 最快跑步配速</span>
            <span class="pr-val num">${pr.fastest_pace ? fmtPace(pr.fastest_pace.pace) : "—"}</span>
            <span class="pr-meta num">${pr.fastest_pace ? pr.fastest_pace.day : "待解锁"}</span>
          </div>
          <div class="pr-card">
            <span class="pr-lbl">${icon("route", 13)} 单次最远里程</span>
            <span class="pr-val num">${pr.longest_distance ? `${pr.longest_distance.km.toFixed(1)} km` : "—"}</span>
            <span class="pr-meta num">${pr.longest_distance ? `${pr.longest_distance.kind_label} · ${pr.longest_distance.day}` : "待解锁"}</span>
          </div>
          <div class="pr-card">
            <span class="pr-lbl">${icon("timer", 13)} 单次最长时长</span>
            <span class="pr-val num">${pr.longest_duration ? `${pr.longest_duration.minutes} 分钟` : "—"}</span>
            <span class="pr-meta num">${pr.longest_duration ? `${pr.longest_duration.kind_label} · ${pr.longest_duration.day}` : "待解锁"}</span>
          </div>
          <div class="pr-card">
            <span class="pr-lbl">${icon("flame", 13)} 单次最高消耗</span>
            <span class="pr-val num">${pr.highest_burn ? `${fmtNum(pr.highest_burn.kcal)} kcal` : "—"}</span>
            <span class="pr-meta num">${pr.highest_burn ? `${pr.highest_burn.kind_label} · ${pr.highest_burn.day}` : "待解锁"}</span>
          </div>
        </div>

        <div class="badge-grid">
          ${badges
            .map(
              (b) => `
              <div class="badge-card ${b.unlocked ? "unlocked" : ""}">
                <div class="badge-top">
                  <span class="badge-icon">${icon(b.icon || "award", 16)}</span>
                  <span class="pill ${b.unlocked ? "pill-accent" : "pill-muted"} num">${b.unlocked ? "已达成" : `${b.progress_pct}%`}</span>
                </div>
                <div>
                  <div class="badge-name">${escapeHtml(b.title)}</div>
                  <div class="badge-desc">${escapeHtml(b.desc)}</div>
                </div>
                <div style="margin-top:auto;display:flex;flex-direction:column;gap:4px;">
                  <div class="progress-track">
                    <div class="progress-fill" style="width:${b.progress_pct}%;"></div>
                  </div>
                  <div class="badge-prog-meta num">
                    <span>${escapeHtml(b.current_label)}</span>
                    <span>${escapeHtml(b.target_label)}</span>
                  </div>
                </div>
              </div>`
            )
            .join("")}
        </div>
      </section>
    </div>
  `;

  root.querySelector("#anRangeSeg").appendChild(
    createSegmented(
      [
        { value: "7d", label: "近 7 天" },
        { value: "30d", label: "近 30 天" },
        { value: "90d", label: "近 90 天" },
        { value: "custom", label: "自定义" },
      ],
      state.range,
      (val) => {
        state.range = val;
        if (val === "custom") {
          state.start = state.start || shiftIsoDate(app.today, -29);
          state.end = state.end || app.today;
        }
        app.refreshCurrentPage();
      }
    )
  );

  root.querySelector("#anApply")?.addEventListener("click", () => {
    const s = root.querySelector("#anStart").value;
    const e = root.querySelector("#anEnd").value;
    if (!s || !e || s > e) {
      showToast("请选择有效区间，且开始日期不能晚于结束日期", { tone: "warn" });
      return;
    }
    state.start = s;
    state.end = e;
    app.refreshCurrentPage();
  });

  root.querySelector("#btnAnExport").addEventListener("click", () =>
    openExportModal(app, { start: data.start, end: data.end })
  );

  // 首帧直出全部 9 张 SVG 矢量图表
  renderHealthRadar(root.querySelector("#chHealthRadar"), health.dimensions, health.total, health.grade);
  renderActiveMatrix(root.querySelector("#chActive"), {
    start: data.start,
    end: data.end,
    activeDays: data.active_days,
  });
  renderKindBars(root.querySelector("#chKind"), data.minutes_by_kind);
  renderEnergyBalanceChart(root.querySelector("#chEnergy"), deep.energy_by_day || [], { height: 196 });
  renderWeekdayChart(root.querySelector("#chWeekday"), deep.weekday_distribution || {}, { height: 196 });
  renderPaceChart(root.querySelector("#chPace"), data.pace_by_day, { height: 196 });
  renderIntakeBars(root.querySelector("#chIntake"), data.intake_by_day, dailyGoal, { height: 196 });
  renderMealDonut(root.querySelector("#chMealDonut"), data.meal_pct);
  renderWeightChart(root.querySelector("#chWeight"), data.weights, {
    targetKg,
    ma7Series: deep.weight_ma7 || [],
    height: 196,
    emptyTitle: "此区间暂无体重记录",
    emptyDesc: "录入体重数据后，这里会呈现区间变化走势与 7 日移动平均线。",
  });
}
