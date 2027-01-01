/**
 * FitPulse 前端应用主控制器：
 * - 管理当前页面、双主题状态（晨雾薄荷 mint ↔ 精密黑 obsidian）
 * - 管理本地测试账号切换、滚动稳定守卫与全局快捷键（Ctrl+K、Alt+1..6、Esc）
 */

import { api, escapeHtml } from "./api.js";
import {
  closeDrawer,
  closeModal,
  openAccountModal,
  openCommandPalette,
  openExportModal,
  openWorkoutTimerModal,
  showToast,
} from "./components.js";
import { icon } from "./icons.js";
import { renderAnalyticsPage } from "./pages/analytics.js";
import { renderHomePage } from "./pages/home.js";
import { renderMealsPage } from "./pages/meals.js";
import { renderProfilePage } from "./pages/profile.js";
import { renderWeightsPage } from "./pages/weights.js";
import { renderWorkoutsPage } from "./pages/workouts.js";

const NAV_ITEMS = [
  { id: "home", label: "概览", icon: "home", shortcut: "1", render: renderHomePage },
  { id: "workouts", label: "运动", icon: "activity", shortcut: "2", render: renderWorkoutsPage },
  { id: "meals", label: "饮食", icon: "utensils", shortcut: "3", render: renderMealsPage },
  { id: "weights", label: "体重", icon: "scale", shortcut: "4", render: renderWeightsPage },
  { id: "analytics", label: "趋势分析", icon: "chart", shortcut: "5", render: renderAnalyticsPage },
  { id: "profile", label: "档案与目标", icon: "user", shortcut: "6", render: renderProfilePage },
];

export const THEMES = [
  {
    id: "mint",
    name: "晨雾薄荷",
    tag: "浅色 · 清透森氧",
    swatchBg: "linear-gradient(135deg, #E2F8EE 0%, #F4FCF9 55%, #D1FAE5 100%)",
    swatchAccent: "#10B981",
    isDark: false,
  },
  {
    id: "obsidian",
    name: "精密黑",
    tag: "深色 · 精密暗黑",
    swatchBg: "linear-gradient(135deg, #0D0F13 0%, #1B2028 100%)",
    swatchAccent: "#34D399",
    isDark: true,
  },
];

class FitPulseApp {
  constructor() {
    this.navItems = NAV_ITEMS;
    this.themes = THEMES;
    this.currentPage = "home";
    const attrTheme = document.documentElement.getAttribute("data-theme");
    this.theme = attrTheme === "obsidian" ? "obsidian" : "mint";
    this.today = new Date().toISOString().slice(0, 10);
    this.accounts = [];
    this.activeAccount = null;
    this._renderToken = 0;
    this._lastWindowWidth = window.innerWidth;
  }

  async init() {
    this.mountSidebarChrome();
    this.bindGlobalShortcuts();
    this.bindScrollGuard();
    this.syncThemeButtons();
    this.syncDesktopBackground();

    try {
      const [meta] = await Promise.all([api.meta(), this.reloadAccounts()]);
      if (meta?.today) this.today = meta.today;
      await this.navigate("home", { animate: false });
    } catch (err) {
      const root = document.getElementById("pageRoot");
      root.innerHTML = `
        <div class="card empty-state" style="margin-top:40px;">
          <div class="empty-state-title">无法连接到本地 FitPulse 服务</div>
          <div class="empty-state-desc">${escapeHtml(err.message || "请检查后端服务是否正常运行。")}</div>
        </div>
      `;
    }
  }

  mountSidebarChrome() {
    document.getElementById("sidebarAcctChevron").innerHTML = icon("chevronsUpDown", 14);
    document.getElementById("cmdSearchIcon").innerHTML = icon("search", 14);
    document.getElementById("iconSidebarTimer").innerHTML = icon("timer", 14);
    document.getElementById("iconSidebarExport").innerHTML = icon("download", 14);
    document.getElementById("iconSun").innerHTML = icon("sun", 14);
    document.getElementById("iconMoon").innerHTML = icon("moon", 14);

    const navList = document.getElementById("navList");
    navList.innerHTML = this.navItems
      .map(
        (item) => `
        <button type="button" class="nav-item" data-nav="${item.id}">
          <span class="nav-item-left">
            <span class="nav-item-icon">${icon(item.icon, 16)}</span>
            <span>${escapeHtml(item.label)}</span>
          </span>
        </button>`
      )
      .join("");

    navList.querySelectorAll("[data-nav]").forEach((btn) => {
      btn.addEventListener("click", () => this.navigate(btn.dataset.nav));
    });

    document
      .getElementById("acctSwitcherBtn")
      .addEventListener("click", () => openAccountModal(this));
    document
      .getElementById("cmdTriggerBtn")
      .addEventListener("click", () => openCommandPalette(this));
    document
      .getElementById("sidebarTimerBtn")
      .addEventListener("click", () => openWorkoutTimerModal(this));
    document
      .getElementById("sidebarExportBtn")
      .addEventListener("click", () => openExportModal(this));

    // 双主题切换（晨雾薄荷 mint ↔ 精密黑 obsidian）
    document.querySelectorAll("[data-theme-choice]").forEach((btn) => {
      btn.addEventListener("click", () => this.setTheme(btn.dataset.themeChoice));
    });

    this.mountDesktopWindowControls();
  }

  mountDesktopWindowControls() {
    const minBtn = document.getElementById("winBtnMin");
    const maxBtn = document.getElementById("winBtnMax");
    const closeBtn = document.getElementById("winBtnClose");
    const dragZone = document.getElementById("desktopDragZone");
    const brandBar = document.querySelector(".brand");
    if (!minBtn || !maxBtn || !closeBtn) return;

    const syncMaxIcon = () => {
      const isMax = document.documentElement.getAttribute("data-maximized") === "true";
      maxBtn.innerHTML = icon(isMax ? "winRestore" : "winMax", 13);
      maxBtn.title = isMax ? "向下还原" : "最大化";
      this.syncDesktopBackground();
    };

    minBtn.innerHTML = icon("winMin", 13);
    closeBtn.innerHTML = icon("x", 14);
    syncMaxIcon();

    minBtn.addEventListener("click", () => window.fitpulseDesktop?.minimize?.());
    maxBtn.addEventListener("click", () => window.fitpulseDesktop?.toggleMaximize?.());
    closeBtn.addEventListener("click", () => window.fitpulseDesktop?.close?.());

    const bindDrag = (el) => {
      if (!el) return;
      el.addEventListener("mousedown", (e) => {
        if (e.button !== 0) return;
        if (e.detail >= 2) return;
        if (e.target.closest("button, input, select, a")) return;
        window.fitpulseDesktop?.startDrag?.();
      });
      el.addEventListener("dblclick", (e) => {
        if (e.target.closest("button, input, select, a")) return;
        window.fitpulseDesktop?.toggleMaximize?.();
      });
    };
    bindDrag(dragZone);
    bindDrag(brandBar);

    window.addEventListener("fitpulse:window-state", syncMaxIcon);
  }

  bindScrollGuard() {
    const viewport = document.getElementById("mainViewport");
    if (!viewport) return;
    let scrollTimer = null;
    viewport.addEventListener(
      "scroll",
      () => {
        if (document.documentElement.dataset.scrolling !== "true") {
          document.documentElement.dataset.scrolling = "true";
          viewport.querySelector(".vitality-ring-stage")?.dispatchEvent(new Event("fitpulse:scrollstart"));
          // 滚轮滚动瞬间立即收起图表悬浮提示，杜绝图表悬停触发重排与视口乱跳
          document.querySelectorAll(".chart-tooltip.visible").forEach((el) => el.classList.remove("visible"));
          document.querySelectorAll(".hover-layer, .hover-band").forEach((el) => {
            el.style.display = "none";
          });
        }
        clearTimeout(scrollTimer);
        scrollTimer = setTimeout(() => {
          delete document.documentElement.dataset.scrolling;
        }, 160);
      },
      { passive: true }
    );
  }

  bindGlobalShortcuts() {
    window.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openCommandPalette(this);
        return;
      }
      if (e.key === "Escape") {
        closeDrawer();
        closeModal();
        return;
      }
      if (e.altKey && !e.ctrlKey && !e.metaKey) {
        const idx = Number(e.key) - 1;
        if (idx >= 0 && idx < this.navItems.length) {
          e.preventDefault();
          this.navigate(this.navItems[idx].id);
        }
      }
    });

    // 仅当窗口宽度发生实质变化（>=24px）时才重绘图表，防止滚动条微抖引发页面重刷乱跳
    let resizeTimer = null;
    window.addEventListener("resize", () => {
      const widthDelta = Math.abs(window.innerWidth - this._lastWindowWidth);
      if (widthDelta < 24) return;
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => {
        this._lastWindowWidth = window.innerWidth;
        if (this.currentPage === "home") {
          document.getElementById("homeWeightChart")?.dispatchEvent(new Event("fitpulse:resize"));
        } else if (["weights", "analytics"].includes(this.currentPage)) {
          this.refreshCurrentPage({ animate: false, preserveScroll: true });
        }
      }, 220);
    });
  }

  syncDesktopBackground() {
    window.fitpulseDesktop?.setDarkTheme?.(this.theme === "obsidian");
  }

  setTheme(theme) {
    const valid = theme === "obsidian" ? "obsidian" : "mint";
    this.theme = valid;
    document.documentElement.setAttribute("data-theme", valid);
    try {
      localStorage.setItem("fitpulse-theme-v3", valid);
    } catch {
      // 忽略隐私模式存储限制
    }
    this.syncThemeButtons();
    this.syncDesktopBackground();
    window.dispatchEvent(new CustomEvent("fitpulse:theme-change", { detail: { theme: valid } }));
  }

  syncThemeButtons() {
    document
      .getElementById("themeBtnMint")
      ?.classList.toggle("active", this.theme === "mint");
    document
      .getElementById("themeBtnObsidian")
      ?.classList.toggle("active", this.theme === "obsidian");
  }

  async reloadAccounts() {
    const res = await api.getAccounts();
    this.accounts = res.accounts || [];
    this.activeAccount =
      res.active || this.accounts.find((a) => a.id === res.active_id) || this.accounts[0] || null;
    this.updateSidebarAccount();
  }

  updateSidebarAccount() {
    const acc = this.activeAccount;
    if (!acc) return;
    document.getElementById("sidebarAvatar").textContent = acc.avatar_char;
    document.getElementById("sidebarAcctName").textContent = acc.name;
    document.getElementById("sidebarAcctTag").textContent = acc.tag;
  }

  async switchAccount(accountId) {
    const res = await api.switchAccount(accountId);
    await this.reloadAccounts();
    const viewport = document.getElementById("mainViewport");
    if (viewport) viewport.scrollTop = 0;
    await this.refreshCurrentPage({ animate: false, preserveScroll: false });
    showToast(`已切换至「${res.account.name} · ${res.account.tag}」`, { tone: "info" });
  }

  async navigate(pageId, { animate = true } = {}) {
    const target = this.navItems.find((i) => i.id === pageId) || this.navItems[0];
    this.currentPage = target.id;
    document.querySelectorAll("[data-nav]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.nav === target.id);
    });
    const viewport = document.getElementById("mainViewport");
    if (viewport) viewport.scrollTop = 0;
    await this.refreshCurrentPage({ animate, preserveScroll: false });
  }

  async refreshCurrentPage(options = {}) {
    const { animate = false, preserveScroll = true } = options;
    const target = this.navItems.find((i) => i.id === this.currentPage) || this.navItems[0];
    const root = document.getElementById("pageRoot");
    const viewport = document.getElementById("mainViewport");
    const savedScroll = preserveScroll && viewport ? viewport.scrollTop : 0;
    const token = ++this._renderToken;

    try {
      await target.render(root, this);
      if (token !== this._renderToken) return;
      if (!animate) {
        root.querySelectorAll(".page-enter").forEach((el) => el.classList.remove("page-enter"));
      }
      if (preserveScroll && viewport && savedScroll > 0) {
        viewport.scrollTop = savedScroll;
      }
    } catch (err) {
      if (token !== this._renderToken) return;
      root.innerHTML = `
        <div class="card empty-state" style="margin-top:24px;">
          <div class="empty-state-title">页面加载失败</div>
          <div class="empty-state-desc">${escapeHtml(err.message || "请重试")}</div>
          <button type="button" class="btn btn-sm" id="btnRetryPage" style="margin-top:8px;">重新加载</button>
        </div>
      `;
      root.querySelector("#btnRetryPage")?.addEventListener("click", () => this.refreshCurrentPage());
    }
  }
}

const app = new FitPulseApp();
window.__FITPULSE_APP__ = app;
app.init();
