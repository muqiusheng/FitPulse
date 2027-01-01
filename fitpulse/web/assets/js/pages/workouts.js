/**
 * 运动记录页（Workouts）：
 * - 时间范围滑动分段器（近 30 天 / 近 7 天 / 今天 / 全部 / 自定义）+ 运动类型筛选芯片
 * - 当前筛选口径下的 4 项实时统计摘要
 * - 快捷预设一键打卡 + 清爽无斑马线数据表 + 悬停编辑/删除 + 4 秒撤销 + 分页
 */

import {
  KIND_LABELS,
  WORKOUT_PRESETS,
  api,
  escapeHtml,
  fmtNum,
  fmtPace,
  shiftIsoDate,
} from "../api.js";
import {
  createSegmented,
  openExportModal,
  openQuickLogDrawer,
  openWorkoutTimerModal,
  showToast,
} from "../components.js";
import { icon } from "../icons.js";

const state = {
  range: "30d",
  start: "",
  end: "",
  kind: "",
  page: 1,
  size: 12,
};

function resolveBounds(today) {
  if (state.range === "today") return { start: today, end: today };
  if (state.range === "7d") return { start: shiftIsoDate(today, -6), end: today };
  if (state.range === "30d") return { start: shiftIsoDate(today, -29), end: today };
  if (state.range === "all") return { start: "", end: "" };
  return { start: state.start, end: state.end };
}

export async function renderWorkoutsPage(root, app) {
  const bounds = resolveBounds(app.today);
  const data = await api.listWorkouts({
    start: bounds.start,
    end: bounds.end,
    kind: state.kind,
    page: state.page,
    size: state.size,
  });

  const totalPages = Math.max(1, Math.ceil(data.total / state.size));
  if (state.page > totalPages) {
    state.page = totalPages;
    return renderWorkoutsPage(root, app);
  }

  const sum = data.summary || { count: 0, total_minutes: 0, total_kcal: 0, total_km: 0 };

  root.innerHTML = `
    <div class="page-enter" style="display:flex;flex-direction:column;gap:18px;">
      <header class="page-header">
        <div>
          <h1 class="page-title">运动记录</h1>
        </div>
        <div class="header-actions">
          <button type="button" class="btn" id="btnWorkoutTimer">${icon("timer", 15)} 训练计时</button>
          <button type="button" class="btn" id="btnWorkoutExport">${icon("download", 15)} 导出</button>
          <button type="button" class="btn btn-primary" id="btnAddWorkout">${icon("plus", 15)} 记一笔运动</button>
        </div>
      </header>

      <section class="grid-4">
        <div class="card kpi-card">
          <span class="kpi-label">筛选记录数</span>
          <div class="kpi-value-row num"><span class="kpi-num">${fmtNum(sum.count)}</span><span class="kpi-unit">次</span></div>
        </div>
        <div class="card kpi-card">
          <span class="kpi-label">累计时长</span>
          <div class="kpi-value-row num"><span class="kpi-num">${fmtNum(sum.total_minutes)}</span><span class="kpi-unit">分钟</span></div>
        </div>
        <div class="card kpi-card">
          <span class="kpi-label">累计消耗</span>
          <div class="kpi-value-row num"><span class="kpi-num">${fmtNum(sum.total_kcal)}</span><span class="kpi-unit">kcal</span></div>
        </div>
        <div class="card kpi-card">
          <span class="kpi-label">累计里程</span>
          <div class="kpi-value-row num"><span class="kpi-num">${Number(sum.total_km || 0).toFixed(1)}</span><span class="kpi-unit">km</span></div>
        </div>
      </section>

      <section class="card" style="display:flex;flex-direction:column;gap:14px;">
        <div class="toolbar">
          <div class="toolbar-group">
            <div id="workoutRangeSeg"></div>
            ${
              state.range === "custom"
                ? `
                <input type="date" class="input input-sm num" id="wStart" max="${app.today}" value="${escapeHtml(state.start || shiftIsoDate(app.today, -29))}" style="width:138px;" />
                <span class="subtle">至</span>
                <input type="date" class="input input-sm num" id="wEnd" max="${app.today}" value="${escapeHtml(state.end || app.today)}" style="width:138px;" />
                <button type="button" class="btn btn-sm" id="btnApplyCustom">应用</button>`
                : ""
            }
          </div>
          <div class="chip-row" id="kindChips">
            <button type="button" class="filter-chip ${state.kind === "" ? "active" : ""}" data-kind="">全部类型</button>
            ${Object.entries(KIND_LABELS)
              .map(
                ([k, lbl]) =>
                  `<button type="button" class="filter-chip ${state.kind === k ? "active" : ""}" data-kind="${k}">${lbl}</button>`
              )
              .join("")}
          </div>
        </div>

        <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding-top:10px;border-top:1px solid var(--border);">
          <span class="subtle" style="font-size:12px;">一键快记今日训练：</span>
          <div class="chip-row">
            ${WORKOUT_PRESETS.map(
              (p, idx) =>
                `<button type="button" class="quick-chip" data-fast-workout="${idx}">+ ${escapeHtml(p.label)}</button>`
            ).join("")}
          </div>
        </div>
      </section>

      <section class="card">
        <div id="workoutsTableHost"></div>
      </section>
    </div>
  `;

  // 分段器
  root.querySelector("#workoutRangeSeg").appendChild(
    createSegmented(
      [
        { value: "today", label: "今天" },
        { value: "7d", label: "近 7 天" },
        { value: "30d", label: "近 30 天" },
        { value: "all", label: "全部" },
        { value: "custom", label: "自定义" },
      ],
      state.range,
      (val) => {
        state.range = val;
        if (val === "custom") {
          state.start = state.start || shiftIsoDate(app.today, -29);
          state.end = state.end || app.today;
        }
        state.page = 1;
        app.refreshCurrentPage();
      }
    )
  );

  root.querySelector("#btnApplyCustom")?.addEventListener("click", () => {
    const s = root.querySelector("#wStart").value;
    const e = root.querySelector("#wEnd").value;
    if (s && e && s > e) {
      showToast("开始日期不能晚于结束日期");
      return;
    }
    state.start = s;
    state.end = e;
    state.page = 1;
    app.refreshCurrentPage();
  });

  root.querySelectorAll("[data-kind]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.kind = btn.dataset.kind;
      state.page = 1;
      app.refreshCurrentPage();
    });
  });

  root.querySelector("#btnWorkoutTimer").addEventListener("click", () =>
    openWorkoutTimerModal(app)
  );
  root.querySelector("#btnWorkoutExport").addEventListener("click", () =>
    openExportModal(app, { start: bounds.start, end: bounds.end })
  );
  root.querySelector("#btnAddWorkout").addEventListener("click", () =>
    openQuickLogDrawer(app, { tab: "workout" })
  );

  root.querySelectorAll("[data-fast-workout]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const p = WORKOUT_PRESETS[Number(btn.dataset.fastWorkout)];
      btn.disabled = true;
      try {
        await api.addWorkout({
          day: app.today,
          kind: p.kind,
          minutes: p.minutes,
          km: p.km,
          kcal: p.kcal,
        });
        showToast(`已记录今日「${p.label}」`);
        await app.refreshCurrentPage();
      } catch (err) {
        showToast(err.message || "记录失败");
        btn.disabled = false;
      }
    });
  });

  // 列表渲染
  const host = root.querySelector("#workoutsTableHost");
  if (!data.items.length) {
    host.innerHTML = `
      <div class="empty-state">
        <div class="empty-state-icon">${icon("activity", 20)}</div>
        <div class="empty-state-title">当前筛选条件下暂无运动记录</div>
        <div class="empty-state-desc">可以切换时间范围为「全部」，或直接点击右上角新增一条记录。</div>
        <div style="display:flex;gap:8px;margin-top:8px;">
          <button type="button" class="btn btn-sm" id="btnResetWFilter">查看全部记录</button>
          <button type="button" class="btn btn-sm btn-primary" id="btnEmptyAddW">记一笔运动</button>
        </div>
      </div>
    `;
    host.querySelector("#btnResetWFilter").addEventListener("click", () => {
      state.range = "all";
      state.kind = "";
      state.page = 1;
      app.refreshCurrentPage();
    });
    host.querySelector("#btnEmptyAddW").addEventListener("click", () =>
      openQuickLogDrawer(app, { tab: "workout" })
    );
    return;
  }

  host.innerHTML = `
    <div class="data-table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th>日期</th>
            <th>类型</th>
            <th class="right">持续时长</th>
            <th class="right">距离</th>
            <th class="right">配速</th>
            <th class="right">消耗热量</th>
            <th class="right" style="width:92px;">操作</th>
          </tr>
        </thead>
        <tbody>
          ${data.items
            .map(
              (w) => `
              <tr>
                <td class="num muted">${escapeHtml(w.day)}</td>
                <td><span class="pill pill-muted">${escapeHtml(KIND_LABELS[w.kind] || w.kind)}</span></td>
                <td class="right num"><strong>${w.minutes}</strong> 分钟</td>
                <td class="right num muted">${w.km !== null ? `${w.km.toFixed(1)} km` : "—"}</td>
                <td class="right num subtle">${w.pace ? fmtPace(w.pace) : "—"}</td>
                <td class="right num"><strong>${fmtNum(w.kcal)}</strong> kcal</td>
                <td class="right">
                  <div class="row-actions">
                    <button type="button" class="action-icon-btn" data-edit="${w.id}" title="编辑">${icon("edit", 14)}</button>
                    <button type="button" class="action-icon-btn danger" data-del="${w.id}" title="删除">${icon("trash", 14)}</button>
                  </div>
                </td>
              </tr>`
            )
            .join("")}
        </tbody>
      </table>
    </div>
    <div class="pagination num">
      <span>共 ${fmtNum(data.total)} 条 · 第 ${state.page} / ${totalPages} 页</span>
      <div style="display:flex;gap:6px;">
        <button type="button" class="btn btn-sm" id="wPrev" ${state.page <= 1 ? "disabled" : ""}>${icon("chevronLeft", 14)} 上一页</button>
        <button type="button" class="btn btn-sm" id="wNext" ${state.page >= totalPages ? "disabled" : ""}>下一页 ${icon("chevronRight", 14)}</button>
      </div>
    </div>
  `;

  host.querySelector("#wPrev").addEventListener("click", () => {
    if (state.page > 1) {
      state.page -= 1;
      app.refreshCurrentPage();
    }
  });
  host.querySelector("#wNext").addEventListener("click", () => {
    if (state.page < totalPages) {
      state.page += 1;
      app.refreshCurrentPage();
    }
  });

  host.querySelectorAll("[data-edit]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = data.items.find((w) => w.id === Number(btn.dataset.edit));
      if (target) openQuickLogDrawer(app, { tab: "workout", workout: target });
    });
  });

  host.querySelectorAll("[data-del]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (btn.disabled) return;
      btn.disabled = true;
      const wid = Number(btn.dataset.del);
      const backup = data.items.find((w) => w.id === wid);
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
            showToast("已恢复运动记录");
          },
        });
      } catch (err) {
        btn.disabled = false;
        showToast(err.message || "删除失败", { tone: "warn" });
      }
    });
  });
}
