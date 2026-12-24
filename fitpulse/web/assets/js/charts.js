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

  hit.addEventListener("mousemove", (e) => updateHover(e.clientX));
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
 * 9. 五维健康综合评分交互式 SVG 雷达图
 */
export function renderHealthRadar(container, dimensions, totalScore, grade) {
  const dims = dimensions || [];
  if (dims.length !== 5) {
    renderEmptyChart(container, "暂无健康评估", "录入基础档案与记录后自动生成五维评估。");
    return;
  }

  const size = 180;
  const cx = size / 2;
  const cy = size / 2 + 4;
  const maxR = 60;
  const angles = dims.map((_, i) => -Math.PI / 2 + (i * 2 * Math.PI) / 5);

  const ptAt = (r, idx) => ({
    x: cx + r * Math.cos(angles[idx]),
    y: cy + r * Math.sin(angles[idx]),
  });

  const rings = [0.25, 0.5, 0.75, 1]
    .map((ratio) => {
      const pts = dims.map((_, i) => ptAt(maxR * ratio, i));
      return `<polygon points="${pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ")}" fill="none" stroke="var(--chart-grid)" stroke-width="1" />`;
    })
    .join("");

  const spokes = dims
    .map((_, i) => {
      const end = ptAt(maxR, i);
      return `<line x1="${cx}" y1="${cy}" x2="${end.x.toFixed(1)}" y2="${end.y.toFixed(1)}" stroke="var(--chart-grid)" stroke-width="1" />`;
    })
    .join("");

  const dataPts = dims.map((d, i) => ptAt((Math.max(6, Number(d.score || 0)) / 100) * maxR, i));
  const poly = dataPts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");

  const labels = dims
    .map((d, i) => {
      const lp = ptAt(maxR + 18, i);
      return `<text x="${lp.x.toFixed(1)}" y="${(lp.y + 3.5).toFixed(1)}" text-anchor="middle" fill="var(--text-2)" font-size="10.5" font-weight="500">${escapeHtml(d.label)}</text>`;
    })
    .join("");

  const dots = dataPts
    .map(
      (p, i) =>
        `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="3.4" fill="var(--accent)" stroke="var(--bg-surface)" stroke-width="1.5">
          <title>${escapeHtml(dims[i].label)}：${dims[i].score} 分（${escapeHtml(dims[i].detail)}）</title>
        </circle>`
    )
    .join("");

  container.innerHTML = `
    <div style="display:flex;flex-direction:column;align-items:center;gap:4px;">
      <svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}" style="overflow:visible;">
        ${rings}
        ${spokes}
        <polygon points="${poly}" fill="var(--accent-soft-2)" stroke="var(--accent)" stroke-width="2" stroke-linejoin="round" />
        ${dots}
        ${labels}
        <text x="${cx}" y="${cy + 3}" text-anchor="middle" fill="var(--text-1)" font-size="18" font-weight="750" class="num">${totalScore}</text>
        <text x="${cx}" y="${cy + 16}" text-anchor="middle" fill="var(--accent)" font-size="10" font-weight="600">${escapeHtml(grade || "")}</text>
      </svg>
    </div>
  `;
}
