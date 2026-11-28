"use strict";

/* =========================================================
   XXT Sentinel dashboard
   ========================================================= */
const CSRF = document.querySelector('meta[name="csrf-token"]')?.content || "";
const root = document.getElementById("view-root");
const modalRoot = document.getElementById("modal-root");
const toastRoot = document.getElementById("toast-root");
const sidebar = document.getElementById("sidebar");
const backdrop = document.getElementById("sidebar-backdrop");

const state = {
  data: null,
  view: "overview",
  accountId: null,
  manageId: null,
  accountTab: "settings",
  assignmentFilter: "all",
  search: "",
  loading: true,
  modalOpen: false,
  refreshing: false,
};

const ICONS = {
  grid: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>',
  list: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3.5" cy="6" r="1"/><circle cx="3.5" cy="12" r="1"/><circle cx="3.5" cy="18" r="1"/></svg>',
  user: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="8" r="3.5"/><path d="M4.5 20c.8-3.6 3.6-5.5 7.5-5.5s6.7 1.9 7.5 5.5"/></svg>',
  mail: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="m4 7 8 6 8-6"/></svg>',
  settings: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06-2.83 2.83-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1 1.55V21h-4v-.09a1.7 1.7 0 0 0-1-1.55 1.7 1.7 0 0 0-1.87.34l-.06.06-2.83-2.83.06-.06A1.7 1.7 0 0 0 4.6 15a1.7 1.7 0 0 0-1.55-1H3v-4h.05a1.7 1.7 0 0 0 1.55-1 1.7 1.7 0 0 0-.34-1.87l-.06-.06 2.83-2.83.06.06A1.7 1.7 0 0 0 8.96 4.6a1.7 1.7 0 0 0 1-1.55V3h4v.05a1.7 1.7 0 0 0 1 1.55 1.7 1.7 0 0 0 1.87-.34l.06-.06 2.83 2.83-.06.06A1.7 1.7 0 0 0 19.4 9c.2.6.77 1 1.55 1H21v4h-.05c-.78 0-1.35.4-1.55 1Z"/></svg>',
  clock: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></svg>',
  check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m5 12 4.5 4.5L19 7"/></svg>',
  alert: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M12 3 2.8 20h18.4L12 3Z"/><path d="M12 9v4.5M12 17h.01"/></svg>',
  plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
  external: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 4h6v6M20 4l-9 9"/><path d="M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5"/></svg>',
  book: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v16H6.5A2.5 2.5 0 0 0 4 21.5v-16Z"/><path d="M4 18.5A2.5 2.5 0 0 1 6.5 16H20"/></svg>',
  radar: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.5"/><path d="M12 12 18 6"/></svg>',
  arrow: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
};

const STATUS = {
  ok: { label: "运行中", dot: "is-ok", tone: "badge-sage" },
  partial: { label: "部分可读", dot: "is-warn", tone: "badge-amber" },
  scanning: { label: "扫描中", dot: "is-ok", tone: "badge-sage" },
  queued: { label: "排队中", dot: "is-warn", tone: "badge-muted" },
  new: { label: "待连接", dot: "is-muted", tone: "badge-muted" },
  needs_setup: { label: "待选课程", dot: "is-warn", tone: "badge-amber" },
  login_required: { label: "需重新登录", dot: "is-error", tone: "badge-danger" },
  captcha: { label: "需验证码", dot: "is-error", tone: "badge-danger" },
  risk_control: { label: "风控冷静期", dot: "is-error", tone: "badge-danger" },
  rate_limited: { label: "被限流", dot: "is-warn", tone: "badge-amber" },
  error: { label: "异常", dot: "is-error", tone: "badge-danger" },
  paused: { label: "已暂停", dot: "is-muted", tone: "badge-muted" },
};

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[ch]));
}

function icon(name) { return ICONS[name] || ""; }

function statusInfo(status) {
  return STATUS[status] || { label: status || "未知", dot: "is-muted", tone: "badge-muted" };
}

function initial(name) {
  const trimmed = String(name || "?").trim();
  return esc(trimmed.slice(0, 1).toUpperCase() || "?");
}

function toneFor(id) {
  return `avatar-tone-${(Number(id) % 4) + 1}`;
}

function fmtDeadline(value, withYear = false) {
  if (!value) return "未知";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "未知";
  const opts = withYear
    ? { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }
    : { timeZone: "Asia/Shanghai", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false };
  return new Intl.DateTimeFormat("zh-CN", opts).format(date).replace(/\//g, "-");
}

function fmtFullDeadline(value) {
  if (!value) return "未知";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "未知";
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hour12: false,
  }).format(date).replace(/\//g, "-");
}

function relTime(value) {
  if (!value) return "";
  const then = new Date(value).getTime();
  if (Number.isNaN(then)) return "";
  const diff = Math.max(0, Date.now() - then);
  const min = Math.floor(diff / 60000);
  if (min < 1) return "刚刚";
  if (min < 60) return `${min} 分钟前`;
  const hr = Math.floor(min / 60);
  if (hr < 24) return `${hr} 小时前`;
  return `${Math.floor(hr / 24)} 天前`;
}

function formatOffset(minutes) {
  if (minutes % 1440 === 0) return `${minutes / 1440} 天`;
  if (minutes % 60 === 0) return `${minutes / 60} 小时`;
  return `${minutes} 分钟`;
}

function remainingParts(seconds) {
  if (seconds === null || seconds === undefined) return { text: "时间未知", cls: "is-unknown" };
  if (seconds <= 0) return { text: "已截止", cls: "is-overdue" };
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  let text;
  if (days > 0) text = `${days} 天 ${hours} 小时`;
  else if (hours > 0) text = `${hours} 小时 ${minutes} 分`;
  else text = `${Math.max(1, minutes)} 分钟`;
  const cls = seconds <= 3600 ? "is-urgent" : seconds <= 86400 ? "is-soon" : "";
  return { text, cls };
}

function countdownHtml(deadline, remainingSeconds) {
  const parts = remainingParts(remainingSeconds);
  return `<span class="countdown ${parts.cls}" data-deadline="${esc(deadline || "")}">${esc(parts.text)}</span>`;
}

function safeLink(url) {
  try {
    const parsed = new URL(url);
    const host = parsed.hostname.toLowerCase();
    if (parsed.protocol === "https:" && (host === "chaoxing.com" || host.endsWith(".chaoxing.com"))) {
      return parsed.href;
    }
  } catch (_) { /* ignore */ }
  return "";
}

function accountById(id) {
  return (state.data?.accounts || []).find((a) => a.id === Number(id)) || null;
}

function currentAccount() {
  return state.accountId ? accountById(state.accountId) : null;
}

function scopedAssignments() {
  const rows = state.data?.assignments || [];
  return state.accountId ? rows.filter((a) => a.account_id === state.accountId) : rows;
}

function sortedForAttention(rows) {
  return [...rows].sort((a, b) => {
    if (!a.deadline && !b.deadline) return 0;
    if (!a.deadline) return 1;
    if (!b.deadline) return -1;
    return new Date(a.deadline) - new Date(b.deadline);
  });
}

function nextDeadline(rows) {
  return sortedForAttention(rows.filter((a) => a.remaining_seconds > 0))[0] || null;
}

async function api(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = { ...(options.headers || {}) };
  if (method !== "GET" && method !== "HEAD") headers["X-CSRF-Token"] = CSRF;
  if (options.body && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
  // Relative URLs keep the app usable behind reverse-proxy path prefixes.
  const url = path.startsWith("/") ? path.slice(1) : path;
  const res = await fetch(url, { credentials: "same-origin", ...options, method, headers });
  let data = {};
  try { data = await res.json(); } catch (_) { /* ignore */ }
  if (res.status === 401) {
    window.location.replace("./");
    throw new Error("登录已过期");
  }
  if (!res.ok) throw new Error(data.detail || `请求失败（${res.status}）`);
  return data;
}

function toast(message, type = "info", ms = 4200) {
  const node = document.createElement("div");
  node.className = `toast is-${type}`;
  const mark = type === "success" ? "✓" : type === "error" ? "!" : type === "warn" ? "!" : "i";
  node.innerHTML = `<span class="toast-mark">${mark}</span><span>${esc(message)}</span>`;
  toastRoot.appendChild(node);
  window.setTimeout(() => {
    node.classList.add("is-leaving");
    window.setTimeout(() => node.remove(), 220);
  }, ms);
}

function setServiceState() {
  const dot = document.getElementById("service-dot");
  const text = document.getElementById("service-text");
  if (!state.data) {
    dot.className = "status-dot is-muted";
    text.textContent = "连接中…";
    return;
  }
  const stats = state.data.stats;
  if (stats.accounts_attention > 0) {
    dot.className = "status-dot is-warn";
    text.textContent = `${stats.accounts_attention} 个账号需处理`;
  } else if (stats.accounts_ok > 0) {
    dot.className = "status-dot is-ok";
    text.textContent = `${stats.accounts_ok}/${stats.accounts_total} 个账号在线`;
  } else {
    dot.className = "status-dot is-muted";
    text.textContent = "等待添加账号";
  }
}

function renderStaticIcons() {
  document.querySelectorAll("[data-icon]").forEach((node) => {
    const name = node.getAttribute("data-icon");
    if (ICONS[name]) node.innerHTML = ICONS[name];
  });
}

function renderSidebar() {
  const accounts = state.data?.accounts || [];
  const list = document.getElementById("sidebar-accounts");
  const allActive = !state.accountId;
  let html = `
    <button class="sidebar-account ${allActive ? "is-active" : ""}" type="button" data-action="select-all-accounts">
      <span class="avatar avatar-tone-4">全</span>
      <span class="sidebar-account-copy">
        <span class="sidebar-account-name">全部账号</span>
        <span class="sidebar-account-meta">${accounts.length} 个账号 · ${state.data?.stats?.pending || 0} 项未完成</span>
      </span>
    </button>`;
  for (const account of accounts) {
    const info = statusInfo(account.status);
    html += `
      <button class="sidebar-account ${state.accountId === account.id ? "is-active" : ""}" type="button"
              data-action="select-account" data-id="${account.id}">
        <span class="avatar ${toneFor(account.id)}">${initial(account.name)}</span>
        <span class="sidebar-account-copy">
          <span class="sidebar-account-name">${esc(account.name)}</span>
          <span class="sidebar-account-meta">${esc(account.phone_hint || info.label)} · ${account.counts?.pending || 0} 项</span>
        </span>
        <span class="status-dot ${info.dot}" title="${esc(info.label)}"></span>
      </button>`;
  }
  list.innerHTML = html;
  document.getElementById("nav-count-assignments").textContent =
    String(state.data?.stats?.pending || 0);
}

function renderNav() {
  document.querySelectorAll("[data-nav]").forEach((node) => {
    node.classList.toggle("is-active", node.getAttribute("data-nav") === state.view);
  });
  const titles = {
    overview: ["MONITOR", "总览"],
    assignments: ["HOMEWORK", "作业清单"],
    accounts: ["ACCOUNTS", "账号管理"],
    reminders: ["NOTIFICATIONS", "提醒记录"],
    settings: ["SETTINGS", "系统设置"],
  };
  const [kicker, title] = titles[state.view] || titles.overview;
  document.getElementById("page-kicker").textContent = kicker;
  document.getElementById("page-title").textContent = title;
}

function renderAll() {
  if (!state.data) return;
  if (state.accountId && !accountById(state.accountId)) state.accountId = null;
  if (state.manageId && !accountById(state.manageId)) state.manageId = null;
  renderSidebar();
  renderNav();
  setServiceState();
  renderView();
}

function setAccount(id) {
  state.accountId = id ? Number(id) : null;
  state.manageId = id ? Number(id) : state.manageId;
  try {
    if (state.accountId) localStorage.setItem("xxt.account", String(state.accountId));
    else localStorage.removeItem("xxt.account");
  } catch (_) { /* ignore */ }
}

function renderView() {
  if (state.loading || !state.data) {
    root.innerHTML = `<div class="empty"><div class="empty-mark">…</div><h3>正在读取监控数据</h3><p>稍等片刻，面板会从你的服务器加载账号与作业。</p></div>`;
    return;
  }
  renderNav();
  if (state.view === "overview") root.innerHTML = viewOverview();
  else if (state.view === "assignments") root.innerHTML = viewAssignments();
  else if (state.view === "accounts") root.innerHTML = viewAccounts();
  else if (state.view === "reminders") root.innerHTML = viewReminders();
  else if (state.view === "settings") root.innerHTML = viewSettings();
  else root.innerHTML = viewOverview();
  tickCountdowns();
}

/* ---------------------------------------------------------
   Overview
   --------------------------------------------------------- */
function viewOverview() {
  const account = currentAccount();
  const rows = scopedAssignments();
  const pending = rows.length;
  const due24 = rows.filter((a) => a.remaining_seconds > 0 && a.remaining_seconds <= 86400).length;
  const overdue = rows.filter((a) => a.remaining_seconds !== null && a.remaining_seconds <= 0).length;
  const unknown = rows.filter((a) => a.remaining_seconds === null).length;
  const next = nextDeadline(rows);
  const scopedName = account ? account.name : "全部账号";
  const urgent = sortedForAttention(rows).slice(0, 6);
  const accounts = state.data.accounts;
  const events = state.data.events.slice(0, 7);
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Shanghai" }).format(new Date());
  const remindersToday = (state.data.reminders || []).filter((r) =>
    r.status === "sent" && r.sent_at &&
    new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Shanghai" }).format(new Date(r.sent_at)) === today
  ).length;

  const nextBlock = next
    ? `<div class="hero-next">${countdownHtml(next.deadline, next.remaining_seconds)}<small>${esc(next.course_name)} · ${esc(next.title)}</small></div>`
    : `<div class="hero-next">暂无临近截止<small>新的作业出现时会在这里显示</small></div>`;

  return `
    <section class="hero-panel">
      <div class="hero-copy">
        <p class="eyebrow">${account ? "ACCOUNT WATCH" : "ALL ACCOUNTS"} · ${esc(fmtFullDeadline(state.data.meta.now))}</p>
        <h2 class="hero-title">${pending ? `还有 <em>${pending}</em> 项作业<br>没有完成。` : "目前没有未完成作业。"}</h2>
        <p class="hero-lead">${pending
          ? `${esc(scopedName)} 的作业已汇总。只读取课程、作业和截止时间，不进行任何提交或签到操作。`
          : `${esc(scopedName)} 暂无待办。面板仍会按你设置的间隔安静巡检，发现新作业后通过邮件提醒。`}</p>
        <div class="hero-actions">
          <button class="btn btn-primary btn-small" type="button" data-action="goto" data-view="assignments">查看作业清单 ${icon("arrow")}</button>
          ${account
            ? `<button class="btn btn-ghost btn-small" type="button" data-action="scan-account" data-id="${account.id}">立即扫描</button>`
            : `<button class="btn btn-ghost btn-small" type="button" data-action="add-account">添加监控账号</button>`}
        </div>
      </div>
      <div class="hero-side">
        <div class="hero-side-label">NEXT DEADLINE</div>

        ${nextBlock}
        <div class="hero-divider"></div>
        <div class="hero-mini">
          <div>24 小时内<strong>${due24} 项</strong></div>
          <div>已逾期<strong>${overdue} 项</strong></div>
          <div>时间未知<strong>${unknown} 项</strong></div>
        </div>
      </div>
    </section>

    <div class="stat-grid">
      ${statCard("未完成作业", pending, "全部待办", "book", false)}
      ${statCard("24 小时内", due24, "需要优先处理", "clock", due24 > 0)}
      ${statCard("已逾期", overdue, "尽快确认状态", "alert", overdue > 0)}
      ${statCard("今日已提醒", remindersToday, "条提醒已送达", "mail", false, true, "条")}
    </div>

    <div class="content-grid">
      <section class="panel">
        <div class="panel-head">
          <div>
            <h3 class="panel-title">最需要关注的作业</h3>
            <p class="panel-sub">${account ? esc(account.name) : "跨账号汇总"} · 按截止时间排序</p>
          </div>
          <button class="panel-link" type="button" data-action="goto" data-view="assignments">全部 ${pending} 项</button>
        </div>
        ${urgent.length ? `
        <div class="table-wrap">
          <table class="data-table responsive-table">
            <thead><tr><th>作业</th>${account ? "" : "<th>账号</th>"}<th>截止</th><th>剩余</th><th></th></tr></thead>
            <tbody>${urgent.map((a) => overviewRow(a, !!account)).join("")}</tbody>
          </table>
        </div>` : emptyBlock("暂时没有待办", "新的作业会在下次巡检时自动出现。", "去账号管理", "accounts")}
      </section>

      <aside class="panel">
        <div class="panel-head">
          <div>
            <h3 class="panel-title">账号状态</h3>
            <p class="panel-sub">独立会话 · 顺序扫描</p>
          </div>
          <button class="panel-link" type="button" data-action="goto" data-view="accounts">管理</button>
        </div>
        <div class="panel-body">
          ${accounts.length ? `<div class="health-list">${accounts.map(healthRow).join("")}</div>` : emptyBlock("还没有账号", "添加学习通账号后才能开始监控。", "添加账号", "add-account")}
        </div>
      </aside>
    </div>

    <section class="panel">
      <div class="panel-head">
        <div>
          <h3 class="panel-title">最近动态</h3>
          <p class="panel-sub">连接、扫描与邮件提醒的审计记录</p>
        </div>
        <button class="panel-link" type="button" data-action="goto" data-view="reminders">提醒记录</button>
      </div>
      <div class="panel-body">
        ${events.length ? `<div class="activity-list">${events.map(activityRow).join("")}</div>` : `<p class="muted">暂无动态。服务启动后这里会记录每一次巡检。</p>`}
      </div>
    </section>`;
}

function statCard(label, value, sub, iconName, alert = false, sage = false, suffix = "项") {
  return `
    <article class="stat-card ${alert ? "is-alert" : ""} ${sage ? "is-sage" : ""}">
      <div class="stat-top"><span class="stat-label">${label}</span><span class="stat-icon">${icon(iconName)}</span></div>
      <div class="stat-value">${value}<small>${suffix}</small></div>
      <div class="stat-sub">${sub}</div>
    </article>`;
}

function overviewRow(a, hideAccount) {
  const link = safeLink(a.url);
  return `<tr>
    <td data-label="作业"><span class="cell-main">${esc(a.title)}</span><span class="cell-sub">${esc(a.course_name)}</span></td>
    ${hideAccount ? "" : `<td data-label="账号">${accountCell(a)}</td>`}
    <td data-label="截止"><span class="deadline">${esc(fmtDeadline(a.deadline))}<small>${a.deadline ? "北京时间" : "待补全"}</small></span></td>
    <td data-label="剩余">${countdownHtml(a.deadline, a.remaining_seconds)}</td>
    <td>${link ? `<a class="btn btn-ghost btn-small" href="${esc(link)}" target="_blank" rel="noopener noreferrer">打开</a>` : ""}</td>
  </tr>`;
}

function accountCell(a) {
  return `<span class="account-cell"><span class="avatar ${toneFor(a.account_id)}">${initial(a.account_name)}</span><span>${esc(a.account_name)}</span></span>`;
}

function healthRow(a) {
  const info = statusInfo(a.status);
  return `<div class="health-row">
    <span class="avatar ${toneFor(a.id)}">${initial(a.name)}</span>
    <div class="health-copy">
      <div class="health-name">${esc(a.name)} <span class="status-dot ${info.dot}"></span></div>
      <div class="health-meta">${esc(info.label)} · ${a.last_scan_at ? "上次 " + esc(relTime(a.last_scan_at)) : "尚未扫描"}</div>
    </div>
    <div class="health-count"><strong>${a.counts?.pending || 0}</strong><span>未完成</span></div>
  </div>`;
}

function activityRow(e) {
  const level = e.level === "success" ? "is-success" : e.level === "warn" ? "is-warn" : e.level === "error" ? "is-error" : "";
  return `<div class="activity-item">
    <span class="timeline-dot ${level}"></span>
    <div class="activity-text">${e.account_name ? `<strong>${esc(e.account_name)}</strong> · ` : ""}${esc(e.message)}</div>
    <span class="activity-time">${esc(relTime(e.created_at))}</span>
  </div>`;
}

function emptyBlock(title, text, actionLabel, action) {
  return `<div class="empty">
    <div class="empty-mark">哨</div>
    <h3>${esc(title)}</h3>
    <p>${esc(text)}</p>
    <button class="btn btn-primary btn-small" type="button" data-action="${esc(action)}">${esc(actionLabel)}</button>
  </div>`;
}

/* ---------------------------------------------------------
   Assignments
   --------------------------------------------------------- */
function filteredAssignments() {
  let rows = scopedAssignments();
  const filter = state.assignmentFilter;
  if (filter === "due24") rows = rows.filter((a) => a.remaining_seconds > 0 && a.remaining_seconds <= 86400);
  else if (filter === "overdue") rows = rows.filter((a) => a.remaining_seconds !== null && a.remaining_seconds <= 0);
  else if (filter === "unknown") rows = rows.filter((a) => a.remaining_seconds === null);
  const q = state.search.trim().toLowerCase();
  if (q) {
    rows = rows.filter((a) =>
      `${a.title} ${a.course_name} ${a.account_name} ${a.status}`.toLowerCase().includes(q)
    );
  }
  return rows;
}

function viewAssignments() {
  const account = currentAccount();
  const rows = filteredAssignments();
  return `
    <div class="page-head">
      <div>
        <h2>${account ? esc(account.name) : "全部作业"}</h2>
        <p>${account ? "该账号的未完成作业，只读展示。" : "所有监控账号的未完成作业汇总。"} 截止时间以学习通页面为准。</p>
      </div>
      <div class="page-head-actions">
        <span class="filter-chip"><span class="status-dot is-ok"></span><strong>${rows.length}</strong> 项显示中</span>
        ${account ? `<button class="btn btn-ghost btn-small" type="button" data-action="scan-account" data-id="${account.id}">扫描此账号</button>` : ""}
      </div>
    </div>
    <div class="filter-bar">
      <div class="search"><input class="input" id="assignment-search" type="search" placeholder="搜索作业、课程或账号" value="${esc(state.search)}" autocomplete="off"></div>
      <div class="segmented" role="group" aria-label="筛选">
        ${filterButton("all", "全部")}
        ${filterButton("due24", "24 小时内")}
        ${filterButton("overdue", "已逾期")}
        ${filterButton("unknown", "时间未知")}
      </div>
      <span class="muted" id="assignment-count">${rows.length} 项</span>
    </div>
    <section class="panel">
      <div class="table-wrap">
        <table class="data-table responsive-table">
          <thead><tr><th>作业</th><th>账号</th><th>状态</th><th>截止</th><th>剩余</th><th></th></tr></thead>
          <tbody id="assignment-table-body">${assignmentTableRows(rows)}</tbody>
        </table>
      </div>
    </section>`;
}

function filterButton(key, label) {
  return `<button type="button" class="${state.assignmentFilter === key ? "is-active" : ""}" data-action="filter-assignments" data-filter="${key}">${label}</button>`;
}

function assignmentTableRows(rows) {
  if (!rows.length) {
    return `<tr><td class="table-empty-cell" colspan="6"><div class="empty"><div class="empty-mark">✓</div><h3>没有符合条件的作业</h3><p>换个筛选条件，或等待下一次自动巡检。</p></div></td></tr>`;
  }
  return rows.map((a) => {
    const link = safeLink(a.url);
    const info = statusInfo(a.status && a.status.includes("待") ? "ok" : "new");
    return `<tr>
      <td data-label="作业"><span class="cell-main">${esc(a.title)}</span><span class="cell-sub">${esc(a.course_name)}</span></td>
      <td data-label="账号">${accountCell(a)}</td>
      <td data-label="状态"><span class="badge ${statusTone(a.status)}">${esc(a.status || "未知")}</span></td>
      <td data-label="截止"><span class="deadline">${esc(fmtDeadline(a.deadline, true))}</span></td>
      <td data-label="剩余">${countdownHtml(a.deadline, a.remaining_seconds)}</td>
      <td>${link ? `<a class="btn btn-ghost btn-small" href="${esc(link)}" target="_blank" rel="noopener noreferrer">打开 ${icon("external")}</a>` : `<span class="muted">—</span>`}</td>
    </tr>`;
  }).join("");
}

function statusTone(status) {
  const s = String(status || "");
  if (s.includes("已完成") || s.includes("已提交") || s.includes("批阅")) return "badge-sage";
  if (s.includes("未提交") || s.includes("待提交")) return "badge-accent";
  return "badge-muted";
}

function updateAssignmentTable() {
  const body = document.getElementById("assignment-table-body");
  if (!body) return;
  const rows = filteredAssignments();
  body.innerHTML = assignmentTableRows(rows);
  const count = document.getElementById("assignment-count");
  if (count) count.textContent = `${rows.length} 项`;
  tickCountdowns();
}

/* ---------------------------------------------------------
   Accounts
   --------------------------------------------------------- */
function viewAccounts() {
  const accounts = state.data.accounts;
  if (!accounts.length) {
    return `<div class="page-head"><div><h2>账号管理</h2><p>每个账号独立保存会话、课程范围和提醒设置。</p></div></div>
      ${emptyBlock("还没有监控账号", "支持手机号密码登录，也可以导入浏览器里已有的学习通 Cookie。", "添加第一个账号", "add-account")}`;
  }
  if (!state.manageId) state.manageId = state.accountId || accounts[0].id;
  const selected = accountById(state.manageId) || accounts[0];
  const courses = state.data.courses[String(selected.id)] || [];
  return `
    <div class="page-head">
      <div><h2>账号管理</h2><p>每个账号拥有独立的登录态、扫描间隔、课程范围与提醒阈值。</p></div>
      <div class="page-head-actions">
        <button class="btn btn-primary btn-small" type="button" data-action="add-account">${icon("plus")} 添加账号</button>
      </div>
    </div>
    <div class="account-layout">
      <div class="account-list">
        ${accounts.map(accountCard).join("")}
        <button class="account-list-add" type="button" data-action="add-account">${icon("plus")} 再添加一个账号</button>
      </div>
      <div class="detail-panel">
        ${accountDetail(selected, courses)}
      </div>
    </div>`;
}

function accountCard(a) {
  const info = statusInfo(a.status);
  return `<button type="button" class="account-card ${a.id === state.manageId ? "is-active" : ""}" data-action="manage-account" data-id="${a.id}">
    <div class="account-card-top">
      <span class="avatar ${toneFor(a.id)}">${initial(a.name)}</span>
      <span class="account-card-copy">
        <span class="account-card-name">${esc(a.name)}</span>
        <span class="account-card-phone">${esc(a.phone_hint || "—")}</span>
      </span>
      <span class="badge ${info.tone}">${esc(info.label)}</span>
    </div>
    <div class="account-card-stats">
      <span class="account-card-stat"><strong>${a.counts?.pending || 0}</strong><span>未完成</span></span>
      <span class="account-card-stat"><strong>${a.counts?.due_24h || 0}</strong><span>24h 内</span></span>
      <span class="account-card-stat"><strong>${a.settings?.poll_interval_min || 60}</strong><span>分钟/次</span></span>
      <span class="account-card-state"><span class="status-dot ${info.dot}"></span></span>
    </div>
  </button>`;
}

function accountDetail(a, courses) {
  const info = statusInfo(a.status);
  const statusHint = a.status_message ? esc(a.status_message) : "尚未扫描";
  const canRetry = ["login_required", "captcha", "error", "risk_control", "rate_limited"].includes(a.status);
  return `
    <div class="detail-head">
      <div class="detail-head-top">
        <span class="avatar ${toneFor(a.id)}">${initial(a.name)}</span>
        <div>
          <h3 class="detail-title">${esc(a.name)}</h3>
          <div class="detail-sub">
            <span class="badge ${info.tone}">${esc(info.label)}</span>
            <span>${esc(a.phone_hint || "Cookie 登录")}</span>
            <span>·</span>
            <span>${statusHint}</span>
          </div>
        </div>
      </div>
      <div class="detail-actions">
        <button class="btn btn-primary btn-small" type="button" data-action="scan-account" data-id="${a.id}">立即扫描</button>
        <button class="btn btn-ghost btn-small" type="button" data-action="connect-account" data-id="${a.id}">重新连接</button>
        <button class="btn btn-ghost btn-small" type="button" data-action="refresh-courses" data-id="${a.id}">刷新课程</button>
        <button class="btn btn-ghost btn-small" type="button" data-action="edit-credentials" data-id="${a.id}">更新凭据</button>
      </div>
      <div class="detail-stats">
        <div class="detail-stat"><strong>${a.counts?.pending || 0}</strong><span>未完成作业</span></div>
        <div class="detail-stat"><strong>${a.counts?.due_24h || 0}</strong><span>24 小时内</span></div>
        <div class="detail-stat"><strong>${courses.length}</strong><span>已发现课程</span></div>
      </div>
    </div>
    ${canRetry ? `<div class="notice notice-soft mt-12">连接需要处理：${statusHint}。可先更新凭据，再点“重新连接”。</div>` : ""}
    <div class="tabs" role="tablist">
      <button class="tab ${state.accountTab === "settings" ? "is-active" : ""}" type="button" data-action="account-tab" data-tab="settings">监控与提醒</button>
      <button class="tab ${state.accountTab === "courses" ? "is-active" : ""}" type="button" data-action="account-tab" data-tab="courses">课程范围</button>
    </div>
    <section class="panel">
      ${state.accountTab === "courses" ? courseSettings(a, courses) : accountSettings(a)}
    </section>`;
}

function accountSettings(a) {
  const s = a.settings;
  const offsets = s.remind_offsets || [];
  return `
    <form id="account-settings-form" data-id="${a.id}">
      <div class="settings-section">
        <h3 class="section-title">巡检节奏</h3>
        <p class="section-sub">间隔越短越及时，但请求也越多。为降低风控概率，最低 30 分钟。</p>
        <div class="form-grid">
          <label class="field">
            <span class="field-label">扫描间隔</span>
            <select class="select" name="poll_interval_min">
              ${[30, 60, 120, 180, 360, 720].map((m) => `<option value="${m}" ${s.poll_interval_min === m ? "selected" : ""}>${m} 分钟</option>`).join("")}
            </select>
          </label>
          <label class="field">
            <span class="field-label">最多扫描课程数</span>
            <input class="input" type="number" name="max_courses" min="1" max="50" value="${a.settings.max_courses || 20}">
            <span class="field-hint">按课程列表顺序截取，避免一次请求过多。</span>
          </label>
        </div>
        <div class="toggle-row">
          <div class="toggle-copy"><strong>启用此账号</strong><span>暂停后不再发起任何学习通请求</span></div>
          <label class="switch"><input type="checkbox" data-action="toggle-enabled" data-id="${a.id}" ${a.enabled ? "checked" : ""}><span class="switch-track"></span></label>
        </div>
        <div class="toggle-row">
          <div class="toggle-copy"><strong>扫描全部已发现课程</strong><span>忽略下方勾选，扫描所有课程；默认关闭</span></div>
          <label class="switch"><input type="checkbox" name="scan_all_courses" ${s.scan_all_courses ? "checked" : ""}><span class="switch-track"></span></label>
        </div>
      </div>

      <div class="settings-section">
        <h3 class="section-title">邮件提醒</h3>
        <p class="section-sub">使用全局 SMTP 配置发送；此账号可填写不同收件人。</p>
        <div class="form-grid">
          <label class="field span-2">
            <span class="field-label">收件邮箱</span>
            <input class="input" type="text" name="email_to" value="${esc(s.email_to || "")}" placeholder="name@qq.com（多个用逗号分隔，留空则用全局默认）">
          </label>
        </div>
        <div class="toggle-row">
          <div class="toggle-copy"><strong>发送邮件提醒</strong><span>关闭后此账号只做看板展示，不发邮件</span></div>
          <label class="switch"><input type="checkbox" name="email_enabled" ${s.email_enabled ? "checked" : ""}><span class="switch-track"></span></label>
        </div>
        <div class="field mt-14">
          <span class="field-label">提醒时间（完全自定义）</span>
          <div id="offset-list" class="offset-list">
            ${offsets.length ? offsets.map((o) => `<span class="offset-tag" data-value="${o}"><span>${formatOffset(o)}</span><button type="button" data-action="remove-offset" aria-label="删除 ${formatOffset(o)}">×</button></span>`).join("") : `<span class="offset-empty">尚未设置提醒时间</span>`}
          </div>
          <div class="offset-add">
            <input class="input" id="offset-value" type="number" min="1" step="1" placeholder="数值" inputmode="decimal">
            <select class="select" id="offset-unit">
              <option value="60">小时</option>
              <option value="1440">天</option>
              <option value="1">分钟</option>
            </select>
            <button class="btn btn-ghost btn-small" type="button" data-action="add-offset">添加</button>
          </div>
          <span class="field-hint">可添加任意多个（最多 8 个），点 × 删除；全部删除表示不发送时间提醒。每个阈值只提醒一次，一次巡检跨过多个阈值时只发最紧急的一封。</span>
        </div>
        <div class="form-grid mt-14">
          <label class="field">
            <span class="field-label">免打扰开始</span>
            <input class="input" type="time" name="dnd_start" value="${esc(s.dnd_start || "")}">
          </label>
          <label class="field">
            <span class="field-label">免打扰结束</span>
            <input class="input" type="time" name="dnd_end" value="${esc(s.dnd_end || "")}">
            <span class="field-hint">免打扰期间不发送邮件，下一轮巡检再判断。</span>
          </label>
        </div>
        <div class="toggle-row">
          <div class="toggle-copy"><strong>包含刚刚截止的作业</strong><span>仅在截止后 24 小时内补发一次“已截止”</span></div>
          <label class="switch"><input type="checkbox" name="include_overdue" ${s.include_overdue ? "checked" : ""}><span class="switch-track"></span></label>
        </div>
      </div>

      <div class="settings-section">
        <div class="form-actions">
          <button class="btn btn-primary btn-small" type="submit">保存设置</button>
        </div>
      </div>
    </form>
    <div class="settings-section">
      <div class="danger-zone">
        <div><h3 class="section-title">删除账号</h3><p>同时删除该账号的作业记录、提醒记录与加密凭据，不可恢复。</p></div>
        <button class="btn btn-danger btn-small" type="button" data-action="delete-account" data-id="${a.id}" data-name="${esc(a.name)}">删除</button>
      </div>
    </div>`;
}

function courseSettings(a, courses) {
  const selected = new Set(courses.filter((c) => c.selected).map((c) => c.key));
  return `
    <form id="course-form" data-id="${a.id}">
      <div class="settings-section">
        <h3 class="section-title">监控哪些课程</h3>
        <p class="section-sub">第一次连接会默认勾选前 ${Math.min(8, courses.length)} 门；课程越多，单轮请求越多。</p>
        <div class="toggle-row">
          <div class="toggle-copy"><strong>扫描全部课程</strong><span>打开后忽略下方勾选，直接扫描所有已发现课程</span></div>
          <label class="switch"><input type="checkbox" name="scan_all" ${a.settings.scan_all_courses ? "checked" : ""}><span class="switch-track"></span></label>
        </div>
        <div class="course-toolbar mt-14">
          <div class="search"><input class="input" id="course-search" type="search" placeholder="搜索课程名或老师" autocomplete="off"></div>
          <button class="btn btn-ghost btn-small" type="button" data-action="select-all-courses">全选</button>
          <button class="btn btn-ghost btn-small" type="button" data-action="clear-courses">清空</button>
        </div>
        <div class="course-list" id="course-list">
          ${courses.length ? courses.map((c) => `
            <label class="course-item ${selected.has(c.key) ? "is-selected" : ""}" data-name="${esc((c.name + " " + (c.teacher || "")).toLowerCase())}">
              <input type="checkbox" name="course" value="${esc(c.key)}" ${selected.has(c.key) ? "checked" : ""}>
              <span class="course-copy"><span class="course-name">${esc(c.name)}</span><span class="course-meta">${esc(c.teacher || "教师未知")} · ${esc(c.courseid)}</span></span>
            </label>`).join("") : `<p class="course-empty">还没有发现课程。先点上方“刷新课程”，完成登录后再回来选择。</p>`}
        </div>
        <div class="form-actions">
          <button class="btn btn-primary btn-small" type="submit">保存课程范围</button>
        </div>
      </div>
    </form>`;
}

/* ---------------------------------------------------------
   Reminders
   --------------------------------------------------------- */
function viewReminders() {
  const rows = state.data.reminders || [];
  const sent = rows.filter((r) => r.status === "sent");
  const superseded = rows.filter((r) => r.status === "superseded");
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Shanghai" }).format(new Date());
  const todayCount = sent.filter((r) => r.sent_at && new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Shanghai" }).format(new Date(r.sent_at)) === today).length;
  return `
    <div class="page-head">
      <div><h2>提醒记录</h2><p>每封邮件发送后才会记账；同一作业的同一阈值不会重复发送。</p></div>
      <div class="page-head-actions"><button class="btn btn-ghost btn-small" type="button" data-action="goto" data-view="settings">配置 SMTP</button></div>
    </div>
    <div class="reminder-summary">
      <div class="mini-stat"><span>今日已发送</span><strong>${todayCount}</strong></div>
      <div class="mini-stat"><span>历史已发送</span><strong>${sent.length}</strong></div>
      <div class="mini-stat"><span>已跳过的旧阈值</span><strong>${superseded.length}</strong></div>
    </div>
    <section class="panel">
      <div class="table-wrap">
        <table class="data-table">
          <thead><tr><th>时间</th><th>账号</th><th>作业</th><th>触发阈值</th><th>收件人</th><th>状态</th></tr></thead>
          <tbody>
            ${rows.length ? rows.map((r) => `<tr>
              <td><span class="deadline">${esc(fmtDeadline(r.sent_at || r.created_at, true))}</span></td>
              <td>${esc(r.account_name || "—")}</td>
              <td><span class="cell-main">${esc(r.title || "—")}</span><span class="cell-sub">${esc(r.course_name || "")}</span></td>
              <td><span class="badge ${r.offset_min === 0 ? "badge-danger" : "badge-muted"}">${esc(r.offset_label || "")}</span></td>
              <td><span class="cell-sub">${esc((r.email_to || "").replace(/,/g, ", "))}</span></td>
              <td><span class="badge ${r.status === "sent" ? "badge-sage" : "badge-muted"}">${r.status === "sent" ? "已发送" : r.status === "superseded" ? "已跳过" : esc(r.status)}</span></td>
            </tr>`).join("") : `<tr><td colspan="6"><div class="empty"><div class="empty-mark">${icon("mail")}</div><h3>还没有提醒记录</h3><p>当作业进入某个提醒阈值，且 SMTP 配置完成后，邮件记录会出现在这里。</p></div></td></tr>`}
          </tbody>
        </table>
      </div>
    </section>`;
}

/* ---------------------------------------------------------
   Settings
   --------------------------------------------------------- */
function viewSettings() {
  const smtp = state.data.smtp;
  return `
    <div class="page-head">
      <div><h2>系统设置</h2><p>全局 SMTP 与安全信息。学习通账号凭据不会在这里显示。</p></div>
    </div>
    <div class="settings-grid">
      <section class="panel">
        <div class="panel-head"><div><h3 class="panel-title">QQ 邮箱 SMTP</h3><p class="panel-sub">使用 QQ 邮箱的“授权码”，不是 QQ 登录密码</p></div><span class="badge ${smtp.configured ? "badge-sage" : "badge-amber"}">${smtp.configured ? "已配置" : "待配置"}</span></div>
        <form id="smtp-form" class="settings-section">
          <div class="form-grid">
            <label class="field"><span class="field-label">SMTP 服务器</span><input class="input" name="host" value="${esc(smtp.host || "smtp.qq.com")}" required></label>
            <label class="field"><span class="field-label">端口</span><input class="input" name="port" type="number" min="1" max="65535" value="${smtp.port || 465}" required></label>
            <label class="field"><span class="field-label">发件邮箱</span><input class="input" name="user" type="email" value="${esc(smtp.user || "")}" placeholder="yourname@qq.com" required></label>
            <label class="field"><span class="field-label">授权码</span><input class="input" name="password" type="password" value="" placeholder="${smtp.has_password ? "已保存，留空保持不变" : "QQ 邮箱授权码"}" autocomplete="new-password"></label>
            <label class="field"><span class="field-label">发件人地址（可选）</span><input class="input" name="sender" type="email" value="${esc(smtp.sender || "")}" placeholder="默认与发件邮箱相同"></label>
            <label class="field"><span class="field-label">默认收件人</span><input class="input" name="default_to" value="${esc(smtp.default_to || "")}" placeholder="可留空，在账号里单独设置"></label>
          </div>
          <label class="check-row mt-14"><input type="checkbox" name="use_ssl" ${smtp.use_ssl ? "checked" : ""}> 使用 SSL（QQ 邮箱 465 端口请勾选）</label>
          <div class="form-actions"><button class="btn btn-primary btn-small" type="submit">保存 SMTP</button></div>
        </form>
        <div class="settings-section">
          <h3 class="section-title">发送测试</h3>
          <p class="section-sub">先保存上面的配置，再发一封测试邮件。</p>
          <form id="test-email-form" class="form-grid">
            <label class="field span-2"><span class="field-label">测试收件邮箱</span><input class="input" name="to" type="email" value="${esc(smtp.default_to || smtp.user || "")}" placeholder="name@qq.com" required></label>
            <div class="form-actions span-2"><button class="btn btn-soft btn-small" type="submit">发送测试邮件</button></div>
          </form>
        </div>
      </section>

      <div>
        <section class="panel">
          <div class="panel-head"><div><h3 class="panel-title">只读边界</h3><p class="panel-sub">代码层面只保留查询请求</p></div></div>
          <div class="panel-body">
            <div class="security-note"><span class="note-mark">✓</span><div>只调用登录、课程列表、作业列表与作业详情。没有签到、答题、提交、下载或修改接口。</div></div>
            <div class="info-list mt-10">
              <div class="info-row"><span>登录态</span><strong>Cookie 加密保存</strong></div>
              <div class="info-row"><span>账号密码</span><strong>可选加密保存</strong></div>
              <div class="info-row"><span>管理密码</span><strong>仅环境变量</strong></div>
              <div class="info-row"><span>数据存储</span><strong>本地 SQLite</strong></div>
              <div class="info-row"><span>外部上报</span><strong>无</strong></div>
            </div>
          </div>
        </section>
        <section class="panel mt-16">
          <div class="panel-head"><div><h3 class="panel-title">运行信息</h3><p class="panel-sub">自托管 · 单管理员</p></div></div>
          <div class="panel-body">
            <div class="info-list">
              <div class="info-row"><span>版本</span><strong class="mono">v${esc(state.data.meta.version)}</strong></div>
              <div class="info-row"><span>模式</span><strong>${state.data.meta.demo ? "演示" : "生产"}</strong></div>
              <div class="info-row"><span>调度</span><strong>单线程顺序扫描</strong></div>
              <div class="info-row"><span>最低间隔</span><strong>30 分钟</strong></div>
            </div>
          </div>
        </section>
      </div>
    </div>`;
}

/* ---------------------------------------------------------
   Countdown ticker
   --------------------------------------------------------- */
function tickCountdowns() {
  document.querySelectorAll("[data-deadline]").forEach((node) => {
    const raw = node.getAttribute("data-deadline");
    if (!raw) return;
    const deadline = new Date(raw).getTime();
    if (Number.isNaN(deadline)) return;
    const seconds = Math.floor((deadline - Date.now()) / 1000);
    const parts = remainingParts(seconds);
    node.textContent = parts.text;
    node.className = `countdown ${parts.cls}`;
  });
}

/* ---------------------------------------------------------
   Modal / confirm
   --------------------------------------------------------- */
function openModal(html, wide = false) {
  state.modalOpen = true;
  modalRoot.innerHTML = `<div class="modal-backdrop" data-action="modal-backdrop">
    <div class="modal ${wide ? "modal-wide" : ""}" role="dialog" aria-modal="true">
      ${html}
    </div>
  </div>`;
  document.body.classList.add("modal-open");
  const focusable = modalRoot.querySelector("input, textarea, select, button");
  if (focusable) window.setTimeout(() => focusable.focus(), 30);
}

function closeModal() {
  state.modalOpen = false;
  modalRoot.innerHTML = "";
  document.body.classList.remove("modal-open");
}

function addAccountModal() {
  openModal(`
    <form id="add-account-form">
      <div class="modal-head">
        <div><h3>添加学习通账号</h3><p>账号密码登录，或导入浏览器中的登录 Cookie。</p></div>
        <button class="modal-close" type="button" data-action="close-modal" aria-label="关闭">×</button>
      </div>
      <div class="modal-body">
        <div class="tabs" id="add-tabs">
          <button class="tab is-active" type="button" data-action="add-tab" data-tab="password">账号密码</button>
          <button class="tab" type="button" data-action="add-tab" data-tab="cookie">Cookie 导入</button>
        </div>
        <div class="form-stack">
          <label class="field"><span class="field-label">账号备注名</span><input class="input" name="name" maxlength="40" required placeholder="例如：我的学习通"><span class="field-hint">只用于面板区分，不会发送给学习通。</span></label>
          <label class="field"><span class="field-label">收件邮箱（可选）</span><input class="input" name="email_to" type="text" placeholder="name@qq.com，多个用逗号分隔"></label>
          <div id="add-password-panel">
            <div class="form-grid">
              <label class="field"><span class="field-label">手机号</span><input class="input" name="phone" inputmode="tel" autocomplete="username" placeholder="学习通绑定手机号"></label>
              <label class="field"><span class="field-label">密码</span><input class="input" name="password" type="password" autocomplete="current-password" placeholder="学习通密码"></label>
            </div>
            <label class="check-row mt-12"><input type="checkbox" name="remember_password"> 加密保存密码，Cookie 失效时自动重新登录</label>
            <p class="field-hint mt-6">不勾选时密码只用于本次连接，不会落盘。验证码/二次验证账号请改用 Cookie 导入。</p>
          </div>
          <div id="add-cookie-panel" hidden>
            <label class="field"><span class="field-label">学习通 Cookie</span><textarea class="textarea" name="cookie_text" placeholder="粘贴 Cookie 字符串（a=1; b=2）或浏览器扩展导出的 JSON"></textarea><span class="field-hint">必须包含 _uid 或 _d。Cookie 会使用服务端密钥加密后保存。</span></label>
            <div class="notice mt-10">获取方式：在已登录学习通的浏览器开发者工具 → Network → 任意请求 → Request Headers → Cookie，整段复制。Cookie 等同登录态，请勿发给他人。</div>
          </div>
        </div>
      </div>
      <div class="modal-foot">
        <button class="btn btn-ghost btn-small" type="button" data-action="close-modal">取消</button>
        <button class="btn btn-primary btn-small" type="submit">保存并连接</button>
      </div>
    </form>`, true);
}

function credentialModal(accountId) {
  const a = accountById(accountId);
  if (!a) return;
  openModal(`
    <form id="credentials-form" data-id="${a.id}">
      <div class="modal-head">
        <div><h3>更新凭据</h3><p>${esc(a.name)} · 只替换你填写的部分。</p></div>
        <button class="modal-close" type="button" data-action="close-modal" aria-label="关闭">×</button>
      </div>
      <div class="modal-body">
        <div class="form-stack">
          <div class="form-grid">
            <label class="field"><span class="field-label">新密码</span><input class="input" name="password" type="password" autocomplete="new-password" placeholder="留空则不修改"></label>
            <label class="field"><span class="field-label">手机号</span><input class="input" name="phone" inputmode="tel" value="" placeholder="${esc(a.phone_hint || "可选")}"></label>
          </div>
          <label class="check-row"><input type="checkbox" name="remember_password" ${a.remember_password ? "checked" : ""}> 加密保存密码，用于自动重新登录</label>
          <label class="field"><span class="field-label">或粘贴新的 Cookie</span><textarea class="textarea" name="cookie_text" placeholder="a=1; b=2 或 JSON；留空则不修改"></textarea></label>
          <div class="notice notice-soft">保存后会立即尝试连接。若学习通要求验证码，请改用新的 Cookie。</div>
        </div>
      </div>
      <div class="modal-foot">
        <button class="btn btn-ghost btn-small" type="button" data-action="close-modal">取消</button>
        <button class="btn btn-primary btn-small" type="submit">保存并重连</button>
      </div>
    </form>`);
}

function confirmDialog({ title, message, confirmText = "确认", danger = true }) {
  return new Promise((resolve) => {
    openModal(`
      <div class="modal-head"><div><h3>${esc(title)}</h3><p>${esc(message)}</p></div></div>
      <div class="modal-foot">
        <button class="btn btn-ghost btn-small" type="button" id="confirm-cancel">取消</button>
        <button class="btn ${danger ? "btn-danger" : "btn-primary"} btn-small" type="button" id="confirm-ok">${esc(confirmText)}</button>
      </div>`);
    document.getElementById("confirm-cancel").addEventListener("click", () => { closeModal(); resolve(false); });
    document.getElementById("confirm-ok").addEventListener("click", () => { closeModal(); resolve(true); });
  });
}

/* ---------------------------------------------------------
   Data loading
   --------------------------------------------------------- */
async function refreshState({ silent = false, force = false } = {}) {
  if (state.refreshing && !force) return;
  if (!silent && state.data && document.activeElement && ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) return;
  if (state.modalOpen && state.data) return;
  state.refreshing = true;
  const btn = document.getElementById("refresh-btn");
  if (btn) btn.classList.add("is-spinning");
  try {
    const data = await api("/api/state");
    state.data = data;
    state.loading = false;
    renderAll();
  } catch (err) {
    if (!state.data) {
      root.innerHTML = `<div class="empty"><div class="empty-mark">!</div><h3>无法读取数据</h3><p>${esc(err.message)}</p><button class="btn btn-primary btn-small" type="button" data-action="retry-load">重试</button></div>`;
      const dot = document.getElementById("service-dot");
      if (dot) dot.className = "status-dot is-error";
    } else if (!silent) {
      toast(err.message, "error");
    }
  } finally {
    state.refreshing = false;
    if (btn) btn.classList.remove("is-spinning");
  }
}

/* ---------------------------------------------------------
   Actions
   --------------------------------------------------------- */
function openSidebar() {
  sidebar.classList.add("is-open");
  backdrop.hidden = false;
}
function closeSidebar() {
  sidebar.classList.remove("is-open");
  backdrop.hidden = true;
}

async function withBusy(button, label, fn) {
  if (!button) return fn();
  const original = button.textContent;
  button.disabled = true;
  button.textContent = label;
  try { return await fn(); }
  finally { button.disabled = false; button.textContent = original; }
}

async function handleAction(action, node, event) {
  if (action === "modal-backdrop") {
    if (event.target === node) closeModal();
    return;
  }
  if (action === "close-modal") { closeModal(); return; }
  if (action === "retry-load") { state.loading = true; await refreshState({ force: true }); return; }
  if (action === "add-account") { addAccountModal(); return; }
  if (action === "select-all-accounts") {
    setAccount(null); closeSidebar();
    if (state.view === "reminders" || state.view === "settings") state.view = "overview";
    renderAll();
    return;
  }
  if (action === "select-account") {
    setAccount(node.dataset.id); closeSidebar();
    if (state.view === "accounts") state.manageId = Number(node.dataset.id);
    if (state.view === "reminders" || state.view === "settings") state.view = "overview";
    renderAll();
    return;
  }
  if (action === "manage-account") {
    state.manageId = Number(node.dataset.id); setAccount(node.dataset.id); renderAll(); return;
  }
  if (action === "account-tab") {
    state.accountTab = node.dataset.tab === "courses" ? "courses" : "settings";
    renderView(); return;
  }
  if (action === "filter-assignments") {
    state.assignmentFilter = node.dataset.filter || "all";
    document.querySelectorAll("[data-action='filter-assignments']").forEach((b) => {
      b.classList.toggle("is-active", b.dataset.filter === state.assignmentFilter);
    });
    updateAssignmentTable(); return;
  }
  if (action === "goto") {
    const view = node.dataset.view || "overview";
    if (["overview", "assignments", "accounts", "reminders", "settings"].includes(view)) {
      state.view = view;
      closeSidebar();
      renderView();
      root.focus({ preventScroll: true });
    }
    return;
  }
  if (action === "scan-account") {
    await withBusy(node, "已加入队列…", async () => {
      try {
        await api(`/api/accounts/${node.dataset.id}/scan`, { method: "POST" });
        toast("已加入扫描队列，稍后刷新查看结果", "success");
        await refreshState({ silent: true, force: true });
      } catch (err) { toast(err.message, "error"); }
    });
    return;
  }
  if (action === "connect-account") {
    await withBusy(node, "连接中…", async () => {
      try {
        await api(`/api/accounts/${node.dataset.id}/connect`, { method: "POST", body: JSON.stringify({}) });
        toast("连接成功，课程已更新", "success");
        await refreshState({ silent: true, force: true });
      } catch (err) {
        toast(err.message, "error");
      }
    });
    return;
  }
  if (action === "refresh-courses") {
    await withBusy(node, "读取中…", async () => {
      try {
        await api(`/api/accounts/${node.dataset.id}/discover`, { method: "POST" });
        toast("课程列表已刷新", "success");
        await refreshState({ silent: true, force: true });
      } catch (err) { toast(err.message, "error"); }
    });
    return;
  }
  if (action === "edit-credentials") { credentialModal(Number(node.dataset.id)); return; }
  if (action === "delete-account") {
    const ok = await confirmDialog({
      title: "删除这个账号？",
      message: `「${node.dataset.name || "账号"}」的作业记录、提醒记录与加密凭据都会被删除，无法恢复。`,
      confirmText: "确认删除",
      danger: true,
    });
    if (!ok) return;
    try {
      await api(`/api/accounts/${node.dataset.id}`, { method: "DELETE" });
      if (state.accountId === Number(node.dataset.id)) setAccount(null);
      if (state.manageId === Number(node.dataset.id)) state.manageId = null;
      toast("账号已删除", "success");
      await refreshState({ silent: true, force: true });
    } catch (err) { toast(err.message, "error"); }
    return;
  }
  if (action === "add-tab") {
    const tab = node.dataset.tab;
    document.querySelectorAll("#add-tabs .tab").forEach((b) => b.classList.toggle("is-active", b.dataset.tab === tab));
    document.getElementById("add-password-panel").hidden = tab !== "password";
    document.getElementById("add-cookie-panel").hidden = tab !== "cookie";
    return;
  }
  if (action === "add-offset") {
    const form = node.closest("form");
    const input = form.querySelector("#offset-value");
    const unit = Number(form.querySelector("#offset-unit").value);
    const value = Number.parseFloat(input.value);
    if (!Number.isFinite(value) || value <= 0) {
      toast("请输入大于 0 的提醒时间", "error");
      input.focus();
      return;
    }
    const minutes = Math.round(value * unit);
    if (minutes < 5 || minutes > 43200) {
      toast("提醒时间需在 5 分钟到 30 天之间", "error");
      return;
    }
    const list = form.querySelector("#offset-list");
    if (list.querySelector(`.offset-tag[data-value="${minutes}"]`)) {
      toast("这个提醒时间已经存在", "warn");
      return;
    }
    if (list.querySelectorAll(".offset-tag").length >= 8) {
      toast("最多设置 8 个提醒时间", "error");
      return;
    }
    list.querySelector(".offset-empty")?.remove();
    const tag = document.createElement("span");
    tag.className = "offset-tag";
    tag.dataset.value = String(minutes);
    const label = document.createElement("span");
    label.textContent = formatOffset(minutes);
    const remove = document.createElement("button");
    remove.type = "button";
    remove.dataset.action = "remove-offset";
    remove.setAttribute("aria-label", `删除 ${formatOffset(minutes)}`);
    remove.textContent = "×";
    tag.append(label, remove);
    list.append(tag);
    input.value = "";
    input.focus();
    return;
  }
  if (action === "remove-offset") {
    const tag = node.closest(".offset-tag");
    const list = tag?.parentElement;
    tag?.remove();
    if (list && !list.querySelector(".offset-tag") && !list.querySelector(".offset-empty")) {
      const empty = document.createElement("span");
      empty.className = "offset-empty";
      empty.textContent = "尚未设置提醒时间";
      list.append(empty);
    }
    return;
  }
  if (action === "select-all-courses" || action === "clear-courses") {
    const checked = action === "select-all-courses";
    document.querySelectorAll("#course-list input[name='course']").forEach((input) => {
      input.checked = checked;
      input.closest(".course-item")?.classList.toggle("is-selected", checked);
    });
    return;
  }
  if (action === "logout") {
    try { await api("/api/logout", { method: "POST" }); } catch (_) { /* ignore */ }
    window.location.replace("./");
    return;
  }
  if (action === "sidebar-open") { openSidebar(); return; }
  if (action === "sidebar-close") { closeSidebar(); return; }
}

document.addEventListener("click", (event) => {
  const node = event.target.closest("[data-action]");
  if (!node) return;
  const action = node.dataset.action;
  if (!action) return;
  if (action === "modal-backdrop" && event.target !== node) return;
  handleAction(action, node, event).catch((err) => toast(err.message || "操作失败", "error"));
});

document.addEventListener("change", async (event) => {
  const node = event.target;
  if (node.dataset.action === "toggle-enabled") {
    const enabled = node.checked;
    node.disabled = true;
    try {
      await api(`/api/accounts/${node.dataset.id}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled }),
      });
      toast(enabled ? "账号已启用，等待扫描" : "账号已暂停，不再发起请求", "success");
      await refreshState({ silent: true, force: true });
    } catch (err) {
      node.checked = !enabled;
      toast(err.message, "error");
    } finally {
      node.disabled = false;
    }
  }
  if (node.name === "offset" || node.name === "course") {
    const wrap = node.closest(".chip, .course-item");
    if (wrap) wrap.classList.toggle("is-active", node.checked);
    if (node.name === "course") wrap?.classList.toggle("is-selected", node.checked);
  }
});

document.addEventListener("input", (event) => {
  const node = event.target;
  if (node.id === "assignment-search") {
    state.search = node.value;
    updateAssignmentTable();
  }
  if (node.id === "course-search") {
    const q = node.value.trim().toLowerCase();
    document.querySelectorAll("#course-list .course-item").forEach((item) => {
      item.hidden = q && !(item.dataset.name || "").includes(q);
    });
  }
});

document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (!form.id) return;
  event.preventDefault();

  if (form.id === "add-account-form") {
    const fd = new FormData(form);
    const cookieMode = !document.getElementById("add-cookie-panel").hidden;
    const payload = {
      name: fd.get("name") || "",
      email_to: fd.get("email_to") || "",
      phone: cookieMode ? "" : (fd.get("phone") || ""),
      password: cookieMode ? "" : (fd.get("password") || ""),
      remember_password: !cookieMode && !!fd.get("remember_password"),
      cookie_text: cookieMode ? (fd.get("cookie_text") || "") : "",
      connect: true,
    };
    const submit = form.querySelector("button[type='submit']");
    await withBusy(submit, "连接中…", async () => {
      try {
        const result = await api("/api/accounts", { method: "POST", body: JSON.stringify(payload) });
        closeModal();
        if (result.warning) toast(`账号已保存，但连接失败：${result.warning}`, "warn", 7000);
        else toast("账号已添加并连接", "success");
        if (result.account) {
          setAccount(result.account.id);
          state.manageId = result.account.id;
        }
        state.view = "accounts";
        await refreshState({ silent: true, force: true });
      } catch (err) {
        toast(err.message, "error", 6500);
      }
    });
    return;
  }

  if (form.id === "credentials-form") {
    const fd = new FormData(form);
    const id = form.dataset.id;
    const body = {};
    const password = String(fd.get("password") || "");
    const cookie = String(fd.get("cookie_text") || "");
    const phone = String(fd.get("phone") || "");
    if (password) {
      body.password = password;
      body.remember_password = !!fd.get("remember_password");
    }
    if (phone) body.phone = phone;
    if (cookie) body.cookie_text = cookie;
    const submit = form.querySelector("button[type='submit']");
    await withBusy(submit, "保存中…", async () => {
      try {
        await api(`/api/accounts/${id}`, { method: "PATCH", body: JSON.stringify(body) });
        await api(`/api/accounts/${id}/connect`, {
          method: "POST",
          body: JSON.stringify({ password, force_login: !!password && !cookie }),
        });
        closeModal();
        toast("凭据已更新，连接成功", "success");
        await refreshState({ silent: true, force: true });
      } catch (err) {
        toast(err.message, "error", 6500);
      }
    });
    return;
  }

  if (form.id === "account-settings-form") {
    const fd = new FormData(form);
    const offsets = [...form.querySelectorAll("#offset-list .offset-tag")]
      .map((node) => Number(node.dataset.value))
      .filter((value) => Number.isFinite(value) && value >= 5 && value <= 43200);
    const settings = {
      poll_interval_min: Number(fd.get("poll_interval_min")),
      max_courses: Number(fd.get("max_courses")),
      email_to: String(fd.get("email_to") || ""),
      email_enabled: !!fd.get("email_enabled"),
      remind_offsets: [...new Set(offsets)].sort((a, b) => b - a),
      dnd_start: String(fd.get("dnd_start") || ""),
      dnd_end: String(fd.get("dnd_end") || ""),
      include_overdue: !!fd.get("include_overdue"),
      scan_all_courses: !!fd.get("scan_all_courses"),
    };
    const submit = form.querySelector("button[type='submit']");
    await withBusy(submit, "保存中…", async () => {
      try {
        await api(`/api/accounts/${form.dataset.id}`, {
          method: "PATCH", body: JSON.stringify({ settings }),
        });
        toast("账号设置已保存", "success");
        await refreshState({ silent: true, force: true });
      } catch (err) { toast(err.message, "error"); }
    });
    return;
  }

  if (form.id === "course-form") {
    const fd = new FormData(form);
    const keys = [];
    form.querySelectorAll("input[name='course']:checked").forEach((n) => keys.push(n.value));
    const submit = form.querySelector("button[type='submit']");
    await withBusy(submit, "保存中…", async () => {
      try {
        await api(`/api/accounts/${form.dataset.id}/courses`, {
          method: "POST",
          body: JSON.stringify({ keys, scan_all: !!fd.get("scan_all") }),
        });
        toast("课程范围已保存，将按新范围扫描", "success");
        await refreshState({ silent: true, force: true });
      } catch (err) { toast(err.message, "error"); }
    });
    return;
  }

  if (form.id === "smtp-form") {
    const fd = new FormData(form);
    const passwordRaw = String(fd.get("password") || "");
    const payload = {
      host: String(fd.get("host") || ""),
      port: Number(fd.get("port")),
      user: String(fd.get("user") || ""),
      sender: String(fd.get("sender") || ""),
      use_ssl: !!fd.get("use_ssl"),
      default_to: String(fd.get("default_to") || ""),
      password: passwordRaw ? passwordRaw : null,
    };
    const submit = form.querySelector("button[type='submit']");
    await withBusy(submit, "保存中…", async () => {
      try {
        await api("/api/smtp", { method: "POST", body: JSON.stringify(payload) });
        toast("SMTP 配置已保存", "success");
        await refreshState({ silent: true, force: true });
      } catch (err) { toast(err.message, "error"); }
    });
    return;
  }

  if (form.id === "test-email-form") {
    const fd = new FormData(form);
    const submit = form.querySelector("button[type='submit']");
    await withBusy(submit, "发送中…", async () => {
      try {
        await api("/api/smtp/test", {
          method: "POST", body: JSON.stringify({ to: String(fd.get("to") || "") }),
        });
        toast("测试邮件已发送，请检查收件箱和垃圾箱", "success", 6000);
      } catch (err) { toast(err.message, "error", 6500); }
    });
  }
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    if (state.modalOpen) closeModal();
    else closeSidebar();
  }
});

document.getElementById("refresh-btn").addEventListener("click", () => refreshState({ force: true }));
document.getElementById("sidebar-open").addEventListener("click", openSidebar);
document.getElementById("sidebar-close").addEventListener("click", closeSidebar);
backdrop.addEventListener("click", closeSidebar);
document.getElementById("add-account-mini").addEventListener("click", addAccountModal);
document.getElementById("topbar-add").addEventListener("click", addAccountModal);
document.getElementById("logout-btn").addEventListener("click", () => handleAction("logout", document.getElementById("logout-btn"), {}));

/* ---------------------------------------------------------
   Boot
   --------------------------------------------------------- */
(function boot() {
  renderStaticIcons();
  try {
    const saved = localStorage.getItem("xxt.account");
    if (saved) state.accountId = Number(saved) || null;
  } catch (_) { /* ignore */ }
  // No URL routing: every load starts at the overview and the address bar
  // stays exactly at "/" behind a reverse proxy.
  state.view = "overview";
  setAccount(state.accountId);
  refreshState({ force: true });
  window.setInterval(tickCountdowns, 1000);
  window.setInterval(() => {
    if (!document.hidden) refreshState({ silent: true });
  }, 30000);
})();
