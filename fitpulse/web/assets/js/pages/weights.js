/**
 * 体重监测页（Weights）：
 * - 交互式平滑曲线图（叠加目标虚线 + 悬停磁吸读数）
 * - 智能方向语义着色（自动识别增肌 vs 减脂目标方向）
 * - 支持同日覆盖确认、悬停编辑/删除与 4 秒撤销恢复、分页浏览
 */

import {
  api,
  bmiCategory,
  escapeHtml,
  fmtKg,
  fmtNum,
  shiftIsoDate,
} from "../api.js";
import { renderWeightChart } from "../charts.js";
import { createSegmented, openQuickLogDrawer, showToast } from "../components.js";
import { icon } from "../icons.js";

const state = {
  range: "30d",
  page: 1,
  size: 12,
};

function resolveBounds(today) {
  if (state.range === "7d") return { start: shiftIsoDate(today, -6), end: today };
  if (state.range === "30d") return { start: shiftIsoDate(today, -29), end: today };
  if (state.range === "90d") return { start: shiftIsoDate(today, -89), end: today };
  return { start: "", end: "" };
}

export async function renderWeightsPage(root, app) {
  const bounds = resolveBounds(app.today);
  const data = await api.listWeights({
    start: bounds.start,
    end: bounds.end,
    page: state.page,
    size: state.size,
  });

  const totalPages = Math.max(1, Math.ceil(data.total / state.size));
  if (state.page > totalPages) {
    state.page = totalPages;
    return renderWeightsPage(root, app);
  }

  const series = data.series || [];
  const goals = data.goals || {};
  const profile = data.profile;
  const latest = series.length ? series[series.length - 1] : null;
  const first = series.length ? series[0] : null;
  const delta = latest && first ? latest.kg - first.kg : null;

  // 按目标方向判断变化是否为积极进展（支持增肌 / 减脂双向）
  let deltaTone = "pill-muted";
  let deltaText = "区间持平";
  if (delta !== null && series.length >= 2) {
    const sign = delta > 0 ? "+" : "";
    deltaText = `区间 ${sign}${delta.toFixed(1)} kg`;
    if (Math.abs(delta) < 0.05) {
      deltaTone = "pill-muted";
    } else if (goals.target_kg !== null && goals.baseline_kg !== null) {
      const wantGain = goals.target_kg > goals.baseline_kg;
      const onTrack = wantGain ? delta > 0 : delta < 0;
      deltaTone = onTrack ? "pill-accent" : "pill-warn";
    } else {
      deltaTone = "pill-muted";
    }
  }

  const bmiInfo = bmiCategory(profile?.bmi);
  let targetHint = "尚未设定目标体重";
  if (goals.target_kg !== null && latest) {
    const diff = latest.kg - goals.target_kg;
    if (Math.abs(diff) < 0.05) targetHint = "已精确达到目标体重";
    else if (diff > 0) targetHint = `高于目标 ${diff.toFixed(1)} kg`;
    else targetHint = `低于目标 ${Math.abs(diff).toFixed(1)} kg`;
  }

  root.innerHTML = `
    <div class="page-enter" style="display:flex;flex-direction:column;gap:18px;">
      <header class="page-header">
        <div>
          <h1 class="page-title">体重监测</h1>
        </div>
        <div class="header-actions">
          <div id="weightRangeSeg"></div>
          <button type="button" class="btn btn-primary" id="btnAddWeight">${icon("plus", 15)} 记录体重</button>
        </div>
      </header>

      <section class="grid-3">
        <div class="card kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">区间最新体重</span>
            <span class="pill ${deltaTone} num">${escapeHtml(deltaText)}</span>
          </div>
          <div class="kpi-value-row num">
            <span class="kpi-num">${latest ? fmtKg(latest.kg) : "—"}</span>
            <span class="kpi-unit">kg</span>
          </div>
          <div class="kpi-foot num"><span>${latest ? `记录于 ${latest.day}` : "暂无体重记录"}</span></div>
        </div>

        <div class="card kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">目标体重参考</span>
            <span class="pill pill-muted">${goals.target_kg ? `基线 ${fmtKg(goals.baseline_kg)} kg` : "未设置"}</span>
          </div>
          <div class="kpi-value-row num">
            <span class="kpi-num">${goals.target_kg ? fmtKg(goals.target_kg) : "—"}</span>
            <span class="kpi-unit">kg</span>
          </div>
          <div class="kpi-foot"><span>${escapeHtml(targetHint)}</span></div>
        </div>

        <div class="card kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">当前 BMI 指数</span>
            <span class="pill pill-${bmiInfo.tone}">${escapeHtml(bmiInfo.label)}</span>
          </div>
          <div class="kpi-value-row num">
            <span class="kpi-num">${profile?.bmi ? profile.bmi.toFixed(1) : "—"}</span>
            <span class="kpi-unit">kg/m²</span>
          </div>
          <div class="kpi-foot num"><span>${profile ? `身高 ${profile.height_cm.toFixed(0)} cm` : "完善身高后自动计算"}</span></div>
        </div>
      </section>

      <section class="card">
        <div class="card-head">
          <h2 class="card-title card-title-row">
            <span class="card-title-icon">${icon("trendingDown", 15)}</span>
            <span>体重变化曲线</span>
          </h2>
          <span class="subtle num" style="font-size:12px;">共 ${series.length} 个测量点</span>
        </div>
        <div id="weightMainChart"></div>
      </section>

      <section class="card">
        <div class="card-head">
          <h2 class="card-title card-title-row">
            <span class="card-title-icon muted">${icon("table", 15)}</span>
            <span>历史称重明细</span>
          </h2>
        </div>
        <div id="weightTableHost"></div>
      </section>
    </div>
  `;

  root.querySelector("#weightRangeSeg").appendChild(
    createSegmented(
      [
        { value: "7d", label: "近 7 天" },
        { value: "30d", label: "近 30 天" },
        { value: "90d", label: "近 90 天" },
        { value: "all", label: "全部" },
      ],
      state.range,
      (val) => {
        state.range = val;
        state.page = 1;
        app.refreshCurrentPage();
      }
    )
  );

  root.querySelector("#btnAddWeight").addEventListener("click", () =>
    openQuickLogDrawer(app, { tab: "weight" })
  );

  const chartHost = root.querySelector("#weightMainChart");
  renderWeightChart(chartHost, series, {
    targetKg: goals.target_kg,
    height: 240,
    emptyTitle: "此时间段暂无体重数据",
    emptyDesc: "点击右上角「记录体重」新增今日称重，即可看到趋势曲线。",
  });

  const tableHost = root.querySelector("#weightTableHost");
  if (!data.items.length) {
    tableHost.innerHTML = `
      <div class="empty-state">
        <div class="empty-state-icon">${icon("scale", 20)}</div>
        <div class="empty-state-title">还没有体重记录</div>
        <div class="empty-state-desc">建议每天晨起空腹称重一次，持续观察周均趋势。</div>
      </div>
    `;
    return;
  }

  // 构建同页相邻差值映射
  const seriesIdxByDay = new Map(series.map((s, i) => [s.day, i]));

  tableHost.innerHTML = `
    <div class="data-table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th>测量日期</th>
            <th class="right">体重</th>
            <th class="right">较前次变化</th>
            <th class="right">距目标</th>
            <th class="right" style="width:92px;">操作</th>
          </tr>
        </thead>
        <tbody>
          ${data.items
            .map((w) => {
              const sIdx = seriesIdxByDay.get(w.day);
              let diffHtml = `<span class="subtle">—</span>`;
              if (sIdx !== undefined && sIdx > 0) {
                const d = w.kg - series[sIdx - 1].kg;
                const sign = d > 0 ? "+" : "";
                diffHtml = `<span class="num ${Math.abs(d) < 0.05 ? "subtle" : "muted"}">${sign}${d.toFixed(1)} kg</span>`;
              }
              let targetCol = `<span class="subtle">—</span>`;
              if (goals.target_kg !== null) {
                const td = w.kg - goals.target_kg;
                targetCol = `<span class="num muted">${td > 0 ? "+" : ""}${td.toFixed(1)} kg</span>`;
              }
              return `
                <tr>
                  <td class="num muted">${escapeHtml(w.day)}</td>
                  <td class="right num"><strong>${fmtKg(w.kg)}</strong> kg</td>
                  <td class="right">${diffHtml}</td>
                  <td class="right">${targetCol}</td>
                  <td class="right">
                    <div class="row-actions">
                      <button type="button" class="action-icon-btn" data-edit-wt="${escapeHtml(w.day)}" title="更新当日体重">${icon("edit", 14)}</button>
                      <button type="button" class="action-icon-btn danger" data-del-wt="${escapeHtml(w.day)}" title="删除">${icon("trash", 14)}</button>
                    </div>
                  </td>
                </tr>`;
            })
            .join("")}
        </tbody>
      </table>
    </div>
    <div class="pagination num">
      <span>共 ${fmtNum(data.total)} 条 · 第 ${state.page} / ${totalPages} 页</span>
      <div style="display:flex;gap:6px;">
        <button type="button" class="btn btn-sm" id="wtPrev" ${state.page <= 1 ? "disabled" : ""}>${icon("chevronLeft", 14)} 上一页</button>
        <button type="button" class="btn btn-sm" id="wtNext" ${state.page >= totalPages ? "disabled" : ""}>下一页 ${icon("chevronRight", 14)}</button>
      </div>
    </div>
  `;

  tableHost.querySelector("#wtPrev").addEventListener("click", () => {
    if (state.page > 1) {
      state.page -= 1;
      app.refreshCurrentPage();
    }
  });
  tableHost.querySelector("#wtNext").addEventListener("click", () => {
    if (state.page < totalPages) {
      state.page += 1;
      app.refreshCurrentPage();
    }
  });

  tableHost.querySelectorAll("[data-edit-wt]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = data.items.find((w) => w.day === btn.dataset.editWt);
      if (target) openQuickLogDrawer(app, { tab: "weight", weight: target });
    });
  });

  tableHost.querySelectorAll("[data-del-wt]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (btn.disabled) return;
      btn.disabled = true;
      const day = btn.dataset.delWt;
      const backup = data.items.find((w) => w.day === day);
      try {
        await api.deleteWeight(day);
        await app.refreshCurrentPage();
        showToast(`已删除 ${day} 的体重记录`, {
          undoLabel: "撤销",
          onUndo: async () => {
            if (!backup) return;
            await api.saveWeight({ day: backup.day, kg: backup.kg, replace: true });
            await app.refreshCurrentPage();
            showToast(`已恢复 ${backup.day} 体重 ${fmtKg(backup.kg)} kg`);
          },
        });
      } catch (err) {
        btn.disabled = false;
        showToast(err.message || "删除失败", { tone: "warn" });
      }
    });
  });
}
