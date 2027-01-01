/**
 * 档案与目标页（Profile & Goals）：
 * - 精准 4 区间 BMI 标尺指针（偏瘦 / 正常 / 超重 / 肥胖 / 待建档）
 * - 个人基本信息表单（新账号首次建档无体重时平滑引导填写今日体重）
 * - 三类健身目标设置（可独立开启/关闭，清晰呈现基线体重与达成进度）
 * - 外观主题与本地测试账号快捷入口
 */

import { api, bmiCategory, escapeHtml, fmtKg, fmtNum, fmtPace } from "../api.js";
import { openAccountModal, openConfirm, openExportModal, showToast } from "../components.js";
import { icon } from "../icons.js";

export async function renderProfilePage(root, app) {
  const [data, expMeta] = await Promise.all([
    api.getProfile(),
    api.getExportMeta().catch(() => null),
  ]);
  const { profile, has_weights: hasWeights, goals, progress } = data;
  const pr = data.personal_records || {};
  const badges = data.achievements || [];
  const unlockedCount = badges.filter((b) => b.unlocked).length;
  const bmi = profile?.bmi ?? null;
  const bmiInfo = bmiCategory(bmi);
  const needInitWeight = !profile && !hasWeights;
  const rec = expMeta?.record_counts || {};

  root.innerHTML = `
    <div class="page-enter" style="display:flex;flex-direction:column;gap:18px;">
      <header class="page-header">
        <div>
          <h1 class="page-title">档案与目标</h1>
        </div>
        <div class="header-actions">
          <button type="button" class="btn" id="btnProfileExport">${icon("download", 15)} 导出数据</button>
          <button type="button" class="btn" id="btnOpenAccounts">${icon("users", 15)} 切换 / 管理账号</button>
        </div>
      </header>

      <section class="card">
        <div class="card-head">
          <h2 class="card-title card-title-row">
            <span class="card-title-icon">${icon("heartPulse", 15)}</span>
            <span>身体质量指数（BMI）</span>
          </h2>
          <span class="pill pill-${bmiInfo.tone}">${escapeHtml(bmiInfo.label)}</span>
        </div>

        <div style="display:flex;align-items:baseline;gap:16px;flex-wrap:wrap;margin-bottom:14px;">
          <div class="num" style="font-size:34px;font-weight:700;letter-spacing:-0.03em;">
            ${bmi !== null ? bmi.toFixed(1) : "—"}
          </div>
          <div class="muted num" style="font-size:13px;">
            ${
              profile && profile.latest
                ? `身高 ${profile.height_cm.toFixed(0)} cm · 最新体重 ${fmtKg(profile.latest.kg)} kg（${profile.latest.day}）`
                : "填写身高并录入至少 1 条体重记录后，即可自动计算 BMI"
            }
          </div>
        </div>

        <div class="bmi-scale-wrap">
          <div class="bmi-track">
            <div class="bmi-seg under"></div>
            <div class="bmi-seg normal"></div>
            <div class="bmi-seg over"></div>
            <div class="bmi-seg obese"></div>
            ${bmi !== null ? `<div class="bmi-pointer" style="left:${bmiInfo.pct.toFixed(1)}%;"></div>` : ""}
          </div>
          <div class="bmi-labels num">
            <span>偏瘦 &lt; 18.5</span>
            <span>正常 18.5 – 23.9</span>
            <span>超重 24.0 – 27.9</span>
            <span>肥胖 ≥ 28.0</span>
          </div>
        </div>
      </section>

      <section class="grid-2">
        <article class="card">
          <div class="card-head">
            <h2 class="card-title card-title-row">
              <span class="card-title-icon info">${icon("user", 15)}</span>
              <span>个人基础档案</span>
            </h2>
          </div>

          <form id="profileForm" style="display:flex;flex-direction:column;gap:14px;" novalidate>
            <div class="form-grid">
              <div class="field">
                <label class="field-label">年龄</label>
                <div class="input-wrap">
                  <input class="input with-unit num" type="number" min="1" max="120" name="age" placeholder="如 24" value="${profile ? profile.age : ""}" />
                  <span class="input-unit">岁</span>
                </div>
                <div class="field-error" data-perr="age"></div>
              </div>

              <div class="field">
                <label class="field-label">身高</label>
                <div class="input-wrap">
                  <input class="input with-unit num" type="number" min="80" max="250" step="0.5" name="height_cm" placeholder="如 175" value="${profile ? profile.height_cm : ""}" />
                  <span class="input-unit">cm</span>
                </div>
                <div class="field-error" data-perr="height_cm"></div>
              </div>

              <div class="field form-span-2">
                <label class="field-label">健身目标说明</label>
                <input class="input" type="text" name="goal_text" placeholder="例如：科学减脂至 69kg，保持每周 4 次训练" value="${escapeHtml(profile?.goal_text || "")}" />
                <div class="field-error" data-perr="goal_text"></div>
              </div>

              <div class="field form-span-2">
                <label class="field-label">
                  <span>今日体重 ${needInitWeight ? "<span style='color:var(--accent);'>(首次建档必填)</span>" : "<span class='field-hint'>选填，填写则同步记录今日称重</span>"}</span>
                </label>
                <div class="input-wrap">
                  <input class="input with-unit num" type="number" min="20" max="300" step="0.1" name="today_kg" placeholder="${profile?.latest ? `当前最新 ${fmtKg(profile.latest.kg)} kg，可留空` : "例如 70.0"}" />
                  <span class="input-unit">kg</span>
                </div>
                <div class="field-error" data-perr="today_kg"></div>
              </div>
            </div>

            <div class="field-error" data-perr="general"></div>
            <div style="display:flex;justify-content:flex-end;">
              <button type="submit" class="btn btn-primary" id="btnSaveProfile">保存个人档案</button>
            </div>
          </form>
        </article>

        <article class="card">
          <div class="card-head">
            <h2 class="card-title card-title-row">
              <span class="card-title-icon warn">${icon("target", 15)}</span>
              <span>健身目标设置</span>
            </h2>
          </div>

          <form id="goalsForm" style="display:flex;flex-direction:column;gap:12px;" novalidate>
            <div class="switch-row">
              <div style="flex:1;">
                <div style="font-size:13.5px;font-weight:600;">目标体重</div>
                <div class="subtle num" style="font-size:12px;">
                  ${goals.baseline_kg !== null ? `起始基线 ${fmtKg(goals.baseline_kg)} kg · 当前进度 ${progress.weight_pct !== null ? `${progress.weight_pct.toFixed(1)}%` : "—"}` : "更改目标体重时将以当前最新体重为新基线"}
                </div>
              </div>
              <label class="toggle">
                <input type="checkbox" id="chkTargetKg" ${goals.target_kg !== null ? "checked" : ""} />
                <span class="toggle-track"></span>
              </label>
            </div>
            <div class="field" id="boxTargetKg" style="${goals.target_kg !== null ? "" : "display:none;"}">
              <div class="input-wrap">
                <input class="input with-unit num" type="number" min="20" max="300" step="0.1" name="target_kg" placeholder="例如 69.0" value="${goals.target_kg !== null ? goals.target_kg : ""}" />
                <span class="input-unit">kg</span>
              </div>
              <div class="field-error" data-gerr="target_kg"></div>
            </div>

            <div class="switch-row">
              <div style="flex:1;">
                <div style="font-size:13.5px;font-weight:600;">每周运动次数</div>
                <div class="subtle num" style="font-size:12px;">本周已完成 ${progress.week_count} 次训练</div>
              </div>
              <label class="toggle">
                <input type="checkbox" id="chkWeekly" ${goals.weekly_sessions !== null ? "checked" : ""} />
                <span class="toggle-track"></span>
              </label>
            </div>
            <div class="field" id="boxWeekly" style="${goals.weekly_sessions !== null ? "" : "display:none;"}">
              <div class="input-wrap">
                <input class="input with-unit num" type="number" min="1" max="21" step="1" name="weekly_sessions" placeholder="例如 4" value="${goals.weekly_sessions !== null ? goals.weekly_sessions : ""}" />
                <span class="input-unit">次/周</span>
              </div>
              <div class="field-error" data-gerr="weekly_sessions"></div>
            </div>

            <div class="switch-row">
              <div style="flex:1;">
                <div style="font-size:13.5px;font-weight:600;">每日热量摄入上限</div>
                <div class="subtle num" style="font-size:12px;">今日已摄入 ${progress.intake_kcal !== null ? `${fmtNum(progress.intake_kcal)} kcal` : "暂未记录"}</div>
              </div>
              <label class="toggle">
                <input type="checkbox" id="chkDailyKcal" ${goals.daily_kcal !== null ? "checked" : ""} />
                <span class="toggle-track"></span>
              </label>
            </div>
            <div class="field" id="boxDailyKcal" style="${goals.daily_kcal !== null ? "" : "display:none;"}">
              <div class="input-wrap">
                <input class="input with-unit num" type="number" min="500" max="10000" step="50" name="daily_kcal" placeholder="例如 1800" value="${goals.daily_kcal !== null ? goals.daily_kcal : ""}" />
                <span class="input-unit">kcal/天</span>
              </div>
              <div class="field-error" data-gerr="daily_kcal"></div>
            </div>

            <div class="field-error" data-gerr="general"></div>
            <div style="display:flex;justify-content:flex-end;margin-top:4px;">
              <button type="submit" class="btn btn-primary" id="btnSaveGoals">保存目标设置</button>
            </div>
          </form>
        </article>
      </section>

      <!-- 个人最佳纪录（PR）与健身成就徽章墙 -->
      <section class="card">
        <div class="card-head">
          <h2 class="card-title card-title-row">
            <span class="card-title-icon warn">${icon("trophy", 15)}</span>
            <span>个人最佳纪录与成就徽章</span>
          </h2>
          <span class="pill pill-accent num">已解锁 ${unlockedCount} / ${badges.length} · 历史累计 ${fmtNum(pr.all_time_workouts || 0)} 次训练</span>
        </div>

        <div class="pr-strip">
          <div class="pr-card">
            <span class="pr-lbl">${icon("gauge", 13)} 最快跑步配速</span>
            <span class="pr-val num">${pr.fastest_pace ? fmtPace(pr.fastest_pace.pace) : "—"}</span>
            <span class="pr-meta num">${pr.fastest_pace ? pr.fastest_pace.day : "待解锁"}</span>
          </div>
          <div class="pr-card">
            <span class="pr-lbl">${icon("route", 13)} 单次最远里程</span>
            <span class="pr-val num">${pr.longest_distance ? `${pr.longest_distance.km.toFixed(1)} km` : "—"}</span>
            <span class="pr-meta num">${pr.longest_distance ? `${pr.longest_distance.kind_label} · ${pr.longest_distance.day}` : "待解锁"}</span>
          </div>
          <div class="pr-card">
            <span class="pr-lbl">${icon("timer", 13)} 单次最长时长</span>
            <span class="pr-val num">${pr.longest_duration ? `${pr.longest_duration.minutes} 分钟` : "—"}</span>
            <span class="pr-meta num">${pr.longest_duration ? `${pr.longest_duration.kind_label} · ${pr.longest_duration.day}` : "待解锁"}</span>
          </div>
          <div class="pr-card">
            <span class="pr-lbl">${icon("flame", 13)} 单次最高消耗</span>
            <span class="pr-val num">${pr.highest_burn ? `${fmtNum(pr.highest_burn.kcal)} kcal` : "—"}</span>
            <span class="pr-meta num">${pr.highest_burn ? `${pr.highest_burn.kind_label} · ${pr.highest_burn.day}` : "待解锁"}</span>
          </div>
        </div>

        <div class="badge-grid">
          ${badges
            .map(
              (b) => `
              <div class="badge-card ${b.unlocked ? "unlocked" : ""}">
                <div class="badge-top">
                  <span class="badge-icon">${icon(b.icon || "award", 16)}</span>
                  <span class="pill ${b.unlocked ? "pill-accent" : "pill-muted"} num">${b.unlocked ? "已达成" : `${b.progress_pct}%`}</span>
                </div>
                <div>
                  <div class="badge-name">${escapeHtml(b.title)}</div>
                  <div class="badge-desc">${escapeHtml(b.desc)}</div>
                </div>
                <div style="margin-top:auto;display:flex;flex-direction:column;gap:4px;">
                  <div class="progress-track">
                    <div class="progress-fill" style="width:${b.progress_pct}%;"></div>
                  </div>
                  <div class="badge-prog-meta num">
                    <span>${escapeHtml(b.current_label)}</span>
                    <span>${escapeHtml(b.target_label)}</span>
                  </div>
                </div>
              </div>`
            )
            .join("")}
        </div>
      </section>

      <section class="card">
        <div class="card-head">
          <h2 class="card-title card-title-row">
            <span class="card-title-icon info">${icon("sun", 15)}</span>
            <span>外观主题（晨雾薄荷 / 精密黑）</span>
          </h2>
          <span class="pill pill-accent" id="profileThemeTag">${escapeHtml((app.themes || []).find((t) => t.id === app.theme)?.name || "晨雾薄荷")}</span>
        </div>
        <div class="grid-2" id="profileThemeGrid">
          ${(app.themes || [])
            .map(
              (t) => `
              <button type="button" class="export-fmt-btn ${t.id === app.theme ? "active" : ""}" data-profile-theme="${t.id}" style="flex-direction:row;justify-content:flex-start;padding:13px 16px;gap:12px;">
                <span style="width:42px;height:24px;border-radius:999px;background:${t.swatchBg};display:inline-grid;place-items:center;border:1px solid var(--border-strong);flex-shrink:0;">
                  <span style="width:10px;height:10px;border-radius:999px;background:${t.swatchAccent};box-shadow:0 0 0 1.5px rgba(255,255,255,0.85);"></span>
                </span>
                <span style="display:flex;flex-direction:column;align-items:flex-start;gap:2px;">
                  <span class="export-fmt-name">${escapeHtml(t.name)}</span>
                  <span class="export-fmt-ext">${escapeHtml(t.tag)}</span>
                </span>
              </button>`
            )
            .join("")}
        </div>
      </section>

      <section class="card">
        <div class="card-head">
          <h2 class="card-title card-title-row">
            <span class="card-title-icon">${icon("download", 15)}</span>
            <span>数据存储与多格式导出</span>
          </h2>
          <button type="button" class="btn btn-sm btn-primary" id="btnOpenExportCenter">${icon("download", 14)} 打开导出中心</button>
        </div>
        <div style="display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;">
          <div class="chip-row">
            <button type="button" class="quick-chip" data-quick-exp="xlsx">${icon("fileSpreadsheet", 13)} Excel (.xlsx)</button>
            <button type="button" class="quick-chip" data-quick-exp="csv">${icon("table", 13)} CSV (.csv/.zip)</button>
            <button type="button" class="quick-chip" data-quick-exp="json">${icon("fileCode", 13)} JSON (.json)</button>
            <button type="button" class="quick-chip" data-quick-exp="txt">${icon("fileText", 13)} 文本报告 (.txt)</button>
            <button type="button" class="quick-chip" data-quick-exp="sqlite">${icon("database", 13)} SQLite (.db)</button>
          </div>
          <span class="subtle num" style="font-size:12px;">
            当前账号：运动 ${fmtNum(rec.workouts || 0)} 条 · 饮食 ${fmtNum(rec.meals || 0)} 条 · 体重 ${fmtNum(rec.weights || 0)} 条
          </span>
        </div>
      </section>
    </div>
  `;

  root.querySelector("#btnOpenAccounts").addEventListener("click", () => openAccountModal(app));
  root.querySelector("#btnProfileExport").addEventListener("click", () => openExportModal(app));
  root.querySelector("#btnOpenExportCenter").addEventListener("click", () => openExportModal(app));
  root.querySelectorAll("[data-quick-exp]").forEach((btn) => {
    btn.addEventListener("click", () => openExportModal(app, { format: btn.dataset.quickExp }));
  });
  const syncProfileThemeUI = (id) => {
    root.querySelectorAll("[data-profile-theme]").forEach((b) =>
      b.classList.toggle("active", b.dataset.profileTheme === id)
    );
    const picked = (app.themes || []).find((t) => t.id === id);
    const tagEl = root.querySelector("#profileThemeTag");
    if (tagEl && picked) tagEl.textContent = picked.name;
  };
  root.querySelectorAll("[data-profile-theme]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.profileTheme;
      app.setTheme(id);
      syncProfileThemeUI(id);
      const picked = (app.themes || []).find((t) => t.id === id);
      if (picked) showToast(`已切换为「${picked.name}」主题`, { tone: "info", duration: 2200 });
    });
  });
  const themeGrid = root.querySelector("#profileThemeGrid");
  const onExternalThemeChange = (e) => {
    if (!themeGrid || !document.body.contains(themeGrid)) {
      window.removeEventListener("fitpulse:theme-change", onExternalThemeChange);
      return;
    }
    syncProfileThemeUI(e.detail?.theme || app.theme);
  };
  window.addEventListener("fitpulse:theme-change", onExternalThemeChange);

  // 目标开关联动
  const bindToggle = (chkId, boxId) => {
    const chk = root.querySelector(`#${chkId}`);
    const box = root.querySelector(`#${boxId}`);
    chk.addEventListener("change", () => {
      box.style.display = chk.checked ? "" : "none";
      if (chk.checked) box.querySelector("input")?.focus();
    });
  };
  bindToggle("chkTargetKg", "boxTargetKg");
  bindToggle("chkWeekly", "boxWeekly");
  bindToggle("chkDailyKcal", "boxDailyKcal");

  // 保存档案
  const profileForm = root.querySelector("#profileForm");
  profileForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    profileForm.querySelectorAll(".has-error").forEach((el) => el.classList.remove("has-error"));
    profileForm.querySelectorAll("[data-perr]").forEach((el) => (el.textContent = ""));

    const btn = root.querySelector("#btnSaveProfile");
    const todayKgRaw = profileForm.querySelector('[name="today_kg"]').value.trim();
    const payload = {
      age: profileForm.querySelector('[name="age"]').value,
      height_cm: profileForm.querySelector('[name="height_cm"]').value,
      goal_text: profileForm.querySelector('[name="goal_text"]').value,
      today_kg: todayKgRaw === "" ? null : todayKgRaw,
      replace_today_weight: false,
    };

    btn.disabled = true;
    try {
      await api.saveProfile(payload);
      showToast("个人档案已保存");
      await app.refreshCurrentPage();
    } catch (err) {
      if (err.code === "DUPLICATE_DAY") {
        openConfirm({
          title: "覆盖今日已有体重？",
          message: err.message,
          confirmText: "确认覆盖并保存档案",
          onConfirm: async () => {
            await api.saveProfile({ ...payload, replace_today_weight: true });
            showToast("个人档案与今日体重已同步更新");
            await app.refreshCurrentPage();
          },
        });
      } else {
        const field = err.field || "general";
        profileForm.querySelector(`[name="${field}"]`)?.classList.add("has-error");
        const box =
          profileForm.querySelector(`[data-perr="${field}"]`) ||
          profileForm.querySelector('[data-perr="general"]');
        if (box) box.textContent = err.message || "保存失败";
      }
    } finally {
      btn.disabled = false;
    }
  });

  // 保存目标
  const goalsForm = root.querySelector("#goalsForm");
  goalsForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    goalsForm.querySelectorAll(".has-error").forEach((el) => el.classList.remove("has-error"));
    goalsForm.querySelectorAll("[data-gerr]").forEach((el) => (el.textContent = ""));

    const btn = root.querySelector("#btnSaveGoals");
    const payload = {
      target_kg: root.querySelector("#chkTargetKg").checked
        ? goalsForm.querySelector('[name="target_kg"]').value
        : null,
      weekly_sessions: root.querySelector("#chkWeekly").checked
        ? goalsForm.querySelector('[name="weekly_sessions"]').value
        : null,
      daily_kcal: root.querySelector("#chkDailyKcal").checked
        ? goalsForm.querySelector('[name="daily_kcal"]').value
        : null,
    };

    btn.disabled = true;
    try {
      await api.saveGoals(payload);
      showToast("健身目标已更新");
      await app.refreshCurrentPage();
    } catch (err) {
      const field = err.field || "general";
      goalsForm.querySelector(`[name="${field}"]`)?.classList.add("has-error");
      const box =
        goalsForm.querySelector(`[data-gerr="${field}"]`) ||
        goalsForm.querySelector('[data-gerr="general"]');
      if (box) box.textContent = err.message || "目标保存失败";
    } finally {
      btn.disabled = false;
    }
  });
}
