/**
 * FitPulse 定制交互式 SVG 矢量图表库
 * 特点：
 * - 100% 跟随 CSS 主题变量（暖石白昼 / 深空暗黑瞬间联动）
 * - 抗锯齿平滑贝塞尔曲线 + 磁吸十字准线 + 动态跟随悬浮卡片
 * - 零外部图表库依赖，加载极快，清晰区分 0 kcal 与未记录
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
 * 1. 体重平滑趋势折线图（含目标虚线 + 渐变面积 + 磁吸十字准线）
 */
export function renderWeightChart(container, series, options = {}) {
  const {
    targetKg = null,
    height = 200,
    emptyTitle = "暂无体重趋势数据",
    emptyDesc = "记录至少 1 次体重后，这里会自动绘制平滑变化曲线。",
  } = options;

  if (!series || series.length === 0) {
    renderEmptyChart(container, emptyTitle, emptyDesc);
    return;
  }

  const W = Math.max(360, container.clientWidth || 520);
  const H = height;
  const padL = 44;
  const padR = 16;
  const padT = 20;
  const padB = 28;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const values = series.map((d) => Number(d.kg));
  if (targetKg !== null && targetKg !== undefined) values.push(Number(targetKg));
  const rawMin = Math.min(...values);
  const rawMax = Math.max(...values);
  const span = Math.max(1.2, rawMax - rawMin);
  const minV = rawMin - span * 0.16;
  const maxV = rawMax + span * 0.16;

  const yOf = (val) => padT + (1 - (val - minV) / (maxV - minV)) * plotH;
  const pts = series.map((item, i) => ({
    ...item,
    kg: Number(item.kg),
    x:
      series.length === 1
        ? padL + plotW / 2
        : padL + (i / (series.length - 1)) * plotW,
    y: yOf(Number(item.kg)),
  }));

  const gradId = uid("wgrad");
  const pathD = buildSmoothPath(pts);
  const areaD =
    pts.length > 1
      ? `${pathD} L ${pts[pts.length - 1].x.toFixed(2)} ${(H - padB).toFixed(2)} L ${pts[0].x.toFixed(2)} ${(H - padB).toFixed(2)} Z`
      : "";

  // Y 轴 3 条柔和水平参考线
  const yTicks = [0, 0.5, 1].map((r) => {
    const val = maxV - r * (maxV - minV);
    const y = padT + r * plotH;
    return `
      <line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}"
        stroke="var(--chart-grid)" stroke-width="1" />
      <text x="${padL - 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="end"
        fill="var(--chart-axis)" font-size="11" class="num">${val.toFixed(1)}</text>
    `;
  }).join("");

  // X 轴首尾与中点标签
  const labelIndices =
    pts.length <= 5
      ? pts.map((_, i) => i)
      : [0, Math.floor((pts.length - 1) / 2), pts.length - 1];
  const xLabels = labelIndices.map((idx) => {
    const p = pts[idx];
    const anchor = idx === 0 ? "start" : idx === pts.length - 1 ? "end" : "middle";
    return `<text x="${p.x.toFixed(1)}" y="${H - 7}" text-anchor="${anchor}"
      fill="var(--chart-axis)" font-size="11" class="num">${shortDay(p.day)}</text>`;
  }).join("");

  // 目标参考线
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

    let deltaText = "";
    if (targetKg !== null && targetKg !== undefined) {
      const diff = best.kg - Number(targetKg);
      deltaText = `<div class="chart-tooltip-sub">距目标 ${diff > 0 ? "+" : ""}${diff.toFixed(1)} kg</div>`;
    }
    tip.innerHTML = `<div>${best.day} · <strong>${best.kg.toFixed(1)} kg</strong></div>${deltaText}`;
    const pctX = Math.max(14, Math.min(86, (best.x / W) * 100));
    tip.style.left = `${pctX}%`;
    tip.style.top = `${Math.max(36, best.y)}px`;
    tip.classList.add("visible");
  }

  hit.addEventListener("mousemove", (e) => updateHover(e.clientX));
  hit.addEventListener("mouseleave", () => {
    hoverLayer.style.display = "none";
    tip.classList.remove("visible");
  });
}

/**
 * 2. 活跃天数打卡矩阵（Oura / GitHub 风微热力格）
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
        <span>${start} 至 ${end}</span>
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
 * 4. 跑步配速变化趋势图（含优雅空状态）
 */
export function renderPaceChart(container, paceByDay, options = {}) {
  const { height = 190 } = options;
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

  const yTicks = [0, 0.5, 1].map((r) => {
    const val = maxV - r * (maxV - minV);
    const y = padT + r * plotH;
    return `
      <line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}"
        stroke="var(--chart-grid)" stroke-width="1" />
      <text x="${padL - 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="end"
        fill="var(--chart-axis)" font-size="11" class="num">${val.toFixed(1)}'</text>
    `;
  }).join("");

  const labelIndices =
    pts.length <= 5 ? pts.map((_, i) => i) : [0, Math.floor((pts.length - 1) / 2), pts.length - 1];
  const xLabels = labelIndices.map((idx) => {
    const p = pts[idx];
    const anchor = idx === 0 ? "start" : idx === pts.length - 1 ? "end" : "middle";
    return `<text x="${p.x.toFixed(1)}" y="${H - 7}" text-anchor="${anchor}"
      fill="var(--chart-axis)" font-size="11" class="num">${shortDay(p.day)}</text>`;
  }).join("");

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
 * 5. 每日饮食摄入柱状图（精确区分 0 kcal 与未记录 null，叠加目标虚线）
 */
export function renderIntakeBars(container, intakeByDay, dailyKcalGoal = null, options = {}) {
  const { height = 200 } = options;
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
  const barW = Math.max(4, Math.min(24, slotW * 0.64));

  const yTicks = [0, 0.5, 1].map((r) => {
    const val = Math.round(maxV * (1 - r));
    const y = padT + r * plotH;
    return `
      <line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}"
        stroke="var(--chart-grid)" stroke-width="1" />
      <text x="${padL - 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="end"
        fill="var(--chart-axis)" font-size="11" class="num">${val}</text>
    `;
  }).join("");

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
        // 未记录日：极浅短刻度点，绝不误画为 0 柱
        return `<circle cx="${cx.toFixed(1)}" cy="${(H - padB - 2).toFixed(1)}" r="1.6" fill="var(--chart-bar-muted)" opacity="0.7" />`;
      }
      if (item.kcal === 0) {
        // 真实 0 kcal 记录日（如仅饮水/黑咖啡）：画一条清晰底色高亮基线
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
      line2 = "已记录（零热量饮品/轻断食）";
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
 * 6. 四餐热量占比环形图（悬停扇区与图例双向联动）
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
