/**
 * 饮食记录页（Meals）：
 * - 滑动切换「按日四餐视图（Bento）」与「历史明细视图（可筛选分页）」
 * - 日期步进器 + 克制每日热量目标进度条（精准区分 剩余 / 恰好达标 / 超出 / 未记录）
 * - 支持 0 kcal 零热量饮品 + 悬停编辑/删除 + 4 秒撤销恢复
 */

import {
  COMMON_FOOD_PRESETS,
  SLOT_LABELS,
  api,
  escapeHtml,
  fmtNum,
  shiftIsoDate,
} from "../api.js";
import { createSegmented, openQuickLogDrawer, showToast } from "../components.js";
import { icon } from "../icons.js";

const state = {
  mode: "daily", // daily | history
  day: "",
  slotFilter: "",
  start: "",
  end: "",
  page: 1,
  size: 15,
};

export async function renderMealsPage(root, app) {
  if (!state.day || state.day > app.today) state.day = app.today;

  if (state.mode === "daily") {
    await renderDailyMode(root, app);
  } else {
    await renderHistoryMode(root, app);
  }
}

async function renderDailyMode(root, app) {
  const data = await api.getDailyMeals(state.day);
  const intake = data.intake_kcal;
  const goal = data.daily_kcal_goal;
  const left = data.kcal_left;

  let statusPill = `<span class="pill pill-muted">未设每日热量目标</span>`;
  let barPct = 0;
  let barClass = "";
  if (goal) {
    if (intake === null) {
      statusPill = `<span class="pill pill-muted">当日暂无记录 · 目标 ${fmtNum(goal)} kcal</span>`;
    } else {
      barPct = Math.min(100, Math.round((intake / goal) * 100));
      if (left > 0) {
        statusPill = `<span class="pill pill-accent">还可摄入 ${fmtNum(left)} kcal</span>`;
      } else if (left === 0) {
        statusPill = `<span class="pill pill-accent">恰好达成每日目标</span>`;
      } else {
        statusPill = `<span class="pill pill-warn">超出目标 ${fmtNum(Math.abs(left))} kcal</span>`;
        barClass = "warn";
      }
    }
  }

  const isToday = state.day === app.today;
  const quickFoods =
    data.recent_foods && data.recent_foods.length >= 3
      ? data.recent_foods.slice(0, 5)
      : COMMON_FOOD_PRESETS.slice(0, 5);

  root.innerHTML = `
    <div class="page-enter" style="display:flex;flex-direction:column;gap:18px;">
      <header class="page-header">
        <div>
          <h1 class="page-title">饮食管理</h1>
        </div>
        <div class="header-actions">
          <div id="mealsModeSeg"></div>
          <button type="button" class="btn btn-primary" id="btnAddMeal">${icon("plus", 15)} 记一笔饮食</button>
        </div>
      </header>

      <section class="card" style="display:flex;flex-direction:column;gap:14px;">
        <div class="toolbar">
          <div class="toolbar-group">
            <div class="day-stepper">
              <button type="button" class="action-icon-btn" id="btnPrevDay" title="前一天">${icon("chevronLeft", 16)}</button>
              <span class="day-stepper-label num">${escapeHtml(state.day)}${isToday ? " · 今天" : ""}</span>
              <button type="button" class="action-icon-btn" id="btnNextDay" title="后一天" ${isToday ? "disabled" : ""}>${icon("chevronRight", 16)}</button>
            </div>
            <input type="date" class="input input-sm num" id="mealDatePick" max="${app.today}" value="${escapeHtml(state.day)}" style="width:142px;" />
            ${!isToday ? `<button type="button" class="btn btn-sm" id="btnBackToday">回到今天</button>` : ""}
          </div>
          <div style="display:flex;align-items:center;gap:12px;">
            ${statusPill}
            <div class="num" style="font-size:22px;font-weight:700;letter-spacing:-0.03em;">
              ${intake === null ? "—" : fmtNum(intake)}
              <span class="subtle" style="font-size:12.5px;font-weight:500;">${goal ? `/ ${fmtNum(goal)} kcal` : "kcal"}</span>
            </div>
          </div>
        </div>

        ${
          goal
            ? `<div class="progress-track"><div class="progress-fill ${barClass}" style="width:${barPct}%;"></div></div>`
            : ""
        }

        <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding-top:6px;">
          <span class="subtle" style="font-size:12px;">一键加到当前日期：</span>
          <div class="chip-row">
            ${quickFoods
              .map(
                (f, idx) =>
                  `<button type="button" class="quick-chip" data-fast-food="${idx}">+ ${escapeHtml(f.food)} (${f.kcal})</button>`
              )
              .join("")}
          </div>
        </div>
      </section>

      <section class="meal-bento">
        ${data.by_slot
          .map(
            (slotObj) => `
            <article class="card meal-slot-card">
              <div class="card-head" style="margin-bottom:4px;">
                <div style="display:flex;align-items:center;gap:8px;">
                  <h2 class="card-title">${escapeHtml(slotObj.label)}</h2>
                  <span class="pill pill-muted num">${fmtNum(slotObj.kcal)} kcal</span>
                </div>
                <button type="button" class="btn btn-sm btn-ghost" data-add-slot="${slotObj.slot}">${icon("plus", 14)} 添加</button>
              </div>
              ${
                slotObj.items.length
                  ? `<div class="stream-list">
                      ${slotObj.items
                        .map(
                          (m) => `
                          <div class="stream-row">
                            <div class="stream-main">
                              <span class="stream-title">${escapeHtml(m.food)}</span>
                              <span class="stream-meta num">${m.quantity} ${escapeHtml(m.unit)}</span>
                            </div>
                            <div class="stream-right num">
                              <span class="stream-val">${fmtNum(m.kcal)} <span class="subtle" style="font-weight:400;font-size:11.5px;">kcal</span></span>
                              <div class="row-actions">
                                <button type="button" class="action-icon-btn" data-edit-meal="${m.id}" title="编辑">${icon("edit", 14)}</button>
                                <button type="button" class="action-icon-btn danger" data-del-meal="${m.id}" title="删除">${icon("trash", 14)}</button>
                              </div>
                            </div>
                          </div>`
                        )
                        .join("")}
                    </div>`
                  : `<div class="meal-slot-empty">还没有记录${escapeHtml(slotObj.label)}</div>`
              }
            </article>`
          )
          .join("")}
      </section>
    </div>
  `;

  mountModeSegmented(root, app);

  root.querySelector("#btnAddMeal").addEventListener("click", () =>
    openQuickLogDrawer(app, { tab: "meal", defaultDay: state.day, recentFoods: data.recent_foods })
  );
  root.querySelector("#btnPrevDay").addEventListener("click", () => {
    state.day = shiftIsoDate(state.day, -1);
    app.refreshCurrentPage();
  });
  root.querySelector("#btnNextDay")?.addEventListener("click", () => {
    const next = shiftIsoDate(state.day, 1);
    if (next <= app.today) {
      state.day = next;
      app.refreshCurrentPage();
    }
  });
  root.querySelector("#btnBackToday")?.addEventListener("click", () => {
    state.day = app.today;
    app.refreshCurrentPage();
  });
  root.querySelector("#mealDatePick").addEventListener("change", (e) => {
    if (e.target.value && e.target.value <= app.today) {
      state.day = e.target.value;
      app.refreshCurrentPage();
    }
  });

  root.querySelectorAll("[data-add-slot]").forEach((btn) => {
    btn.addEventListener("click", () =>
      openQuickLogDrawer(app, {
        tab: "meal",
        defaultDay: state.day,
        defaultSlot: btn.dataset.addSlot,
        recentFoods: data.recent_foods,
      })
    );
  });

  root.querySelectorAll("[data-fast-food]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const f = quickFoods[Number(btn.dataset.fastFood)];
      btn.disabled = true;
      try {
        await api.addMeal({
          day: state.day,
          slot: f.slot || "snack",
          food: f.food,
          quantity: f.quantity || 1,
          unit: f.unit || "份",
          kcal: f.kcal,
        });
        showToast(`已添加到 ${state.day}「${f.food}」`);
        await app.refreshCurrentPage();
      } catch (err) {
        showToast(err.message || "记录失败");
        btn.disabled = false;
      }
    });
  });

  bindMealRowActions(root, data.items, app);
}

async function renderHistoryMode(root, app) {
  const data = await api.listMeals({
    start: state.start,
    end: state.end,
    slot: state.slotFilter,
    page: state.page,
    size: state.size,
  });

  const totalPages = Math.max(1, Math.ceil(data.total / state.size));
  if (state.page > totalPages) {
    state.page = totalPages;
    return renderHistoryMode(root, app);
  }

  root.innerHTML = `
    <div class="page-enter" style="display:flex;flex-direction:column;gap:18px;">
      <header class="page-header">
        <div>
          <h1 class="page-title">饮食管理</h1>
        </div>
        <div class="header-actions">
          <div id="mealsModeSeg"></div>
          <button type="button" class="btn btn-primary" id="btnAddMeal">${icon("plus", 15)} 记一笔饮食</button>
        </div>
      </header>

      <section class="card">
        <div class="toolbar">
          <div class="toolbar-group">
            <input type="date" class="input input-sm num" id="mhStart" max="${app.today}" value="${escapeHtml(state.start)}" style="width:140px;" />
            <span class="subtle">至</span>
            <input type="date" class="input input-sm num" id="mhEnd" max="${app.today}" value="${escapeHtml(state.end)}" style="width:140px;" />
            <button type="button" class="btn btn-sm" id="mhApply">筛选</button>
            ${
              state.start || state.end || state.slotFilter
                ? `<button type="button" class="btn btn-sm btn-ghost" id="mhClear">清空筛选</button>`
                : ""
            }
          </div>
          <div class="chip-row">
            <button type="button" class="filter-chip ${state.slotFilter === "" ? "active" : ""}" data-slot="">全部餐次</button>
            ${Object.entries(SLOT_LABELS)
              .map(
                ([k, lbl]) =>
                  `<button type="button" class="filter-chip ${state.slotFilter === k ? "active" : ""}" data-slot="${k}">${lbl}</button>`
              )
              .join("")}
          </div>
        </div>
      </section>

      <section class="card">
        ${
          data.items.length
            ? `
            <div class="data-table-wrap">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>日期</th>
                    <th>餐次</th>
                    <th>食物名称</th>
                    <th class="right">数量</th>
                    <th class="right">热量</th>
                    <th class="right" style="width:92px;">操作</th>
                  </tr>
                </thead>
                <tbody>
                  ${data.items
                    .map(
                      (m) => `
                      <tr>
                        <td class="num muted">${escapeHtml(m.day)}</td>
                        <td><span class="pill pill-muted">${escapeHtml(SLOT_LABELS[m.slot] || m.slot)}</span></td>
                        <td style="font-weight:500;">${escapeHtml(m.food)}</td>
                        <td class="right num muted">${m.quantity} ${escapeHtml(m.unit)}</td>
                        <td class="right num"><strong>${fmtNum(m.kcal)}</strong> kcal</td>
                        <td class="right">
                          <div class="row-actions">
                            <button type="button" class="action-icon-btn" data-edit-meal="${m.id}" title="编辑">${icon("edit", 14)}</button>
                            <button type="button" class="action-icon-btn danger" data-del-meal="${m.id}" title="删除">${icon("trash", 14)}</button>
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
                <button type="button" class="btn btn-sm" id="mhPrev" ${state.page <= 1 ? "disabled" : ""}>${icon("chevronLeft", 14)} 上一页</button>
                <button type="button" class="btn btn-sm" id="mhNext" ${state.page >= totalPages ? "disabled" : ""}>下一页 ${icon("chevronRight", 14)}</button>
              </div>
            </div>`
            : `
            <div class="empty-state">
              <div class="empty-state-icon">${icon("utensils", 20)}</div>
              <div class="empty-state-title">没有符合条件的饮食记录</div>
              <div class="empty-state-desc">尝试清空筛选条件，或点击右上角录入新的饮食数据。</div>
            </div>`
        }
      </section>
    </div>
  `;

  mountModeSegmented(root, app);

  root.querySelector("#btnAddMeal").addEventListener("click", () =>
    openQuickLogDrawer(app, { tab: "meal" })
  );
  root.querySelector("#mhApply").addEventListener("click", () => {
    const s = root.querySelector("#mhStart").value;
    const e = root.querySelector("#mhEnd").value;
    if (s && e && s > e) {
      showToast("开始日期不能晚于结束日期");
      return;
    }
    state.start = s;
    state.end = e;
    state.page = 1;
    app.refreshCurrentPage();
  });
  root.querySelector("#mhClear")?.addEventListener("click", () => {
    state.start = "";
    state.end = "";
    state.slotFilter = "";
    state.page = 1;
    app.refreshCurrentPage();
  });
  root.querySelectorAll("[data-slot]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.slotFilter = btn.dataset.slot;
      state.page = 1;
      app.refreshCurrentPage();
    });
  });
  root.querySelector("#mhPrev")?.addEventListener("click", () => {
    if (state.page > 1) {
      state.page -= 1;
      app.refreshCurrentPage();
    }
  });
  root.querySelector("#mhNext")?.addEventListener("click", () => {
    if (state.page < totalPages) {
      state.page += 1;
      app.refreshCurrentPage();
    }
  });

  bindMealRowActions(root, data.items, app);
}

function mountModeSegmented(root, app) {
  root.querySelector("#mealsModeSeg").appendChild(
    createSegmented(
      [
        { value: "daily", label: "按日四餐" },
        { value: "history", label: "历史明细" },
      ],
      state.mode,
      (val) => {
        state.mode = val;
        state.page = 1;
        app.refreshCurrentPage();
      }
    )
  );
}

function bindMealRowActions(root, items, app) {
  root.querySelectorAll("[data-edit-meal]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = items.find((m) => m.id === Number(btn.dataset.editMeal));
      if (target) openQuickLogDrawer(app, { tab: "meal", meal: target });
    });
  });

  root.querySelectorAll("[data-del-meal]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (btn.disabled) return;
      btn.disabled = true;
      const mid = Number(btn.dataset.delMeal);
      const backup = items.find((m) => m.id === mid);
      try {
        await api.deleteMeal(mid);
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
