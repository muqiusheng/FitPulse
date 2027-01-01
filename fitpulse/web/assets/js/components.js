/**
 * FitPulse 高级交互组件库：
 * - 滑动药丸分段控制 (SegmentedControl)
 * - 顶部居中轻盈胶囊轻提示（自适应双主题，支持 4 秒撤销）
 * - 居中磨砂 Modal & 确认弹窗（无多余副标题小字）
 * - 下方柔和上浮自适应快速记录弹窗（运动 / 饮食 / 体重三合一 + 编辑模式）
 * - 本地多账号切换与管理中心（清爽精简）
 * - 多格式数据导出中心（Excel / CSV / JSON / TXT / SQLite）
 * - 专注训练计时器 & HIIT 间歇节拍器（训练完一键入库）
 * - Ctrl+K 上方滑降式全局命令面板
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
  shiftIsoDate,
} from "./api.js";
import { icon } from "./icons.js";

let _activeModalCleanup = null;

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
// 2. 顶部居中轻盈胶囊轻提示（自适应双主题，告别笨重黑框与底部粗线）
// ---------------------------------------------------------------------------
export function showToast(message, options = {}) {
  const { undoLabel = null, onUndo = null, duration = 3600, tone = null } = options;
  const stack = document.getElementById("toastStack");
  if (!stack) return;

  // 限制同时堆叠最多 2 条，保持顶部干净通透
  while (stack.children.length >= 2) {
    stack.firstElementChild?.remove();
  }

  let resolvedTone = tone;
  if (!resolvedTone) {
    if (/失败|错误|不能|无效|请填写|请选择/.test(message)) resolvedTone = "warn";
    else if (/切换|恢复|打开/.test(message)) resolvedTone = "info";
    else resolvedTone = "success";
  }

  const iconName =
    resolvedTone === "warn" || resolvedTone === "danger"
      ? "alertCircle"
      : resolvedTone === "info"
        ? "info"
        : "checkCircle";

  const toast = document.createElement("div");
  toast.className = "toast";
  toast.innerHTML = `
    <span class="toast-badge ${resolvedTone}">${icon(iconName, 14)}</span>
    <span>${escapeHtml(message)}</span>
    ${undoLabel ? `<button type="button" class="toast-undo-btn">${escapeHtml(undoLabel)}</button>` : ""}
  `;

  let timer = null;
  const remove = () => {
    if (timer) clearTimeout(timer);
    toast.style.opacity = "0";
    toast.style.transform = "translateY(-10px) scale(0.96)";
    toast.style.transition = "all 180ms cubic-bezier(0.16, 1, 0.3, 1)";
    setTimeout(() => toast.remove(), 190);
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
  timer = setTimeout(remove, undoLabel ? Math.max(4200, duration) : duration);
}

// ---------------------------------------------------------------------------
// 3. 居中柔和上浮 Modal & 确认弹窗
// ---------------------------------------------------------------------------
export function openModal({
  title,
  iconName = "",
  bodyHtml = "",
  footerHtml = "",
  maxWidth = 520,
  topAligned = false,
  onMount = null,
  onClose = null,
}) {
  closeModal();
  const layer = document.getElementById("modalLayer");
  layer.classList.toggle("top-aligned", Boolean(topAligned));
  layer.innerHTML = `
    <div class="modal-card" style="max-width:${maxWidth}px;" role="dialog" aria-modal="true">
      <div class="modal-header">
        <div class="modal-title">
          ${iconName ? `<span class="card-title-icon">${icon(iconName, 15)}</span>` : ""}
          <span>${escapeHtml(title)}</span>
        </div>
        <button type="button" class="action-icon-btn" data-close-modal title="关闭 (Esc)">${icon("x", 16)}</button>
      </div>
      <div class="modal-body">${bodyHtml}</div>
      ${footerHtml ? `<div class="modal-footer">${footerHtml}</div>` : ""}
    </div>
  `;
  layer.classList.add("open");
  layer.setAttribute("aria-hidden", "false");
  _activeModalCleanup = typeof onClose === "function" ? onClose : null;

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
  if (typeof _activeModalCleanup === "function") {
    const fn = _activeModalCleanup;
    _activeModalCleanup = null;
    try {
      fn();
    } catch {
      // 忽略清理异常
    }
  }
  const layer = document.getElementById("modalLayer");
  if (!layer) return;
  layer.classList.remove("open", "top-aligned");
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
          showToast(err.message || "操作失败", { tone: "warn" });
        }
      });
    },
  });
}

// ---------------------------------------------------------------------------
// 4. 下方柔和上浮居中自适应弹窗（原侧边抽屉升级，无多余空白与侧边割裂感）
// ---------------------------------------------------------------------------
export function openDrawer({ title, iconName = "", bodyHtml = "", footerHtml = "", onMount = null }) {
  const layer = document.getElementById("drawerLayer");
  layer.innerHTML = `
    <div class="drawer-panel" role="dialog" aria-modal="true">
      <div class="sheet-handle" aria-hidden="true"></div>
      <div class="modal-header" style="padding-top:12px;">
        <div class="modal-title">
          ${iconName ? `<span class="card-title-icon">${icon(iconName, 15)}</span>` : ""}
          <span>${escapeHtml(title)}</span>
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
// 5. 原地快速记录弹窗（运动 / 饮食 / 体重三合一 + 编辑模式）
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
  const iconMap = { workout: "activity", meal: "utensils", weight: "scale" };

  let activeTab = workout ? "workout" : meal ? "meal" : weight ? "weight" : tab;

  openDrawer({
    title: isEdit ? titleMap[activeTab] : "快速记一笔",
    iconName: iconMap[activeTab] || "plus",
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
        const errBox =
          formHost.querySelector(`[data-err="${field}"]`) ||
          formHost.querySelector("[data-err='general']");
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
                <div class="field-label" style="margin-bottom:7px;">常用预设</div>
                <div class="chip-row">
                  ${WORKOUT_PRESETS.map(
                    (p, idx) =>
                      `<button type="button" class="quick-chip" data-preset="${idx}">+ ${escapeHtml(p.label)}</button>`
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
              <label class="field-label">消耗热量 <span class="field-hint" id="kcalHint">${manualKcal ? "已手动设定" : "自动估算"}</span></label>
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
          kmEl.placeholder = kindEl.value === "gym" ? "健身可留空" : "如 5.0";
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
            hintEl.textContent = "已应用预设";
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
                <div class="field-label" style="margin-bottom:7px;">常吃食物快填</div>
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
              <label class="field-label">摄入热量 <span class="field-hint">支持 0 kcal 饮品</span></label>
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
              <label class="field-label">体重数值 <span class="field-hint">建议晨起空腹</span></label>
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
// 6. 本地多账号切换与管理弹窗（精简无多余描述小字）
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
                <div style="display:flex;align-items:center;gap:8px;min-width:0;">
                  <strong style="font-size:14px;">${escapeHtml(acc.name)}</strong>
                  <span class="pill ${acc.id === activeId ? "pill-accent" : "pill-muted"}">${escapeHtml(acc.tag)}</span>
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

      <div style="margin-top:16px;padding-top:14px;border-top:1px solid var(--border);">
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
    iconName: "users",
    maxWidth: 520,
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
          message:
            "将把林然、苏晚、陈浩、周明和体验新用户恢复为初始演示数据（你新建的自定义账号会完整保留）。",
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
// 7. 多格式数据导出中心（Excel / CSV / JSON / TXT / SQLite）
// ---------------------------------------------------------------------------
const EXPORT_FORMATS = [
  { id: "xlsx", label: "Excel", ext: ".xlsx", icon: "fileSpreadsheet" },
  { id: "csv", label: "CSV", ext: ".csv/.zip", icon: "table" },
  { id: "json", label: "JSON", ext: ".json", icon: "fileCode" },
  { id: "txt", label: "文本报告", ext: ".txt", icon: "fileText" },
  { id: "sqlite", label: "SQLite", ext: ".db", icon: "database" },
];

const EXPORT_MODULES = [
  { id: "summary", label: "健康摘要" },
  { id: "profile", label: "档案与目标" },
  { id: "workouts", label: "运动记录" },
  { id: "meals", label: "饮食记录" },
  { id: "weights", label: "体重记录" },
  { id: "analytics", label: "统计分析汇总" },
];

export async function openExportModal(app, initialOptions = {}) {
  let meta = null;
  try {
    meta = await api.getExportMeta();
  } catch (err) {
    showToast(err.message || "无法读取导出信息", { tone: "warn" });
    return;
  }

  let selectedFmt = initialOptions.format || "xlsx";
  let rangeMode = initialOptions.start || initialOptions.end ? "custom" : "all";
  let customStart = initialOptions.start || shiftIsoDate(app.today, -29);
  let customEnd = initialOptions.end || app.today;
  const initialMods =
    Array.isArray(initialOptions.modules) && initialOptions.modules.length
      ? initialOptions.modules
      : EXPORT_MODULES.map((m) => m.id);
  const selectedModules = new Set(initialMods);
  const counts = meta.record_counts || {};

  openModal({
    title: "数据导出中心",
    iconName: "download",
    maxWidth: 580,
    bodyHtml: `
      <div style="display:flex;flex-direction:column;gap:16px;">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;padding:11px 14px;border-radius:var(--radius-md);background:var(--bg-surface-2);border:1px solid var(--border);flex-wrap:wrap;">
          <div style="display:flex;align-items:center;gap:8px;">
            <span class="pill pill-accent">${escapeHtml(meta.account_name || app.activeAccount?.name || "当前账号")}</span>
            <span class="subtle num" style="font-size:12px;">运动 ${fmtNum(counts.workouts || 0)} 条 · 饮食 ${fmtNum(counts.meals || 0)} 条 · 体重 ${fmtNum(counts.weights || 0)} 条</span>
          </div>
        </div>

        <div class="field">
          <div class="field-label">导出格式</div>
          <div class="export-format-grid" id="expFmtGrid">
            ${EXPORT_FORMATS.map(
              (f) => `
              <button type="button" class="export-fmt-btn ${f.id === selectedFmt ? "active" : ""}" data-fmt="${f.id}">
                <span>${icon(f.icon, 18)}</span>
                <span class="export-fmt-name">${escapeHtml(f.label)}</span>
                <span class="export-fmt-ext">${escapeHtml(f.ext)}</span>
              </button>`
            ).join("")}
          </div>
        </div>

        <div id="expFilterSection" style="display:flex;flex-direction:column;gap:14px;">
          <div class="field">
            <div class="field-label">时间范围</div>
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <div id="expRangeSeg"></div>
              <div id="expCustomDates" style="display:${rangeMode === "custom" ? "inline-flex" : "none"};align-items:center;gap:6px;">
                <input type="date" class="input input-sm num" id="expStart" max="${app.today}" value="${escapeHtml(customStart)}" style="width:136px;" />
                <span class="subtle">至</span>
                <input type="date" class="input input-sm num" id="expEnd" max="${app.today}" value="${escapeHtml(customEnd)}" style="width:136px;" />
              </div>
            </div>
          </div>

          <div class="field">
            <div class="field-label">导出模块</div>
            <div class="chip-row" id="expModChips">
              ${EXPORT_MODULES.map(
                (m) => `
                <button type="button" class="filter-chip ${selectedModules.has(m.id) ? "active" : ""}" data-mod="${m.id}">
                  ${escapeHtml(m.label)}
                </button>`
              ).join("")}
            </div>
          </div>
        </div>

        <div id="expSqliteNote" style="display:none;padding:10px 12px;border-radius:var(--radius-sm);background:var(--bg-surface-2);border:1px solid var(--border);font-size:12.5px;color:var(--text-2);">
          SQLite 模式将通过在线热备份导出当前账号的完整独立数据库文件（.db），包含全部表结构与历史记录。
        </div>

        <div id="expSavedBox"></div>
      </div>
    `,
    footerHtml: `
      <button type="button" class="btn btn-ghost" data-cancel>关闭</button>
      <button type="button" class="btn" id="btnExportSaveLocal">${icon("folderOpen", 14)} 保存到导出目录</button>
      <button type="button" class="btn btn-primary" id="btnExportDownload">${icon("download", 14)} 导出并另存为</button>
    `,
    onMount(card, close) {
      card.querySelector("[data-cancel]").addEventListener("click", close);

      const filterSec = card.querySelector("#expFilterSection");
      const sqliteNote = card.querySelector("#expSqliteNote");
      const customBox = card.querySelector("#expCustomDates");
      const savedBox = card.querySelector("#expSavedBox");

      function syncFormatUI() {
        const isSqlite = selectedFmt === "sqlite";
        filterSec.style.display = isSqlite ? "none" : "flex";
        sqliteNote.style.display = isSqlite ? "block" : "none";
      }
      syncFormatUI();

      card.querySelectorAll("[data-fmt]").forEach((btn) => {
        btn.addEventListener("click", () => {
          selectedFmt = btn.dataset.fmt;
          card.querySelectorAll("[data-fmt]").forEach((b) => b.classList.toggle("active", b === btn));
          syncFormatUI();
        });
      });

      card.querySelector("#expRangeSeg").appendChild(
        createSegmented(
          [
            { value: "all", label: "全部" },
            { value: "30d", label: "近 30 天" },
            { value: "7d", label: "近 7 天" },
            { value: "custom", label: "自定义" },
          ],
          rangeMode,
          (val) => {
            rangeMode = val;
            customBox.style.display = val === "custom" ? "inline-flex" : "none";
          }
        )
      );

      card.querySelectorAll("[data-mod]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const id = btn.dataset.mod;
          if (selectedModules.has(id)) {
            if (selectedModules.size <= 1) {
              showToast("请至少保留一个导出模块", { tone: "warn" });
              return;
            }
            selectedModules.delete(id);
            btn.classList.remove("active");
          } else {
            selectedModules.add(id);
            btn.classList.add("active");
          }
        });
      });

      function resolveExportParams() {
        let start = null;
        let end = null;
        if (selectedFmt !== "sqlite") {
          if (rangeMode === "7d") {
            start = shiftIsoDate(app.today, -6);
            end = app.today;
          } else if (rangeMode === "30d") {
            start = shiftIsoDate(app.today, -29);
            end = app.today;
          } else if (rangeMode === "custom") {
            start = card.querySelector("#expStart").value || null;
            end = card.querySelector("#expEnd").value || null;
            if (start && end && start > end) {
              showToast("开始日期不能晚于结束日期", { tone: "warn" });
              return null;
            }
          }
        }
        return {
          format: selectedFmt,
          start,
          end,
          modules: selectedFmt === "sqlite" ? undefined : Array.from(selectedModules),
        };
      }

      // 方式 1：先通过 fetch 安全校验与拉取二进制，再通过 Blob URL 另存为，绝不触发主帧导航白屏
      const dlBtn = card.querySelector("#btnExportDownload");
      dlBtn.addEventListener("click", async () => {
        const params = resolveExportParams();
        if (!params) return;
        const url = api.buildExportUrl({
          format: params.format,
          start: params.start,
          end: params.end,
          modules: params.modules ? params.modules.join(",") : null,
        });
        dlBtn.disabled = true;
        try {
          const resp = await fetch(url, { cache: "no-store" });
          if (!resp.ok) {
            let msg = `导出失败 (${resp.status})`;
            try {
              const errJson = await resp.json();
              if (errJson?.error?.message) msg = errJson.error.message;
            } catch {
              // 忽略非 JSON 错误体
            }
            showToast(msg, { tone: "warn" });
            return;
          }
          const blob = await resp.blob();
          const disp = resp.headers.get("Content-Disposition") || "";
          const utfMatch = disp.match(/filename\*=UTF-8''([^;]+)/i);
          const asciiMatch = disp.match(/filename="([^"]+)"/i);
          const extFallback =
            params.format === "sqlite"
              ? "db"
              : params.format === "csv" && params.modules && params.modules.length > 1
                ? "zip"
                : params.format;
          const filename = utfMatch
            ? decodeURIComponent(utfMatch[1])
            : asciiMatch
              ? asciiMatch[1]
              : `FitPulse_export.${extFallback}`;

          const objUrl = URL.createObjectURL(blob);
          const link = document.createElement("a");
          link.href = objUrl;
          link.download = filename;
          link.style.display = "none";
          document.body.appendChild(link);
          link.click();
          link.remove();
          setTimeout(() => URL.revokeObjectURL(objUrl), 5000);
          showToast(`已生成 ${filename}`, { tone: "success" });
        } catch (err) {
          showToast(err.message || "导出文件失败", { tone: "warn" });
        } finally {
          dlBtn.disabled = false;
        }
      });

      // 方式 2：一键保存到本地 exports 目录并可定位文件
      const saveBtn = card.querySelector("#btnExportSaveLocal");
      saveBtn.addEventListener("click", async () => {
        const params = resolveExportParams();
        if (!params) return;
        saveBtn.disabled = true;
        try {
          const res = await api.saveExport(params);
          const kb = Math.max(1, Math.round((res.size_bytes || 0) / 1024));
          savedBox.innerHTML = `
            <div class="export-result-box">
              <div style="min-width:0;">
                <div style="font-size:13px;font-weight:600;color:var(--accent);">已保存 ${escapeHtml(res.filename)} (${kb} KB)</div>
                <div class="subtle mono" style="font-size:11px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(res.path)}</div>
              </div>
              <button type="button" class="btn btn-sm" id="btnRevealExport">${icon("folderOpen", 13)} 打开位置</button>
            </div>
          `;
          savedBox.querySelector("#btnRevealExport")?.addEventListener("click", async () => {
            try {
              await api.revealExport(res.filename);
              showToast("已在资源管理器中打开文件位置", { tone: "info" });
            } catch (err) {
              showToast(err.message || "无法打开导出目录", { tone: "warn" });
            }
          });
          showToast(`已导出 ${res.filename}`);
        } catch (err) {
          showToast(err.message || "导出失败", { tone: "warn" });
        } finally {
          saveBtn.disabled = false;
        }
      });
    },
  });
}

// ---------------------------------------------------------------------------
// 8. 趣味新功能：专注训练计时器 & HIIT 间歇节拍器（训练后一键入库）
// ---------------------------------------------------------------------------
function playSoftBeep(freq = 660, durationMs = 120) {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.value = freq;
    gain.gain.setValueAtTime(0.08, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + durationMs / 1000);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + durationMs / 1000 + 0.02);
    setTimeout(() => ctx.close(), durationMs + 120);
  } catch {
    // 忽略浏览器音频策略限制
  }
}

export function openWorkoutTimerModal(app) {
  let mode = "stopwatch"; // stopwatch | hiit
  let kind = "gym";
  let running = false;
  let muted = false;
  let elapsedSec = 0; // 累计有效运动秒数
  let timerId = null;

  // HIIT 参数
  let workSec = 40;
  let restSec = 20;
  let totalRounds = 6;
  let curRound = 1;
  let phase = "work"; // work | rest | done
  let phaseLeft = workSec;

  const stopTick = () => {
    if (timerId) {
      clearInterval(timerId);
      timerId = null;
    }
    running = false;
  };

  openModal({
    title: "专注训练计时器",
    iconName: "timer",
    maxWidth: 470,
    onClose: stopTick,
    bodyHtml: `
      <div style="display:flex;flex-direction:column;gap:14px;">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;">
          <div id="tmModeSeg"></div>
          <div style="display:flex;align-items:center;gap:6px;">
            <select class="select input-sm" id="tmKind" style="width:94px;">
              ${Object.entries(KIND_LABELS)
                .map(([k, lbl]) => `<option value="${k}" ${k === kind ? "selected" : ""}>${lbl}</option>`)
                .join("")}
            </select>
            <button type="button" class="action-icon-btn" id="tmMuteBtn" title="声音开关">${icon("volume2", 16)}</button>
          </div>
        </div>

        <div id="tmHiitConfig" style="display:none;">
          <div class="grid-3" style="gap:8px;">
            <div class="field">
              <label class="field-label">训练 (秒)</label>
              <input type="number" class="input input-sm num" id="tmWorkSec" min="5" max="300" value="${workSec}" />
            </div>
            <div class="field">
              <label class="field-label">休息 (秒)</label>
              <input type="number" class="input input-sm num" id="tmRestSec" min="5" max="180" value="${restSec}" />
            </div>
            <div class="field">
              <label class="field-label">组数</label>
              <input type="number" class="input input-sm num" id="tmRounds" min="1" max="30" value="${totalRounds}" />
            </div>
          </div>
        </div>

        <div class="timer-stage">
          <div class="timer-ring-box">
            <svg viewBox="0 0 200 200" width="204" height="204">
              <circle cx="100" cy="100" r="86" fill="none" stroke="var(--bg-subtle)" stroke-width="10" />
              <circle id="tmRingArc" cx="100" cy="100" r="86" fill="none" stroke="var(--accent)" stroke-width="10"
                stroke-linecap="round" transform="rotate(-90 100 100)"
                stroke-dasharray="540.35" stroke-dashoffset="540.35"
                style="transition:stroke-dashoffset 250ms linear, stroke 200ms ease;" />
            </svg>
            <div class="timer-center">
              <span class="timer-phase" id="tmPhaseText">准备开始</span>
              <span class="timer-digits num" id="tmDigits">00:00</span>
              <span class="subtle num" style="font-size:12px;" id="tmKcalText">预估消耗 0 kcal</span>
            </div>
          </div>

          <div class="timer-controls">
            <button type="button" class="btn btn-ghost" id="tmResetBtn">${icon("rotateCcw", 14)} 重置</button>
            <button type="button" class="btn btn-primary" id="tmToggleBtn" style="min-width:116px;">${icon("play", 14)} 开始训练</button>
          </div>
        </div>
      </div>
    `,
    footerHtml: `
      <button type="button" class="btn btn-ghost" data-cancel>关闭</button>
      <button type="button" class="btn btn-primary" id="tmSaveWorkout" disabled>${icon("check", 14)} 保存为今日运动</button>
    `,
    onMount(card, close) {
      card.querySelector("[data-cancel]").addEventListener("click", close);

      const hiitCfg = card.querySelector("#tmHiitConfig");
      const digitsEl = card.querySelector("#tmDigits");
      const phaseEl = card.querySelector("#tmPhaseText");
      const kcalEl = card.querySelector("#tmKcalText");
      const ringArc = card.querySelector("#tmRingArc");
      const toggleBtn = card.querySelector("#tmToggleBtn");
      const resetBtn = card.querySelector("#tmResetBtn");
      const saveBtn = card.querySelector("#tmSaveWorkout");
      const muteBtn = card.querySelector("#tmMuteBtn");
      const kindSel = card.querySelector("#tmKind");
      const C = 2 * Math.PI * 86;

      function fmtClock(sec) {
        const m = Math.floor(sec / 60);
        const s = sec % 60;
        return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
      }

      function renderTimerUI() {
        const estMinutes = elapsedSec > 0 ? Math.max(1, Math.round(elapsedSec / 60)) : 0;
        const estKcal = estimateWorkoutKcal(kind, elapsedSec / 60);
        kcalEl.textContent = `累计 ${fmtClock(elapsedSec)} · 约 ${fmtNum(estKcal)} kcal`;
        saveBtn.disabled = elapsedSec < 10;

        if (mode === "stopwatch") {
          digitsEl.textContent = fmtClock(elapsedSec);
          phaseEl.textContent = running ? "训练进行中" : elapsedSec > 0 ? "已暂停" : "自由计时";
          phaseEl.style.color = "var(--accent)";
          ringArc.setAttribute("stroke", "var(--accent)");
          const frac = (elapsedSec % 60) / 60;
          ringArc.setAttribute("stroke-dashoffset", (C * (1 - frac)).toFixed(2));
        } else {
          digitsEl.textContent = fmtClock(phaseLeft);
          const totalSpan = phase === "work" ? workSec : restSec;
          const frac = totalSpan > 0 ? phaseLeft / totalSpan : 0;
          ringArc.setAttribute("stroke-dashoffset", (C * (1 - frac)).toFixed(2));
          if (phase === "done") {
            phaseEl.textContent = `全部 ${totalRounds} 组已完成`;
            phaseEl.style.color = "var(--accent)";
            ringArc.setAttribute("stroke", "var(--accent)");
          } else if (phase === "work") {
            phaseEl.textContent = `高强度训练 · 第 ${curRound}/${totalRounds} 组`;
            phaseEl.style.color = "var(--accent)";
            ringArc.setAttribute("stroke", "var(--accent)");
          } else {
            phaseEl.textContent = `组间休息 · 第 ${curRound}/${totalRounds} 组`;
            phaseEl.style.color = "var(--info)";
            ringArc.setAttribute("stroke", "var(--info)");
          }
        }
        toggleBtn.innerHTML = running
          ? `${icon("pause", 14)} 暂停`
          : `${icon("play", 14)} ${elapsedSec > 0 ? "继续" : "开始训练"}`;
      }

      function resetAll() {
        stopTick();
        workSec = Math.max(5, Number(card.querySelector("#tmWorkSec").value) || 40);
        restSec = Math.max(5, Number(card.querySelector("#tmRestSec").value) || 20);
        totalRounds = Math.max(1, Number(card.querySelector("#tmRounds").value) || 6);
        elapsedSec = 0;
        curRound = 1;
        phase = "work";
        phaseLeft = workSec;
        renderTimerUI();
      }

      function tick() {
        if (mode === "stopwatch") {
          elapsedSec += 1;
        } else {
          if (phase === "done") {
            stopTick();
            renderTimerUI();
            return;
          }
          if (phase === "work") elapsedSec += 1;
          phaseLeft -= 1;
          if (phaseLeft <= 0) {
            if (phase === "work") {
              if (curRound >= totalRounds) {
                phase = "done";
                phaseLeft = 0;
                stopTick();
                if (!muted) playSoftBeep(880, 260);
              } else {
                phase = "rest";
                phaseLeft = restSec;
                if (!muted) playSoftBeep(520, 150);
              }
            } else {
              curRound += 1;
              phase = "work";
              phaseLeft = workSec;
              if (!muted) playSoftBeep(780, 160);
            }
          }
        }
        renderTimerUI();
      }

      card.querySelector("#tmModeSeg").appendChild(
        createSegmented(
          [
            { value: "stopwatch", label: "自由计时" },
            { value: "hiit", label: "HIIT 间歇" },
          ],
          mode,
          (val) => {
            mode = val;
            hiitCfg.style.display = val === "hiit" ? "block" : "none";
            resetAll();
          }
        )
      );

      kindSel.addEventListener("change", () => {
        kind = kindSel.value;
        renderTimerUI();
      });

      muteBtn.addEventListener("click", () => {
        muted = !muted;
        muteBtn.innerHTML = icon(muted ? "volumeX" : "volume2", 16);
      });

      ["tmWorkSec", "tmRestSec", "tmRounds"].forEach((id) => {
        card.querySelector(`#${id}`).addEventListener("change", () => {
          if (!running && elapsedSec === 0) resetAll();
        });
      });

      toggleBtn.addEventListener("click", () => {
        if (running) {
          stopTick();
        } else {
          if (mode === "hiit" && phase === "done") resetAll();
          running = true;
          if (!muted) playSoftBeep(740, 110);
          timerId = setInterval(tick, 1000);
        }
        renderTimerUI();
      });

      resetBtn.addEventListener("click", resetAll);

      saveBtn.addEventListener("click", async () => {
        stopTick();
        const mins = Math.max(1, Math.round(elapsedSec / 60));
        const kcal = Math.max(1, estimateWorkoutKcal(kind, mins));
        saveBtn.disabled = true;
        try {
          await api.addWorkout({
            day: app.today,
            kind,
            minutes: mins,
            km: null,
            kcal,
          });
          showToast(`已记录今日 ${KIND_LABELS[kind]} ${mins} 分钟 · 约 ${kcal} kcal`);
          close();
          await app.refreshCurrentPage();
        } catch (err) {
          showToast(err.message || "保存运动记录失败", { tone: "warn" });
          saveBtn.disabled = false;
        }
      });

      renderTimerUI();
    },
  });
}

// ---------------------------------------------------------------------------
// 9. 全局命令面板 (Ctrl + K，自上方轻盈滑降)
// ---------------------------------------------------------------------------
export function openCommandPalette(app) {
  closeModal();
  const layer = document.getElementById("modalLayer");
  layer.classList.add("top-aligned");

  const items = [
    {
      group: "快捷操作",
      title: "记一笔运动",
      sub: "快速新增运动",
      iconName: "activity",
      keywords: "workout yundong run 运动 跑步 记录",
      run: () => openQuickLogDrawer(app, { tab: "workout" }),
    },
    {
      group: "快捷操作",
      title: "记一笔饮食",
      sub: "四餐与饮品",
      iconName: "utensils",
      keywords: "meal yinshi food 饮食 吃饭 热量",
      run: () => openQuickLogDrawer(app, { tab: "meal" }),
    },
    {
      group: "快捷操作",
      title: "记录今日体重",
      sub: "更新体重与 BMI",
      iconName: "scale",
      keywords: "weight tizhong 体重 称重",
      run: () => openQuickLogDrawer(app, { tab: "weight" }),
    },
    {
      group: "快捷操作",
      title: "打开专注训练计时器",
      sub: "自由计时 / HIIT 间歇",
      iconName: "timer",
      keywords: "timer hiit 计时 训练 间歇",
      run: () => openWorkoutTimerModal(app),
    },
    {
      group: "快捷操作",
      title: "导出健康数据",
      sub: "Excel / CSV / JSON / TXT / SQLite",
      iconName: "download",
      keywords: "export csv excel xlsx json txt sqlite 导出 备份",
      run: () => openExportModal(app),
    },
    {
      group: "快捷操作",
      title: app.theme === "mint" ? "切换为精密黑（深色）" : "切换为晨雾薄荷（浅色）",
      sub: "晨雾薄荷 ↔ 精密黑",
      iconName: app.theme === "mint" ? "moon" : "sun",
      keywords: "theme dark light mint obsidian 主题 白天 夜间 薄荷 精密黑 深色 浅色",
      run: () => app.setTheme(app.theme === "mint" ? "obsidian" : "mint"),
    },
    ...app.navItems.map((nav) => ({
      group: "页面导航",
      title: `前往 · ${nav.label}`,
      sub: `Alt+${nav.shortcut}`,
      iconName: nav.icon,
      keywords: `${nav.label} ${nav.id}`,
      run: () => app.navigate(nav.id),
    })),
    ...(app.accounts || []).map((acc) => ({
      group: "切换账号",
      title: acc.name,
      sub: acc.tag,
      iconName: "users",
      keywords: `${acc.name} ${acc.tag} ${acc.id} account 账号 切换`,
      run: () => app.switchAccount(acc.id),
    })),
  ];

  layer.innerHTML = `
    <div class="modal-card cmd-modal" role="dialog" aria-modal="true">
      <div class="cmd-input-row">
        <span class="subtle" style="display:inline-flex;">${icon("search", 17)}</span>
        <input class="cmd-input" id="cmdInput" placeholder="输入关键词：切账号、导出数据、训练计时、记运动、换主题…" autocomplete="off" />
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
