/**
 * 趋势分析页（Analytics）：
 * - 第一主视觉（C 位）：健康摘要（N 项变化 · 要留意 / 还不错 · 智能状态总结 · 支持一键导出健康摘要 + 趋势变化微图卡流）
 * - 第二区域：8 张经典交互式 SVG 矢量图表（全部图标标题，零序号与副标题）
 * - 第三区域：4 张纯图形化深度统计图表（彻底替代传统冷冰冰的数据表格！）
 */

import { api, escapeHtml, fmtKg, fmtNum, fmtPace, shiftIsoDate } from "../api.js";
import {
  SUMMARY_COLORS,
  renderActiveMatrix,
  renderEnergyBalanceChart,
  renderIntakeBars,
  renderKindBars,
  renderKindEfficiencyChart,
  renderMealDonut,
  renderMealStructureBars,
  renderPaceChart,
  renderSummaryMiniChart,
  renderTopFoodsChart,
  renderWeekdayChart,
  renderWeeklyComboChart,
  renderWeightChart,
} from "../charts.js";
import { createSegmented, openExportModal, showToast } from "../components.js";
import { icon } from "../icons.js";

const state = {
  range: "30d",
  start: "",
  end: "",
  summaryFilter: "all", // all | attention | good
  kindMetric: "kcal", // kcal | kcal_per_min | km | sessions
  weeklyMetric: "minutes", // minutes | burn_kcal | avg_intake_kcal
  foodSort: "count", // count | kcal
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

export async function renderAnalyticsPage(root, app) {
  const bounds = resolveBounds(app.today);
  const data = await api.getAnalytics({ start: bounds.start, end: bounds.end });

  const deep = data.deep || {};
  const sum = deep.summary || {};
  const hs = deep.health_summary || {
    updated_at: data.end,
    total_changes: 0,
    attention_count: 0,
    good_count: 0,
    ai_summary: "录入运动、饮食与体重数据后，系统将自动生成阶段健康摘要与变化洞察。",
    items: [],
  };
  const kindStats = deep.kind_stats || [];
  const weeklyStats = deep.weekly_stats || [];
  const slotStats = deep.slot_stats || [];
  const topFoods = deep.top_foods || [];

  const dailyGoal = data.goals?.daily_kcal ?? null;
  const targetKg = data.goals?.target_kg ?? null;
  const totalSlotCount = slotStats.reduce((acc, r) => acc + r.count, 0);
  const totalSlotKcal = slotStats.reduce((acc, r) => acc + r.total_kcal, 0);

  const summaryItems = hs.items || [];
  const visibleSummaryItems =
    state.summaryFilter === "all"
      ? summaryItems
      : summaryItems.filter((it) => it.status === state.summaryFilter);

  const stackBadges = summaryItems.slice(0, 5).map((it) => {
    const col = (SUMMARY_COLORS[it.color] || SUMMARY_COLORS.green).solid;
    return `<span class="summary-stack-dot" style="background:${col};">${icon(it.icon || "activity", 12)}</span>`;
  });

  root.innerHTML = `
    <div class="page-enter" style="display:flex;flex-direction:column;gap:16px;">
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

      <!-- 第一主视觉（C 位）：健康摘要（参考小米运动健康，含智能状态总结 + 趋势对比微图卡 + 独立导出） -->
      <section class="card summary-hero-card">
        <div class="summary-top-row">
          <div style="display:flex;flex-direction:column;gap:8px;">
            <div style="display:flex;align-items:center;gap:10px;">
              ${titleWithIcon("sparkles", "健康摘要", "info")}
              <span class="subtle num" style="font-size:12px;">${escapeHtml(hs.updated_at || data.end)} 更新</span>
            </div>
            <div class="summary-headline-group num">
              <span class="summary-big-count">${hs.total_changes || 0}</span>
              <span class="summary-big-unit">项变化</span>
              ${hs.attention_count ? `<span class="pill pill-warn">${hs.attention_count} 项要留意</span>` : ""}
              ${hs.good_count ? `<span class="pill pill-accent">${hs.good_count} 项还不错</span>` : ""}
              ${stackBadges.length ? `<span class="summary-icon-stack">${stackBadges.join("")}</span>` : ""}
            </div>
          </div>

          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <button type="button" class="btn btn-primary" id="btnExportSummary">${icon("download", 15)} 导出健康摘要</button>
          </div>
        </div>

        <div class="ai-summary-box">
          <div class="ai-summary-head">
            ${icon("sparkles", 14)}
            <span>阶段状态总结</span>
          </div>
          <div class="ai-summary-text">${escapeHtml(hs.ai_summary || "")}</div>
        </div>

        ${
          summaryItems.length
            ? `
            <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;">
              <div class="chip-row" id="summaryFilterChips">
                <button type="button" class="filter-chip ${state.summaryFilter === "all" ? "active" : ""}" data-sf="all">全部变化 (${summaryItems.length})</button>
                <button type="button" class="filter-chip ${state.summaryFilter === "attention" ? "active" : ""}" data-sf="attention">要留意 (${hs.attention_count || 0})</button>
                <button type="button" class="filter-chip ${state.summaryFilter === "good" ? "active" : ""}" data-sf="good">还不错 (${hs.good_count || 0})</button>
              </div>
              <span class="subtle num" style="font-size:12px;">对比窗口：${escapeHtml(hs.recent_label || "近期")} vs ${escapeHtml(hs.baseline_label || "前期")}</span>
            </div>

            <div class="summary-change-grid" id="summaryChangeGrid">
              ${
                visibleSummaryItems.length
                  ? visibleSummaryItems
                      .map((it, idx) => {
                        const col = (SUMMARY_COLORS[it.color] || SUMMARY_COLORS.green).solid;
                        const pillTone = it.status === "attention" ? "pill-warn" : "pill-accent";
                        return `
                        <article class="summary-change-card">
                          <div class="summary-card-head">
                            <span class="summary-card-cat">
                              <span class="summary-cat-icon" style="background:${col};">${icon(it.icon || "activity", 13)}</span>
                              <span>${escapeHtml(it.category)}</span>
                            </span>
                            <span class="pill ${pillTone}">${escapeHtml(it.status_label)}</span>
                          </div>
                          <div class="summary-card-headline">${escapeHtml(it.headline)}</div>
                          <div class="summary-mini-host" data-mini-idx="${idx}"></div>
                        </article>`;
                      })
                      .join("")
                  : `<div class="empty-state" style="grid-column:span 2;padding:24px;"><div class="empty-state-desc">当前筛选分类下暂无变化项</div></div>`
              }
            </div>`
            : `<div class="empty-state" style="padding:20px;"><div class="empty-state-desc">持续记录运动、饮食或体重后，这里将自动呈现每一项趋势变化对比卡。</div></div>`
        }
      </section>

      <!-- 8 张核心交互式矢量图表（全部图标标题，零序号与副标题） -->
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

      <!-- 图形化深度统计图 1：按周训练负荷与体重双轴组合图（取代原周汇总表格） -->
      <section class="card">
        <div class="card-head">
          ${titleWithIcon("chart", "按周训练负荷与体重联动图", "info")}
          <div id="weeklyMetricSeg"></div>
        </div>
        <div id="chWeeklyCombo"></div>
      </section>

      <!-- 图形化深度统计图 2：各运动项目多维效率统计图（取代原运动项目表格） -->
      <section class="card">
        <div class="card-head">
          ${titleWithIcon("barChart", "各运动项目多维效率统计")}
          <div id="kindMetricSeg"></div>
        </div>
        <div id="chKindEfficiency"></div>
      </section>

      <!-- 图形化深度统计图 3 & 4：四餐热量比例带 + 高频食物排行图（取代原两张饮食表格） -->
      <section class="grid-2">
        <article class="card">
          <div class="card-head">
            ${titleWithIcon("utensils", "四餐热量比例与日均对比", "warn")}
            <span class="subtle num" style="font-size:12px;">总计 ${fmtNum(totalSlotKcal)} kcal</span>
          </div>
          <div id="chMealStruct"></div>
        </article>

        <article class="card">
          <div class="card-head">
            ${titleWithIcon("flame", "高频食物贡献排行 TOP 8")}
            <div id="foodSortSeg"></div>
          </div>
          <div id="chTopFoods"></div>
        </article>
      </section>
    </div>
  `;

  // 顶部时间区间分段器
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

  // 导出全部数据 & 一键导出健康摘要
  root.querySelector("#btnAnExport").addEventListener("click", () =>
    openExportModal(app, { start: data.start, end: data.end })
  );
  root.querySelector("#btnExportSummary").addEventListener("click", () =>
    openExportModal(app, {
      start: data.start,
      end: data.end,
      format: "txt",
      modules: ["summary"],
    })
  );

  // 健康摘要状态筛选：原地局部刷新卡片网格，杜绝整页 DOM 重建引发滚动跳动
  const summaryGrid = root.querySelector("#summaryChangeGrid");
  const filterBtns = root.querySelectorAll("[data-sf]");

  function renderSummaryCards(filterKey) {
    if (!summaryGrid) return;
    const list =
      filterKey === "all"
        ? summaryItems
        : summaryItems.filter((it) => it.status === filterKey);
    if (!list.length) {
      summaryGrid.innerHTML = `<div class="empty-state" style="grid-column:span 2;padding:24px;"><div class="empty-state-desc">当前筛选分类下暂无变化项</div></div>`;
      return;
    }
    summaryGrid.innerHTML = list
      .map((it, idx) => {
        const col = (SUMMARY_COLORS[it.color] || SUMMARY_COLORS.green).solid;
        const pillTone = it.status === "attention" ? "pill-warn" : "pill-accent";
        return `
          <article class="summary-change-card">
            <div class="summary-card-head">
              <span class="summary-card-cat">
                <span class="summary-cat-icon" style="background:${col};">${icon(it.icon || "activity", 13)}</span>
                <span>${escapeHtml(it.category)}</span>
              </span>
              <span class="pill ${pillTone}">${escapeHtml(it.status_label)}</span>
            </div>
            <div class="summary-card-headline">${escapeHtml(it.headline)}</div>
            <div class="summary-mini-host" data-mini-idx="${idx}"></div>
          </article>`;
      })
      .join("");
    summaryGrid.querySelectorAll("[data-mini-idx]").forEach((host) => {
      const item = list[Number(host.dataset.miniIdx)];
      if (item) renderSummaryMiniChart(host, item);
    });
  }

  filterBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      state.summaryFilter = btn.dataset.sf;
      filterBtns.forEach((b) => b.classList.toggle("active", b === btn));
      renderSummaryCards(state.summaryFilter);
    });
  });

  // 初始渲染健康摘要所有对比微图
  renderSummaryCards(state.summaryFilter);

  // 渲染 8 张核心矢量图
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

  // 渲染 4 张交互式图形化统计图表（零传统表格）
  const weeklyHost = root.querySelector("#chWeeklyCombo");
  const drawWeekly = () => renderWeeklyComboChart(weeklyHost, weeklyStats, state.weeklyMetric);
  root.querySelector("#weeklyMetricSeg").appendChild(
    createSegmented(
      [
        { value: "minutes", label: "运动时长" },
        { value: "burn_kcal", label: "运动消耗" },
        { value: "avg_intake_kcal", label: "日均饮食" },
      ],
      state.weeklyMetric,
      (val) => {
        state.weeklyMetric = val;
        drawWeekly();
      }
    )
  );
  drawWeekly();

  const kindEffHost = root.querySelector("#chKindEfficiency");
  const drawKindEff = () => renderKindEfficiencyChart(kindEffHost, kindStats, state.kindMetric);
  root.querySelector("#kindMetricSeg").appendChild(
    createSegmented(
      [
        { value: "kcal", label: "总消耗" },
        { value: "kcal_per_min", label: "燃脂效率" },
        { value: "km", label: "总里程" },
        { value: "sessions", label: "次数" },
      ],
      state.kindMetric,
      (val) => {
        state.kindMetric = val;
        drawKindEff();
      }
    )
  );
  drawKindEff();

  renderMealStructureBars(root.querySelector("#chMealStruct"), slotStats);

  const foodHost = root.querySelector("#chTopFoods");
  const drawFoods = () => renderTopFoodsChart(foodHost, topFoods, state.foodSort);
  root.querySelector("#foodSortSeg").appendChild(
    createSegmented(
      [
        { value: "count", label: "按频次" },
        { value: "kcal", label: "按热量" },
      ],
      state.foodSort,
      (val) => {
        state.foodSort = val;
        drawFoods();
      }
    )
  );
  drawFoods();
}
