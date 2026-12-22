/**
 * 趋势分析页（Analytics）：
 * 完整呈现 6 项数据科学核心健康统计指标 + 6 张高质感交互式 SVG 矢量图表：
 * 1. 运动活跃率 + 活跃日历打卡矩阵
 * 2. 各类型运动时长分布水平条形图
 * 3. 跑步配速变化折线图（同日多跑自动合并配速，无跑步记录优雅提示）
 * 4. 每日饮食热量摄入 vs 目标线柱状图（精确区分 0 kcal 与未记录日）
 * 5. 四餐热量结构占比环形图
 * 6. 体重趋势与目标对比平滑曲线图
 */

import { api, escapeHtml, fmtNum, fmtPace, shiftIsoDate } from "../api.js";
import {
  renderActiveMatrix,
  renderIntakeBars,
  renderKindBars,
  renderMealDonut,
  renderPaceChart,
  renderWeightChart,
} from "../charts.js";
import { createSegmented, showToast } from "../components.js";

const state = {
  range: "30d",
  start: "",
  end: "",
};

function resolveBounds(today) {
  if (state.range === "7d") return { start: shiftIsoDate(today, -6), end: today };
  if (state.range === "30d") return { start: shiftIsoDate(today, -29), end: today };
  return {
    start: state.start || shiftIsoDate(today, -29),
    end: state.end || today,
  };
}

export async function renderAnalyticsPage(root, app) {
  const bounds = resolveBounds(app.today);
  const data = await api.getAnalytics({ start: bounds.start, end: bounds.end });

  const dailyGoal = data.goals?.daily_kcal ?? null;
  const targetKg = data.goals?.target_kg ?? null;

  root.innerHTML = `
    <div class="page-enter" style="display:flex;flex-direction:column;gap:18px;">
      <header class="page-header">
        <div>
          <h1 class="page-title">趋势分析</h1>
          <p class="page-subtitle">六维健康统计指标与交互式图表 · 统计区间 ${escapeHtml(data.start)} 至 ${escapeHtml(data.end)}（共 ${data.total_days} 天）</p>
        </div>
        <div class="header-actions">
          <div id="anRangeSeg"></div>
          ${
            state.range === "custom"
              ? `
              <input type="date" class="input input-sm num" id="anStart" max="${app.today}" value="${escapeHtml(bounds.start)}" style="width:138px;" />
              <span class="subtle">至</span>
              <input type="date" class="input input-sm num" id="anEnd" max="${app.today}" value="${escapeHtml(bounds.end)}" style="width:138px;" />
              <button type="button" class="btn btn-sm btn-primary" id="anApply">统计</button>`
              : ""
          }
        </div>
      </header>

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
          <div class="kpi-foot num"><span>日均 ${Math.round(data.total_minutes / Math.max(1, data.total_days))} 分钟</span></div>
        </div>

        <div class="card kpi-card">
          <span class="kpi-label">平均跑步配速</span>
          <div class="kpi-value-row num">
            <span class="kpi-num" style="font-size:24px;">${data.avg_pace ? fmtPace(data.avg_pace) : "—"}</span>
          </div>
          <div class="kpi-foot num"><span>${data.pace_by_day.length ? `覆盖 ${data.pace_by_day.length} 个跑步日` : "期间暂无跑步记录"}</span></div>
        </div>

        <div class="card kpi-card">
          <span class="kpi-label">有记录日均摄入</span>
          <div class="kpi-value-row num">
            <span class="kpi-num">${data.avg_intake_kcal !== null ? fmtNum(data.avg_intake_kcal) : "—"}</span>
            <span class="kpi-unit">kcal</span>
          </div>
          <div class="kpi-foot num"><span>共记录 ${data.recorded_meal_days} 天饮食</span></div>
        </div>
      </section>

      <section class="grid-2">
        <article class="card">
          <div class="card-head">
            <div>
              <h2 class="card-title">1 · 运动活跃打卡矩阵</h2>
              <p class="card-subtitle">活跃天数 ${data.active_count} 天，占比 ${data.active_pct.toFixed(1)}%</p>
            </div>
            <span class="pill pill-accent num">${data.active_pct.toFixed(1)}%</span>
          </div>
          <div id="chActive"></div>
        </article>

        <article class="card">
          <div class="card-head">
            <div>
              <h2 class="card-title">2 · 各类型运动时长分布</h2>
              <p class="card-subtitle">按运动项目汇总持续分钟数与结构占比</p>
            </div>
            <span class="subtle num" style="font-size:12px;">总计 ${fmtNum(data.total_minutes)} 分钟</span>
          </div>
          <div id="chKind"></div>
        </article>

        <article class="card">
          <div class="card-head">
            <div>
              <h2 class="card-title">3 · 跑步配速走势</h2>
              <p class="card-subtitle">数值越低代表跑得越快，同日多跑按总时长/总里程合并</p>
            </div>
            ${data.avg_pace ? `<span class="pill pill-info num">均速 ${fmtPace(data.avg_pace)}</span>` : ""}
          </div>
          <div id="chPace"></div>
        </article>

        <article class="card">
          <div class="card-head">
            <div>
              <h2 class="card-title">4 · 每日饮食热量摄入</h2>
              <p class="card-subtitle">浅点代表未记录日，蓝色底标代表 0 kcal 轻断食/饮水日</p>
            </div>
            ${dailyGoal ? `<span class="pill pill-muted num">目标 ${fmtNum(dailyGoal)} kcal</span>` : ""}
          </div>
          <div id="chIntake"></div>
        </article>

        <article class="card">
          <div class="card-head">
            <div>
              <h2 class="card-title">5 · 四餐热量占比结构</h2>
              <p class="card-subtitle">悬停环形扇区或图例查看各餐次热量占比</p>
            </div>
          </div>
          <div id="chMealDonut"></div>
        </article>

        <article class="card">
          <div class="card-head">
            <div>
              <h2 class="card-title">6 · 区间体重变化趋势</h2>
              <p class="card-subtitle">与目标体重虚线同图对比，直观评估阶段成效</p>
            </div>
            ${targetKg ? `<span class="pill pill-muted num">目标 ${targetKg.toFixed(1)} kg</span>` : ""}
          </div>
          <div id="chWeight"></div>
        </article>
      </section>
    </div>
  `;

  root.querySelector("#anRangeSeg").appendChild(
    createSegmented(
      [
        { value: "7d", label: "近 7 天" },
        { value: "30d", label: "近 30 天" },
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
      showToast("请选择有效区间，且开始日期不能晚于结束日期");
      return;
    }
    state.start = s;
    state.end = e;
    app.refreshCurrentPage();
  });

  // 首帧同步直出全部 6 张图表，避免首帧闪烁或后台帧延迟
  renderActiveMatrix(root.querySelector("#chActive"), {
    start: data.start,
    end: data.end,
    activeDays: data.active_days,
  });
  renderKindBars(root.querySelector("#chKind"), data.minutes_by_kind);
  renderPaceChart(root.querySelector("#chPace"), data.pace_by_day, { height: 196 });
  renderIntakeBars(root.querySelector("#chIntake"), data.intake_by_day, dailyGoal, { height: 196 });
  renderMealDonut(root.querySelector("#chMealDonut"), data.meal_pct);
  renderWeightChart(root.querySelector("#chWeight"), data.weights, {
    targetKg,
    height: 196,
    emptyTitle: "此区间暂无体重记录",
    emptyDesc: "录入体重数据后，这里会呈现区间变化走势。",
  });
}
