/**
 * FitPulse 高级交互组件库：
 * - 滑动药丸分段控制 (SegmentedControl)
 * - 底部 4 秒倒计时撤销 Toast
 * - 居中磨砂 Modal & 确认弹窗
 * - 右侧滑出式快速记录抽屉（运动/饮食/体重三合一）
 * - 本地账号切换与管理中心
 * - Ctrl+K 全局命令面板
 */

import {
  COMMON_FOOD_PRESETS,
  KIND_LABELS,
  SLOT_LABELS,
  WORKOUT_PRESETS,
  api,
  escapeHtml,
  estimateWorkoutKcal,
  fmtNum,
} from "./api.js";
import { icon } from "./icons.js";

// ---------------------------------------------------------------------------
// 1. 滑动胶囊分段器（真实测量按钮宽度与位置，弹性滑块）
// ---------------------------------------------------------------------------
export function createSegmented(options, activeValue, onChange) {
  const wrap = document.createElement("div");
  wrap.className = "segmented";

  const thumb = document.createElement("div");
  thumb.className = "segmented-thumb";
  wrap.appendChild(thumb);

  const buttons = options.map((opt) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `segmented-btn${opt.value === activeValue ? " active" : ""}`;
    btn.textContent = opt.label;
    btn.dataset.val = opt.value;
    btn.addEventListener("click", () => {
      if (btn.classList.contains("active")) return;
      buttons.forEach((b) => b.classList.toggle("active", b === btn));
      positionThumb(btn);
      onChange(opt.value);
    });
    wrap.appendChild(btn);
    return btn;
  });

  function positionThumb(targetBtn) {
    if (!targetBtn || !targetBtn.offsetWidth) return;
    thumb.style.width = `${targetBtn.offsetWidth}px`;
    thumb.style.transform = `translateX(${targetBtn.offsetLeft}px)`;
  }

  const syncThumb = () => {
    const cur = buttons.find((b) => b.classList.contains("active")) || buttons[0];
    positionThumb(cur);
  };
  queueMicrotask(syncThumb);
  requestAnimationFrame(syncThumb);

  return wrap;
}

// ---------------------------------------------------------------------------
// 2. 底部 Toast（支持 4 秒倒计时进度线与一键撤销回调）
// ---------------------------------------------------------------------------
export function showToast(message, options = {}) {
  const { undoLabel = null, onUndo = null, duration = 4200 } = options;
  const stack = document.getElementById("toastStack");
  if (!stack) return;

  const toast = document.createElement("div");
  toast.className = "toast";
  toast.style.setProperty("--toast-dur", `${duration}ms`);
  toast.innerHTML = `
    <span>${escapeHtml(message)}</span>
    ${undoLabel ? `<button type="button" class="toast-undo-btn">${escapeHtml(undoLabel)}</button>` : ""}
    <div class="toast-bar"></div>
  `;

  let timer = null;
  const remove = () => {
    if (timer) clearTimeout(timer);
    toast.style.opacity = "0";
    toast.style.transform = "translateY(8px)";
    toast.style.transition = "all 160ms ease";
    setTimeout(() => toast.remove(), 170);
  };

  if (undoLabel && typeof onUndo === "function") {
    const btn = toast.querySelector(".toast-undo-btn");
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      btn.textContent = "恢复中…";
      try {
        await onUndo();
      } finally {
        remove();
      }
    });
  }

  stack.appendChild(toast);
  timer = setTimeout(remove, duration);
}

// ---------------------------------------------------------------------------
// 3. 居中磨砂 Modal & 确认弹窗
// ---------------------------------------------------------------------------
export function openModal({ title, subtitle = "", bodyHtml = "", footerHtml = "", maxWidth = 520, onMount = null }) {
  const layer = document.getElementById("modalLayer");
  layer.innerHTML = `
    <div class="modal-card" style="max-width:${maxWidth}px;" role="dialog" aria-modal="true">
      <div class="modal-header">
        <div>
          <div class="modal-title">${escapeHtml(title)}</div>
          ${subtitle ? `<div class="modal-sub">${escapeHtml(subtitle)}</div>` : ""}
        </div>
        <button type="button" class="action-icon-btn" data-close-modal title="关闭 (Esc)">${icon("x", 16)}</button>
      </div>
      <div class="modal-body">${bodyHtml}</div>
      ${footerHtml ? `<div class="modal-footer">${footerHtml}</div>` : ""}
    </div>
  `;
  layer.classList.add("open");
  layer.setAttribute("aria-hidden", "false");

  const close = () => closeModal();
  layer.querySelector("[data-close-modal]")?.addEventListener("click", close);
  layer.onclick = (e) => {
    if (e.target === layer) close();
  };

  if (typeof onMount === "function") {
    onMount(layer.querySelector(".modal-card"), close);
  }
}

export function closeModal() {
  const layer = document.getElementById("modalLayer");
  if (!layer) return;
  layer.classList.remove("open");
  layer.setAttribute("aria-hidden", "true");
  layer.innerHTML = "";
  layer.onclick = null;
}

export function openConfirm({
  title,
  message,
  confirmText = "确认",
  cancelText = "取消",
  danger = false,
  onConfirm,
}) {
  openModal({
    title,
    maxWidth: 420,
    bodyHtml: `<p style="font-size:13.5px;color:var(--text-2);line-height:1.65;">${escapeHtml(message)}</p>`,
    footerHtml: `
      <button type="button" class="btn btn-ghost" data-cancel>${escapeHtml(cancelText)}</button>
      <button type="button" class="btn ${danger ? "btn-danger" : "btn-primary"}" data-ok>${escapeHtml(confirmText)}</button>
    `,
    onMount(card, close) {
      card.querySelector("[data-cancel]").addEventListener("click", close);
      const okBtn = card.querySelector("[data-ok]");
      okBtn.addEventListener("click", async () => {
        okBtn.disabled = true;
        try {
          await onConfirm();
          close();
        } catch (err) {
          okBtn.disabled = false;
          showToast(err.message || "操作失败");
        }
      });
    },
  });
}

// ---------------------------------------------------------------------------
// 4. 右侧滑出式抽屉 (Drawer)
// ---------------------------------------------------------------------------
export function openDrawer({ title, subtitle = "", bodyHtml = "", footerHtml = "", onMount = null }) {
  const layer = document.getElementById("drawerLayer");
  layer.innerHTML = `
    <div class="drawer-panel" role="dialog" aria-modal="true">
      <div class="modal-header">
        <div>
          <div class="modal-title">${escapeHtml(title)}</div>
          ${subtitle ? `<div class="modal-sub">${escapeHtml(subtitle)}</div>` : ""}
        </div>
        <button type="button" class="action-icon-btn" data-close-drawer title="关闭 (Esc)">${icon("x", 16)}</button>
      </div>
      <div class="modal-body">${bodyHtml}</div>
      ${footerHtml ? `<div class="modal-footer">${footerHtml}</div>` : ""}
    </div>
  `;
  layer.classList.add("open");
  layer.setAttribute("aria-hidden", "false");

  const close = () => closeDrawer();
  layer.querySelector("[data-close-drawer]")?.addEventListener("click", close);
  layer.onclick = (e) => {
    if (e.target === layer) close();
  };

  if (typeof onMount === "function") {
    onMount(layer.querySelector(".drawer-panel"), close);
  }
}

export function closeDrawer() {
  const layer = document.getElementById("drawerLayer");
  if (!layer) return;
  layer.classList.remove("open");
  layer.setAttribute("aria-hidden", "true");
  layer.innerHTML = "";
  layer.onclick = null;
}

// ---------------------------------------------------------------------------
// 5. 原地快速记录抽屉（运动 / 饮食 / 体重三合一 + 编辑模式）
// ---------------------------------------------------------------------------
export function openQuickLogDrawer(app, options = {}) {
  const {
    tab = "workout",
    workout = null,
    meal = null,
    weight = null,
    defaultDay = app.today,
    defaultSlot = "lunch",
    recentFoods = [],
  } = options;

  const isEdit = Boolean(workout || meal || weight);
  const titleMap = {
    workout: workout ? "编辑运动记录" : "记一笔运动",
    meal: meal ? "编辑饮食记录" : "记一笔饮食",
    weight: weight ? "更新体重记录" : "记录体重",
  };

  let activeTab = workout ? "workout" : meal ? "meal" : weight ? "weight" : tab;

  openDrawer({
    title: isEdit ? titleMap[activeTab] : "原地快速记一笔",
    subtitle: isEdit ? "修改后立即同步到当前账号数据与统计图表" : "不离开当前页面，记录完自动刷新面板数据",
    bodyHtml: `
      ${!isEdit ? `<div id="qlSegHost" style="margin-bottom:16px;"></div>` : ""}
      <div id="qlFormHost"></div>
    `,
    footerHtml: `
      <button type="button" class="btn btn-ghost" data-cancel>取消</button>
      <button type="button" class="btn btn-primary" data-submit>保存记录</button>
    `,
    onMount(panel, close) {
      const segHost = panel.querySelector("#qlSegHost");
      const formHost = panel.querySelector("#qlFormHost");
      const submitBtn = panel.querySelector("[data-submit]");
      panel.querySelector("[data-cancel]").addEventListener("click", close);

      if (segHost) {
        segHost.appendChild(
          createSegmented(
            [
              { value: "workout", label: "运动" },
              { value: "meal", label: "饮食" },
              { value: "weight", label: "体重" },
            ],
            activeTab,
            (val) => {
              activeTab = val;
              renderTabForm();
            }
          )
        );
      }

      let currentSubmit = null;

      function clearErrors() {
        formHost.querySelectorAll(".has-error").forEach((el) => el.classList.remove("has-error"));
        formHost.querySelectorAll(".field-error").forEach((el) => (el.textContent = ""));
      }

      function showFieldError(field, msg) {
        const input = formHost.querySelector(`[name="${field}"]`);
        if (input) {
          input.classList.add("has-error");
          input.focus();
        }
        const errBox = formHost.querySelector(`[data-err="${field}"]`) || formHost.querySelector("[data-err='general']");
        if (errBox) errBox.textContent = msg;
      }

      function renderWorkoutForm() {
        const w = workout || { day: defaultDay, kind: "run", minutes: 30, km: 5.0, kcal: 300 };
        let manualKcal = Boolean(workout);

        formHost.innerHTML = `
          ${
            !workout
              ? `
              <div style="margin-bottom:14px;">
                <div class="field-label" style="margin-bottom:7px;">常用预设（点一下自动填充）</div>
                <div class="chip-row">
                  ${WORKOUT_PRESETS.map(
                    (p, idx) => `<button type="button" class="quick-chip" data-preset="${idx}">+ ${escapeHtml(p.label)}</button>`
                  ).join("")}
                </div>
              </div>`
              : ""
          }
          <div class="form-grid">
            <div class="field">
              <label class="field-label">运动日期</label>
              <input class="input num" type="date" name="day" max="${app.today}" value="${escapeHtml(w.day)}" />
              <div class="field-error" data-err="day"></div>
            </div>
            <div class="field">
              <label class="field-label">运动类型</label>
              <select class="select" name="kind">
                ${Object.entries(KIND_LABELS)
                  .map(
                    ([k, lbl]) =>
                      `<option value="${k}" ${w.kind === k ? "selected" : ""}>${lbl}</option>`
                  )
                  .join("")}
              </select>
              <div class="field-error" data-err="kind"></div>
            </div>
            <div class="field">
              <label class="field-label">持续时长</label>
              <div class="input-wrap">
                <input class="input with-unit num" type="number" min="1" step="1" name="minutes" value="${w.minutes}" />
                <span class="input-unit">分钟</span>
              </div>
              <div class="field-error" data-err="minutes"></div>
            </div>
            <div class="field">
              <label class="field-label">运动距离 <span class="field-hint">选填</span></label>
              <div class="input-wrap">
                <input class="input with-unit num" type="number" min="0" step="0.1" name="km" placeholder="如 5.0" value="${w.km !== null && w.km !== undefined ? w.km : ""}" />
                <span class="input-unit">km</span>
              </div>
              <div class="field-error" data-err="km"></div>
            </div>
            <div class="field form-span-2">
              <label class="field-label">消耗热量 <span class="field-hint" id="kcalHint">${manualKcal ? "已手动设定" : "已按类型与时长智能估算"}</span></label>
              <div class="input-wrap">
                <input class="input with-unit num" type="number" min="0" step="1" name="kcal" value="${w.kcal}" />
                <span class="input-unit">kcal</span>
              </div>
              <div class="field-error" data-err="kcal"></div>
            </div>
          </div>
          <div class="field-error" data-err="general"></div>
        `;

        const kindEl = formHost.querySelector('[name="kind"]');
        const minEl = formHost.querySelector('[name="minutes"]');
        const kmEl = formHost.querySelector('[name="km"]');
        const kcalEl = formHost.querySelector('[name="kcal"]');
        const hintEl = formHost.querySelector("#kcalHint");

        function autoCalc() {
          if (manualKcal) return;
          kcalEl.value = estimateWorkoutKcal(kindEl.value, minEl.value);
        }

        kindEl.addEventListener("change", () => {
          if (kindEl.value === "gym") kmEl.placeholder = "健身可留空";
          else kmEl.placeholder = "如 5.0";
          autoCalc();
        });
        minEl.addEventListener("input", autoCalc);
        kcalEl.addEventListener("input", () => {
          manualKcal = true;
          hintEl.textContent = "已手动调整";
        });

        formHost.querySelectorAll("[data-preset]").forEach((btn) => {
          btn.addEventListener("click", () => {
            const p = WORKOUT_PRESETS[Number(btn.dataset.preset)];
            kindEl.value = p.kind;
            minEl.value = p.minutes;
            kmEl.value = p.km === null ? "" : p.km;
            kcalEl.value = p.kcal;
            manualKcal = false;
            hintEl.textContent = "已应用快捷预设";
          });
        });

        currentSubmit = async () => {
          clearErrors();
          const payload = {
            day: formHost.querySelector('[name="day"]').value,
            kind: kindEl.value,
            minutes: minEl.value,
            km: kmEl.value === "" ? null : kmEl.value,
            kcal: kcalEl.value,
          };
          if (workout) {
            await api.updateWorkout(workout.id, payload);
            showToast("运动记录已更新");
          } else {
            await api.addWorkout(payload);
            showToast("已新增 1 条运动记录");
          }
          close();
          await app.refreshCurrentPage();
        };
      }

      function renderMealForm() {
        const m = meal || {
          day: defaultDay,
          slot: defaultSlot,
          food: "",
          quantity: 1,
          unit: "份",
          kcal: 250,
        };
        const mergedQuick = [
          ...(recentFoods || []).slice(0, 4).map((f) => ({
            label: `${f.food} ${f.kcal}`,
            food: f.food,
            quantity: f.quantity,
            unit: f.unit,
            kcal: f.kcal,
            slot: f.slot || defaultSlot,
          })),
          ...COMMON_FOOD_PRESETS,
        ].slice(0, 7);

        formHost.innerHTML = `
          ${
            !meal
              ? `
              <div style="margin-bottom:14px;">
                <div class="field-label" style="margin-bottom:7px;">常吃食物快填（支持 0 kcal 饮品）</div>
                <div class="chip-row">
                  ${mergedQuick
                    .map(
                      (p, idx) =>
                        `<button type="button" class="quick-chip" data-food-preset="${idx}">+ ${escapeHtml(p.label)}</button>`
                    )
                    .join("")}
                </div>
              </div>`
              : ""
          }
          <div class="form-grid">
            <div class="field">
              <label class="field-label">记录日期</label>
              <input class="input num" type="date" name="day" max="${app.today}" value="${escapeHtml(m.day)}" />
              <div class="field-error" data-err="day"></div>
            </div>
            <div class="field">
              <label class="field-label">餐次</label>
              <select class="select" name="slot">
                ${Object.entries(SLOT_LABELS)
                  .map(
                    ([k, lbl]) =>
                      `<option value="${k}" ${m.slot === k ? "selected" : ""}>${lbl}</option>`
                  )
                  .join("")}
              </select>
              <div class="field-error" data-err="slot"></div>
            </div>
            <div class="field form-span-2">
              <label class="field-label">食物名称</label>
              <input class="input" type="text" name="food" placeholder="例如：鸡胸肉藜麦沙拉、无糖美式" value="${escapeHtml(m.food)}" />
              <div class="field-error" data-err="food"></div>
            </div>
            <div class="field">
              <label class="field-label">数量</label>
              <input class="input num" type="number" min="0.1" step="0.1" name="quantity" value="${m.quantity}" />
              <div class="field-error" data-err="quantity"></div>
            </div>
            <div class="field">
              <label class="field-label">单位</label>
              <input class="input" type="text" name="unit" placeholder="份 / g / 个 / 杯" value="${escapeHtml(m.unit)}" />
              <div class="field-error" data-err="unit"></div>
            </div>
            <div class="field form-span-2">
              <label class="field-label">摄入热量 <span class="field-hint">可填 0（如黑咖啡/水）</span></label>
              <div class="input-wrap">
                <input class="input with-unit num" type="number" min="0" step="1" name="kcal" value="${m.kcal}" />
                <span class="input-unit">kcal</span>
              </div>
              <div class="field-error" data-err="kcal"></div>
            </div>
          </div>
          <div class="field-error" data-err="general"></div>
        `;

        formHost.querySelectorAll("[data-food-preset]").forEach((btn) => {
          btn.addEventListener("click", () => {
            const p = mergedQuick[Number(btn.dataset.foodPreset)];
            formHost.querySelector('[name="food"]').value = p.food;
            formHost.querySelector('[name="quantity"]').value = p.quantity;
            formHost.querySelector('[name="unit"]').value = p.unit;
            formHost.querySelector('[name="kcal"]').value = p.kcal;
            if (!meal && p.slot) formHost.querySelector('[name="slot"]').value = p.slot;
          });
        });

        currentSubmit = async () => {
          clearErrors();
          const payload = {
            day: formHost.querySelector('[name="day"]').value,
            slot: formHost.querySelector('[name="slot"]').value,
            food: formHost.querySelector('[name="food"]').value,
            quantity: formHost.querySelector('[name="quantity"]').value,
            unit: formHost.querySelector('[name="unit"]').value,
            kcal: formHost.querySelector('[name="kcal"]').value,
          };
          if (meal) {
            await api.updateMeal(meal.id, payload);
            showToast("饮食记录已更新");
          } else {
            await api.addMeal(payload);
            showToast(`已记录 ${payload.food.trim()}`);
          }
          close();
          await app.refreshCurrentPage();
        };
      }

      function renderWeightForm() {
        const w = weight || { day: defaultDay, kg: "" };
        formHost.innerHTML = `
          <div class="form-grid">
            <div class="field form-span-2">
              <label class="field-label">测量日期</label>
              <input class="input num" type="date" name="day" max="${app.today}" value="${escapeHtml(w.day)}" />
              <div class="field-error" data-err="day"></div>
            </div>
            <div class="field form-span-2">
              <label class="field-label">体重数值 <span class="field-hint">建议晨起空腹测量</span></label>
              <div class="input-wrap">
                <input class="input with-unit num" type="number" min="20" max="300" step="0.1" name="kg" placeholder="例如 72.5" value="${w.kg}" />
                <span class="input-unit">kg</span>
              </div>
              <div class="field-error" data-err="kg"></div>
            </div>
          </div>
          <div class="field-error" data-err="general"></div>
        `;

        currentSubmit = async () => {
          clearErrors();
          const payload = {
            day: formHost.querySelector('[name="day"]').value,
            kg: formHost.querySelector('[name="kg"]').value,
            replace: Boolean(weight),
          };
          try {
            await api.saveWeight(payload);
            showToast(`已保存 ${payload.day} 体重 ${Number(payload.kg).toFixed(1)} kg`);
            close();
            await app.refreshCurrentPage();
          } catch (err) {
            if (err.code === "DUPLICATE_DAY") {
              openConfirm({
                title: "覆盖当日已有体重？",
                message: err.message,
                confirmText: "确认覆盖",
                onConfirm: async () => {
                  await api.saveWeight({ ...payload, replace: true });
                  showToast(`已覆盖更新 ${payload.day} 体重`);
                  close();
                  await app.refreshCurrentPage();
                },
              });
              return;
            }
            throw err;
          }
        };
      }

      function renderTabForm() {
        if (activeTab === "workout") renderWorkoutForm();
        else if (activeTab === "meal") renderMealForm();
        else renderWeightForm();
      }

      renderTabForm();

      submitBtn.addEventListener("click", async () => {
        if (!currentSubmit) return;
        submitBtn.disabled = true;
        try {
          await currentSubmit();
        } catch (err) {
          showFieldError(err.field || "general", err.message || "保存失败");
        } finally {
          submitBtn.disabled = false;
        }
      });
    },
  });
}

// ---------------------------------------------------------------------------
// 6. 本地多账号切换与管理弹窗
// ---------------------------------------------------------------------------
export function openAccountModal(app) {
  function renderContent(card, close) {
    const accounts = app.accounts || [];
    const activeId = app.activeAccount?.id;
    const body = card.querySelector(".modal-body");

    body.innerHTML = `
      <div class="acct-list" id="acctCards">
        ${accounts
          .map(
            (acc) => `
            <div class="acct-card ${acc.id === activeId ? "active" : ""}" data-switch-id="${escapeHtml(acc.id)}">
              <div class="acct-card-left">
                <div class="acct-card-avatar">${escapeHtml(acc.avatar_char)}</div>
                <div style="min-width:0;">
                  <div style="display:flex;align-items:center;gap:7px;">
                    <strong style="font-size:14px;">${escapeHtml(acc.name)}</strong>
                    <span class="pill ${acc.id === activeId ? "pill-accent" : "pill-muted"}">${escapeHtml(acc.tag)}</span>
                  </div>
                  <div class="subtle" style="font-size:12px;margin-top:2px;">${escapeHtml(acc.subtitle)}</div>
                </div>
              </div>
              <div style="display:flex;align-items:center;gap:6px;flex-shrink:0;">
                ${
                  acc.id === activeId
                    ? `<span class="pill pill-accent">${icon("check", 12)} 当前使用</span>`
                    : `<span class="btn btn-sm btn-ghost">切换</span>`
                }
                ${
                  !acc.is_demo
                    ? `<button type="button" class="action-icon-btn danger" data-del-acct="${escapeHtml(acc.id)}" title="删除自定义账号">${icon("trash", 14)}</button>`
                    : ""
                }
              </div>
            </div>`
          )
          .join("")}
      </div>

      <div style="margin-top:18px;padding-top:16px;border-top:1px solid var(--border);">
        <div class="field-label" style="margin-bottom:8px;">新建空白自定义账号</div>
        <div style="display:flex;gap:8px;">
          <input type="text" class="input" id="newAcctName" placeholder="输入账号名称（如：测试小号）" maxlength="20" />
          <button type="button" class="btn btn-primary" id="btnCreateAcct">创建并切换</button>
        </div>
        <div class="field-error" id="newAcctErr" style="margin-top:4px;"></div>
      </div>
    `;

    body.querySelectorAll("[data-switch-id]").forEach((row) => {
      row.addEventListener("click", async (e) => {
        if (e.target.closest("[data-del-acct]")) return;
        const targetId = row.dataset.switchId;
        close();
        if (targetId === activeId) return;
        await app.switchAccount(targetId);
      });
    });

    body.querySelectorAll("[data-del-acct]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const delId = btn.dataset.delAcct;
        const target = accounts.find((a) => a.id === delId);
        openConfirm({
          title: "删除自定义账号？",
          message: `将永久删除「${target?.name || delId}」及其独立数据库文件，无法恢复。`,
          confirmText: "确认删除",
          danger: true,
          onConfirm: async () => {
            await api.deleteAccount(delId);
            await app.reloadAccounts();
            await app.refreshCurrentPage();
            showToast(`已删除账号「${target?.name || delId}」`);
          },
        });
      });
    });

    const nameInput = body.querySelector("#newAcctName");
    const errEl = body.querySelector("#newAcctErr");
    body.querySelector("#btnCreateAcct").addEventListener("click", async () => {
      errEl.textContent = "";
      try {
        const res = await api.createAccount({ name: nameInput.value, switch_to: true });
        close();
        await app.reloadAccounts();
        await app.refreshCurrentPage({ animate: false });
        showToast(`已创建并切换到「${res.account.name}」`);
      } catch (err) {
        errEl.textContent = err.message || "创建失败";
        nameInput.focus();
      }
    });
  }

  openModal({
    title: "本地账号中心",
    subtitle: "每个账号拥有独立 SQLite 数据库，可随时一键切换或重置演示数据",
    maxWidth: 560,
    bodyHtml: "",
    footerHtml: `
      <button type="button" class="btn btn-ghost" id="btnResetDemos">${icon("rotateCcw", 14)} 重置 5 个示例账号</button>
      <button type="button" class="btn" data-done>完成</button>
    `,
    onMount(card, close) {
      renderContent(card, close);
      card.querySelector("[data-done]").addEventListener("click", close);
      card.querySelector("#btnResetDemos").addEventListener("click", () => {
        openConfirm({
          title: "重置全部内置测试账号？",
          message: "将把林然、苏晚、陈浩、周明和体验新用户恢复为初始演示数据（你新建的自定义账号会完整保留）。",
          confirmText: "立即重置",
          onConfirm: async () => {
            await api.resetDemos();
            await app.reloadAccounts();
            await app.refreshCurrentPage();
            showToast("全部内置测试账号已恢复初始状态");
          },
        });
      });
    },
  });
}

// ---------------------------------------------------------------------------
// 7. 全局命令面板 (Ctrl + K)
// ---------------------------------------------------------------------------
export function openCommandPalette(app) {
  const layer = document.getElementById("modalLayer");

  const items = [
    // 快速动作
    {
      group: "快捷操作",
      title: "记一笔运动",
      sub: "原地滑出记录抽屉",
      iconName: "activity",
      keywords: "workout yundong run 运动 跑步 记录",
      run: () => openQuickLogDrawer(app, { tab: "workout" }),
    },
    {
      group: "快捷操作",
      title: "记一笔饮食",
      sub: "支持四餐与 0 kcal 饮品",
      iconName: "utensils",
      keywords: "meal yinshi food 饮食 吃饭 热量",
      run: () => openQuickLogDrawer(app, { tab: "meal" }),
    },
    {
      group: "快捷操作",
      title: "记录今日体重",
      sub: "自动更新趋势与 BMI",
      iconName: "scale",
      keywords: "weight tizhong 体重 称重",
      run: () => openQuickLogDrawer(app, { tab: "weight" }),
    },
    {
      group: "快捷操作",
      title: app.theme === "stone" ? "切换为夜间模式（静谧深空暗黑）" : "切换为白昼模式（暖石极简）",
      sub: "方案 A ↔ 方案 C 实时切换",
      iconName: app.theme === "stone" ? "moon" : "sun",
      keywords: "theme dark light stone obsidian 主题 白天 夜间 黑夜 暗黑",
      run: () => app.setTheme(app.theme === "stone" ? "obsidian" : "stone"),
    },
    // 页面跳转
    ...app.navItems.map((nav) => ({
      group: "页面导航",
      title: `前往 · ${nav.label}`,
      sub: `快捷键 Alt+${nav.shortcut}`,
      iconName: nav.icon,
      keywords: `${nav.label} ${nav.id}`,
      run: () => app.navigate(nav.id),
    })),
    // 账号切换
    ...(app.accounts || []).map((acc) => ({
      group: "切换测试账号",
      title: `${acc.name} · ${acc.tag}`,
      sub: acc.subtitle,
      iconName: "users",
      keywords: `${acc.name} ${acc.tag} ${acc.id} account 账号 切换`,
      run: () => app.switchAccount(acc.id),
    })),
  ];

  layer.innerHTML = `
    <div class="modal-card cmd-modal" role="dialog" aria-modal="true">
      <div class="cmd-input-row">
        <span class="subtle" style="display:inline-flex;">${icon("search", 17)}</span>
        <input class="cmd-input" id="cmdInput" placeholder="输入关键词：切账号、记运动、换白昼/夜间主题、跳页面…" autocomplete="off" />
        <kbd class="kbd">Esc</kbd>
      </div>
      <div class="cmd-list" id="cmdList"></div>
      <div class="cmd-footer">
        <span>↑↓ 选择 · Enter 执行</span>
        <span>${fmtNum(items.length)} 项可用指令</span>
      </div>
    </div>
  `;
  layer.classList.add("open");
  layer.setAttribute("aria-hidden", "false");
  layer.onclick = (e) => {
    if (e.target === layer) closeModal();
  };

  const input = layer.querySelector("#cmdInput");
  const listEl = layer.querySelector("#cmdList");
  let filtered = items;
  let sel = 0;

  function render() {
    if (!filtered.length) {
      listEl.innerHTML = `<div class="empty-state" style="padding:26px;"><div class="empty-state-desc">没有匹配的指令，换个词试试</div></div>`;
      return;
    }
    let lastGroup = "";
    listEl.innerHTML = filtered
      .map((item, idx) => {
        const groupHdr =
          item.group !== lastGroup
            ? `<div class="cmd-group-label">${escapeHtml(item.group)}</div>`
            : "";
        lastGroup = item.group;
        return `
          ${groupHdr}
          <button type="button" class="cmd-item ${idx === sel ? "selected" : ""}" data-idx="${idx}">
            <span class="cmd-item-left">
              <span style="display:inline-flex;opacity:0.8;">${icon(item.iconName, 15)}</span>
              <span>${escapeHtml(item.title)}</span>
            </span>
            <span class="cmd-item-sub">${escapeHtml(item.sub)}</span>
          </button>
        `;
      })
      .join("");

    listEl.querySelectorAll(".cmd-item").forEach((btn) => {
      btn.addEventListener("click", () => execute(Number(btn.dataset.idx)));
    });
  }

  function execute(idx) {
    const target = filtered[idx];
    if (!target) return;
    closeModal();
    target.run();
  }

  input.addEventListener("input", () => {
    const q = input.value.trim().toLowerCase();
    filtered = q
      ? items.filter(
          (i) =>
            i.title.toLowerCase().includes(q) ||
            i.sub.toLowerCase().includes(q) ||
            i.keywords.toLowerCase().includes(q)
        )
      : items;
    sel = 0;
    render();
  });

  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      sel = filtered.length ? (sel + 1) % filtered.length : 0;
      render();
      listEl.querySelector(".cmd-item.selected")?.scrollIntoView({ block: "nearest" });
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      sel = filtered.length ? (sel - 1 + filtered.length) % filtered.length : 0;
      render();
      listEl.querySelector(".cmd-item.selected")?.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") {
      e.preventDefault();
      execute(sel);
    }
  });

  render();
  requestAnimationFrame(() => input.focus());
}
