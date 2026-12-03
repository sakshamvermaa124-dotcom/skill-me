// ─── SkillMe Admin Console — JS ───
function getAPI() {
  if (window.SKILLME_API) return window.SKILLME_API;
  const isLocal = (
    window.location.hostname === 'localhost' ||
    window.location.hostname === '127.0.0.1' ||
    window.location.hostname.startsWith('192.168.')
  );
  return isLocal ? 'http://localhost:8000' : 'https://skill-me.onrender.com';
}

// Dynamically resolves API to prevent stale localhost fallbacks
var API = getAPI();
try {
  Object.defineProperty(window, 'API', {
    get: function() { return getAPI(); },
    set: function(v) { window.SKILLME_API = v; },
    configurable: true
  });
} catch(e) {}

// ─── THEME COLOURS ───
// CSS variables can't be used inside <canvas>, so charts read the resolved token values.
const cssVar = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
function cssColor(name, alpha) {
  const v = cssVar(name);
  if (alpha === undefined) return v;
  const m = /^#([0-9a-f]{6})$/i.exec(v);
  if (!m) return v;
  const n = parseInt(m[1], 16);
  return `rgba(${n >> 16}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}
// Translucent version of any CSS colour (including var(--x)) for inline HTML styles.
const tint = (color, pct) => `color-mix(in srgb, ${color} ${pct}%, transparent)`;

let adminKey = '';
let allStudents = [];
let allAlumni = [];
let currentPage = 'overview';
let appStarted = false;

const STUDENTS_PAGE_SIZE = 15;
// Server-side paginated lists — only one page (15 rows) is ever in memory/DOM.
const STUDENTS_PAGE_SIZES = [15, 50, 100];
const studentsState = {
  page: 1, q: '', status: '', country: '', total: 0, totalPages: 1,
  limit: STUDENTS_PAGE_SIZES.includes(Number(localStorage.getItem('skillme_admin_students_page_size')))
    ? Number(localStorage.getItem('skillme_admin_students_page_size')) : STUDENTS_PAGE_SIZE,
};
// Bulk selection on the Students page: explicit students (id → current status, kept across
// pages so the bar knows which actions apply), or "every student matching the current filters"
// (studentsAllMatching) — the server resolves that list itself and reports counts per status.
const selectedStudents = new Map();
let studentsAllMatching = false;
let studentsMatchingCounts = null; // GET /students/status-counts for the all-matching selection
let _studentsCountsReq = 0;
const alumniState   = { page: 1, q: '', total: 0, totalPages: 1 };

const PAGE_META = {
  overview:  { title: 'Overview',  subtitle: 'What needs you today, how the business is doing, and where students come from' },
  students:  { title: 'Students',  subtitle: 'Shortlist and enroll applicants' },
  alumni:    { title: 'Alumni',    subtitle: 'Students who completed their internship' },
  analytics: { title: 'Analytics', subtitle: 'One set of definitions: funnel, acquisition, payments, engagement and data quality' },
  email:     { title: 'Email Settings', subtitle: 'Brevo SMTP relay — test and monitor email delivery' },
  submissions: { title: 'Submissions', subtitle: 'Review and approve/reject weekly LinkedIn submissions' },
  'urgent-requests': { title: 'Urgent Requests', subtitle: 'Expedited (24h) certificate/LOR/portfolio processing requests' },
  'change-requests': { title: 'Student Requests', subtitle: 'Approve and the change is applied for you. The student is emailed either way.' },
  'name-changes': { title: 'Name Changes', subtitle: 'Every time a student changed the name printed on their documents (max 2 each)' },
  recovery:  { title: 'Student Recovery', subtitle: 'Move students from enrollment to first task and through all four weeks' },
};

// ─── AUTH ───
async function handleLogin(e) {
  if (e && e.preventDefault) e.preventDefault();
  return adminLogin();
}

async function adminLogin() {
  const keyInput = document.getElementById('admin-key-input') || document.getElementById('api-key-input');
  const key = keyInput ? keyInput.value.trim() : '';
  const errEl = document.getElementById('login-error');
  const btn = document.getElementById('admin-login-btn') || document.getElementById('login-btn');
  if (!key) { if (errEl) errEl.textContent = 'Please enter your secret passkey.'; return; }

  if (btn) {
    btn.disabled = true;
    btn.textContent = 'Verifying Passkey...';
  }
  try {
    const res = await fetch(`${getAPI()}/api/admin/stats`, {
      headers: { 'X-Admin-Key': key }
    });
    if (res.status === 403) {
      if (errEl) errEl.textContent = 'Invalid admin passkey. Please try again.';
      if (btn) { btn.disabled = false; btn.textContent = 'Access console →'; }
      return;
    }
    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(errData.detail || `Server error (${res.status})`);
    }
    adminKey = key;
    sessionStorage.setItem('skillme_admin_key', key);

    showApp(await res.json().catch(() => null));
    if (btn) { btn.disabled = false; btn.textContent = 'Access console →'; }

  } catch (e) {
    console.error("Admin login error:", e);
    if (errEl) errEl.textContent = e.message || 'Could not connect to backend.';
    if (btn) { btn.disabled = false; btn.textContent = 'Access console →'; }
  }
}

function showApp(prefetchedStats) {
  const overlay = document.getElementById('login-overlay');
  if (overlay) {
    overlay.style.display = 'none';
    overlay.style.opacity = '0';
    overlay.style.pointerEvents = 'none';
    overlay.classList.add('hidden');
  }
  const app = document.getElementById('app');
  if (app) {
    app.style.display = 'flex';
  }
  // Both the saved-key check and adminLogin() can land here on page load —
  // only start the render loops, clock and data fetches once.
  if (appStarted) return;
  appStarted = true;
  loadOverview(prefetchedStats);
}

function logoutAdmin() {
  sessionStorage.removeItem('skillme_admin_key');
  adminKey = '';
  const overlay = document.getElementById('login-overlay');
  const app = document.getElementById('app');
  if (overlay) {
    overlay.style.display = 'grid';
    overlay.style.opacity = '1';
    overlay.style.pointerEvents = '';
    overlay.classList.remove('hidden');
  }
  if (app) app.style.display = 'none';
}

window.addEventListener('themechange', () => { if (currentPage === 'analytics' && window.loadAnalytics) loadAnalytics(); });

document.addEventListener('DOMContentLoaded', () => {
  localStorage.removeItem('skillme_admin_key'); // older sessions kept the key forever
});

// ─── NAVIGATION ───
function navigate(page) {
  document.querySelectorAll('.nav-item').forEach(el => el.classList.remove('active'));
  document.querySelectorAll('.page').forEach(el => el.classList.remove('active'));
  document.getElementById(`nav-${page}`)?.classList.add('active');
  document.getElementById(`page-${page}`)?.classList.add('active');
  const meta = PAGE_META[page] || {};
  document.getElementById('topbar-title').textContent = meta.title || page;
  document.getElementById('topbar-subtitle').textContent = meta.subtitle || '';
  currentPage = page;
  if (window.matchMedia && matchMedia('(max-width: 900px)').matches) {
    const navEl = document.getElementById('nav-' + page);
    if (navEl && navEl.scrollIntoView) navEl.scrollIntoView({ inline: 'center', block: 'nearest', behavior: 'smooth' });
  }
  if (page === 'overview') loadOverview();
  if (page === 'students') loadStudents();
  if (page === 'alumni') loadAlumni();
  if (page === 'analytics' && window.loadAnalytics) loadAnalytics();
  if (page === 'recovery' && window.loadRecovery) loadRecovery();
  if (page === 'email') { loadEmailStatus(); loadEmailQuota(); loadEmailDirectory(); loadEmailLogs(); loadEmailAggStats(); }
  if (page === 'submissions') loadSubmissions();
  if (page === 'urgent-requests') loadUrgentRequests();
  if (page === 'change-requests') loadChangeRequests();
  if (page === 'name-changes') loadNameChanges();
  if (page === 'reminders') loadInactiveStudents();
}

function refreshCurrentPage() { navigate(currentPage); }

// ─── API HELPER ───
async function api(path, opts = {}) {
  const res = await fetch(`${getAPI()}${path}`, {
    ...opts,
    headers: { 'X-Admin-Key': adminKey, 'Content-Type': 'application/json', ...(opts.headers || {}) }
  });
  if (res.status === 403 && adminKey) {
    logoutAdmin();
    const errEl = document.getElementById('login-error');
    if (errEl) errEl.textContent = 'Session expired. Please enter your passkey again.';
    throw new Error('Session expired');
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || res.statusText);
  }
  return res.json();
}

// ─── TOAST ───
function toast(message, type = 'success') {
  const container = document.getElementById('toast-container');
  const icon = type === 'success' ? '✅' : '❌';
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  // textContent, never innerHTML — messages often contain student-supplied names
  const iconEl = document.createElement('span');
  iconEl.textContent = icon;
  const msgEl = document.createElement('span');
  msgEl.textContent = message;
  el.append(iconEl, msgEl);
  container.appendChild(el);
  setTimeout(() => {
    el.style.animation = 'toast-out 0.3s ease forwards';
    setTimeout(() => el.remove(), 300);
  }, 3500);
}

// ─── MODALS ───
function openModal(id) { document.getElementById(id).classList.add('open'); }
function closeModal(id) { document.getElementById(id).classList.remove('open'); }

// Close modal on backdrop click
document.querySelectorAll('.modal-overlay').forEach(overlay => {
  overlay.addEventListener('click', e => { if (e.target === overlay) overlay.classList.remove('open'); });
});

// ─── ESCAPING (student-supplied data is untrusted) ───
function esc(v) {
  return String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
// Safe literal for inline onclick handlers — survives names like O'Brien.
function jsArg(v) { return esc(JSON.stringify(String(v ?? ''))); }
function safeUrl(u) { return /^https?:\/\//i.test(String(u || '')) ? esc(u) : ''; }

// ─── STATUS BADGE ───
function statusBadge(status) {
  const s = esc(status);
  return `<span class="badge badge-${s}">${s}</span>`;
}

// ─── FORMAT DATE ───
// The DB stores UTC without a zone ("2026-12-03 20:00:00"). Browsers read that as LOCAL time,
// which put ~10% of rows (anything after 00:00 IST) on the previous day. Read it as UTC.
function parseTs(v) {
  if (!v) return null;
  let s = String(v).trim();
  if (/^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}/.test(s) && !/[zZ]|[+-]\d\d:?\d\d$/.test(s)) s = s.replace(' ', 'T') + 'Z';
  const d = new Date(s);
  return isNaN(d) ? null : d;
}
function fmtDate(iso) {
  const d = parseTs(iso);
  if (!d) return '—';
  return d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
}
function fmtDateTime(iso) {
  const d = parseTs(iso);
  if (!d) return '—';
  return d.toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' });
}
// "just now", "5 min ago", "3 h ago", "2 days ago", then the date.
function timeAgo(iso) {
  const d = parseTs(iso);
  if (!d) return '';
  const s = (Date.now() - d.getTime()) / 1000;
  if (s < 0) return fmtDate(iso);
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 86400 * 30) { const n = Math.floor(s / 86400); return `${n} day${n === 1 ? '' : 's'} ago`; }
  return fmtDate(iso);
}

// ─── CARD HELPERS (Students, Alumni, Overview queues, Submissions) ───
// Soft pastel avatar: the hue comes from the name, so a person keeps their colour everywhere.
function avatarHTML(name, cls = '') {
  const n = String(name || '?').trim();
  let h = 0;
  for (let i = 0; i < n.length; i++) h = (h * 31 + n.charCodeAt(i)) % 360;
  return `<span class="sc-avatar ${cls}" style="--h:${h}" aria-hidden="true">${esc((n[0] || '?').toUpperCase())}</span>`;
}

// Four dots for the four weeks: filled = approved, ring = waiting for review.
function weekDots(approvedCsv, pendingCsv) {
  const toSet = v => new Set(String(v || '').split(',').map(Number).filter(Boolean));
  const ok = toSet(approvedCsv), wait = toSet(pendingCsv);
  const dots = [1, 2, 3, 4].map(w => {
    const c = ok.has(w) ? 'is-done' : wait.has(w) ? 'is-wait' : '';
    const t = ok.has(w) ? 'approved' : wait.has(w) ? 'waiting for review' : 'not done';
    return `<i class="sc-dot ${c}" title="Week ${w}: ${t}"></i>`;
  }).join('');
  return `<span class="sc-dots" role="img" aria-label="${ok.size} of 4 weeks approved">${dots}</span>`;
}

// Buttons on a student card. Destructive actions (drop, delete) live in the profile sheet so a
// thumb on a phone can't hit them by accident.
function cardActions(s, { journey = true } = {}) {
  const name = jsArg(`${s.first_name} ${s.last_name}`);
  const b = [];
  if (s.status === 'applied') {
    b.push(`<button class="pill-btn is-accent" onclick="event.stopPropagation();updateStatus(${Number(s.id)},'shortlisted', this)">⭐ Shortlist</button>`);
  }
  if (['applied', 'shortlisted', 'dropped'].includes(s.status) && !s.has_paid) {
    b.push(`<button class="pill-btn is-ok" onclick="event.stopPropagation();enrollStudent(${Number(s.id)}, ${name}, this)">${s.status === 'dropped' ? '↺ Re-enroll' : '🎉 Enroll'}</button>`);
  }
  if (journey) b.push(`<button class="pill-btn is-soft" onclick="event.stopPropagation();openStudent(${Number(s.id)})">Journey →</button>`);
  return b.join('');
}

function studentCard(s, { selectable = true, alumni = false } = {}) {
  const id = Number(s.id);
  const full = `${s.first_name || ''} ${s.last_name || ''}`.trim();
  const checked = selectable && (studentsAllMatching || selectedStudents.has(s.id));
  const enrolled = ['enrolled', 'completed'].includes(s.status) || s.has_paid;
  const sub = [s.college, s.year_of_study].filter(Boolean).map(esc).join(' · ');
  const tags = [
    `<span class="sc-tag is-track">${esc(s.domain || 'No track')}</span>`,
    s.quiz_total ? `<span class="sc-tag" title="Screening quiz score">🧠 ${esc(s.quiz_score)}/${esc(s.quiz_total)}</span>` : '',
    s.other_domains ? `<span class="sc-tag" title="Same email, other tracks">＋ ${esc(s.other_domains)}</span>` : '',
  ].join('');
  const progress = enrolled ? `
      <div class="sc-progress">
        ${weekDots(s.weeks_approved, s.weeks_pending)}
        <span>${String(s.weeks_approved || '').split(',').filter(Boolean).length}/4 weeks</span>
        ${s.has_paid ? '<span class="sc-paid">💸 Paid</span>' : ''}
      </div>` : '';
  const when = alumni && s.paid_at ? `Paid ${fmtDate(s.paid_at)}` : `Applied ${fmtDate(s.created_at)}`;
  return `
    <article class="sc-card is-${esc(s.status)}${checked ? ' is-selected' : ''}" data-id="${id}" onclick="openStudent(${id})">
      <div class="sc-top">
        ${selectable ? `<label class="sc-check" onclick="event.stopPropagation()" title="Select">
          <input type="checkbox" class="student-row-check" data-id="${id}" aria-label="Select ${esc(full)}" ${checked ? 'checked' : ''} onchange="toggleStudentSelected(${id}, this.checked)" /></label>` : ''}
        ${avatarHTML(full)}
        <div class="sc-id">
          <button type="button" class="sc-name" onclick="event.stopPropagation();openStudent(${id})">${esc(full || '—')}</button>
          <div class="sc-sub">${s.country && window.geoFlag ? geoFlag(s.country, 14) : ''}${sub || '<span class="sc-muted">No college given</span>'}</div>
        </div>
        ${alumni ? '<span class="badge badge-completed">alumni</span>' : statusBadge(s.status)}
      </div>
      <div class="sc-email" title="${esc(s.email)}">✉️ ${esc(s.email)}</div>
      <div class="sc-tags">${tags}</div>
      ${progress}
      <div class="sc-foot">
        <span class="sc-when" title="${esc(fmtDateTime(alumni && s.paid_at ? s.paid_at : s.created_at))}">${when}</span>
        <div class="sc-actions">${alumni
          ? `${s.batch_id ? `<button class="pill-btn is-violet" onclick="event.stopPropagation();issueCertificate(${id}, ${Number(s.batch_id)}, ${jsArg(full)})">🏅 Certificate</button>` : ''}
             <button class="pill-btn is-soft" onclick="event.stopPropagation();openStudent(${id})">Journey →</button>`
          : cardActions(s)}</div>
      </div>
    </article>`;
}

function emptyCards(icon, text) {
  return `<div class="sc-empty"><div class="sc-empty-icon">${icon}</div><div>${text}</div></div>`;
}
const LOADING_CARDS = `<div class="sc-skel"></div><div class="sc-skel"></div><div class="sc-skel"></div>`;

// ─── OVERVIEW ───
async function loadOverview(prefetchedStats) {
  loadStats(prefetchedStats);
  loadRecentApplications();
  loadShortlisted();
}

// `prefetched` is the /stats payload when the caller already has it (login). Other callers
// pass `true`/nothing, which just means "fetch it".
async function loadStats(prefetched) {
  const grid = document.getElementById('stats-grid');
  // Render hosts spin down when idle; the first request can take a while.
  const wakeHint = setTimeout(() => {
    if (grid && grid.querySelector('.loading-overlay')) {
      grid.innerHTML = `<div class="loading-overlay"><div class="spinner"></div> Waking the server — the first load after a quiet spell can take up to a minute…</div>`;
    }
  }, 4000);
  try {
    const data = prefetched && typeof prefetched === 'object' ? prefetched : await api('/api/admin/stats');
    renderStats(data);
  } catch (e) {
    grid.innerHTML = `<div class="empty-state"><div class="empty-state-icon">⚠️</div><div class="empty-state-text">${esc(e.message)}</div></div>`;
  } finally {
    clearTimeout(wakeHint);
  }
}

// "▲ 12%" / "▼ 80%" against a previous period; empty when there is nothing to compare.
function deltaChip(now, prev) {
  if (!prev) return now ? `<span class="kpi-delta is-up">new</span>` : '';
  const c = Math.round((now - prev) * 100 / prev);
  if (c === 0) return `<span class="kpi-delta">0%</span>`;
  return `<span class="kpi-delta ${c > 0 ? 'is-up' : 'is-down'}">${c > 0 ? '▲' : '▼'} ${Math.abs(c)}%</span>`;
}

// One tile in the "Needs you today" row. Zero means nothing to do, shown calm.
function actionTile({ count, label, meta, onclick, tone = 'accent', money }) {
  const clear = !count;
  return `<button type="button" class="act-tile${clear ? ' is-clear' : ` is-${tone}`}" onclick="${onclick}">
    <span class="act-num">${clear ? '✓' : Number(count).toLocaleString('en-IN')}</span>
    <span class="act-text"><span class="act-label">${esc(label)}</span>
      <span class="act-meta">${clear ? 'All clear' : meta}</span></span>
    ${money && !clear ? `<span class="act-money">${money}</span>` : ''}
    <svg class="act-arrow" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="16" height="16" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>
  </button>`;
}

function kpiCard({ label, value, delta = '', sub, hint }) {
  return `<div class="kpi-card"${hint ? ` title="${esc(hint)}"` : ''}>
    <div class="kpi-label">${esc(label)}</div>
    <div class="kpi-value-row"><span class="kpi-value">${value}</span>${delta}</div>
    <div class="kpi-sub">${sub}</div>
  </div>`;
}

const intIN = v => Number(v || 0).toLocaleString('en-IN');

// A friendly hello at the top of the Overview, built only from the real /stats numbers.
function renderHello(data) {
  const el = document.getElementById('ov-hello');
  if (!el) return;
  const h = new Date().getHours();
  const hello = h < 5 ? 'Up late' : h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
  const todo = [
    [data.pending_applications, 'application', 'applications'],
    [data.shortlisted_students, 'student to enroll', 'students to enroll'],
    [data.pending_submissions, 'task to review', 'tasks to review'],
    [data.pending_change_requests, 'student request', 'student requests'],
    [data.pending_urgent_requests, 'urgent request', 'urgent requests'],
  ].filter(([n]) => n > 0).map(([n, one, many]) => `<b>${intIN(n)}</b> ${n === 1 ? one : many}`);
  const list = todo.length > 1 ? `${todo.slice(0, -1).join(', ')} and ${todo[todo.length - 1]}` : todo[0];
  const today = new Date().toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' });
  el.innerHTML = `
    <div class="ov-hello-txt">
      <div class="ov-hello-date">${esc(today)}</div>
      <div class="ov-hello-title">${hello} <span aria-hidden="true">🌷</span></div>
      <div class="ov-hello-sub">${todo.length ? `${list} waiting for you.` : 'Everything is done for now. Nothing is waiting for you.'}
        ${data.apps_today ? ` <span class="ov-hello-chip">✨ ${intIN(data.apps_today)} new application${data.apps_today === 1 ? '' : 's'} today</span>` : ''}</div>
    </div>
    <div class="ov-hello-art" aria-hidden="true"><span>🌸</span><span>💖</span><span>🌼</span></div>`;
}

function renderStats(data) {
  renderHello(data);
  const actions = document.getElementById('stats-grid');
  const oldest = data.oldest_pending_days;
  // What the eligible-but-unpaid students would bring at today's average ticket.
  const avgTicket = data.total_alumni ? (data.revenue_rupees || 0) / data.total_alumni : 0;
  const atStake = Math.round((data.eligible_unpaid || 0) * avgTicket);
  actions.innerHTML = `
    <div class="ov-section-label"><span aria-hidden="true">🌸</span> Needs you today</div>
    <div class="act-grid">
      ${actionTile({ count: data.pending_applications, label: 'Applications to review', tone: 'accent',
        meta: `${intIN(data.apps_today)} new today`, onclick: "showStudentsWithStatus('applied')" })}
      ${actionTile({ count: data.shortlisted_students, label: 'Ready to enroll', tone: 'info',
        meta: 'shortlisted, waiting on you', onclick: "showStudentsWithStatus('shortlisted')" })}
      ${actionTile({ count: data.pending_submissions, label: 'Submissions to review', tone: oldest > 2 ? 'danger' : 'warn',
        meta: oldest === null || oldest === undefined ? 'waiting for review' : `oldest waiting ${oldest < 1 ? 'under 1' : Math.round(oldest)} day${Math.round(oldest) === 1 ? '' : 's'}`,
        onclick: "navigate('submissions')" })}
      ${actionTile({ count: data.eligible_unpaid, label: 'Eligible, not paid', tone: 'ok',
        meta: '3+ weeks approved (or unlocked), not paid yet', money: atStake ? `≈ ${fmtINR(atStake)}` : '',
        onclick: "navigate('analytics');anTab('payments')" })}
      ${data.pending_urgent_requests ? actionTile({ count: data.pending_urgent_requests, label: 'Urgent requests', tone: 'danger',
        meta: 'paid for 24-hour processing', onclick: "navigate('urgent-requests')" }) : ''}
      ${data.pending_change_requests ? actionTile({ count: data.pending_change_requests, label: 'Student requests', tone: 'warn',
        meta: 'later start, withdraw, track switch', onclick: "navigate('change-requests')" }) : ''}
    </div>`;

  const kpis = document.getElementById('pulse-grid');
  if (kpis && data.revenue_rupees !== undefined) {
    const enrolled = data.enrolled_total || 0;
    kpis.innerHTML = `
      <div class="ov-section-label"><span aria-hidden="true">💗</span> How SkillMe is doing</div>
      <div class="kpi-grid">
        ${kpiCard({ label: 'Revenue', value: fmtINR(data.revenue_rupees),
          delta: deltaChip(data.revenue_30d_rupees || 0, data.revenue_prev_30d_rupees || 0),
          sub: `${fmtINR(data.revenue_30d_rupees)} last 30 days · ${fmtINR(data.revenue_prev_30d_rupees)} the 30 before`,
          hint: 'Real payments only; test payments excluded. The trend compares payment dates.' })}
        ${kpiCard({ label: 'Paying students', value: intIN(data.total_alumni),
          sub: `${data.paid_rate_of_enrolled || 0}% of ${intIN(enrolled)} enrolled · ${intIN(data.paying_30d)} in the last 30 days` })}
        ${kpiCard({ label: 'Completion rate', value: `${data.completion_rate || 0}%`,
          sub: `${intIN(data.completed_total)} of ${intIN(enrolled)} enrolled finished all 4 weeks`,
          hint: 'Completion leads to certificates and payments. This is the number to move.' })}
        ${kpiCard({ label: 'Applications · 7 days', value: intIN(data.apps_7d),
          delta: deltaChip(data.apps_7d || 0, data.apps_prev_7d || 0),
          sub: `${intIN(data.apps_prev_7d)} the week before · ${intIN(data.applicants)} all time` })}
      </div>`;
  }
  if (data.geo) {
    if (window.renderGlobalReach) renderGlobalReach(data.geo);
    fillCountryFilter(data.geo.countries || []);
  }

  setNavBadge('pending-badge', data.pending_applications);
  setNavBadge('submissions-badge', data.pending_submissions);
  setNavBadge('alumni-badge', data.total_alumni);
  updateUrgentRequestsBadge(data.pending_urgent_requests || 0);
  setNavBadge('change-requests-badge', data.pending_change_requests || 0);
}

// Students page country dropdown, from the countries we actually have.
function fillCountryFilter(countries) {
  const sel = document.getElementById('country-filter');
  if (!sel) return;
  const keep = studentsState.country || sel.value;
  const sorted = countries.slice().sort((a, b) => a.label.localeCompare(b.label));
  sel.innerHTML = `<option value="">All countries</option>` +
    sorted.map(c => `<option value="${esc(c.key)}">${esc(c.label)} (${c.applications})</option>`).join('');
  if (keep) {
    if (![...sel.options].some(o => o.value === keep)) sel.add(new Option(keep, keep));
    sel.value = keep;
  }
}

// Country flag + code for tables; a quiet dash when unknown.
function countryCell(iso) {
  if (!iso) return '<span style="color:var(--text-3);">—</span>';
  return `<span class="geo-cell">${window.geoFlag ? geoFlag(iso, 18) : ''}<span class="geo-code">${esc(iso)}</span></span>`;
}

function setNavBadge(id, count) {
  const badge = document.getElementById(id);
  if (!badge) return;
  badge.style.display = count > 0 ? 'inline-flex' : 'none';
  badge.textContent = count || 0;
}

function statCard(icon, value, label, bg, color) {
  return `
    <div class="stat-card">
      <div class="stat-card-top">
        <div class="stat-card-label">${label}</div>
        <div class="stat-card-icon">${icon}</div>
      </div>
      <div class="stat-card-value">${(value ?? 0).toLocaleString()}</div>
    </div>`;
}

// Overview queues: one soft mini card per student. Tap the card for the full journey.
function compactStudentTable(students, emptyIcon, emptyText) {
  if (!students.length) return emptyCards(emptyIcon, emptyText);
  return `<div class="mini-list">${students.map(s => {
    const full = `${s.first_name || ''} ${s.last_name || ''}`.trim();
    return `
      <div class="mini-card" onclick="openStudent(${Number(s.id)})">
        ${avatarHTML(full, 'is-sm')}
        <div class="mini-main">
          <button type="button" class="sc-name" onclick="event.stopPropagation();openStudent(${Number(s.id)})">${s.country && window.geoFlag ? geoFlag(s.country, 14) : ''}${esc(full)}</button>
          <div class="sc-sub"><span class="sc-tag is-track">${esc(s.domain || '—')}</span><span title="${esc(fmtDateTime(s.created_at))}">${esc(timeAgo(s.created_at))}</span></div>
        </div>
        <div class="mini-actions">${cardActions(s, { journey: false })}</div>
      </div>`;
  }).join('')}</div>`;
}

async function loadRecentApplications(silent = false) {
  const el = document.getElementById('recent-applications');
  if (!el) return;
  if (!silent && !el.querySelector('.mini-list')) {
    el.innerHTML = `<div class="loading-overlay"><div class="spinner"></div></div>`;
  }
  try {
    const data = await api('/api/admin/students?status=applied&limit=5');
    el.innerHTML = compactStudentTable(data.students || [], '🎉', 'No pending applications');
  } catch(e) {
    if (!silent) el.innerHTML = `<div class="empty-state"><div class="empty-state-text">${esc(e.message)}</div></div>`;
  }
}

async function loadShortlisted(silent = false) {
  const el = document.getElementById('overview-shortlisted');
  if (!el) return;
  if (!silent && !el.querySelector('.mini-list')) {
    el.innerHTML = `<div class="loading-overlay"><div class="spinner"></div></div>`;
  }
  try {
    const data = await api('/api/admin/students?status=shortlisted&limit=5');
    el.innerHTML = compactStudentTable(data.students || [], '✅', 'No shortlisted students waiting to be enrolled');
    const sub = document.getElementById('overview-shortlisted-count');
    if (sub) sub.textContent = data.total ? `${data.total} waiting to be enrolled` : 'Ready to enroll';
  } catch(e) {
    if (!silent) el.innerHTML = `<div class="empty-state"><div class="empty-state-text">${esc(e.message)}</div></div>`;
  }
}

function refreshStudentViews() {
  if (currentPage === 'overview') {
    loadRecentApplications(true);
    loadShortlisted(true);
  }
  if (currentPage === 'students') loadStudents(true);
  if (currentPage === 'alumni') loadAlumni(true);
  if (window.refreshStudentSheet) refreshStudentSheet();
  loadStats();
}

// ─── PAGINATION ───
function renderPager(elId, state, loaderName) {
  const el = document.getElementById(elId);
  if (!el) return;
  if (!state.total) { el.innerHTML = ''; return; }
  const pageSize = state.limit || STUDENTS_PAGE_SIZE;
  const from = (state.page - 1) * pageSize + 1;
  const to = Math.min(state.total, state.page * pageSize);
  el.innerHTML = `
    <span>Showing ${from}–${to} of ${state.total} · Page ${state.page} of ${state.totalPages}</span>
    <div style="display:flex;gap:8px;">
      <button class="btn btn-ghost btn-sm" onclick="${loaderName}(${state.page - 1})" ${state.page <= 1 ? 'disabled' : ''}>← Prev</button>
      <button class="btn btn-ghost btn-sm" onclick="${loaderName}(${state.page + 1})" ${state.page >= state.totalPages ? 'disabled' : ''}>Next →</button>
    </div>`;
}

function debounce(fn, ms) {
  let t;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}

// ─── STUDENTS ───
let _studentsReq = 0;
async function loadStudents(silent = false) {
  const tbody = document.getElementById('students-grid');
  if (!tbody) return;
  syncStatusChips();
  if (!silent) tbody.innerHTML = LOADING_CARDS;
  const sizeSel = document.getElementById('students-page-size');
  if (sizeSel) sizeSel.value = String(studentsState.limit);
  const reqId = ++_studentsReq;
  const params = new URLSearchParams({ page: studentsState.page, limit: studentsState.limit, paid: 'false' });
  if (studentsState.status) params.set('status', studentsState.status);
  if (studentsState.q) params.set('q', studentsState.q);
  if (studentsState.country) params.set('country', studentsState.country);
  try {
    const data = await api(`/api/admin/students?${params}`);
    if (reqId !== _studentsReq) return; // a newer search/page request superseded this one
    studentsState.total = data.total || 0;
    studentsState.totalPages = data.total_pages || 1;
    // Deleting the last row of the last page — step back instead of showing an empty page
    if (!data.students.length && studentsState.page > 1 && studentsState.total) {
      studentsState.page = studentsState.totalPages;
      return loadStudents(silent);
    }
    allStudents = data.students || [];
    renderStudents(allStudents);
    renderPager('students-pagination', studentsState, 'goToStudentsPage');
  } catch(e) {
    if (reqId !== _studentsReq) return;
    if (!silent) tbody.innerHTML = emptyCards('⚠️', esc(e.message));
  }
}

function setStudentsPageSize(value) {
  const n = Number(value);
  studentsState.limit = STUDENTS_PAGE_SIZES.includes(n) ? n : STUDENTS_PAGE_SIZE;
  localStorage.setItem('skillme_admin_students_page_size', String(studentsState.limit));
  studentsState.page = 1;
  loadStudents();
}

function goToStudentsPage(page) {
  studentsState.page = Math.max(1, Math.min(page, studentsState.totalPages || 1));
  loadStudents();
}

const _debouncedStudentSearch = debounce(() => loadStudents(), 300);
function filterStudents() {
  studentsState.q = (document.getElementById('student-search')?.value || '').trim();
  studentsState.status = document.getElementById('status-filter')?.value || '';
  studentsState.country = document.getElementById('country-filter')?.value || '';
  studentsState.page = 1;
  clearStudentSelection(); // a selection belongs to the view it was made in
  _debouncedStudentSearch();
}

function showStudentsWithStatus(status) {
  const sel = document.getElementById('status-filter');
  if (sel) sel.value = status;
  const cf = document.getElementById('country-filter');
  if (cf) cf.value = '';
  studentsState.status = status;
  studentsState.country = '';
  studentsState.page = 1;
  clearStudentSelection();
  navigate('students');
}
function showApplicationsToReview() { showStudentsWithStatus('applied'); }

function renderStudents(students) {
  const grid = document.getElementById('students-grid');
  const count = document.getElementById('students-count');
  if (count) count.textContent = studentsState.total ? `${studentsState.total.toLocaleString('en-IN')} student${studentsState.total === 1 ? '' : 's'}` : '';
  syncStatusChips();
  if (!students.length) {
    grid.innerHTML = emptyCards('🔍', studentsState.q || studentsState.status || studentsState.country
      ? 'No students match these filters' : 'No students yet');
    updateStudentsBulkBar();
    return;
  }
  // A selected student's status may have changed since it was ticked (single-row action,
  // another admin) — keep the remembered status current so the bulk bar stays right.
  students.forEach(s => { if (selectedStudents.has(s.id)) selectedStudents.set(s.id, s.status); });
  grid.innerHTML = students.map(s => studentCard(s)).join('');
  updateStudentsBulkBar();
}

// Status chips above the student cards (they drive the hidden #status-filter value).
function setStudentStatus(status) {
  const el = document.getElementById('status-filter');
  if (el) el.value = status;
  filterStudents();
}
function syncStatusChips() {
  const cur = document.getElementById('status-filter')?.value || '';
  document.querySelectorAll('#student-status-chips .chip').forEach(c => {
    const on = (c.dataset.status || '') === cur;
    c.classList.toggle('is-on', on);
    c.setAttribute('aria-pressed', on ? 'true' : 'false');
  });
}

// ─── STUDENTS: BULK SELECTION & ACTIONS ───
// Which current statuses each bulk action applies to — mirrors BULK_STUDENT_SOURCES on the server.
const BULK_STUDENT_SOURCES = {
  shortlisted: ['applied'],
  enrolled:    ['applied', 'shortlisted', 'dropped'],
  dropped:     ['applied', 'shortlisted', 'enrolled', 'completed'],
};
const BULK_STUDENT_LABELS = {
  shortlisted: { verb: 'Shortlist', ing: 'Shortlisting', done: 'Shortlisted', email: 'a shortlist email' },
  enrolled:    { verb: 'Enroll',    ing: 'Enrolling',    done: 'Enrolled',    email: 'an offer letter' },
  dropped:     { verb: 'Drop',      ing: 'Dropping',     done: 'Dropped',     email: null },
};
const STUDENT_STATUS_ORDER = ['applied', 'shortlisted', 'enrolled', 'completed', 'dropped'];

function toggleStudentSelected(id, checked) {
  if (studentsAllMatching) {
    // Unticking one row out of "all matching" falls back to an explicit list of what's visible
    exitAllMatching();
    allStudents.forEach(s => selectedStudents.set(s.id, s.status));
  }
  const s = allStudents.find(x => x.id === id);
  if (checked && s) selectedStudents.set(id, s.status);
  else selectedStudents.delete(id);
  syncStudentRowChecks();
  updateStudentsBulkBar();
}

function toggleSelectPageStudents(checked) {
  exitAllMatching();
  allStudents.forEach(s => checked ? selectedStudents.set(s.id, s.status) : selectedStudents.delete(s.id));
  syncStudentRowChecks();
  updateStudentsBulkBar();
}

async function selectAllMatchingStudents() {
  studentsAllMatching = true;
  studentsMatchingCounts = null; // "Counting…" until the server answers
  syncStudentRowChecks();
  updateStudentsBulkBar();
  const reqId = ++_studentsCountsReq;
  const params = new URLSearchParams({ paid: 'false' });
  if (studentsState.status) params.set('status', studentsState.status);
  if (studentsState.q) params.set('q', studentsState.q);
  if (studentsState.country) params.set('country', studentsState.country);
  try {
    const counts = await api(`/api/admin/students/status-counts?${params}`);
    if (reqId !== _studentsCountsReq || !studentsAllMatching) return;
    studentsMatchingCounts = counts;
  } catch (e) {
    if (reqId !== _studentsCountsReq) return;
    toast(`Could not count matching students: ${e.message}`, 'error');
    exitAllMatching();
    allStudents.forEach(s => selectedStudents.set(s.id, s.status)); // fall back to this page
  }
  syncStudentRowChecks();
  updateStudentsBulkBar();
}

function exitAllMatching() {
  studentsAllMatching = false;
  studentsMatchingCounts = null;
  _studentsCountsReq++; // drop any in-flight count
}

function clearStudentSelection() {
  exitAllMatching();
  selectedStudents.clear();
  syncStudentRowChecks();
  updateStudentsBulkBar();
}

// Tick/untick the visible rows to match the selection, without re-rendering the table.
function syncStudentRowChecks() {
  document.querySelectorAll('.student-row-check').forEach(cb => {
    const on = studentsAllMatching || selectedStudents.has(Number(cb.dataset.id));
    cb.checked = on;
    cb.closest('.sc-card')?.classList.toggle('is-selected', on);
  });
}

// What the current selection holds: total, per-status counts, and how many each action fits.
// null while the all-matching counts are still loading.
function studentSelectionSummary() {
  if (studentsAllMatching) {
    if (!studentsMatchingCounts) return null;
    return {
      total: studentsMatchingCounts.total || 0,
      byStatus: studentsMatchingCounts.by_status || {},
      eligible: studentsMatchingCounts.eligible || {},
    };
  }
  const byStatus = {};
  selectedStudents.forEach(status => { byStatus[status] = (byStatus[status] || 0) + 1; });
  const eligible = {};
  for (const [action, sources] of Object.entries(BULK_STUDENT_SOURCES)) {
    eligible[action] = sources.reduce((n, src) => n + (byStatus[src] || 0), 0);
  }
  return { total: selectedStudents.size, byStatus, eligible };
}

function updateStudentsBulkBar() {
  const bar = document.getElementById('students-bulk-bar');
  if (!bar) return;
  const pageSelected = allStudents.filter(s => studentsAllMatching || selectedStudents.has(s.id)).length;
  const headerCb = document.getElementById('students-select-all');
  if (headerCb) {
    headerCb.checked = allStudents.length > 0 && pageSelected === allStudents.length;
    headerCb.indeterminate = pageSelected > 0 && pageSelected < allStudents.length;
  }
  if (!studentsAllMatching && !selectedStudents.size) { bar.style.display = 'none'; return; }
  bar.style.display = 'flex';

  const summary = studentSelectionSummary();
  const countEl = document.getElementById('students-selected-count');
  const breakdownEl = document.getElementById('students-selected-breakdown');
  if (countEl && !_bulkStudentsRunning) {
    countEl.textContent = !summary
      ? 'Counting matching students…'
      : studentsAllMatching
        ? `All ${summary.total.toLocaleString()} matching students selected`
        : `${summary.total.toLocaleString()} student${summary.total !== 1 ? 's' : ''} selected`
          + (summary.total > pageSelected ? ` (${pageSelected} on this page)` : '');
  }
  if (breakdownEl) {
    breakdownEl.textContent = summary
      ? STUDENT_STATUS_ORDER.filter(st => summary.byStatus[st])
          .map(st => `${summary.byStatus[st].toLocaleString()} ${st}`).join(' · ')
      : '';
  }

  // Gmail-style: once the whole page is ticked, offer to extend to every matching student
  const more = document.getElementById('students-select-matching');
  if (more) {
    const offer = !studentsAllMatching && allStudents.length > 0
      && pageSelected === allStudents.length && studentsState.total > selectedStudents.size;
    more.style.display = offer ? '' : 'none';
    if (offer) more.textContent = `Select all ${studentsState.total.toLocaleString()} matching students`;
  }

  // Only show the actions that apply to someone in the selection, with how many they'd change.
  let shown = 0;
  for (const action of Object.keys(BULK_STUDENT_SOURCES)) {
    const btn = document.getElementById(`students-bulk-${action}`);
    if (!btn) continue;
    const n = summary ? summary.eligible[action] || 0 : 0;
    btn.style.display = n ? '' : 'none';
    btn.disabled = _bulkStudentsRunning;
    if (!n) continue;
    shown++;
    const L = BULK_STUDENT_LABELS[action];
    const verb = action === 'enrolled' && sourcesOnly(summary, ['dropped']) ? 'Re-enroll' : L.verb;
    btn.textContent = `${verb} ${n.toLocaleString()}`;
    const skip = summary.total - n;
    btn.title = skip
      ? `${verb} ${n.toLocaleString()} · ${skip.toLocaleString()} selected student${skip !== 1 ? 's are' : ' is'} not eligible and will be left as they are`
      : `${verb} all ${n.toLocaleString()} selected`;
  }
  const none = document.getElementById('students-bulk-none');
  if (none) none.style.display = summary && !shown ? '' : 'none';
}

// True when every student in the selection has one of `statuses`.
function sourcesOnly(summary, statuses) {
  return Object.entries(summary.byStatus).every(([st, n]) => !n || statuses.includes(st));
}

// Brevo credits left today across all accounts that still have quota; null if unknown.
async function emailCreditsLeft() {
  try {
    const data = await api('/api/admin/email/quota');
    return (data.accounts || []).filter(a => !a.exhausted)
      .reduce((sum, a) => sum + (Number(a.credits_left) || 0), 0);
  } catch (_) {
    return null;
  }
}

let _bulkStudentsRunning = false;
async function bulkStudentAction(target) {
  const L = BULK_STUDENT_LABELS[target];
  const summary = studentSelectionSummary();
  if (!L || !summary || _bulkStudentsRunning) return;
  const sources = BULK_STUDENT_SOURCES[target];
  const count = summary.eligible[target] || 0;
  if (!count) return;
  const skip = summary.total - count;
  const who = `${count.toLocaleString()} student${count !== 1 ? 's' : ''}`;

  let msg = `${L.verb} ${who}?`;
  const from = sources.filter(st => summary.byStatus[st])
    .map(st => `${summary.byStatus[st].toLocaleString()} ${st}`).join(', ');
  if (from) msg += `\n(${from})`;
  if (skip) msg += `\n\n${skip.toLocaleString()} other selected student${skip !== 1 ? 's are' : ' is'} not eligible and will be left as ${skip !== 1 ? 'they are' : 'is'}.`;
  if (L.email) {
    const credits = await emailCreditsLeft();
    msg += `\n\nEach one gets ${L.email} (${count.toLocaleString()} email${count !== 1 ? 's' : ''}).`;
    if (credits !== null) {
      msg += ` Brevo credits left today: ${credits.toLocaleString()}.`;
      if (count > credits) {
        msg += `\n\n⚠️ That is more than today's credits. The status changes will still go through, but emails past the limit fail. Resend them from the email logs after the quota resets (05:30 IST).`;
      }
    }
  } else {
    msg += `\n\nTheir progress, payments and certificates are kept — you can re-enroll them later.`;
  }
  if (!confirm(msg)) return;

  _bulkStudentsRunning = true;
  updateStudentsBulkBar(); // disables the action buttons
  const countEl = document.getElementById('students-selected-count');
  const progress = (n) => { if (countEl) countEl.textContent = `${L.ing}… ${n.toLocaleString()} of ${count.toLocaleString()}`; };
  progress(0);

  let updated = 0;
  let skipped = 0;
  const failed = new Map(); // student_id → error (de-duped across rounds)
  const absorb = (r) => {
    updated += r.updated || 0;
    skipped += (r.skipped || []).length;
    (r.failed || []).forEach(f => failed.set(f.student_id, f.error));
    progress(updated);
  };
  const CHUNK = 100; // = BULK_STUDENTS_MAX on the server
  try {
    if (studentsAllMatching) {
      const filter = {
        status: studentsState.status || null,
        q: studentsState.q || null,
        country: studentsState.country || null,
        paid: false, // the Students page never shows alumni
      };
      // The server only picks eligible students, handles CHUNK per call and reports how many
      // still match; stop when done or when a round makes no progress (only failing ones left).
      for (let round = 0; round < 200; round++) {
        const r = await api('/api/admin/students/bulk-status', {
          method: 'POST', body: JSON.stringify({ status: target, filter }),
        });
        absorb(r);
        if (!r.remaining || !r.updated) break;
      }
    } else {
      // Send only the students this action applies to — no wasted rows, no "skipped" noise.
      const ids = [...selectedStudents].filter(([, st]) => sources.includes(st)).map(([id]) => id);
      for (let i = 0; i < ids.length; i += CHUNK) {
        const r = await api('/api/admin/students/bulk-status', {
          method: 'POST', body: JSON.stringify({ status: target, student_ids: ids.slice(i, i + CHUNK) }),
        });
        absorb(r);
      }
    }
    const parts = [`${L.done} ${updated.toLocaleString()} student${updated !== 1 ? 's' : ''}`];
    if (skipped) parts.push(`${skipped.toLocaleString()} skipped (status changed meanwhile)`);
    if (failed.size) parts.push(`${failed.size} failed`);
    toast(parts.join(' · '), failed.size ? 'error' : 'success');
    if (failed.size) console.warn('Bulk student action failures:', Object.fromEntries(failed));
  } catch (e) {
    toast(`${L.verb} stopped after ${updated.toLocaleString()} student${updated !== 1 ? 's' : ''}: ${e.message}`, 'error');
  } finally {
    _bulkStudentsRunning = false;
    clearStudentSelection();
    refreshStudentViews();
  }
}

// ─── ALUMNI ───
let _alumniReq = 0;
async function loadAlumni(silent = false) {
  const tbody = document.getElementById('alumni-grid');
  if (!tbody) return;
  if (!silent) tbody.innerHTML = LOADING_CARDS;
  const reqId = ++_alumniReq;
  const params = new URLSearchParams({ page: alumniState.page, limit: STUDENTS_PAGE_SIZE, paid: 'true' });
  if (alumniState.q) params.set('q', alumniState.q);
  try {
    const data = await api(`/api/admin/students?${params}`);
    if (reqId !== _alumniReq) return;
    alumniState.total = data.total || 0;
    alumniState.totalPages = data.total_pages || 1;
    if (!data.students.length && alumniState.page > 1 && alumniState.total) {
      alumniState.page = alumniState.totalPages;
      return loadAlumni(silent);
    }
    allAlumni = data.students || [];
    renderAlumni(allAlumni);
    renderPager('alumni-pagination', alumniState, 'goToAlumniPage');
    if (!alumniState.q) setNavBadge('alumni-badge', alumniState.total);
  } catch(e) {
    if (reqId !== _alumniReq) return;
    if (!silent) tbody.innerHTML = emptyCards('⚠️', esc(e.message));
  }
}

function goToAlumniPage(page) {
  alumniState.page = Math.max(1, Math.min(page, alumniState.totalPages || 1));
  loadAlumni();
}

const _debouncedAlumniSearch = debounce(() => loadAlumni(), 300);
function filterAlumni() {
  alumniState.q = (document.getElementById('alumni-search')?.value || '').trim();
  alumniState.page = 1;
  _debouncedAlumniSearch();
}

function renderAlumni(alumni) {
  const grid = document.getElementById('alumni-grid');
  if (!grid) return;
  const count = document.getElementById('alumni-count');
  if (count) count.textContent = alumniState.total ? `${alumniState.total.toLocaleString('en-IN')} alumni` : '';
  if (!alumni.length) {
    grid.innerHTML = emptyCards('🎓', alumniState.q ? 'No alumni match your search' : 'No alumni yet. Students appear here after they pay.');
    return;
  }
  grid.innerHTML = alumni.map(s => studentCard(s, { selectable: false, alumni: true })).join('');
}

// ─── NAME CHANGES ───
const nameChangeState = { page: 1, q: '', total: 0, totalPages: 1 };
let _nameChangeReq = 0;

// SQLite timestamps are UTC without a zone ("2026-11-20 09:30:00").
function fmtUtcDateTime(ts) {
  if (!ts) return { date: '—', time: '' };
  const d = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(ts) ? ts : String(ts).replace(' ', 'T') + 'Z');
  if (isNaN(d)) return { date: esc(ts), time: '' };
  return {
    date: d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }),
    time: d.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' }),
  };
}

async function loadNameChanges() {
  const tbody = document.getElementById('nc-tbody');
  if (!tbody) return;
  tbody.innerHTML = `<tr><td colspan="5"><div class="loading-overlay"><div class="spinner"></div></div></td></tr>`;
  const reqId = ++_nameChangeReq;
  const params = new URLSearchParams({ page: nameChangeState.page, limit: STUDENTS_PAGE_SIZE });
  if (nameChangeState.q) params.set('q', nameChangeState.q);
  try {
    const data = await api(`/api/admin/name-changes?${params}`);
    if (reqId !== _nameChangeReq) return;
    nameChangeState.total = data.total || 0;
    nameChangeState.totalPages = data.total_pages || 1;
    if (!data.changes.length && nameChangeState.page > 1 && nameChangeState.total) {
      nameChangeState.page = nameChangeState.totalPages;
      return loadNameChanges();
    }
    renderNameChangeStats(data.stats || {}, data.limit || 2);
    renderNameChanges(data.changes || [], data.limit || 2);
    renderPager('nc-pagination', nameChangeState, 'goToNameChangePage');
  } catch (e) {
    if (reqId !== _nameChangeReq) return;
    tbody.innerHTML = `<tr><td colspan="5"><div class="empty-state"><div class="empty-state-text">${esc(e.message)}</div></div></td></tr>`;
  }
}

function goToNameChangePage(page) {
  nameChangeState.page = Math.max(1, Math.min(page, nameChangeState.totalPages || 1));
  loadNameChanges();
}

const _debouncedNameChangeSearch = debounce(() => loadNameChanges(), 300);
function filterNameChanges() {
  nameChangeState.q = (document.getElementById('nc-search')?.value || '').trim();
  nameChangeState.page = 1;
  _debouncedNameChangeSearch();
}

function renderNameChangeStats(stats, limit) {
  const el = document.getElementById('nc-stats');
  if (!el) return;
  const i = (d) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="16" height="16">${d}</svg>`;
  el.innerHTML = [
    statCard(i('<path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/>'), stats.changes, 'Total changes'),
    statCard(i('<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/>'), stats.people, 'Students who changed'),
    statCard(i('<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>'), stats.maxed_out, `Used all ${limit} changes`),
    statCard(i('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'), stats.last_7_days, 'Last 7 days'),
  ].join('');
}

function renderNameChanges(changes, limit) {
  const tbody = document.getElementById('nc-tbody');
  if (!tbody) return;
  if (!changes.length) {
    tbody.innerHTML = `<tr><td colspan="5"><div class="empty-state"><div class="empty-state-icon">🪪</div><div class="empty-state-text">${nameChangeState.q ? 'No name changes match your search' : 'No student has changed their name yet'}</div></div></td></tr>`;
    return;
  }
  tbody.innerHTML = changes.map(c => {
    const current = c.current_name || c.new_name || '';
    const when = fmtUtcDateTime(c.changed_at);
    const last = Number(c.change_number) >= Number(limit);
    return `
    <tr>
      <td>
        <div class="nc-student">
          <div class="avatar">${esc((current[0] || '?').toUpperCase())}</div>
          <div class="nc-student-text">
            <div class="nc-student-name">${esc(current || '—')}</div>
            <div class="nc-student-meta">${esc(c.email)}${c.domain ? ` · ${esc(c.domain)}` : ''}</div>
          </div>
        </div>
      </td>
      <td>
        <div class="nc-diff">
          <span class="nc-old" title="Before">${esc(c.old_name || '—')}</span>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="14" height="14" role="img" aria-label="changed to"><path d="M5 12h14M13 6l6 6-6 6"/></svg>
          <span class="nc-new" title="After">${esc(c.new_name)}</span>
        </div>
      </td>
      <td><span class="nc-attempt${last ? ' is-last' : ''}">${Number(c.change_number)} of ${Number(limit)}</span></td>
      <td><div class="nc-when">${when.date}</div><div class="nc-when-time">${when.time}</div></td>
      <td>${c.paid
        ? '<span class="badge badge-approved">Paid · name locked</span>'
        : '<span class="badge nc-badge-open">Not paid yet</span>'}</td>
    </tr>`;
  }).join('');
}

// ─── STUDENT ACTIONS ───
function setBusy(btn, label) {
  if (!btn) return () => {};
  const orig = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = `<span style="display:inline-block;width:11px;height:11px;border:2px solid currentColor;border-top-color:transparent;border-radius:50%;animation:spin 0.6s linear infinite;vertical-align:middle;margin-right:4px;"></span> ${label}`;
  return () => { btn.disabled = false; btn.innerHTML = orig; };
}

async function updateStatus(studentId, newStatus, btn) {
  const restore = setBusy(btn, 'Saving...');
  try {
    await api(`/api/admin/students/${studentId}/status`, {
      method: 'PATCH',
      body: JSON.stringify({ status: newStatus })
    });
    toast(`Student status updated to "${newStatus}"`);
    refreshStudentViews();
  } catch(e) {
    toast(e.message, 'error');
    restore();
  }
}

async function dropStudent(studentId, name, btn) {
  if (!confirm(`Drop ${name}?\n\nTheir progress, payments and certificates are kept — you can re-enroll them later and they will continue where they left off.`)) return;
  return updateStatus(studentId, 'dropped', btn);
}

async function deleteStudent(studentId, name, email) {
  if (!confirm(`Are you sure you want to PERMANENTLY DELETE "${name}" (${email}) from the database?\n\nThis will completely wipe:\n- Student profile & application\n- Enrollment & weekly progress\n- Task submissions & urgent requests\n- Certificates & payment records\n- OTP tokens & email logs\n\nWhen this user returns, they will be treated as a completely brand-new user.\n\nThis action cannot be undone.`)) {
    return;
  }
  try {
    await api(`/api/admin/students/${studentId}`, { method: 'DELETE' });
    toast(`🗑️ Permanently deleted ${name} (${email}) from database.`);
    refreshStudentViews();
  } catch(e) {
    toast(`Failed to delete student: ${e.message}`, 'error');
  }
}

async function issueCertificate(studentId, batchId, name) {
  // Open the tab synchronously so popup blockers allow it, then point it at the certificate.
  const win = window.open('', '_blank');
  try {
    const data = await api(`/api/certificates/issue/${studentId}/${batchId}`, { method: 'POST' });
    toast(`Certificate ${data.cert_id} issued to ${name}!`);
    const certUrl = `${window.SKILLME_FRONTEND || window.location.origin}/certificate.html?cert_id=${encodeURIComponent(data.cert_id)}`;
    if (win) win.location.href = certUrl; else window.open(certUrl, '_blank');
  } catch(e) {
    if (win) win.close();
    toast(e.message, 'error');
  }
}

async function enrollStudent(studentId, name, btn) {
  const restore = setBusy(btn, 'Enrolling...');
  try {
    const data = await api(`/api/admin/students/${studentId}/enroll`, { method: 'POST' });
    toast(data.reactivated ? `✅ Re-enrolled ${name} — previous progress kept` : `✅ Enrolled ${name}! Offer letter is on its way.`);
    refreshStudentViews();
  } catch(e) {
    toast(`Enrollment failed: ${e.message}`, 'error');
    restore();
  }
}

// ─── EMAIL SETTINGS ───
async function loadEmailStatus() {
  const badge = document.getElementById('email-status-badge');
  const fromEl = document.getElementById('email-from-display');
  if (!badge) return;
  try {
    // Try sending a test via a simple health ping to the backend
    const res = await fetch(`${API}/api/admin/stats`, { headers: { 'X-Admin-Key': adminKey } });
    if (res.ok) {
      badge.style.background = 'var(--ok-wash)';
      badge.style.borderColor = 'var(--ok-line)';
      badge.style.color = 'var(--ok)';
      badge.textContent = '\u25cf Email Enabled';
    }
  } catch(e) {
    badge.style.background = 'var(--danger-wash)';
    badge.style.borderColor = 'var(--danger-line)';
    badge.style.color = 'var(--danger)';
    badge.textContent = '\u25cf Offline';
  }
  // Show from email from .env config — we can infer from backend info
  if (fromEl) fromEl.textContent = 'noreply@skillme.in';
}

async function sendTestEmail() {
  const input = document.getElementById('test-email-input');
  const btn = document.getElementById('test-email-btn');
  const result = document.getElementById('test-email-result');
  const email = input.value.trim();
  if (!email || !email.includes('@')) {
    result.style.display = 'block';
    result.style.color = 'var(--danger)';
    result.textContent = '\u274c Please enter a valid email address.';
    return;
  }
  btn.textContent = 'Sending...';
  btn.disabled = true;
  result.style.display = 'none';
  try {
    const data = await api('/api/admin/email/test', {
      method: 'POST',
      body: JSON.stringify({ to_email: email })
    });
    result.style.display = 'block';
    if (data.status === 'sent') {
      result.style.color = 'var(--ok)';
      result.textContent = `\u2705 Test email sent successfully to ${email}! Check your inbox.`;
      toast('Test email sent!');
    } else {
      result.style.color = 'var(--danger)';
      result.textContent = `\u274c ${data.message || 'Failed to send email. Check SMTP credentials.'}`;
    }
  } catch(e) {
    result.style.display = 'block';
    result.style.color = 'var(--danger)';
    result.textContent = `\u274c ${e.message}`;
  } finally {
    btn.textContent = 'Send Test';
    btn.disabled = false;
  }
}

// ─── EMAIL DIRECTORY (per-student contact + delivery health) ───
const emailDirectoryState = { page: 1, q: '', total: 0, totalPages: 1, limit: STUDENTS_PAGE_SIZE };
let _emailDirReq = 0;

async function loadEmailDirectory(silent = false) {
  const tbody = document.getElementById('email-directory-tbody');
  if (!tbody) return;
  if (!silent) {
    tbody.innerHTML = `<tr><td colspan="8"><div class="loading-overlay"><div class="spinner"></div></div></td></tr>`;
  }
  const reqId = ++_emailDirReq;
  const params = new URLSearchParams({ page: emailDirectoryState.page, limit: emailDirectoryState.limit });
  if (emailDirectoryState.q) params.set('q', emailDirectoryState.q);
  try {
    const data = await api(`/api/admin/email/directory?${params}`);
    if (reqId !== _emailDirReq) return;
    emailDirectoryState.total = data.total || 0;
    emailDirectoryState.totalPages = data.total_pages || 1;
    if (!data.students.length && emailDirectoryState.page > 1 && emailDirectoryState.total) {
      emailDirectoryState.page = emailDirectoryState.totalPages;
      return loadEmailDirectory(silent);
    }
    renderEmailDirectory(data.students || []);
    renderPager('email-directory-pagination', emailDirectoryState, 'goToEmailDirectoryPage');
  } catch(e) {
    if (reqId !== _emailDirReq) return;
    tbody.innerHTML = `<tr><td colspan="8"><div class="empty-state"><div class="empty-state-text">${esc(e.message)}</div></div></td></tr>`;
  }
}

function renderEmailDirectory(students) {
  const tbody = document.getElementById('email-directory-tbody');
  if (!tbody) return;
  if (!students.length) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;color:var(--text-secondary);padding:32px;">No students found.</td></tr>`;
    return;
  }
  tbody.innerHTML = students.map(s => {
    const bounced = s.emails_bounced > 0
      ? `<span style="color:var(--danger);font-weight:700;">${s.emails_bounced}</span>`
      : `<span style="color:var(--text-secondary);">0</span>`;
    const failed = s.emails_failed > 0
      ? `<span style="color:var(--warn);font-weight:700;">${s.emails_failed}</span>`
      : `<span style="color:var(--text-secondary);">0</span>`;
    return `
    <tr>
      <td style="font-weight:500;">${esc(s.first_name)} ${esc(s.last_name)}</td>
      <td style="font-size:0.82rem;color:var(--text-secondary);">${esc(s.email)}</td>
      <td>${esc(s.domain || '—')}</td>
      <td>${statusBadge(s.status)}</td>
      <td>${s.emails_sent || 0}</td>
      <td>${failed}</td>
      <td>${bounced}</td>
      <td style="font-size:0.8rem;color:var(--text-secondary);">${s.last_email_type ? esc(s.last_email_type) + ' · ' + fmtDate(s.last_email_at) : '—'}</td>
    </tr>`;
  }).join('');
}

function goToEmailDirectoryPage(page) {
  emailDirectoryState.page = Math.max(1, Math.min(page, emailDirectoryState.totalPages || 1));
  loadEmailDirectory();
}

const _debouncedEmailDirSearch = debounce(() => loadEmailDirectory(), 300);
function debounceEmailDirectory() {
  emailDirectoryState.q = (document.getElementById('email-directory-search')?.value || '').trim();
  emailDirectoryState.page = 1;
  _debouncedEmailDirSearch();
}

// ─── EMAIL SEND LOG ───
const emailLogState = { page: 1, total: 0, totalPages: 1, limit: 50 };
let _emailLogReq = 0;

async function loadEmailLogs(silent = false) {
  const tbody = document.getElementById('email-log-tbody');
  if (!tbody) return;
  if (!silent) {
    tbody.innerHTML = `<tr><td colspan="7"><div class="loading-overlay"><div class="spinner"></div></td></tr>`;
  }
  const reqId = ++_emailLogReq;
  const type = document.getElementById('email-log-type-filter')?.value || '';
  const recipient = (document.getElementById('email-log-recipient-filter')?.value || '').trim();
  const status = document.getElementById('email-log-status-filter')?.value || '';
  const params = new URLSearchParams({ page: emailLogState.page, limit: emailLogState.limit });
  if (type) params.set('email_type', type);
  if (recipient) params.set('recipient', recipient);
  if (status) params.set('status', status);
  try {
    const data = await api(`/api/admin/email/logs?${params}`);
    if (reqId !== _emailLogReq) return;
    emailLogState.total = data.total || 0;
    emailLogState.totalPages = data.total_pages || 1;
    renderEmailLogs(data.logs || []);
    renderPager('email-log-pagination', emailLogState, 'goToEmailLogPage');
  } catch(e) {
    if (reqId !== _emailLogReq) return;
    tbody.innerHTML = `<tr><td colspan="7"><div class="empty-state"><div class="empty-state-text">${esc(e.message)}</div></div></td></tr>`;
  }
}

function renderEmailLogs(logs) {
  const tbody = document.getElementById('email-log-tbody');
  if (!tbody) return;
  if (!logs.length) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--text-secondary);padding:32px;">No emails match these filters.</td></tr>`;
    return;
  }
  tbody.innerHTML = logs.map(l => {
    const statusChip = l.status === 'sent'
      ? `<span style="color:var(--ok);font-weight:600;">Sent</span>`
      : `<span style="color:var(--danger);font-weight:600;" title="${esc(l.error_message || '')}">Failed</span>`;
    const engagement = [];
    if (l.delivered_at) engagement.push('📬 Delivered');
    if (l.opened_at) engagement.push(`👁️ Opened${l.opened_count > 1 ? ' x' + l.opened_count : ''}`);
    if (l.clicked_at) engagement.push(`🖱️ Clicked${l.clicked_count > 1 ? ' x' + l.clicked_count : ''}`);
    if (l.bounced_at) engagement.push(`⚠️ Bounced${l.bounce_type ? ' (' + esc(l.bounce_type) + ')' : ''}`);
    if (l.spam_reported_at) engagement.push('🚫 Spam');
    if (l.unsubscribed_at) engagement.push('✋ Unsubscribed');
    return `
    <tr>
      <td style="font-size:0.78rem;color:var(--text-secondary);">${fmtDate(l.sent_at)}</td>
      <td style="font-size:0.8rem;">${esc(l.email_type)}</td>
      <td style="font-size:0.82rem;">${esc(l.recipient_email)}</td>
      <td style="font-size:0.82rem;color:var(--text-secondary);">${esc(l.subject)}</td>
      <td style="font-size:0.8rem;color:var(--text-secondary);">${esc(l.student_name || '—')}</td>
      <td>${statusChip}</td>
      <td style="font-size:0.72rem;color:var(--text-secondary);">${engagement.join('<br>') || '—'}</td>
    </tr>`;
  }).join('');
}

function goToEmailLogPage(page) {
  emailLogState.page = Math.max(1, Math.min(page, emailLogState.totalPages || 1));
  loadEmailLogs();
}

const _debouncedEmailLogSearch = debounce(() => { emailLogState.page = 1; loadEmailLogs(); }, 300);
function debounceEmailLogs() { _debouncedEmailLogSearch(); }

async function loadEmailAggStats() {
  const el = document.getElementById('email-agg-stats');
  if (!el) return;
  try {
    const s = await api('/api/admin/email/stats');
    const chip = (label, value, color) => `
      <div style="padding:10px 16px;border-radius:8px;background:${tint(color,10)};border:1px solid ${tint(color,30)};font-size:0.8rem;min-width:110px;">
        <div style="color:var(--text-secondary);font-size:0.68rem;text-transform:uppercase;letter-spacing:.04em;margin-bottom:4px;">${label}</div>
        <div style="color:${color};font-weight:700;font-size:1.05rem;">${(value ?? 0).toLocaleString()}</div>
      </div>`;
    el.innerHTML = [
      chip('Total Sent', s.total, 'var(--accent-text)'),
      chip('Delivered', s.delivered, 'var(--ok)'),
      chip('Opened', s.opened, 'var(--info)'),
      chip('Clicked', s.clicked, 'var(--violet)'),
      chip('Failed', s.failed, 'var(--danger)'),
      chip('Bounced', s.bounced, 'var(--warn)'),
      chip('Spam Reports', s.spam_reported, 'var(--danger)'),
    ].join('');
  } catch(e) {
    el.innerHTML = `<div class="empty-state-text" style="font-size:0.8rem;">${esc(e.message)}</div>`;
  }
}

// ─── SUBMISSIONS (LinkedIn URL Review Queue) ───
let allSubmissions = [];
let selectedSubmissionIds = new Set();
let allUrgentRequests = [];

async function loadSubmissions() {
  const grid = document.getElementById('submissions-grid');
  if (!grid) return;
  grid.innerHTML = LOADING_CARDS;
  selectedSubmissionIds.clear();
  updateSubmissionsBulkBar();
  const status = document.getElementById('submission-status-filter')?.value || 'pending';
  try {
    const qs = status ? `?status=${encodeURIComponent(status)}` : '';
    const data = await api(`/api/admin/submissions${qs}`);
    allSubmissions = data.submissions || [];
    renderSubmissions(allSubmissions);
  } catch(e) {
    grid.innerHTML = emptyCards('⚠️', esc(e.message));
  }
}

function renderSubmissions(submissions) {
  const grid = document.getElementById('submissions-grid');
  if (!grid) return;
  const count = document.getElementById('submissions-count');
  if (count) count.textContent = submissions.length ? `${submissions.length} submission${submissions.length === 1 ? '' : 's'} · oldest first` : '';
  if (!submissions.length) {
    grid.innerHTML = emptyCards('🌿', 'Nothing here. All caught up!');
    return;
  }
  grid.innerHTML = submissions.map(s => {
    const full = `${s.first_name || ''} ${s.last_name || ''}`.trim();
    const url = safeUrl(s.linkedin_url);
    const pending = s.status === 'pending';
    const waitDays = pending && parseTs(s.submitted_at) ? (Date.now() - parseTs(s.submitted_at)) / 86400000 : 0;
    return `
    <article class="sc-card is-sub ${pending ? (waitDays > 2 ? 'is-late' : '') : `is-${esc(s.status)}`}${selectedSubmissionIds.has(s.id) ? ' is-selected' : ''}" onclick="openStudent(${Number(s.student_id)})">
      <div class="sc-top">
        ${pending ? `<label class="sc-check" onclick="event.stopPropagation()" title="Select">
          <input type="checkbox" class="submission-row-check" data-id="${Number(s.id)}" aria-label="Select ${esc(full)} week ${Number(s.week)}" ${selectedSubmissionIds.has(s.id) ? 'checked' : ''} onchange="toggleSubmissionSelected(${Number(s.id)}, this.checked)" /></label>` : ''}
        ${avatarHTML(full)}
        <div class="sc-id">
          <button type="button" class="sc-name" onclick="event.stopPropagation();openStudent(${Number(s.student_id)})">${esc(full)}</button>
          <div class="sc-sub">${esc(s.domain || '—')}</div>
        </div>
        <span class="sc-week">Week ${Number(s.week) || '—'}</span>
      </div>
      <div class="sc-email" title="${esc(s.email || '')}">✉️ ${esc(s.email || '—')}</div>
      <div class="sc-tags">
        ${statusBadge(s.status)}
        ${Number(s.attempts) > 1 ? `<span class="sc-tag" title="Resubmitted after a rejection">🔁 Attempt ${Number(s.attempts)}</span>` : ''}
        ${s.admin_note && !pending ? `<span class="sc-tag" title="${esc(s.admin_note)}">📝 Note</span>` : ''}
      </div>
      <div class="sc-foot">
        <span class="sc-when${waitDays > 2 ? ' is-late' : ''}" title="${esc(fmtDateTime(s.submitted_at))}">Sent ${esc(timeAgo(s.submitted_at))}</span>
        <div class="sc-actions">
          ${url ? `<a class="pill-btn is-info" href="${url}" target="_blank" rel="noopener noreferrer" onclick="event.stopPropagation()">View post ↗</a>` : ''}
          ${pending ? `
            <button class="pill-btn is-ok" onclick="event.stopPropagation();approveSubmission(${Number(s.id)})">✓ Approve</button>
            <button class="pill-btn is-danger" onclick="event.stopPropagation();rejectSubmission(${Number(s.id)})">✕ Reject</button>` : ''}
        </div>
      </div>
    </article>`;
  }).join('');
}

function toggleSubmissionSelected(id, checked) {
  if (checked) selectedSubmissionIds.add(id);
  else selectedSubmissionIds.delete(id);
  document.querySelector(`.submission-row-check[data-id="${id}"]`)?.closest('.sc-card')?.classList.toggle('is-selected', checked);
  updateSubmissionsBulkBar();
}

function toggleSelectAllSubmissions(checked) {
  selectedSubmissionIds.clear();
  if (checked) {
    allSubmissions.filter(s => s.status === 'pending').forEach(s => selectedSubmissionIds.add(s.id));
  }
  document.querySelectorAll('.submission-row-check').forEach(cb => {
    const id = parseInt(cb.dataset.id);
    cb.checked = selectedSubmissionIds.has(id);
    cb.closest('.sc-card')?.classList.toggle('is-selected', cb.checked);
  });
  updateSubmissionsBulkBar();
}

function clearSubmissionSelection() {
  selectedSubmissionIds.clear();
  document.querySelectorAll('.submission-row-check').forEach(cb => { cb.checked = false; cb.closest('.sc-card')?.classList.remove('is-selected'); });
  const selectAll = document.getElementById('submissions-select-all');
  if (selectAll) selectAll.checked = false;
  updateSubmissionsBulkBar();
}

function updateSubmissionsBulkBar() {
  const bar = document.getElementById('submissions-bulk-bar');
  const countEl = document.getElementById('submissions-selected-count');
  if (!bar) return;
  const count = selectedSubmissionIds.size;
  if (count > 0) {
    bar.style.display = 'flex';
    if (countEl) countEl.textContent = `${count} selected`;
  } else {
    bar.style.display = 'none';
  }
}

// After a single review, update just that row — no full reload, so scroll position and the
// rest of the selection survive while working down a long queue.
function markSubmissionReviewed(id, status) {
  const filter = document.getElementById('submission-status-filter')?.value || 'pending';
  selectedSubmissionIds.delete(id);
  if (filter && filter !== status) {
    allSubmissions = allSubmissions.filter(s => s.id !== id);
  } else {
    const row = allSubmissions.find(s => s.id === id);
    if (row) row.status = status;
  }
  renderSubmissions(allSubmissions);
  updateSubmissionsBulkBar();
  loadStats(true);
}

async function approveSubmission(id) {
  try {
    await api(`/api/admin/submissions/${id}/approve`, { method: 'POST', body: JSON.stringify({}) });
    toast('Submission approved');
    markSubmissionReviewed(id, 'approved');
  } catch(e) {
    toast(e.message, 'error');
  }
}

// Pre-filled reject reason — keep in sync with DEFAULT_REJECT_NOTE in backend/services/submission_service.py
const DEFAULT_REJECT_NOTE = "Please update the link, it's broken or unreachable.";

// Ask for the note shown to the student (pre-filled). Returns null if the admin cancels.
function promptRejectNote(what) {
  const note = prompt(`Reject ${what}? Note for the student (edit if needed):`, DEFAULT_REJECT_NOTE);
  if (note === null) return null;
  return note.trim() || DEFAULT_REJECT_NOTE;
}

async function rejectSubmission(id) {
  const adminNote = promptRejectNote('this submission');
  if (adminNote === null) return;
  try {
    await api(`/api/admin/submissions/${id}/reject`, { method: 'POST', body: JSON.stringify({ admin_note: adminNote }) });
    toast('Submission rejected');
    markSubmissionReviewed(id, 'rejected');
  } catch(e) {
    toast(e.message, 'error');
  }
}

async function bulkApproveSubmissions() {
  const ids = Array.from(selectedSubmissionIds);
  if (!ids.length) return;
  if (!confirm(`Approve ${ids.length} selected submission${ids.length !== 1 ? 's' : ''}?`)) return;
  try {
    await api('/api/admin/submissions/bulk-approve', {
      method: 'POST',
      body: JSON.stringify({ submission_ids: ids })
    });
    toast(`Approved ${ids.length} submission${ids.length !== 1 ? 's' : ''}`);
    loadSubmissions();
    loadStats(true);
  } catch(e) {
    toast(e.message, 'error');
  }
}

async function bulkRejectSubmissions() {
  const ids = Array.from(selectedSubmissionIds);
  if (!ids.length) return;
  const adminNote = promptRejectNote(`${ids.length} selected submission${ids.length !== 1 ? 's' : ''}`);
  if (adminNote === null) return;
  try {
    await api('/api/admin/submissions/bulk-reject', {
      method: 'POST',
      body: JSON.stringify({ submission_ids: ids, admin_note: adminNote })
    });
    toast(`Rejected ${ids.length} submission${ids.length !== 1 ? 's' : ''}`);
    loadSubmissions();
    loadStats(true);
  } catch(e) {
    toast(e.message, 'error');
  }
}

// ─── URGENT REQUESTS ───
async function loadUrgentRequests() {
  const tbody = document.getElementById('urgent-requests-tbody');
  if (!tbody) return;
  tbody.innerHTML = `<tr><td colspan="7"><div class="loading-overlay"><div class="spinner"></div></div></td></tr>`;
  const status = document.getElementById('urgent-request-status-filter')?.value || 'pending';
  try {
    const qs = status ? `?status=${encodeURIComponent(status)}` : '';
    const data = await api(`/api/admin/urgent-requests${qs}`);
    allUrgentRequests = data.requests || [];
    renderUrgentRequests(allUrgentRequests);
    updateUrgentRequestsBadge(status === 'pending' ? data.count : allUrgentRequests.length);
  } catch(e) {
    tbody.innerHTML = `<tr><td colspan="7"><div class="empty-state"><div class="empty-state-text">${e.message}</div></div></td></tr>`;
  }
}

function updateUrgentRequestsBadge(count) {
  const badge = document.getElementById('urgent-requests-badge');
  if (!badge) return;
  if (count > 0) {
    badge.style.display = 'inline-flex';
    badge.textContent = count;
  } else {
    badge.style.display = 'none';
  }
}

function renderUrgentRequests(requests) {
  const tbody = document.getElementById('urgent-requests-tbody');
  if (!tbody) return;
  if (!requests.length) {
    tbody.innerHTML = `<tr><td colspan="7"><div class="empty-state"><div class="empty-state-icon">⚡</div><div class="empty-state-text">No urgent requests found</div></div></td></tr>`;
    return;
  }
  tbody.innerHTML = requests.map(r => `
    <tr>
      <td>
        <div style="font-weight:500;">${esc(r.first_name)} ${esc(r.last_name)}</div>
        <div style="font-size:0.75rem;color:var(--text-muted);">${esc(r.email)}</div>
      </td>
      <td style="color:var(--text-secondary);font-size:0.82rem;">${esc(r.domain)}</td>
      <td>${esc(r.request_type)}</td>
      <td style="color:var(--text-secondary);font-size:0.82rem;">${esc(r.note || '—')}</td>
      <td style="color:var(--text-muted);font-size:0.8rem;">${fmtDate(r.created_at)}</td>
      <td>${statusBadge(r.status)}</td>
      <td>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          ${r.status === 'pending' ? `
            <button class="btn btn-sm btn-tone-ok" onclick="fulfillUrgentRequest(${r.id})">✅ Fulfill</button>
            <button class="btn btn-sm btn-tone-danger" onclick="rejectUrgentRequest(${r.id})">❌ Reject</button>
          ` : '—'}
        </div>
      </td>
    </tr>`).join('');
}

async function fulfillUrgentRequest(id) {
  if (!confirm('Fulfilling this request unlocks payment for the student even with fewer than 3 approved tasks. Continue?')) return;
  const adminNote = prompt('Optional note for the student:') || '';
  try {
    await api(`/api/admin/urgent-requests/${id}/fulfill`, { method: 'POST', body: JSON.stringify({ admin_note: adminNote }) });
    toast('Request fulfilled — payment unlocked');
    loadUrgentRequests();
    loadStats(true);
  } catch(e) {
    toast(e.message, 'error');
  }
}

async function rejectUrgentRequest(id) {
  if (!confirm('Are you sure you want to reject this urgent request?')) return;
  const adminNote = prompt('Optional note for the student:') || '';
  try {
    await api(`/api/admin/urgent-requests/${id}/reject`, { method: 'POST', body: JSON.stringify({ admin_note: adminNote }) });
    toast('Request rejected');
    loadUrgentRequests();
    loadStats(true);
  } catch(e) {
    toast(e.message, 'error');
  }
}

// ─── STUDENT REQUESTS (one chance each; approving applies the change) ───
const CR_LABELS = {
  start_date: 'Later start date',
  withdraw: 'Withdraw',
  switch_track: 'AWS → DevOps',
};

async function loadChangeRequests() {
  const tbody = document.getElementById('change-requests-tbody');
  if (!tbody) return;
  tbody.innerHTML = `<tr><td colspan="6"><div class="loading-overlay"><div class="spinner"></div></div></td></tr>`;
  const status = document.getElementById('change-request-status-filter')?.value ?? 'pending';
  try {
    const data = await api(`/api/admin/change-requests?status=${encodeURIComponent(status)}`);
    renderChangeRequests(data.requests || []);
    setNavBadge('change-requests-badge', data.pending || 0);
  } catch (e) {
    tbody.innerHTML = `<tr><td colspan="6"><div class="empty-state"><div class="empty-state-text">${esc(e.message)}</div></div></td></tr>`;
  }
}

function renderChangeRequests(rows) {
  const tbody = document.getElementById('change-requests-tbody');
  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="6"><div class="empty-state"><div class="empty-state-icon">✓</div><div class="empty-state-text">All clear. No requests waiting.</div></div></td></tr>`;
    return;
  }
  tbody.innerHTML = rows.map(r => {
    const label = CR_LABELS[r.type] || r.type;
    const detail = r.type === 'start_date' && r.new_start_date
      ? `<div class="cr-sub">${r.start_date ? `${esc(fmtDate(r.start_date))} → ` : ''}${esc(fmtDate(r.new_start_date))}</div>` : '';
    const progress = `<div class="cr-sub">${r.approved_weeks}/4 approved · ${r.submissions} submitted</div>`;
    const decision = r.status === 'pending' ? `
        <div class="cr-decide">
          <input class="form-input cr-note" id="cr-note-${r.id}" maxlength="500" placeholder="Note (optional)" aria-label="Note to the student">
          <div class="cr-actions">
            <button class="btn btn-sm btn-tone-ok" onclick="decideChangeRequest(${r.id}, 'approve')">Approve</button>
            <button class="btn btn-sm btn-tone-danger" onclick="decideChangeRequest(${r.id}, 'reject')">Reject</button>
          </div>
        </div>`
      : `${statusBadge(r.status)}<div class="cr-sub">${esc(fmtDate(r.resolved_at))}</div>${r.admin_note ? `<div class="cr-sub">Note: ${esc(r.admin_note)}</div>` : ''}`;
    return `
      <tr data-cr="${r.id}">
        <td>
          <div style="font-weight:500;">${esc(r.name)}</div>
          <div class="cr-sub">${esc(r.email)}${r.domain ? ` · ${esc(r.domain)}` : ''}</div>
        </td>
        <td><div style="font-weight:500;">${esc(label)}</div>${detail}${progress}</td>
        <td class="cr-reason">${esc(r.reason || '—')}</td>
        <td class="cr-effect">${esc(r.status === 'approved' && r.outcome ? r.outcome : r.effect)}</td>
        <td style="color:var(--text-muted);font-size:0.8rem;white-space:nowrap;">${fmtDate(r.created_at)}</td>
        <td>${decision}</td>
      </tr>`;
  }).join('');
}

async function decideChangeRequest(id, action) {
  const row = document.querySelector(`tr[data-cr="${id}"]`);
  const note = (document.getElementById(`cr-note-${id}`)?.value || '').trim();
  const effect = row?.querySelector('.cr-effect')?.textContent || '';
  const ask = action === 'approve'
    ? `Approve?\n\n${effect}\n\nApplied now. The student is emailed.`
    : "Reject?\n\nNothing changes. The student is emailed and can't send this request again.";
  if (!confirm(ask)) return;
  row?.querySelectorAll('button').forEach(b => { b.disabled = true; });
  try {
    await api(`/api/admin/change-requests/${id}/${action}`, { method: 'POST', body: JSON.stringify({ admin_note: note || null }) });
    toast(action === 'approve' ? 'Approved and applied' : 'Rejected');
    loadChangeRequests();
    loadStats(true);
  } catch (e) {
    toast(e.message, 'error');
    row?.querySelectorAll('button').forEach(b => { b.disabled = false; });
  }
}

// ─── TASK REMINDERS ───
let _cachedInactiveStudents = [];
let _pendingReminderStudentId = null;

async function loadInactiveStudents() {
  const tbody = document.getElementById('reminder-tbody');
  const statsEl = document.getElementById('reminder-stats');
  const sendBtn = document.getElementById('send-reminders-btn');
  if (!tbody) return;

  tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;color:var(--text-secondary);padding:30px;"><div class="spinner" style="margin:0 auto;"></div> Loading inactive students...</td></tr>';
  if (statsEl) statsEl.innerHTML = '';
  if (sendBtn) sendBtn.disabled = true;

  try {
    const data = await api('/api/admin/reminders/preview');
    _cachedInactiveStudents = data.students || [];
    const count = _cachedInactiveStudents.length;

    // Stats card
    if (statsEl) {
      statsEl.innerHTML = `<div style="padding:10px 16px;border-radius:8px;background:var(--warn-wash);border:1px solid var(--warn-line);font-size:0.8rem;min-width:140px;">
        <div style="color:var(--text-secondary);font-size:0.72rem;text-transform:uppercase;letter-spacing:.04em;margin-bottom:4px;">Inactive Students</div>
        <div style="color:var(--warn);font-weight:700;font-size:1.1rem;">${count}</div>
      </div>`;
    }

    if (count === 0) {
      tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;color:var(--text-secondary);padding:30px;">✨ All students are on track — no reminders needed right now.</td></tr>';
      return;
    }

    tbody.innerHTML = _cachedInactiveStudents.map(s => {
      const lastAct = s.last_activity ? new Date(s.last_activity).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '—';
      return `<tr>
        <td style="font-weight:600;">${esc(s.first_name)} ${esc(s.last_name)}</td>
        <td style="font-size:0.82rem;color:var(--text-secondary);">${esc(s.email)}</td>
        <td>${esc(s.domain || '—')}</td>
        <td><span style="background:var(--warn-wash);color:var(--warn);padding:3px 10px;border-radius:6px;font-size:0.78rem;font-weight:700;">Week ${s.week_due}</span></td>
        <td style="color:var(--danger);font-weight:600;">${s.days_inactive} days</td>
        <td>${s.completed_tasks}/4</td>
        <td style="font-size:0.82rem;color:var(--text-secondary);">${lastAct}</td>
        <td><button class="btn" style="padding:4px 8px;font-size:0.75rem;background:var(--warn-wash);color:var(--warn);border:1px solid var(--warn-line);" onclick="confirmSendReminders(${s.student_id})">Send</button></td>
      </tr>`;
    }).join('');

    if (sendBtn) sendBtn.disabled = false;
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--danger);padding:30px;">Failed to load: ${err.message}</td></tr>`;
  }
}

function confirmSendReminders(studentId = null) {
  _pendingReminderStudentId = studentId;
  const count = _cachedInactiveStudents.length;
  if (count === 0 && !studentId) {
    toast('No inactive students to remind.', 'error');
    return;
  }
  const textEl = document.getElementById('reminder-confirm-text');
  if (textEl) {
    if (studentId) {
       textEl.innerHTML = `You are about to send a task reminder email to this specific student.<br><br>Are you sure you want to proceed?`;
    } else {
       textEl.innerHTML = `You are about to send <strong>${count}</strong> task reminder email${count > 1 ? 's' : ''} to inactive students.<br><br>Students who received a reminder in the last 7 days are already excluded.<br><br>Are you sure you want to proceed?`;
    }
  }
  openModal('reminder-confirm-modal');
}

async function sendRemindersNow() {
  closeModal('reminder-confirm-modal');
  const resultEl = document.getElementById('reminder-send-result');
  const sendBtn = document.getElementById('send-reminders-btn');
  if (sendBtn) sendBtn.disabled = true;
  if (resultEl) resultEl.textContent = '⏳ Sending reminders in background...';

  const payload = _pendingReminderStudentId ? { student_ids: [_pendingReminderStudentId] } : {};
  _pendingReminderStudentId = null;

  try {
    const data = await api('/api/admin/reminders/send', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    toast(`${data.count} reminder(s) dispatched in background.`, 'success');
    if (resultEl) resultEl.textContent = `✅ ${data.count} reminder(s) dispatched at ${new Date().toLocaleTimeString('en-IN')}.`;
    // Refresh the list after a brief delay (emails take ~1s each)
    setTimeout(() => loadInactiveStudents(), 3000);
  } catch (err) {
    toast(`Failed: ${err.message}`, 'error');
    if (resultEl) resultEl.textContent = `❌ Failed: ${err.message}`;
    if (sendBtn) sendBtn.disabled = false;
  }
}

// ─── ANALYTICS ───
// Chart.js instances, kept keyed by canvas id so a refresh destroys the old
// chart before drawing a new one instead of leaking canvases/listeners.
const _analyticsCharts = {};

const CHART_JS_SRC = 'https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js';
const CHART_JS_SRI = 'sha384-e6nUZLBkQ86NJ6TVVKAeSaK8jWa3NhkYWZFomE39AvDbQWeie9PlQqM3pmYW5d1g';
let _chartJsPromise = null;
// Chart.js is ~200 KB and only the Analytics page needs it — load it on first visit.
function ensureChartJs() {
  if (typeof Chart !== 'undefined') return Promise.resolve();
  if (!_chartJsPromise) {
    _chartJsPromise = new Promise((resolve, reject) => {
      const el = document.createElement('script');
      el.src = CHART_JS_SRC;
      el.integrity = CHART_JS_SRI;
      el.crossOrigin = 'anonymous';
      el.onload = resolve;
      el.onerror = () => { _chartJsPromise = null; reject(new Error('Could not load the chart library')); };
      document.head.appendChild(el);
    });
  }
  return _chartJsPromise;
}

function _drawChart(canvasId, config) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || typeof Chart === 'undefined') return;
  if (_analyticsCharts[canvasId]) _analyticsCharts[canvasId].destroy();
  _analyticsCharts[canvasId] = new Chart(canvas.getContext('2d'), config);
}

const chartBase = () => ({
  responsive: true,
  maintainAspectRatio: false,
  plugins: { legend: { labels: { color: cssColor('--text-2'), boxWidth: 12, font: { size: 11 } } } },
  scales: {
    x: { ticks: { color: cssColor('--text-3'), font: { size: 10 } }, grid: { color: cssColor('--line') } },
    y: { ticks: { color: cssColor('--text-3'), font: { size: 10 }, precision: 0 }, grid: { color: cssColor('--line') }, beginAtZero: true },
  },
});

const fmtINR = n => `₹${Number(n || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;

function _monthLabel(ym) {
  const [y, m] = String(ym).split('-');
  return new Date(Number(y), Number(m) - 1, 1).toLocaleDateString('en-IN', { month: 'short', year: '2-digit' });
}

// The Analytics page itself lives in admin-analytics.js (loaded after this file).
// Shared helpers it uses (ensureChartJs, _drawChart, chartBase, fmtINR, analyticsCard) stay here.
function analyticsCard(icon, value, label, sub) {
  return `
    <div class="stat-card">
      <div class="stat-card-top">
        <div class="stat-card-label">${label}</div>
        <div class="stat-card-icon">${icon}</div>
      </div>
      <div class="stat-card-value">${typeof value === 'number' ? value.toLocaleString('en-IN') : value}</div>
      ${sub ? `<div class="stat-card-sub">${sub}</div>` : ''}
    </div>`;
}

// ─── PHONE CARDS FOR EVERY OTHER TABLE ───
// On narrow screens admin.css turns each table row into a card. Each cell needs its column name
// next to the value, so copy the header text into data-label. One observer covers every
// table any module renders (email, requests, reminders, analytics, recovery).
function labelTables(root) {
  (root || document).querySelectorAll('.table-wrap table').forEach(table => {
    const heads = [...table.querySelectorAll('thead th')].map(th => th.textContent.trim());
    if (!heads.length) return;
    table.querySelectorAll('tbody tr').forEach(tr => {
      let col = 0;
      [...tr.children].forEach(td => {
        if (!td.hasAttribute('data-label')) td.setAttribute('data-label', heads[col] || '');
        col += Number(td.getAttribute('colspan')) || 1;
      });
    });
  });
}
(function watchTables() {
  const app = document.getElementById('app');
  if (!app || !window.MutationObserver) return;
  let queued = false;
  new MutationObserver(() => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; labelTables(app); });
  }).observe(app, { childList: true, subtree: true });
})();

// ─── INIT ───
const savedKey = sessionStorage.getItem('skillme_admin_key');
if (savedKey) {
  const input = document.getElementById('admin-key-input') || document.getElementById('api-key-input');
  if (input) input.value = savedKey;
  adminKey = savedKey;
  showApp();
}
