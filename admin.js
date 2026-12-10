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
  if (page === 'email') { loadEmailQuota(); loadFailedEmails(); loadEmailLogs(); loadEmailAggStats(); } // once each, all in admin-email.js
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
// A student's status: 'rejected' on an application reads "not accepted" (a rejected submission keeps "rejected").
const STUDENT_STATUS_LABEL = { rejected: 'not accepted' };
function studentStatusBadge(status) {
  return `<span class="badge badge-${esc(status)}">${esc(STUDENT_STATUS_LABEL[status] || status)}</span>`;
}
// Why applications were grouped as one person (services/multiple_tries_service.py REASONS).
const MULTI_REASON = { phone: '📞 Same phone', linkedin: '🔗 Same LinkedIn', name_college: '🪪 Same name + college', name: '🪪 Same name' };
const multiReasonTags = reasons => (reasons || []).map(r => `<span class="sc-tag is-multi">${esc(MULTI_REASON[r] || r)}</span>`).join('');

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
  if (['applied', 'shortlisted', 'dropped', 'rejected'].includes(s.status) && !s.has_paid) {
    b.push(`<button class="pill-btn is-ok" onclick="event.stopPropagation();enrollStudent(${Number(s.id)}, ${name}, this)">${s.status === 'dropped' ? '↺ Re-enroll' : '🎉 Enroll'}</button>`);
  }
  if (['applied', 'shortlisted'].includes(s.status)) {
    b.push(`<button class="pill-btn is-danger" onclick="event.stopPropagation();notAcceptStudent(${Number(s.id)}, ${name}, ${jsArg(s.email)}, this)">✋ Not accept</button>`);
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
    s.matched_on ? multiReasonTags(s.matched_on)
      : s.multiple_tries ? `<span class="sc-tag is-multi" title="Also applied under another email">🔁 Multiple tries</span>` : '',
  ].join('');
  const contact = s.matched_on ? [
    s.phone ? `<div class="sc-email${s.matched_on.includes('phone') ? ' is-match' : ''}">📞 ${esc(s.phone)}</div>` : '',
    s.linkedin_url ? `<div class="sc-email${s.matched_on.includes('linkedin') ? ' is-match' : ''}" title="${esc(s.linkedin_url)}">🔗 ${esc(s.linkedin_url)}</div>` : '',
  ].join('') : '';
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
        ${alumni ? '<span class="badge badge-completed">alumni</span>' : studentStatusBadge(s.status)}
      </div>
      <div class="sc-email" title="${esc(s.email)}">✉️ ${esc(s.email)}</div>
      ${contact}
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

// Top row of a person card: pastel avatar, name (opens the profile when we know the student), a sub line, and
// something on the right (badge / chip). Used by every list in the console.
function personTop(name, studentId, sub, right = '') {
  const id = Number(studentId) || 0;
  const nameHtml = id
    ? `<button type="button" class="sc-name" onclick="event.stopPropagation();openStudent(${id})">${esc(name || '—')}</button>`
    : `<span class="sc-name">${esc(name || '—')}</span>`;
  return `<div class="sc-top">${avatarHTML(name)}<div class="sc-id">${nameHtml}<div class="sc-sub">${sub || ''}</div></div>${right}</div>`;
}
const cardOpen = id => (Number(id) ? ` onclick="openStudent(${Number(id)})"` : ' style="cursor:default"');

function emptyCards(icon, text) {
  return `<div class="sc-empty"><div class="sc-empty-icon">${icon}</div><div>${text}</div></div>`;
}
// Decided requests come back as the newest 200 only (the open queue is always complete).
// When the list was cut, say so above the cards instead of silently showing part of it.
function showHistoryCap(grid, shown, total) {
  if (!grid || !shown || !(Number(total) > shown)) return;
  grid.insertAdjacentHTML('afterbegin',
    `<div class="sc-capnote">Showing ${shown.toLocaleString('en-IN')} of ${Number(total).toLocaleString('en-IN')}: every open request, and only the newest decided ones.</div>`);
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
  refreshCounts();
}

// After an action (approve, reject, enrol, resolve…) only the numbers need refreshing. On the
// Overview page that is the full /stats; anywhere else just the sidebar badges, from the cheap
// /badges endpoint. Every admin write empties the server's read cache, so calling /stats here
// cost a full recompute (~12,700 Turso rows) per click. Several actions in a row (bulk reviews)
// share one request.
let _countsTimer = null;
function refreshCounts() {
  clearTimeout(_countsTimer);
  _countsTimer = setTimeout(async () => {
    if (currentPage === 'overview') return loadStats(true);
    try {
      const b = await api('/api/admin/badges');
      setNavBadge('pending-badge', b.pending_applications);
      setNavBadge('submissions-badge', b.pending_submissions);
      updateUrgentRequestsBadge(b.pending_urgent_requests || 0);
      setNavBadge('change-requests-badge', b.pending_change_requests || 0);
    } catch (e) { /* badges are a nicety; the page itself already shows the change */ }
  }, 600);
}

// ─── PAGINATION ───
// `jump` adds a "Go to page" box. It loads only the page asked for, nothing in between.
function renderPager(elId, state, loaderName, { jump = false } = {}) {
  const el = document.getElementById(elId);
  if (!el) return;
  if (!state.total) { el.innerHTML = ''; return; }
  const pageSize = state.limit || STUDENTS_PAGE_SIZE;
  const from = (state.page - 1) * pageSize + 1;
  const to = Math.min(state.total, state.page * pageSize);
  const jumpForm = jump && state.totalPages > 1 ? `
      <form class="pager-jump" onsubmit="event.preventDefault(); ${loaderName}(parseInt(this.elements.p.value, 10))">
        <label for="${elId}-jump">Page</label>
        <input id="${elId}-jump" name="p" type="number" inputmode="numeric" min="1" max="${state.totalPages}"
          value="${state.page}" aria-label="Page number, 1 to ${state.totalPages}" required>
        <button type="submit" class="btn btn-ghost btn-sm">Go</button>
      </form>` : '';
  el.innerHTML = `
    <span>Showing ${from}–${to} of ${state.total} · Page ${state.page} of ${state.totalPages}</span>
    <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
      ${jumpForm}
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
// `pageOnly`: only the page number changed (Prev, Next, Jump). The total we already have is sent
// back, so the server skips its COUNT over every matching student; anything else (filters,
// refresh, after an action) recounts. `after` / `before`: the card Next / Prev starts from, so the
// server reads just the next page from there instead of stepping over every row before it.
async function loadStudents(silent = false, { pageOnly = false, after = null, before = null } = {}) {
  const tbody = document.getElementById('students-grid');
  if (!tbody) return;
  if (multiTriesState.on) return loadMultipleTries(silent);
  syncStatusChips();
  loadMultipleTriesCount();
  if (!silent) tbody.innerHTML = LOADING_CARDS;
  const sizeSel = document.getElementById('students-page-size');
  if (sizeSel) sizeSel.value = String(studentsState.limit);
  const reqId = ++_studentsReq;
  const params = new URLSearchParams({ page: studentsState.page, limit: studentsState.limit, paid: 'false' });
  if (studentsState.status) params.set('status', studentsState.status);
  if (studentsState.q) params.set('q', studentsState.q);
  if (studentsState.country) params.set('country', studentsState.country);
  const knownTotal = pageOnly && studentsState.total > 0;
  if (knownTotal) params.set('known_total', studentsState.total);
  if (knownTotal && after) { params.set('after_created_at', after.created_at); params.set('after_id', after.id); }
  else if (knownTotal && before) { params.set('before_created_at', before.created_at); params.set('before_id', before.id); }
  try {
    const data = await api(`/api/admin/students?${params}`);
    if (reqId !== _studentsReq || multiTriesState.on) return; // superseded, or the view switched to Multiple tries
    // Empty page: rows were deleted (or the total we sent is out of date). Recount, then
    // step back to the real last page instead of showing an empty page.
    if (!data.students.length && studentsState.page > 1) {
      if (knownTotal) return loadStudents(silent);
      if (data.total) {
        studentsState.total = data.total;
        studentsState.totalPages = data.total_pages || 1;
        studentsState.page = studentsState.totalPages;
        return loadStudents(silent);
      }
    }
    studentsState.total = data.total || 0;
    studentsState.totalPages = data.total_pages || 1;
    allStudents = data.students || [];
    renderStudents(allStudents);
    renderPager('students-pagination', studentsState, 'goToStudentsPage', { jump: true });
  } catch(e) {
    if (reqId !== _studentsReq || multiTriesState.on) return;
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
  if (!Number.isFinite(page)) return;
  const target = Math.max(1, Math.min(Math.trunc(page), studentsState.totalPages || 1));
  if (target === studentsState.page) { renderPager('students-pagination', studentsState, 'goToStudentsPage', { jump: true }); return; }
  // Next / Prev start from the card at that edge of this page (it needs a created_at; every
  // student has one). Page 1 is always read from the top, which is just as cheap.
  const edge = target === studentsState.page + 1 ? allStudents[allStudents.length - 1]
    : target === studentsState.page - 1 && target > 1 ? allStudents[0] : null;
  const anchor = edge && edge.created_at && edge.id ? edge : null;
  const forward = target > studentsState.page;
  studentsState.page = target;
  loadStudents(false, { pageOnly: true, after: forward ? anchor : null, before: forward ? null : anchor });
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

function refreshStudentsList() {
  // In Multiple tries, Refresh also rescans the students table, to pick up edited phones/LinkedIn/names.
  if (multiTriesState.on) return loadMultipleTries(false, true);
  loadStudents();
}

function showStudentsWithStatus(status) {
  setMultipleTriesMode(false);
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
  setMultipleTriesMode(false);
  filterStudents();
}
function syncStatusChips() {
  const cur = document.getElementById('status-filter')?.value || '';
  document.querySelectorAll('#student-status-chips .chip').forEach(c => {
    const on = c.dataset.view === 'multiple' ? multiTriesState.on : !multiTriesState.on && (c.dataset.status || '') === cur;
    c.classList.toggle('is-on', on);
    c.setAttribute('aria-pressed', on ? 'true' : 'false');
  });
}

// ─── STUDENTS: MULTIPLE TRIES ───
// One person applying again under another email: groups that share a phone, LinkedIn or full name.
// The server matches from an in-memory index, so a page here reads only the students shown.
const multiTriesState = { on: false, page: 1, total: 0, totalPages: 1, limit: 10 };
let _multiReq = 0;

function setMultipleTriesMode(on) {
  multiTriesState.on = on;
  // Search, country, page size and bulk selection belong to the normal list.
  ['student-search', 'country-filter', 'students-page-size'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.style.display = on ? 'none' : '';
  });
  const selectAll = document.getElementById('students-select-all')?.closest('label');
  if (selectAll) selectAll.style.display = on ? 'none' : '';
}

function showMultipleTries() {
  clearStudentSelection();
  setMultipleTriesMode(true);
  multiTriesState.page = 1;
  loadStudents();
}

function setMultipleTriesCount(n) {
  const el = document.getElementById('multi-tries-count');
  if (!el) return;
  el.textContent = n ? String(n) : '';
  el.hidden = !n;
}

let _multiCountAt = 0;
async function loadMultipleTriesCount() {
  if (Date.now() - _multiCountAt < 60000) return; // the server only looks for new applicants once a minute
  _multiCountAt = Date.now();
  try {
    const data = await api('/api/admin/multiple-tries/summary');
    setMultipleTriesCount(data.groups || 0);
  } catch (e) { /* the chip just shows no number */ }
}

async function loadMultipleTries(silent = false, fresh = false) {
  const grid = document.getElementById('students-grid');
  syncStatusChips();
  if (!silent) grid.innerHTML = LOADING_CARDS;
  const reqId = ++_multiReq;
  const params = new URLSearchParams({ page: multiTriesState.page, limit: multiTriesState.limit });
  if (fresh) params.set('fresh', 'true');
  try {
    const data = await api(`/api/admin/multiple-tries?${params}`);
    if (reqId !== _multiReq || !multiTriesState.on) return;
    multiTriesState.total = data.total || 0;
    multiTriesState.totalPages = data.total_pages || 1;
    multiTriesState.page = data.page || 1;
    setMultipleTriesCount(multiTriesState.total);
    allStudents = (data.groups || []).flatMap(g => g.members);
    const count = document.getElementById('students-count');
    if (count) count.textContent = multiTriesState.total
      ? `${multiTriesState.total} ${multiTriesState.total === 1 ? 'person' : 'people'} · ${data.people} accounts · 2+ tasks sent · newest first` : '';
    grid.innerHTML = (data.groups || []).length
      ? data.groups.map(g => mtPersonCard(g)).join('')
      : emptyCards('✨', 'No one has sent more than one task from different emails.');
    renderPager('students-pagination', multiTriesState, 'goToMultipleTriesPage', { jump: true });
  } catch (e) {
    if (reqId !== _multiReq || !multiTriesState.on) return;
    if (!silent) grid.innerHTML = emptyCards('⚠️', esc(e.message));
  }
}

// Only a shared name (no phone, LinkedIn or college): common names collide, so say so.
const isWeakMatch = reasons => (reasons || []).length > 0 && reasons.every(r => r === 'name');
const WEAK_NOTE = '<span class="mt-weak">Name only: could be two different people. Check before acting.</span>';

// ─── MULTIPLE TRIES: one card per person (Students and Submissions) ───
// Only people with 2+ emails who sent 2+ tasks across them (the server filters). Each account gets
// a letter (A, B, …) so every submission row says which account sent it.
const mtName = m => `${m.first_name || ''} ${m.last_name || ''}`.trim();
const mtLetter = i => String.fromCharCode(65 + (i % 26));

function mtTaskSplit(t) {
  t = t || {};
  return [['approved', 'is-ok'], ['pending', 'is-warn'], ['rejected', 'is-danger']]
    .filter(([k]) => Number(t[k]) > 0)
    .map(([k, cls]) => `<span class="mt-n ${cls}" title="${Number(t[k])} ${k}">${Number(t[k])} ${k}</span>`).join('');
}

function mtPersonCard(g, subs = null) {
  const members = g.members || [];
  const letter = new Map(members.map((m, i) => [m.id, mtLetter(i)]));
  const emails = new Set(members.map(m => String(m.email || '').toLowerCase())).size;
  const names = [...new Set(members.map(mtName).filter(Boolean))];
  const title = names[0] || members[0]?.email || 'Unknown';
  const weak = isWeakMatch(g.reasons);
  const tasks = g.tasks || {};
  return `
  <section class="mt-card${weak ? ' is-weak' : ''}">
    <header class="mt-head">
      ${avatarHTML(title)}
      <div class="mt-who">
        <h3 class="mt-title">${esc(title)}${names.length > 1 ? `<span class="mt-aka">also as ${esc(names.slice(1).join(', '))}</span>` : ''}</h3>
        <div class="mt-reasons">${multiReasonTags(g.reasons)}${weak ? WEAK_NOTE : ''}</div>
      </div>
      <div class="mt-stats">
        <div class="mt-stat"><b>${emails}</b><span>emails</span></div>
        <div class="mt-stat"><b>${Number(tasks.submitted) || 0}</b><span>tasks sent</span></div>
      </div>
    </header>
    <div class="mt-table">
      <div class="mt-row is-head" aria-hidden="true"><span>Account</span><span>Track</span><span>Status</span><span>Applied</span><span>Tasks</span></div>
      ${members.map(m => `
      <button type="button" class="mt-row" onclick="openStudent(${Number(m.id)})" title="Open ${esc(mtName(m) || m.email || '')}'s profile">
        <span class="mt-acct">
          <span class="mt-letter">${letter.get(m.id)}</span>
          <span class="mt-acct-txt"><b>${esc(m.email || '—')}</b>${names.length > 1 ? `<small>${esc(mtName(m))}</small>` : ''}</span>
        </span>
        <span class="mt-cell" data-label="Track"><span class="sc-tag is-track">${esc(m.domain || '—')}</span></span>
        <span class="mt-cell" data-label="Status">${studentStatusBadge(m.status)}</span>
        <span class="mt-cell mt-muted" data-label="Applied" title="${esc(fmtDateTime(m.created_at))}">${esc(fmtDate(m.created_at))}</span>
        <span class="mt-cell mt-tasks" data-label="Tasks"><b>${Number(m.tasks?.submitted) || 0}</b>${mtTaskSplit(m.tasks)}</span>
      </button>`).join('')}
    </div>
    ${subs ? `
    <div class="mt-subs">
      <div class="mt-subs-head">Submissions <span>${subs.length}</span></div>
      ${subs.map(sub => mtSubRow(sub, letter)).join('')}
    </div>` : ''}
  </section>`;
}

function mtSubRow(s, letter) {
  const pending = s.status === 'pending';
  const url = safeUrl(s.linkedin_url);
  const sel = selectedSubmissionIds.has(s.id);
  return `
      <div class="mt-sub${sel ? ' is-selected' : ''}">
        ${pending ? `<label class="sc-check" title="Select"><input type="checkbox" class="submission-row-check" data-id="${Number(s.id)}" aria-label="Select week ${Number(s.week)} from ${esc(s.email || '')}" ${sel ? 'checked' : ''} onchange="toggleSubmissionSelected(${Number(s.id)}, this.checked)" /></label>` : '<span class="sc-check" aria-hidden="true"></span>'}
        <span class="mt-week">Week ${Number(s.week) || '—'}</span>
        <span class="mt-sub-from"><span class="mt-letter is-sm">${letter.get(s.student_id) || '?'}</span><span class="mt-sub-email" title="${esc(s.email || '')}">${esc(s.email || '—')}</span></span>
        <span class="mt-sub-status">${statusBadge(s.status)}${Number(s.attempts) > 1 ? `<span class="mt-n" title="Resubmitted after a rejection">Attempt ${Number(s.attempts)}</span>` : ''}</span>
        <span class="mt-muted mt-sub-when" title="${esc(fmtDateTime(s.submitted_at))}">${esc(timeAgo(s.submitted_at))}</span>
        <span class="mt-sub-actions">
          ${url ? `<a class="pill-btn is-xs is-info" href="${url}" target="_blank" rel="noopener noreferrer">View post ↗</a>` : ''}
          ${pending ? `
          <button class="pill-btn is-xs is-ok" onclick="approveSubmission(${Number(s.id)})">✓ Approve</button>
          <button class="pill-btn is-xs is-danger" onclick="rejectSubmission(${Number(s.id)})">✕ Reject</button>` : ''}
        </span>
      </div>`;
}

function goToMultipleTriesPage(page) {
  if (!Number.isFinite(page)) return;
  const target = Math.max(1, Math.min(Math.trunc(page), multiTriesState.totalPages || 1));
  if (target === multiTriesState.page) { renderPager('students-pagination', multiTriesState, 'goToMultipleTriesPage', { jump: true }); return; }
  multiTriesState.page = target;
  loadMultipleTries();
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
const STUDENT_STATUS_ORDER = ['applied', 'shortlisted', 'enrolled', 'completed', 'dropped', 'rejected'];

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
  if (countEl) {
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
          .map(st => `${summary.byStatus[st].toLocaleString()} ${STUDENT_STATUS_LABEL[st] || st}`).join(' · ')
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

async function bulkStudentAction(target) {
  if (bulkJobRunning()) { openModal('bulk-review-modal'); return; }
  const L = BULK_STUDENT_LABELS[target];
  const summary = studentSelectionSummary();
  if (!L || !summary) return;
  const sources = BULK_STUDENT_SOURCES[target];
  const count = summary.eligible[target] || 0;
  if (!count) return;
  const skip = summary.total - count;
  const who = brPlural(count, 'student');
  const verb = target === 'enrolled' && sourcesOnly(summary, ['dropped']) ? 'Re-enroll' : L.verb;

  // Freeze what is being acted on now; the selection is cleared once the job starts.
  const allMatching = studentsAllMatching;
  const filter = {
    status: studentsState.status || null,
    q: studentsState.q || null,
    country: studentsState.country || null,
    paid: false, // the Students page never shows alumni
  };
  // Send only the students this action applies to — no wasted rows, no "skipped" noise.
  const ids = allMatching ? null
    : [...selectedStudents].filter(([, st]) => sources.includes(st)).map(([id]) => id);

  const lines = [];
  const from = sources.filter(st => summary.byStatus[st])
    .map(st => `${summary.byStatus[st].toLocaleString()} ${STUDENT_STATUS_LABEL[st] || st}`).join(', ');
  if (from) lines.push(`From: ${from}.`);
  if (skip) lines.push(`${skip.toLocaleString()} other selected student${skip !== 1 ? 's are' : ' is'} not eligible and will be left as ${skip !== 1 ? 'they are' : 'is'}.`);
  let warn = null;
  if (L.email) {
    let line = `Each one gets ${L.email} (${brPlural(count, 'email')}). Emails can't be unsent.`;
    const credits = await emailCreditsLeft();
    if (credits !== null) {
      line += ` Brevo credits left today: ${credits.toLocaleString()}.`;
      if (count > credits) {
        warn = `⚠️ That is more than today's credits. The status changes will still go through, and the emails past the limit wait in the outbox and go out by themselves after the quota resets (about 05:40 IST).`;
      }
    }
    lines.push(line);
  } else {
    lines.push('Their progress, payments and certificates are kept. You can re-enroll them later.');
  }

  openBulkJob({
    title: `${verb} ${who}?`,
    lines,
    warn,
    note: null,
    confirmLabel: `${verb} ${count.toLocaleString()}`,
    tone: target === 'dropped' ? 'danger' : target === 'enrolled' ? 'ok' : 'accent',
    runningTitle: `${L.ing} ${who}`,
    start: () => api('/api/admin/students/bulk-jobs', {
      method: 'POST',
      body: JSON.stringify(allMatching ? { status: target, filter } : { status: target, student_ids: ids }),
    }),
    onStarted: clearStudentSelection,
    onFinished: refreshStudentViews, // also refreshes the nav counts
    unit: 'student',
    past: L.done.toLowerCase(),
    emailNote: L.email ? OUTBOX_NOTE : null,
    alreadyText: (n) => `${brPlural(n, 'student')} skipped: their status changed meanwhile, so ${n !== 1 ? 'they were' : 'it was'} left as ${n !== 1 ? 'they were' : 'it was'}.`,
    errorLabel: 'Student',
  });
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
  const tbody = document.getElementById('nc-grid');
  if (!tbody) return;
  tbody.innerHTML = LOADING_CARDS;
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
    tbody.innerHTML = emptyCards('⚠️', esc(e.message));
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
  const grid = document.getElementById('nc-grid');
  if (!grid) return;
  if (!changes.length) {
    grid.innerHTML = emptyCards('🪪', nameChangeState.q ? 'No name changes match your search' : 'No student has changed their name yet');
    return;
  }
  grid.innerHTML = changes.map(c => {
    const current = c.current_name || c.new_name || '';
    const last = Number(c.change_number) >= Number(limit);
    return `
    <article class="sc-card"${cardOpen(c.student_id)}>
      ${personTop(current, c.student_id, `${esc(c.email)}${c.domain ? ` · ${esc(c.domain)}` : ''}`,
        `<span class="nc-attempt${last ? ' is-last' : ''}">${Number(c.change_number)} of ${Number(limit)}</span>`)}
      <div class="nc-diff sc-diff">
        <span class="nc-old" title="Before">${esc(c.old_name || '—')}</span>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="14" height="14" role="img" aria-label="changed to"><path d="M5 12h14M13 6l6 6-6 6"/></svg>
        <span class="nc-new" title="After">${esc(c.new_name)}</span>
      </div>
      <div class="sc-foot"><span class="sc-when" title="${esc(fmtDateTime(c.changed_at))}">Changed ${esc(timeAgo(c.changed_at))}</span>
        ${c.paid ? '<span class="badge badge-approved">Paid · name locked</span>' : '<span class="badge nc-badge-open">Not paid yet</span>'}</div>
    </article>`;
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

async function notAcceptStudent(studentId, name, email, btn) {
  if (!confirm(`Mark ${name}'s application as NOT ACCEPTED?\n\nAn email telling them their application wasn't accepted goes to ${email}. It can't be unsent.\n\nYou can still enroll them later if you change your mind.`)) return;
  const restore = setBusy(btn, 'Saving...');
  try {
    const data = await api(`/api/admin/students/${studentId}/status`, {
      method: 'PATCH',
      body: JSON.stringify({ status: 'rejected' })
    });
    toast(data && data.already ? `${name} was already marked not accepted. No second email was sent.` : `${name}: not accepted. Email is on its way.`);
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
// The status badge and From address are filled by loadEmailQuota (admin-email.js).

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

// ─── SUBMISSIONS (LinkedIn URL Review Queue) ───
let allSubmissions = [];
let selectedSubmissionIds = new Set();
let allUrgentRequests = [];

// Submissions page view: 'all' (the review queue) or 'multiple' (grouped by person, see Multiple tries).
let submissionsView = 'all';
// Reviewed tabs (approved / rejected / all) show only the newest 200; total is how many exist.
let submissionsMeta = { total: 0, newestFirst: false };
let multiSubGroups = [];

function setSubmissionsView(view) {
  submissionsView = view === 'multiple' ? 'multiple' : 'all';
  document.querySelectorAll('#submission-view-chips .chip').forEach(c => {
    const on = c.dataset.view === submissionsView;
    c.classList.toggle('is-on', on);
    c.setAttribute('aria-pressed', on ? 'true' : 'false');
  });
  loadSubmissions();
}

async function loadSubmissions() {
  const grid = document.getElementById('submissions-grid');
  if (!grid) return;
  grid.innerHTML = LOADING_CARDS;
  selectedSubmissionIds.clear();
  updateSubmissionsBulkBar();
  const status = document.getElementById('submission-status-filter')?.value || '';
  try {
    const qs = status ? `?status=${encodeURIComponent(status)}` : '';
    if (submissionsView === 'multiple') {
      const data = await api(`/api/admin/multiple-tries/submissions${qs}`);
      multiSubGroups = data.groups || [];
      allSubmissions = multiSubGroups.flatMap(g => g.submissions);
    } else {
      const data = await api(`/api/admin/submissions${qs}`);
      allSubmissions = data.submissions || [];
      submissionsMeta = { total: data.total ?? allSubmissions.length, newestFirst: !!data.newest_first };
    }
    renderSubmissions(allSubmissions);
  } catch(e) {
    grid.innerHTML = emptyCards('⚠️', esc(e.message));
  }
}

function renderSubmissions(submissions) {
  const grid = document.getElementById('submissions-grid');
  if (!grid) return;
  if (submissionsView === 'multiple') return renderMultiSubmissions(submissions);
  const count = document.getElementById('submissions-count');
  if (count) {
    const n = submissions.length, total = submissionsMeta.total || n;
    count.textContent = !n ? ''
      : submissionsMeta.newestFirst
        ? (total > n ? `Newest ${n} of ${total.toLocaleString()} · newest first` : `${n} submission${n === 1 ? '' : 's'} · newest first`)
        : `${n} submission${n === 1 ? '' : 's'} · oldest first`;
  }
  if (!submissions.length) {
    grid.innerHTML = emptyCards('🌿', 'Nothing here. All caught up!');
    return;
  }
  grid.innerHTML = submissions.map(submissionCard).join('');
}

// Grouped by person: their accounts, why they were matched, then every task they sent.
function renderMultiSubmissions(submissions) {
  const grid = document.getElementById('submissions-grid');
  const keep = new Set(submissions.map(s => s.id));
  const groups = multiSubGroups
    .map(g => ({ ...g, submissions: g.submissions.filter(s => keep.has(s.id)) }))
    .filter(g => g.submissions.length);
  const count = document.getElementById('submissions-count');
  if (count) count.textContent = submissions.length
    ? `${submissions.length} submission${submissions.length === 1 ? '' : 's'} · ${groups.length} ${groups.length === 1 ? 'person' : 'people'} with 2+ emails and 2+ tasks` : '';
  if (!groups.length) {
    grid.innerHTML = emptyCards('✨', 'No one has sent more than one task from different emails.');
    return;
  }
  grid.innerHTML = groups.map(g => mtPersonCard(g, g.submissions)).join('');
}

function submissionCard(s) {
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
        ${s.multiple_tries && submissionsView !== 'multiple' ? `<span class="sc-tag is-multi" title="This person also applied under another email">👥 Multiple tries</span>` : ''}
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
}

function toggleSubmissionSelected(id, checked) {
  if (checked) selectedSubmissionIds.add(id);
  else selectedSubmissionIds.delete(id);
  document.querySelector(`.submission-row-check[data-id="${id}"]`)?.closest('.sc-card, .mt-sub')?.classList.toggle('is-selected', checked);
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
    cb.closest('.sc-card, .mt-sub')?.classList.toggle('is-selected', cb.checked);
  });
  updateSubmissionsBulkBar();
}

function clearSubmissionSelection() {
  selectedSubmissionIds.clear();
  document.querySelectorAll('.submission-row-check').forEach(cb => { cb.checked = false; cb.closest('.sc-card, .mt-sub')?.classList.remove('is-selected'); });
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
  const filter = document.getElementById('submission-status-filter')?.value || '';
  selectedSubmissionIds.delete(id);
  if (filter && filter !== status) {
    allSubmissions = allSubmissions.filter(s => s.id !== id);
  } else {
    const row = allSubmissions.find(s => s.id === id);
    if (row) row.status = status;
  }
  renderSubmissions(allSubmissions);
  updateSubmissionsBulkBar();
  refreshCounts();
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

// ─── BULK JOB MODAL ───
// Bulk approve/reject (Submissions) and bulk shortlist/enroll/drop (Students) run as a job on the
// server; this modal confirms, then only watches it. Closing the modal, the tab or the browser
// doesn't stop the job: every item is still processed and its email stored in the server's
// outbox, which sends it within about a minute. One job at a time.
let _bulkJob = null; // { cfg, status: confirm|starting|running|done, jobId, timer, misses, last }

function bulkJobRunning() {
  return !!_bulkJob && (_bulkJob.status === 'starting' || _bulkJob.status === 'running');
}

function brPlural(n, word) { return `${Number(n || 0).toLocaleString()} ${word}${n !== 1 ? 's' : ''}`; }

function setBrFoot(buttons) {
  const foot = document.getElementById('br-foot');
  foot.innerHTML = '';
  buttons.forEach(({ label, cls, onClick, disabled }) => {
    const b = document.createElement('button');
    b.className = `btn ${cls || 'btn-ghost'}`;
    b.textContent = label;
    b.disabled = !!disabled;
    if (onClick) b.addEventListener('click', onClick);
    foot.appendChild(b);
  });
}

function brConfirmButtons(cfg) {
  setBrFoot([
    { label: 'Cancel', onClick: closeBulkReviewModal },
    { label: cfg.confirmLabel, cls: `btn-tone-${cfg.tone}`, onClick: startBulkJob },
  ]);
}

// cfg: {
//   title, lines: [text], warn: text|null, note: {label, value}|null,
//   confirmLabel, tone: 'ok'|'danger'|'accent', runningTitle,
//   start(note) -> Promise<job>, onStarted(), onFinished(),
//   unit: 'submission'|'student', past: 'approved'|..., emailNote: text|null,
//   alreadyText(n) -> text, errorLabel: 'Submission'|'Student'
// }
function openBulkJob(cfg) {
  if (bulkJobRunning()) { // show the one already running instead of starting a second
    openModal('bulk-review-modal');
    return;
  }
  _bulkJob = { cfg, status: 'confirm', jobId: null, timer: null, misses: 0, last: null };
  document.getElementById('br-title').textContent = cfg.title;
  const text = document.getElementById('br-confirm-text');
  text.innerHTML = '';
  cfg.lines.filter(Boolean).forEach(line => {
    const p = document.createElement('p');
    p.textContent = line;
    text.appendChild(p);
  });
  const warn = document.getElementById('br-warn');
  warn.style.display = cfg.warn ? '' : 'none';
  warn.textContent = cfg.warn || '';
  document.getElementById('br-note-wrap').style.display = cfg.note ? '' : 'none';
  if (cfg.note) {
    document.getElementById('br-note-label').textContent = cfg.note.label;
    document.getElementById('br-note').value = cfg.note.value;
  }
  document.getElementById('br-confirm').style.display = '';
  document.getElementById('br-progress').style.display = 'none';
  brConfirmButtons(cfg);
  openModal('bulk-review-modal');
  if (cfg.note) setTimeout(() => document.getElementById('br-note')?.focus(), 50);
}

function closeBulkReviewModal() {
  closeModal('bulk-review-modal');
  if (_bulkJob?.status === 'running') {
    toast('Still running on the server. You can close this tab too; every email will still go out.');
  }
}

async function startBulkJob() {
  const bj = _bulkJob;
  if (!bj || bj.status !== 'confirm') return;
  const { cfg } = bj;
  const note = cfg.note ? (document.getElementById('br-note').value.trim() || cfg.note.value) : null;
  bj.status = 'starting';
  setBrFoot([{ label: 'Starting…', disabled: true }]);
  try {
    const job = await cfg.start(note);
    bj.jobId = job.id;
    bj.status = 'running';
    cfg.onStarted?.();
    document.getElementById('br-title').textContent = cfg.runningTitle;
    document.getElementById('br-confirm').style.display = 'none';
    document.getElementById('br-progress').style.display = '';
    document.getElementById('br-safe').style.display = '';
    document.getElementById('br-result').style.display = 'none';
    document.getElementById('br-bar').classList.toggle('is-reject', cfg.tone === 'danger');
    setBrFoot([{ label: 'Close (keeps running)', onClick: closeBulkReviewModal }]);
    renderBulkJobProgress(job);
    pollBulkJob();
  } catch (e) {
    bj.status = 'confirm';
    toast(e.message, 'error');
    brConfirmButtons(cfg);
  }
}

function renderBulkJobProgress(job) {
  const total = Math.max(job.total || 0, job.done || 0);
  const pct = total ? Math.min(100, Math.floor((job.done / total) * 100)) : (job.status === 'done' ? 100 : 0);
  document.getElementById('br-pct').textContent = `${pct}%`;
  document.getElementById('br-count').textContent = `${job.done.toLocaleString()} of ${total.toLocaleString()} done`;
  document.getElementById('br-fill').style.width = `${pct}%`;
  document.getElementById('br-bar').setAttribute('aria-valuenow', String(pct));
}

async function pollBulkJob() {
  const bj = _bulkJob;
  if (!bj?.jobId || bj.status !== 'running') return;
  let job;
  try {
    job = await api(`/api/admin/bulk-jobs/${encodeURIComponent(bj.jobId)}`);
    bj.misses = 0;
  } catch (e) {
    // A network blip: keep trying. The server forgot the job (it restarted): say so.
    bj.misses += 1;
    if (/no longer known/i.test(e.message) || bj.misses >= 20) return finishBulkJob(null);
    bj.timer = setTimeout(pollBulkJob, 1500);
    return;
  }
  bj.last = job;
  renderBulkJobProgress(job);
  if (job.status === 'done') finishBulkJob(job);
  else bj.timer = setTimeout(pollBulkJob, 700);
}

function finishBulkJob(job) {
  const bj = _bulkJob;
  if (!bj) return;
  bj.status = 'done';
  clearTimeout(bj.timer);
  const { cfg } = bj;
  const modalOpen = document.getElementById('bulk-review-modal').classList.contains('open');
  const result = document.getElementById('br-result');
  document.getElementById('br-safe').style.display = 'none';
  result.style.display = '';

  if (!job) {
    const done = bj.last?.done || 0;
    document.getElementById('br-title').textContent = 'Lost track of this batch';
    result.innerHTML = `<div class="br-err">The server restarted while this batch was running.</div>
      <div>${esc(done.toLocaleString())} were done before that, and their emails are saved and will still go out.
      Anything it didn't reach is unchanged: select it and run it again.</div>`;
    if (!modalOpen) toast('A bulk action was interrupted by a server restart. Anything not reached is unchanged.', 'error');
  } else {
    const errs = job.errors || [];
    document.getElementById('br-title').textContent = errs.length ? 'Finished, with some errors' : 'All done';
    let html = `<div><b>${esc(brPlural(job.changed, cfg.unit))} ${esc(cfg.past)}.</b> `
      + (job.changed && cfg.emailNote ? esc(cfg.emailNote) : '') + `</div>`;
    if (job.already) html += `<div>${esc(cfg.alreadyText(job.already))}</div>`;
    if (errs.length) {
      html += `<div class="br-err">${esc(brPlural(errs.length, cfg.unit))} could not be ${esc(cfg.past)}:</div><ul>`
        + errs.slice(0, 20).map(x => `<li>${x.id != null ? `${esc(cfg.errorLabel)} #${esc(x.id)}: ` : ''}${esc(x.error || 'error')}</li>`).join('')
        + (errs.length > 20 ? `<li>…and ${esc(errs.length - 20)} more</li>` : '') + `</ul>`;
    }
    result.innerHTML = html;
    if (!modalOpen) {
      toast(`Bulk action finished: ${brPlural(job.changed, cfg.unit)} ${cfg.past}`
        + (errs.length ? `, ${errs.length} failed` : ''), errs.length ? 'error' : 'success');
    }
  }
  setBrFoot([{ label: 'Done', cls: 'btn-primary', onClick: () => closeModal('bulk-review-modal') }]);
  cfg.onFinished?.();
}

const OUTBOX_NOTE = 'Their emails are saved on the server and go out within about a minute (Email → Failed emails shows any that bounce).';

// ─── BULK REVIEW (Submissions) ───
const BR_WORDS = {
  approve: { verb: 'Approve', ing: 'Approving', past: 'approved', email: 'a "task approved" email' },
  reject: { verb: 'Reject', ing: 'Rejecting', past: 'rejected', email: 'an email asking them to fix it and resubmit, with your note' },
};

function bulkApproveSubmissions() { openBulkReview('approve'); }
function bulkRejectSubmissions() { openBulkReview('reject'); }

function openBulkReview(action) {
  const ids = Array.from(selectedSubmissionIds);
  if (!ids.length && !bulkJobRunning()) return;
  const W = BR_WORDS[action];
  openBulkJob({
    title: `${W.verb} ${brPlural(ids.length, 'submission')}?`,
    lines: [`Each student gets ${W.email}. Emails can't be unsent.`],
    warn: null,
    note: action === 'reject'
      ? { label: 'Note for the students (shown in their email and dashboard)', value: DEFAULT_REJECT_NOTE }
      : null,
    confirmLabel: `${W.verb} ${ids.length.toLocaleString()}`,
    tone: action === 'approve' ? 'ok' : 'danger',
    runningTitle: `${W.ing} ${brPlural(ids.length, 'submission')}`,
    start: (note) => api('/api/admin/submissions/bulk-jobs', {
      method: 'POST',
      body: JSON.stringify({ action, submission_ids: ids, admin_note: note }),
    }),
    onStarted: clearSubmissionSelection,
    onFinished: () => { loadSubmissions(); refreshCounts(); },
    unit: 'submission',
    past: W.past,
    emailNote: OUTBOX_NOTE,
    alreadyText: (n) => `${brPlural(n, 'submission')} ${n !== 1 ? 'were' : 'was'} already ${W.past}: left as ${n !== 1 ? 'they were' : 'it was'}, no second email.`,
    errorLabel: 'Submission',
  });
}

// ─── URGENT REQUESTS ───
async function loadUrgentRequests() {
  const grid = document.getElementById('urgent-requests-grid');
  if (!grid) return;
  grid.innerHTML = LOADING_CARDS;
  // `??`, not `||`: "All" is the empty value, and `|| 'pending'` turned it back into Pending.
  const status = document.getElementById('urgent-request-status-filter')?.value ?? 'pending';
  try {
    const qs = status ? `?status=${encodeURIComponent(status)}` : '';
    const data = await api(`/api/admin/urgent-requests${qs}`);
    allUrgentRequests = data.requests || [];
    renderUrgentRequests(allUrgentRequests);
    showHistoryCap(grid, allUrgentRequests.length, data.total);
    // Only the pending view knows the pending count; other views leave the badge to /badges.
    if (status === 'pending') updateUrgentRequestsBadge(data.count);
  } catch(e) {
    grid.innerHTML = emptyCards('⚠️', esc(e.message));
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

const URGENT_TYPE = { certificate: '🏅 Certificate', lor: '✉️ Recommendation letter', portfolio: '🗂️ Portfolio', all: '⚡ Everything' };

function renderUrgentRequests(requests) {
  const grid = document.getElementById('urgent-requests-grid');
  if (!grid) return;
  if (!requests.length) { grid.innerHTML = emptyCards('⚡', 'No urgent requests here'); return; }
  grid.innerHTML = requests.map(r => {
    const full = `${r.first_name || ''} ${r.last_name || ''}`.trim();
    const pending = r.status === 'pending';
    return `
    <article class="sc-card${pending ? ' is-late' : ''}"${cardOpen(r.student_id)}>
      ${personTop(full, r.student_id, esc(r.email), statusBadge(r.status))}
      <div class="sc-tags"><span class="sc-tag is-track">${esc(r.domain || '—')}</span><span class="sc-tag">${esc(URGENT_TYPE[r.request_type] || r.request_type)}</span></div>
      ${r.note ? `<div class="sc-quote">“${esc(r.note)}”</div>` : ''}
      ${r.admin_note ? `<div class="sc-note">Your note: ${esc(r.admin_note)}</div>` : ''}
      <div class="sc-foot"><span class="sc-when" title="${esc(fmtDateTime(r.created_at))}">Asked ${esc(timeAgo(r.created_at))}</span>
        <div class="sc-actions">${pending ? `
          <button class="pill-btn is-ok" onclick="event.stopPropagation();fulfillUrgentRequest(${Number(r.id)})">✓ Fulfill</button>
          <button class="pill-btn is-danger" onclick="event.stopPropagation();rejectUrgentRequest(${Number(r.id)})">✕ Reject</button>` : ''}</div></div>
    </article>`;
  }).join('');
}

async function fulfillUrgentRequest(id) {
  if (!confirm('Fulfilling this request unlocks payment for the student even with fewer than 3 approved tasks. Continue?')) return;
  const adminNote = prompt('Optional note for the student:') || '';
  try {
    await api(`/api/admin/urgent-requests/${id}/fulfill`, { method: 'POST', body: JSON.stringify({ admin_note: adminNote }) });
    toast('Request fulfilled — payment unlocked');
    loadUrgentRequests();
    refreshCounts();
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
    refreshCounts();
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
  const grid = document.getElementById('change-requests-grid');
  if (!grid) return;
  grid.innerHTML = LOADING_CARDS;
  const status = document.getElementById('change-request-status-filter')?.value ?? 'pending';
  try {
    const data = await api(`/api/admin/change-requests?status=${encodeURIComponent(status)}`);
    renderChangeRequests(data.requests || []);
    showHistoryCap(grid, (data.requests || []).length, data.total);
    setNavBadge('change-requests-badge', data.pending || 0);
  } catch (e) {
    grid.innerHTML = emptyCards('⚠️', esc(e.message));
  }
}

function renderChangeRequests(rows) {
  const grid = document.getElementById('change-requests-grid');
  if (!rows.length) { grid.innerHTML = emptyCards('🌿', 'All clear. No requests waiting.'); return; }
  grid.innerHTML = rows.map(r => {
    const label = CR_LABELS[r.type] || r.type;
    const pending = r.status === 'pending';
    const dates = r.type === 'start_date' && r.new_start_date
      ? `<span class="sc-tag">📅 ${r.start_date ? `${esc(fmtDate(r.start_date))} → ` : ''}${esc(fmtDate(r.new_start_date))}</span>` : '';
    const decision = pending ? `
        <div class="cr-decide" onclick="event.stopPropagation()">
          <input class="form-input cr-note" id="cr-note-${Number(r.id)}" maxlength="500" placeholder="Note to the student (optional)" aria-label="Note to the student">
          <div class="cr-actions">
            <button class="pill-btn is-ok" onclick="decideChangeRequest(${Number(r.id)}, 'approve')">✓ Approve</button>
            <button class="pill-btn is-danger" onclick="decideChangeRequest(${Number(r.id)}, 'reject')">✕ Reject</button>
          </div>
        </div>`
      : `${r.admin_note ? `<div class="sc-note">Your note: ${esc(r.admin_note)}</div>` : ''}`;
    return `
    <article class="sc-card${pending ? ' is-late' : ''}" data-cr="${Number(r.id)}"${cardOpen(r.student_id)}>
      ${personTop(r.name, r.student_id, `${esc(r.email)}${r.domain ? ` · ${esc(r.domain)}` : ''}`, statusBadge(r.status))}
      <div class="sc-tags"><span class="sc-tag is-track">${esc(label)}</span>${dates}<span class="sc-tag">${Number(r.approved_weeks) || 0}/4 approved · ${Number(r.submissions) || 0} sent</span></div>
      ${r.reason ? `<div class="sc-quote">“${esc(r.reason)}”</div>` : ''}
      <div class="sc-effect"><b>${pending ? 'If approved' : r.status === 'approved' ? 'What changed' : 'Outcome'}</b><span class="cr-effect">${esc(r.status === 'approved' && r.outcome ? r.outcome : r.effect)}</span></div>
      ${decision}
      <div class="sc-foot"><span class="sc-when" title="${esc(fmtDateTime(r.created_at))}">Sent ${esc(timeAgo(r.created_at))}${r.resolved_at ? ` · decided ${esc(fmtDate(r.resolved_at))}` : ''}</span></div>
    </article>`;
  }).join('');
}

async function decideChangeRequest(id, action) {
  const row = document.querySelector(`[data-cr="${id}"]`);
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
    refreshCounts();
  } catch (e) {
    toast(e.message, 'error');
    row?.querySelectorAll('button').forEach(b => { b.disabled = false; });
  }
}

// ─── TASK REMINDERS ───
let _cachedInactiveStudents = [];
let _pendingReminderStudentId = null;

async function loadInactiveStudents() {
  const tbody = document.getElementById('reminder-grid');
  const statsEl = document.getElementById('reminder-stats');
  const sendBtn = document.getElementById('send-reminders-btn');
  if (!tbody) return;

  tbody.innerHTML = LOADING_CARDS;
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
      tbody.innerHTML = emptyCards('✨', 'Everyone is on track. No reminders needed right now.');
      return;
    }

    tbody.innerHTML = _cachedInactiveStudents.map(s => {
      const full = `${s.first_name || ''} ${s.last_name || ''}`.trim();
      const days = Number(s.days_inactive) || 0;
      return `
      <article class="sc-card${days >= 7 ? ' is-late' : ''}"${cardOpen(s.student_id)}>
        ${personTop(full, s.student_id, esc(s.email), `<span class="sc-week">Week ${Number(s.week_due) || '—'}</span>`)}
        <div class="sc-tags"><span class="sc-tag is-track">${esc(s.domain || '—')}</span><span class="sc-tag">✅ ${Number(s.completed_tasks) || 0}/4 done</span></div>
        <div class="sc-foot"><span class="sc-when is-late">Quiet for ${days} day${days === 1 ? '' : 's'}${s.last_activity ? ` · last seen ${esc(fmtDate(s.last_activity))}` : ''}</span>
          <div class="sc-actions"><button class="pill-btn is-accent" onclick="event.stopPropagation();confirmSendReminders(${Number(s.student_id)})">🔔 Remind</button></div></div>
      </article>`;
    }).join('');

    if (sendBtn) sendBtn.disabled = false;
  } catch (err) {
    tbody.innerHTML = emptyCards('⚠️', `Failed to load: ${esc(err.message)}`);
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
