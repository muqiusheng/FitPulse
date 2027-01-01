/**
 * FitPulse 定制交互式 SVG 矢量图表库
 * - 100% 跟随双主题 CSS 变量（暖石白昼 / 深空暗黑瞬间联动）
 * - 涵盖：体重趋势+7日均线、活跃矩阵、运动类型分布、跑步配速、每日摄入、
 *   四餐环形图、每日能量平衡对比、星期训练分布、五维健康综合雷达、健康得分环
 */

import { KIND_LABELS, SLOT_LABELS, escapeHtml, fmtNum, fmtPace, shortDay } from "./api.js";
import { icon } from "./icons.js";

let _uid = 1;
function uid(prefix) {
  return `${prefix}_${_uid++}`;
}

function isViewportScrolling() {
  return document.documentElement.dataset.scrolling === "true";
}

function renderEmptyChart(container, title, desc) {
  container.innerHTML = `
    <div class="empty-state" style="padding:28px 16px;">
      <div class="empty-state-icon">${icon("chart", 20)}</div>
      <div class="empty-state-title">${escapeHtml(title)}</div>
      <div class="empty-state-desc">${escapeHtml(desc)}</div>
    </div>
  `;
}

function buildSmoothPath(pts) {
  if (!pts.length) return "";
  if (pts.length === 1) return `M ${pts[0].x} ${pts[0].y}`;
  let d = `M ${pts[0].x.toFixed(2)} ${pts[0].y.toFixed(2)}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const cur = pts[i];
    const nxt = pts[i + 1];
    const mx = ((cur.x + nxt.x) / 2).toFixed(2);
    const my = ((cur.y + nxt.y) / 2).toFixed(2);
    d += ` Q ${cur.x.toFixed(2)} ${cur.y.toFixed(2)} ${mx} ${my}`;
  }
  const last = pts[pts.length - 1];
  d += ` T ${last.x.toFixed(2)} ${last.y.toFixed(2)}`;
  return d;
}

/**
 * 1. 体重平滑趋势折线图（含目标虚线 + 可选 7 日移动平均平滑线 + 磁吸十字准线）
 */
export function renderWeightChart(container, series, options = {}) {
  const {
    targetKg = null,
    ma7Series = null,
    height = 200,
    emptyTitle = "暂无体重趋势数据",
    emptyDesc = "记录至少 1 次体重后，这里会自动绘制平滑变化曲线。",
  } = options;

  if (!series || series.length === 0) {
    renderEmptyChart(container, emptyTitle, emptyDesc);
    return;
  }

  const ma7Map = new Map((ma7Series || []).map((item) => [item.day, Number(item.ma7)]));

  const W = Math.max(360, container.clientWidth || 520);
  const H = height;
  const padL = 44;
  const padR = 16;
  const padT = 22;
  const padB = 28;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const values = series.map((d) => Number(d.kg));
  if (targetKg !== null && targetKg !== undefined) values.push(Number(targetKg));
  ma7Map.forEach((v) => {
    if (Number.isFinite(v)) values.push(v);
  });
  const rawMin = Math.min(...values);
  const rawMax = Math.max(...values);
  const span = Math.max(1.2, rawMax - rawMin);
  const minV = rawMin - span * 0.16;
  const maxV = rawMax + span * 0.16;

  const yOf = (val) => padT + (1 - (val - minV) / (maxV - minV)) * plotH;
  const pts = series.map((item, i) => ({
    ...item,
    kg: Number(item.kg),
    ma7: ma7Map.has(item.day) ? ma7Map.get(item.day) : null,
    x:
      series.length === 1
        ? padL + plotW / 2
        : padL + (i / (series.length - 1)) * plotW,
    y: yOf(Number(item.kg)),
  }));

  const ma7Pts = pts
    .filter((p) => p.ma7 !== null)
    .map((p) => ({ x: p.x, y: yOf(p.ma7) }));

  const gradId = uid("wgrad");
  const pathD = buildSmoothPath(pts);
  const ma7PathD = ma7Pts.length > 1 ? buildSmoothPath(ma7Pts) : "";
  const areaD =
    pts.length > 1
      ? `${pathD} L ${pts[pts.length - 1].x.toFixed(2)} ${(H - padB).toFixed(2)} L ${pts[0].x.toFixed(2)} ${(H - padB).toFixed(2)} Z`
      : "";

  const yTicks = [0, 0.5, 1]
    .map((r) => {
      const val = maxV - r * (maxV - minV);
      const y = padT + r * plotH;
      return `
        <line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}"
          stroke="var(--chart-grid)" stroke-width="1" />
        <text x="${padL - 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="end"
          fill="var(--chart-axis)" font-size="11" class="num">${val.toFixed(1)}</text>
      `;
    })
    .join("");

  const labelIndices =
    pts.length <= 5
      ? pts.map((_, i) => i)
      : [0, Math.floor((pts.length - 1) / 2), pts.length - 1];
  const xLabels = labelIndices
    .map((idx) => {
      const p = pts[idx];
      const anchor = idx === 0 ? "start" : idx === pts.length - 1 ? "end" : "middle";
      return `<text x="${p.x.toFixed(1)}" y="${H - 7}" text-anchor="${anchor}"
        fill="var(--chart-axis)" font-size="11" class="num">${shortDay(p.day)}</text>`;
    })
    .join("");

  let targetLine = "";
  if (targetKg !== null && targetKg !== undefined) {
    const ty = yOf(Number(targetKg));
    targetLine = `
      <line x1="${padL}" y1="${ty.toFixed(1)}" x2="${W - padR}" y2="${ty.toFixed(1)}"
        stroke="var(--chart-target)" stroke-width="1.25" stroke-dasharray="4 4" opacity="0.85" />
      <text x="${W - padR - 2}" y="${(ty - 5).toFixed(1)}" text-anchor="end"
        fill="var(--chart-target)" font-size="10.5" font-weight="600" class="num">目标 ${Number(targetKg).toFixed(1)} kg</text>
    `;
  }

  const singleDot =
    pts.length === 1
      ? `<circle cx="${pts[0].x}" cy="${pts[0].y}" r="5" fill="var(--chart-line)" stroke="var(--bg-surface)" stroke-width="2" />`
      : "";

  container.innerHTML = `
    <div class="chart-stage" style="height:${H}px;">
      <svg class="chart-svg" viewBox="0 0 ${W} ${H}" width="100%" height="${H}">
        <defs>
          <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="var(--chart-fill-top)" />
            <stop offset="100%" stop-color="var(--chart-fill-bot)" />
          </linearGradient>
        </defs>
        ${yTicks}
        ${targetLine}
        ${areaD ? `<path d="${areaD}" fill="url(#${gradId})" />` : ""}
        ${pts.length > 1 ? `<path d="${pathD}" fill="none" stroke="var(--chart-line)" stroke-width="2.25" stroke-linecap="round" stroke-linejoin="round" />` : ""}
        ${ma7PathD ? `<path d="${ma7PathD}" fill="none" stroke="var(--chart-pace)" stroke-width="1.65" stroke-dasharray="5 3" opacity="0.85" stroke-linecap="round" />` : ""}
        ${singleDot}
        ${xLabels}
        <g class="hover-layer" style="display:none;">
          <line class="hover-line" y1="${padT}" y2="${H - padB}" stroke="var(--border-strong)" stroke-dasharray="3 3" stroke-width="1.2" />
          <circle class="hover-halo" r="8" fill="var(--accent-soft-2)" />
          <circle class="hover-dot" r="4.2" fill="var(--chart-line)" stroke="var(--bg-surface)" stroke-width="2" />
        </g>
        <rect class="hit-area" x="${padL}" y="${padT}" width="${plotW}" height="${plotH}" fill="transparent" style="cursor:crosshair;" />
      </svg>
      <div class="chart-tooltip num"></div>
    </div>
  `;

  const stage = container.querySelector(".chart-stage");
  const svg = stage.querySelector("svg");
  const hit = stage.querySelector(".hit-area");
  const hoverLayer = stage.querySelector(".hover-layer");
  const hoverLine = stage.querySelector(".hover-line");
  const hoverHalo = stage.querySelector(".hover-halo");
  const hoverDot = stage.querySelector(".hover-dot");
  const tip = stage.querySelector(".chart-tooltip");

  function updateHover(clientX) {
    const rect = svg.getBoundingClientRect();
    const relX = ((clientX - rect.left) / rect.width) * W;
    let best = pts[0];
    let bestDist = Infinity;
    for (const p of pts) {
      const dist = Math.abs(p.x - relX);
      if (dist < bestDist) {
        bestDist = dist;
        best = p;
      }
    }
    hoverLayer.style.display = "block";
    hoverLine.setAttribute("x1", best.x.toFixed(1));
    hoverLine.setAttribute("x2", best.x.toFixed(1));
    hoverHalo.setAttribute("cx", best.x.toFixed(1));
    hoverHalo.setAttribute("cy", best.y.toFixed(1));
    hoverDot.setAttribute("cx", best.x.toFixed(1));
    hoverDot.setAttribute("cy", best.y.toFixed(1));

    const lines = [`<div>${best.day} · <strong>${best.kg.toFixed(1)} kg</strong></div>`];
    if (best.ma7 !== null) {
      lines.push(`<div class="chart-tooltip-sub">7日均线 ${best.ma7.toFixed(2)} kg</div>`);
    }
    if (targetKg !== null && targetKg !== undefined) {
      const diff = best.kg - Number(targetKg);
      lines.push(`<div class="chart-tooltip-sub">距目标 ${diff > 0 ? "+" : ""}${diff.toFixed(1)} kg</div>`);
    }
    tip.innerHTML = lines.join("");
    const pctX = Math.max(14, Math.min(86, (best.x / W) * 100));
    tip.style.left = `${pctX}%`;
    tip.style.top = `${Math.max(40, best.y)}px`;
    tip.classList.add("visible");
  }

  hit.addEventListener("mousemove", (e) => {
    if (isViewportScrolling()) return;
    updateHover(e.clientX);
  });
  hit.addEventListener("mouseleave", () => {
    hoverLayer.style.display = "none";
    tip.classList.remove("visible");
  });
}

/**
 * 2. 活跃天数打卡矩阵
 */
export function renderActiveMatrix(container, { start, end, activeDays }) {
  const activeSet = new Set(activeDays || []);
  const days = [];
  const [sy, sm, sd] = start.split("-").map(Number);
  const [ey, em, ed] = end.split("-").map(Number);
  let cur = new Date(Date.UTC(sy, sm - 1, sd));
  const stop = new Date(Date.UTC(ey, em - 1, ed));
  while (cur <= stop && days.length < 120) {
    days.push(cur.toISOString().slice(0, 10));
    cur = new Date(cur.getTime() + 86400000);
  }

  if (!days.length) {
    renderEmptyChart(container, "暂无日期范围", "请选择有效的起止日期。");
    return;
  }

  const cells = days
    .map((d) => {
      const on = activeSet.has(d);
      return `<div class="active-cell ${on ? "on" : ""}" title="${d} · ${on ? "有运动记录" : "休息日"}"></div>`;
    })
    .join("");

  container.innerHTML = `
    <div style="display:flex;flex-direction:column;gap:12px;">
      <div class="active-matrix">${cells}</div>
      <div style="display:flex;align-items:center;justify-content:space-between;font-size:12px;color:var(--text-3);">
        <span class="num">${start} 至 ${end}</span>
        <span style="display:inline-flex;align-items:center;gap:10px;">
          <span style="display:inline-flex;align-items:center;gap:5px;">
            <span style="width:10px;height:10px;border-radius:3px;background:var(--bg-subtle);border:1px solid var(--border);display:inline-block;"></span>休息
          </span>
          <span style="display:inline-flex;align-items:center;gap:5px;">
            <span style="width:10px;height:10px;border-radius:3px;background:var(--accent);display:inline-block;"></span>运动活跃
          </span>
        </span>
      </div>
    </div>
  `;
}

/**
 * 3. 各运动类型时长水平条形图
 */
export function renderKindBars(container, minutesByKind) {
  const entries = Object.entries(KIND_LABELS).map(([kind, label]) => ({
    kind,
    label,
    minutes: Number((minutesByKind || {})[kind] || 0),
  }));
  const total = entries.reduce((acc, item) => acc + item.minutes, 0);
  if (total <= 0) {
    renderEmptyChart(container, "此期间暂无运动时长", "记录一次跑步、步行或健身后，这里会展示各类型时长占比。");
    return;
  }
  const maxVal = Math.max(...entries.map((e) => e.minutes), 1);
  entries.sort((a, b) => b.minutes - a.minutes);

  container.innerHTML = `
    <div class="hbar-list">
      ${entries
        .map((item) => {
          const share = Math.round((item.minutes / total) * 100);
          const width = Math.max(item.minutes > 0 ? 4 : 0, (item.minutes / maxVal) * 100);
          return `
            <div class="hbar-row">
              <div class="hbar-meta">
                <span style="font-weight:500;">${escapeHtml(item.label)}</span>
                <span class="num subtle"><strong style="color:var(--text-1);">${fmtNum(item.minutes)}</strong> 分钟 · ${share}%</span>
              </div>
              <div class="hbar-track">
                <div class="hbar-fill" style="width:${width.toFixed(1)}%; opacity:${item.minutes > 0 ? 1 : 0.2};"></div>
              </div>
            </div>
          `;
        })
        .join("")}
    </div>
  `;
}

/**
 * 4. 跑步配速变化趋势图
 */
export function renderPaceChart(container, paceByDay, options = {}) {
  const { height = 196 } = options;
  if (!paceByDay || paceByDay.length === 0) {
    renderEmptyChart(
      container,
      "此时间段暂无跑步配速记录",
      "添加带距离（km）的「跑步」记录后，系统会自动按天汇总配速趋势。"
    );
    return;
  }

  const W = Math.max(360, container.clientWidth || 480);
  const H = height;
  const padL = 50;
  const padR = 16;
  const padT = 20;
  const padB = 28;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const vals = paceByDay.map((d) => Number(d.pace));
  const rawMin = Math.min(...vals);
  const rawMax = Math.max(...vals);
  const span = Math.max(0.6, rawMax - rawMin);
  const minV = Math.max(2.0, rawMin - span * 0.18);
  const maxV = rawMax + span * 0.18;

  const yOf = (val) => padT + (1 - (val - minV) / (maxV - minV)) * plotH;
  const pts = paceByDay.map((item, i) => ({
    ...item,
    pace: Number(item.pace),
    x:
      paceByDay.length === 1
        ? padL + plotW / 2
        : padL + (i / (paceByDay.length - 1)) * plotW,
    y: yOf(Number(item.pace)),
  }));

  const gradId = uid("pgrad");
  const pathD = buildSmoothPath(pts);
  const areaD =
    pts.length > 1
      ? `${pathD} L ${pts[pts.length - 1].x.toFixed(2)} ${(H - padB).toFixed(2)} L ${pts[0].x.toFixed(2)} ${(H - padB).toFixed(2)} Z`
      : "";

  const yTicks = [0, 0.5, 1]
    .map((r) => {
      const val = maxV - r * (maxV - minV);
      const y = padT + r * plotH;
      return `
        <line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}"
          stroke="var(--chart-grid)" stroke-width="1" />
        <text x="${padL - 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="end"
          fill="var(--chart-axis)" font-size="11" class="num">${val.toFixed(1)}'</text>
      `;
    })
    .join("");

  const labelIndices =
    pts.length <= 5 ? pts.map((_, i) => i) : [0, Math.floor((pts.length - 1) / 2), pts.length - 1];
  const xLabels = labelIndices
    .map((idx) => {
      const p = pts[idx];
      const anchor = idx === 0 ? "start" : idx === pts.length - 1 ? "end" : "middle";
      return `<text x="${p.x.toFixed(1)}" y="${H - 7}" text-anchor="${anchor}"
        fill="var(--chart-axis)" font-size="11" class="num">${shortDay(p.day)}</text>`;
    })
    .join("");

  container.innerHTML = `
    <div class="chart-stage" style="height:${H}px;">
      <svg class="chart-svg" viewBox="0 0 ${W} ${H}" width="100%" height="${H}">
        <defs>
          <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="var(--chart-pace-fill)" />
            <stop offset="100%" stop-color="transparent" />
          </linearGradient>
        </defs>
        ${yTicks}
        ${areaD ? `<path d="${areaD}" fill="url(#${gradId})" />` : ""}
        ${pts.length > 1 ? `<path d="${pathD}" fill="none" stroke="var(--chart-pace)" stroke-width="2.2" stroke-linecap="round" />` : ""}
        ${pts.map((p) => `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="3.2" fill="var(--chart-pace)" stroke="var(--bg-surface)" stroke-width="1.5" />`).join("")}
        ${xLabels}
        <g class="hover-layer" style="display:none;">
          <line class="hover-line" y1="${padT}" y2="${H - padB}" stroke="var(--border-strong)" stroke-dasharray="3 3" stroke-width="1.2" />
          <circle class="hover-dot" r="5" fill="var(--chart-pace)" stroke="var(--bg-surface)" stroke-width="2" />
        </g>
        <rect class="hit-area" x="${padL}" y="${padT}" width="${plotW}" height="${plotH}" fill="transparent" style="cursor:crosshair;" />
      </svg>
      <div class="chart-tooltip num"></div>
    </div>
  `;

  const stage = container.querySelector(".chart-stage");
  const svg = stage.querySelector("svg");
  const hit = stage.querySelector(".hit-area");
  const hoverLayer = stage.querySelector(".hover-layer");
  const hoverLine = stage.querySelector(".hover-line");
  const hoverDot = stage.querySelector(".hover-dot");
  const tip = stage.querySelector(".chart-tooltip");

  hit.addEventListener("mousemove", (e) => {
    if (isViewportScrolling()) return;
    const rect = svg.getBoundingClientRect();
    const relX = ((e.clientX - rect.left) / rect.width) * W;
    let best = pts[0];
    let bestDist = Infinity;
    for (const p of pts) {
      const dist = Math.abs(p.x - relX);
      if (dist < bestDist) {
        bestDist = dist;
        best = p;
      }
    }
    hoverLayer.style.display = "block";
    hoverLine.setAttribute("x1", best.x.toFixed(1));
    hoverLine.setAttribute("x2", best.x.toFixed(1));
    hoverDot.setAttribute("cx", best.x.toFixed(1));
    hoverDot.setAttribute("cy", best.y.toFixed(1));
    tip.innerHTML = `<div>${best.day} · <strong>${fmtPace(best.pace)}</strong></div><div class="chart-tooltip-sub">${best.pace.toFixed(2)} 分钟/公里</div>`;
    tip.style.left = `${Math.max(15, Math.min(85, (best.x / W) * 100))}%`;
    tip.style.top = `${Math.max(36, best.y)}px`;
    tip.classList.add("visible");
  });
  hit.addEventListener("mouseleave", () => {
    hoverLayer.style.display = "none";
    tip.classList.remove("visible");
  });
}

/**
 * 5. 每日饮食摄入柱状图（精确区分 0 kcal 与未记录 null）
 */
export function renderIntakeBars(container, intakeByDay, dailyKcalGoal = null, options = {}) {
  const { height = 196 } = options;
  const recorded = (intakeByDay || []).filter((d) => d.kcal !== null && d.kcal !== undefined);
  if (!recorded.length) {
    renderEmptyChart(container, "此时间段暂无饮食热量记录", "记录每日三餐或加餐后，这里会对比每天的实际摄入与目标线。");
    return;
  }

  const W = Math.max(360, container.clientWidth || 500);
  const H = height;
  const padL = 46;
  const padR = 14;
  const padT = 20;
  const padB = 28;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const maxData = Math.max(...recorded.map((d) => d.kcal), dailyKcalGoal || 0, 500);
  const maxV = Math.ceil((maxData * 1.15) / 100) * 100;
  const yOf = (val) => padT + (1 - val / maxV) * plotH;

  const n = intakeByDay.length;
  const slotW = plotW / n;
  const barW = Math.max(3.5, Math.min(24, slotW * 0.64));

  const yTicks = [0, 0.5, 1]
    .map((r) => {
      const val = Math.round(maxV * (1 - r));
      const y = padT + r * plotH;
      return `
        <line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}"
          stroke="var(--chart-grid)" stroke-width="1" />
        <text x="${padL - 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="end"
          fill="var(--chart-axis)" font-size="11" class="num">${val}</text>
      `;
    })
    .join("");

  let goalLine = "";
  if (dailyKcalGoal) {
    const gy = yOf(dailyKcalGoal);
    goalLine = `
      <line x1="${padL}" y1="${gy.toFixed(1)}" x2="${W - padR}" y2="${gy.toFixed(1)}"
        stroke="var(--chart-target)" stroke-width="1.25" stroke-dasharray="4 4" />
      <text x="${W - padR - 2}" y="${(gy - 5).toFixed(1)}" text-anchor="end"
        fill="var(--chart-target)" font-size="10.5" font-weight="600" class="num">目标 ${fmtNum(dailyKcalGoal)}</text>
    `;
  }

  const bars = intakeByDay
    .map((item, i) => {
      const cx = padL + (i + 0.5) * slotW;
      const x = cx - barW / 2;
      if (item.kcal === null || item.kcal === undefined) {
        return `<circle cx="${cx.toFixed(1)}" cy="${(H - padB - 2).toFixed(1)}" r="1.5" fill="var(--chart-bar-muted)" opacity="0.7" />`;
      }
      if (item.kcal === 0) {
        return `<rect x="${x.toFixed(1)}" y="${(H - padB - 4).toFixed(1)}" width="${barW.toFixed(1)}" height="4" rx="2" fill="var(--info)" />`;
      }
      const y = yOf(item.kcal);
      const h = Math.max(3, H - padB - y);
      const isOver = dailyKcalGoal && item.kcal > dailyKcalGoal;
      const fill = isOver ? "var(--chart-bar-over)" : "var(--chart-bar)";
      return `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" rx="3.5" fill="${fill}" opacity="0.9" />`;
    })
    .join("");

  const labelIndices = n <= 7 ? intakeByDay.map((_, i) => i) : [0, Math.floor((n - 1) / 2), n - 1];
  const xLabels = labelIndices
    .map((idx) => {
      const cx = padL + (idx + 0.5) * slotW;
      return `<text x="${cx.toFixed(1)}" y="${H - 7}" text-anchor="middle"
        fill="var(--chart-axis)" font-size="11" class="num">${shortDay(intakeByDay[idx].day)}</text>`;
    })
    .join("");

  container.innerHTML = `
    <div class="chart-stage" style="height:${H}px;">
      <svg class="chart-svg" viewBox="0 0 ${W} ${H}" width="100%" height="${H}">
        ${yTicks}
        ${bars}
        ${goalLine}
        ${xLabels}
        <rect class="hover-band" y="${padT}" height="${plotH}" fill="var(--bg-hover)" style="display:none;pointer-events:none;" rx="4" />
        <rect class="hit-area" x="${padL}" y="${padT}" width="${plotW}" height="${plotH}" fill="transparent" style="cursor:crosshair;" />
      </svg>
      <div class="chart-tooltip num"></div>
    </div>
  `;

  const stage = container.querySelector(".chart-stage");
  const svg = stage.querySelector("svg");
  const hit = stage.querySelector(".hit-area");
  const band = stage.querySelector(".hover-band");
  const tip = stage.querySelector(".chart-tooltip");

  hit.addEventListener("mousemove", (e) => {
    if (isViewportScrolling()) return;
    const rect = svg.getBoundingClientRect();
    const relX = ((e.clientX - rect.left) / rect.width) * W;
    const idx = Math.max(0, Math.min(n - 1, Math.floor((relX - padL) / slotW)));
    const item = intakeByDay[idx];
    const cx = padL + (idx + 0.5) * slotW;
    band.style.display = "block";
    band.setAttribute("x", (padL + idx * slotW).toFixed(1));
    band.setAttribute("width", slotW.toFixed(1));

    let line1 = "";
    let line2 = "";
    if (item.kcal === null || item.kcal === undefined) {
      line1 = `${item.day} · 未记录`;
      line2 = "当日无饮食日志";
    } else if (item.kcal === 0) {
      line1 = `${item.day} · <strong>0 kcal</strong>`;
      line2 = "零热量饮品 / 轻断食";
    } else {
      line1 = `${item.day} · <strong>${fmtNum(item.kcal)} kcal</strong>`;
      if (dailyKcalGoal) {
        const diff = dailyKcalGoal - item.kcal;
        line2 = diff >= 0 ? `低于目标 ${fmtNum(diff)} kcal` : `超出目标 ${fmtNum(Math.abs(diff))} kcal`;
      }
    }
    tip.innerHTML = `<div>${line1}</div>${line2 ? `<div class="chart-tooltip-sub">${line2}</div>` : ""}`;
    tip.style.left = `${Math.max(16, Math.min(84, (cx / W) * 100))}%`;
    tip.style.top = `${Math.max(40, item.kcal ? yOf(item.kcal) : H - padB - 20)}px`;
    tip.classList.add("visible");
  });

  hit.addEventListener("mouseleave", () => {
    band.style.display = "none";
    tip.classList.remove("visible");
  });
}

/**
 * 6. 四餐热量占比环形图
 */
export function renderMealDonut(container, mealPct) {
  const keys = ["breakfast", "lunch", "dinner", "snack"];
  const colors = [
    "var(--chart-slot-1)",
    "var(--chart-slot-2)",
    "var(--chart-slot-3)",
    "var(--chart-slot-4)",
  ];
  const entries = keys.map((k, idx) => ({
    key: k,
    label: SLOT_LABELS[k],
    pct: Number((mealPct || {})[k] || 0),
    color: colors[idx],
  }));
  const sum = entries.reduce((a, b) => a + b.pct, 0);
  if (sum <= 0) {
    renderEmptyChart(container, "暂无四餐热量占比", "此时间段内的饮食记录总热量为 0 或尚未录入。");
    return;
  }

  const size = 156;
  const cx = size / 2;
  const cy = size / 2;
  const r = 56;
  const C = 2 * Math.PI * r;
  let offset = 0;

  const rings = entries
    .map((e, idx) => {
      const len = (e.pct / 100) * C;
      const seg = `
        <circle class="donut-seg" data-idx="${idx}"
          cx="${cx}" cy="${cy}" r="${r}"
          fill="none" stroke="${e.color}" stroke-width="18"
          stroke-dasharray="${len.toFixed(2)} ${(C - len).toFixed(2)}"
          stroke-dashoffset="${(-offset).toFixed(2)}"
          transform="rotate(-90 ${cx} ${cy})"
          style="transition:stroke-width 150ms ease, opacity 150ms ease; cursor:pointer;" />
      `;
      offset += len;
      return seg;
    })
    .join("");

  const top = [...entries].sort((a, b) => b.pct - a.pct)[0];

  container.innerHTML = `
    <div class="donut-layout">
      <div style="position:relative;width:${size}px;height:${size}px;">
        <svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}">
          <circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="var(--bg-subtle)" stroke-width="18" />
          ${rings}
        </svg>
        <div class="donut-center" style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;pointer-events:none;">
          <span class="donut-center-val num" style="font-size:19px;font-weight:700;letter-spacing:-0.03em;">${top.pct.toFixed(1)}%</span>
          <span class="donut-center-lbl subtle" style="font-size:11.5px;">${top.label}最高</span>
        </div>
      </div>
      <div class="donut-legend">
        ${entries
          .map(
            (e, idx) => `
            <div class="donut-legend-item" data-idx="${idx}" style="cursor:pointer;">
              <span><span class="donut-swatch" style="background:${e.color};"></span>${e.label}</span>
              <strong class="num">${e.pct.toFixed(1)}%</strong>
            </div>`
          )
          .join("")}
      </div>
    </div>
  `;

  const segs = container.querySelectorAll(".donut-seg");
  const legends = container.querySelectorAll(".donut-legend-item");
  const centerVal = container.querySelector(".donut-center-val");
  const centerLbl = container.querySelector(".donut-center-lbl");

  function highlight(idx) {
    segs.forEach((s, i) => {
      s.setAttribute("stroke-width", i === idx ? "22" : "18");
      s.style.opacity = idx === -1 || i === idx ? "1" : "0.42";
    });
    legends.forEach((l, i) => l.classList.toggle("highlight", i === idx));
    const item = idx === -1 ? top : entries[idx];
    centerVal.textContent = `${item.pct.toFixed(1)}%`;
    centerLbl.textContent = idx === -1 ? `${top.label}最高` : item.label;
  }

  segs.forEach((s) => {
    s.addEventListener("mouseenter", () => highlight(Number(s.dataset.idx)));
    s.addEventListener("mouseleave", () => highlight(-1));
  });
  legends.forEach((l) => {
    l.addEventListener("mouseenter", () => highlight(Number(l.dataset.idx)));
    l.addEventListener("mouseleave", () => highlight(-1));
  });
}

/**
 * 7. 每日能量平衡对比图（饮食摄入 vs 运动消耗 + 净能量悬浮详情）
 */
export function renderEnergyBalanceChart(container, energyByDay, options = {}) {
  const { height = 196 } = options;
  const hasAny = (energyByDay || []).some(
    (d) => (d.intake_kcal !== null && d.intake_kcal > 0) || d.burn_kcal > 0
  );
  if (!energyByDay || !energyByDay.length || !hasAny) {
    renderEmptyChart(container, "暂无能量平衡数据", "记录饮食与运动后，这里会直观对比每日摄入与运动消耗。");
    return;
  }

  const W = Math.max(360, container.clientWidth || 500);
  const H = height;
  const padL = 46;
  const padR = 14;
  const padT = 20;
  const padB = 28;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const maxV =
    Math.ceil(
      (Math.max(
        ...energyByDay.map((d) => Math.max(d.intake_kcal || 0, d.burn_kcal || 0)),
        500
      ) *
        1.14) /
        100
    ) * 100;
  const yOf = (val) => padT + (1 - val / maxV) * plotH;

  const n = energyByDay.length;
  const slotW = plotW / n;
  const pairW = Math.max(5, Math.min(26, slotW * 0.72));
  const barW = Math.max(2.2, pairW * 0.46);
  const gap = Math.max(1, pairW - barW * 2);

  const yTicks = [0, 0.5, 1]
    .map((r) => {
      const val = Math.round(maxV * (1 - r));
      const y = padT + r * plotH;
      return `
        <line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}"
          stroke="var(--chart-grid)" stroke-width="1" />
        <text x="${padL - 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="end"
          fill="var(--chart-axis)" font-size="11" class="num">${val}</text>
      `;
    })
    .join("");

  const bars = energyByDay
    .map((d, i) => {
      const cx = padL + (i + 0.5) * slotW;
      const x1 = cx - pairW / 2;
      const x2 = x1 + barW + gap;
      let seg = "";
      if (d.intake_kcal !== null && d.intake_kcal > 0) {
        const y = yOf(d.intake_kcal);
        const h = Math.max(2.5, H - padB - y);
        seg += `<rect x="${x1.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" rx="2.5" fill="var(--chart-bar)" opacity="0.88" />`;
      }
      if (d.burn_kcal > 0) {
        const y = yOf(d.burn_kcal);
        const h = Math.max(2.5, H - padB - y);
        seg += `<rect x="${x2.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" rx="2.5" fill="var(--chart-pace)" opacity="0.92" />`;
      }
      return seg;
    })
    .join("");

  const labelIndices = n <= 7 ? energyByDay.map((_, i) => i) : [0, Math.floor((n - 1) / 2), n - 1];
  const xLabels = labelIndices
    .map((idx) => {
      const cx = padL + (idx + 0.5) * slotW;
      return `<text x="${cx.toFixed(1)}" y="${H - 7}" text-anchor="middle"
        fill="var(--chart-axis)" font-size="11" class="num">${shortDay(energyByDay[idx].day)}</text>`;
    })
    .join("");

  container.innerHTML = `
    <div style="display:flex;flex-direction:column;gap:8px;">
      <div class="chart-stage" style="height:${H}px;">
        <svg class="chart-svg" viewBox="0 0 ${W} ${H}" width="100%" height="${H}">
          ${yTicks}
          ${bars}
          ${xLabels}
          <rect class="hover-band" y="${padT}" height="${plotH}" fill="var(--bg-hover)" style="display:none;pointer-events:none;" rx="4" />
          <rect class="hit-area" x="${padL}" y="${padT}" width="${plotW}" height="${plotH}" fill="transparent" style="cursor:crosshair;" />
        </svg>
        <div class="chart-tooltip num"></div>
      </div>
      <div style="display:flex;align-items:center;justify-content:flex-end;gap:14px;font-size:11.5px;color:var(--text-3);">
        <span style="display:inline-flex;align-items:center;gap:5px;"><span style="width:9px;height:9px;border-radius:2.5px;background:var(--chart-bar);display:inline-block;"></span>饮食摄入</span>
        <span style="display:inline-flex;align-items:center;gap:5px;"><span style="width:9px;height:9px;border-radius:2.5px;background:var(--chart-pace);display:inline-block;"></span>运动消耗</span>
      </div>
    </div>
  `;

  const stage = container.querySelector(".chart-stage");
  const svg = stage.querySelector("svg");
  const hit = stage.querySelector(".hit-area");
  const band = stage.querySelector(".hover-band");
  const tip = stage.querySelector(".chart-tooltip");

  hit.addEventListener("mousemove", (e) => {
    if (isViewportScrolling()) return;
    const rect = svg.getBoundingClientRect();
    const relX = ((e.clientX - rect.left) / rect.width) * W;
    const idx = Math.max(0, Math.min(n - 1, Math.floor((relX - padL) / slotW)));
    const item = energyByDay[idx];
    const cx = padL + (idx + 0.5) * slotW;
    band.style.display = "block";
    band.setAttribute("x", (padL + idx * slotW).toFixed(1));
    band.setAttribute("width", slotW.toFixed(1));

    const intakeTxt = item.intake_kcal === null ? "未记录" : `${fmtNum(item.intake_kcal)} kcal`;
    const netTxt = item.net_kcal === null ? "—" : `${fmtNum(item.net_kcal)} kcal`;
    tip.innerHTML = `
      <div><strong>${item.day}</strong></div>
      <div class="chart-tooltip-sub">摄入 ${intakeTxt} · 消耗 ${fmtNum(item.burn_kcal)} kcal</div>
      <div class="chart-tooltip-sub">能量净值 ${netTxt}${item.workout_minutes ? ` · 运动 ${item.workout_minutes} 分钟` : ""}</div>
    `;
    tip.style.left = `${Math.max(18, Math.min(82, (cx / W) * 100))}%`;
    const topY = Math.min(
      item.intake_kcal ? yOf(item.intake_kcal) : H - padB,
      item.burn_kcal ? yOf(item.burn_kcal) : H - padB
    );
    tip.style.top = `${Math.max(46, topY)}px`;
    tip.classList.add("visible");
  });

  hit.addEventListener("mouseleave", () => {
    band.style.display = "none";
    tip.classList.remove("visible");
  });
}

/**
 * 8. 星期训练规律分布柱状图（周一至周日）
 */
export function renderWeekdayChart(container, weekdayDist, options = {}) {
  const { height = 196 } = options;
  const days = weekdayDist?.days || [];
  const totalSessions = days.reduce((acc, d) => acc + (d.sessions || 0), 0);
  if (!days.length || totalSessions <= 0) {
    renderEmptyChart(container, "暂无星期训练分布", "记录几次训练后，这里会分析你在一周内各天的运动偏好。");
    return;
  }

  const W = Math.max(340, container.clientWidth || 460);
  const H = height;
  const padL = 38;
  const padR = 14;
  const padT = 22;
  const padB = 28;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const maxMin = Math.max(...days.map((d) => d.minutes), 30);
  const maxV = Math.ceil((maxMin * 1.18) / 10) * 10;
  const yOf = (val) => padT + (1 - val / maxV) * plotH;
  const slotW = plotW / 7;
  const barW = Math.min(32, slotW * 0.56);

  const yTicks = [0, 0.5, 1]
    .map((r) => {
      const val = Math.round(maxV * (1 - r));
      const y = padT + r * plotH;
      return `
        <line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}"
          stroke="var(--chart-grid)" stroke-width="1" />
        <text x="${padL - 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="end"
          fill="var(--chart-axis)" font-size="11" class="num">${val}</text>
      `;
    })
    .join("");

  const bars = days
    .map((d, i) => {
      const cx = padL + (i + 0.5) * slotW;
      const x = cx - barW / 2;
      const isPeak = d.label === weekdayDist.peak_weekday;
      const h = d.minutes > 0 ? Math.max(5, H - padB - yOf(d.minutes)) : 4;
      const y = d.minutes > 0 ? H - padB - h : H - padB - 4;
      const fill = d.minutes === 0 ? "var(--chart-bar-muted)" : isPeak ? "var(--accent)" : "var(--chart-pace)";
      const labelTop =
        d.sessions > 0
          ? `<text x="${cx.toFixed(1)}" y="${(y - 5).toFixed(1)}" text-anchor="middle" fill="${isPeak ? "var(--accent)" : "var(--text-3)"}" font-size="10.5" font-weight="600" class="num">${d.sessions}次</text>`
          : "";
      return `
        <rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}"
          rx="5" fill="${fill}" opacity="${d.minutes > 0 ? (isPeak ? "0.96" : "0.78") : "0.45"}" />
        ${labelTop}
        <text x="${cx.toFixed(1)}" y="${H - 7}" text-anchor="middle"
          fill="${isPeak ? "var(--text-1)" : "var(--chart-axis)"}" font-weight="${isPeak ? "600" : "400"}" font-size="11.5">${d.label}</text>
      `;
    })
    .join("");

  container.innerHTML = `
    <div class="chart-stage" style="height:${H}px;">
      <svg class="chart-svg" viewBox="0 0 ${W} ${H}" width="100%" height="${H}">
        ${yTicks}
        ${bars}
        <rect class="hover-band" y="${padT}" height="${plotH}" fill="var(--bg-hover)" style="display:none;pointer-events:none;" rx="6" />
        <rect class="hit-area" x="${padL}" y="${padT}" width="${plotW}" height="${plotH}" fill="transparent" style="cursor:crosshair;" />
      </svg>
      <div class="chart-tooltip num"></div>
    </div>
  `;

  const stage = container.querySelector(".chart-stage");
  const svg = stage.querySelector("svg");
  const hit = stage.querySelector(".hit-area");
  const band = stage.querySelector(".hover-band");
  const tip = stage.querySelector(".chart-tooltip");

  hit.addEventListener("mousemove", (e) => {
    if (isViewportScrolling()) return;
    const rect = svg.getBoundingClientRect();
    const relX = ((e.clientX - rect.left) / rect.width) * W;
    const idx = Math.max(0, Math.min(6, Math.floor((relX - padL) / slotW)));
    const d = days[idx];
    const cx = padL + (idx + 0.5) * slotW;
    band.style.display = "block";
    band.setAttribute("x", (padL + idx * slotW + 2).toFixed(1));
    band.setAttribute("width", Math.max(8, slotW - 4).toFixed(1));

    tip.innerHTML = `
      <div><strong>${d.label}</strong> · ${d.sessions} 次训练</div>
      <div class="chart-tooltip-sub">累计 ${fmtNum(d.minutes)} 分钟 · 消耗 ${fmtNum(d.kcal)} kcal</div>
    `;
    tip.style.left = `${Math.max(16, Math.min(84, (cx / W) * 100))}%`;
    tip.style.top = `${Math.max(42, d.minutes ? yOf(d.minutes) : H - padB - 16)}px`;
    tip.classList.add("visible");
  });

  hit.addEventListener("mouseleave", () => {
    band.style.display = "none";
    tip.classList.remove("visible");
  });
}

/**
 * 9. 多维健康精密刻度同心活力环（和谐高级 4 色光谱 + 入场丝滑展开 + 防抖柔滑联动）
 */
export const VITALITY_RING_STYLES_BY_KEY = {
  activity: { key: "activity", from: "#059669", to: "#34D399", solid: "#10B981", icon: "flame" },
  nutrition: { key: "nutrition", from: "#0284C7", to: "#38BDF8", solid: "#0EA5E9", icon: "utensils" },
  balance: { key: "balance", from: "#D97706", to: "#FBBF24", solid: "#F59E0B", icon: "zap" },
  weight_trend: { key: "weight_trend", from: "#4F46E5", to: "#818CF8", solid: "#6366F1", icon: "trendingDown" },
  diversity: { key: "diversity", from: "#0D9488", to: "#2DD4BF", solid: "#14B8A6", icon: "layers" },
};

export const VITALITY_RING_STYLES = [
  VITALITY_RING_STYLES_BY_KEY.activity,
  VITALITY_RING_STYLES_BY_KEY.nutrition,
  VITALITY_RING_STYLES_BY_KEY.balance,
  VITALITY_RING_STYLES_BY_KEY.weight_trend,
  VITALITY_RING_STYLES_BY_KEY.diversity,
];

export function getVitalityStyle(dim, idx = 0) {
  return (
    VITALITY_RING_STYLES_BY_KEY[dim?.key] ||
    VITALITY_RING_STYLES[idx % VITALITY_RING_STYLES.length]
  );
}

export function renderConcentricActivityRings(
  container,
  dimensions,
  totalScore,
  grade,
  options = {}
) {
  const { onHover = null } = options;
  const dims = (dimensions || []).slice(0, 5);
  if (!dims.length) {
    renderEmptyChart(container, "暂无多维健康评估", "录入基础档案与记录后自动生成多维活力环。");
    return { highlight: () => {} };
  }

  const size = 286;
  const cx = size / 2;
  const cy = size / 2;
  const isFour = dims.length <= 4;
  const radii = isFour ? [124, 100, 76, 52] : [128, 108, 88, 68, 48];
  const tickCounts = isFour ? [72, 60, 48, 36] : [80, 68, 56, 44, 34];
  const strokeW = isFour ? 15.5 : 13;

  const defs = dims
    .map((d, idx) => {
      const style = getVitalityStyle(d, idx);
      const gid = uid(`ringg_${idx}`);
      d._gid = gid;
      d._style = style;
      return `
        <linearGradient id="${gid}" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stop-color="${style.from}" />
          <stop offset="100%" stop-color="${style.to}" />
        </linearGradient>
      `;
    })
    .join("");

  const animateRings = !window.qt?.webChannelTransport;
  const arcTargets = [];
  const ringsMarkup = dims
    .map((d, idx) => {
      const r = radii[idx] || 44;
      const ticks = tickCounts[idx] || 36;
      const innerR = r - strokeW * 0.44;
      const outerR = r + strokeW * 0.44;
      const lines = [];
      for (let t = 0; t < ticks; t++) {
        const angle = (t / ticks) * Math.PI * 2 - Math.PI / 2;
        const cos = Math.cos(angle);
        const sin = Math.sin(angle);
        lines.push(
          `<line x1="${(cx + innerR * cos).toFixed(1)}" y1="${(cy + innerR * sin).toFixed(1)}" x2="${(cx + outerR * cos).toFixed(1)}" y2="${(cy + outerR * sin).toFixed(1)}" stroke="${d._style.solid}" stroke-width="1.35" stroke-linecap="round" opacity="0.18" />`
        );
      }

      const C = 2 * Math.PI * r;
      const rawScore = Math.max(0, Math.min(100, Number(d.score || 0)));
      const frac = rawScore <= 0 ? 0 : rawScore >= 100 ? 0.996 : Math.max(0.04, rawScore / 100);
      const targetOffset = C * (1 - frac);
      arcTargets.push({ idx, targetOffset, hasArc: rawScore > 0 });

      return `
        <g class="vitality-ring-group" data-ring-idx="${idx}" style="cursor:pointer;">
          <circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="${d._style.solid}" stroke-width="${strokeW}" opacity="0.065" />
          <g class="vitality-ticks">${lines.join("")}</g>
          ${
            rawScore > 0
              ? `<circle class="vitality-arc" data-arc-idx="${idx}" cx="${cx}" cy="${cy}" r="${r}"
                  fill="none" stroke="url(#${d._gid})" stroke-width="${strokeW}"
                  stroke-linecap="round"
                  stroke-dasharray="${C.toFixed(2)}"
                  stroke-dashoffset="${(animateRings ? C : targetOffset).toFixed(2)}"
                  transform="rotate(-90 ${cx} ${cy})" />`
              : ""
          }
          <circle cx="${cx}" cy="${(cy - r).toFixed(1)}" r="2.8" fill="${rawScore > 0 ? "#FFFFFF" : d._style.solid}" opacity="${rawScore > 0 ? "0.94" : "0.35"}" style="pointer-events:none;" />
          <circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="transparent" stroke-width="${strokeW + 6}" />
        </g>
      `;
    })
    .join("");

  container.innerHTML = `
    <div style="position:relative;width:${size}px;height:${size}px;display:grid;place-items:center;">
      <svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}" style="overflow:visible;">
        <defs>${defs}</defs>
        ${ringsMarkup}
      </svg>
      <div class="vitality-ring-center" style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;pointer-events:none;text-align:center;">
        <span class="vitality-center-val num" style="font-size:32px;font-weight:800;letter-spacing:-0.04em;line-height:1;color:var(--text-1);">${totalScore}</span>
        <span class="vitality-center-lbl" style="font-size:11.5px;font-weight:600;color:var(--accent);margin-top:4px;">${escapeHtml(grade || "")}</span>
      </div>
    </div>
  `;

  // 桌面端直接绘制最终进度，避免首屏强制布局和逐帧重绘。
  if (animateRings) {
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        arcTargets.forEach(({ idx, targetOffset, hasArc }) => {
          if (!hasArc) return;
          const arc = container.querySelector(`[data-arc-idx="${idx}"]`);
          if (!arc) return;
          arc.style.transitionDelay = `${idx * 65}ms`;
          arc.style.strokeDashoffset = targetOffset.toFixed(2);
        });
      });
    });
  }

  const groups = container.querySelectorAll(".vitality-ring-group");
  const centerVal = container.querySelector(".vitality-center-val");
  const centerLbl = container.querySelector(".vitality-center-lbl");
  let activeIdx = -1;
  let leaveTimer = null;

  function applyHighlight(idx) {
    if (idx === activeIdx) return;
    activeIdx = idx;
    groups.forEach((g, i) => {
      g.style.opacity = idx < 0 || i === idx ? "1" : "0.45";
    });

    if (idx === -1) {
      centerVal.textContent = String(totalScore);
      centerLbl.textContent = grade || "";
      centerLbl.style.color = "var(--accent)";
    } else {
      const item = dims[idx];
      centerVal.textContent = String(item.score);
      centerLbl.textContent = item.label;
      centerLbl.style.color = item._style.solid;
    }

    if (typeof onHover === "function") {
      onHover(idx);
    }
  }

  // 滚动时鼠标可能一直留在圆环内，不能依赖 mouseleave 恢复总分。
  container.addEventListener("fitpulse:scrollstart", () => {
    clearTimeout(leaveTimer);
    leaveTimer = null;
    applyHighlight(-1);
  });

  function scheduleHighlight(idx) {
    if (isViewportScrolling()) return;
    if (leaveTimer) {
      clearTimeout(leaveTimer);
      leaveTimer = null;
    }
    if (idx === -1) {
      // 55ms 防抖：鼠标滑过卡片间隙或相邻圆环时不闪跳
      leaveTimer = setTimeout(() => applyHighlight(-1), 55);
    } else {
      applyHighlight(idx);
    }
  }

  groups.forEach((g) => {
    const highlight = () => scheduleHighlight(Number(g.dataset.ringIdx));
    g.addEventListener("mouseenter", highlight);
    g.addEventListener("mousemove", highlight);
    g.addEventListener("mouseleave", () => scheduleHighlight(-1));
  });

  return {
    highlight: (idx) => scheduleHighlight(idx),
  };
}

export function renderHealthRadar(container, dimensions, totalScore, grade) {
  return renderConcentricActivityRings(container, dimensions, totalScore, grade);
}

// ---------------------------------------------------------------------------
// 10. 健康摘要变化趋势对比微图（致敬小米运动健康：前灰后彩柱 / 折线 / 双期对比条）
// ---------------------------------------------------------------------------
export const SUMMARY_COLORS = {
  orange: { solid: "#FF6B35", from: "#FF512F", to: "#FF8A3D" },
  green: { solid: "#22C55E", from: "#16A34A", to: "#4ADE80" },
  blue: { solid: "#24B8FA", from: "#1C9CFF", to: "#38DEF7" },
  amber: { solid: "#F59E0B", from: "#D97706", to: "#FBBF24" },
  purple: { solid: "#8B5CF6", from: "#7C3AED", to: "#C084FC" },
};

function fmtSummaryMetric(val, unit) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  const n = Number(val);
  if (unit === "分/km") return fmtPace(n);
  if (unit === "kg" || unit === "次/周") return n.toFixed(1);
  if (unit === "%") return `${n.toFixed(1)}%`;
  return fmtNum(Math.round(n));
}

export function renderSummaryMiniChart(container, item) {
  const palette = SUMMARY_COLORS[item.color] || SUMMARY_COLORS.green;
  const series = item.series || [];
  const validSeries = series.filter((p) => p.value !== null && p.value !== undefined);

  // 形态 A：双期粗圆角横向对比条（或数据点太少时自动降级到此清晰视图）
  if (item.chart_type === "compare_bars" || validSeries.length < 3) {
    const rec = item.recent_value;
    const base = item.baseline_value;
    const maxVal = Math.max(Math.abs(rec || 0), Math.abs(base || 0), item.unit === "%" ? 100 : 1);
    const recW = rec !== null && rec !== undefined ? Math.max(8, (Math.abs(rec) / maxVal) * 100) : 0;
    const baseW = base !== null && base !== undefined ? Math.max(8, (Math.abs(base) / maxVal) * 100) : 0;

    container.innerHTML = `
      <div class="cmp-bars-wrap num">
        <div class="cmp-bar-row">
          <div class="cmp-bar-top">
            <span><span class="cmp-bar-num">${fmtSummaryMetric(rec, item.unit)}</span>${item.unit && item.unit !== "%" && item.unit !== "分/km" ? `<span class="cmp-bar-unit">${escapeHtml(item.unit)}</span>` : ""}</span>
            <span class="cmp-bar-tag" style="color:${palette.solid};font-weight:600;">${escapeHtml(item.recent_label || "近期")}</span>
          </div>
          <div class="cmp-bar-track">
            <div class="cmp-bar-fill" style="width:${recW.toFixed(1)}%;background:linear-gradient(90deg,${palette.from},${palette.to});"></div>
          </div>
        </div>
        ${
          base !== null && base !== undefined
            ? `
            <div class="cmp-bar-row">
              <div class="cmp-bar-top">
                <span><span class="cmp-bar-num" style="font-size:15px;color:var(--text-2);">${fmtSummaryMetric(base, item.unit)}</span>${item.unit && item.unit !== "%" && item.unit !== "分/km" ? `<span class="cmp-bar-unit">${escapeHtml(item.unit)}</span>` : ""}</span>
                <span class="cmp-bar-tag">${escapeHtml(item.baseline_label || "前期均值")}</span>
              </div>
              <div class="cmp-bar-track">
                <div class="cmp-bar-fill" style="width:${baseW.toFixed(1)}%;background:var(--chart-bar-muted);"></div>
              </div>
            </div>`
            : ""
        }
      </div>
    `;
    return;
  }

  // 形态 B：前灰后彩微折线图（用于体重走势、跑步配速）
  const W = Math.max(300, container.clientWidth || 380);
  const H = 104;
  const padL = 8;
  const padR = 8;
  const padT = 22;
  const padB = 20;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  if (item.chart_type === "trend_line") {
    const vals = validSeries.map((p) => Number(p.value));
    const minRaw = Math.min(...vals);
    const maxRaw = Math.max(...vals);
    const span = Math.max(0.5, maxRaw - minRaw);
    const minV = minRaw - span * 0.2;
    const maxV = maxRaw + span * 0.2;
    const yOf = (v) => padT + (1 - (v - minV) / (maxV - minV)) * plotH;

    const pts = validSeries.map((p, i) => ({
      ...p,
      v: Number(p.value),
      x: validSeries.length === 1 ? padL + plotW / 2 : padL + (i / (validSeries.length - 1)) * plotW,
      y: yOf(Number(p.value)),
    }));

    const firstRecentIdx = pts.findIndex((p) => p.is_recent);
    const basePts = firstRecentIdx > 0 ? pts.slice(0, firstRecentIdx + 1) : [];
    const recPts = firstRecentIdx >= 0 ? pts.slice(firstRecentIdx) : pts;
    const lastPt = pts[pts.length - 1];

    const splitX = firstRecentIdx > 0 ? pts[firstRecentIdx].x : null;

    container.innerHTML = `
      <div class="chart-stage" style="height:${H}px;">
        <svg class="chart-svg" viewBox="0 0 ${W} ${H}" width="100%" height="${H}">
          ${splitX !== null ? `<line x1="${splitX.toFixed(1)}" y1="${padT - 4}" x2="${splitX.toFixed(1)}" y2="${H - padB}" stroke="var(--border-strong)" stroke-dasharray="3 3" stroke-width="1" />` : ""}
          ${basePts.length > 1 ? `<path d="${buildSmoothPath(basePts)}" fill="none" stroke="var(--chart-axis)" stroke-width="1.8" opacity="0.55" stroke-linecap="round" />` : ""}
          ${recPts.length > 1 ? `<path d="${buildSmoothPath(recPts)}" fill="none" stroke="${palette.solid}" stroke-width="2.6" stroke-linecap="round" />` : ""}
          <circle cx="${lastPt.x.toFixed(1)}" cy="${lastPt.y.toFixed(1)}" r="4.2" fill="${palette.solid}" stroke="var(--bg-surface)" stroke-width="2" />
          <text x="${padL}" y="13" fill="var(--text-3)" font-size="11" class="num">${escapeHtml(item.baseline_label || "前期")} ${fmtSummaryMetric(item.baseline_value, item.unit)}</text>
          <text x="${W - padR}" y="13" text-anchor="end" fill="${palette.solid}" font-size="11.5" font-weight="700" class="num">${escapeHtml(item.recent_label || "近期")} ${fmtSummaryMetric(item.recent_value, item.unit)}</text>
          <text x="${padL}" y="${H - 4}" fill="var(--chart-axis)" font-size="10.5" class="num">${shortDay(pts[0].day)}</text>
          <text x="${W - padR}" y="${H - 4}" text-anchor="end" fill="var(--chart-axis)" font-size="10.5" class="num">${shortDay(lastPt.day)}</text>
        </svg>
      </div>
    `;
    return;
  }

  // 形态 C：前灰后彩趋势柱状微图（复刻图 4：前 N 天灰柱均值 vs 近 7 天彩色高亮柱均值）
  const n = series.length;
  const maxVal = Math.max(...validSeries.map((p) => Number(p.value)), item.baseline_value || 0, item.recent_value || 0, 10);
  const maxV = maxVal * 1.15;
  const yOf = (v) => padT + (1 - v / maxV) * plotH;
  const slotW = plotW / Math.max(1, n);
  const barW = Math.max(3, Math.min(13, slotW * 0.62));
  const firstRecentIdx = series.findIndex((p) => p.is_recent);
  const splitX = firstRecentIdx > 0 ? padL + firstRecentIdx * slotW : null;

  const bars = series
    .map((p, i) => {
      const cx = padL + (i + 0.5) * slotW;
      const x = cx - barW / 2;
      if (p.value === null || p.value === undefined) {
        return `<circle cx="${cx.toFixed(1)}" cy="${(H - padB - 2).toFixed(1)}" r="1.2" fill="var(--chart-bar-muted)" opacity="0.6" />`;
      }
      const v = Number(p.value);
      const h = v > 0 ? Math.max(3, H - padB - yOf(v)) : 2;
      const y = H - padB - h;
      const fill = p.is_recent ? palette.solid : "var(--chart-bar-muted)";
      return `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" rx="2.5" fill="${fill}" opacity="${p.is_recent ? "0.95" : "0.7"}" />`;
    })
    .join("");

  const baseLine =
    item.baseline_value !== null && item.baseline_value !== undefined && splitX !== null
      ? `<line x1="${padL}" y1="${yOf(item.baseline_value).toFixed(1)}" x2="${(splitX - 3).toFixed(1)}" y2="${yOf(item.baseline_value).toFixed(1)}" stroke="var(--text-3)" stroke-width="1.3" stroke-dasharray="3 3" opacity="0.85" />`
      : "";
  const recLine =
    item.recent_value !== null && item.recent_value !== undefined
      ? `<line x1="${(splitX ?? padL).toFixed(1)}" y1="${yOf(item.recent_value).toFixed(1)}" x2="${(W - padR).toFixed(1)}" y2="${yOf(item.recent_value).toFixed(1)}" stroke="${palette.solid}" stroke-width="1.6" stroke-dasharray="3 3" />`
      : "";

  container.innerHTML = `
    <div class="chart-stage" style="height:${H}px;">
      <svg class="chart-svg" viewBox="0 0 ${W} ${H}" width="100%" height="${H}">
        ${splitX !== null ? `<line x1="${splitX.toFixed(1)}" y1="${padT - 2}" x2="${splitX.toFixed(1)}" y2="${H - padB}" stroke="var(--border-strong)" stroke-dasharray="2 2" stroke-width="1" />` : ""}
        ${bars}
        ${baseLine}
        ${recLine}
        <text x="${padL}" y="13" fill="var(--text-3)" font-size="11" class="num">${escapeHtml(item.baseline_label || "前期")} ${fmtSummaryMetric(item.baseline_value, item.unit)} ${escapeHtml(item.unit || "")}</text>
        <text x="${W - padR}" y="13" text-anchor="end" fill="${palette.solid}" font-size="11.5" font-weight="700" class="num">${escapeHtml(item.recent_label || "近期")} ${fmtSummaryMetric(item.recent_value, item.unit)} ${escapeHtml(item.unit || "")}</text>
        <text x="${padL}" y="${H - 4}" fill="var(--chart-axis)" font-size="10.5" class="num">${shortDay(series[0]?.day)}</text>
        <text x="${W - padR}" y="${H - 4}" text-anchor="end" fill="var(--chart-axis)" font-size="10.5" class="num">${shortDay(series[series.length - 1]?.day)}</text>
      </svg>
    </div>
  `;
}

// ---------------------------------------------------------------------------
// 11. 图形化深度统计图（全面取代传统枯燥数据表格）
// ---------------------------------------------------------------------------

/** 11.1 各运动项目多维效率可视化对比图（支持切换消耗/燃脂效率/里程/次数） */
export function renderKindEfficiencyChart(container, kindStats, metric = "kcal") {
  const rows = (kindStats || []).filter((r) => r.sessions > 0);
  if (!rows.length) {
    renderEmptyChart(container, "此区间暂无运动项目数据", "记录运动后将自动生成各项目多维效率对比图。");
    return;
  }

  const metricConfig = {
    kcal: { get: (r) => r.kcal, fmt: (r) => `${fmtNum(r.kcal)} kcal`, sub: (r) => `${r.sessions}次 · 次均 ${r.avg_kcal.toFixed(0)} kcal · ${r.kcal_per_min.toFixed(1)} kcal/分` },
    kcal_per_min: { get: (r) => r.kcal_per_min, fmt: (r) => `${r.kcal_per_min.toFixed(1)} kcal/分`, sub: (r) => `共 ${r.minutes} 分钟 · 消耗 ${fmtNum(r.kcal)} kcal` },
    km: { get: (r) => r.km, fmt: (r) => (r.km > 0 ? `${r.km.toFixed(1)} km` : "无里程"), sub: (r) => `${r.sessions}次 · 时长 ${r.minutes} 分钟 · 消耗 ${fmtNum(r.kcal)} kcal` },
    sessions: { get: (r) => r.sessions, fmt: (r) => `${r.sessions} 次`, sub: (r) => `占比 ${r.minute_pct.toFixed(1)}% · 累计 ${r.minutes} 分钟` },
  };
  const cfg = metricConfig[metric] || metricConfig.kcal;
  const sorted = [...rows].sort((a, b) => cfg.get(b) - cfg.get(a));
  const maxVal = Math.max(...sorted.map((r) => cfg.get(r)), 1);
  const colors = ["#FF6B35", "#22C55E", "#24B8FA", "#F59E0B", "#8B5CF6"];

  container.innerHTML = `
    <div class="rank-list">
      ${sorted
        .map((r, idx) => {
          const val = cfg.get(r);
          const pct = val > 0 ? Math.max(5, (val / maxVal) * 100) : 0;
          const color = colors[idx % colors.length];
          return `
            <div class="rank-row">
              <div class="rank-meta">
                <div class="rank-left">
                  <span class="rank-num ${idx === 0 ? "top" : ""}">${idx + 1}</span>
                  <span class="rank-name">${escapeHtml(r.label)}</span>
                  <span class="subtle num" style="font-size:11.5px;">${escapeHtml(cfg.sub(r))}</span>
                </div>
                <strong class="num" style="color:var(--text-1);">${escapeHtml(cfg.fmt(r))}</strong>
              </div>
              <div class="rank-track">
                <div class="rank-fill" style="width:${pct.toFixed(1)}%;background:${color};"></div>
              </div>
            </div>
          `;
        })
        .join("")}
    </div>
  `;
}

/** 11.2 按周训练负荷与体重双轴组合图（底部柱子展示负荷 + 上方平滑线叠加周均体重） */
export function renderWeeklyComboChart(container, weeklyStats, metric = "minutes", options = {}) {
  const { height = 224 } = options;
  const weeks = weeklyStats || [];
  if (!weeks.length) {
    renderEmptyChart(container, "暂无按周趋势统计", "选择有效统计周期后将绘制每周汇总对比图。");
    return;
  }

  const metricMeta = {
    minutes: { label: "运动时长", unit: "分", get: (w) => w.minutes, color: "var(--accent)" },
    burn_kcal: { label: "运动消耗", unit: "kcal", get: (w) => w.burn_kcal, color: "#FF6B35" },
    avg_intake_kcal: { label: "日均饮食", unit: "kcal", get: (w) => w.avg_intake_kcal || 0, color: "var(--chart-pace)" },
  };
  const cfg = metricMeta[metric] || metricMeta.minutes;

  const W = Math.max(420, container.clientWidth || 680);
  const H = height;
  const padL = 46;
  const padR = 46;
  const padT = 26;
  const padB = 30;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const barVals = weeks.map((w) => cfg.get(w));
  const maxBar = Math.max(...barVals, 10) * 1.22;
  const yBar = (v) => padT + (1 - v / maxBar) * plotH;

  const weightPtsRaw = weeks
    .map((w, i) => ({ idx: i, w, kg: w.avg_weight }))
    .filter((p) => p.kg !== null && p.kg !== undefined);

  let yWt = () => padT + plotH / 2;
  let wMin = 0;
  let wMax = 100;
  if (weightPtsRaw.length) {
    const kgs = weightPtsRaw.map((p) => Number(p.kg));
    const span = Math.max(1.2, Math.max(...kgs) - Math.min(...kgs));
    wMin = Math.min(...kgs) - span * 0.25;
    wMax = Math.max(...kgs) + span * 0.25;
    yWt = (v) => padT + (1 - (v - wMin) / (wMax - wMin)) * plotH;
  }

  const n = weeks.length;
  const slotW = plotW / n;
  const barW = Math.max(14, Math.min(44, slotW * 0.44));

  const yTicks = [0, 0.5, 1]
    .map((r) => {
      const y = padT + r * plotH;
      const lv = Math.round(maxBar * (1 - r));
      const rv = weightPtsRaw.length ? (wMax - r * (wMax - wMin)).toFixed(1) : "";
      return `
        <line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="var(--chart-grid)" stroke-width="1" />
        <text x="${padL - 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" fill="var(--chart-axis)" font-size="11" class="num">${lv}</text>
        ${rv ? `<text x="${W - padR + 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="start" fill="#8B5CF6" font-size="11" class="num">${rv}</text>` : ""}
      `;
    })
    .join("");

  const bars = weeks
    .map((w, i) => {
      const cx = padL + (i + 0.5) * slotW;
      const x = cx - barW / 2;
      const v = cfg.get(w);
      const h = v > 0 ? Math.max(4, H - padB - yBar(v)) : 3;
      const y = H - padB - h;
      return `
        <rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}"
          rx="5" fill="${cfg.color}" opacity="${v > 0 ? "0.84" : "0.22"}" />
        ${v > 0 ? `<text x="${cx.toFixed(1)}" y="${(y - 5).toFixed(1)}" text-anchor="middle" fill="var(--text-2)" font-size="10.5" font-weight="600" class="num">${fmtNum(v)}</text>` : ""}
        <text x="${cx.toFixed(1)}" y="${H - 8}" text-anchor="middle" fill="var(--chart-axis)" font-size="10.5" class="num">${escapeHtml(w.week_label)}</text>
      `;
    })
    .join("");

  const linePts = weightPtsRaw.map((p) => ({
    x: padL + (p.idx + 0.5) * slotW,
    y: yWt(Number(p.kg)),
    kg: Number(p.kg),
  }));
  const weightLine =
    linePts.length > 1
      ? `<path d="${buildSmoothPath(linePts)}" fill="none" stroke="#8B5CF6" stroke-width="2.4" stroke-linecap="round" />`
      : "";
  const weightDots = linePts
    .map(
      (p) =>
        `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4" fill="#8B5CF6" stroke="var(--bg-surface)" stroke-width="2" />`
    )
    .join("");

  container.innerHTML = `
    <div style="display:flex;flex-direction:column;gap:8px;">
      <div class="chart-stage" style="height:${H}px;">
        <svg class="chart-svg" viewBox="0 0 ${W} ${H}" width="100%" height="${H}">
          ${yTicks}
          ${bars}
          ${weightLine}
          ${weightDots}
          <rect class="hover-band" y="${padT}" height="${plotH}" fill="var(--bg-hover)" style="display:none;pointer-events:none;" rx="6" />
          <rect class="hit-area" x="${padL}" y="${padT}" width="${plotW}" height="${plotH}" fill="transparent" style="cursor:crosshair;" />
        </svg>
        <div class="chart-tooltip num"></div>
      </div>
      <div style="display:flex;align-items:center;justify-content:flex-end;gap:14px;font-size:11.5px;color:var(--text-3);">
        <span style="display:inline-flex;align-items:center;gap:5px;"><span style="width:9px;height:9px;border-radius:2.5px;background:${cfg.color};display:inline-block;"></span>${cfg.label}（${cfg.unit}）</span>
        ${weightPtsRaw.length ? `<span style="display:inline-flex;align-items:center;gap:5px;"><span style="width:9px;height:9px;border-radius:999px;background:#8B5CF6;display:inline-block;"></span>周均体重（kg）</span>` : ""}
      </div>
    </div>
  `;

  const stage = container.querySelector(".chart-stage");
  const svg = stage.querySelector("svg");
  const hit = stage.querySelector(".hit-area");
  const band = stage.querySelector(".hover-band");
  const tip = stage.querySelector(".chart-tooltip");

  hit.addEventListener("mousemove", (e) => {
    if (isViewportScrolling()) return;
    const rect = svg.getBoundingClientRect();
    const relX = ((e.clientX - rect.left) / rect.width) * W;
    const idx = Math.max(0, Math.min(n - 1, Math.floor((relX - padL) / slotW)));
    const w = weeks[idx];
    const cx = padL + (idx + 0.5) * slotW;
    band.style.display = "block";
    band.setAttribute("x", (padL + idx * slotW + 2).toFixed(1));
    band.setAttribute("width", Math.max(8, slotW - 4).toFixed(1));

    const intakeTxt = w.avg_intake_kcal !== null ? `${fmtNum(w.avg_intake_kcal)} kcal/天` : "未记饮食";
    const wtTxt = w.avg_weight !== null ? `${w.avg_weight.toFixed(1)} kg${w.weight_delta !== null ? ` (${w.weight_delta > 0 ? "+" : ""}${w.weight_delta.toFixed(1)})` : ""}` : "无称重";
    tip.innerHTML = `
      <div><strong>${w.week_label}</strong> · 活跃 ${w.active_days}/${w.days} 天</div>
      <div class="chart-tooltip-sub">运动 ${w.sessions} 次 · ${fmtNum(w.minutes)} 分 · 消耗 ${fmtNum(w.burn_kcal)} kcal</div>
      <div class="chart-tooltip-sub">饮食 ${intakeTxt} · 体重 ${wtTxt}</div>
    `;
    tip.style.left = `${Math.max(18, Math.min(82, (cx / W) * 100))}%`;
    tip.style.top = `${Math.max(46, yBar(cfg.get(w)))}px`;
    tip.classList.add("visible");
  });

  hit.addEventListener("mouseleave", () => {
    band.style.display = "none";
    tip.classList.remove("visible");
  });
}

/** 11.3 四餐热量结构 100% 堆叠比例带与日均对比可视化 */
export function renderMealStructureBars(container, slotStats) {
  const rows = slotStats || [];
  const totalKcal = rows.reduce((acc, r) => acc + (r.total_kcal || 0), 0);
  if (!rows.length || totalKcal <= 0) {
    renderEmptyChart(container, "暂无四餐热量结构", "记录饮食后将自动呈现各餐热量比例与日均对比。");
    return;
  }
  const colors = ["var(--chart-slot-1)", "var(--chart-slot-2)", "var(--chart-slot-3)", "var(--chart-slot-4)"];
  const maxDay = Math.max(...rows.map((r) => r.avg_per_recorded_day || 0), 1);

  container.innerHTML = `
    <div class="stacked-bar-track">
      ${rows
        .filter((r) => r.pct > 0)
        .map((r, idx) => {
          const ci = rows.indexOf(r);
          return `<div class="stacked-bar-seg" style="width:${r.pct.toFixed(1)}%;background:${colors[ci % colors.length]};" title="${escapeHtml(r.label)} ${r.pct.toFixed(1)}% · 总计 ${fmtNum(r.total_kcal)} kcal"></div>`;
        })
        .join("")}
    </div>
    <div class="rank-list">
      ${rows
        .map((r, idx) => {
          const w = r.avg_per_recorded_day > 0 ? Math.max(5, (r.avg_per_recorded_day / maxDay) * 100) : 0;
          return `
            <div class="rank-row">
              <div class="rank-meta">
                <div class="rank-left">
                  <span style="width:9px;height:9px;border-radius:3px;background:${colors[idx % colors.length]};display:inline-block;"></span>
                  <span class="rank-name">${escapeHtml(r.label)}</span>
                  <span class="subtle num" style="font-size:11.5px;">${fmtNum(r.count)} 项 · 总计 ${fmtNum(r.total_kcal)} kcal</span>
                </div>
                <span class="num"><strong>${fmtNum(r.avg_per_recorded_day)}</strong> <span class="subtle" style="font-size:11.5px;">kcal/天 · ${r.pct.toFixed(1)}%</span></span>
              </div>
              <div class="rank-track">
                <div class="rank-fill" style="width:${w.toFixed(1)}%;background:${colors[idx % colors.length]};"></div>
              </div>
            </div>
          `;
        })
        .join("")}
    </div>
  `;
}

/** 11.4 高频食物 TOP 8 可视化排行条形图 */
export function renderTopFoodsChart(container, topFoods, mode = "count") {
  const rows = topFoods || [];
  if (!rows.length) {
    renderEmptyChart(container, "此区间暂无高频食物统计", "记录日常饮食后自动生成食物热量与频次排行。");
    return;
  }
  const sorted = [...rows].sort((a, b) =>
    mode === "kcal" ? b.total_kcal - a.total_kcal : b.count - a.count || b.total_kcal - a.total_kcal
  );
  const maxVal = Math.max(...sorted.map((f) => (mode === "kcal" ? f.total_kcal : f.count)), 1);

  container.innerHTML = `
    <div class="rank-list">
      ${sorted
        .map((f, idx) => {
          const val = mode === "kcal" ? f.total_kcal : f.count;
          const pct = Math.max(8, (val / maxVal) * 100);
          return `
            <div class="rank-row">
              <div class="rank-meta">
                <div class="rank-left">
                  <span class="rank-num ${idx < 3 ? "top" : ""}">${idx + 1}</span>
                  <span class="rank-name">${escapeHtml(f.food)}</span>
                  <span class="pill pill-muted" style="font-size:10.5px;padding:1px 6px;">${escapeHtml(f.primary_slot_label)}</span>
                </div>
                <span class="num">
                  <strong>${mode === "kcal" ? `${fmtNum(f.total_kcal)} kcal` : `${fmtNum(f.count)} 次`}</strong>
                  <span class="subtle" style="font-size:11.5px;"> · 均 ${fmtNum(f.avg_kcal)} kcal</span>
                </span>
              </div>
              <div class="rank-track">
                <div class="rank-fill" style="width:${pct.toFixed(1)}%;background:${idx < 3 ? "var(--accent)" : "var(--chart-pace)"};opacity:${idx < 3 ? "0.92" : "0.75"};"></div>
              </div>
            </div>
          `;
        })
        .join("")}
    </div>
  `;
}
