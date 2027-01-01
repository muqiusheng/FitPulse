/**
 * FitPulse 前端应用主控制器：
 * - 管理当前页面、双主题状态（暖石白昼 stone ↔ 静谧深空暗黑 obsidian）
 * - 管理本地测试账号切换与全局快捷键（Ctrl+K、Alt+1..6、Esc）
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
    id: "glacier",
    name: "晴空冰川",
    tag: "推荐 · 清透白昼",
    swatchBg: "linear-gradient(135deg, #E0F2FE 0%, #ECFEFF 55%, #D1FAE5 100%)",
    swatchAccent: "#06B6D4",
    isDark: false,
  },
  {
    id: "mint",
    name: "晨露薄荷",
    tag: "森氧白昼",
    swatchBg: "linear-gradient(135deg, #DCFCE7 0%, #ECFDF5 60%, #CCFBF1 100%)",
    swatchAccent: "#10B981",
    isDark: false,
  },
  {
    id: "sunrise",
    name: "暖阳西柚",
    tag: "元气白昼",
    swatchBg: "linear-gradient(135deg, #FFE4E6 0%, #FFEDD5 60%, #FEF3C7 100%)",
    swatchAccent: "#F97316",
    isDark: false,
  },
  {
    id: "aurora",
    name: "极光深空",
    tag: "炫彩夜间",
    swatchBg: "linear-gradient(135deg, #0F172A 0%, #1E293B 55%, #164E63 100%)",
    swatchAccent: "#22D3EE",
    isDark: true,
  },
  {
    id: "obsidian",
    name: "静谧曜黑",
    tag: "极简夜间",
    swatchBg: "linear-gradient(135deg, #111318 0%, #1F242D 100%)",
    swatchAccent: "#34D399",
    isDark: true,
  },
];

class FitPulseApp {
  constructor() {
    this.navItems = NAV_ITEMS;
    this.themes = THEMES;
    this.currentPage = "home";
    this.theme = document.documentElement.getAttribute("data-theme") || "glacier";
    this.today = new Date().toISOString().slice(0, 10);
    this.accounts = [];
    this.activeAccount = null;
    this._renderToken = 0;
  }

  async init() {
    this.mountSidebarChrome();
    this.bindGlobalShortcuts();
    this.syncThemeButtons();

    try {
      const [meta] = await Promise.all([api.meta(), this.reloadAccounts()]);
      if (meta?.today) this.today = meta.today;
      await this.navigate("home");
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

    // 导航菜单（干净呈现图标与名称，不堆砌多余数字角标）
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

    // 账号弹窗、命令面板、训练计时器与数据导出中心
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

    // 5 套清透活力主题一键色珠调色盘
    const swatchesHost = document.getElementById("themeSwatches");
    if (swatchesHost) {
      swatchesHost.innerHTML = this.themes
        .map(
          (t) => `
          <button type="button" class="theme-swatch-btn" data-theme-choice="${t.id}"
            title="${escapeHtml(t.name)}（${escapeHtml(t.tag)}）"
            style="--swatch-bg:${t.swatchBg};--swatch-accent:${t.swatchAccent};">
            <span class="theme-swatch-dot"></span>
          </button>`
        )
        .join("");

      swatchesHost.querySelectorAll("[data-theme-choice]").forEach((btn) => {
        btn.addEventListener("click", () => {
          this.setTheme(btn.dataset.themeChoice);
          const picked = this.themes.find((t) => t.id === btn.dataset.themeChoice);
          if (picked) showToast(`已切换为「${picked.name}」主题`, { tone: "info", duration: 2200 });
        });
      });
    }

    // 原生无边框桌面窗口控制（仅桌面壳环境显示并绑定）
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
        if (e.detail >= 2) return; // 留给双击最大化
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

    // 窗口尺寸变化时轻量重绘当前页图表
    let resizeTimer = null;
    window.addEventListener("resize", () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => {
        if (["home", "weights", "analytics"].includes(this.currentPage)) {
          this.refreshCurrentPage();
        }
      }, 180);
    });
  }

  setTheme(theme) {
    const found = this.themes.find((t) => t.id === theme) || this.themes[0];
    this.theme = found.id;
    document.documentElement.setAttribute("data-theme", found.id);
    try {
      localStorage.setItem("fitpulse-theme-v2", found.id);
    } catch {
      // 忽略隐私模式存储限制
    }
    this.syncThemeButtons();
    window.dispatchEvent(new CustomEvent("fitpulse:theme-change", { detail: { theme: found.id } }));
  }

  syncThemeButtons() {
    const cur = this.themes.find((t) => t.id === this.theme) || this.themes[0];
    const lbl = document.getElementById("themeCurLabel");
    if (lbl) lbl.textContent = cur.name;
    document.querySelectorAll("[data-theme-choice]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.themeChoice === this.theme);
    });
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
    await this.refreshCurrentPage({ animate: false });
    showToast(`已切换至「${res.account.name} · ${res.account.tag}」`);
  }

  async navigate(pageId) {
    const target = this.navItems.find((i) => i.id === pageId) || this.navItems[0];
    this.currentPage = target.id;
    document.querySelectorAll("[data-nav]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.nav === target.id);
    });
    const viewport = document.getElementById("mainViewport");
    if (viewport) viewport.scrollTo({ top: 0, behavior: "instant" });
    await this.refreshCurrentPage({ animate: true });
  }

  async refreshCurrentPage(options = {}) {
    const { animate = false } = options;
    const target = this.navItems.find((i) => i.id === this.currentPage) || this.navItems[0];
    const root = document.getElementById("pageRoot");
    const token = ++this._renderToken;
    try {
      await target.render(root, this);
      if (!animate) {
        root.querySelectorAll(".page-enter").forEach((el) => el.classList.remove("page-enter"));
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
