/* ARIA-X v0.7.0 console — vanilla ES2020, no build step, zero CDN, DOM-safe. */
(() => {
  "use strict";

  // ------------------------------------------------------------------ state

  const STORAGE = {
    token: "aria-x.token",
    poll: "aria-x.poll",
    tab: "aria-x.tab",
    project: "aria-x.project",
    lang: "aria-x.lang",
    theme: "aria-x.theme",
    sidebar: "aria-x.sidebar",
    drawer: "aria-x.drawer",
  };

  const I18N = typeof window !== "undefined" && window.ARIA_X_I18N ? window.ARIA_X_I18N : null;

  function normalizeLang(raw) {
    if (I18N && typeof I18N.normalizeLanguage === "function") return I18N.normalizeLanguage(raw);
    const v = String(raw || "").trim().toLowerCase();
    if (v === "zh" || v.startsWith("zh-") || v.startsWith("zh_")) return "zh-CN";
    if (v === "ja" || v === "jp" || v.startsWith("ja-") || v.startsWith("ja_")) return "ja";
    return "en";
  }

  function detectInitialLang() {
    const saved = localStorage.getItem(STORAGE.lang);
    if (saved) return normalizeLang(saved);
    if (I18N && typeof I18N.detectBrowserLanguage === "function") {
      return normalizeLang(I18N.detectBrowserLanguage());
    }
    if (typeof navigator !== "undefined" && navigator) {
      const first = (Array.isArray(navigator.languages) && navigator.languages[0]) || navigator.language || "";
      if (first) return normalizeLang(first);
    }
    return "en";
  }

  const KIND_STYLE = {
    goal: { color: "#d97706", darkColor: "#fbbf24" },
    intent: { color: "#205cc4", darkColor: "#5b8ae1" },
    fact: { color: "#059669", darkColor: "#34d399" },
    finding: { color: "#e11d48", darkColor: "#fb7185" },
    hint: { color: "#7c3aed", darkColor: "#c084fc" },
    note: { color: "#64748b", darkColor: "#94a3b8" },
    guide: { color: "#0d9488", darkColor: "#2dd4bf" },
  };

  const AI_PRESETS = {
    deepseek: {
      provider: "openai",
      model: "deepseek-flash",
      base_url: "https://api.deepseek.com",
      models: ["deepseek-flash", "deepseek-v4-pro"],
    },
    glm: {
      provider: "openai",
      model: "glm-5.4",
      base_url: "https://open.bigmodel.cn/api/paas/v4",
      models: ["glm-5.4", "glm-5.3", "glm-5.3-flash", "glm-5-turbo"],
    },
    minimax: {
      provider: "openai",
      model: "MiniMax-M4",
      base_url: "https://api.minimax.cn/v1",
      models: ["MiniMax-M4", "MiniMax-M4-Highspeed", "MiniMax-M3.1-Flash"],
    },
    kimi: {
      provider: "openai",
      model: "kimi-k3.1-pro",
      base_url: "https://api.moonshot.cn/v1",
      models: ["kimi-k3.1-pro", "kimi-k3.1-pro-highspeed", "kimi-k3"],
    },
    qwen: {
      provider: "openai",
      model: "qwen4-max",
      base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1",
      models: ["qwen4-max", "qwen3.8-max", "qwen3.8-flash"],
    },
    openai: {
      provider: "openai",
      model: "gpt-6.3-astra",
      base_url: "https://api.openai.com/v1",
      models: ["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna"],
    },
    anthropic: {
      provider: "anthropic",
      model: "claude-sonnet-5-5",
      base_url: "https://api.anthropic.com",
      models: ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"],
    },
    ollama: {
      provider: "ollama",
      model: "qwen4",
      base_url: "http://127.0.0.1:11434",
      models: ["qwen4", "qwen3-coder:30b", "llama4:scout", "deepseek-v4.1-flash"],
    },
    mock: {
      provider: "mock",
      model: "mock",
      base_url: "",
      models: ["mock"],
    },
  };

  const SEVERITY_ORDER = { critical: 0, high: 1, medium: 2, low: 3, info: 4 };
  const RUN_TONE = {
    running: "live", paused: "warn", completed: "ok", failed: "bad",
    cancelled: "warn", budget: "warn", created: "idle",
  };

  const state = {
    token: localStorage.getItem(STORAGE.token) || "",
    pollMs: Number(localStorage.getItem(STORAGE.poll)) || 3000,
    tab: localStorage.getItem(STORAGE.tab) || "overview",
    lang: detectInitialLang(),
    theme: localStorage.getItem(STORAGE.theme) === "dark" ? "dark" : "light",
    sidebarCollapsed: localStorage.getItem(STORAGE.sidebar) === "1",
    drawerCollapsed: localStorage.getItem(STORAGE.drawer) === "1",
    config: null,
    projects: [],
    projectId: localStorage.getItem(STORAGE.project) || "",
    detail: null,
    graph: null,
    coverage: null,
    coverageSeq: 0,
    coverageFilter: "all",
    run: null,
    currentRunId: "",
    approvals: [],
    findings: [],
    assets: [],
    todos: [],
    selectedNodeId: "",
    selectedFindingId: "",
    findingFilter: "",
    assetFilter: "",
    assetSearch: "",
    graphSearch: "",
    graphHiddenKinds: new Set(),
    graphViewport: { scale: 1, tx: 0, ty: 0, baseWidth: 1180, baseHeight: 680 },
    events: [],
    eventTypes: new Set(),
    timelinePaused: false,
    timelineFilter: "",
    timelineType: "",
    drawerSseFilter: "all",
    sseConnected: false,
    sseConnectedAt: 0,
    sseSeq: 0,
    sseAbort: null,
    sseReconnectTimer: null,
    sseRetryMs: 3000,
    streamChars: 0,
    sseFailureCount: 0,
    sseLastEventId: "",
    seenEventIds: new Set(),
    pollTimer: null,
    refreshing: false,
    refreshSeq: 0,
    graphRefreshTimer: null,
    graphSeq: 0,
    authWarned: false,
    reportHtml: "",
    reportMd: "",
    reportMeta: { kind: "initial", run: null },
    reportSeq: 0,
    blobUrls: [],
  };

  function t(key, vars) {
    if (I18N && typeof I18N.t === "function") return I18N.t(key, vars, state.lang);
    let text = String(key || "");
    if (vars && typeof vars === "object") {
      text = text.replace(/\{([a-zA-Z0-9_]+)\}/g, (match, name) => (
        Object.prototype.hasOwnProperty.call(vars, name) &&
        vars[name] !== undefined &&
        vars[name] !== null
          ? String(vars[name])
          : match
      ));
    }
    return text;
  }

  function languageDisplayName(lang) {
    const code = normalizeLang(lang);
    if (code === "zh-CN") return "简体中文";
    if (code === "ja") return "日本語";
    return "English";
  }

  function labelFromMap(prefix, value, fallback) {
    const raw = String(value || "").trim().toLowerCase();
    if (!raw) return fallback !== undefined ? fallback : "—";
    const key = `${prefix}.${raw}`;
    const translated = t(key);
    return translated === key ? String(value) : translated;
  }

  function labelStatus(status) { return labelFromMap("status", status, "—"); }
  function labelSeverity(severity) { return labelFromMap("severity", severity, "info"); }
  function labelRisk(risk) { return labelFromMap("severity", risk, "medium"); }
  function labelNodeKind(kind) { return labelFromMap("kind", kind, "note"); }
  function labelAssetKind(kind) { return labelFromMap("assetKind", kind, "artifact"); }
  function labelGraphLayer(layerKey) { return labelFromMap("graph.layer", layerKey, String(layerKey || "").toUpperCase()); }

  // ---------------------------------------------------------------- helpers

  const $ = (id) => document.getElementById(id);

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function svgEl(tag, attrs) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    if (attrs) {
      for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
    }
    return node;
  }

  function replace(node, children) {
    if (!node) return;
    node.replaceChildren(...children.filter(Boolean));
  }

  function num(value) {
    return typeof value === "number" ? value.toLocaleString() : (value === undefined || value === null ? "—" : String(value));
  }

  function sumValues(obj) {
    if (!obj || typeof obj !== "object") return 0;
    return Object.values(obj).reduce((acc, value) => acc + (Number(value) || 0), 0);
  }

  function pad2(value) { return String(value).padStart(2, "0"); }

  function fmtDateTime(iso) {
    if (!iso) return "—";
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return String(iso);
    return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())} ` +
      `${pad2(date.getHours())}:${pad2(date.getMinutes())}`;
  }

  function fmtClock(iso) {
    if (!iso) return "—";
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "—";
    return `${pad2(date.getHours())}:${pad2(date.getMinutes())}:${pad2(date.getSeconds())}`;
  }

  function fmtDuration(seconds) {
    if (seconds === null || seconds === undefined || Number.isNaN(Number(seconds))) return "—";
    const exact = Math.max(0, Number(seconds));
    if (exact < 1) return "<1s";
    if (exact < 10) {
      const rounded = Math.round(exact * 10) / 10;
      return `${Number.isInteger(rounded) ? rounded.toFixed(0) : rounded.toFixed(1)}s`;
    }
    const total = Math.floor(exact);
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const secs = total % 60;
    if (hours) return `${hours}h ${String(minutes).padStart(2, "0")}m`;
    if (minutes) return `${minutes}m ${String(secs).padStart(2, "0")}s`;
    return `${secs}s`;
  }

  function severityClass(severity) {
    const key = String(severity || "info").toLowerCase();
    return SEVERITY_ORDER[key] !== undefined ? key : "info";
  }

  function setChip(node, tone, text) {
    if (!node) return;
    node.classList.remove("ok", "warn", "bad", "idle", "live");
    node.classList.add(tone || "idle");
    if (text === undefined || text === null) return;
    const label = node.querySelector("[data-chip-label]") ||
      (node.children.length ? node.lastElementChild : node);
    if (label) label.textContent = String(text);
  }

  function toast(message, kind = "ok", timeout = 4500) {
    const wrap = $("toasts");
    if (!wrap) return;
    const node = el("div", `toast ${kind === "ok" ? "" : kind}`, message);
    wrap.appendChild(node);
    window.setTimeout(() => node.remove(), timeout);
  }

  function debounce(fn, wait) {
    let handle = 0;
    return (...args) => {
      window.clearTimeout(handle);
      handle = window.setTimeout(() => fn(...args), wait);
    };
  }

  function isTypingTarget(target) {
    if (!target) return false;
    const tag = target.tagName;
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target.isContentEditable;
  }

  // ------------------------------------------------------- theme & shell UI

  function applyTheme() {
    if (document.documentElement && typeof document.documentElement.setAttribute === "function") {
      document.documentElement.setAttribute("data-theme", state.theme);
    }
    const icon = $("theme-toggle-icon");
    const label = $("theme-toggle-label");
    if (icon) icon.textContent = state.theme === "dark" ? "☀" : "☾";
    if (label) {
      label.textContent = state.theme === "dark" ? t("sidebar.themeLight") : t("sidebar.themeDark");
    }
  }

  function setTheme(nextTheme, { persist = true } = {}) {
    state.theme = nextTheme === "dark" ? "dark" : "light";
    if (persist) localStorage.setItem(STORAGE.theme, state.theme);
    applyTheme();
  }

  function applyShellLayout() {
    const sidebar = $("ax-sidebar");
    if (sidebar) sidebar.classList.toggle("is-collapsed", state.sidebarCollapsed);
    const toggleLabel = $("sidebar-toggle-label");
    if (toggleLabel) {
      toggleLabel.textContent = state.sidebarCollapsed ? t("sidebar.expand") : t("sidebar.collapse");
    }
    const drawer = $("ax-drawer");
    if (drawer) drawer.classList.toggle("is-collapsed", state.drawerCollapsed);
    const openBtn = $("drawer-open-btn");
    if (openBtn) openBtn.hidden = !state.drawerCollapsed;
  }

  function setSidebarCollapsed(collapsed) {
    state.sidebarCollapsed = Boolean(collapsed);
    localStorage.setItem(STORAGE.sidebar, state.sidebarCollapsed ? "1" : "0");
    applyShellLayout();
  }

  function setDrawerCollapsed(collapsed) {
    state.drawerCollapsed = Boolean(collapsed);
    localStorage.setItem(STORAGE.drawer, state.drawerCollapsed ? "1" : "0");
    applyShellLayout();
  }

  function setLangPopupOpen(open) {
    const wrap = $("lang-wrap");
    const trigger = $("lang-trigger");
    if (wrap) wrap.classList.toggle("is-open", Boolean(open));
    if (trigger) trigger.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function syncLangMenuUI() {
    const triggerLabel = $("lang-trigger-label");
    if (triggerLabel) triggerLabel.textContent = languageDisplayName(state.lang);
    const langSelect = $("language-select");
    if (langSelect) langSelect.value = state.lang;
    for (const opt of document.querySelectorAll(".ax-lang-opt")) {
      const code = opt.getAttribute("data-lang");
      opt.setAttribute("aria-selected", code === state.lang ? "true" : "false");
    }
  }

  function applyStaticI18n() {
    if (document.documentElement) document.documentElement.lang = state.lang;
    document.title = t("meta.title");
    for (const node of document.querySelectorAll("[data-i18n]")) {
      const key = node.getAttribute("data-i18n");
      if (key) node.textContent = t(key);
    }
    for (const node of document.querySelectorAll("[data-i18n-placeholder]")) {
      const key = node.getAttribute("data-i18n-placeholder");
      if (key) node.setAttribute("placeholder", t(key));
    }
    for (const node of document.querySelectorAll("[data-i18n-title]")) {
      const key = node.getAttribute("data-i18n-title");
      if (key) node.setAttribute("title", t(key));
    }
    for (const node of document.querySelectorAll("[data-i18n-aria-label]")) {
      const key = node.getAttribute("data-i18n-aria-label");
      if (key) node.setAttribute("aria-label", t(key));
    }
    syncLangMenuUI();
    applyTheme();
    applyShellLayout();
  }

  // --------------------------------------------------------------- transport

  async function fetchRaw(path, options = {}) {
    const headers = Object.assign({ Accept: "application/json" }, options.headers || {});
    if (state.token) headers.Authorization = `Bearer ${state.token}`;
    const init = { method: options.method || "GET", headers, cache: "no-store" };
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    const response = await fetch(path, init);
    const text = await response.text();
    return { ok: response.ok, status: response.status, text, headers: response.headers };
  }

  async function api(path, options = {}) {
    const result = await fetchRaw(path, options);
    let data = null;
    if (result.text) {
      try { data = JSON.parse(result.text); }
      catch { data = result.text; }
    }
    if (!result.ok) {
      const error = new Error((data && data.message) || `HTTP ${result.status}`);
      error.status = result.status;
      error.code = data && data.error;
      if (result.status === 401) noteAuthFailure();
      throw error;
    }
    return data;
  }

  function noteAuthFailure() {
    if (state.authWarned) return;
    state.authWarned = true;
    toast(t("toast.authRequired"), "warn", 6500);
  }

  // ------------------------------------------------------------------- tabs

  const tabButtons = Array.from(document.querySelectorAll(".tab"));

  function tabFromHash() {
    const raw = (window.location.hash || "").replace(/^#\/?/, "").trim();
    return tabButtons.some((button) => button.dataset.tab === raw) ? raw : "";
  }

  function setTab(name, focus = false) {
    const valid = tabButtons.some((button) => button.dataset.tab === name);
    if (!valid) name = "overview";
    state.tab = name;
    localStorage.setItem(STORAGE.tab, name);
    const wantedHash = `#${name}`;
    if (window.location.hash !== wantedHash) {
      try { window.history.replaceState(null, "", wantedHash); }
      catch { window.location.hash = wantedHash; }
    }
    for (const button of tabButtons) {
      const selected = button.dataset.tab === name;
      button.setAttribute("aria-selected", selected ? "true" : "false");
      button.tabIndex = selected ? 0 : -1;
      if (selected && focus) button.focus();
    }
    for (const panel of document.querySelectorAll(".panel")) {
      panel.hidden = panel.id !== `panel-${name}`;
    }
    const main = $("main");
    if (main) main.scrollTop = 0;
    window.scrollTo({ top: 0, left: 0, behavior: "auto" });
    if (name === "graph") { ensureGraph().then((ok) => { if (ok) renderGraph(); }).catch(() => {}); }
    if (name === "coverage") { ensureCoverage().then((ok) => { if (ok) renderCoverage(); }).catch(() => {}); }
    if (name === "report") { loadReport().catch(() => {}); }
    if (name === "settings") { loadSettings().catch(() => {}); }
    if (name === "timeline") { renderTimeline(); scrollTimeline(); }
  }

  function wireTabs() {
    tabButtons.forEach((button, index) => {
      button.addEventListener("click", () => setTab(button.dataset.tab));
      button.addEventListener("keydown", (event) => {
        let target = null;
        if (event.key === "ArrowDown" || event.key === "ArrowRight") target = (index + 1) % tabButtons.length;
        else if (event.key === "ArrowUp" || event.key === "ArrowLeft") target = (index - 1 + tabButtons.length) % tabButtons.length;
        else if (event.key === "Home") target = 0;
        else if (event.key === "End") target = tabButtons.length - 1;
        if (target === null) return;
        event.preventDefault();
        setTab(tabButtons[target].dataset.tab, true);
      });
    });
  }

  // -------------------------------------------------------------- data load

  function updateAiBadgeFromConfig() {
    const llm = state.config && state.config.llm ? state.config.llm : null;
    const pill = $("ai-model-pill");
    if (pill && llm) {
      pill.textContent = llm.model || llm.provider || "mock";
    }
    const statusPill = $("ai-status-pill");
    const statusText = $("ai-status-text");
    if (statusPill && statusText && llm) {
      const configured = Boolean(
        (state.config && state.config.api_key_configured) ||
        llm.api_key_configured ||
        llm.provider === "mock" ||
        llm.provider === "scenario"
      );
      statusPill.classList.toggle("ok", configured);
      statusPill.classList.toggle("warn", !configured);
      statusText.textContent = configured ? t("ai.apiKeyConfigured") : t("ai.apiKeyMissing");
    }
  }

  async function loadConfig(force = false) {
    if (state.config && !force) return state.config;
    state.config = await api("/api/config");
    updateAiBadgeFromConfig();
    renderSettings();
    return state.config;
  }

  async function loadProjects(preferredId) {
    let projects;
    try {
      projects = await api("/api/projects");
    } catch (error) {
      projects = [];
      if (error.status !== 401) toast(t("toast.loadProjectsFailed", { message: error.message }), "bad");
    }
    state.projects = Array.isArray(projects) ? projects : [];
    const select = $("project-select");
    const previous = preferredId || state.projectId;
    replace(select, state.projects.map((project) => {
      const option = document.createElement("option");
      option.value = project.id;
      option.textContent = project.name || project.id;
      return option;
    }));
    if (!state.projects.length) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = t("topbar.noProjects");
      select.appendChild(option);
      state.projectId = "";
      clearProject();
      return;
    }
    let chosen = state.projects.find((project) => project.id === previous);
    if (!chosen) chosen = state.projects[0];
    await selectProject(chosen.id);
  }

  async function selectProject(projectId) {
    state.projectId = projectId || "";
    localStorage.setItem(STORAGE.project, state.projectId);
    const select = $("project-select");
    if (select) {
      select.value = state.projectId;
      const activeProj = state.projects.find((p) => p.id === state.projectId);
      select.title = activeProj ? (activeProj.name || activeProj.id) : "";
    }
    state.refreshSeq += 1;
    state.refreshing = false;
    state.detail = null;
    state.graph = null;
    state.coverage = null;
    state.coverageSeq += 1;
    state.run = null;
    state.findings = [];
    state.assets = [];
    state.todos = [];
    state.approvals = [];
    state.currentRunId = "";
    state.selectedNodeId = "";
    state.selectedFindingId = "";
    state.events = [];
    state.eventTypes = new Set();
    state.sseLastEventId = "";
    state.seenEventIds = new Set();
    renderTimelineEvents();
    renderDrawerSseFeed();
    resetReportView(state.projectId ? "initial" : "noProject");
    resetGraphView();
    renderCoverage();
    if (!state.projectId) { clearProject(); return; }
    connectSSE();
    await refreshProject({ full: true, force: true });
  }

  function clearProject() {
    $("overview-empty").hidden = false;
    $("overview-content").hidden = true;
    $("project-name").textContent = "—";
    $("project-goal").textContent = "—";
    const topTitle = $("topbar-project-title");
    if (topTitle) topTitle.textContent = "ARIA-X";
    $("run-id").textContent = "—";
    $("run-state").className = "chip idle";
    $("run-state").textContent = labelStatus("created");
    setChip($("run-chip"), "idle", labelStatus("idle"));
    $("btn-start").disabled = true;
    const resumeBtn = $("btn-resume");
    if (resumeBtn) resumeBtn.disabled = true;
    $("btn-stop").disabled = true;
    $("approval-list").replaceChildren(el("p", "muted small", t("approvals.selectFirst")));
    $("approval-count").textContent = t("approvals.pending", { count: 0 });
    const covBadge = $("tab-coverage-pct");
    if (covBadge) covBadge.hidden = true;
    resetReportView("noProject");
    resetGraphView();
    disconnectSSE();
  }

  async function refreshProject({ full = false, force = false } = {}) {
    if (!state.projectId) return;
    if (state.refreshing && !force) return;
    const projectId = state.projectId;
    const reqSeq = ++state.refreshSeq;
    state.refreshing = true;
    try {
      const detail = await api(`/api/projects/${encodeURIComponent(projectId)}`);
      if (reqSeq !== state.refreshSeq || projectId !== state.projectId) return;
      state.detail = detail;
      state.findings = Array.isArray(detail.findings) ? detail.findings : [];
      state.assets = Array.isArray(detail.assets) ? detail.assets : [];
      state.todos = Array.isArray(detail.todos) ? detail.todos : [];
      const runs = Array.isArray(detail.runs) ? detail.runs : [];
      const active = runs.find((run) => run.status === "running" || run.status === "paused") || runs[0];
      if (active && active.id) {
        state.currentRunId = active.id;
        state.run = { run: active, tasks: [], budget: active.budget || {}, usage: active.usage || {} };
        try {
          const fullRun = await api(`/api/runs/${encodeURIComponent(active.id)}`);
          if (reqSeq !== state.refreshSeq || projectId !== state.projectId) return;
          if (fullRun) state.run = fullRun;
        } catch { /* keep aggregate fallback */ }
      } else {
        state.currentRunId = "";
        state.run = null;
      }
      if (reqSeq !== state.refreshSeq || projectId !== state.projectId) return;
      try {
        const approvals = await api(`/api/approvals?project_id=${encodeURIComponent(projectId)}`);
        if (reqSeq !== state.refreshSeq || projectId !== state.projectId) return;
        state.approvals = approvals;
      } catch {
        if (reqSeq !== state.refreshSeq || projectId !== state.projectId) return;
        state.approvals = [];
      }
      if (full || state.tab === "coverage" || !state.coverage) {
        ensureCoverage().then((ok) => {
          if (ok && projectId === state.projectId) {
            renderCoverage();
            renderOverview();
          }
        }).catch(() => {});
      }
      renderOverview();
      renderFindings();
      renderAssets();
      renderTodos();
      if (state.tab === "graph") {
        const updated = await ensureGraph();
        if (reqSeq !== state.refreshSeq || projectId !== state.projectId) return;
        if (updated) renderGraph();
      }
      if (full && state.tab === "report") { await loadReport(); }
    } catch (error) {
      if (reqSeq !== state.refreshSeq || projectId !== state.projectId) return;
      if (error.status === 404) {
        toast(t("toast.engagementMissing"), "warn");
        await loadProjects();
      } else if (error.status !== 401) {
        toast(t("toast.refreshFailed", { message: error.message }), "bad");
      }
    } finally {
      if (reqSeq === state.refreshSeq) state.refreshing = false;
    }
  }

  const debouncedRefresh = debounce(() => refreshProject().catch(() => {}), 500);

  // --------------------------------------------------------------- overview

  function scopeSummary(scope) {
    if (!scope || typeof scope !== "object") return t("overview.scopeNotDeclared");
    const targets = Array.isArray(scope.targets) ? scope.targets : [];
    if (!targets.length) return t("overview.scopeNoTargets");
    return targets.join(", ");
  }

  function metaItem(label, value) {
    const wrap = document.createElement("div");
    wrap.appendChild(el("dt", null, label));
    wrap.appendChild(el("dd", null, value));
    return wrap;
  }

  function currentBudget() {
    const run = state.run || {};
    const engine = run.engine || {};
    const candidates = [engine.budget, run.budget, run.run && run.run.budget];
    let source = null;
    for (const candidate of candidates) {
      if (candidate && typeof candidate === "object" &&
          (candidate.usage || candidate.limits || candidate.max_seconds !== undefined)) {
        source = candidate;
        if (candidate.usage) break;
      }
    }
    source = source || {};
    const limits = source.limits || (source.max_seconds !== undefined ? source : {});
    const usage = source.usage || run.usage || {};
    let elapsed = source.elapsed_seconds;
    const record = run.run || {};
    if (elapsed === undefined && record.started_at) {
      const start = Date.parse(record.started_at);
      const end = record.ended_at ? Date.parse(record.ended_at) : Date.now();
      if (!Number.isNaN(start) && !Number.isNaN(end)) elapsed = Math.max(0, (end - start) / 1000);
    }
    const tokens = usage.total_tokens !== undefined
      ? usage.total_tokens
      : (Number(usage.prompt_tokens || 0) + Number(usage.completion_tokens || 0));
    return {
      limits, usage, tokens,
      elapsed: typeof elapsed === "number" ? elapsed : null,
      intents: source.intents_started !== undefined ? source.intents_started : engine.intents_started,
      hasData: Boolean(Object.keys(limits).length || Object.keys(usage).length || elapsed !== undefined),
    };
  }

  function statCard(kind, label, value, sub) {
    const card = el("div", `stat ${kind || ""}`);
    card.appendChild(el("div", "stat-label", label));
    card.appendChild(el("div", "stat-value", value));
    if (sub) card.appendChild(el("div", "stat-sub", sub));
    return card;
  }

  function renderOverview() {
    const detail = state.detail;
    if (!detail || !detail.project) {
      $("overview-empty").hidden = false;
      $("overview-content").hidden = true;
      return;
    }
    $("overview-empty").hidden = true;
    $("overview-content").hidden = false;

    const project = detail.project;
    const counts = detail.counts || {};
    const nodes = counts.nodes || {};
    const assets = counts.assets || {};
    const findings = state.findings.length;
    const findingsBySeverity = counts.findings_by_severity || {};
    const budget = currentBudget();

    $("project-name").textContent = project.name || project.id;
    $("project-goal").textContent = project.goal || t("overview.noGoal");
    const topTitle = $("topbar-project-title");
    if (topTitle) topTitle.textContent = project.name || project.id;
    const projectStatus = project.status || "active";
    setChip($("project-status"), project.status === "active" ? "ok" : "idle", labelStatus(projectStatus));

    const meta = $("project-meta");
    replace(meta, [
      metaItem(t("overview.metaProjectId"), project.id),
      metaItem(t("overview.metaCreated"), fmtDateTime(project.created_at)),
      metaItem(t("overview.metaScope"), scopeSummary(project.scope)),
      metaItem(t("overview.metaRuns"), String((detail.runs || []).length)),
    ]);

    const severitySub = Object.entries(findingsBySeverity)
      .sort((a, b) => (SEVERITY_ORDER[a[0]] ?? 9) - (SEVERITY_ORDER[b[0]] ?? 9))
      .map(([severity, value]) => `${value} ${labelSeverity(severity)}`)
      .join(t("overview.statFindingsSep"));

    const cov = state.coverage;
    const covRatioPct = cov
      ? (typeof cov.coverage_ratio === "number"
        ? Math.round(cov.coverage_ratio * 100)
        : (typeof cov.coverage_pct === "number" ? cov.coverage_pct : null))
      : null;
    const covPct = covRatioPct !== null ? `${covRatioPct}%` : "—";
    const covSub = cov
      ? t("overview.statCoverageSub", { probed: cov.probed_count || 0, unprobed: cov.unprobed_count || 0 })
      : t("overview.statAssetsKinds", { count: Object.keys(assets).length });

    replace($("overview-stats"), [
      statCard("k-facts", t("overview.statFacts"), num(nodes.fact || 0), t("overview.statFactsSub")),
      statCard("k-findings", t("overview.statFindings"), num(findings), severitySub || t("overview.statFindingsNone")),
      statCard("k-coverage", t("overview.statCoverage"), covPct, covSub),
      statCard("k-assets", t("overview.statAssets"), num(sumValues(assets)), t("overview.statAssetsKinds", { count: Object.keys(assets).length })),
      statCard("k-intents", t("overview.statIntents"), num(nodes.intent || 0), t("overview.statIntentsSub")),
      statCard("k-todos", t("overview.statTodos"), num(counts.todos || state.todos.length), t("overview.statTodosSub")),
      statCard("k-tokens", t("overview.statTokens"), num(budget.tokens || 0), t("overview.statTokensSub")),
      statCard("k-tools", t("overview.statTools"), num(budget.usage.tool_calls || 0), t("overview.statToolsSub")),
    ]);

    renderRun(budget);
    renderBudget(budget);
    renderApprovals();
  }

  function renderRun(budget) {
    const record = (state.run && state.run.run) ||
      (state.detail && Array.isArray(state.detail.runs) ? state.detail.runs[0] : null) || null;
    const status = record ? record.status : "idle";
    setChip($("run-state"), RUN_TONE[status] || "idle", labelStatus(status));
    setChip($("run-chip"), RUN_TONE[status] || "idle", labelStatus(status));
    $("run-id").textContent = record ? record.id : "—";
    $("run-elapsed").textContent = record ? fmtDuration(budget.elapsed) : "—";
    const running = Boolean(record && (record.status === "running" || record.status === "paused"));
    const resumable = Boolean(record && !running && ["failed", "interrupted", "budget", "cancelled"].includes(record.status));
    $("btn-start").disabled = running;
    $("btn-stop").disabled = !running;
    const resumeBtn = $("btn-resume");
    if (resumeBtn) resumeBtn.disabled = !resumable;
    $("run-goal").placeholder = state.detail && state.detail.project
      ? t("overview.runGoalPlaceholderWithGoal", { goal: state.detail.project.goal })
      : t("overview.runGoalPlaceholder");

    const tasks = (state.run && Array.isArray(state.run.tasks)) ? state.run.tasks : [];
    const wrap = $("run-tasks-wrap");
    wrap.hidden = tasks.length === 0;
    replace($("run-tasks"), tasks.slice(-20).map((task) => {
      const li = document.createElement("li");
      li.appendChild(el("span", "task-type", task.type || "task"));
      li.appendChild(el("span", `task-status ${task.status || ""}`, labelStatus(task.status || "queued")));
      li.appendChild(el("span", null, task.agent || task.intent_id || task.id));
      return li;
    }));
  }

  function budgetBar(label, used, maximum, format, tone) {
    const row = el("div", "budget-row");
    const head = el("div", "budget-head");
    head.appendChild(el("span", "name", label));
    head.appendChild(el("span", "value", format));
    row.appendChild(head);
    const bar = el("div", "bar");
    const fill = el("div", `bar-fill ${tone || ""}`);
    let percent = 0;
    if (Number(maximum) > 0) percent = Math.max(0, Math.min(100, (Number(used) / Number(maximum)) * 100));
    fill.style.width = `${percent.toFixed(1)}%`;
    if (percent >= 95) fill.classList.add("bad");
    else if (percent >= 75) fill.classList.add("warn");
    bar.appendChild(fill);
    row.appendChild(bar);
    return row;
  }

  function renderBudget(budget) {
    const container = $("budget-bars");
    if (!budget.hasData) {
      replace(container, [el("p", "muted", t("budget.empty"))]);
      return;
    }
    const limits = budget.limits || {};
    const usage = budget.usage || {};
    const rows = [];
    if (limits.max_seconds) {
      rows.push(budgetBar(t("budget.elapsedTime"), budget.elapsed || 0, limits.max_seconds,
        `${fmtDuration(budget.elapsed || 0)} / ${fmtDuration(limits.max_seconds)}`, "cyan"));
    }
    if (limits.max_llm_calls) {
      rows.push(budgetBar(t("budget.llmCalls"), usage.llm_calls || 0, limits.max_llm_calls,
        `${num(usage.llm_calls || 0)} / ${num(limits.max_llm_calls)}`));
    }
    if (limits.max_tokens) {
      rows.push(budgetBar(t("budget.tokens"), budget.tokens || 0, limits.max_tokens,
        `${num(budget.tokens || 0)} / ${num(limits.max_tokens)}`));
    }
    if (limits.max_tool_calls) {
      rows.push(budgetBar(t("budget.toolCalls"), usage.tool_calls || 0, limits.max_tool_calls,
        `${num(usage.tool_calls || 0)} / ${num(limits.max_tool_calls)}`, "cyan"));
    }
    if (limits.max_total_intents) {
      rows.push(budgetBar(t("budget.intents"), budget.intents || usage.intents_started || 0, limits.max_total_intents,
        `${num(budget.intents || 0)} / ${num(limits.max_total_intents)}`, "cyan"));
    }
    if (!rows.length) {
      rows.push(el("p", "muted", t("budget.notPublished")));
    }
    replace(container, rows);
  }

  // -------------------------------------------------------------- approvals

  function renderApprovals() {
    const list = $("approval-list");
    const approvals = Array.isArray(state.approvals) ? state.approvals : [];
    const badge = $("approval-count");
    badge.textContent = t("approvals.pending", { count: approvals.length });
    badge.className = `chip ${approvals.length ? "warn" : "idle"}`;

    const sideApprovalBtn = $("sidebar-approval-btn");
    const sideApprovalText = $("sidebar-approval-text");
    if (sideApprovalBtn) sideApprovalBtn.classList.toggle("is-zero", approvals.length === 0);
    if (sideApprovalText) sideApprovalText.textContent = t("sidebar.pendingApprovals", { count: approvals.length });

    if (!approvals.length) {
      replace(list, [el("p", "muted small", t("approvals.empty"))]);
      return;
    }
    replace(list, approvals.map((approval) => {
      const card = el("div", "approval");
      const head = el("div", "approval-head");
      head.appendChild(el("span", "approval-tool", approval.tool || "tool"));
      head.appendChild(el("span", `chip ${approval.risk === "critical" || approval.risk === "high" ? "bad" : "warn"}`,
        labelRisk(approval.risk || "medium")));
      head.appendChild(el("span", "approval-meta", `${approval.task_id || "task"} · ${fmtClock(approval.created_at)}`));
      card.appendChild(head);
      if (approval.reason) card.appendChild(el("p", "approval-meta", approval.reason));
      const args = el("pre", "approval-args", JSON.stringify(approval.args || {}, null, 2));
      card.appendChild(args);
      const actions = el("div", "approval-actions");
      const approve = el("button", "btn primary small", t("approvals.approve"));
      approve.type = "button";
      approve.addEventListener("click", () => decideApproval(approval.id, true, approve));
      const deny = el("button", "btn danger small", t("approvals.deny"));
      deny.type = "button";
      deny.addEventListener("click", () => decideApproval(approval.id, false, deny));
      actions.append(approve, deny);
      card.appendChild(actions);
      return card;
    }));
  }

  async function decideApproval(approvalId, approved, button) {
    if (button) button.disabled = true;
    try {
      await api(`/api/approvals/${encodeURIComponent(approvalId)}`,
        { method: "POST", body: { approved, reason: "" } });
      toast(approved ? t("approvals.granted") : t("approvals.denied"), approved ? "ok" : "warn");
      await refreshProject();
    } catch (error) {
      toast(t("approvals.failed", { message: error.message }), "bad");
    } finally {
      if (button) button.disabled = false;
    }
  }

  // ---------------------------------------------------------------- run ops

  async function startRun() {
    if (!state.projectId) { toast(t("toast.selectEngagementFirst"), "warn"); return; }
    const button = $("btn-start");
    button.disabled = true;
    const goal = $("run-goal").value.trim();
    try {
      const body = goal ? { goal } : {};
      const result = await api(`/api/projects/${encodeURIComponent(state.projectId)}/runs`,
        { method: "POST", body });
      toast(t("toast.runStarted", { runId: result.run_id }));
      $("run-goal").value = "";
      await refreshProject();
      connectSSE();
    } catch (error) {
      toast(t("toast.runStartFailed", { message: error.message }), "bad");
      button.disabled = false;
    }
  }

  async function resumeRun() {
    if (!state.projectId) { toast(t("toast.selectEngagementFirst"), "warn"); return; }
    const button = $("btn-resume");
    if (button) button.disabled = true;
    const goal = $("run-goal").value.trim();
    const path = state.currentRunId
      ? `/api/runs/${encodeURIComponent(state.currentRunId)}/resume`
      : `/api/projects/${encodeURIComponent(state.projectId)}/resume`;
    try {
      const body = goal ? { goal } : {};
      const result = await api(path, { method: "POST", body });
      toast(t("toast.runResumed", { runId: result.run_id || state.currentRunId }));
      $("run-goal").value = "";
      await refreshProject();
      connectSSE();
    } catch (error) {
      toast(t("toast.runResumeFailed", { message: error.message }), "bad");
      if (button) button.disabled = false;
    }
  }

  async function stopRun() {
    if (!state.currentRunId) { toast(t("toast.noRunToStop"), "warn"); return; }
    const button = $("btn-stop");
    button.disabled = true;
    try {
      await api(`/api/runs/${encodeURIComponent(state.currentRunId)}/stop`, { method: "POST", body: {} });
      toast(t("toast.stopRequested"), "warn");
      await refreshProject();
    } catch (error) {
      toast(t("toast.stopFailed", { message: error.message }), "bad");
      button.disabled = false;
    }
  }

  function exportSnapshotJson() {
    if (!state.detail || !state.detail.project) {
      toast(t("toast.selectEngagement"), "warn");
      return;
    }
    const payload = {
      exported_at: new Date().toISOString(),
      project: state.detail.project,
      counts: state.detail.counts || {},
      run: state.run,
      coverage: state.coverage,
      findings: state.findings,
      assets: state.assets,
      todos: state.todos,
    };
    try {
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `aria-x-${state.detail.project.id || "snapshot"}.json`;
      if (document.body && typeof document.body.appendChild === "function") {
        document.body.appendChild(a);
        if (typeof a.click === "function") a.click();
        a.remove();
      }
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast(t("toast.exportedJson"));
    } catch { /* ignore in non-DOM test env */ }
  }

  function pulseHintDock() {
    const dock = $("ax-hint-dock");
    if (!dock) return;
    dock.classList.remove("is-sent");
    // Restart animation cleanly
    void dock.offsetWidth;
    dock.classList.add("is-sent");
    window.setTimeout(() => dock.classList.remove("is-sent"), 520);
  }

  async function submitHint(event) {
    event.preventDefault();
    if (!state.projectId) { toast(t("toast.selectEngagement"), "warn"); return; }
    const input = $("hint-input");
    const content = input.value.trim();
    if (!content) { toast(t("toast.writeHintFirst"), "warn"); return; }
    if (!passesDrawerSseFilter({ type: "hint" })) {
      setDrawerSseFilter("all");
    }
    const button = $("hint-submit");
    button.disabled = true;
    try {
      await api(`/api/projects/${encodeURIComponent(state.projectId)}/hints`,
        { method: "POST", body: { content } });
      input.value = "";
      pulseHintDock();
      // Only insert optimistic card when SSE is offline; when live, the real SSE hint event animates immediately without duplicating.
      if (!state.sseConnected) {
        appendDrawerSseItem({
          id: `local-hint-${Date.now()}`,
          type: "hint",
          ts: new Date().toISOString(),
          data: { message: content },
        }, { animate: true, scrollToTop: true });
      }
      scrollDrawerSseToLatest({ smooth: true });
      toast(t("toast.hintRecorded"));
      await refreshProject();
    } catch (error) {
      toast(t("toast.hintFailed", { message: error.message }), "bad");
    } finally {
      button.disabled = false;
    }
  }

  // ------------------------------------------------ modals: create & AI

  function openCreateModal() {
    const modal = $("create-modal");
    if (!modal) return;
    modal.hidden = false;
    const nameInput = $("new-name");
    if (nameInput) nameInput.focus();
  }

  function closeCreateModal() {
    const modal = $("create-modal");
    if (modal) modal.hidden = true;
  }

  function applyCreatePreset(preset) {
    if (preset === "local") {
      $("new-name").value = "Local Web Lab";
      $("new-targets").value = "127.0.0.1, localhost";
      if ($("new-deny")) $("new-deny").value = "";
      $("new-goal").value = "Identify and verify authentication, access control, and injection exposures on the local lab web application.";
    } else if (preset === "ad") {
      $("new-name").value = "AD & Web Lab";
      $("new-targets").value = "10.10.0.0/28, *.lab.local";
      if ($("new-deny")) $("new-deny").value = "10.10.0.1";
      $("new-goal").value = "Map SMB/LDAP/Kerberos and authenticated web attack surfaces and verify privilege escalation paths.";
    }
    $("new-authorized").checked = true;
  }

  async function createProject(event) {
    event.preventDefault();
    if (!$("new-authorized").checked) {
      toast(t("toast.confirmAuthorized"), "warn");
      $("new-authorized").focus();
      return;
    }
    const name = $("new-name").value.trim();
    const goal = $("new-goal").value.trim();
    const targets = $("new-targets").value.split(",").map((item) => item.trim()).filter(Boolean);
    const denyNode = $("new-deny");
    const deny = denyNode ? denyNode.value.split(",").map((item) => item.trim()).filter(Boolean) : [];
    if (!name || !goal) { toast(t("toast.nameGoalRequired"), "warn"); return; }
    if (!targets.length) { toast(t("toast.targetRequired"), "warn"); $("new-targets").focus(); return; }
    try {
      const project = await api("/api/projects", {
        method: "POST",
        body: {
          name, goal,
          scope: { authorized: true, targets, deny, allow_private: true, allow_loopback: true },
        },
      });
      toast(t("toast.engagementCreated", { name: project.name }));
      $("create-form").reset();
      $("new-authorized").checked = true;
      closeCreateModal();
      await loadProjects(project.id);
    } catch (error) {
      toast(t("toast.engagementCreateFailed", { message: error.message }), "bad");
    }
  }

  function renderAiModelChips(presetKey) {
    const host = $("ai-model-chips");
    if (!host) return;
    const preset = AI_PRESETS[presetKey] || AI_PRESETS.deepseek;
    const current = ($("ai-model") && $("ai-model").value.trim()) || "";
    replace(host, (preset.models || []).map((m) => {
      const chip = el("button", `ax-pill${current === m ? " is-active" : ""}`, m);
      chip.type = "button";
      chip.addEventListener("click", () => {
        if ($("ai-model")) $("ai-model").value = m;
        renderAiModelChips(presetKey);
      });
      return chip;
    }));
  }

  function inferAiPresetKey(llm) {
    const prov = String((llm && llm.provider) || "").toLowerCase();
    const url = String((llm && llm.base_url) || "").toLowerCase();
    if (prov === "anthropic") return "anthropic";
    if (prov === "ollama") return "ollama";
    if (prov === "mock" || prov === "scenario") return "mock";
    if (url.includes("bigmodel.cn")) return "glm";
    if (url.includes("minimax")) return "minimax";
    if (url.includes("moonshot")) return "kimi";
    if (url.includes("aliyuncs")) return "qwen";
    if (url.includes("openai.com")) return "openai";
    return "deepseek";
  }

  function highlightAiPreset(presetKey) {
    for (const btn of document.querySelectorAll("[data-ai-preset]")) {
      btn.classList.toggle("is-active", btn.getAttribute("data-ai-preset") === presetKey);
    }
    renderAiModelChips(presetKey);
  }

  function populateAiFormFromConfig() {
    const llm = (state.config && state.config.llm) || {};
    const key = inferAiPresetKey(llm);
    if ($("ai-provider")) $("ai-provider").value = llm.provider || "openai";
    if ($("ai-model")) $("ai-model").value = llm.model || "deepseek-flash";
    if ($("ai-base-url")) $("ai-base-url").value = llm.base_url || (key === "deepseek" ? "https://api.deepseek.com" : "");
    if ($("ai-api-key")) {
      $("ai-api-key").value = "";
      $("ai-api-key").type = "password";
    }
    if ($("ai-key-toggle")) $("ai-key-toggle").textContent = t("ai.showKey");
    const roles = llm.role_models || {};
    if ($("ai-planner-model")) $("ai-planner-model").value = roles.planner || "";
    if ($("ai-worker-model")) $("ai-worker-model").value = roles.worker || "";
    highlightAiPreset(key);
    updateAiBadgeFromConfig();
  }

  function openAiModal() {
    const modal = $("ai-modal");
    if (!modal) return;
    populateAiFormFromConfig();
    modal.hidden = false;
    const keyInput = $("ai-api-key");
    if (keyInput) keyInput.focus();
  }

  function closeAiModal() {
    const modal = $("ai-modal");
    if (modal) modal.hidden = true;
  }

  function applyAiPreset(key) {
    const preset = AI_PRESETS[key];
    if (!preset) return;
    if ($("ai-provider")) $("ai-provider").value = preset.provider;
    if ($("ai-model")) $("ai-model").value = preset.model;
    if ($("ai-base-url")) $("ai-base-url").value = preset.base_url;
    highlightAiPreset(key);
  }

  function parseAiSnippet(raw) {
    const text = String(raw || "").trim();
    if (!text) return null;
    const result = {};
    if (text.startsWith("{")) {
      try {
        const obj = JSON.parse(text);
        const src = (obj && typeof obj.llm === "object") ? obj.llm : obj;
        if (src && typeof src === "object") {
          for (const key of ["provider", "model", "base_url", "api_key"]) {
            if (typeof src[key] === "string" && src[key].trim()) result[key] = src[key].trim();
          }
          if (src.role_models && typeof src.role_models === "object") {
            if (src.role_models.planner) result.planner = String(src.role_models.planner);
            if (src.role_models.worker) result.worker = String(src.role_models.worker);
          }
        }
      } catch { /* fall through to TOML/.env parser */ }
    }
    const kvRe = /^\s*([a-zA-Z0-9_]+)\s*=\s*["']([^"']*)["']/gm;
    let match;
    while ((match = kvRe.exec(text)) !== null) {
      const k = match[1].toLowerCase();
      const v = match[2].trim();
      if (!v) continue;
      if (["provider", "model", "base_url", "api_key", "planner", "worker"].includes(k)) {
        result[k] = v;
      }
    }
    const envRe = /^\s*(?:export\s+)?(DEEPSEEK_API_KEY|ZHIPU_API_KEY|GLM_API_KEY|MINIMAX_API_KEY|MOONSHOT_API_KEY|DASHSCOPE_API_KEY|OPENAI_API_KEY|ANTHROPIC_API_KEY|ARIA_X_API_KEY|ARIA_X_BASE_URL|ARIA_X_MODEL|ARIA_X_PROVIDER)\s*=\s*["']?([^\s"']+)["']?/gm;
    while ((match = envRe.exec(text)) !== null) {
      const envKey = match[1];
      const val = match[2].trim();
      if (!val) continue;
      if (envKey.endsWith("_API_KEY") && !result.api_key) {
        result.api_key = val;
        if (envKey === "DEEPSEEK_API_KEY" && !result.base_url) {
          result.provider = result.provider || "openai";
          result.base_url = "https://api.deepseek.com";
        } else if ((envKey === "ZHIPU_API_KEY" || envKey === "GLM_API_KEY") && !result.base_url) {
          result.provider = result.provider || "openai";
          result.base_url = "https://open.bigmodel.cn/api/paas/v4";
        } else if (envKey === "MINIMAX_API_KEY" && !result.base_url) {
          result.provider = result.provider || "openai";
          result.base_url = "https://api.minimax.cn/v1";
        } else if (envKey === "MOONSHOT_API_KEY" && !result.base_url) {
          result.provider = result.provider || "openai";
          result.base_url = "https://api.moonshot.cn/v1";
        } else if (envKey === "DASHSCOPE_API_KEY" && !result.base_url) {
          result.provider = result.provider || "openai";
          result.base_url = "https://dashscope.aliyuncs.com/compatible-mode/v1";
        } else if (envKey === "ANTHROPIC_API_KEY" && !result.provider) {
          result.provider = "anthropic";
        }
      } else if (envKey === "ARIA_X_BASE_URL" && !result.base_url) {
        result.base_url = val;
      } else if (envKey === "ARIA_X_MODEL" && !result.model) {
        result.model = val;
      } else if (envKey === "ARIA_X_PROVIDER" && !result.provider) {
        result.provider = val;
      }
    }
    return Object.keys(result).length ? result : null;
  }

  function buildLlmToml() {
    const provider = ($("ai-provider") && $("ai-provider").value) || "openai";
    const model = ($("ai-model") && $("ai-model").value.trim()) || "deepseek-flash";
    const baseUrl = ($("ai-base-url") && $("ai-base-url").value.trim()) || "";
    const planner = ($("ai-planner-model") && $("ai-planner-model").value.trim()) || "";
    const worker = ($("ai-worker-model") && $("ai-worker-model").value.trim()) || "";
    const lines = [
      "[llm]",
      `provider = "${provider}"`,
      `model = "${model}"`,
    ];
    if (baseUrl) lines.push(`base_url = "${baseUrl}"`);
    if (planner || worker) {
      lines.push("", "[llm.role_models]");
      if (planner) lines.push(`planner = "${planner}"`);
      if (worker) lines.push(`worker = "${worker}"`);
    }
    return lines.join("\n");
  }

  async function submitAiConfig(event) {
    if (event) event.preventDefault();
    const provider = $("ai-provider").value;
    const model = $("ai-model").value.trim();
    const base_url = $("ai-base-url").value.trim();
    const api_key = $("ai-api-key").value.trim();
    const planner = $("ai-planner-model").value.trim();
    const worker = $("ai-worker-model").value.trim();
    const existingRoles = (state.config && state.config.llm && state.config.llm.role_models) || {};
    const role_models = Object.assign({}, existingRoles);
    if (planner) role_models.planner = planner;
    else delete role_models.planner;
    if (worker) role_models.worker = worker;
    else delete role_models.worker;
    const body = { provider, model, base_url, role_models };
    if (api_key) body.api_key = api_key;
    const btn = $("ai-apply-btn");
    if (btn) btn.disabled = true;
    try {
      const res = await api("/api/config/llm", { method: "POST", body });
      if (!state.config) state.config = {};
      if (res && res.llm) state.config.llm = res.llm;
      if (res && typeof res.api_key_configured === "boolean") {
        state.config.api_key_configured = res.api_key_configured;
      }
      $("ai-api-key").value = "";
      updateAiBadgeFromConfig();
      renderSettings();
      toast(t("toast.llmSaved", {
        provider: (res && res.llm && res.llm.provider) || provider,
        model: (res && res.llm && res.llm.model) || model,
      }));
      closeAiModal();
    } catch (error) {
      toast(t("toast.llmSaveFailed", { message: error.message }), "bad");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  // ------------------------------------------------ coverage & attack chains

  async function ensureCoverage() {
    const projectId = state.projectId;
    const reqSeq = ++state.coverageSeq;
    const isCurrent = () => reqSeq === state.coverageSeq && projectId === state.projectId;
    if (!projectId) return false;
    try {
      const cov = await api(`/api/projects/${encodeURIComponent(projectId)}/coverage`);
      if (!isCurrent()) return false;
      state.coverage = cov;
      return true;
    } catch (error) {
      if (!isCurrent()) return false;
      if (error.status !== 401 && error.status !== 404) {
        toast(t("toast.coverageUnavailable", { message: error.message }), "bad");
      }
      return false;
    }
  }

  function jumpToGraphNode(nodeId) {
    if (!nodeId) return;
    state.selectedNodeId = nodeId;
    setTab("graph");
    if (state.graph) {
      renderGraph();
      selectNode(nodeId);
    } else {
      ensureGraph().then((ok) => {
        if (ok) {
          renderGraph();
          selectNode(nodeId);
        }
      }).catch(() => {});
    }
  }

  function renderCoverage() {
    const cov = state.coverage;
    const ringFill = $("cov-ring-fill");
    const ringPct = $("cov-ring-pct");
    const summary = $("cov-summary");
    const badge = $("tab-coverage-pct");
    const chainsList = $("cov-chains-list");
    const chainsEmpty = $("cov-chains-empty");
    const assetsList = $("cov-assets-list");
    const assetsEmpty = $("cov-assets-empty");

    const rawPct = cov
      ? (typeof cov.coverage_ratio === "number"
        ? Math.round(cov.coverage_ratio * 100)
        : (typeof cov.coverage_pct === "number" ? cov.coverage_pct : 0))
      : 0;
    const pct = Math.max(0, Math.min(100, rawPct));
    const total = (cov && cov.total_assets) || 0;
    const probed = (cov && cov.probed_count) || 0;
    const unprobed = (cov && cov.unprobed_count) || 0;

    if (ringFill) {
      const circumference = 251.33;
      ringFill.setAttribute("stroke-dashoffset", (circumference * (1 - pct / 100)).toFixed(2));
    }
    if (ringPct) ringPct.textContent = `${pct}%`;
    if (summary) summary.textContent = t("coverage.summary", { probed, unprobed, total });
    if (badge) {
      badge.hidden = total === 0;
      badge.textContent = `${pct}%`;
    }

    const filterAll = $("cov-filter-all");
    const filterUnprobed = $("cov-filter-unprobed");
    const filterProbed = $("cov-filter-probed");
    if (filterAll) {
      filterAll.textContent = t("coverage.filterAll", { count: total });
      filterAll.classList.toggle("is-active", state.coverageFilter === "all");
    }
    if (filterUnprobed) {
      filterUnprobed.textContent = t("coverage.filterUnprobed", { count: unprobed });
      filterUnprobed.classList.toggle("is-active", state.coverageFilter === "unprobed");
    }
    if (filterProbed) {
      filterProbed.textContent = t("coverage.filterProbed", { count: probed });
      filterProbed.classList.toggle("is-active", state.coverageFilter === "probed");
    }

    const chains = (cov && (Array.isArray(cov.chains) ? cov.chains : (Array.isArray(cov.attack_chains) ? cov.attack_chains : []))) || [];
    if (chainsList) {
      replace(chainsList, chains.map((chain, chainIdx) => {
        const card = el("div", "chain-card");
        const head = el("div", "chain-head");
        const steps = Array.isArray(chain.steps) ? chain.steps : [];
        let maxSev = chain.max_severity || "";
        if (!maxSev) {
          let bestRank = 99;
          for (const st of steps) {
            const sKey = severityClass(st.severity || "");
            if (st.severity && (SEVERITY_ORDER[sKey] ?? 99) < bestRank) {
              bestRank = SEVERITY_ORDER[sKey];
              maxSev = sKey;
            }
          }
        }
        const sev = severityClass(maxSev || "info");
        head.appendChild(el("span", `sev sev-${sev}`, labelSeverity(sev)));
        head.appendChild(el("span", "chain-title", chain.title || `#${chain.index || (chainIdx + 1)}`));
        head.appendChild(el("span", "chip idle", t("coverage.chainHopCount", { count: steps.length })));
        card.appendChild(head);

        const stepsRow = el("div", "chain-steps");
        steps.forEach((step, idx) => {
          if (idx > 0) {
            const arrow = el("span", "chain-arrow", "↓");
            arrow.setAttribute("aria-hidden", "true");
            stepsRow.appendChild(arrow);
          }
          const label = step.label || step.title || step.id || "step";
          const prefix = step.step_type === "asset" ? "" : `[${labelNodeKind(step.kind || "finding")}] `;
          const btn = el("button", "chain-step-btn", `${prefix}${label}`);
          btn.type = "button";
          btn.title = t("coverage.jumpGraph");
          const targetNodeId = step.node_id || step.id;
          btn.addEventListener("click", () => jumpToGraphNode(targetNodeId));
          stepsRow.appendChild(btn);
        });
        card.appendChild(stepsRow);
        return card;
      }));
    }
    if (chainsEmpty) chainsEmpty.hidden = chains.length > 0;

    const items = (cov && Array.isArray(cov.assets)) ? cov.assets : [];
    const filteredAssets = items.filter((item) => {
      if (state.coverageFilter === "probed") return Boolean(item.probed);
      if (state.coverageFilter === "unprobed") return !item.probed;
      return true;
    });
    if (assetsList) {
      replace(assetsList, filteredAssets.map((item) => {
        const row = el("div", "cov-asset-row");
        const left = el("div", null);
        left.style.display = "flex";
        left.style.alignItems = "center";
        left.style.gap = "8px";
        left.appendChild(el("span", "chip idle", labelAssetKind(item.kind || "artifact")));
        left.appendChild(el("span", "cov-asset-val", item.value || "—"));
        row.appendChild(left);
        row.appendChild(el(
          "span",
          `chip ${item.probed ? "ok" : "warn"}`,
          item.probed ? t("coverage.statusProbed") : t("coverage.statusUnprobed")
        ));
        return row;
      }));
    }
    if (assetsEmpty) assetsEmpty.hidden = filteredAssets.length > 0;
  }

  // ---------------------------------------------------------------- findings

  function renderFindings() {
    const findings = (state.findings || []).slice();
    const filter = state.findingFilter;
    const filtered = filter ? findings.filter((node) => severityClass(node.meta && node.meta.severity) === filter) : findings;
    filtered.sort((a, b) => {
      const sa = SEVERITY_ORDER[severityClass(a.meta && a.meta.severity)] ?? 9;
      const sb = SEVERITY_ORDER[severityClass(b.meta && b.meta.severity)] ?? 9;
      if (sa !== sb) return sa - sb;
      return String(b.created_at || "").localeCompare(String(a.created_at || ""));
    });
    $("findings-count").textContent = String(findings.length);
    const badge = $("tab-findings-count");
    badge.hidden = findings.length === 0;
    badge.textContent = String(findings.length);

    const body = $("findings-body");
    replace(body, filtered.map((node) => {
      const meta = node.meta || {};
      const row = document.createElement("tr");
      row.tabIndex = 0;
      row.dataset.id = node.id;
      row.setAttribute("aria-selected", node.id === state.selectedFindingId ? "true" : "false");
      const severity = severityClass(meta.severity);
      const sevCell = document.createElement("td");
      sevCell.appendChild(el("span", `sev sev-${severity}`, labelSeverity(severity)));
      row.appendChild(sevCell);
      const titleCell = el("td", "title-cell", node.title || t("findings.untitled"));
      row.appendChild(titleCell);
      const confidence = document.createElement("td");
      confidence.appendChild(el("span", "mono", meta.confidence || "—"));
      row.appendChild(confidence);
      row.appendChild(el("td", null, node.status ? labelStatus(node.status) : "—"));
      const created = document.createElement("td");
      created.appendChild(el("span", "mono", fmtDateTime(node.created_at)));
      row.appendChild(created);
      row.addEventListener("click", () => selectFinding(node.id));
      row.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          selectFinding(node.id);
        }
      });
      return row;
    }));
    $("findings-empty").hidden = filtered.length > 0;
    let selected = filtered.find((node) => node.id === state.selectedFindingId) || null;
    if (!selected && filtered.length) selected = filtered[0];
    state.selectedFindingId = selected ? selected.id : "";
    for (const row of document.querySelectorAll("#findings-body tr")) {
      row.setAttribute("aria-selected", row.dataset.id === state.selectedFindingId ? "true" : "false");
    }
    renderFindingDetail(selected);
  }

  function selectFinding(nodeId) {
    state.selectedFindingId = nodeId;
    for (const row of document.querySelectorAll("#findings-body tr")) {
      row.setAttribute("aria-selected", row.dataset.id === nodeId ? "true" : "false");
    }
    const node = (state.findings || []).find((item) => item.id === nodeId);
    renderFindingDetail(node || null);
  }

  function renderFindingDetail(node) {
    const pane = $("finding-detail");
    if (!node) {
      replace(pane, [el("p", "muted", t("findings.selectPrompt"))]);
      return;
    }
    const meta = node.meta || {};
    const severity = severityClass(meta.severity);
    const head = el("div", "detail-meta");
    head.appendChild(el("span", `sev sev-${severity}`, labelSeverity(severity)));
    head.appendChild(el("span", null, t("graph.nodeStatus", { status: node.status ? labelStatus(node.status) : "—" })));
    head.appendChild(el("span", null, t("graph.nodeConfidence", { confidence: meta.confidence || "—" })));
    if (meta.cvss !== undefined && meta.cvss !== null) head.appendChild(el("span", null, t("graph.nodeCvss", { cvss: meta.cvss })));
    const children = [
      el("h3", null, node.title || t("findings.untitled")),
      head,
      el("div", "body-text", node.body || t("graph.noBody")),
    ];
    const metaKeys = Object.keys(meta).filter((key) => !["severity", "confidence", "cvss"].includes(key));
    if (metaKeys.length) {
      const block = el("details", "detail-meta");
      block.appendChild(el("summary", null, t("findings.metadata")));
      block.appendChild(el("pre", "code-block", JSON.stringify(meta, null, 2)));
      children.push(block);
    }
    const jump = el("button", "btn ghost small", t("coverage.jumpGraph"));
    jump.type = "button";
    jump.addEventListener("click", () => jumpToGraphNode(node.id));
    children.push(jump);
    children.push(el("p", "detail-meta", t("findings.detailMeta", { id: node.id, created: fmtDateTime(node.created_at) })));
    replace(pane, children);
  }

  // ------------------------------------------------------------------ assets

  function renderAssets() {
    const assets = (state.assets || []).slice();
    const filter = state.assetFilter;
    const query = state.assetSearch.trim().toLowerCase();
    const filtered = assets.filter((asset) => {
      if (filter && asset.kind !== filter) return false;
      if (query && !String(asset.value || "").toLowerCase().includes(query)) return false;
      return true;
    });
    $("assets-count").textContent = String(assets.length);
    replace($("assets-body"), filtered.map((asset) => {
      const row = document.createElement("tr");
      row.title = asset.id ? `id: ${asset.id}` : "";
      const kindCell = document.createElement("td");
      kindCell.appendChild(el("span", "chip", asset.kind ? labelAssetKind(asset.kind) : labelAssetKind("artifact")));
      row.appendChild(kindCell);
      const valueCell = el("td", "title-cell", asset.value || "—");
      valueCell.style.fontFamily = "var(--mono)";
      row.appendChild(valueCell);
      const first = document.createElement("td");
      first.appendChild(el("span", "mono", fmtDateTime(asset.first_seen)));
      row.appendChild(first);
      const last = document.createElement("td");
      last.appendChild(el("span", "mono", fmtDateTime(asset.last_seen)));
      row.appendChild(last);
      return row;
    }));
    $("assets-empty").hidden = filtered.length > 0;
  }

  // ------------------------------------------------------------------- todos

  function renderTodos() {
    const todos = (state.todos || []).slice().sort((a, b) =>
      (Number(a.position) || 0) - (Number(b.position) || 0));
    $("todos-count").textContent = String(todos.length);
    replace($("todos-list"), todos.map((todo) => {
      const item = el("li", "todo");
      item.appendChild(el("span", "todo-pos", `#${String(todo.position || 0).padStart(2, "0")}`));
      item.appendChild(el("span", `todo-status ${todo.status || "pending"}`, labelStatus(todo.status || "pending")));
      const text = document.createElement("div");
      text.appendChild(el("div", "todo-title", todo.title || t("todos.untitled")));
      if (todo.detail) text.appendChild(el("div", "todo-detail", todo.detail));
      if (Array.isArray(todo.depends_on) && todo.depends_on.length) {
        text.appendChild(el("div", "todo-deps", t("todos.dependsOn", { deps: todo.depends_on.join(", ") })));
      }
      item.appendChild(text);
      return item;
    }));
    $("todos-empty").hidden = todos.length > 0;
  }

  // ------------------------------------------------- enlarged-font SVG graph

  const CARD_W = 294;
  const CARD_H = 106;

  function resetGraphView() {
    state.graphSeq += 1;
    if (state.graphRefreshTimer) {
      window.clearTimeout(state.graphRefreshTimer);
      state.graphRefreshTimer = null;
    }
    state.graph = null;
    state.selectedNodeId = "";
    state.graphViewport = { scale: 1, tx: 0, ty: 0, baseWidth: 1180, baseHeight: 680 };
    renderGraph();
  }

  async function ensureGraph() {
    const projectId = state.projectId;
    const reqSeq = ++state.graphSeq;
    const isCurrent = () => reqSeq === state.graphSeq && projectId === state.projectId;
    if (!projectId) return false;
    try {
      const graph = await api(`/api/projects/${encodeURIComponent(projectId)}/graph`);
      if (!isCurrent()) return false;
      state.graph = graph;
      return true;
    } catch (error) {
      if (!isCurrent()) return false;
      if (error.status !== 401) toast(t("toast.graphUnavailable", { message: error.message }), "bad");
      return false;
    }
  }

  const GRAPH_LAYERS = [
    { kinds: ["goal"], key: "goal" },
    { kinds: ["intent"], key: "intent" },
    { kinds: ["fact"], key: "fact" },
    { kinds: ["finding"], key: "finding" },
    { kinds: ["hint", "note", "guide"], key: "context" },
  ];

  function graphLayerFor(kind) {
    if (kind === "goal") return 0;
    if (kind === "intent") return 1;
    if (kind === "fact") return 2;
    if (kind === "finding") return 3;
    return 4;
  }

  function layoutLayeredCards(nodes) {
    const groups = GRAPH_LAYERS.map(() => []);
    for (const node of nodes) groups[graphLayerFor(node.kind)].push(node);
    const positions = new Map();
    const layerLabels = [];
    const leftPad = 128;
    const colGap = 28;
    const rowGap = 26;
    const bandGap = 38;
    const maxPerRow = 3;
    const contentWidth = leftPad + maxPerRow * CARD_W + (maxPerRow - 1) * colGap + 48;
    let y = 26;
    for (let idx = 0; idx < groups.length; idx += 1) {
      const items = groups[idx];
      if (!items.length) continue;
      const rows = Math.ceil(items.length / maxPerRow);
      const bandTop = y;
      const bandHeight = rows * CARD_H + (rows - 1) * rowGap + 24;
      layerLabels.push({
        label: labelGraphLayer(GRAPH_LAYERS[idx].key),
        y: bandTop + bandHeight / 2,
        top: bandTop - 10,
      });
      for (let r = 0; r < rows; r += 1) {
        const rowItems = items.slice(r * maxPerRow, (r + 1) * maxPerRow);
        const totalRowW = rowItems.length * CARD_W + (rowItems.length - 1) * colGap;
        const startX = leftPad + Math.max(0, (contentWidth - leftPad - 48 - totalRowW) / 2);
        rowItems.forEach((node, c) => {
          const x = startX + c * (CARD_W + colGap);
          const cy = bandTop + 12 + r * (CARD_H + rowGap);
          positions.set(node.id, { x, y: cy, cx: x + CARD_W / 2, cy: cy + CARD_H / 2 });
        });
      }
      y = bandTop + bandHeight + bandGap;
    }
    return {
      positions,
      layerLabels,
      width: Math.max(1060, Math.round(contentWidth)),
      height: Math.max(540, Math.round(y + 18)),
    };
  }

  function wrapCardTitle(text, maxCharsPerLine = 22, maxLines = 2) {
    const clean = String(text || "").replace(/\s+/g, " ").trim();
    if (!clean) return [""];
    const lines = [];
    let remaining = clean;
    while (remaining.length > 0 && lines.length < maxLines) {
      // CJK characters count roughly 1.7x Latin width
      let weight = 0;
      let cut = 0;
      for (let i = 0; i < remaining.length; i += 1) {
        const code = remaining.charCodeAt(i);
        weight += code > 255 ? 1.75 : 1;
        if (weight > maxCharsPerLine) break;
        cut = i + 1;
      }
      if (cut >= remaining.length) {
        lines.push(remaining);
        remaining = "";
        break;
      }
      if (lines.length === maxLines - 1) {
        const slice = remaining.slice(0, Math.max(1, cut - 1)).trimEnd();
        lines.push(`${slice}…`);
        remaining = "";
        break;
      }
      // Prefer breaking on space for Latin text
      let breakAt = cut;
      const lastSpace = remaining.slice(0, cut + 1).lastIndexOf(" ");
      if (lastSpace > Math.floor(cut * 0.55)) breakAt = lastSpace;
      lines.push(remaining.slice(0, breakAt).trimEnd());
      remaining = remaining.slice(breakAt).trimStart();
    }
    return lines;
  }

  function applyGraphTransform() {
    const viewportGroup = $("graph-viewport-group");
    const vp = state.graphViewport;
    if (viewportGroup) {
      viewportGroup.setAttribute("transform", `translate(${vp.tx.toFixed(1)} ${vp.ty.toFixed(1)}) scale(${vp.scale.toFixed(3)})`);
    }
    const pctEl = $("graph-zoom-pct");
    if (pctEl) pctEl.textContent = `${Math.round(vp.scale * 100)}%`;
  }

  function zoomGraph(factor, pivotSvgX, pivotSvgY) {
    const vp = state.graphViewport;
    const prev = vp.scale;
    const next = Math.max(0.45, Math.min(2.4, prev * factor));
    if (Math.abs(next - prev) < 0.001) return;
    const px = pivotSvgX !== undefined ? pivotSvgX : vp.baseWidth / 2;
    const py = pivotSvgY !== undefined ? pivotSvgY : vp.baseHeight / 2;
    const ratio = next / prev;
    vp.tx = px - (px - vp.tx) * ratio;
    vp.ty = py - (py - vp.ty) * ratio;
    vp.scale = next;
    applyGraphTransform();
  }

  function fitGraph() {
    state.graphViewport.scale = 1;
    state.graphViewport.tx = 0;
    state.graphViewport.ty = 0;
    applyGraphTransform();
  }

  function renderGraph() {
    const svg = $("graph-svg");
    const empty = $("graph-empty");
    const graph = state.graph;
    const allNodes = (graph && Array.isArray(graph.nodes)) ? graph.nodes : [];
    const allEdges = (graph && Array.isArray(graph.edges)) ? graph.edges : [];
    const assets = (graph && Array.isArray(graph.assets)) ? graph.assets : [];

    $("graph-count").textContent = t("graph.counts", {
      nodes: allNodes.length,
      edges: allEdges.length,
      assets: assets.length,
    });

    if (!allNodes.length) {
      svg.setAttribute("hidden", "");
      empty.hidden = false;
      replace($("graph-detail"), [el("p", "muted", t("graph.selectPrompt"))]);
      renderGraphLegend([]);
      return;
    }

    const q = state.graphSearch.trim().toLowerCase();
    const visibleNodes = allNodes.filter((n) => {
      const k = KIND_STYLE[n.kind] ? n.kind : "note";
      if (state.graphHiddenKinds.has(k)) return false;
      if (q) {
        const hay = `${n.kind || ""} ${n.title || ""} ${n.body || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    empty.hidden = visibleNodes.length > 0;
    if (!visibleNodes.length) {
      svg.setAttribute("hidden", "");
      renderGraphLegend(allNodes);
      return;
    }
    svg.removeAttribute("hidden");

    const layout = layoutLayeredCards(visibleNodes);
    const positions = layout.positions;
    state.graphViewport.baseWidth = layout.width;
    state.graphViewport.baseHeight = layout.height;
    svg.setAttribute("viewBox", `0 0 ${layout.width} ${layout.height}`);

    const defs = svgEl("defs");
    const marker = svgEl("marker", {
      id: "aria-x-arrow", markerWidth: 9, markerHeight: 9, refX: 8, refY: 4.5, orient: "auto",
    });
    marker.appendChild(svgEl("path", { d: "M0,1 L8,4.5 L0,8 z", fill: "var(--d-edge)" }));
    const activeMarker = svgEl("marker", {
      id: "aria-x-arrow-active", markerWidth: 9, markerHeight: 9, refX: 8, refY: 4.5, orient: "auto",
    });
    activeMarker.appendChild(svgEl("path", { d: "M0,1 L8,4.5 L0,8 z", fill: "var(--gn-edge-active)" }));
    defs.append(marker, activeMarker);

    const viewport = svgEl("g", { id: "graph-viewport-group" });
    const layerLayer = svgEl("g", { "aria-hidden": "true" });
    for (const layer of layout.layerLabels) {
      layerLayer.appendChild(svgEl("line", {
        x1: 112, y1: layer.top.toFixed(1), x2: layout.width - 24, y2: layer.top.toFixed(1),
        class: "layer-rule",
      }));
      const layerLabel = svgEl("text", { x: 20, y: layer.y.toFixed(1), class: "layer-label" });
      layerLabel.textContent = layer.label;
      layerLayer.appendChild(layerLabel);
    }

    const edgeLayer = svgEl("g", { "aria-hidden": "true" });
    const nodeLayer = svgEl("g", {});
    const nodeById = new Map(visibleNodes.map((node) => [node.id, node]));

    for (const edge of allEdges) {
      const a = positions.get(edge.src_id);
      const b = positions.get(edge.dst_id);
      if (!a || !b) continue;
      const sx = a.cx;
      const sy = a.y + CARD_H;
      const tx = b.cx;
      const ty = b.y;
      const midY = (sy + ty) / 2;
      const d = Math.abs(a.y - b.y) < 10
        ? `M ${a.x + CARD_W} ${a.cy} L ${b.x} ${b.cy}`
        : `M ${sx.toFixed(1)} ${sy.toFixed(1)} C ${sx.toFixed(1)} ${midY.toFixed(1)}, ${tx.toFixed(1)} ${midY.toFixed(1)}, ${tx.toFixed(1)} ${(ty - 4).toFixed(1)}`;
      const path = svgEl("path", {
        d,
        class: "edge",
        "data-src": edge.src_id,
        "data-dst": edge.dst_id,
        "marker-end": "url(#aria-x-arrow)",
      });
      const title = svgEl("title");
      title.textContent = `${edge.rel || "edge"}: ${(nodeById.get(edge.src_id) || {}).title || edge.src_id} → ${(nodeById.get(edge.dst_id) || {}).title || edge.dst_id}`;
      path.appendChild(title);
      edgeLayer.appendChild(path);
    }

    for (const node of visibleNodes) {
      const pos = positions.get(node.id);
      const normKind = KIND_STYLE[node.kind] ? node.kind : "note";
      const meta = node.meta || {};
      const headerText = meta.severity
        ? `${labelNodeKind(normKind).toUpperCase()} · ${labelSeverity(meta.severity).toUpperCase()}`
        : labelNodeKind(normKind).toUpperCase();

      const group = svgEl("g", {
        class: `node-group node-${normKind}${node.id === state.selectedNodeId ? " node-selected" : ""}`,
        tabindex: "0",
        role: "button",
        "aria-label": `${node.kind}: ${node.title || "(untitled)"} [${node.status || "open"}]`,
        "data-id": node.id,
      });

      group.appendChild(svgEl("rect", {
        class: "node-card-bg",
        x: pos.x.toFixed(1),
        y: pos.y.toFixed(1),
        width: CARD_W,
        height: CARD_H,
      }));

      const head = svgEl("text", {
        class: "node-kind-header",
        x: (pos.x + 14).toFixed(1),
        y: (pos.y + 26).toFixed(1),
      });
      head.textContent = headerText;
      group.appendChild(head);

      const statusTag = svgEl("text", {
        class: "node-status-tag",
        x: (pos.x + CARD_W - 14).toFixed(1),
        y: (pos.y + 25).toFixed(1),
        "text-anchor": "end",
      });
      statusTag.textContent = labelStatus(node.status || "open");
      group.appendChild(statusTag);

      const wrapped = wrapCardTitle(node.title || t("graph.untitledNode"), 22, 2);
      wrapped.forEach((line, idx) => {
        const txt = svgEl("text", {
          class: "node-label",
          x: (pos.x + 14).toFixed(1),
          y: (pos.y + 56 + idx * 24).toFixed(1),
        });
        txt.textContent = line;
        group.appendChild(txt);
      });

      const title = svgEl("title");
      title.textContent = `${node.kind}: ${node.title || ""}\n${node.status || "open"}`;
      group.appendChild(title);

      group.addEventListener("click", (ev) => {
        if (ev && typeof ev.stopPropagation === "function") ev.stopPropagation();
        selectNode(node.id);
      });
      group.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          selectNode(node.id);
        }
      });
      nodeLayer.appendChild(group);
    }

    viewport.append(layerLayer, edgeLayer, nodeLayer);
    svg.replaceChildren(defs, viewport);
    applyGraphTransform();
    renderGraphLegend(allNodes);

    if (state.selectedNodeId) {
      applyNodeLineageHighlight(state.selectedNodeId);
    }
    const selected = allNodes.find((node) => node.id === state.selectedNodeId);
    renderNodeDetail(selected || null, graph);
  }

  function renderGraphLegend(nodes) {
    const present = new Set(nodes.map((node) => (KIND_STYLE[node.kind] ? node.kind : "note")));
    const order = ["goal", "intent", "fact", "finding", "hint", "guide", "note"];
    replace($("graph-legend"), order.filter((kind) => present.has(kind)).map((kind) => {
      const muted = state.graphHiddenKinds.has(kind);
      const item = el("button", `legend-item${muted ? " is-muted" : ""}`);
      item.type = "button";
      const swatch = el("span", "legend-swatch");
      swatch.style.background = KIND_STYLE[kind].color;
      item.append(swatch, el("span", null, labelNodeKind(kind)));
      item.addEventListener("click", () => {
        if (state.graphHiddenKinds.has(kind)) state.graphHiddenKinds.delete(kind);
        else state.graphHiddenKinds.add(kind);
        renderGraph();
      });
      return item;
    }));
  }

  function applyNodeLineageHighlight(nodeId) {
    const edges = (state.graph && state.graph.edges) || [];
    const related = new Set();
    if (nodeId) {
      related.add(nodeId);
      for (const e of edges) {
        if (e.src_id === nodeId) related.add(e.dst_id);
        if (e.dst_id === nodeId) related.add(e.src_id);
      }
    }
    for (const group of document.querySelectorAll("#graph-svg .node-group")) {
      const id = group.getAttribute("data-id");
      group.classList.toggle("node-selected", Boolean(nodeId && id === nodeId));
      group.classList.toggle("is-dim", Boolean(nodeId && !related.has(id)));
    }
    for (const edge of document.querySelectorAll("#graph-svg .edge")) {
      const src = edge.getAttribute("data-src");
      const dst = edge.getAttribute("data-dst");
      const hit = Boolean(nodeId && (src === nodeId || dst === nodeId));
      edge.classList.toggle("is-highlight", hit);
      edge.classList.toggle("is-dim", Boolean(nodeId && !hit));
      edge.setAttribute("marker-end", hit ? "url(#aria-x-arrow-active)" : "url(#aria-x-arrow)");
    }
  }

  function selectNode(nodeId) {
    state.selectedNodeId = nodeId;
    applyNodeLineageHighlight(nodeId);
    const nodes = (state.graph && state.graph.nodes) || [];
    const node = nodes.find((item) => item.id === nodeId) || null;
    renderNodeDetail(node, state.graph);
  }

  function renderNodeDetail(node, graph) {
    const pane = $("graph-detail");
    if (!node) {
      replace(pane, [el("p", "muted", t("graph.selectPrompt"))]);
      return;
    }
    const meta = node.meta || {};
    const children = [];
    const kind = KIND_STYLE[node.kind] ? node.kind : "note";
    const kindChip = el("span", "chip", labelNodeKind(node.kind || "note"));
    kindChip.style.borderColor = KIND_STYLE[kind].color;
    kindChip.style.color = KIND_STYLE[kind].color;
    const metaRow = el("div", "detail-meta");
    metaRow.appendChild(kindChip);
    metaRow.appendChild(el("span", null, t("graph.nodeStatus", { status: labelStatus(node.status || "open") })));
    if (meta.severity) metaRow.appendChild(el("span", `sev sev-${severityClass(meta.severity)}`, labelSeverity(meta.severity)));
    children.push(el("h3", null, node.title || t("graph.untitledNode")));
    children.push(metaRow);
    children.push(el("div", "body-text", node.body || t("graph.noBody")));
    if (meta.confidence || meta.cvss) {
      children.push(el("p", "detail-meta",
        [
          meta.confidence ? t("graph.nodeConfidence", { confidence: meta.confidence }) : "",
          meta.cvss ? t("graph.nodeCvss", { cvss: meta.cvss }) : "",
        ].filter(Boolean).join(" · ")));
    }
    children.push(el("p", "detail-meta", t("graph.nodeMeta", { id: node.id, seq: node.seq ?? "—" })));

    const edges = (graph && graph.edges) || [];
    const nodes = (graph && graph.nodes) || [];
    const byId = new Map(nodes.map((item) => [item.id, item]));
    const neighbors = [];
    for (const edge of edges) {
      if (edge.src_id === node.id && byId.has(edge.dst_id)) {
        neighbors.push({ dir: "→", rel: edge.rel, node: byId.get(edge.dst_id) });
      } else if (edge.dst_id === node.id && byId.has(edge.src_id)) {
        neighbors.push({ dir: "←", rel: edge.rel, node: byId.get(edge.src_id) });
      }
    }
    if (neighbors.length) {
      const box = el("div", "graph-nbr");
      box.appendChild(el("div", "stat-label", t("graph.connections")));
      for (const neighbor of neighbors.slice(0, 12)) {
        const button = el("button", null, `${neighbor.dir} ${neighbor.rel || "related"}: ${neighbor.node.title || neighbor.node.id}`);
        button.type = "button";
        button.addEventListener("click", () => selectNode(neighbor.node.id));
        box.appendChild(button);
      }
      children.push(box);
    }
    replace(pane, children);
  }

  function wireGraphInteractions() {
    const canvas = $("graph-canvas");
    const svg = $("graph-svg");
    if (!canvas || !svg) return;
    let dragging = false;
    let startX = 0;
    let startY = 0;
    let startTx = 0;
    let startTy = 0;

    canvas.addEventListener("wheel", (event) => {
      if (!state.graph || !state.graph.nodes || !state.graph.nodes.length) return;
      event.preventDefault();
      let pivotX = state.graphViewport.baseWidth / 2;
      let pivotY = state.graphViewport.baseHeight / 2;
      if (typeof svg.getBoundingClientRect === "function") {
        const rect = svg.getBoundingClientRect();
        if (rect.width > 0 && rect.height > 0) {
          pivotX = ((event.clientX - rect.left) / rect.width) * state.graphViewport.baseWidth;
          pivotY = ((event.clientY - rect.top) / rect.height) * state.graphViewport.baseHeight;
        }
      }
      const factor = event.deltaY < 0 ? 1.12 : 0.89;
      zoomGraph(factor, pivotX, pivotY);
    }, { passive: false });

    canvas.addEventListener("dblclick", () => {
      if (!state.graph || !state.graph.nodes || !state.graph.nodes.length) return;
      zoomGraph(1.25);
    });

    canvas.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      if (event.target && typeof event.target.closest === "function" && event.target.closest(".node-group")) return;
      dragging = true;
      startX = event.clientX;
      startY = event.clientY;
      startTx = state.graphViewport.tx;
      startTy = state.graphViewport.ty;
      canvas.classList.add("is-panning");
    });

    window.addEventListener("pointermove", (event) => {
      if (!dragging) return;
      const rect = typeof svg.getBoundingClientRect === "function" ? svg.getBoundingClientRect() : { width: 1, height: 1 };
      const scaleX = rect.width > 0 ? state.graphViewport.baseWidth / rect.width : 1;
      const scaleY = rect.height > 0 ? state.graphViewport.baseHeight / rect.height : 1;
      state.graphViewport.tx = startTx + (event.clientX - startX) * scaleX;
      state.graphViewport.ty = startTy + (event.clientY - startY) * scaleY;
      applyGraphTransform();
    });

    window.addEventListener("pointerup", () => {
      if (!dragging) return;
      dragging = false;
      canvas.classList.remove("is-panning");
    });
  }

  // ------------------------------------------------ timeline + drawer SSE

  function passesTimelineFilters(item) {
    if (state.timelineType && item.type !== state.timelineType) return false;
    const query = state.timelineFilter.trim().toLowerCase();
    if (!query) return true;
    const haystack = `${item.type} ${JSON.stringify(item.data || {})}`.toLowerCase();
    return haystack.includes(query);
  }

  function passesDrawerSseFilter(item) {
    const f = state.drawerSseFilter;
    if (f === "all") return true;
    const type = String(item.type || "").toLowerCase();
    if (f === "findings") return type.includes("finding") || type.includes("loot") || type.includes("approval") || type === "hint";
    if (f === "tools") return type.includes("tool") || type.includes("task") || type.includes("asset") || type.includes("run.");
    return true;
  }

  function drawerItemTone(item) {
    const type = String(item.type || "").toLowerCase();
    if (type.includes("finding") || type.includes("error") || type.includes("failed")) return "tone-bad";
    if (type.includes("approval") || type.includes("denied") || type.includes("injection")) return "tone-warn";
    if (type === "hint") return "tone-hint";
    if (type.includes("completed") || type.includes("ready")) return "tone-ok";
    return "";
  }

  function summarizeEvent(item) {
    const data = item.data || {};
    for (const key of ["message", "title", "reason", "summary", "error", "status", "command", "url", "content"]) {
      if (typeof data[key] === "string" && data[key].trim()) return data[key];
    }
    const keys = Object.keys(data);
    if (!keys.length) return "";
    let text;
    try { text = JSON.stringify(data); } catch { text = String(data); }
    return text.length > 180 ? `${text.slice(0, 179)}…` : text;
  }

  function buildDrawerSseCard(item, { animate = false } = {}) {
    const tone = drawerItemTone(item);
    const card = el("div", `ax-sse-item ${tone}${animate ? " is-fresh" : ""}`);
    const head = el("div", "ax-sse-item-head");
    head.appendChild(el("span", "ax-sse-item-type", item.type || "event"));
    head.appendChild(el("span", "ax-sse-item-time", fmtClock(item.ts)));
    card.appendChild(head);
    card.appendChild(el("div", "ax-sse-item-msg", summarizeEvent(item) || t("timeline.noPayload")));
    return card;
  }

  function scrollDrawerSseToLatest({ smooth = true } = {}) {
    const feed = $("drawer-sse-feed");
    if (!feed) return;
    const reduced = typeof window !== "undefined" && typeof window.matchMedia === "function"
      && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const useSmooth = Boolean(smooth && !reduced);
    if (typeof feed.scrollTo === "function") {
      feed.scrollTo({ top: 0, behavior: useSmooth ? "smooth" : "auto" });
    }
    if (!useSmooth || typeof feed.scrollTo !== "function") {
      feed.scrollTop = 0;
    }
  }

  function setDrawerSseFilter(filter) {
    const next = filter || "all";
    state.drawerSseFilter = next;
    for (const p of document.querySelectorAll("[data-sse-filter]")) {
      p.classList.toggle("is-active", (p.getAttribute("data-sse-filter") || "all") === next);
    }
    renderDrawerSseFeed();
  }

  function appendDrawerSseItem(item, { animate = false, scrollToTop = false } = {}) {
    const feed = $("drawer-sse-feed");
    if (!feed || !passesDrawerSseFilter(item)) return;
    const wasNearTop = (Number(feed.scrollTop) || 0) <= 48;
    const empty = $("drawer-sse-empty");
    if (empty) empty.hidden = true;
    const card = buildDrawerSseCard(item, { animate });
    if (typeof feed.prepend === "function") feed.prepend(card);
    else feed.appendChild(card);
    while (feed.children.length > 60) {
      const last = feed.lastElementChild || feed.children[feed.children.length - 1];
      if (!last || last.id === "drawer-sse-empty") break;
      last.remove();
    }
    if (scrollToTop) {
      scrollDrawerSseToLatest({ smooth: true });
    } else if (animate && wasNearTop) {
      scrollDrawerSseToLatest({ smooth: false });
    }
  }

  function renderDrawerSseFeed() {
    const feed = $("drawer-sse-feed");
    if (!feed) return;
    const filtered = state.events.filter(passesDrawerSseFilter).slice(-50).reverse();
    const empty = $("drawer-sse-empty") || el("p", "muted small", t("drawer.sseEmpty"));
    empty.id = "drawer-sse-empty";
    empty.textContent = t("drawer.sseEmpty");
    empty.hidden = filtered.length > 0;
    replace(feed, [...filtered.map((item) => buildDrawerSseCard(item, { animate: false })), empty]);
  }

  function timelineRow(item) {
    const row = el("li", "tl-item");
    row.dataset.eventId = item.id;
    row.appendChild(el("span", "tl-time", fmtClock(item.ts)));
    row.appendChild(el("span", `tl-type type-${String(item.type).replace(/\./g, "\\.")}`, item.type || "event"));
    const message = el("div", "tl-message");
    message.appendChild(el("div", null, summarizeEvent(item) || t("timeline.noPayload")));
    const details = document.createElement("details");
    details.appendChild(el("summary", null, t("timeline.dataSummary")));
    let pretty;
    try { pretty = JSON.stringify(item.data, null, 2); } catch { pretty = String(item.data); }
    details.appendChild(el("pre", null, pretty));
    message.appendChild(details);
    row.appendChild(message);
    return row;
  }

  function appendTimelineItem(item) {
    if (!passesTimelineFilters(item)) return;
    const log = $("timeline-log");
    log.appendChild(timelineRow(item));
    while (log.children.length > 600) log.firstElementChild.remove();
    $("timeline-empty").hidden = true;
    $("timeline-pulse").classList.add("on");
    window.setTimeout(() => $("timeline-pulse").classList.remove("on"), 900);
    scrollTimeline();
  }

  function renderTimeline() {
    const filtered = state.events.filter(passesTimelineFilters);
    const log = $("timeline-log");
    replace(log, filtered.slice(-600).map(timelineRow));
    $("timeline-empty").hidden = filtered.length > 0;
    $("timeline-count").textContent = String(state.events.length);
    scrollTimeline();
  }

  function renderTimelineEvents() {
    renderTimeline();
  }

  function scrollTimeline() {
    if (!$("timeline-autoscroll").checked || state.timelinePaused) return;
    const log = $("timeline-log");
    log.scrollTop = log.scrollHeight;
  }

  function updateTypeSelect() {
    const select = $("timeline-type");
    const current = state.timelineType || select.value;
    const types = Array.from(state.eventTypes).sort();
    replace(select, [(() => {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = t("timeline.allTypes");
      return option;
    })(), ...types.map((type) => {
      const option = document.createElement("option");
      option.value = type;
      option.textContent = type;
      return option;
    })]);
    select.value = types.includes(current) ? current : "";
  }

  function onSseEvent(event) {
    if (event && event.type === "llm_delta") {
      let delta = {};
      try { delta = event.data ? JSON.parse(event.data) : {}; } catch { delta = {}; }
      state.streamChars = Number(delta.chars) || state.streamChars || 0;
      updateStreamBadge();
      return;
    }
    const rawId = event && event.lastEventId ? String(event.lastEventId) : "";
    if (rawId) {
      if (state.seenEventIds.has(rawId)) return;
      state.seenEventIds.add(rawId);
      if (state.seenEventIds.size > 1500) {
        const oldest = state.seenEventIds.values().next().value;
        if (oldest !== undefined) state.seenEventIds.delete(oldest);
      }
      state.sseLastEventId = rawId;
    }
    let data = {};
    if (event.data) {
      try { data = JSON.parse(event.data); } catch { data = { raw: event.data }; }
    }
    const item = {
      id: rawId || `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      type: event.type || "message",
      ts: (data && data.ts) || new Date().toISOString(),
      data,
    };
    state.events.push(item);
    if (state.events.length > 800) state.events.splice(0, state.events.length - 800);
    const isNewType = !state.eventTypes.has(item.type);
    state.eventTypes.add(item.type);
    if (isNewType) updateTypeSelect();
    $("timeline-count").textContent = String(state.events.length);
    if (!state.timelinePaused) appendTimelineItem(item);
    // Animate genuinely live incoming events (and always animate freshly submitted hints)
    const isLiveNew = (state.sseConnectedAt > 0 && (Date.now() - state.sseConnectedAt) > 400) || item.type === "hint";
    appendDrawerSseItem(item, { animate: isLiveNew, scrollToTop: item.type === "hint" });
    maybeRefreshForEvent(item.type);
  }

  function updateStreamBadge() {
    const node = $("sse-status");
    if (!node) return;
    if (!state.streamChars) return;
    node.textContent = `${state.streamChars} chars`;
  }

  function maybeRefreshForEvent(type) {
    if (!type) return;
    if (type.startsWith("run.") || type.startsWith("task.") || type.startsWith("node.") ||
        type.startsWith("finding.") || type.startsWith("asset.") || type.startsWith("todo.") ||
        type.startsWith("approval.") || type === "hint" || type === "budget") {
      debouncedRefresh();
      if (state.tab === "graph") {
        const scheduledProject = state.projectId;
        window.clearTimeout(state.graphRefreshTimer);
        state.graphRefreshTimer = window.setTimeout(() => {
          state.graphRefreshTimer = null;
          if (!scheduledProject || state.projectId !== scheduledProject || state.tab !== "graph") return;
          ensureGraph().then((ok) => { if (ok) renderGraph(); }).catch(() => {});
        }, 700);
      }
    }
    if (type === "report.ready" && state.tab === "report") {
      loadReport().catch(() => {});
    }
  }

  function setSseStatus(connected) {
    state.sseConnected = Boolean(connected);
    if (state.sseConnected) state.sseConnectedAt = Date.now();
    const pill = $("conn-pill");
    const text = $("conn-text");
    pill.classList.remove("ok", "bad", "idle", "live", "warn");
    if (state.sseConnected) {
      pill.classList.add("live");
      text.textContent = labelStatus("live");
      $("sse-status").textContent = t("timeline.streamLive");
    } else {
      pill.classList.add("idle");
      text.textContent = labelStatus("offline");
      $("sse-status").textContent = t("timeline.streamOffline");
    }
    $("timeline-pulse").classList.toggle("on", state.sseConnected);
  }

  const SSE_STABLE_MS = 2000;

  function disconnectSSE({ resetBackoff = true } = {}) {
    state.sseSeq += 1;
    if (resetBackoff) state.sseFailureCount = 0;
    if (state.sseReconnectTimer) {
      window.clearTimeout(state.sseReconnectTimer);
      state.sseReconnectTimer = null;
    }
    if (state.sseAbort) {
      try { state.sseAbort.abort(); } catch { /* ignore */ }
      state.sseAbort = null;
    }
    setSseStatus(false);
  }

  function scheduleSseReconnect(streamSeq, projectId, { isFailure = false } = {}) {
    if (streamSeq !== state.sseSeq || !projectId || state.projectId !== projectId) return;
    if (state.sseReconnectTimer) window.clearTimeout(state.sseReconnectTimer);
    const base = Math.max(250, Math.min(30000, Number(state.sseRetryMs) || 3000));
    let delay = base;
    if (isFailure) {
      state.sseFailureCount = Math.min((Number(state.sseFailureCount) || 0) + 1, 10);
      delay = Math.min(30000, base * (2 ** Math.min(state.sseFailureCount - 1, 6)));
    } else {
      state.sseFailureCount = 0;
    }
    state.sseReconnectTimer = window.setTimeout(() => {
      state.sseReconnectTimer = null;
      if (streamSeq !== state.sseSeq || state.projectId !== projectId) return;
      connectSSE({ preserveBackoff: true });
    }, delay);
  }

  function dispatchSseFrame(frame, streamSeq, projectId) {
    if (streamSeq !== state.sseSeq || state.projectId !== projectId) return;
    let eventType = "message";
    let eventId = null;
    const dataLines = [];
    for (const line of frame.split(/\r?\n/)) {
      if (!line || line.startsWith(":")) continue;
      const colon = line.indexOf(":");
      const field = colon === -1 ? line : line.slice(0, colon);
      let value = colon === -1 ? "" : line.slice(colon + 1);
      if (value.startsWith(" ")) value = value.slice(1);
      if (field === "event") eventType = value || "message";
      else if (field === "data") dataLines.push(value);
      else if (field === "id") {
        if (!value.includes("\u0000")) eventId = value;
      } else if (field === "retry") {
        const parsed = Number(value);
        if (Number.isFinite(parsed) && parsed > 0) {
          state.sseRetryMs = Math.max(250, Math.min(30000, parsed));
        }
      }
    }
    if (!dataLines.length) return;
    onSseEvent({
      type: eventType,
      data: dataLines.join("\n"),
      lastEventId: eventId !== null ? eventId : "",
    });
  }

  function connectSSE({ preserveBackoff = false } = {}) {
    disconnectSSE({ resetBackoff: !preserveBackoff });
    if (!state.projectId) return;
    const projectId = state.projectId;
    const streamSeq = state.sseSeq;
    const controller = typeof AbortController === "function" ? new AbortController() : null;
    state.sseAbort = controller;
    const headers = { Accept: "text/event-stream" };
    if (state.token) headers.Authorization = `Bearer ${state.token}`;
    if (state.sseLastEventId) headers["Last-Event-ID"] = state.sseLastEventId;
    const init = { method: "GET", headers, cache: "no-store" };
    if (controller) init.signal = controller.signal;
    const url = `/api/projects/${encodeURIComponent(projectId)}/events?replay=150`;

    (async () => {
      let connectedAt = null;
      try {
        const response = await fetch(url, init);
        if (streamSeq !== state.sseSeq || state.projectId !== projectId) return;
        if (!response || !response.ok) {
          setSseStatus(false);
          if (response && response.status === 401) {
            state.sseFailureCount = 0;
            noteAuthFailure();
            return;
          }
          scheduleSseReconnect(streamSeq, projectId, { isFailure: true });
          return;
        }
        connectedAt = Date.now();
        setSseStatus(true);
        const body = response.body;
        if (!body || typeof body.getReader !== "function") {
          const text = typeof response.text === "function" ? await response.text() : "";
          if (streamSeq !== state.sseSeq || state.projectId !== projectId) return;
          const parts = String(text || "").split(/\r?\n\r?\n/);
          parts.pop();
          for (const frame of parts) {
            if (frame) dispatchSseFrame(frame, streamSeq, projectId);
          }
          const isStable = (Date.now() - connectedAt) >= SSE_STABLE_MS;
          if (isStable) state.sseFailureCount = 0;
          setSseStatus(false);
          scheduleSseReconnect(streamSeq, projectId, { isFailure: !isStable });
          return;
        }
        const reader = body.getReader();
        const decoder = typeof TextDecoder === "function" ? new TextDecoder("utf-8") : null;
        let buffer = "";
        while (streamSeq === state.sseSeq && state.projectId === projectId) {
          const chunk = await reader.read();
          if (streamSeq !== state.sseSeq || state.projectId !== projectId) {
            try { reader.cancel(); } catch { /* ignore */ }
            return;
          }
          if (chunk.done) break;
          if (chunk.value !== undefined) {
            buffer += typeof chunk.value === "string"
              ? chunk.value
              : (decoder ? decoder.decode(chunk.value, { stream: true }) : String(chunk.value));
            const parts = buffer.split(/\r?\n\r?\n/);
            buffer = parts.pop() || "";
            for (const frame of parts) {
              if (frame) dispatchSseFrame(frame, streamSeq, projectId);
            }
          }
        }
        if (decoder) {
          buffer += decoder.decode();
          const tailParts = buffer.split(/\r?\n\r?\n/);
          buffer = tailParts.pop() || "";
          for (const frame of tailParts) {
            if (frame) dispatchSseFrame(frame, streamSeq, projectId);
          }
        }
        if (streamSeq !== state.sseSeq || state.projectId !== projectId) return;
        const isStable = (Date.now() - connectedAt) >= SSE_STABLE_MS;
        if (isStable) state.sseFailureCount = 0;
        setSseStatus(false);
        scheduleSseReconnect(streamSeq, projectId, { isFailure: !isStable });
      } catch (error) {
        if (controller && controller.signal && controller.signal.aborted) return;
        if (error && error.name === "AbortError") return;
        if (streamSeq !== state.sseSeq || state.projectId !== projectId) return;
        if (connectedAt !== null && (Date.now() - connectedAt) >= SSE_STABLE_MS) {
          state.sseFailureCount = 0;
        }
        setSseStatus(false);
        scheduleSseReconnect(streamSeq, projectId, { isFailure: true });
      }
    })();
  }

  // ------------------------------------------------------------------ report

  function revokeBlobUrls() {
    for (const url of state.blobUrls) URL.revokeObjectURL(url);
    state.blobUrls = [];
  }

  function escapeHtml(text) {
    return String(text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function setReportLinks(openUrl, markdownUrl) {
    const open = $("report-open");
    const markdown = $("report-markdown");
    if (openUrl) { open.href = openUrl; open.setAttribute("aria-disabled", "false"); }
    else { open.href = "#"; open.setAttribute("aria-disabled", "true"); }
    if (markdownUrl) { markdown.href = markdownUrl; markdown.setAttribute("aria-disabled", "false"); }
    else { markdown.href = "#"; markdown.setAttribute("aria-disabled", "true"); }
  }

  function stripReportDuplicateHeading(html) {
    try {
      const doc = new DOMParser().parseFromString(html, "text/html");
      const headings = Array.from(doc.querySelectorAll("h1"));
      if (headings.length >= 2) {
        const hero = headings[0];
        const body = doc.querySelector("main h1") || headings[1];
        if (body && body !== hero && body.textContent.trim() === hero.textContent.trim()) {
          body.remove();
        }
      }
      return `<!doctype html>${doc.documentElement.outerHTML}`;
    } catch {
      return html;
    }
  }

  function stripLeadingMarkdownHeading(markdown) {
    return String(markdown || "").replace(/^\uFEFF?\s*#\s+[^\r\n]+(?:\r?\n)+/, "");
  }

  function renderReportMeta() {
    const metaNode = $("report-meta");
    if (!metaNode) return;
    const info = state.reportMeta || { kind: "initial", run: null };
    const run = info.run || null;
    if (info.kind === "noProject") {
      metaNode.textContent = t("report.metaNoProject");
    } else if (info.kind === "html" && run) {
      metaNode.textContent = t("report.metaRunHtml", {
        runId: run.id,
        status: labelStatus(run.status || "unknown"),
        time: fmtDateTime(run.ended_at || run.started_at),
      });
    } else if (info.kind === "mdOnly" && run) {
      metaNode.textContent = t("report.metaRunMdOnly", {
        runId: run.id,
        status: labelStatus(run.status || "unknown"),
      });
    } else if (info.kind === "legacyMd") {
      metaNode.textContent = t("report.metaLegacyMd");
    } else if (info.kind === "empty") {
      metaNode.textContent = t("report.metaEmpty");
    } else {
      metaNode.textContent = t("report.metaInitial");
    }
  }

  function resetReportView(metaKind = "empty", { invalidate = true } = {}) {
    if (invalidate) state.reportSeq += 1;
    revokeBlobUrls();
    state.reportHtml = "";
    state.reportMd = "";
    state.reportMeta = { kind: metaKind, run: null };
    const frame = $("report-frame");
    const empty = $("report-empty");
    if (frame) {
      frame.hidden = true;
      frame.removeAttribute("srcdoc");
    }
    if (empty) empty.hidden = false;
    renderReportMeta();
    setReportLinks(null, null);
  }

  async function loadReport() {
    const projectId = state.projectId;
    const reqSeq = ++state.reportSeq;
    const isCurrent = () => reqSeq === state.reportSeq && projectId === state.projectId;

    if (!projectId) {
      resetReportView("noProject", { invalidate: false });
      return;
    }
    const frame = $("report-frame");
    const empty = $("report-empty");
    let detailForProject =
      state.detail && state.detail.project && state.detail.project.id === projectId
        ? state.detail
        : null;
    let runs = (detailForProject && Array.isArray(detailForProject.runs))
      ? detailForProject.runs.slice()
      : [];
    if (!runs.length) {
      try {
        const detail = await api(`/api/projects/${encodeURIComponent(projectId)}`);
        if (!isCurrent()) return;
        state.detail = detail;
        runs = Array.isArray(detail.runs) ? detail.runs.slice() : [];
      } catch {
        if (!isCurrent()) return;
        runs = [];
      }
    }
    runs.sort((a, b) => String(b.started_at || "").localeCompare(String(a.started_at || "")));
    for (const run of runs.slice(0, 15)) {
      const [result, md] = await Promise.all([
        fetchRaw(`/api/report/${encodeURIComponent(run.id)}`),
        fetchRaw(`/api/report/${encodeURIComponent(run.id)}?format=md`),
      ]);
      if (!isCurrent()) return;
      if (result.ok && result.text.trim()) {
        const cleaned = stripReportDuplicateHeading(result.text);
        revokeBlobUrls();
        state.reportHtml = cleaned;
        state.reportMd = "";
        frame.srcdoc = cleaned;
        frame.hidden = false;
        empty.hidden = true;
        state.reportMeta = { kind: "html", run };
        renderReportMeta();
        const htmlUrl = URL.createObjectURL(new Blob([cleaned], { type: "text/html" }));
        state.blobUrls.push(htmlUrl);
        let markdownUrl = null;
        if (md.ok && md.text.trim()) {
          state.reportMd = md.text;
          markdownUrl = URL.createObjectURL(new Blob([md.text], { type: "text/markdown" }));
          state.blobUrls.push(markdownUrl);
        }
        setReportLinks(htmlUrl, markdownUrl);
        return;
      }
      if (md.ok && md.text.trim()) {
        const markdownBody = stripLeadingMarkdownHeading(md.text);
        const html = `<!doctype html><html><head><meta charset="utf-8"><title>ARIA-X report</title>` +
          `<style>body{font-family:system-ui,sans-serif;max-width:900px;margin:36px auto;padding:0 20px;line-height:1.6;color:#1b2733;background:#fff}pre{white-space:pre-wrap;background:#f4f7fa;padding:16px;border-radius:8px;font-size:13px}</style>` +
          `</head><body><pre>${escapeHtml(markdownBody)}</pre></body></html>`;
        revokeBlobUrls();
        state.reportHtml = "";
        state.reportMd = md.text;
        frame.srcdoc = html;
        frame.hidden = false;
        empty.hidden = true;
        state.reportMeta = { kind: "mdOnly", run };
        renderReportMeta();
        const mdUrl = URL.createObjectURL(new Blob([md.text], { type: "text/markdown" }));
        state.blobUrls.push(mdUrl);
        setReportLinks(null, mdUrl);
        return;
      }
    }
    const md = await fetchRaw(`/api/projects/${encodeURIComponent(projectId)}/report`);
    if (!isCurrent()) return;
    if (md.ok && md.text.trim()) {
      const markdownBody = stripLeadingMarkdownHeading(md.text);
      const html = `<!doctype html><html><head><meta charset="utf-8"><title>ARIA-X report</title>` +
        `<style>body{font-family:system-ui,sans-serif;max-width:900px;margin:36px auto;padding:0 20px;line-height:1.6;color:#1b2733;background:#fff}pre{white-space:pre-wrap;background:#f4f7fa;padding:16px;border-radius:8px;font-size:13px}</style>` +
        `</head><body><pre>${escapeHtml(markdownBody)}</pre></body></html>`;
      revokeBlobUrls();
      state.reportHtml = "";
      state.reportMd = md.text;
      frame.srcdoc = html;
      frame.hidden = false;
      empty.hidden = true;
      state.reportMeta = { kind: "legacyMd", run: null };
      renderReportMeta();
      const mdUrl = URL.createObjectURL(new Blob([md.text], { type: "text/markdown" }));
      state.blobUrls.push(mdUrl);
      setReportLinks(null, mdUrl);
      return;
    }
    if (!isCurrent()) return;
    resetReportView("empty", { invalidate: false });
  }

  // ---------------------------------------------------------------- settings

  function renderSettings() {
    const config = state.config;
    if (!config) return;
    updateAiBadgeFromConfig();
    const publicConfig = Object.assign({}, config);
    delete publicConfig.tools;
    delete publicConfig.scope_summary;
    $("settings-config").textContent = JSON.stringify(publicConfig, null, 2);
    $("settings-version").textContent = `ARIA-X ${config.version || ""} — ${config.tagline || ""}`;

    const scope = config.scope_summary || (config.scope ? config.scope : {});
    const rows = [
      [t("settings.scopeAuthorized"), scope.authorized ? t("common.yes") : t("common.no")],
      [t("settings.scopeTargets"), (scope.targets || []).join(", ") || t("common.none")],
      [t("settings.scopeDenied"), (scope.deny || []).join(", ") || t("common.none")],
      [t("settings.scopeAllowPrivate"), scope.allow_private ? t("common.yes") : t("common.no")],
      [t("settings.scopeAllowLoopback"), scope.allow_loopback ? t("common.yes") : t("common.no")],
      [t("settings.scopeMaxRps"), scope.max_rps !== undefined ? String(scope.max_rps) : "—"],
    ];
    const dl = $("settings-scope");
    replace(dl, rows.flatMap(([key, value]) => {
      const dt = el("dt", null, key);
      const dd = document.createElement("dd");
      dd.textContent = value;
      return [dt, dd];
    }));

    const tools = Array.isArray(config.tools) ? config.tools : [];
    replace($("settings-tools"), tools.map((tool) => {
      const item = el("div", "tool");
      const head = el("div", "tool-head");
      head.appendChild(el("span", "tool-name", tool.name || "tool"));
      const risk = tool.risk || "low";
      head.appendChild(el("span", `tool-risk risk-${risk}`, labelRisk(risk)));
      if (tool.requires_scope) head.appendChild(el("span", "muted small", t("settings.toolScopeTag")));
      item.appendChild(head);
      if (tool.description) item.appendChild(el("div", "tool-desc", tool.description));
      return item;
    }));
    const input = $("token-input");
    if (input && !input.value) input.value = state.token;
  }

  async function loadSettings() {
    try {
      await loadConfig(true);
      renderSettings();
    } catch (error) {
      if (error.status !== 401) toast(t("toast.configUnavailable", { message: error.message }), "bad");
    }
  }

  function saveToken() {
    const value = $("token-input").value.trim();
    state.token = value;
    if (value) localStorage.setItem(STORAGE.token, value);
    else localStorage.removeItem(STORAGE.token);
    state.authWarned = false;
    toast(value ? t("toast.tokenSaved") : t("toast.tokenCleared"));
    connectSSE();
    refreshProject().catch(() => {});
    loadConfig(true).catch(() => {});
  }

  function clearToken() {
    state.token = "";
    localStorage.removeItem(STORAGE.token);
    $("token-input").value = "";
    toast(t("toast.tokenCleared"), "warn");
    connectSSE();
    refreshProject().catch(() => {});
  }

  // --------------------------------------------------- constellation canvas

  function initConstellationCanvas() {
    const canvas = $("bg-network");
    if (!canvas || typeof canvas.getContext !== "function") return;
    if (typeof window.requestAnimationFrame !== "function") return;
    if (typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return;
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let width = 0;
    let height = 0;
    const nodes = [];
    const COUNT = 38;

    function resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = window.innerWidth || 1280;
      height = window.innerHeight || 720;
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    resize();
    for (let i = 0; i < COUNT; i += 1) {
      nodes.push({
        x: Math.random() * width,
        y: Math.random() * height,
        vx: (Math.random() - 0.5) * 0.28,
        vy: (Math.random() - 0.5) * 0.28,
        r: 1.5 + Math.random() * 1.4,
      });
    }

    window.addEventListener("resize", resize);

    function frame() {
      if (!document.hidden) {
        ctx.clearRect(0, 0, width, height);
        const rgb = state.theme === "dark" ? "91, 138, 225" : "110, 149, 199";
        for (let i = 0; i < nodes.length; i += 1) {
          const n = nodes[i];
          n.x += n.vx;
          n.y += n.vy;
          if (n.x < 0 || n.x > width) n.vx *= -1;
          if (n.y < 0 || n.y > height) n.vy *= -1;
          ctx.fillStyle = `rgba(${rgb}, 0.55)`;
          ctx.beginPath();
          ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2);
          ctx.fill();
          for (let j = i + 1; j < nodes.length; j += 1) {
            const m = nodes[j];
            const dist = Math.hypot(n.x - m.x, n.y - m.y);
            if (dist < 145) {
              ctx.strokeStyle = `rgba(${rgb}, ${((1 - dist / 145) * 0.24).toFixed(3)})`;
              ctx.lineWidth = 1;
              ctx.beginPath();
              ctx.moveTo(n.x, n.y);
              ctx.lineTo(m.x, m.y);
              ctx.stroke();
            }
          }
        }
      }
      window.requestAnimationFrame(frame);
    }
    window.requestAnimationFrame(frame);
  }

  // -------------------------------------------------------------- lifecycle

  function startPolling() {
    if (state.pollTimer) window.clearInterval(state.pollTimer);
    state.pollTimer = window.setInterval(() => {
      if (document.hidden) return;
      refreshProject().catch(() => {});
    }, state.pollMs);
  }

  function tickElapsed() {
    if (!state.run || !state.run.run) return;
    const record = state.run.run;
    const start = Date.parse(record.started_at || "");
    if (Number.isNaN(start)) return;
    const end = record.ended_at ? Date.parse(record.ended_at) : Date.now();
    if (Number.isNaN(end)) return;
    $("run-elapsed").textContent = fmtDuration((end - start) / 1000);
  }

  function renderDynamicI18n() {
    const projectSelect = $("project-select");
    if (projectSelect && !state.projects.length && projectSelect.options && projectSelect.options.length) {
      const first = projectSelect.options[0];
      if (!first.value) first.textContent = t("topbar.noProjects");
    }
    setSseStatus(state.sseConnected);
    const pauseButton = $("timeline-pause");
    if (pauseButton) pauseButton.textContent = state.timelinePaused ? t("timeline.resume") : t("timeline.pause");
    updateTypeSelect();
    renderFindings();
    renderAssets();
    renderTodos();
    renderTimeline();
    renderDrawerSseFeed();
    renderCoverage();
    renderReportMeta();
    if (state.detail && state.detail.project) {
      renderOverview();
    } else {
      const runState = $("run-state");
      if (runState) {
        runState.className = "chip idle";
        runState.textContent = labelStatus("created");
      }
      setChip($("run-chip"), "idle", labelStatus("idle"));
      const approvalCount = $("approval-count");
      if (approvalCount) approvalCount.textContent = t("approvals.pending", { count: 0 });
      const sideApprovalText = $("sidebar-approval-text");
      if (sideApprovalText) sideApprovalText.textContent = t("sidebar.pendingApprovals", { count: 0 });
      const approvalList = $("approval-list");
      if (approvalList) replace(approvalList, [el("p", "muted small", t("approvals.selectFirst"))]);
      const budgetBars = $("budget-bars");
      if (budgetBars) replace(budgetBars, [el("p", "muted", t("budget.empty"))]);
      const runGoal = $("run-goal");
      if (runGoal) runGoal.placeholder = t("overview.runGoalPlaceholder");
    }
    if (state.graph) {
      renderGraph();
    } else {
      const graphCount = $("graph-count");
      if (graphCount) graphCount.textContent = t("graph.noNodes");
      const graphDetail = $("graph-detail");
      if (graphDetail) replace(graphDetail, [el("p", "muted", t("graph.selectPrompt"))]);
    }
    if (state.config) {
      renderSettings();
    } else {
      const settingsConfig = $("settings-config");
      if (settingsConfig) settingsConfig.textContent = t("settings.loading");
      const settingsTools = $("settings-tools");
      if (settingsTools) replace(settingsTools, [el("p", "muted", t("settings.loading"))]);
    }
  }

  function setLanguage(nextLang, { persist = true } = {}) {
    state.lang = normalizeLang(nextLang);
    if (persist) localStorage.setItem(STORAGE.lang, state.lang);
    applyStaticI18n();
    renderDynamicI18n();
  }

  function wireEvents() {
    $("project-select").addEventListener("change", (event) => {
      selectProject(event.target.value).catch(() => {});
    });
    $("btn-refresh").addEventListener("click", () => {
      refreshProject({ full: true }).catch(() => {});
      toast(t("toast.refreshed"));
    });
    $("btn-settings").addEventListener("click", () => setTab("settings", true));
    if ($("btn-export")) $("btn-export").addEventListener("click", exportSnapshotJson);

    // Sidebar & Drawer collapse toggles
    if ($("sidebar-toggle")) {
      $("sidebar-toggle").addEventListener("click", () => setSidebarCollapsed(!state.sidebarCollapsed));
    }
    if ($("drawer-collapse-btn")) {
      $("drawer-collapse-btn").addEventListener("click", () => setDrawerCollapsed(true));
    }
    if ($("drawer-open-btn")) {
      $("drawer-open-btn").addEventListener("click", () => setDrawerCollapsed(false));
    }
    if ($("sidebar-approval-btn")) {
      $("sidebar-approval-btn").addEventListener("click", () => {
        setDrawerCollapsed(false);
        const list = $("approval-list");
        if (list && typeof list.scrollIntoView === "function") list.scrollIntoView({ behavior: "smooth" });
      });
    }

    // Bottom-left Language popup (no right caret) & Theme toggle
    if ($("lang-trigger")) {
      $("lang-trigger").addEventListener("click", (ev) => {
        if (ev && typeof ev.stopPropagation === "function") ev.stopPropagation();
        const wrap = $("lang-wrap");
        const isOpen = wrap && wrap.classList && typeof wrap.classList.contains === "function"
          ? wrap.classList.contains("is-open")
          : false;
        setLangPopupOpen(!isOpen);
      });
    }
    for (const opt of document.querySelectorAll(".ax-lang-opt")) {
      opt.addEventListener("click", () => {
        const code = opt.getAttribute("data-lang");
        setLanguage(code);
        setLangPopupOpen(false);
        toast(t("toast.languageUpdated", { language: languageDisplayName(state.lang) }));
      });
    }
    if ($("theme-toggle")) {
      $("theme-toggle").addEventListener("click", () => {
        setTheme(state.theme === "dark" ? "light" : "dark");
      });
    }

    // Modals: New Engagement & Import AI
    if ($("btn-new-project")) $("btn-new-project").addEventListener("click", openCreateModal);
    if ($("btn-new-engagement")) $("btn-new-engagement").addEventListener("click", openCreateModal);
    if ($("empty-create-jump")) $("empty-create-jump").addEventListener("click", openCreateModal);
    if ($("create-modal-close")) $("create-modal-close").addEventListener("click", closeCreateModal);
    if ($("create-modal-cancel")) $("create-modal-cancel").addEventListener("click", closeCreateModal);
    if ($("create-preset-local")) $("create-preset-local").addEventListener("click", () => applyCreatePreset("local"));
    if ($("create-preset-ad")) $("create-preset-ad").addEventListener("click", () => applyCreatePreset("ad"));
    if ($("create-modal")) {
      $("create-modal").addEventListener("click", (ev) => {
        if (ev.target === $("create-modal")) closeCreateModal();
      });
    }

    if ($("btn-ai-import")) $("btn-ai-import").addEventListener("click", openAiModal);
    if ($("ai-modal-close")) $("ai-modal-close").addEventListener("click", closeAiModal);
    if ($("ai-modal-cancel")) $("ai-modal-cancel").addEventListener("click", closeAiModal);
    if ($("ai-modal")) {
      $("ai-modal").addEventListener("click", (ev) => {
        if (ev.target === $("ai-modal")) closeAiModal();
      });
    }
    for (const btn of document.querySelectorAll("[data-ai-preset]")) {
      btn.addEventListener("click", () => applyAiPreset(btn.getAttribute("data-ai-preset")));
    }
    if ($("ai-model")) {
      $("ai-model").addEventListener("input", () => {
        const activeBtn = Array.from(document.querySelectorAll("[data-ai-preset]")).find((b) =>
          b.classList && typeof b.classList.contains === "function" && b.classList.contains("is-active"));
        const key = (activeBtn && activeBtn.getAttribute("data-ai-preset")) || "deepseek";
        renderAiModelChips(key);
      });
    }
    if ($("ai-key-toggle") && $("ai-api-key")) {
      $("ai-key-toggle").addEventListener("click", () => {
        const inp = $("ai-api-key");
        const showing = inp.type === "text";
        inp.type = showing ? "password" : "text";
        $("ai-key-toggle").textContent = showing ? t("ai.showKey") : t("ai.hideKey");
      });
    }
    if ($("ai-parse-btn")) {
      $("ai-parse-btn").addEventListener("click", () => {
        const parsed = parseAiSnippet($("ai-paste-input").value);
        if (!parsed) { toast(t("toast.llmParseEmpty"), "warn"); return; }
        if (parsed.provider) $("ai-provider").value = parsed.provider;
        if (parsed.model) $("ai-model").value = parsed.model;
        if (parsed.base_url) $("ai-base-url").value = parsed.base_url;
        if (parsed.api_key) $("ai-api-key").value = parsed.api_key;
        if (parsed.planner) $("ai-planner-model").value = parsed.planner;
        if (parsed.worker) $("ai-worker-model").value = parsed.worker;
        toast(t("toast.llmParsed"));
      });
    }
    if ($("ai-copy-toml")) {
      $("ai-copy-toml").addEventListener("click", () => {
        const toml = buildLlmToml();
        if (typeof navigator !== "undefined" && navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
          navigator.clipboard.writeText(toml).then(() => toast(t("toast.tomlCopied"))).catch(() => {});
        } else {
          toast(t("toast.tomlCopied"));
        }
      });
    }
    if ($("ai-form")) {
      $("ai-form").addEventListener("submit", (ev) => { submitAiConfig(ev).catch(() => {}); });
    }

    // Run controls & Hint dock
    $("btn-start").addEventListener("click", () => { startRun().catch(() => {}); });
    if ($("btn-resume")) $("btn-resume").addEventListener("click", () => { resumeRun().catch(() => {}); });
    $("btn-stop").addEventListener("click", () => {
      if (window.confirm(t("toast.confirmStop", { runId: state.currentRunId }))) stopRun().catch(() => {});
    });
    $("run-goal").addEventListener("keydown", (event) => {
      if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
        event.preventDefault();
        startRun().catch(() => {});
      }
    });
    $("hint-form").addEventListener("submit", (event) => { submitHint(event).catch(() => {}); });
    $("hint-input").addEventListener("keydown", (event) => {
      if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
        event.preventDefault();
        submitHint(event).catch(() => {});
      }
    });
    $("create-form").addEventListener("submit", (event) => { createProject(event).catch(() => {}); });

    // Drawer SSE filters
    for (const pill of document.querySelectorAll("[data-sse-filter]")) {
      pill.addEventListener("click", () => {
        setDrawerSseFilter(pill.getAttribute("data-sse-filter") || "all");
      });
    }

    // Coverage filters & refresh
    if ($("cov-refresh")) {
      $("cov-refresh").addEventListener("click", () => {
        ensureCoverage().then((ok) => { if (ok) renderCoverage(); }).catch(() => {});
      });
    }
    for (const pill of document.querySelectorAll("[data-cov-filter]")) {
      pill.addEventListener("click", () => {
        state.coverageFilter = pill.getAttribute("data-cov-filter") || "all";
        renderCoverage();
      });
    }

    // Graph controls
    if ($("graph-search")) {
      $("graph-search").addEventListener("input", (event) => {
        state.graphSearch = event.target.value;
        renderGraph();
      });
    }
    if ($("graph-zoom-in")) $("graph-zoom-in").addEventListener("click", () => zoomGraph(1.2));
    if ($("graph-zoom-out")) $("graph-zoom-out").addEventListener("click", () => zoomGraph(0.83));
    $("graph-fit").addEventListener("click", () => {
      fitGraph();
      if (!state.graph) { ensureGraph().then((ok) => { if (ok) renderGraph(); }).catch(() => {}); }
      else renderGraph();
    });
    wireGraphInteractions();

    // Findings / Assets / Timeline / Report / Settings
    $("finding-filter").addEventListener("change", (event) => {
      state.findingFilter = event.target.value;
      renderFindings();
    });
    $("asset-filter").addEventListener("change", (event) => {
      state.assetFilter = event.target.value;
      renderAssets();
    });
    $("asset-search").addEventListener("input", (event) => {
      state.assetSearch = event.target.value;
      renderAssets();
    });
    $("timeline-filter").addEventListener("input", (event) => {
      state.timelineFilter = event.target.value;
      renderTimeline();
    });
    $("timeline-type").addEventListener("change", (event) => {
      state.timelineType = event.target.value;
      renderTimeline();
    });
    $("timeline-pause").addEventListener("click", () => {
      state.timelinePaused = !state.timelinePaused;
      const button = $("timeline-pause");
      button.textContent = state.timelinePaused ? t("timeline.resume") : t("timeline.pause");
      button.setAttribute("aria-pressed", state.timelinePaused ? "true" : "false");
      $("timeline-log").classList.toggle("timeline-paused", state.timelinePaused);
      if (!state.timelinePaused) renderTimeline();
    });
    $("timeline-clear").addEventListener("click", () => {
      state.events = [];
      renderTimeline();
      renderDrawerSseFeed();
    });
    $("btn-report-reload").addEventListener("click", () => { loadReport().catch(() => {}); });
    $("settings-refresh").addEventListener("click", () => { loadSettings().catch(() => {}); });
    $("btn-token-save").addEventListener("click", saveToken);
    $("btn-token-clear").addEventListener("click", clearToken);
    $("poll-interval").value = String(state.pollMs);
    $("poll-interval").addEventListener("change", (event) => {
      const value = Number(event.target.value) || 3000;
      state.pollMs = value;
      localStorage.setItem(STORAGE.poll, String(value));
      startPolling();
      toast(t("toast.pollUpdated", { seconds: value / 1000 }));
    });
    const langSelect = $("language-select");
    if (langSelect) {
      langSelect.value = state.lang;
      langSelect.addEventListener("change", (event) => {
        setLanguage(event.target.value);
        toast(t("toast.languageUpdated", { language: languageDisplayName(state.lang) }));
      });
    }

    // Global click-outside & Escape handlers
    document.addEventListener("click", (event) => {
      const wrap = $("lang-wrap");
      if (wrap && event.target && typeof wrap.contains === "function" && !wrap.contains(event.target)) {
        setLangPopupOpen(false);
      }
    });
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) refreshProject().catch(() => {});
    });
    window.addEventListener("beforeunload", disconnectSSE);
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        setLangPopupOpen(false);
        closeCreateModal();
        closeAiModal();
        return;
      }
      if (isTypingTarget(event.target) || event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key.toLowerCase() === "r") {
        event.preventDefault();
        refreshProject().catch(() => {});
      }
    });
  }

  async function init() {
    applyStaticI18n();
    renderDynamicI18n();
    wireTabs();
    wireEvents();
    initConstellationCanvas();
    setTab(tabFromHash() || state.tab);
    window.addEventListener("hashchange", () => {
      const fromHash = tabFromHash();
      if (fromHash && fromHash !== state.tab) setTab(fromHash);
    });
    try {
      await loadConfig();
    } catch (error) {
      if (error.status !== 401) toast(t("toast.loadConfigFailed", { message: error.message }), "bad");
    }
    try {
      await loadProjects();
    } catch (error) {
      if (error.status !== 401) toast(t("toast.loadProjectsFailed", { message: error.message }), "bad");
    }
    startPolling();
    window.setInterval(tickElapsed, 1000);
    if (state.tab === "settings") renderSettings();
  }

  document.addEventListener("DOMContentLoaded", () => { init().catch(() => {}); });
})();
