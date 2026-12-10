// ============================================================
// SkillMe Student Dashboard - Premium Edition
// Lenis Smooth Scroll + Aurora UI + Glassmorphism
// ============================================================

// API base URL — reads from config.js (auto-detects local vs production)
const API = window.SKILLME_API || '${API}';
// Certificate payment is asked for at the end — 3 of 4 approved tasks (see backend PAYMENT_UNLOCK_TASKS)
const PAYMENT_UNLOCK_PCT = 75;
// The certificate price is only ever shown here, to students who have reached PAYMENT_UNLOCK_PCT.
// ── Certificate price ───────────────────────────────────────────────────────
// The server decides the one price each student pays from their country (India ₹129, abroad
// US$4, lower-income countries US$2; see backend/services/pricing.py). Students only ever see
// their own price. When the country is unknown the server sends both India / abroad options and
// the browser's timezone picks; create-order uses the same hint, so shown and charged match.
const DEFAULT_CERT_PRICE = { currency: 'INR', amount: 12900, label: '₹129' };

function tzPayRegion() {
  try {
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || '';
    // UTC/Etc zones usually mean an unset clock, not a location.
    if (tz && !/^(UTC|Etc\/)/.test(tz)) return /^Asia\/(Kolkata|Calcutta)$/.test(tz) ? 'in' : 'intl';
  } catch (e) { /* no Intl */ }
  return 'in';
}

function certPrice() {
  const s = window._dashStudent || {};
  if (s.cert_price) return s.cert_price;
  if (s.cert_price_options) return s.cert_price_options[tzPayRegion()] || s.cert_price_options.in;
  return DEFAULT_CERT_PRICE;
}
const certPriceLabel = () => certPrice().label;

// 'in' = Indian rupees (UPI, netbanking, wallets, cards). 'intl' = US dollars, cards only:
// UPI, netbanking and Indian wallets need an Indian bank account and can never succeed abroad.
function getPayRegion() {
  return certPrice().currency === 'INR' ? 'in' : 'intl';
}

// Small payment-network badges (simplified brand marks).
const PAY_LOGOS = {
  upi: `<svg viewBox="0 0 40 24" role="img" aria-label="UPI"><text x="4" y="16.5" font-family="Arial, Helvetica, sans-serif" font-size="11" font-weight="800" font-style="italic" fill="#5f6368">UPI</text><path d="M29 6l5 6-5 6z" fill="#f47920"/><path d="M33 6l5 6-5 6z" fill="#0f9d58"/></svg>`,
  rupay: `<svg viewBox="0 0 40 24" role="img" aria-label="RuPay"><text x="3" y="16" font-family="Arial, Helvetica, sans-serif" font-size="9.5" font-weight="800" font-style="italic" fill="#1b3a7a">RuPay</text><path d="M32 7l4 5-4 5z" fill="#f47920"/><path d="M34.5 7l4 5-4 5z" fill="#0f9d58"/></svg>`,
  visa: `<svg viewBox="0 0 40 24" role="img" aria-label="Visa"><text x="20" y="16.5" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-size="12" font-weight="900" font-style="italic" letter-spacing="0.5" fill="#1a1f71">VISA</text></svg>`,
  mastercard: `<svg viewBox="0 0 40 24" role="img" aria-label="Mastercard"><circle cx="16" cy="12" r="7" fill="#eb001b"/><circle cx="24" cy="12" r="7" fill="#f79e1b"/><path d="M20 6.26a7 7 0 0 1 0 11.48 7 7 0 0 1 0-11.48z" fill="#ff5f00"/></svg>`,
};
const payLogos = keys => keys.map(k => `<span class="pay-logo">${PAY_LOGOS[k]}</span>`).join('');

// Accepted payment methods for this student's price. Informational only, nothing to pick.
// The logos are decorative (aria-hidden): the caption next to them says the same in words.
function payTipHtml() {
  return getPayRegion() === 'intl' ? `
      <p class="pay-methods-tip">
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>
        <span>Use a regular debit or credit card. Prepaid and virtual cards are sometimes declined.</span>
      </p>` : '';
}

function payMethodsHtml(withTip = true) {
  const intl = getPayRegion() === 'intl';
  return `
    <div class="pay-methods">
      <div class="pay-methods-row">
        <span class="pay-methods-logos" aria-hidden="true">${payLogos(intl ? ['visa', 'mastercard'] : ['upi', 'rupay', 'visa', 'mastercard'])}</span>
        <span class="pay-methods-caption">${intl ? 'Visa &amp; Mastercard debit or credit cards' : 'UPI, cards &amp; netbanking'}</span>
      </div>
      ${withTip ? payTipHtml() : ''}
    </div>`;
}

// Caption under the big price in the payment modal.
function certPriceSub() {
  return getPayRegion() === 'intl'
    ? 'One-time, in US dollars · includes verification &amp; lifetime hosting'
    : 'One-time · covers verification &amp; lifetime hosting';
}

// Line icons for the credentials and payment screens. One stroke style everywhere, instead of
// emoji, which render differently on every OS and clash with the rest of the dashboard.
const svgIcon = (size, paths, sw = 1.8) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${sw}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}</svg>`;
const CRED_ICON_PATHS = {
  award: '<circle cx="12" cy="8" r="6"/><path d="M15.48 12.89 17 22l-5-3-5 3 1.52-9.11"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/>',
  globe: '<circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>',
  trophy: '<path d="M6 9H4.5a2.5 2.5 0 0 1 0-5H6"/><path d="M18 9h1.5a2.5 2.5 0 0 0 0-5H18"/><path d="M4 22h16"/><path d="M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22"/><path d="M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22"/><path d="M18 2H6v7a6 6 0 0 0 12 0V2Z"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  check: '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>',
  clock: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
  x: '<circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
};
const credIcon = (name, size = 20) => svgIcon(size, CRED_ICON_PATHS[name]);

// Why the certificate fee gates the stipend. Shown as its own line (never buried in a paragraph)
// wherever a student decides whether to pay or enter.
const FAIR_NOTE_TEXT = 'The nominal fee keeps out fake accounts and duplicate entries. One seat per verified intern.';
function fairNoteHtml(text = FAIR_NOTE_TEXT, lead = 'Only genuine interns compete.') {
  return `<p class="fair-note">${credIcon('shield', 18)}<span><strong>${lead}</strong> ${text}</span></p>`;
}

// Credential funnel: where students stop between "unlocked" and "paid" / "seat taken".
// Each step is sent once per page load and stored once per enrollment by the backend
// (see `python cli.py credential-funnel`). Best-effort and silent; preview mode never reports.
const credFunnelSent = new Set();
function trackCred(step) {
  const s = window._dashStudent, d = window._dashData;
  if (credFunnelSent.has(step) || !s || !s.id || new URLSearchParams(window.location.search).get('preview')) return;
  credFunnelSent.add(step);
  try {
    fetch(`${API}/api/students/funnel`, {
      method: 'POST',
      keepalive: true,
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify({ step, student_id: s.id, batch_id: (d && d._batch_id) || null }),
    }).catch(() => {});
  } catch (e) { /* tracking must never break the page */ }
}

function syncPayRegionUI() {
  const secure = getPayRegion() === 'intl' ? 'International Visa / Mastercard' : 'UPI / Card / NetBanking';
  document.querySelectorAll('[data-pay-secure]').forEach(el => {
    el.innerHTML = `${credIcon('lock', 12)}<span>Secured by Razorpay · ${secure} · Every certificate is independently verifiable</span>`;
  });
}
const FRONTEND = window.SKILLME_FRONTEND || '${FRONTEND}';

// Task guides are markdown from the curriculum; render them sanitized, or as plain text
// if the CDN libraries didn't load.
function renderMarkdown(md) {
  const src = md || '';
  if (window.marked && window.DOMPurify) return DOMPurify.sanitize(marked.parse(src));
  const div = document.createElement('div');
  div.textContent = src;
  return div.innerHTML.split(/\n{2,}/).map(p => `<p>${p.replace(/\n/g, '<br>')}</p>`).join('');
}

// Short, non-blocking notice (replaces alert()). tone: 'ok' | 'error'
let dashToastTimer = null;
function dashToast(msg, tone) {
  const el = document.getElementById('dash-toast');
  if (!el) return;
  el.textContent = msg;
  el.dataset.tone = tone || 'ok';
  requestAnimationFrame(() => el.classList.add('is-visible'));
  clearTimeout(dashToastTimer);
  dashToastTimer = setTimeout(() => el.classList.remove('is-visible'), tone === 'error' ? 6000 : 3000);
}

// Dialogs: focus moves into the dialog on open and returns to the trigger on close.
let modalReturnFocus = null;
function modalOpened(modal) {
  modalReturnFocus = document.activeElement;
  const first = modal.querySelector('h2[tabindex="-1"]')
    || modal.querySelector('.payment-modal-close, .milestone-modal-close') || modal.querySelector('button, [href], input');
  if (first) first.focus({ preventScroll: true });
}
function modalClosed() {
  if (modalReturnFocus && document.contains(modalReturnFocus)) modalReturnFocus.focus({ preventScroll: true });
  modalReturnFocus = null;
}

// ─────────────────────────────────────────────────────────────
// Name on your credentials (Credentials tab)
// The backend (PUT /api/students/name) owns the rules: 2 changes per person, locked once a
// certificate is paid for or issued. The checks here only give instant feedback.
// ─────────────────────────────────────────────────────────────
const NAME_MAX = 50;
const NAME_ALLOWED = /^[\p{L}\p{M} .'’-]+$/u;
const SUPPORT_EMAIL = 'admin@skill-me-intern.in';
const nameEdit = { first: '', last: '', busy: false };

// The student's name appears in the header, sidebar, offer/HOD links and the name card.
// Rendered from one place so a name change updates all of them at once.
function applyStudentName(student) {
  const name = String(student.name || '').trim();
  const firstName = name.split(' ')[0];
  const dashNameEl = document.getElementById('dash-name');
  if (dashNameEl) dashNameEl.textContent = `Welcome back, ${firstName}`;
  const sidebarNameEl = document.getElementById('dash-sidebar-name');
  if (sidebarNameEl) sidebarNameEl.textContent = name;
  const mobileHeaderNameEl = document.getElementById('mobile-header-name');
  if (mobileHeaderNameEl) mobileHeaderNameEl.textContent = name;
  const avatarEl = document.getElementById('dash-avatar');
  if (avatarEl) {
    const initials = name.split(/\s+/).filter(Boolean).slice(0, 2).map(w => w[0]).join('').toUpperCase();
    avatarEl.textContent = initials || '·';
  }

  const hodUrl = `/offer?view=hod&student_id=${student.id || ''}&ref=${encodeURIComponent(student.offer_ref || '')}&name=${encodeURIComponent(name)}&domain=${encodeURIComponent(student.domain || '')}&college=${encodeURIComponent(student.college || '')}`;
  const hodQuickLink = document.getElementById('dash-quick-hod');
  if (hodQuickLink) hodQuickLink.href = hodUrl;
  const hodBannerBtn = document.getElementById('dash-banner-hod-btn');
  if (hodBannerBtn) hodBannerBtn.href = hodUrl;

  renderNameCard(student);
}

function nameStatusOf(student) {
  // Older backends don't send the status yet: show the card as editable.
  return Object.assign({ limit: 2, used: 0, remaining: 2, can_edit: true, locked_reason: null }, student.name_change || {});
}

function cleanNamePart(v) { return String(v || '').replace(/\s+/g, ' ').trim(); }

function nameError(value, label) {
  if (!value) return `Please enter your ${label}.`;
  if (value.length > NAME_MAX) return `Your ${label} can be at most ${NAME_MAX} characters.`;
  if (!NAME_ALLOWED.test(value)) return `Your ${label} can only contain letters, spaces, hyphens, apostrophes and full stops.`;
  if (!/\p{L}/u.test(value)) return `Your ${label} must contain at least one letter.`;
  return '';
}

// "saksham verma" / "SAKSHAM VERMA" → "Saksham Verma". Only suggested when the whole
// name is one case, so deliberate styles ("de la Cruz", "McDonald") are left alone.
function titleCaseName(v) {
  return v.toLowerCase().replace(/(^|[\s'’-])(\p{L})/gu, (_, sep, ch) => sep + ch.toUpperCase());
}
function needsCasingFix(full) {
  const letters = full.replace(/[^\p{L}]/gu, '');
  if (letters.length < 2 || letters.toLowerCase() === letters.toUpperCase()) return false;
  return letters === letters.toLowerCase() || letters === letters.toUpperCase();
}

function nameCardShow(step) {
  ['view', 'form', 'confirm'].forEach(s => {
    const el = document.getElementById(`name-card-${s}`);
    if (el) el.hidden = s !== step;
  });
  const card = document.getElementById('name-card');
  if (card) card.dataset.step = step;
}

function renderNameCard(student) {
  const card = document.getElementById('name-card');
  if (!card || !student) return;
  const st = nameStatusOf(student);
  card.hidden = false;
  // Switching to another application (track) closes any half-finished edit.
  if (card.dataset.sid !== String(student.id)) { card.dataset.sid = String(student.id); nameCardShow('view'); }
  card.dataset.state = st.can_edit ? 'editable' : 'locked';

  const current = document.getElementById('name-card-current');
  if (current) current.textContent = String(student.name || '').trim() || '—';

  // Remaining changes as dots: filled = still available.
  const dots = document.getElementById('name-card-dots');
  if (dots) {
    dots.innerHTML = '';
    for (let i = 0; i < st.limit; i++) {
      const dot = document.createElement('i');
      if (i < st.remaining && st.locked_reason !== 'certificate_issued') dot.className = 'is-on';
      dots.appendChild(dot);
    }
  }
  const quotaText = document.getElementById('name-card-quota-text');
  const quota = document.getElementById('name-card-quota');
  const editBtn = document.getElementById('name-card-edit-btn');
  const lock = document.getElementById('name-card-lock');
  const lockText = document.getElementById('name-card-lock-text');
  const support = document.getElementById('name-card-support');

  if (quotaText) {
    quotaText.textContent = st.locked_reason === 'certificate_issued'
      ? 'Locked'
      : `${st.remaining} of ${st.limit} ${st.limit === 1 ? 'change' : 'changes'} left`;
  }
  if (quota) quota.dataset.tone = st.can_edit ? (st.remaining === 1 ? 'warn' : 'ok') : 'muted';
  if (editBtn) editBtn.hidden = !st.can_edit;
  if (lock) lock.hidden = st.can_edit;
  if (lockText) {
    lockText.textContent = st.locked_reason === 'certificate_issued'
      ? 'Your certificate has been issued with this name, so it can no longer be changed. Spotted a mistake?'
      : `You've used both name changes, so this name is now final. Still not right?`;
  }
  if (support) {
    const body = `Student ID: ${student.id || ''}\nName on record: ${student.name || ''}\nCorrect name: `;
    support.href = `mailto:${SUPPORT_EMAIL}?subject=${encodeURIComponent('Name correction request')}&body=${encodeURIComponent(body)}`;
  }
  if (!st.can_edit && card.dataset.step !== 'view') nameCardShow('view');
}

function nameImpactText(st) {
  const left = st.remaining - 1;
  if (left <= 0) {
    return { tone: 'warn', html: '<strong>This is your last change.</strong> After this your name is final and can only be corrected by support.' };
  }
  return { tone: 'info', html: `This uses 1 of your ${st.limit} changes. You'll have ${left} left, until you claim your certificate.` };
}

window.nameCardEdit = function () {
  const student = window._dashStudent;
  if (!student || !nameStatusOf(student).can_edit) return;
  const parts = String(student.name || '').trim().split(/\s+/);
  nameEdit.first = cleanNamePart(student.first_name != null ? student.first_name : parts[0]);
  nameEdit.last = cleanNamePart(student.last_name != null ? student.last_name : parts.slice(1).join(' '));
  const first = document.getElementById('name-input-first');
  const last = document.getElementById('name-input-last');
  first.value = nameEdit.first;
  last.value = nameEdit.last;
  const impact = document.getElementById('name-impact');
  const msg = nameImpactText(nameStatusOf(student));
  impact.innerHTML = msg.html;
  impact.dataset.tone = msg.tone;
  nameCardShow('form');
  nameCardInput();
  first.focus();
  first.select();
};

window.nameCardInput = function () {
  const first = cleanNamePart(document.getElementById('name-input-first').value);
  const last = cleanNamePart(document.getElementById('name-input-last').value);
  const full = cleanNamePart(`${first} ${last}`);
  const preview = document.getElementById('name-preview-value');
  preview.textContent = full || 'Your name';
  preview.classList.toggle('is-empty', !full);

  const suggest = document.getElementById('name-suggest');
  const showSuggest = !!(first && last) && needsCasingFix(full);
  suggest.hidden = !showSuggest;
  if (showSuggest) suggest.textContent = `Fix capitalisation → ${titleCaseName(full)}`;

  document.getElementById('name-card-error').textContent = '';
  document.querySelectorAll('#name-card-form input').forEach(i => i.removeAttribute('aria-invalid'));
  const unchanged = first === nameEdit.first && last === nameEdit.last;
  document.getElementById('name-review-btn').disabled = unchanged || !first || !last;
};

window.nameCardApplySuggestion = function () {
  ['name-input-first', 'name-input-last'].forEach(id => {
    const el = document.getElementById(id);
    el.value = titleCaseName(cleanNamePart(el.value));
  });
  nameCardInput();
  document.getElementById('name-review-btn').focus();
};

window.nameCardCancel = function () {
  nameCardShow('view');
  const btn = document.getElementById('name-card-edit-btn');
  if (btn) btn.focus();
};

window.nameCardReview = function (e) {
  if (e) e.preventDefault();
  const firstEl = document.getElementById('name-input-first');
  const lastEl = document.getElementById('name-input-last');
  const first = cleanNamePart(firstEl.value);
  const last = cleanNamePart(lastEl.value);
  const errFirst = nameError(first, 'first name');
  const errLast = nameError(last, 'last name');
  const errEl = document.getElementById('name-card-error');
  if (errFirst || errLast) {
    errEl.textContent = errFirst || errLast;
    const bad = errFirst ? firstEl : lastEl;
    bad.setAttribute('aria-invalid', 'true');
    bad.focus();
    return;
  }
  if (first === nameEdit.first && last === nameEdit.last) {
    errEl.textContent = 'This is already the name on your documents.';
    return;
  }
  firstEl.value = first;
  lastEl.value = last;
  const student = window._dashStudent || {};
  document.getElementById('name-diff-old').textContent = String(student.name || '').trim() || '—';
  document.getElementById('name-diff-new').textContent = `${first} ${last}`;
  const impact = document.getElementById('name-confirm-impact');
  const msg = nameImpactText(nameStatusOf(student));
  impact.innerHTML = msg.html;
  impact.dataset.tone = msg.tone;
  document.getElementById('name-confirm-error').textContent = '';
  nameCardShow('confirm');
  document.getElementById('name-confirm-btn').focus();
};

window.nameCardBack = function () {
  if (nameEdit.busy) return;
  nameCardShow('form');
  nameCardInput();
  document.getElementById('name-input-first').focus();
};

function nameCardSaved(student, data) {
  student.first_name = data.first_name;
  student.last_name = data.last_name;
  student.name = data.name;
  if (data.name_change) student.name_change = data.name_change;
  try { localStorage.setItem('student_name', data.name); } catch (e) { /* storage off */ }
  nameCardShow('view');
  applyStudentName(student);
  const plate = document.getElementById('name-plate');
  if (plate) {
    plate.classList.remove('is-updated');
    void plate.offsetWidth;  // restart the highlight
    plate.classList.add('is-updated');
  }
  const btn = document.getElementById('name-card-edit-btn');
  (btn && !btn.hidden ? btn : document.getElementById('name-card-title')).focus({ preventScroll: true });
  dashToast('Name updated. Your offer letter, certificate and emails now use it.', 'ok');
}

window.nameCardConfirm = async function () {
  const student = window._dashStudent;
  if (!student || nameEdit.busy) return;
  const first = cleanNamePart(document.getElementById('name-input-first').value);
  const last = cleanNamePart(document.getElementById('name-input-last').value);
  const confirmBtn = document.getElementById('name-confirm-btn');
  const backBtn = document.getElementById('name-back-btn');
  const errEl = document.getElementById('name-confirm-error');

  // Developer preview (?preview=…) has no session: simulate the change locally.
  if (new URLSearchParams(window.location.search).get('preview')) {
    const st = nameStatusOf(student);
    const used = st.used + 1;
    return nameCardSaved(student, {
      first_name: first, last_name: last, name: `${first} ${last}`,
      name_change: { ...st, used, remaining: st.limit - used, can_edit: used < st.limit,
                     locked_reason: used < st.limit ? null : 'limit_reached' },
    });
  }

  nameEdit.busy = true;
  confirmBtn.disabled = true;
  backBtn.disabled = true;
  confirmBtn.textContent = 'Saving…';
  errEl.textContent = '';
  try {
    const res = await fetch(`${API}/api/students/name`, {
      method: 'PUT',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify({ student_id: student.id, first_name: first, last_name: last }),
    });
    const data = await res.json().catch(() => ({}));
    const detail = typeof data.detail === 'string' ? data.detail : '';
    if (res.ok) {
      nameEdit.busy = false;
      nameCardSaved(student, data);
      return;
    }
    if (res.status === 409) {
      // Locked or out of changes (possibly from another tab): reload the real state.
      await refreshNameStatus(student);
      nameEdit.busy = false;
      nameCardShow('view');
      renderNameCard(student);
      dashToast(detail || 'Your name can no longer be changed.', 'error');
      return;
    }
    if (res.status === 401) {
      errEl.textContent = 'Your session has expired. Sign in again to change your name.';
    } else if (res.status === 400) {
      // Validation: send them back to the fields with the message.
      nameEdit.busy = false;
      nameCardShow('form');
      document.getElementById('name-card-error').textContent = detail || 'Please check your name and try again.';
      document.getElementById('name-input-first').focus();
      return;
    } else {
      errEl.textContent = (res.status < 500 && detail) || 'We couldn’t save your name just now. Please try again in a minute.';
    }
  } catch (e) {
    errEl.textContent = 'You seem to be offline. Check your connection and try again.';
  } finally {
    nameEdit.busy = false;
    confirmBtn.disabled = false;
    backBtn.disabled = false;
    confirmBtn.textContent = 'Confirm change';
  }
};

async function refreshNameStatus(student) {
  try {
    const res = await fetch(`${API}/api/students/progress/id/${encodeURIComponent(student.id)}`, { headers: authHeaders() });
    if (!res.ok) return;
    const data = await res.json();
    if (!data.student) return;
    Object.assign(student, {
      first_name: data.student.first_name, last_name: data.student.last_name,
      name: data.student.name, name_change: data.student.name_change,
    });
    applyStudentName(student);
  } catch (e) { /* keep what we have */ }
}

// Escape steps back out of the edit / review states.
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return;
  const card = document.getElementById('name-card');
  if (!card || card.hidden || !card.contains(document.activeElement)) return;
  if (card.dataset.step === 'confirm') window.nameCardBack();
  else if (card.dataset.step === 'form') window.nameCardCancel();
});

// One account (one email) can hold several internships, one students row each. Which one opens:
//   1. ?sid=<id> in the URL: an email about one internship links straight to it
//   2. the one picked with the switcher in this tab (sessionStorage, so a fresh visit
//      starts from the backend's default again instead of an internship finished months ago)
//   3. the backend's default: an internship in progress, then a finished one, then one under review
// The server checks the id belongs to the signed-in person; a foreign id falls back to the default.
const LEGACY_APP_KEY = 'skillme_student_id'; // per-device pick from before; no longer read
const SID_KEY = 'skillme_sid';

function requestedInternship() {
  const fromUrl = Number(new URLSearchParams(window.location.search).get('sid'));
  if (fromUrl > 0) return { sid: fromUrl, fromUrl: true };
  let saved = 0;
  try { saved = Number(sessionStorage.getItem(SID_KEY)); } catch (e) { /* storage off */ }
  return saved > 0 ? { sid: saved, fromUrl: false } : null;
}

// Drop ?sid= once used, keeping every other parameter (from=…) and the #hash the page acts on.
function forgetSidParam() {
  const qs = new URLSearchParams(window.location.search);
  if (!qs.has('sid')) return;
  qs.delete('sid');
  history.replaceState(null, '', window.location.pathname + (qs.toString() ? `?${qs}` : '') + window.location.hash);
}

async function loadDashboardData(email) {
  try { localStorage.removeItem(LEGACY_APP_KEY); } catch (e) { /* storage off */ }
  const want = requestedInternship();
  // One request: every internship + the full view of one (+ its payment status).
  const url = sid => `${API}/api/students/dashboard${sid ? `?student_id=${encodeURIComponent(sid)}` : ''}`;
  let res = await fetch(url(want && want.sid), { headers: authHeaders() });
  if (res.status === 403 && want) {
    // Not one of theirs (e.g. a forwarded email link): open their default internship instead.
    try { sessionStorage.removeItem(SID_KEY); } catch (e) { /* storage off */ }
    res = await fetch(url(null), { headers: authHeaders() });
  }
  if (res.ok) {
    const data = await res.json();
    data._applications = data.applications || [];
    if (want && want.fromUrl && data.student) {
      try { sessionStorage.setItem(SID_KEY, String(data.student.id)); } catch (e) { /* storage off */ }
    }
    forgetSidParam();
    return data;
  }
  if (res.status !== 404) throw Object.assign(new Error('dashboard'), { status: res.status });
  return loadDashboardDataLegacy(email, want);
}

// Backend from before /api/students/dashboard existed (the frontend can deploy first).
async function loadDashboardDataLegacy(email, want) {
  const appsRes = await fetch(`${API}/api/students/applications`, { headers: authHeaders() });
  if (appsRes.status === 404 && email) {
    const res = await fetch(`${API}/api/students/progress/${encodeURIComponent(email)}`, { headers: authHeaders() });
    if (!res.ok) throw Object.assign(new Error('progress'), { status: res.status });
    const data = await res.json();
    data._applications = [];
    return data;
  }
  if (!appsRes.ok) throw Object.assign(new Error('applications'), { status: appsRes.status });
  const { applications = [], default_student_id } = await appsRes.json();
  if (!applications.length) throw Object.assign(new Error('no applications'), { status: 404 });
  const chosen = want && applications.some(a => a.student_id === want.sid) ? want.sid : default_student_id;
  const res = await fetch(`${API}/api/students/progress/id/${chosen}`, { headers: authHeaders() });
  if (!res.ok) throw Object.assign(new Error('progress'), { status: res.status });
  const data = await res.json();
  data._applications = applications;
  forgetSidParam();
  return data;
}

// Internship switcher, "next internship" card and the under-review list: dashboard-internships.js
function renderAppSwitcher(data) {
  if (window.SkillMeInternships) window.SkillMeInternships.render(data);
}

// Signed in but no active internship: under review, or dropped.
function showUnenrolled(data) {
  const summary = (data && data.summary) || {};
  const dropped = summary.enrollment_status === 'dropped' || summary.application_status === 'dropped';
  const notAccepted = !summary.enrollment_status && summary.application_status === 'rejected';
  if (notAccepted) {
    // An "info" mark instead of the clock: nothing is pending any more.
    const icon = document.querySelector('#unenrolled-view .login-icon path');
    if (icon) icon.setAttribute('d', 'M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z');
    document.getElementById('unenrolled-title').textContent = 'Your application wasn\'t accepted';
    const p = document.getElementById('unenrolled-text');
    p.textContent = 'Our team reviewed your application and couldn\'t accept it. If you think this is a mistake, write to ';
    const a = document.createElement('a');
    a.href = 'mailto:admin@skill-me-intern.in';
    a.textContent = 'admin@skill-me-intern.in';
    p.append(a, '.');
  } else if (dropped) {
    document.getElementById('unenrolled-title').textContent = 'Your internship is no longer active';
    const p = document.getElementById('unenrolled-text');
    p.textContent = 'Your enrollment was closed. If you think this is a mistake or want to be reconsidered, write to ';
    const a = document.createElement('a');
    a.href = 'mailto:admin@skill-me-intern.in';
    a.textContent = 'admin@skill-me-intern.in';
    p.append(a, '.');
  }
  document.getElementById('unenrolled-view').style.display = 'flex';
}

// Student API calls carry the session token from the OTP login.
function authHeaders(extra) {
  const token = localStorage.getItem('token');
  return Object.assign({}, extra || {}, token ? { 'Authorization': `Bearer ${token}` } : {});
}

// --- Lenis Smooth Scrolling (from darkroomengineering/lenis) ---
let lenis;
// Smooth scrolling is motion: skip it for people who ask for less.
const prefersReducedMotion = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
if (typeof Lenis !== 'undefined' && !prefersReducedMotion) {
  lenis = new Lenis({
    duration: 1.2,
    easing: (t) => Math.min(1, 1.001 - Math.pow(2, -10 * t)),
    orientation: 'vertical',
    gestureOrientation: 'vertical',
    smoothWheel: true,
    wheelMultiplier: 1,
    touchMultiplier: 2,
    infinite: false,
  });

  function raf(time) {
    lenis.raf(time);
    requestAnimationFrame(raf);
  }
  requestAnimationFrame(raf);
}

// --- DOM Ready ---
document.addEventListener('DOMContentLoaded', () => {
  const urlParams = new URLSearchParams(window.location.search);
  const loginForm = document.getElementById('dash-login-form');
  const loginView = document.getElementById('login-view');
  const dashView = document.getElementById('dashboard-view');
  const errorEl = document.getElementById('login-error');
  const loginBtn = document.getElementById('login-btn');

  let loginState = 'email';

  // --- Auto-Login via Saved Session ---
  async function checkExistingSession() {
    const isPreview = urlParams.get('preview') === '1' || urlParams.get('preview') === 'paid' || urlParams.get('preview') === 'progress' || urlParams.get('preview') === 'milestone' || urlParams.get('preview') === 'pending';
    
    // Bypass login entirely for preview mode
    if (isPreview) {
        const isProgress = urlParams.get('preview') === 'progress' || urlParams.get('preview') === 'milestone';
        const completedCount = isProgress ? 1 : 4;
        const mockData = {
            student: { id: 999, first_name: "Saksham", last_name: "Verma", name: "Saksham Verma", email: "test@example.com", domain: "Web Development", college: "Test College",
              // &price=usd4 | usd2 previews the price a student abroad sees (default: India)
              cert_price: ({ usd4: { currency: 'USD', amount: 400, label: 'US$4' }, usd2: { currency: 'USD', amount: 200, label: 'US$2' } })[urlParams.get('price')] || DEFAULT_CERT_PRICE },
            progress: [{ week: isProgress ? 1 : 4, issues_completed: completedCount, score: isProgress ? 100 : 300, domain: "web-dev", batch_id: 1, start_date: new Date().toISOString() }],
            submissions: [
              { id: 1, week: 1, linkedin_url: "https://www.linkedin.com/posts/example", status: "approved", admin_note: null, submitted_at: new Date().toISOString(), reviewed_at: new Date().toISOString(), domain: "web-dev" }
            ],
            summary: { total_tasks: 4, completed_tasks: completedCount, completion_pct: Math.round((completedCount / 4) * 100) },
            _batch_id: 1,
            _email: "test@example.com"
        };
        // Sample internships for the switcher (preview=paid: this one finished and issued).
        const paidPreview = urlParams.get('preview') === 'paid';
        mockData.summary.payment_status = paidPreview ? 'paid' : 'unpaid';
        mockData._applications = [
          { student_id: 998, domain_slug: 'genai', domain_label: 'Generative AI', status: 'applied', stage: 'under_review', weeks_done: 0, total_weeks: 4, credentials: null },
          { student_id: 999, domain_slug: 'web-dev', domain_label: 'Full Stack Engineer', status: 'enrolled', enrollment_status: 'enrolled',
            stage: paidPreview || completedCount === 4 ? 'completed' : 'in_progress', weeks_done: completedCount, total_weeks: 4,
            credentials: paidPreview ? 'issued' : completedCount >= 3 ? 'ready' : 'locked' },
          { student_id: 997, domain_slug: 'python', domain_label: 'Python Engineering', status: 'enrolled', enrollment_status: 'enrolled', stage: 'completed', weeks_done: 4, total_weeks: 4, credentials: 'issued' },
        ];
        if (urlParams.get('apps') === '1') mockData._applications = mockData._applications.slice(1, 2); // &apps=1: a single internship
        renderDashboard(mockData);
        renderAppSwitcher(mockData);
        loginView.style.display = 'none';
        dashView.style.display = 'block';
        dashView.style.opacity = '1';
        dashView.style.transform = 'translateY(0)';
        if (lenis) lenis.resize();
        return;
    }

    const signoutBtn = document.getElementById('signout-btn');
    const cancelWrap = document.getElementById('login-cancel-wrap');
    const resetLoginButton = () => {
      loginView.classList.remove('is-restoring');
      loginBtn.disabled = false;
      loginBtn.textContent = 'Get login code';
      if (signoutBtn) signoutBtn.style.display = 'none';
      if (cancelWrap) cancelWrap.style.display = 'none';
    };
    const showLoginNotice = (msg) => {
      errorEl.textContent = msg;
      errorEl.style.display = 'block';
    };

    const token = localStorage.getItem('token');
    const savedEmail = localStorage.getItem('skillme_email');
    if (!token) {
      // Sessions from before sign-in tokens were required can't load data any more.
      if (savedEmail) {
        localStorage.removeItem('skillme_email');
        const emailInput = document.getElementById('login-email');
        if (emailInput) emailInput.value = savedEmail;
        showLoginNotice('Please sign in again to open your dashboard.');
      }
      resetLoginButton();
      return;
    }

    // Returning student: show "Opening your dashboard…" instead of a disabled login form.
    loginView.classList.add('is-restoring');
    loginBtn.disabled = true;
    loginBtn.textContent = 'Opening your dashboard...';
    // Show Sign Out button so user can abort if stuck
    if (signoutBtn) signoutBtn.style.display = 'inline-flex';
    if (cancelWrap) cancelWrap.style.display = 'block';

    try {
      let resolvedEmail = savedEmail;
      if (!resolvedEmail) {
        const meRes = await fetch(`${API}/api/auth/me`, { headers: authHeaders() });
        if (meRes.ok) resolvedEmail = (await meRes.json()).email;
      }
      if (!resolvedEmail) throw Object.assign(new Error('expired'), { status: 401 });

      const data = await loadDashboardData(resolvedEmail);

      // If user clicked sign out while fetch was pending, abort the restore process
      if (!localStorage.getItem('skillme_email') && !localStorage.getItem('token')) {
        resetLoginButton();
        return;
      }

      data._email = resolvedEmail;
      renderDashboard(data);
      renderAppSwitcher(data);

      loginView.style.display = 'none';
      if (data.progress && data.progress.length === 0) {
        showUnenrolled(data);
      } else {
        dashView.style.display = 'block';
        dashView.style.opacity = '1';
        dashView.style.transform = 'translateY(0)';
      }
      if (lenis) lenis.resize();
    } catch (e) {
      resetLoginButton();
      if (e && (e.status === 401 || e.status === 403 || e.status === 404)) {
        // Only a rejected session signs the student out — a server hiccup keeps it.
        localStorage.removeItem('token');
        localStorage.removeItem('skillme_email');
        showLoginNotice('Your session has expired. Please sign in again.');
      } else {
        showLoginNotice("We couldn't reach SkillMe right now. Check your connection and ");
        const retry = document.createElement('button');
        retry.type = 'button';
        retry.className = 'login-retry-link';
        retry.textContent = 'try again';
        retry.addEventListener('click', () => { errorEl.style.display = 'none'; checkExistingSession(); });
        errorEl.append(retry, '.');
      }
    }
  }

  // --- Intersection Observer for Submission Cards ---
  // Must exist before checkExistingSession() runs below: preview mode calls
  // renderDashboard(mockData) synchronously with no prior await, so renderSubmissionsList
  // (which calls subObserver.observe) can run before this file finishes its top-to-bottom
  // pass — subObserver has to be initialized ahead of that call, not just defined "later".
  const subObserver = new IntersectionObserver((entries) => {
    entries.forEach(entry => {
      if (entry.isIntersecting) {
        entry.target.classList.add('visible');
        subObserver.unobserve(entry.target);
      }
    });
  }, { threshold: 0.1, rootMargin: '0px 0px -40px 0px' });

  // Task view state — declared before checkExistingSession(): preview mode renders synchronously.
  let lastTasks = null;     // most recent task list from /api/tasks/current
  let credPayState = null;  // 'paid' | 'unpaid' | 'unknown' once the payment check has run
  let selectedWeek = null;  // week currently open in the Tasks panel

  // Check on load
  checkExistingSession().catch(err => {
    console.warn("Session check notice:", err);
  });

  // --- OTP login ---
  const emailInput = document.getElementById('login-email');
  const otpInput = document.getElementById('login-otp');
  const otpWrap = document.getElementById('otp-wrap');
  const otpSentTo = document.getElementById('otp-sent-to');
  const resendBtn = document.getElementById('resend-btn');
  const changeEmailBtn = document.getElementById('change-email-btn');
  const LABEL_EMAIL = 'Get login code';
  const LABEL_OTP = 'Sign in';
  const RESEND_SECONDS = 30;
  let resendTimer = null;

  function showLoginError(msg) {
    errorEl.textContent = msg;
    errorEl.style.display = 'block';
  }

  function setLoginBusy(busy, label) {
    loginBtn.disabled = busy;
    loginBtn.style.opacity = busy ? '0.7' : '1';
    loginBtn.textContent = label;
  }

  // "Resend in 29s" countdown, then the button comes back.
  function startResendCountdown() {
    clearInterval(resendTimer);
    let left = RESEND_SECONDS;
    resendBtn.disabled = true;
    resendBtn.textContent = `Resend in ${left}s`;
    resendTimer = setInterval(() => {
      left -= 1;
      if (left <= 0) {
        clearInterval(resendTimer);
        resendBtn.disabled = false;
        resendBtn.textContent = 'Resend code';
      } else {
        resendBtn.textContent = `Resend in ${left}s`;
      }
    }, 1000);
  }

  function showEmailStep() {
    clearInterval(resendTimer);
    loginState = 'email';
    otpWrap.style.display = 'none';
    otpInput.value = '';
    emailInput.readOnly = false;
    setLoginBusy(false, LABEL_EMAIL);
    emailInput.focus();
  }

  function showOtpStep(email) {
    loginState = 'otp';
    otpWrap.style.display = 'block';
    emailInput.readOnly = true;
    if (otpSentTo) otpSentTo.textContent = email;
    setLoginBusy(false, LABEL_OTP);
    otpInput.focus();
    startResendCountdown();
  }

  async function requestCode(email) {
    const res = await fetch(`${API}/api/auth/request-otp`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email })
    });
    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(errData.detail || "We couldn't send a code to that email. Check it and try again.");
    }
  }

  resendBtn.addEventListener('click', async () => {
    const email = emailInput.value.trim();
    if (!email) return;
    errorEl.style.display = 'none';
    resendBtn.disabled = true;
    resendBtn.textContent = 'Sending...';
    try {
      await requestCode(email);
      startResendCountdown();
    } catch (err) {
      showLoginError(err instanceof TypeError ? "We couldn't reach SkillMe. Check your connection and try again." : err.message);
      resendBtn.disabled = false;
      resendBtn.textContent = 'Resend code';
    }
  });

  changeEmailBtn.addEventListener('click', () => {
    errorEl.style.display = 'none';
    showEmailStep();
  });

  // Codes arrive as "123456" or "123 456": keep digits only, and sign in once all 6 are there.
  otpInput.addEventListener('input', () => {
    const digits = otpInput.value.replace(/\D/g, '').slice(0, 6);
    if (otpInput.value !== digits) otpInput.value = digits;
    if (digits.length === 6 && loginState === 'otp' && !loginBtn.disabled) loginForm.requestSubmit();
  });

  // Login handler
  loginForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const email = emailInput.value.trim();
    const otp = otpInput.value.trim();

    errorEl.style.display = 'none';

    if (loginState === 'email') {
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return showLoginError('Please enter the email address you applied with.');

      // Optimistic: show the code field right away (cold starts can be slow), and step
      // back to the email field if the code can't be sent.
      showOtpStep(email);
      try {
        await requestCode(email);
      } catch (err) {
        showEmailStep();
        showLoginError(err instanceof TypeError ? "We couldn't reach SkillMe. Check your connection and try again." : err.message);
      }
      return;
    }

    if (otp.length !== 6) return showLoginError('Enter the 6-digit code from your email.');

    setLoginBusy(true, 'Signing in...');
    try {
      const authRes = await fetch(`${API}/api/auth/verify-otp`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, otp })
      });
      if (!authRes.ok) {
        const errData = await authRes.json().catch(() => ({}));
        throw new Error(errData.detail || 'That code is wrong or has expired. Try again or resend it.');
      }

      const authData = await authRes.json();
      if (authData.token) localStorage.setItem('token', authData.token);
      localStorage.setItem('skillme_email', email);

      // Successfully verified. Now load student dashboard data.
      let data;
      try {
        data = await loadDashboardData(email);
      } catch (e) {
        if (e instanceof TypeError) throw e;
        throw new Error("Signed in, but we couldn't load your dashboard. Please refresh.");
      }
      data._email = email;
      clearInterval(resendTimer);
      renderDashboard(data);
      renderAppSwitcher(data);

      // Transition to dashboard view
      loginView.style.opacity = '0';
      loginView.style.transform = 'translateY(-20px)';
      loginView.style.transition = 'all 0.4s ease';

      setTimeout(() => {
        loginView.style.display = 'none';
        if (data.progress && data.progress.length === 0) {
          showUnenrolled(data);
        } else {
          dashView.style.display = 'block';
          dashView.style.opacity = '1';
          dashView.style.transform = 'translateY(0)';
        }
        if (lenis) lenis.resize();
      }, 400);
    } catch (err) {
      setLoginBusy(false, LABEL_OTP);
      showLoginError(err instanceof TypeError ? "We couldn't reach SkillMe. Check your connection and try again." : (err.message || 'Something went wrong. Please try again.'));
      otpInput.select();
    }
  });

  // --- Render Dashboard ---
  async function renderDashboard(data) {
    const { student, progress, submissions } = data;
    
    // Store globally for Razorpay callback
    window._dashData = data;
    window._dashStudent = student;

    // Show Sign Out button in navbar when logged into dashboard
    const signoutBtn = document.getElementById('signout-btn');
    
    if (signoutBtn) signoutBtn.style.display = 'inline-flex';

    // Header, sidebar, document links and the "Name on your credentials" card.
    applyStudentName(student);
    // One-chance requests (Help panel card + Home notice) — dashboard-requests.js
    if (typeof window.renderChangeRequests === 'function') window.renderChangeRequests(student);

    // Progress
    let totalAssigned = (data.summary && data.summary.total_tasks) || 4;
    let totalCompleted = (data.summary && data.summary.completed_tasks) || 0;
    let totalScore = 0, maxWeek = 1;
    const approvedCount = (submissions || []).filter(s => (s.status || '').toLowerCase() === 'approved').length;

    if (progress && progress.length > 0) {
      const latest = progress[progress.length - 1];
      const domainHtml = `
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="vertical-align: middle; margin-right: 4px; margin-top: -2px;"><path d="M12 2L2 7l10 5 10-5-10-5z"/><path d="m2 17 10 5 10-5"/><path d="m2 12 10 5 10-5"/></svg>
        ${(latest.domain || 'web-dev').replace(/-/g, ' ').replace(/\b\w/g, l => l.toUpperCase())}`;
      
      const dashDomain = document.getElementById('dash-domain');
      if (dashDomain) dashDomain.innerHTML = domainHtml;
      
      const mobileDashDomain = document.getElementById('mobile-dash-domain');
      if (mobileDashDomain) mobileDashDomain.innerHTML = domainHtml;

      // Calculate week based on the enrollment start_date if available
      if (latest.start_date) {
        try {
          const startDate = new Date(latest.start_date);
          const diffDays = Math.floor((new Date() - startDate) / (1000 * 60 * 60 * 24));
          const calculatedWeek = Math.min(4, Math.max(1, Math.floor(diffDays / 7) + 1));
          maxWeek = Math.max(maxWeek, calculatedWeek);
        } catch(e) {}
      }

      progress.forEach(p => {
        totalScore += Number(p.score) || 0;
        maxWeek = Math.max(maxWeek, p.week || 1);
      });

      // Store the internal enrollment reference (batch_id) for tasks/payments/certificate links
      data._batch_id = latest.batch_id || data._batch_id;
    }

    const flexPdfBtn = document.getElementById('flex-pdf-btn');
    if (flexPdfBtn && student && data._batch_id) {
        flexPdfBtn.href = `/tasks?student_id=${student.id}&batch_id=${data._batch_id}`;
    }

    document.getElementById('stat-completed').textContent = totalCompleted;
    document.getElementById('stat-assigned').textContent = totalAssigned;
    document.getElementById('stat-prs').textContent = approvedCount;
    document.getElementById('stat-week').textContent = maxWeek;
    document.getElementById('stat-score').textContent = totalScore;

    // Progress ring + bar
    // Prefer the backend-computed completion percentage (based on admin-approved submissions).
    const pct = (data.summary && typeof data.summary.completion_pct === 'number')
      ? Math.min(100, Math.max(0, Math.round(data.summary.completion_pct)))
      : Math.min(100, Math.round((totalCompleted / (totalAssigned || 4)) * 100));
    const progressPctEl = document.getElementById('progress-pct');
    const prevPct = parseInt(progressPctEl.textContent, 10) || 0;
    progressPctEl.textContent = prevPct;

    // Update description based on progress
    const descEl = document.getElementById('progress-desc');
    if (pct >= PAYMENT_UNLOCK_PCT) {
      if (pct < 100) {
        descEl.textContent = `${totalCompleted} of ${totalAssigned} weeks approved. Your credentials are unlocked and ready to issue.`;
      } else {
        descEl.textContent = `All ${totalAssigned} weeks approved. You've completed the internship.`;
      }
      // Show once per student per completion bracket (75/100), not on every dashboard load.
      const eligibilitySeenKey = `skillme_eligibility_seen_s${student && student.id ? student.id : 'guest'}_pct${pct}`;
      if (!localStorage.getItem(eligibilitySeenKey)) {
        localStorage.setItem(eligibilitySeenKey, 'true');
        setTimeout(() => showCompletionPopup(student, data, pct), 800);
      }
    } else {
      if (pct === 0) {
        descEl.textContent = "You're just getting started. Submit your first LinkedIn post for a task to see your progress update once it's approved.";
      } else {
        descEl.textContent = `Great start! You've completed ${totalCompleted} out of ${totalAssigned} tasks. Keep the momentum going!`;
      }
      const tasksForUnlock = Math.ceil((totalAssigned || 4) * PAYMENT_UNLOCK_PCT / 100);
      const tasksRemaining = Math.max(1, tasksForUnlock - totalCompleted);
      const taskWord = tasksRemaining === 1 ? 'week' : 'weeks';
      const nudgeBanner = document.getElementById('cred-nudge-banner');
      if (nudgeBanner) {
        nudgeBanner.style.display = 'inline-flex';
        const nudgeStrong = nudgeBanner.querySelector('strong');
        if (nudgeStrong) nudgeStrong.textContent = `${tasksRemaining} more ${taskWord}`;
      }
    }

    // Animate ring after render
    setTimeout(async () => {
      const r = 70;
      const cx = 82, cy = 82;
      const circumference = 2 * Math.PI * r;
      const offset = circumference - (pct / 100) * circumference;
      const urlParams = new URLSearchParams(window.location.search);

      document.getElementById('progress-ring').style.strokeDashoffset = offset;
      document.getElementById('progress-bar-inner').style.width = `${pct}%`;

      // Animated count-up on the hero percentage + a leading glow dot that travels the arc
      animateValue(progressPctEl, prevPct, pct, 1600);
      const ringHead = document.getElementById('progress-ring-head');
      if (ringHead) {
        const angle = (-90 + (pct / 100) * 360) * (Math.PI / 180);
        ringHead.style.opacity = pct > 0 ? '1' : '0';
        ringHead.setAttribute('cx', cx + r * Math.cos(angle));
        ringHead.setAttribute('cy', cy + r * Math.sin(angle));
      }
      const ringWrap = document.querySelector('.progress-ring-wrap');
      if (ringWrap) {
        setTimeout(() => {
          ringWrap.classList.remove('pop');
          void ringWrap.offsetWidth;
          ringWrap.classList.add('pop');
        }, 1600);
      }

      // Journey timeline + unlock meter reflect each week's real review status
      renderJourney(data, lastTasks);

      // ─── Certificate Banner (Payment Gated) ───
      // Payment is visible directly at >=75% completion (3 of 4 tasks). Below that, a student must
      // file an urgent request (panel-urgent) and have an admin fulfill it — which
      // sets summary.payment_unlocked — before the payment banner appears.
      const paymentUnlocked = !!(data.summary && data.summary.payment_unlocked);
      const certSection = document.getElementById('cert-section');
      const credLockedStrip = document.getElementById('cred-locked-strip');
      const credNudgeBanner = document.getElementById('cred-nudge-banner');
      const hideCredHints = () => {
        if (credLockedStrip) credLockedStrip.style.display = 'none';
        if (credNudgeBanner) credNudgeBanner.style.display = 'none';
      };
      // 'paid' | 'unpaid' | 'unknown'. 'unknown' (the check failed) must never show the
      // pay banner — a student who already paid could be charged twice.
      async function fetchPayState() {
        if (!student.id || !data._batch_id) return 'unpaid';
        if (urlParams.get('preview') === 'paid') return 'paid';
        // Preview uses a mock student the backend doesn't know: show the pay banner without asking.
        if (urlParams.get('preview')) return 'unpaid';
        // /api/students/dashboard already read this internship's payment in the same request.
        const known = data.summary && data.summary.payment_status;
        if (known === 'paid' || known === 'unpaid') return known;
        try {
          const payStatus = await fetch(`${API}/api/payments/status/${student.id}/${data._batch_id}`);
          if (!payStatus.ok) return 'unknown';
          const payData = await payStatus.json();
          return payData.status === 'paid' ? 'paid' : 'unpaid';
        } catch (e) {
          return 'unknown';
        }
      }
      async function renderCredentials() {
        const eligible = pct >= PAYMENT_UNLOCK_PCT || paymentUnlocked;
        const payState = await fetchPayState();
        credPayState = payState;
        renderJourney(data, lastTasks); // refresh the locked / unlocked labels
        renderNextStep(data, lastTasks);
        if (payState === 'paid') {
          renderCertReady(certSection, student, data);
          hideCredHints();
        } else if (eligible && payState === 'unknown') {
          certSection.style.display = 'block';
          certSection.innerHTML = `<div class="cert-status-error" role="alert">
              <p><strong>We couldn't confirm your certificate payment.</strong> Please check again before paying, so you're never charged twice.</p>
              <button type="button" class="cert-btn cert-btn-primary pay-status-retry">Check again</button>
            </div>`;
          certSection.querySelector('.pay-status-retry').addEventListener('click', renderCredentials);
          hideCredHints();
        } else if (eligible) {
          renderPaymentBanner(certSection, student, data);
          renderStipendHome(student, 'payable');
          hideCredHints();
          trackCred('cred_offer_seen');
        } else {
          certSection.style.display = 'none';
          certSection.innerHTML = '';
          if (credLockedStrip) credLockedStrip.style.display = 'grid';
        }
      }
      if (certSection) await renderCredentials();

      // Reminder emails link to dashboard.html?from=…#checkout / #stipend: open that step directly.
      const cameFrom = urlParams.get('from');
      if (cameFrom === 'cred_email') trackCred('cred_email_clicked');
      if (cameFrom === 'stipend_email') trackCred('stipend_email_clicked');
      const jump = window.location.hash;
      // The "dates on your documents" email links to #dates: open Credentials at the dates card.
      if (jump === '#dates') {
        history.replaceState(null, '', window.location.pathname);
        const popup = document.getElementById('completion-overlay');
        if (popup) popup.remove();
        if (typeof window.dashShowPanel === 'function') window.dashShowPanel('panel-credentials');
        const card = document.getElementById('dates-card-slot');
        if (card) setTimeout(() => card.scrollIntoView({ behavior: 'smooth', block: 'center' }), 150);
      }
      if (jump === '#checkout' || jump === '#stipend') {
        const qs = new URLSearchParams(window.location.search);
        qs.delete('from');
        history.replaceState(null, '', window.location.pathname + (qs.toString() ? `?${qs}` : ''));
        const popup = document.getElementById('completion-overlay');
        if (popup) popup.remove();
        if (jump === '#checkout') window.showPaymentModal(student, data); // routes paid students to their documents
        else window.openStipendModal(); // routes students without a certificate to Credentials
      }

      // ─── Urgent (24h) Processing Request Panel ───
      loadUrgentRequestPanel(student, data, pct, paymentUnlocked);

      // ─── Automated Milestone Celebration Popup Trigger ───
      // Automatically triggers celebration modal on first visit after merging a new PR / completing a task
      const milestoneContext = resolveMilestoneContext(data);
      if (pct < 100 && milestoneContext.hasCompletedTasks) {
        const milestoneCelebrationKey = `skillme_milestone_seen_s${milestoneContext.student.id || 'guest'}_pr${milestoneContext.totalPrs}_t${milestoneContext.latestTaskId || milestoneContext.taskNum}_w${milestoneContext.weekNum}`;
        if (!localStorage.getItem(milestoneCelebrationKey) || urlParams.get('preview') === 'milestone' || urlParams.get('preview') === 'progress') {
          setTimeout(() => {
            window.openMilestoneShareModal(data);
            if (urlParams.get('preview') !== 'milestone' && urlParams.get('preview') !== 'progress') {
              localStorage.setItem(milestoneCelebrationKey, 'true');
            }
          }, 850);
        }
      }
    }, 600);

    // "Your next step" card — first pass from submissions; refined once task titles load
    renderNextStep(data, null);

    // Additive guidance card; a no-op unless the admin enabled it (see dashboard-activation.js)
    if (typeof window.renderActivation === 'function') window.renderActivation(data);

    // Submissions (LinkedIn task review history)
    renderSubmissionsList(submissions || []);

    // Render Assigned Tasks + per-week LinkedIn submission UI
    loadAndRenderTasks(data);

    // Removed pdfBtn onclick to rely on standard HTML anchor tag for popup blocker bypass

  }

  function escHtml(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  // Open a panel and (optionally) scroll to a week's task card.
  function goToTask(panelId, week) {
    if (week) selectTaskWeek(week);
    if (typeof window.dashShowPanel === 'function') window.dashShowPanel(panelId);
    if (lenis) lenis.scrollTo(0, { immediate: true }); else window.scrollTo(0, 0);
  }

  // Per-week review status from the student's submissions.
  function weekStatus(data, week) {
    const s = ((data && data.submissions) || []).find(x => Number(x.week) === Number(week));
    return s ? (s.status || 'pending').toLowerCase() : 'not_submitted';
  }

  // Home "4-week journey" tiles + the credentials unlock meter.
  function renderJourney(data, tasks) {
    if (!data) return;
    const summary = data.summary || {};
    const total = Number(summary.total_tasks) || 4;
    const pct = typeof summary.completion_pct === 'number' ? summary.completion_pct : 0;
    const approvedSubs = (data.submissions || []).filter(s => (s.status || '').toLowerCase() === 'approved').length;
    const approved = Math.max(Number(summary.completed_tasks) || 0, approvedSubs);
    const allDone = pct >= 100;
    const firstOpen = [1, 2, 3, 4].find(w => ['not_submitted', 'rejected'].includes(weekStatus(data, w)));

    const STATE = {
      approved:      { cls: 'completed', text: 'Approved' },
      pending:       { cls: 'review',    text: 'In review' },
      rejected:      { cls: 'rejected',  text: 'Needs changes' },
      not_submitted: { cls: '',          text: 'Not started' },
    };
    [1, 2, 3, 4].forEach(w => {
      const el = document.querySelector(`#sprint-milestones-row [data-week="${w}"]`);
      if (!el) return;
      const status = allDone ? 'approved' : weekStatus(data, w);
      let { cls, text } = STATE[status] || STATE.not_submitted;
      if (status === 'not_submitted' && w === firstOpen) { cls = 'active'; text = 'Up next'; }
      el.classList.remove('active', 'completed', 'review', 'rejected');
      if (cls) el.classList.add(cls);
      const stateEl = el.querySelector('.milestone-state');
      if (stateEl) stateEl.textContent = text;
      const task = (tasks || []).find(t => Number(t.week_number) === w);
      const nameEl = el.querySelector('.milestone-name');
      if (nameEl && task && task.title) nameEl.textContent = task.title;
      el.setAttribute('aria-label', `Week ${w}${task && task.title ? ': ' + task.title : ''} — ${text}`);
    });

    // Unlock meter (credentials) + certificate fact (home)
    const needed = Math.ceil(total * PAYMENT_UNLOCK_PCT / 100);
    const unlocked = pct >= PAYMENT_UNLOCK_PCT || !!summary.payment_unlocked;
    const done = Math.min(approved, needed);
    const fill = document.getElementById('unlock-meter-fill');
    if (fill) fill.style.width = `${Math.round((done / (needed || 1)) * 100)}%`;
    const countEl = document.getElementById('unlock-count');
    if (countEl) countEl.textContent = `${done} of ${needed}`;
    const remaining = Math.max(0, needed - approved);
    const factEl = document.getElementById('fact-unlock');
    // "Locked" is only ever shown once the student is eligible (3 approved weeks, or an
    // admin unlock) and hasn't paid. Before that the copy is about completing the weeks.
    const weeksLeft = `${remaining} more week${remaining === 1 ? '' : 's'}`;
    let factHtml, credText;
    if (!unlocked) {
      factHtml = `${remaining}<span class="stat-unit"> more week${remaining === 1 ? '' : 's'}</span>`;
      credText = `Complete ${weeksLeft} to get your credentials`;
    } else if (credPayState === 'paid') {
      factHtml = '<span class="fact-ok">Issued</span>';
      credText = 'Issued. View, download or share';
    } else if (credPayState === 'unpaid') {
      factHtml = '<span class="fact-ok">Ready to issue</span>';
      credText = 'Ready to issue';
    } else {
      factHtml = '<span class="fact-ok">Eligible</span>';
      credText = 'Open Credentials';
    }
    if (factEl) factEl.innerHTML = factHtml;
    const homeCred = document.getElementById('home-cred-status');
    if (homeCred) homeCred.textContent = credText;

    // Credentials menu: a dot while there's something to do there (issue, or claim the seat)
    const stipendSt = (window._dashStudent && window._dashStudent.stipend) || {};
    const credTodo = unlocked && (credPayState === 'unpaid' || (credPayState === 'paid' && !stipendSt.entered));
    ['nav-cred-badge', 'tab-cred-badge'].forEach(id => {
      const b = document.getElementById(id);
      if (b) b.hidden = !credTodo;
    });

    // Sidebar badge: how many tasks still need action
    const badge = document.getElementById('nav-work-badge');
    if (badge) {
      const open = allDone ? 0 : [1, 2, 3, 4].filter(w => ['not_submitted', 'rejected'].includes(weekStatus(data, w))).length;
      badge.textContent = open;
      badge.hidden = open === 0;
    }
  }

  // Show one week's task card in the Tasks panel.
  function selectTaskWeek(week) {
    selectedWeek = Number(week);
    document.querySelectorAll('#tasks-list .task-card').forEach(card => {
      card.hidden = Number(card.dataset.week) !== selectedWeek;
    });
    document.querySelectorAll('#task-week-tabs .week-tab').forEach(tab => {
      const on = Number(tab.dataset.week) === selectedWeek;
      tab.classList.toggle('is-selected', on);
      tab.setAttribute('aria-selected', on ? 'true' : 'false');
      tab.tabIndex = on ? 0 : -1;
      // Keep the selected week visible when the switcher scrolls sideways (mobile)
      if (on && tab.parentElement && tab.parentElement.scrollWidth > tab.parentElement.clientWidth) {
        const strip = tab.parentElement;
        strip.scrollTo({ left: tab.offsetLeft - strip.offsetLeft - 16, behavior: 'smooth' });
      }
    });
  }

  window.dashOpenWeek = function(week) { goToTask('panel-work', week); };

  // "Your next step" card on the overview — one clear action derived from live status.
  function renderNextStep(data, tasks) {
    const el = document.getElementById('dash-next-step');
    if (!el || !data) return;
    const summary = data.summary || {};
    const subs = data.submissions || [];
    const total = Number(summary.total_tasks) || (tasks && tasks.length) || 4;
    const weeks = (tasks && tasks.length)
      ? [...tasks].map((t, i) => Number(t.week_number) || (i + 1)).sort((a, b) => a - b)
      : Array.from({ length: total }, (_, i) => i + 1);
    const statusOf = (w) => {
      const s = subs.find(x => Number(x.week) === Number(w));
      return s ? (s.status || 'pending').toLowerCase() : 'not_submitted';
    };
    const titleOf = (w) => {
      const t = (tasks || []).find(x => Number(x.week_number) === Number(w));
      return t && t.title ? t.title : `Week ${w} task`;
    };
    const weeksLabel = (ws) => ws.length === 1 ? `Week ${ws[0]}` : `Weeks ${ws.slice(0, -1).join(', ')} & ${ws[ws.length - 1]}`;

    const approved = subs.filter(s => (s.status || '').toLowerCase() === 'approved').length;
    const pct = typeof summary.completion_pct === 'number' ? summary.completion_pct : Math.round((approved / (total || 4)) * 100);
    const rejected = weeks.find(w => statusOf(w) === 'rejected');
    const todo = weeks.find(w => statusOf(w) === 'not_submitted');
    const pending = weeks.filter(w => statusOf(w) === 'pending');

    const ICONS = {
      accent: '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
      danger: '<path d="M12 9v4"/><path d="M12 17h.01"/><path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/>',
      review: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
      ok: '<circle cx="12" cy="8" r="6"/><path d="M15.48 12.89 17 22l-5-3-5 3 1.52-9.11"/>',
    };

    let s;
    const eligible = pct >= PAYMENT_UNLOCK_PCT || !!summary.payment_unlocked;
    const stipend = (window._dashStudent && window._dashStudent.stipend) || {};
    if (eligible && credPayState === 'unpaid' && !rejected) {
      s = { tone: 'ok', label: `${summary.completed_tasks || approved} of ${total} weeks approved`, title: 'Your credentials are unlocked',
            desc: `Issue your certificate, LOR and portfolio, and take your seat in the stipend round. Next winners are picked on ${nextStipendDate()}.`,
            cta: `Issue my credentials · ${certPriceLabel()}`, action: () => window.showPaymentModal(window._dashStudent, window._dashData) };
    } else if (eligible && credPayState === 'paid' && !stipend.entered) {
      s = { tone: 'ok', label: 'Credentials issued', title: 'Confirm your stipend seat',
            desc: `Use your certificate ID to enter. 8–10 interns are picked on the 3rd of every month; the next round is on ${nextStipendDate()}.`,
            cta: 'Confirm my seat', action: () => window.openStipendModal() };
    } else if (pct >= 100) {
      s = { tone: 'ok', label: 'All weeks approved', title: "You've finished the internship", desc: 'Your Certificate, LOR and Portfolio are in the Credentials tab.', cta: 'Open Credentials', panel: 'panel-credentials' };
    } else if (rejected) {
      s = { tone: 'danger', label: 'Action needed', title: `Resubmit Week ${rejected}: ${titleOf(rejected)}`, desc: 'Your post was rejected. Read the admin note on the task, fix your post and paste the new link.', cta: 'Fix & resubmit', panel: 'panel-work', week: rejected };
    } else if (pct >= PAYMENT_UNLOCK_PCT) {
      s = { tone: 'ok', label: '3 weeks approved', title: 'Your certificate is ready to claim', desc: todo ? `You can still finish Week ${todo} to complete all ${total} tasks.` : 'Open the Credentials tab to view or claim them.', cta: 'Open Credentials', panel: 'panel-credentials' };
    } else if (todo) {
      s = { tone: 'accent', label: 'Your next step', title: `Week ${todo}: ${titleOf(todo)}`, desc: pending.length ? `${weeksLabel(pending)} is under review. Meanwhile, complete this task and submit your LinkedIn post.` : 'Complete the task, share it on LinkedIn and submit the post link for review.', cta: 'Open task', panel: 'panel-work', week: todo };
    } else if (pending.length) {
      s = { tone: 'review', label: 'Under review', title: `${weeksLabel(pending)} ${pending.length > 1 ? 'are' : 'is'} being reviewed`, desc: 'Nothing to do right now — your progress updates automatically once an admin approves it.', cta: 'View submissions', panel: 'panel-work' };
    } else {
      s = { tone: 'accent', label: 'Your next step', title: 'Open your weekly tasks', desc: 'Complete each task and submit your LinkedIn post for review.', cta: 'Open tasks', panel: 'panel-work' };
    }

    el.dataset.tone = s.tone;
    el.innerHTML = `
      <div class="next-step-body">
        <div class="next-step-label"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">${ICONS[s.tone]}</svg>${escHtml(s.label)}</div>
        <div class="next-step-title">${escHtml(s.title)}</div>
        <div class="next-step-desc">${escHtml(s.desc)}</div>
        <button type="button" class="cert-btn ${s.tone === 'review' ? 'cert-btn-secondary' : 'cert-btn-primary'}">${escHtml(s.cta)}
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14"/><path d="m12 5 7 7-7 7"/></svg>
        </button>
      </div>`;
    el.querySelector('button').addEventListener('click', () => (s.action ? s.action() : goToTask(s.panel, s.week)));
  }

  function renderSubmissionsList(submissions) {
    const subList = document.getElementById('sub-list');
    const subEmpty = document.getElementById('sub-empty');
    const subCount = document.getElementById('sub-count');
    if (!subList) return;
    subList.innerHTML = '';

    if (submissions && submissions.length > 0) {
      if (subEmpty) subEmpty.style.display = 'none';
      if (subCount) subCount.textContent = `${submissions.length} Submitted`;

      const sortedSubs = [...submissions].sort((a, b) => (a.week || 0) - (b.week || 0));
      sortedSubs.forEach((sub, i) => {
        const status = (sub.status || 'pending').toLowerCase();
        const dotClass = status === 'approved' ? 'merged' : (status === 'rejected' ? 'failed' : 'open');
        const dateStr = sub.submitted_at
          ? new Date(sub.submitted_at).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
          : '';

        const card = document.createElement('div');
        card.className = 'sub-card';
        card.style.transitionDelay = `${i * 0.08}s`;
        card.innerHTML = `
          <div class="sub-dot ${dotClass}"></div>
          <div class="sub-info">
            <div class="sub-title">Week ${sub.week || '?'} LinkedIn Submission</div>
            <div class="sub-meta">
              ${dateStr ? `<span>Submitted ${dateStr}</span>` : ''}
              ${sub.admin_note ? `<span title="Admin note">📝 ${escHtml(sub.admin_note)}</span>` : ''}
            </div>
          </div>
          <span class="sub-status ${dotClass}">${status}</span>
          ${sub.linkedin_url ? `<a href="${escHtml(sub.linkedin_url)}" target="_blank" rel="noopener noreferrer" class="sub-link" title="View LinkedIn Post">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>
          </a>` : ''}
        `;
        subList.appendChild(card);
        subObserver.observe(card);
      });
    } else {
      if (subEmpty) subEmpty.style.display = 'block';
      if (subCount) subCount.textContent = '0 Submitted';
    }
  }

  // Fetch the current 4-week task set (with ready-made LinkedIn captions) and render it
  // alongside the student's submission status for each week.
  async function loadAndRenderTasks(data) {
    const student = data.student;
    const batchId = data._batch_id;
    const submissions = data.submissions || [];

    if (!student || !student.id || !batchId) {
      renderTasks([], {}, submissions, null);
      return;
    }

    setTasksError(false);
    try {
      const res = await fetch(`${API}/api/tasks/current/${student.id}/${batchId}`, { headers: authHeaders() });
      if (!res.ok) throw new Error('tasks ' + res.status);
      const taskData = await res.json();
      renderTasks(taskData.tasks || [], taskData.linkedin_templates || {}, submissions, { studentId: student.id, batchId });
    } catch (e) {
      // A failed load is not "no tasks yet": say so, and offer a retry.
      renderTasks([], {}, submissions, { studentId: student.id, batchId });
      setTasksError(true, () => loadAndRenderTasks(data));
    }
  }

  function setTasksError(on, retry) {
    const box = document.getElementById('tasks-empty');
    if (!box) return;
    const h3 = box.querySelector('h3');
    const p = box.querySelector('p');
    if (!box.dataset.defaultTitle) {
      box.dataset.defaultTitle = h3.textContent;
      box.dataset.defaultText = p.textContent;
    }
    const oldBtn = box.querySelector('.tasks-retry');
    if (oldBtn) oldBtn.remove();
    if (!on) {
      h3.textContent = box.dataset.defaultTitle;
      p.textContent = box.dataset.defaultText;
      return;
    }
    h3.textContent = "We couldn't load your tasks";
    p.textContent = 'This is usually a connection hiccup. Your progress is safe.';
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'cert-btn cert-btn-secondary tasks-retry';
    btn.textContent = 'Try again';
    btn.addEventListener('click', () => { btn.disabled = true; btn.textContent = 'Loading...'; retry(); });
    box.append(btn);
  }

  function renderTasks(tasks, templates, submissions, ctx) {
    const tasksList = document.getElementById('tasks-list');
    const tasksEmpty = document.getElementById('tasks-empty');
    const tasksCount = document.getElementById('tasks-count');
    if (!tasksList) return;

    tasksList.innerHTML = '';
    lastTasks = tasks && tasks.length ? tasks : null;
    const weekTabs = document.getElementById('task-week-tabs');
    if (weekTabs) weekTabs.innerHTML = '';

    if (tasks && tasks.length > 0) {
      if (tasksEmpty) tasksEmpty.style.display = 'none';
      if (tasksCount) tasksCount.textContent = `${tasks.length} Task${tasks.length !== 1 ? 's' : ''}`;

      const sortedTasks = [...tasks].sort((a, b) => (a.week_number || 0) - (b.week_number || 0));
      const statusForWeek = (w) => {
        const s = (submissions || []).find(x => Number(x.week) === Number(w));
        return s ? (s.status || 'pending').toLowerCase() : 'not_submitted';
      };
      const weeks = sortedTasks.map((t, i) => Number(t.week_number) || (i + 1));
      // The first week that still needs a submission is the "current" one.
      const activeWeek = weeks.find(w => ['not_submitted', 'rejected'].includes(statusForWeek(w))) || null;
      if (!weeks.includes(Number(selectedWeek))) selectedWeek = activeWeek || weeks[weeks.length - 1];

      const TAB_STATE = {
        approved: { cls: 'is-approved', text: 'Approved' },
        pending: { cls: 'is-pending', text: 'In review' },
        rejected: { cls: 'is-rejected', text: 'Needs changes' },
        not_submitted: { cls: '', text: 'Not started' },
      };
      const esc = escHtml;

      sortedTasks.forEach((task, i) => {
        const week = weeks[i];
        const diffLevel = { 'Beginner': 1, 'Beginner+': 2, 'Intermediate': 3, 'Intermediate+': 4 }[task.difficulty] || 3;
        const sub = (submissions || []).find(s => Number(s.week) === Number(week));
        const subStatus = sub ? (sub.status || 'pending').toLowerCase() : 'not_submitted';
        const caption = (templates && templates[String(week)]) || '';
        const isActive = Number(week) === Number(activeWeek);

        // Week tab
        if (weekTabs) {
          const st = TAB_STATE[subStatus] || TAB_STATE.not_submitted;
          const tab = document.createElement('button');
          tab.type = 'button';
          tab.className = `week-tab ${st.cls}${isActive && subStatus === 'not_submitted' ? ' is-next' : ''}`;
          tab.dataset.week = week;
          tab.setAttribute('role', 'tab');
          tab.innerHTML = `
            <span class="week-tab-top"><span class="week-tab-num">Week ${week}</span><span class="week-tab-dot" aria-hidden="true"></span></span>
            <span class="week-tab-title">${esc(task.title || `Week ${week} task`)}</span>
            <span class="week-tab-state">${isActive && subStatus === 'not_submitted' ? 'Up next' : st.text}</span>`;
          tab.addEventListener('click', () => selectTaskWeek(week));
          weekTabs.appendChild(tab);
        }

        let badgeClass = 'idle', badgeText = 'Not submitted';
        if (subStatus === 'pending') { badgeClass = 'open'; badgeText = 'Pending review'; }
        else if (subStatus === 'approved') { badgeClass = 'merged'; badgeText = 'Approved ✓'; }
        else if (subStatus === 'rejected') { badgeClass = 'failed'; badgeText = 'Needs changes'; }

        // Only a rejected (or never-submitted) task accepts a new link — the backend enforces the same rule.
        const isLocked = subStatus === 'approved' || subStatus === 'pending';
        const inputId = `sub-url-input-w${week}`;
        const btnId = `sub-submit-btn-w${week}`;
        const btnLabel = { approved: 'Approved ✓', pending: 'Under Review', rejected: 'Resubmit' }[subStatus] || 'Submit for Review';
        const guidance = {
          approved: { tone: 'ok', text: 'Approved — this task counts toward your progress. Nothing more to do here.' },
          pending: { tone: 'warn', text: 'Your post is being reviewed. Pasted the wrong link? Use <strong>Edit link</strong> to fix it until the review is done.' },
          rejected: { tone: 'danger', text: 'This submission was rejected. Read the admin note, fix your LinkedIn post, then submit the new link below.' },
        }[subStatus];
        const dateStr = sub && sub.submitted_at ? new Date(sub.submitted_at).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) : '';
        const doneStep = isLocked ? ' is-done' : '';

        const card = document.createElement('div');
        card.className = `sub-card task-card is-${subStatus === 'approved' ? 'approved' : subStatus}${isActive ? ' is-active' : ''}`;
        card.dataset.week = week;
        card.setAttribute('role', 'tabpanel');
        card.innerHTML = `
          <div class="task-head">
            <div class="task-week"><small>Week</small><strong>${week}</strong></div>
            <div class="sub-info">
              <div class="sub-title">${esc(task.title || `Week ${week} Task`)}</div>
              <div class="sub-meta">
                <span class="diff diff-${diffLevel}">${esc(task.difficulty || 'Medium')}</span>
                ${task.est_hours ? `<span>~${esc(task.est_hours)} hrs</span>` : ''}
                ${dateStr ? `<span>Submitted ${dateStr}</span>` : ''}
              </div>
            </div>
            <span class="sub-status ${badgeClass}">${badgeText}</span>
          </div>
          ${guidance || (sub && sub.admin_note && subStatus === 'rejected') ? `
          <div class="task-alerts">
            ${guidance ? `<div class="task-guidance tone-${guidance.tone}">${guidance.text}</div>` : ''}
            ${sub && sub.admin_note && subStatus === 'rejected' ? `<div class="task-admin-note"><strong>Admin note:</strong> ${esc(sub.admin_note)}</div>` : ''}
          </div>` : ''}
          <ol class="task-steps">
            <li class="task-step${doneStep}">
              <span class="task-step-marker">1</span>
              <div class="task-step-main">
                ${task.description ? `
                <details class="task-step-details"${isLocked ? '' : ' open'}>
                  <summary><span class="task-step-title">Read the brief &amp; do the work</span><span class="task-step-toggle"></span></summary>
                  <div class="task-step-content dash-markdown">${renderMarkdown(task.description)}</div>
                </details>` : `<div class="task-step-title">Do the work</div><p class="task-step-desc">Follow the task in the PDF guide for this week.</p>`}
              </div>
            </li>
            <li class="task-step${doneStep}">
              <span class="task-step-marker">2</span>
              <div class="task-step-main">
                <div class="task-step-title">Share it on LinkedIn</div>
                <p class="task-step-desc">Post your work with screenshots or a short demo and tag <strong>@SkillMe</strong>. Put your project link inside the post or its first comment.</p>
                ${caption && !isLocked ? `
                <div class="task-caption-box">
                  <div class="task-caption-head">
                    <span class="task-caption-label">Suggested caption</span>
                    <button class="guide-code-copy" data-caption="${esc(caption)}" onclick="copyCode(this, this.getAttribute('data-caption'))">Copy Caption</button>
                  </div>
                  <pre data-lenis-prevent class="task-pre">${esc(caption)}</pre>
                </div>` : ''}
              </div>
            </li>
            <li class="task-step${doneStep}">
              <span class="task-step-marker">3</span>
              <div class="task-step-main">
                <div class="task-step-title">${isLocked ? 'Your submitted post' : 'Submit your post link'}</div>
                <div class="task-submit">
                  <div class="login-input-wrap">
                    <input type="url" id="${inputId}" placeholder="https://www.linkedin.com/posts/…" aria-label="LinkedIn post URL for week ${week}" aria-describedby="${inputId}-error" value="${sub && sub.linkedin_url ? esc(sub.linkedin_url) : ''}" ${isLocked ? 'disabled' : ''}>
                  </div>
                  ${subStatus === 'pending' ? `
                  <button type="button" id="${btnId}-edit" class="cert-btn cert-btn-secondary" onclick="window.toggleTaskLinkEdit(${week}, true)">Edit link</button>
                  <button type="button" id="${btnId}" class="cert-btn cert-btn-primary" hidden
                    onclick="window.submitTaskForReview(${ctx ? ctx.studentId : 'null'}, ${ctx ? ctx.batchId : 'null'}, ${week}, this, true)">Save link</button>
                  <button type="button" id="${btnId}-cancel" class="cert-btn cert-btn-secondary" hidden onclick="window.toggleTaskLinkEdit(${week}, false)">Cancel</button>` : `
                  <button id="${btnId}" class="cert-btn cert-btn-primary" ${isLocked ? 'disabled' : ''}
                    onclick="window.submitTaskForReview(${ctx ? ctx.studentId : 'null'}, ${ctx ? ctx.batchId : 'null'}, ${week}, this)">
                    ${btnLabel}
                  </button>`}
                </div>
                <p class="task-submit-error" id="${inputId}-error" role="alert" hidden></p>
                ${isLocked
                  ? (sub && sub.linkedin_url ? `<a class="task-view-post" href="${esc(sub.linkedin_url)}" target="_blank" rel="noopener noreferrer">View post on LinkedIn ↗</a>` : '')
                  : `<p class="task-hint">On your post, click <strong>⋯ → Copy link to post</strong>. GitHub, Figma, notebook or live-site links go inside the post, not here.</p>`}
              </div>
            </li>
          </ol>
          ${sub && sub.feedback ? `
          <details class="task-section">
            <summary>📝 Feedback for this submission</summary>
            <div class="task-section-body"><pre data-lenis-prevent class="task-pre">${esc(sub.feedback)}</pre></div>
          </details>` : ''}
        `;
        tasksList.appendChild(card);
        card.classList.add('visible');
      });

      // Arrow-key navigation between week tabs
      if (weekTabs && !weekTabs.dataset.keys) {
        weekTabs.dataset.keys = '1';
        weekTabs.addEventListener('keydown', (e) => {
          if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
          const tabs = [...weekTabs.querySelectorAll('.week-tab')];
          const idx = tabs.findIndex(t => t.classList.contains('is-selected'));
          const next = tabs[(idx + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length];
          if (next) { selectTaskWeek(next.dataset.week); next.focus(); }
        });
      }
      selectTaskWeek(selectedWeek);
    } else {
      if (tasksEmpty) tasksEmpty.style.display = 'block';
      if (tasksCount) tasksCount.textContent = '0 Tasks';
    }
    renderJourney(window._dashData, lastTasks);
    renderNextStep(window._dashData, tasks);
  }

  // Explain the common wrong-link cases (a Figma/GitHub/live-site link, or a profile link)
  // instead of a generic "invalid URL", since designers and cloud interns have several links.
  function linkedinPostUrlProblem(url) {
    const lower = url.toLowerCase();
    const where = 'Add it to your LinkedIn post (or its first comment), then paste the link to the post here.';
    if (!/^https:\/\/(www\.)?linkedin\.com\//i.test(url)) {
      if (lower.includes('figma.com')) return `That's your Figma link. ${where}`;
      if (lower.includes('github.com') || lower.includes('github.io')) return `That's a GitHub link. ${where}`;
      if (lower.includes('colab.research.google.com') || lower.includes('kaggle.com')) return `That's your notebook link. ${where}`;
      if (/amazonaws\.com|cloudfront\.net|netlify\.app|vercel\.app|onrender\.com|web\.app/.test(lower)) return `That looks like your live project link. ${where}`;
      if (lower.includes('lnkd.in')) return 'That\'s a shortened LinkedIn link. Open it in your browser and paste the full linkedin.com address instead.';
      return 'Please paste the link to your LinkedIn post. It starts with https://www.linkedin.com/';
    }
    if (/linkedin\.com\/in\/[^/]+\/?$/i.test(url)) {
      return 'That\'s your LinkedIn profile link, not a post. Open your post, click ⋯ → Copy link to post, and paste that here.';
    }
    return null;
  }

  // --- Fix the link on a submission that's still pending review ---
  window.toggleTaskLinkEdit = function(week, editing) {
    const input = document.getElementById(`sub-url-input-w${week}`);
    const editBtn = document.getElementById(`sub-submit-btn-w${week}-edit`);
    const saveBtn = document.getElementById(`sub-submit-btn-w${week}`);
    const cancelBtn = document.getElementById(`sub-submit-btn-w${week}-cancel`);
    const errEl = document.getElementById(`sub-url-input-w${week}-error`);
    if (!input || !editBtn || !saveBtn || !cancelBtn) return;
    if (!editing) {
      input.value = input.dataset.original ?? input.value;
      input.removeAttribute('aria-invalid');
      if (errEl) { errEl.textContent = ''; errEl.hidden = true; }
    } else {
      input.dataset.original = input.value;
    }
    input.disabled = !editing;
    editBtn.hidden = editing;
    saveBtn.hidden = !editing;
    cancelBtn.hidden = !editing;
    if (editing) { input.focus(); input.select(); }
  };

  // --- Submit a week's LinkedIn post URL for admin review (or fix a pending one) ---
  window.submitTaskForReview = async function(studentId, batchId, week, btn, isUpdate = false) {
    const input = document.getElementById(`sub-url-input-w${week}`);
    const errEl = document.getElementById(`sub-url-input-w${week}-error`);
    // Problems with the link show right under the field, not in a pop-up.
    const showFieldError = (msg) => {
      if (errEl) { errEl.textContent = msg; errEl.hidden = !msg; }
      if (input) {
        if (msg) input.setAttribute('aria-invalid', 'true'); else input.removeAttribute('aria-invalid');
        if (msg) input.focus();
      }
    };
    if (input && !input.dataset.errWired) {
      input.dataset.errWired = '1';
      input.addEventListener('input', () => showFieldError(''));
    }
    if (!studentId || !batchId) {
      showFieldError("We couldn't find your enrollment. Please refresh the page and try again.");
      return;
    }
    const url = input ? input.value.trim() : '';
    if (isUpdate && input && url === (input.dataset.original || '').trim()) {
      showFieldError("That's the same link you already submitted.");
      return;
    }
    if (!url) {
      showFieldError('Paste your LinkedIn post link first.');
      return;
    }
    const urlProblem = linkedinPostUrlProblem(url);
    if (urlProblem) {
      showFieldError(urlProblem);
      return;
    }
    showFieldError('');

    const originalText = btn.textContent;
    btn.disabled = true;
    btn.textContent = isUpdate ? 'Saving...' : 'Submitting...';
    const cancelBtn = isUpdate ? document.getElementById(`sub-submit-btn-w${week}-cancel`) : null;
    if (cancelBtn) cancelBtn.disabled = true;
    const restore = () => {
      btn.disabled = false;
      btn.textContent = originalText;
      if (cancelBtn) cancelBtn.disabled = false;
    };

    try {
      const res = await fetch(`${API}/api/students/submit-task`, {
        method: isUpdate ? 'PUT' : 'POST',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ student_id: studentId, batch_id: batchId, week, linkedin_url: url })
      });
      const resData = await res.json().catch(() => ({}));

      if (!res.ok) {
        if (res.status === 401) return sessionExpired();
        showFieldError(resData.detail || (isUpdate ? 'Could not update the link. Please try again.' : 'Could not submit for review. Please try again.'));
        restore();
        return;
      }
      if (isUpdate) {
        dashToast(`Week ${week} link updated. It's still in the review queue.`);
        const existing = window._dashData && (window._dashData.submissions || []).find(s => Number(s.week) === Number(week));
        if (existing) {
          existing.linkedin_url = url;
          renderSubmissionsList(window._dashData.submissions);
          loadAndRenderTasks(window._dashData);
        } else {
          if (input) input.dataset.original = url;
          window.toggleTaskLinkEdit(week, false);
        }
        return;
      }
      dashToast(`Week ${week} submitted. We'll review it and email you.`);

      // Update local cache and re-render both the task card and the submissions history
      if (window._dashData) {
        window._dashData.submissions = window._dashData.submissions || [];
        const existingIdx = window._dashData.submissions.findIndex(s => Number(s.week) === Number(week));
        const newSub = {
          id: resData.submission_id,
          week,
          linkedin_url: url,
          status: resData.status || 'pending',
          admin_note: null,
          feedback: resData.feedback_text || null,
          submitted_at: new Date().toISOString(),
          reviewed_at: null
        };
        if (existingIdx >= 0) window._dashData.submissions[existingIdx] = newSub;
        else window._dashData.submissions.push(newSub);

        renderSubmissionsList(window._dashData.submissions);
        loadAndRenderTasks(window._dashData);
      }
    } catch (e) {
      showFieldError("We couldn't reach SkillMe. Check your connection and try again.");
      restore();
    }
  };

  // A 401 mid-session: the token expired. Send the student back to sign in.
  function sessionExpired() {
    localStorage.removeItem('token');
    localStorage.removeItem('skillme_email');
    dashToast('Your session has expired. Please sign in again.', 'error');
    setTimeout(() => window.location.reload(), 1800);
  }

  // --- Staggered Entrance Animations ---
  function animateDashboardEntrance() {
    const delays = [
      ['dash-header-el', 0],
      ['stat-card-1', 40],
      ['stat-card-2', 80],
      ['stat-card-3', 120],
      ['stat-card-4', 160],
      ['progress-section-el', 200],
      ['guide-section-el', 240],
      ['tasks-section-el', 280],
      ['submissions-section-el', 320],
    ];

    delays.forEach(([id, delay]) => {
      const el = document.getElementById(id);
      if (el) {
        setTimeout(() => el.classList.add('visible'), delay);
      }
    });
  }

  // --- Guide: Copy to Clipboard ---
  window.copyCode = function(btn, text) {
    navigator.clipboard.writeText(text).then(() => {
      const orig = btn.textContent;
      btn.textContent = 'Copied!';
      btn.classList.add('copied');
      setTimeout(() => {
        btn.textContent = orig;
        btn.classList.remove('copied');
      }, 2000);
    }).catch(() => {
      // Fallback for older browsers
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.cssText = 'position:fixed;left:-9999px;';
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
      btn.textContent = 'Copied!';
      btn.classList.add('copied');
      setTimeout(() => {
        btn.textContent = 'Copy';
        btn.classList.remove('copied');
      }, 2000);
    });
  };

  // --- Guide: Toggle Collapse ---
  window.toggleGuide = function() {
    const body = document.getElementById('guide-body');
    const btn = document.getElementById('guide-toggle-btn');
    const text = document.getElementById('guide-toggle-text');
    if (body.classList.contains('collapsed')) {
      body.classList.remove('collapsed');
      body.style.maxHeight = body.scrollHeight + 'px';
      body.style.opacity = '1';
      btn.classList.add('expanded');
      text.textContent = 'Hide Guide';
    } else {
      body.classList.add('collapsed');
      body.style.maxHeight = null;
      body.style.opacity = null;
      btn.classList.remove('expanded');
      text.textContent = 'Show Guide';
    }
  };

  // --- Animated Number Counter ---
  function animateValue(el, start, end, duration) {
    if (start === end) return;
    const range = end - start;
    const startTime = performance.now();
    
    function update(currentTime) {
      const elapsed = currentTime - startTime;
      const progress = Math.max(0, Math.min(elapsed / duration, 1));
      const eased = 1 - Math.pow(1 - progress, 3); // ease-out cubic
      const current = Math.round(start + range * eased);
      el.textContent = current;
      if (progress < 1) requestAnimationFrame(update);
    }
    requestAnimationFrame(update);
  }

  // ─────────────────────────────────────────────────────────────
  // Credential checkout
  // The modal answers, in order, what a student weighs before paying: is this really mine
  // (their name and dates on a certificate preview), what exactly do I get, what's the upside
  // (stipend seat, fee refunded if picked), why a fee at all, what happens when I pay, and is
  // the payment safe. The pay button stays pinned so the answer is always one tap away.
  // ─────────────────────────────────────────────────────────────
  const ICON_CHECK = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>';
  const ICON_TROPHY = svgIcon(16, CRED_ICON_PATHS.trophy, 2);
  const CREDENTIAL_ITEMS = [
    ['Verified certificate', 'Recruiters can check it in seconds'],
    ['Letter of recommendation', 'For your track'],
    ['Proof-of-Work portfolio', 'Hosted for life'],
  ];

  function firstNameOf(s) {
    return String((s && (s.first_name || String(s.name || '').split(' ')[0])) || '').trim();
  }

  function credentialUrls(student, data) {
    const domain = (data && data.progress && data.progress[0] && data.progress[0].domain) || 'web-dev';
    const q = `student_id=${student.id}&batch_id=${data._batch_id}&name=${encodeURIComponent(student.name)}&domain=${encodeURIComponent(domain)}`;
    return {
      cert: `${FRONTEND}/certificate.html?${q}`,
      lor: `${FRONTEND}/lor.html?${q}`,
      portfolio: student.id ? `${FRONTEND}/portfolio.html?student_id=${student.id}` : '#',
    };
  }

  // Short date for the certificate preview, e.g. "4 Nov 2026". Same dates the real certificate prints.
  function checkoutDay(ymd) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(ymd || ''));
    if (!m) return '';
    return new Date(+m[1], +m[2] - 1, +m[3]).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  }

  // Every line here is true of what is issued (see certificate.html, lor.html, portfolio.js,
  // refunds.html). Trust comes from being specific, so no line promises more than the product does.
  function renderPaymentModal(student, data) {
    const body = document.getElementById('payment-modal-body');
    if (!body) return;
    const s = student || {};
    const summary = (data && data.summary) || {};
    const done = summary.completed_tasks || 0;
    const total = summary.total_tasks || 4;
    const completed = done >= 3;
    const first = escHtml(firstNameOf(s) || 'You');
    const track = describeDomain((data.progress && data.progress[0] && data.progress[0].domain) || s.domain).label;
    const price = escHtml(certPriceLabel());
    const dd = s.doc_dates || {};
    const period = dd.start_date && dd.end_date ? `${checkoutDay(dd.start_date)} – ${checkoutDay(dd.end_date)}` : '';
    const ICON_QR = svgIcon(28, '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3h-3zM20 14v.01M14 20h.01M17 20h4v-3"/>', 1.6);

    const items = [
      { icon: 'award', title: 'Verified certificate',
        text: 'PDF with your own certificate ID and a QR code. Add it to LinkedIn in one click.',
        extra: ` <button type="button" class="link-btn checkout-proof" aria-expanded="false" aria-controls="recruiter-view" onclick="toggleRecruiterView(this)">See what a recruiter sees</button>` },
      { icon: 'file', title: 'Letter of recommendation',
        text: 'Signed by Saksham Verma, Founder. Lists the skills of your track. PDF.' },
      { icon: 'globe', title: 'Proof-of-work portfolio',
        text: 'A public page with your approved weekly work. One link to send to any recruiter.' },
    ];

    body.innerHTML = `
      <div class="checkout-hero">
        <div class="cert-preview" role="img" aria-label="Preview of your certificate, issued to ${escHtml(s.name || '')}">
          <div class="cert-preview-top">
            <span class="cert-preview-brand">SkillMe</span>
            <span class="cert-preview-seal">${ICON_CHECK}Verified</span>
          </div>
          <div class="cert-preview-kicker">Certificate of Achievement</div>
          <div class="cert-preview-name">${escHtml(s.name || '')}</div>
          <div class="cert-preview-track">${escHtml(track)} Internship · 4 weeks</div>
          ${period ? `<div class="cert-preview-dates">${escHtml(period)}</div>` : ''}
          <div class="cert-preview-foot">
            <div class="cert-preview-sign"><span class="cert-preview-sig">Saksham Verma</span><span>Founder, SkillMe</span></div>
            <div class="cert-preview-qr">${ICON_QR}<span>SM-••••-••••</span></div>
          </div>
        </div>
      </div>

      <div class="checkout-main">
        <p class="checkout-eyebrow tone-ok">${ICON_CHECK}${completed ? `${done} of ${total} weeks approved by reviewers` : 'Priority request approved'}</p>
        <h2 class="checkout-title" id="payment-modal-title" tabindex="-1">${completed ? `${first}, you've earned this.` : `${first}, your credentials are ready.`}</h2>
        <p class="checkout-sub">The internship was free. One payment issues all three documents in your name, and anyone can verify them, for life.</p>

        <p class="checkout-section">You get, the moment you pay</p>
        <ul class="checkout-includes">
          ${items.map((it, i) => `<li><span class="checkout-icon">${credIcon(it.icon, 18)}</span><div><strong>${it.title}</strong><span>${it.text}${it.extra || ''}</span>${i === 0 ? recruiterViewHtml(s.name, track) : ''}</div></li>`).join('')}
        </ul>

        <div class="checkout-stipend">
          <span class="checkout-icon is-accent">${credIcon('trophy', 18)}</span>
          <div>
            <strong>A seat in the stipend of up to $100 a month</strong>
            <span>8–10 interns are picked on ${escHtml(nextStipendDate())}, on the quality of their approved work.</span>
            <span class="checkout-refund">${credIcon('shield', 14)}Picked? We refund this fee in full.</span>
          </div>
        </div>

        <p class="checkout-why"><strong>Why is there a fee?</strong> The internship stays free. This one-time fee keeps fake and duplicate accounts out of the stipend, so only real interns compete.</p>

        <ol class="checkout-steps" aria-label="What happens when you pay">
          <li><span>1</span>Pay securely with Razorpay</li>
          <li><span>2</span>Issued instantly, right here</li>
          <li><span>3</span>Email with your ID and links</li>
        </ol>
      </div>

      <div class="checkout-footer">
        <button id="modal-pay-btn" class="cert-btn cert-btn-primary cert-btn-block checkout-cta">Issue my credentials · ${price}</button>
        <p class="checkout-once">One-time · no subscription · yours for life</p>
        ${payMethodsHtml(false)}
      </div>
      <div class="checkout-after">
        ${payTipHtml()}
        <ul class="checkout-trust">
          <li>${credIcon('lock', 14)}Payments by Razorpay</li>
          <li>${credIcon('check', 14)}Verify at skill-me-intern.in/verify</li>
          <li>${credIcon('shield', 14)}Udyam-registered with the Govt. of India</li>
        </ul>
        <div class="checkout-discount">
          <button type="button" class="link-btn" id="discount-toggle" aria-expanded="false" aria-controls="discount-code-milestone">Have a discount code?</button>
          <input type="text" id="discount-code-milestone" aria-label="Discount code" class="dash-input dash-input--center" placeholder="Enter your discount code" hidden>
        </div>
        <p class="checkout-legal">Issued the moment you pay, so the fee is <a href="/refunds" target="_blank" rel="noopener">non-refundable</a>, except for stipend winners, who get it back in full.</p>
      </div>`;

    const toggle = document.getElementById('discount-toggle');
    const code = document.getElementById('discount-code-milestone');
    if (toggle && code) toggle.onclick = () => {
      code.hidden = false;
      toggle.hidden = true;
      toggle.setAttribute("aria-expanded", "true");
      code.focus();
    };
    const payBtn = document.getElementById('modal-pay-btn');
    if (payBtn) payBtn.onclick = () => {
      trackCred('cred_pay_clicked');
      window.initiatePayment(s.id, data._batch_id);
    };
    syncPayRegionUI();
  }

  // What a recruiter sees on the public verify page, with the student's own name.
  // A labelled preview inside the dashboard. The public verify page only ever shows real certificates.
  function recruiterViewHtml(name, track) {
    return `
      <div class="recruiter-view" id="recruiter-view" hidden>
        <p class="recruiter-view-label">Preview of the public verify page</p>
        <div class="recruiter-view-card">
          <div class="recruiter-view-head">${credIcon('check', 16)}<strong>Certificate verified</strong><span>Valid</span></div>
          <dl>
            <div><dt>Issued to</dt><dd>${escHtml(name || '')}</dd></div>
            <div><dt>Track</dt><dd>${escHtml(track)} Internship</dd></div>
            <div><dt>Status</dt><dd>Completed</dd></div>
            <div><dt>Duration</dt><dd>4 weeks · Remote</dd></div>
            <div><dt>Certificate ID</dt><dd>Assigned when issued</dd></div>
          </dl>
        </div>
        <p class="recruiter-view-foot">They type your ID at skill-me-intern.in/verify or scan the QR code. No calls, no emails.</p>
      </div>`;
  }

  window.toggleRecruiterView = function(btn) {
    const panel = document.getElementById('recruiter-view');
    if (!panel) return;
    const open = panel.hidden;
    panel.hidden = !open;
    btn.setAttribute('aria-expanded', String(open));
    btn.textContent = open ? 'Hide preview' : 'See what a recruiter sees';
  };

  window.closePaymentModal = function() {
    const modal = document.getElementById('payment-modal');
    if (modal && modal.classList.contains('active')) {
      modal.classList.remove('active');
      setTimeout(() => modal.style.display = 'none', 400); // match transition duration
      modalClosed();
    }
  };

  window.showPaymentModal = function(student, data) {
    const modal = document.getElementById('payment-modal');
    // Only students who have unlocked their credentials ever see the payment step (and price).
    const summary = (data && data.summary) || {};
    const eligible = (summary.completion_pct || 0) >= PAYMENT_UNLOCK_PCT || summary.payment_unlocked || urlParams.get('preview');
    if (!eligible || !modal) return;
    if (credPayState === 'paid') { // already issued: take them to their documents instead
      if (typeof window.dashShowPanel === 'function') window.dashShowPanel('panel-credentials');
      return;
    }
    renderPaymentModal(student, data);
    modal.style.display = 'flex';
    void modal.offsetWidth; // force reflow so the transition runs
    modal.classList.add('active');
    const card = modal.querySelector('.payment-modal-card');
    if (card) card.scrollTop = 0;
    modalOpened(modal);
    trackCred('cred_checkout_opened');
  };

  // After payment the checkout turns into a celebration that hands the student straight to the
  // stipend seat, with the certificate ID they need right there to copy. The moment they're
  // happiest is the moment they're most likely to take the next step.
  function showPaymentIssued(certId) {
    const modal = document.getElementById('payment-modal');
    const body = document.getElementById('payment-modal-body');
    const student = window._dashStudent || {}, data = window._dashData || {};
    if (!modal || !body) { dashToast('Payment confirmed. Your certificate is ready.'); return; }
    const urls = credentialUrls(student, data);
    const first = escHtml(firstNameOf(student));
    const id = escHtml(certId || '');
    body.innerHTML = `
      <div class="issued">
        <div class="stipend-check issued-check" aria-hidden="true">
          <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>
        </div>
        <p class="checkout-eyebrow tone-ok">Payment confirmed</p>
        <h2 class="checkout-title" id="payment-modal-title" tabindex="-1">Your credentials are issued${first ? `, ${first}` : ''}</h2>
        <p class="checkout-sub">Your certificate, letter of recommendation and portfolio are issued and on record. Anyone can verify them with your certificate ID.</p>
        ${id ? `
        <div class="issued-id">
          <span class="issued-id-label">Your certificate ID</span>
          <code id="issued-cert-id">${id}</code>
          <button type="button" class="cert-btn cert-btn-secondary issued-copy" onclick="copyIssuedId(this)">Copy</button>
        </div>` : ''}
        <div class="issued-next">
          <strong>Last step: take your stipend seat</strong>
          <p>Your certificate makes you eligible for the stipend of up to $100 a month. Confirm your seat in one click. 8–10 interns are picked on ${escHtml(nextStipendDate())}.</p>
        </div>
        <button type="button" class="cert-btn cert-btn-primary cert-btn-block checkout-cta" onclick="issuedToStipend()">Confirm my stipend seat</button>
        <div class="issued-links">
          <a href="${urls.cert}" target="_blank" rel="noopener">View certificate ↗</a>
          <a href="${urls.lor}" target="_blank" rel="noopener">View LOR ↗</a>
          ${urls.portfolio !== '#' ? `<a href="${urls.portfolio}" target="_blank" rel="noopener">Portfolio ↗</a>` : ''}
        </div>
      </div>`;
    if (!modal.classList.contains('active')) {
      modal.style.display = 'flex';
      void modal.offsetWidth;
      modal.classList.add('active');
    }
    const card = modal.querySelector('.payment-modal-card');
    if (card) card.scrollTop = 0;
    const issued = body.querySelector('.issued');
    if (issued) issued.classList.add('is-celebrating');
    const title = document.getElementById('payment-modal-title');
    if (title) title.focus({ preventScroll: true });
  }

  window.copyIssuedId = async function(btn) {
    const code = document.getElementById('issued-cert-id');
    if (!code) return;
    try {
      await navigator.clipboard.writeText(code.textContent.trim());
      btn.textContent = 'Copied';
      setTimeout(() => { btn.textContent = 'Copy'; }, 1800);
    } catch (e) { // no clipboard access: select the text so the student can copy it themselves
      const range = document.createRange();
      range.selectNodeContents(code);
      const sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
    }
  };

  window.issuedToStipend = function() {
    window.closePaymentModal();
    setTimeout(() => window.openStipendModal(), 420);
  };

  // Developer preview only: the success screen without a real payment.
  window.previewPaymentIssued = function() {
    if (!urlParams.get('preview')) return;
    showPaymentIssued('SM-A1B2-C3D4-E5F6');
  };

  // Credentials tab, eligible but unpaid: a compact claim card that opens the checkout.
  function renderPaymentBanner(certSection, student, data) {
    const first = escHtml(firstNameOf(student));
    const sum = (data && data.summary) || {};
    certSection.style.display = 'block';
    certSection.innerHTML = `
      <div class="claim-card" id="payment-banner">
        <div class="claim-main">
          <p class="claim-kicker">${sum.completed_tasks >= 3 ? `${sum.completed_tasks} of ${sum.total_tasks || 4} weeks approved` : 'Priority request approved'}</p>
          <h3 class="claim-title">Your credentials are ready${first ? `, ${first}` : ''}</h3>
          <p class="claim-sub">You've done the work. Issue your verified certificate, letter of recommendation and lifetime portfolio. Your certificate also gives you a seat in the stipend round, with the next winners picked on ${escHtml(nextStipendDate())}.</p>
          <ul class="claim-list">
            ${CREDENTIAL_ITEMS.map(([t]) => `<li>${ICON_CHECK}${t}</li>`).join('')}
            <li class="is-stipend">${ICON_TROPHY}Stipend seat</li>
          </ul>
          ${fairNoteHtml()}
        </div>
        <div class="claim-side">
          <div class="claim-price">${escHtml(certPriceLabel())}</div>
          <div class="claim-price-sub">One-time · no subscription</div>
          <button type="button" class="cert-btn cert-btn-primary cert-btn-block" id="claim-btn" onclick="showPaymentModal(window._dashStudent, window._dashData)">Issue my credentials</button>
          <button type="button" class="link-btn claim-why" onclick="showPaymentModal(window._dashStudent, window._dashData)">See what's included</button>
        </div>
      </div>`;
  }

  function renderCertReady(certSection, student, data) {
    if (credPayState !== 'paid') { credPayState = 'paid'; renderJourney(data, lastTasks); }
    // A paid student holds an issued certificate, so they can enter the stipend round.
    if (student) student.stipend = Object.assign({ entered: false, entry: null }, student.stipend, { eligible: true });
    const urls = credentialUrls(student, data);
    const certUrl = urls.cert, lorUrl = urls.lor, portfolioUrl = urls.portfolio;

    // ── Credential quick-strip (above banner) ─────────────────────────────────
    const credStrip = document.getElementById('cred-strip');
    if (credStrip) {
      credStrip.className = 'cred-strip visible';
      credStrip.innerHTML = `
        <a href="${certUrl}" target="_blank" class="cred-pill">
          <div class="cred-pill-icon">${credIcon('award', 18)}</div>
          <div class="cred-pill-text">
            <div class="cred-pill-label">Certificate</div>
            <div class="cred-pill-name">View &amp; Download</div>
          </div>
          <svg class="cred-pill-arrow" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12h14M12 5l7 7-7 7"/></svg>
        </a>
        <a href="${lorUrl}" target="_blank" class="cred-pill">
          <div class="cred-pill-icon tone-info">${credIcon('file', 18)}</div>
          <div class="cred-pill-text">
            <div class="cred-pill-label">Letter of Recommendation</div>
            <div class="cred-pill-name">View LOR</div>
          </div>
          <svg class="cred-pill-arrow" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12h14M12 5l7 7-7 7"/></svg>
        </a>
        <a href="${portfolioUrl}" target="${portfolioUrl !== '#' ? '_blank' : '_self'}" class="cred-pill${portfolioUrl === '#' ? ' is-disabled' : ''}">
          <div class="cred-pill-icon tone-ok">${credIcon('globe', 18)}</div>
          <div class="cred-pill-text">
            <div class="cred-pill-label">Proof of Work</div>
            <div class="cred-pill-name">Public Portfolio</div>
          </div>
          <svg class="cred-pill-arrow" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12h14M12 5l7 7-7 7"/></svg>
        </a>
      `;
    }

    // ── Certificate banner + stipend seat ─────────────────────────────────────
    certSection.style.display = 'block';
    certSection.innerHTML = `
      <div class="cert-banner">
        <div class="cert-banner-glow"></div>
        <div class="cert-banner-content">
          <div class="cert-banner-icon">${credIcon('trophy', 26)}</div>
          <div class="cert-banner-text">
            <div class="cert-banner-title">Your credentials are ready</div>
            <div class="cert-banner-sub">Payment confirmed. View, download and share them anywhere.</div>
          </div>
          <div class="cert-banner-actions">
            <a href="${certUrl}" target="_blank" class="cert-btn cert-btn-primary">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" width="15" height="15">
                <rect x="8" y="2" width="8" height="4" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/>
                <polyline points="9 12 11 14 15 10"/>
              </svg>
              View Certificate
            </a>
            <a href="${lorUrl}" target="_blank" class="cert-btn cert-btn-secondary">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" width="15" height="15">
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline>
              </svg>
              View LOR
            </a>
            ${portfolioUrl !== '#' ? `<a href="${portfolioUrl}" target="_blank" class="cert-btn cert-btn-secondary">Portfolio ↗</a>` : ''}
          </div>
        </div>
      </div>
      <div id="dates-card-slot"></div>
      <div id="stipend-card-slot"></div>`;

    renderDatesCard(student);
    renderStipendCard(student);
    renderStipendHome(student, 'paid');
  }

  // ─────────────────────────────────────────────────────────────
  // Internship dates on the documents (backend: services/doc_dates_service.py)
  // Offer letter = joining date; certificate and LOR = joining date to exactly one month
  // later (may be in the future). A certificate holder may move the joining date earlier,
  // down to one month before the day their certificate was issued.
  // ─────────────────────────────────────────────────────────────
  function ymdToDate(ymd) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(ymd || ''));
    return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null;
  }
  function plusOneMonth(ymd) {
    const d = ymdToDate(ymd);
    if (!d) return null;
    const last = new Date(d.getFullYear(), d.getMonth() + 2, 0).getDate();
    return new Date(d.getFullYear(), d.getMonth() + 1, Math.min(d.getDate(), last));
  }
  function fmtDay(d) {
    if (typeof d === 'string') d = ymdToDate(d);
    return d ? d.toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' }) : '—';
  }

  function renderDatesCard(student, note) {
    const slot = document.getElementById('dates-card-slot');
    if (!slot) return;
    const dd = student && student.doc_dates;
    if (!dd || !dd.start_date) { slot.innerHTML = ''; return; }
    const today = new Date(); today.setHours(0, 0, 0, 0);
    const endsLater = ymdToDate(dd.end_date) > today;
    slot.innerHTML = `
      <section class="name-card dates-card" aria-labelledby="dates-card-title">
        <div class="name-card-head">
          <span class="name-card-icon" aria-hidden="true">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>
          </span>
          <div class="name-card-heading">
            <h3 class="name-card-title" id="dates-card-title">Internship dates on your documents</h3>
            <p class="name-card-sub">Your offer letter shows your joining date. Your certificate and LOR cover exactly one month from it.</p>
          </div>
        </div>
        <div class="name-card-step" id="dates-card-view">
          <div class="name-plate">
            <span class="name-plate-label">Offer letter · joining date</span>
            <span class="name-plate-value">${escHtml(fmtDay(dd.start_date))}</span>
          </div>
          <div class="name-plate dates-plate-gap">
            <span class="name-plate-label">Certificate &amp; LOR · internship period</span>
            <span class="name-plate-value">${escHtml(fmtDay(dd.start_date))} – ${escHtml(fmtDay(dd.end_date))}</span>
          </div>
          ${note ? `<p class="name-impact" role="status"><strong>Saved.</strong> ${escHtml(note)}</p>` : ''}
          ${dd.can_edit ? `
          <p class="name-impact">${endsLater
            ? 'Your completion date is in the future. If you want it on or before the day your certificate was issued, move your joining date earlier.'
            : `You can move your joining date to any day from ${escHtml(fmtDay(dd.min_start))} to ${escHtml(fmtDay(dd.max_start))}.`}</p>
          <div class="name-card-actions">
            <button type="button" class="cert-btn cert-btn-secondary" id="dates-edit-btn">Change joining date</button>
          </div>` : ''}
        </div>
        ${dd.can_edit ? `
        <form class="name-card-step" id="dates-card-form" hidden novalidate>
          <label class="name-field">
            <span>New joining date</span>
            <input type="date" class="dash-input" id="dates-input" min="${escHtml(dd.min_start)}" max="${escHtml(dd.max_start)}" value="${escHtml(dd.start_date)}" required>
          </label>
          <div class="name-preview" aria-live="polite">
            <span class="name-preview-label">Certificate &amp; LOR will show</span>
            <span class="name-preview-value" id="dates-preview">—</span>
          </div>
          <p class="name-impact">Pick any day from <strong>${escHtml(fmtDay(dd.min_start))}</strong> to <strong>${escHtml(fmtDay(dd.max_start))}</strong>.
            ${dd.min_start < dd.max_start ? `Choosing ${escHtml(fmtDay(dd.min_start))} makes your internship end on ${escHtml(fmtDay(plusOneMonth(dd.min_start)))}, the day your certificate was issued.` : ''}
            Your offer letter, certificate and LOR all update together. Your certificate ID stays the same.</p>
          <p class="name-card-error" id="dates-error" role="alert"></p>
          <div class="name-card-actions">
            <button type="button" class="cert-btn cert-btn-secondary" id="dates-cancel-btn">Cancel</button>
            <button type="submit" class="cert-btn cert-btn-primary" id="dates-save-btn">Save dates</button>
          </div>
        </form>` : ''}
      </section>`;
    if (!dd.can_edit) return;

    const view = document.getElementById('dates-card-view');
    const form = document.getElementById('dates-card-form');
    const input = document.getElementById('dates-input');
    const preview = document.getElementById('dates-preview');
    const errEl = document.getElementById('dates-error');
    const saveBtn = document.getElementById('dates-save-btn');
    const valid = v => /^\d{4}-\d{2}-\d{2}$/.test(v) && v >= dd.min_start && v <= dd.max_start;
    const update = () => {
      const v = input.value;
      preview.textContent = valid(v) ? `${fmtDay(v)} – ${fmtDay(plusOneMonth(v))}` : '—';
      saveBtn.disabled = !valid(v) || v === dd.start_date;
      errEl.textContent = v && !valid(v) ? `Pick a day from ${fmtDay(dd.min_start)} to ${fmtDay(dd.max_start)}.` : '';
    };
    input.addEventListener('input', update);
    document.getElementById('dates-edit-btn').addEventListener('click', () => {
      view.hidden = true; form.hidden = false; update(); input.focus();
    });
    document.getElementById('dates-cancel-btn').addEventListener('click', () => renderDatesCard(student));
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      if (!valid(input.value)) return update();
      saveBtn.disabled = true;
      saveBtn.textContent = 'Saving…';
      try {
        const res = await fetch(`${API}/api/students/start-date`, {
          method: 'PUT',
          headers: authHeaders({ 'Content-Type': 'application/json' }),
          body: JSON.stringify({ student_id: student.id, start_date: input.value }),
        });
        const body = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(body.detail || 'Could not save your dates. Please try again.');
        student.doc_dates = body;
        renderDatesCard(student, 'Your offer letter, certificate and LOR now show the new dates.');
      } catch (err) {
        errEl.textContent = err.message;
        saveBtn.disabled = false;
        saveBtn.textContent = 'Save dates';
      }
    });
  }

  // ─────────────────────────────────────────────────────────────
  // Top-performer stipend seat
  // A seat is confirmed by typing the ID of the student's own certificate (one per person,
  // enforced by POST /api/students/stipend/enter). Typing the ID is deliberate: a small act
  // of commitment that makes the seat feel claimed rather than handed out.
  // ─────────────────────────────────────────────────────────────
  function stipendState(student) {
    return (student && student.stipend) || { eligible: false, entered: false, entry: null };
  }

  function formatEntryDate(v) {
    if (!v) return '';
    const str = String(v);
    const d = new Date(str.replace(' ', 'T') + (/[zZ]$|[+-]\d\d:?\d\d$/.test(str) ? '' : 'Z'));
    return isNaN(d) ? '' : d.toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' });
  }

  function renderStipendCard(student) {
    const slot = document.getElementById('stipend-card-slot');
    if (!slot) return;
    const st = stipendState(student);
    const figure = '<div class="stipend-card-figure" aria-hidden="true"><span>Up to</span><strong>$100</strong><span>a month</span></div>';
    if (st.entered && st.entry) {
      const when = formatEntryDate(st.entry.entered_at);
      slot.innerHTML = `
        <section class="stipend-card" data-state="entered" aria-label="Top-performer stipend">
          ${figure}
          <div class="stipend-card-copy">
            <p class="stipend-card-status tone-ok">${ICON_CHECK}Seat confirmed</p>
            <h3>You're in the stipend round</h3>
            <p>Entered${when ? ` on ${escHtml(when)}` : ''} with certificate <code>${escHtml(st.entry.cert_id)}</code>. 8–10 interns are picked on the 3rd of every month; the next round is on ${escHtml(nextStipendDate())}. If you're picked, we'll email you.</p>
            ${fairNoteHtml('Every seat belongs to a verified certificate holder, one per intern. No fake or duplicate entries.')}
          </div>
        </section>`;
      return;
    }
    slot.innerHTML = `
      <section class="stipend-card" data-state="open" aria-label="Top-performer stipend">
        ${figure}
        <div class="stipend-card-copy">
          <p class="stipend-card-status">Seat not confirmed yet</p>
          <h3>Confirm your stipend seat</h3>
          <p>Your certificate makes you eligible. Only 8–10 interns are picked each month, and the next round is on ${escHtml(nextStipendDate())}. Enter your certificate ID to take your seat.</p>
          ${fairNoteHtml()}
        </div>
        <button type="button" class="cert-btn cert-btn-primary stipend-card-btn" onclick="openStipendModal()">Confirm my seat</button>
      </section>`;
  }

  // Overview card. mode: 'locked' (still working) | 'payable' (can issue credentials) | 'paid'
  function renderStipendHome(student, mode) {
    const card = document.getElementById('perf-card');
    if (!card) return;
    const status = document.getElementById('perf-status');
    const text = document.getElementById('perf-text');
    const btn = document.getElementById('perf-btn');
    const label = document.getElementById('perf-btn-label');
    const st = stipendState(student);
    let state, s, t, l, go;
    if (mode === 'paid' && st.entered) {
      state = 'entered'; s = 'Seat confirmed'; l = 'View my seat';
      t = `You're in the stipend round. 8–10 interns are picked on the 3rd of every month; the next round is on ${nextStipendDate()}. If you're picked, we'll email you.`;
      go = () => window.dashShowPanel('panel-credentials');
    } else if (mode === 'paid') {
      state = 'open'; s = 'Your seat is waiting'; l = 'Confirm my seat';
      t = `Your certificate makes you eligible. Enter its ID to take your seat. 8–10 interns are picked on the 3rd of every month.`;
      go = () => window.openStipendModal();
    } else if (mode === 'payable') {
      state = 'payable'; s = 'One step away'; l = 'Issue my credentials';
      t = "You've done the work. Issue your verified certificate to unlock your seat in the stipend round. The nominal fee keeps fake and duplicate entries out, so you compete only with genuine interns.";
      go = () => window.showPaymentModal(window._dashStudent, window._dashData);
    } else {
      return; // keep the static "finish your internship" copy from dashboard.html
    }
    card.dataset.state = state;
    if (status) status.textContent = s;
    if (text) text.textContent = t;
    if (label) label.textContent = l;
    if (btn) btn.onclick = go;
  }

  window.openStipendModal = function() {
    const student = window._dashStudent, data = window._dashData;
    const modal = document.getElementById('stipend-modal');
    if (!modal || !student || !data) return;
    const st = stipendState(student);
    if (!st.eligible && !urlParams.get('preview')) {
      window.dashShowPanel('panel-credentials');
      return;
    }
    const form = document.getElementById('stipend-form');
    const cert = st.certificate || {};
    const domain = cert.domain || (data.progress && data.progress[0] && data.progress[0].domain) || student.domain;
    document.getElementById('stipend-linked-name').textContent = student.name || 'Your certificate';
    document.getElementById('stipend-linked-meta').textContent = `${describeDomain(domain).label} Internship`;
    document.getElementById('stipend-linked-id').textContent =
      cert.cert_id || (urlParams.get('preview') ? 'SM-A1B2-C3D4-E5F6' : 'Certificate linked');
    modal.style.display = 'flex';
    void modal.offsetWidth;
    modal.classList.add('active');
    modalOpened(modal);
    if (st.entered && st.entry) {
      showStipendDone(st.entry, true);
      return;
    }
    trackCred('stipend_form_opened');
    form.hidden = false;
    document.getElementById('stipend-done').hidden = true;
    document.getElementById('stipend-error').textContent = '';
    document.getElementById('stipend-submit-btn').disabled = false;
  };

  window.closeStipendModal = function() {
    const modal = document.getElementById('stipend-modal');
    if (modal && modal.classList.contains('active')) {
      modal.classList.remove('active');
      setTimeout(() => modal.style.display = 'none', 400);
      modalClosed();
    }
  };

  function showStipendDone(entry, already) {
    const form = document.getElementById('stipend-form');
    const done = document.getElementById('stipend-done');
    const title = document.getElementById('stipend-done-title');
    const email = (window._dashData && window._dashData._email) || (window._dashStudent && window._dashStudent.email) || '';
    const since = formatEntryDate(entry.entered_at);
    document.getElementById('stipend-done-cert').textContent = entry.cert_id || '—';
    title.textContent = already ? 'Your seat is already confirmed' : 'Your seat is confirmed';
    document.getElementById('stipend-done-sub').innerHTML = already
      ? `Each intern can enter once, and yours is locked in${since ? ` since ${escHtml(since)}` : ''}.`
      : `We've sent a confirmation to <strong>${escHtml(email)}</strong>.`;
    form.hidden = true;
    done.hidden = false;
    done.classList.remove('is-celebrating'); void done.offsetWidth; done.classList.add('is-celebrating');
    title.focus({ preventScroll: true });
  }

  function stipendEntered(entry) {
    const student = window._dashStudent;
    if (student) student.stipend = { eligible: true, entered: true, entry };
    renderStipendCard(student);
    renderStipendHome(student, 'paid');
  }

  window.submitStipendEntry = async function(e) {
    if (e) e.preventDefault();
    const btn = document.getElementById('stipend-submit-btn');
    const err = document.getElementById('stipend-error');
    if (!btn || btn.disabled) return;
    btn.disabled = true;
    btn.textContent = 'Confirming…';
    err.textContent = '';
    const fail = (msg) => {
      err.textContent = msg;
      btn.disabled = false;
      btn.textContent = 'Confirm my seat';
    };
    if (urlParams.get('preview')) { // mock student: show the success state without the backend
      const entry = { cert_id: 'SM-A1B2-C3D4-E5F6', entered_at: new Date().toISOString() };
      stipendEntered(entry);
      showStipendDone(entry, false);
      btn.textContent = 'Confirm my seat';
      return;
    }
    try {
      const res = await fetch(`${API}/api/students/stipend/enter`, {
        method: 'POST',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: '{}',
      });
      const body = await res.json().catch(() => ({}));
      if (res.status === 401) return sessionExpired();
      if (res.ok || (res.status === 409 && body.entry)) {
        stipendEntered(body.entry);
        showStipendDone(body.entry, res.status === 409);
        btn.textContent = 'Confirm my seat';
        return;
      }
      fail(body.detail || "We couldn't confirm your seat. Please try again.");
    } catch (ex) {
      fail("We couldn't reach SkillMe. Check your connection and try again.");
    }
  };

  // ─────────────────────────────────────────────────────────────
  // ⚡ Urgent (24h) Processing Request Panel
  // ─────────────────────────────────────────────────────────────
  async function loadUrgentRequestPanel(student, data, pct, paymentUnlocked) {
    const content = document.getElementById('urgent-request-content');
    if (!content) return;
    const urgentCard = document.getElementById('urgent-card');

    if (pct >= PAYMENT_UNLOCK_PCT) {
      // Credentials are claimable directly — no need to offer priority processing.
      if (urgentCard) urgentCard.hidden = true;
      content.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon tone-ok">
            <svg width="28" height="28" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8"><path d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"/></svg>
          </div>
          <h3>Not Needed</h3>
          <p>You're at ${pct}% completion — you can claim your credentials directly, no request required.</p>
        </div>`;
      return;
    }

    if (paymentUnlocked) {
      content.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon tone-ok">
            <svg width="28" height="28" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8"><path d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"/></svg>
          </div>
          <h3>Approved</h3>
          <p>Your priority request was approved — you can now claim your credentials above.</p>
        </div>`;
      return;
    }

    if (!student.id || !data._batch_id) {
      content.innerHTML = `<div class="empty-state"><p>Missing enrollment info. Please refresh the page.</p></div>`;
      return;
    }

    try {
      const res = await fetch(`${API}/api/students/urgent-request/status/${student.id}/${data._batch_id}`, { headers: authHeaders() });
      const resData = await res.json().catch(() => ({}));
      renderUrgentRequestState(student, data, resData.request || null);
    } catch (e) {
      content.innerHTML = `<div class="empty-state"><p>Could not load request status. Please try again later.</p></div>`;
    }
  }

  function renderUrgentRequestState(student, data, request) {
    const content = document.getElementById('urgent-request-content');
    if (!content) return;

    const urgentCard = document.getElementById('urgent-card');
    if (urgentCard && request) urgentCard.open = true;

    if (!request) {
      content.innerHTML = `
        <div class="urgent-panel">
          <p class="urgent-intro">Haven't reached 3 approvals yet but need your Certificate, LOR or Portfolio urgently? Tell us what you need and our team will process it within 24 hours.</p>
          <div class="urgent-form">
            <div class="urgent-options" role="radiogroup" aria-label="What do you need processed?">
              <label class="urgent-option"><input type="radio" name="urgent-request-type" value="certificate" checked> Certificate</label>
              <label class="urgent-option"><input type="radio" name="urgent-request-type" value="lor"> Letter of Recommendation</label>
              <label class="urgent-option"><input type="radio" name="urgent-request-type" value="portfolio"> Portfolio</label>
              <label class="urgent-option"><input type="radio" name="urgent-request-type" value="all"> All three</label>
            </div>
            <textarea id="urgent-request-note" data-lenis-prevent class="dash-input" placeholder="Optional note for the admin team..." rows="3"></textarea>
            <button id="urgent-request-submit-btn" class="cert-btn cert-btn-primary" onclick="window.submitUrgentRequest()">
              Request Priority Processing
            </button>
          </div>
        </div>`;
      return;
    }

    if (request.status === 'pending') {
      content.innerHTML = `
        <div class="urgent-panel">
          <div class="guide-header">
            <div class="guide-header-icon">${credIcon('clock')}</div>
            <h2>Request submitted</h2>
          </div>
          <p class="guide-subtitle">Our team will process your <strong>${request.request_type}</strong> request within 24 hours.</p>
          <p class="urgent-meta">Submitted ${new Date(request.created_at).toLocaleString()}</p>
          ${request.note ? `<p class="urgent-meta"><strong>Your note:</strong> ${escHtml(request.note)}</p>` : ''}
        </div>`;
      return;
    }

    const statusLabel = request.status === 'fulfilled' ? 'Fulfilled' : 'Not approved';
    content.innerHTML = `
      <div class="urgent-panel">
        <div class="guide-header">
          <div class="guide-header-icon ${request.status === 'fulfilled' ? 'tone-ok' : 'tone-danger'}">${credIcon(request.status === 'fulfilled' ? 'check' : 'x')}</div>
          <h2>${statusLabel}</h2>
        </div>
        <p class="guide-subtitle">Your <strong>${request.request_type}</strong> request was ${request.status} on ${request.resolved_at ? new Date(request.resolved_at).toLocaleString() : ''}.</p>
        ${request.admin_note ? `<p class="urgent-meta"><strong>Admin note:</strong> ${escHtml(request.admin_note)}</p>` : ''}
      </div>`;
  }

  window.submitUrgentRequest = async function() {
    const btn = document.getElementById('urgent-request-submit-btn');
    const student = window._dashStudent;
    const data = window._dashData;
    if (!student || !data || !student.id || !data._batch_id) {
      dashToast('Your dashboard is still loading. Please refresh the page.', 'error');
      return;
    }

    const typeInput = document.querySelector('input[name="urgent-request-type"]:checked');
    const requestType = typeInput ? typeInput.value : 'certificate';
    const noteInput = document.getElementById('urgent-request-note');
    const note = noteInput ? noteInput.value.trim() : '';

    if (btn) { btn.disabled = true; btn.textContent = 'Submitting...'; }

    try {
      const res = await fetch(`${API}/api/students/urgent-request`, {
        method: 'POST',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ student_id: student.id, batch_id: data._batch_id, request_type: requestType, note: note || null })
      });
      const resData = await res.json().catch(() => ({}));

      if (!res.ok) {
        if (res.status === 401) return sessionExpired();
        dashToast(resData.detail || 'Could not submit request. Please try again.', 'error');
        if (btn) { btn.disabled = false; btn.textContent = 'Request Priority Processing'; }
        return;
      }
      dashToast('Request sent. We\'ll review it within 24 hours.');

      renderUrgentRequestState(student, data, {
        request_type: requestType,
        note: note || null,
        status: 'pending',
        admin_note: null,
        created_at: new Date().toISOString(),
        resolved_at: null
      });
    } catch (e) {
      dashToast("We couldn't reach SkillMe. Check your connection and try again.", 'error');
      if (btn) { btn.disabled = false; btn.textContent = 'Request Priority Processing'; }
    }
  };

  // Exposed globally so the onclick in the banner HTML can call it
  window.initiatePayment = async function(studentId, batchId) {
      const btn = document.getElementById('pay-btn');
      const modalBtn = document.getElementById('modal-pay-btn');
      const discountInputBanner = document.getElementById('discount-code');
      const discountInputMilestone = document.getElementById('discount-code-milestone');
      const discountCode = (discountInputBanner && discountInputBanner.value.trim()) || (discountInputMilestone && discountInputMilestone.value.trim()) || null;
      
      const PAY_LABEL = `Issue my credentials · ${certPriceLabel()}`;
      const resetPayButtons = () => {
        if (btn) { btn.disabled = false; btn.textContent = PAY_LABEL; }
        if (modalBtn) { modalBtn.disabled = false; modalBtn.textContent = PAY_LABEL; }
      };
      // Charged but not confirmed: keep this on screen (not a pop-up) with what support needs.
      const showPaymentProblem = (title, paymentId) => {
        window.closePaymentModal();
        const certSection = document.getElementById('cert-section');
        if (!certSection) return dashToast(title, 'error');
        certSection.style.display = 'block';
        certSection.innerHTML = `<div class="cert-status-error" role="alert">
            <p><strong>${escHtml(title)}</strong> If money left your account, it is safe: write to
            <a href="mailto:admin@skill-me-intern.in?subject=${encodeURIComponent('Payment check ' + (paymentId || ''))}">admin@skill-me-intern.in</a>${paymentId ? ` with payment ID <code>${escHtml(paymentId)}</code>` : ''} and we'll sort it out.</p>
            <button type="button" class="cert-btn cert-btn-secondary" onclick="window.location.reload()">Refresh status</button>
          </div>`;
      };

      if (btn) { btn.disabled = true; btn.textContent = 'Creating order...'; }
      if (modalBtn) { modalBtn.disabled = true; modalBtn.textContent = 'Creating order...'; }

    try {
      // Preview only (?preview=1&rzp_key=rzp_test_…): open the real Razorpay TEST checkout with no
      // backend order, so the checkout UI can be checked for both regions. Never a live key.
      const qs = new URLSearchParams(window.location.search);
      const previewKey = qs.get('preview') && /^rzp_test_\w+$/.test(qs.get('rzp_key') || '') ? qs.get('rzp_key') : null;

      // 1. Create Razorpay order on backend
      const orderRes = previewKey ? { ok: true } : await fetch(`${API}/api/payments/create-order`, {
        method: 'POST',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ student_id: studentId, batch_id: batchId, discount_code: discountCode,
          payer_region: tzPayRegion(),
          ...(window.SkillMeAttribution ? window.SkillMeAttribution.lastTouch() : {}) })
      });
      const orderData = previewKey
        ? { key_id: previewKey, amount: certPrice().amount, currency: certPrice().currency, student_name: (window._dashStudent || {}).name }
        : await orderRes.json().catch(() => ({}));

      if (!orderRes.ok) {
        dashToast(orderData.detail || 'Could not start the payment. Please try again.', 'error');
        resetPayButtons();
        return;
      }

      // If already paid (edge case)
      if (orderData.already_paid) {
        const certSection = document.getElementById('cert-section');
        renderCertReady(certSection, window._dashStudent, window._dashData);
        window.closePaymentModal();
        return;
      }

      // 2. Load Razorpay script dynamically if not already present
      if (!window.Razorpay) {
        await new Promise((resolve, reject) => {
          const s = document.createElement('script');
          s.src = 'https://checkout.razorpay.com/v1/checkout.js';
          s.onload = resolve;
          s.onerror = () => reject(new Error('Failed to load Razorpay'));
          document.head.appendChild(s);
        });
      }

      // 3. Open Razorpay checkout modal. Abroad, show cards only: UPI, netbanking and Indian
      // wallets need an Indian bank account and can never succeed there.
      const cardsOnly = getPayRegion() === 'intl';
      const options = {
        ...(cardsOnly ? {
          config: {
            display: {
              blocks: {
                intl_cards: { name: 'Pay with Visa or Mastercard', instruments: [{ method: 'card' }] },
              },
              sequence: ['block.intl_cards'],
              preferences: { show_default_blocks: false },
            },
          },
        } : {}),
        key: orderData.key_id,
        amount: orderData.amount,
        currency: orderData.currency,
        name: "SkillMe Internship",
        image: `${FRONTEND}/logo.png`,
        description: "Verified Certificate & Portfolio Activation",
        order_id: orderData.order_id,
        prefill: {
          name: orderData.student_name,
          email: window._dashData._email || ''
        },
        theme: {
          color: "#e5322d"
        },
        modal: {
          ondismiss: function () {
            // User closed Razorpay popup without completing payment
            resetPayButtons();
          }
        },
        handler: async function (response) {
          if (previewKey) {
            window.closePaymentModal();
            resetPayButtons();
            dashToast(`Test payment succeeded (preview): ${response.razorpay_payment_id}`);
            return;
          }
          // 4. Verify payment on backend
          if (btn) { btn.textContent = 'Verifying...'; }
          if (modalBtn) { modalBtn.textContent = 'Verifying...'; }
          try {
            const verifyRes = await fetch(`${API}/api/payments/verify`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                student_id: studentId,
                batch_id: batchId,
                razorpay_order_id: response.razorpay_order_id,
                razorpay_payment_id: response.razorpay_payment_id,
                razorpay_signature: response.razorpay_signature
              })
            });
            const verifyData = await verifyRes.json().catch(() => ({}));
            if (verifyRes.ok && verifyData.status === 'success') {
              // 5. Issued: update the page behind, and turn the checkout into the success screen
              const dd = window._dashData;
              if (dd && dd.summary) dd.summary.payment_status = 'paid';
              // The switcher and the "what's next" card reflect the newly issued credentials.
              const me = dd && (dd._applications || []).find(a => window._dashStudent && a.student_id === window._dashStudent.id);
              if (me) { me.credentials = 'issued'; me.stage = 'completed'; renderAppSwitcher(dd); }
              const certSection = document.getElementById('cert-section');
              renderCertReady(certSection, window._dashStudent, window._dashData);
              const st = window._dashStudent && window._dashStudent.stipend;
              if (st && verifyData.cert_id && !st.certificate) st.certificate = { cert_id: verifyData.cert_id };
              showPaymentIssued(verifyData.cert_id);
            } else {
              showPaymentProblem("We couldn't confirm your payment yet.", response.razorpay_payment_id);
            }
          } catch(err) {
            showPaymentProblem('Your payment may have gone through, but we lost connection while confirming it.', response.razorpay_payment_id);
          }
        }
      };
      const rzp = new window.Razorpay(options);
      // Record why an attempt failed (card declined, bank timeout...). Closing the modal is NOT sent:
      // an unpaid order that goes quiet is counted as abandoned by the server.
      rzp.on('payment.failed', function (resp) {
        const err = (resp && resp.error) || {};
        if (previewKey) return;
        fetch(`${API}/api/payments/failed`, {
          method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }),
          body: JSON.stringify({ razorpay_order_id: orderData.order_id, razorpay_payment_id: err.metadata && err.metadata.payment_id || null,
            code: err.code || null, reason: err.description || err.reason || null })
        }).catch(() => {});
      });
      rzp.open();

    } catch(err) {
      console.error('Payment error:', err);
      dashToast('The payment service is unavailable right now. Please try again in a minute.', 'error');
      resetPayButtons();
    }
  };

  function renderDevPreviewBox(container, student, data) {
    if (!container) return;
    const devBox = document.createElement('div');
    devBox.className = 'dev-preview-box-container';
    devBox.style.marginBottom = '20px';
    devBox.innerHTML = `
      <details style="background: rgba(201, 154, 78, 0.08); border: 1px solid rgba(201, 154, 78, 0.3); border-radius: 10px; padding: 12px 18px; color: var(--text-primary);">
        <summary style="font-weight: 700; font-size: 0.88rem; cursor: pointer; color: var(--accent-indigo); display: flex; align-items: center; justify-content: space-between;">
          <span>⚙️ Developer Testing &amp; Preview Controls</span>
          <span style="font-size: 0.75rem; color: var(--text-muted); font-weight: 500;">Click to Expand</span>
        </summary>
        <div style="margin-top: 12px; font-size: 0.82rem; color: var(--text-secondary); line-height: 1.6;">
          <p style="margin-bottom: 10px;">You are testing in <strong>Developer Preview Mode</strong> (<code>?preview=1</code>). Select an action below to test UI states on-demand without blocking the dashboard:</p>
          <div style="display: flex; gap: 10px; flex-wrap: wrap;">
            <button onclick="showPaymentModal(window._dashStudent, window._dashData)" style="padding: 7px 15px; background: linear-gradient(135deg, #c99a4e, #b5873d); border: none; border-radius: 6px; color: #000; font-weight: 700; font-size: 0.8rem; cursor: pointer;">
              💳 Open Payment Modal Preview
            </button>
            <button onclick="renderCertReady(document.getElementById('cert-section'), window._dashStudent, window._dashData)" style="padding: 7px 15px; background: rgba(255, 255, 255, 0.06); border: 1px solid rgba(235, 230, 224, 0.2); border-radius: 6px; color: #fff; font-weight: 600; font-size: 0.8rem; cursor: pointer;">
              📜 Test Issued Certificate Banner
            </button>
            <button onclick="previewPaymentIssued()" style="padding: 7px 15px; background: rgba(255, 255, 255, 0.06); border: 1px solid rgba(235, 230, 224, 0.2); border-radius: 6px; color: #fff; font-weight: 600; font-size: 0.8rem; cursor: pointer;">
              🎉 Test Payment Success Screen
            </button>
          </div>
        </div>
      </details>
    `;
    container.prepend(devBox);
  }

  window.signOut = function() {
    localStorage.removeItem('token');
    localStorage.removeItem('skillme_email');
    localStorage.removeItem(LEGACY_APP_KEY);
    try { sessionStorage.removeItem(SID_KEY); } catch (e) { /* storage off */ }
    fetch(`${API}/api/auth/logout`, { method: 'POST' }).catch(() => {});
    window.location.reload();
  };

});


// ─── Credentials unlocked (3 of 4 weeks approved) ────────────────────────────
// Shown once per completion bracket (75% / 100%). For a student who hasn't paid yet this is
// the moment to say plainly what they've unlocked: the credentials in their name, the stipend
// seat and its next date, and the price. It stays until they close it (no auto-close, no confetti).

// Stipend winners are confirmed on the 3rd of every month.
function nextStipendDate(from = new Date()) {
  const d = new Date(from.getFullYear(), from.getMonth() + (from.getDate() < 3 ? 0 : 1), 3);
  return d.toLocaleDateString(undefined, { day: 'numeric', month: 'long' });
}

function showCompletionPopup(student, data, pct) {
  if (document.getElementById('completion-overlay') || document.querySelector('.payment-modal-overlay.active')) return;
  const esc = v => String(v == null ? '' : v).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const s = student || {};
  const summary = (data && data.summary) || {};
  const total = summary.total_tasks || 4;
  const done = summary.completed_tasks || Math.round(((pct || 0) / 100) * total);
  const batchId = (data && data._batch_id) || '';
  const domain = (data && data.progress && data.progress[0] && data.progress[0].domain) || s.domain || 'web-dev';
  const base = window.SKILLME_FRONTEND || window.location.origin;
  const q = `student_id=${s.id || ''}&batch_id=${batchId}&name=${encodeURIComponent(s.name || '')}&domain=${encodeURIComponent(domain)}`;
  const certUrl = `${base}/certificate.html?${q}`;
  const lorUrl = `${base}/lor.html?${q}`;
  const portfolioUrl = s.id ? `${base}/portfolio.html?student_id=${s.id}` : '#';
  const first = esc((s.first_name || String(s.name || '').split(' ')[0] || '').trim());
  const track = describeDomain(domain).label;

  const flexPdfBtn = document.getElementById('flex-pdf-btn');
  if (flexPdfBtn && s.id) flexPdfBtn.href = `/tasks?student_id=${s.id}&batch_id=${batchId}`;

  const overlay = document.createElement('div');
  overlay.id = 'completion-overlay';
  overlay.className = 'completion-overlay';
  overlay.innerHTML = `
    <div class="completion-card" data-lenis-prevent role="dialog" aria-modal="true" aria-labelledby="completion-title">
      <button type="button" class="payment-modal-close completion-close" aria-label="Close">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>
      </button>
      <p class="completion-kicker">${done} of ${total} weeks approved</p>
      <h2 class="completion-title" id="completion-title">${first ? `${first}, your` : 'Your'} credentials are unlocked</h2>
      <div id="completion-cred-area" class="completion-cred-area">
        <p class="completion-loading">Checking your credentials…</p>
      </div>
    </div>`;
  document.body.appendChild(overlay);
  requestAnimationFrame(() => overlay.style.opacity = '1');

  const close = () => {
    overlay.style.opacity = '0';
    setTimeout(() => overlay.remove(), 300);
  };
  overlay.querySelector('.completion-close').addEventListener('click', close);
  overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
  const area = overlay.querySelector('#completion-cred-area');
  const title = overlay.querySelector('#completion-title');

  const renderUnpaid = () => {
    area.innerHTML = `
      <p class="completion-text">You've met the bar for completion. This is what you can issue today:</p>
      <ul class="completion-list">
        <li>${credIcon('award', 18)}<div><strong>Verified certificate</strong><span>${esc(track)} Internship, in your name, with an ID any recruiter can check</span></div></li>
        <li>${credIcon('file', 18)}<div><strong>Letter of recommendation</strong><span>For your track and the skills it covers</span></div></li>
        <li>${credIcon('globe', 18)}<div><strong>Proof-of-Work portfolio</strong><span>A public link to your work, hosted for life</span></div></li>
        <li>${credIcon('trophy', 18)}<div><strong>A seat in the stipend of up to $100 a month</strong><span>8–10 interns are picked on the 3rd of every month. Next round: ${esc(nextStipendDate())}.</span></div></li>
      </ul>
      ${fairNoteHtml()}
      <button type="button" class="cert-btn cert-btn-primary cert-btn-block completion-cta">Issue my credentials · ${esc(certPriceLabel())}</button>
      <button type="button" class="completion-dismiss">Not now</button>`;
    area.querySelector('.completion-cta').addEventListener('click', () => {
      overlay.remove();
      window.showPaymentModal(window._dashStudent, window._dashData);
    });
    area.querySelector('.completion-dismiss').addEventListener('click', close);
  };

  const renderPaid = () => {
    title.textContent = `${first ? `${first}, you` : 'You'} finished the internship`;
    area.innerHTML = `
      <p class="completion-text">Your credentials are issued. Open them, or share your portfolio link.</p>
      <div class="completion-links">
        <a class="cert-btn cert-btn-primary" href="${certUrl}" target="_blank" rel="noopener">${credIcon('award', 16)}Certificate</a>
        <a class="cert-btn cert-btn-secondary" href="${lorUrl}" target="_blank" rel="noopener">${credIcon('file', 16)}LOR</a>
        ${portfolioUrl !== '#' ? `<a class="cert-btn cert-btn-secondary" href="${portfolioUrl}" target="_blank" rel="noopener">${credIcon('globe', 16)}Portfolio</a>` : ''}
      </div>
      <button type="button" class="completion-dismiss">Close</button>`;
    area.querySelector('.completion-dismiss').addEventListener('click', close);
  };

  (async () => {
    const preview = new URLSearchParams(window.location.search).get('preview');
    if (preview) return preview === 'paid' ? renderPaid() : renderUnpaid();
    if (!s.id || !batchId) return renderUnpaid();
    if (summary.payment_status === 'paid') return renderPaid();
    if (summary.payment_status === 'unpaid') return renderUnpaid();
    try {
      const res = await fetch(`${API}/api/payments/status/${s.id}/${batchId}`);
      if (!res.ok) throw new Error('status ' + res.status);
      const pay = await res.json();
      if (pay.status === 'paid') renderPaid(); else renderUnpaid();
    } catch (e) {
      // Unknown payment state: never push the checkout, send them to the Credentials tab instead.
      area.innerHTML = `
        <p class="completion-text">Your Certificate, LOR and Portfolio are waiting in the Credentials tab.</p>
        <button type="button" class="cert-btn cert-btn-primary cert-btn-block completion-cta">Open Credentials</button>`;
      area.querySelector('.completion-cta').addEventListener('click', () => {
        overlay.remove();
        if (typeof window.dashShowPanel === 'function') window.dashShowPanel('panel-credentials');
      });
    }
  })();
}

// ═══════════════════════════════════════════════════════════════
// 🚀 Dynamic Milestone Share Engine (LinkedIn Submission Based)
// ═══════════════════════════════════════════════════════════════

let currentShareTab = 'linkedin';
let milestoneShareData = {
  linkedInText: '',
  whatsAppText: '',
  inviteLink: '',
  portfolioUrl: '',
  offerUrl: '',
  linkedinUrl: ''
};

/**
 * Display label, hashtags and a "what kind of work" phrase for a student's domain, so share
 * posts read right for designers and cloud interns as well as coders. Accepts any stored
 * domain value (slug like "ui-ux" or label like "UI/UX Design").
 */
function describeDomain(rawDomain) {
  const key = String(rawDomain || '').toLowerCase().replace(/[^a-z0-9+]/g, '');
  const DOMAINS = [
    // [match, label, hashtag, kind]
    ['uiux',        'UI/UX Design',       'UIUX',           'design'],
    ['design',      'UI/UX Design',       'UIUX',           'design'],
    ['genai',       'Generative AI',      'GenerativeAI',   'code'],
    ['generative',  'Generative AI',      'GenerativeAI',   'code'],
    ['cyber',       'Cybersecurity',      'CyberSecurity',  'code'],
    ['security',    'Cybersecurity',      'CyberSecurity',  'code'],
    ['datascien',   'Data Science',       'DataScience',    'code'],
    ['devops',      'DevOps / CI-CD',     'DevOps',         'code'],  // before cloud: old label "DevOps / Cloud"
    ['cloud',       'Cloud / AWS',        'AWS',            'cloud'],
    ['aws',         'Cloud / AWS',        'AWS',            'cloud'],
    ['react',       'Frontend Engineer',  'ReactJS',        'code'],
    ['node',        'Backend Engineer',   'NodeJS',         'code'],
    ['java',        'Java / Spring Boot', 'Java',           'code'],
    ['flutter',     'App Developer',      'Flutter',        'code'],
    ['mobile',      'App Developer',      'Flutter',        'code'],
    ['sql',         'SQL / Databases',    'SQL',            'code'],
    ['cpp',         'C++ / Algorithms',   'CPlusPlus',      'code'],
    ['c++',         'C++ / Algorithms',   'CPlusPlus',      'code'],
    ['machinelearning', 'Machine Learning', 'MachineLearning', 'code'],
    ['ml',          'Machine Learning',   'MachineLearning', 'code'],
    ['python',      'Python',             'Python',         'code'],
    ['aiengineer',  'AI Engineer',        'AIEngineering',  'code'],
    ['llmengineer', 'AI Engineer',        'AIEngineering',  'code'],
    ['fde',         'Forward Deployed Engineer', 'SoftwareEngineering', 'code'],
    ['forwarddeployed', 'Forward Deployed Engineer', 'SoftwareEngineering', 'code'],
    ['sde',         'SDE / SWE',          'SoftwareEngineering', 'code'],
    ['swe',         'SDE / SWE',          'SoftwareEngineering', 'code'],
    ['aipm',        'AI Product Management', 'ProductManagement', 'product'],
    ['productmanag', 'AI Product Management', 'ProductManagement', 'product'],
    ['qa',          'Software Quality',   'QualityAssurance', 'qa'],
    ['softwarequality', 'Software Quality', 'QualityAssurance', 'qa'],
    ['softwaretesting', 'Software Quality', 'QualityAssurance', 'qa'],
    ['web',         'Full Stack Engineer', 'WebDevelopment', 'code'],
  ];
  const hit = DOMAINS.find(([match]) => key === match || key.includes(match));
  const fallbackLabel = String(rawDomain || 'Tech').replace(/-/g, ' ').replace(/\b\w/g, l => l.toUpperCase());
  const [, label, hashtag, kind] = hit || [null, fallbackLabel, fallbackLabel.replace(/[^a-zA-Z0-9]/g, '') || 'Tech', 'code'];
  const KINDS = {
    code:    { work: 'hands-on projects',        fieldHashtag: 'SoftwareEngineering' },
    design:  { work: 'hands-on design projects', fieldHashtag: 'UXDesign' },
    cloud:   { work: 'hands-on cloud projects',  fieldHashtag: 'CloudComputing' },
    product: { work: 'hands-on product work',    fieldHashtag: 'ProductManagement' },
    qa:      { work: 'hands-on testing projects', fieldHashtag: 'QualityAssurance' },
  };
  // Public track page + the search phrase it ranks for (track-pages.js resolves the domain the same
  // way the backend does). Share posts link it with the phrase as the link text.
  const track = window.SkillMeTracks ? window.SkillMeTracks.forDomain(rawDomain) : null;
  const trackSlug = track ? track.slug : null;
  const trackPhrase = track ? track.phrase : 'tech internship';
  return { label, hashtag, trackSlug, trackPhrase, ...KINDS[kind] };
}

/**
 * Resolves the milestone and task context dynamically from live dashboard data.
 * Data now comes from admin-approved LinkedIn submissions rather than merged
 * GitHub Pull Requests / closed issues (legacy).
 */
function resolveMilestoneContext(data) {
  const student = (data && data.student) || window._dashStudent || { name: 'Intern' };
  const rawSubmissions = (data && data.submissions) || [];
  const rawProgress = (data && data.progress) || [];
  const summary = (data && data.summary) || {};

  const totalAssigned = Number(summary.total_tasks) || 4;
  let totalCompleted = Number(summary.completed_tasks) || 0;
  let totalScore = 0;
  let maxWeek = 1;

  rawProgress.forEach(p => {
    totalScore += Number(p.score) || 0;
    maxWeek = Math.max(maxWeek, Number(p.week) || 1);
  });

  const approvedSubmissions = rawSubmissions.filter(s => (s.status || '').toLowerCase() === 'approved');
  if (totalCompleted === 0 && approvedSubmissions.length > 0) {
    totalCompleted = approvedSubmissions.length;
  }
  const totalApproved = approvedSubmissions.length;

  const domainInfo = describeDomain(student.domain || (rawProgress[0] && rawProgress[0].domain) || 'web-dev');
  const domain = domainInfo.label;
  const domainHashtag = domainInfo.hashtag;

  const PROD_BASE = 'https://www.skill-me-intern.in';
  const inviteLink = `${PROD_BASE}/apply`;
  // Portfolio pages are keyed off the student's ID.
  // The LinkedIn-based submission flow handles verification natively.
  const portfolioUrl = student.id ? `${PROD_BASE}/portfolio.html?student_id=${student.id}` : '#';
  const offerUrl = `${PROD_BASE}/offer.html?name=${encodeURIComponent(student.name || '')}&domain=${encodeURIComponent(domain)}&student_id=${student.id || ''}&ref=${encodeURIComponent(student.offer_ref || '')}&college=${encodeURIComponent(student.college || '')}`;
  const certUrl = `${PROD_BASE}/certificate.html?student_id=${student.id || ''}&domain=${encodeURIComponent(domain)}`;
  // The track page this intern's posts point at; UTM tags let analytics credit applicants to the post.
  const trackPage = `${PROD_BASE}/internships${domainInfo.trackSlug ? '/' + domainInfo.trackSlug : ''}`;
  const trackLink = (source, medium, campaign) =>
    `${trackPage}?utm_source=${source}&utm_medium=${medium}&utm_campaign=${campaign}`;

  // Identify the latest approved LinkedIn submission (the "latest milestone")
  const sortedApproved = [...approvedSubmissions].sort((a, b) => (Number(b.week) || 0) - (Number(a.week) || 0));
  const latestSubmission = sortedApproved[0] || null;

  const hasCompletedTasks = (latestSubmission !== null) || (totalApproved > 0) || (totalCompleted > 0);
  const isAllComplete = (typeof summary.completion_pct === 'number' && summary.completion_pct >= 100)
    || (totalAssigned > 0 && totalCompleted >= totalAssigned);

  let weekNum = 1;
  let taskTitle = 'Weekly Task';
  let validatedLinkedinUrl = null;
  let latestTaskId = 0;

  if (latestSubmission) {
    weekNum = Number(latestSubmission.week) || 1;
    taskTitle = `Week ${weekNum} Task`;
    latestTaskId = latestSubmission.id || weekNum;
    if (latestSubmission.linkedin_url && /^https:\/\/(www\.)?linkedin\.com\//i.test(latestSubmission.linkedin_url)) {
      validatedLinkedinUrl = latestSubmission.linkedin_url;
    }
  }

  return {
    student,
    domain,
    domainHashtag,
    work: domainInfo.work,
    fieldHashtag: domainInfo.fieldHashtag,
    totalAssigned,
    totalCompleted,
    totalPrs: totalApproved,
    totalScore,
    maxWeek,
    hasCompletedTasks,
    isAllComplete,
    latestTaskId,
    weekNum,
    taskNum: weekNum,
    taskTitle,
    validatedLinkedinUrl,
    inviteLink,
    portfolioUrl,
    offerUrl,
    certUrl,
    trackPhrase: domainInfo.trackPhrase,
    trackLink
  };
}

/** "Apply" line for a share post: the intern's track page, named by the phrase students search. */
function trackApplyLine(ctx, campaign) {
  return `💼 Want to do the remote ${ctx.trackPhrase} too? Apply at SkillMe:\n👉 ${ctx.trackLink('linkedin', 'student_post', campaign)}`;
}

/**
 * Markdown section an intern can paste into their project's GitHub README. Links the track page
 * with its search phrase as the link text, plus a badge pointing at their verified portfolio.
 */
function buildReadmeSnippet(ctx) {
  const trackUrl = ctx.trackLink('github', 'readme', 'project_readme');
  // Query-string form, so "/" in "UI/UX" and "-" need no shields.io path escaping.
  const badge = `https://img.shields.io/static/v1?label=SkillMe&message=${encodeURIComponent(ctx.trackPhrase)}&color=4f46e5`;
  const proof = ctx.portfolioUrl && ctx.portfolioUrl !== '#' ? ctx.portfolioUrl : trackUrl;
  return `## Internship

This project was built during the remote [${ctx.trackPhrase}](${trackUrl}) at [SkillMe](https://www.skill-me-intern.in/?utm_source=github&utm_medium=readme). Each weekly milestone was reviewed and approved by the SkillMe team.

[![SkillMe ${ctx.trackPhrase}](${badge})](${proof})

Verified Proof of Work: ${proof}`;
}

window.openMilestoneShareModal = function(customData) {
  const data = customData || window._dashData || {};
  const ctx = resolveMilestoneContext(data);

  let linkedInPost = '';
  let whatsAppInvite = '';
  let badgeText = '';
  let titleText = '';
  let subText = '';

  if (ctx.isAllComplete) {
    // ─── Case 1: 100% Completed Sprint ───
    badgeText = `🏆 INTERNSHIP COMPLETED`;
    titleText = `100% Milestone Completed!`;
    subText = `You've completed all tasks across the 4-week sprint. Share your achievement:`;

    const linkedinBlock = ctx.validatedLinkedinUrl
      ? `🔗 Final Verified Milestone Post:\n👉 ${ctx.validatedLinkedinUrl}\n\n`
      : '';

    linkedInPost = `I'm thrilled to announce that I have successfully completed the 4-week ${ctx.domain} Virtual Internship at SkillMe (@SkillMe)! 🎓🚀

Over the past month, I completed ${ctx.work} every week, got ${ctx.totalPrs} weekly submissions approved, and built verifiable Proof of Work. It was an incredible hands-on learning journey!

📊 Verified Sprint Summary:
• Track: ${ctx.domain}
• Progress: 100% Curriculum Completed (All 4 Weeks)
• Total Task Submissions Approved: ${ctx.totalPrs}
• XP Score: ${ctx.totalScore} pts
• Final Milestone Task: Week ${ctx.weekNum} — ${ctx.taskTitle}

${linkedinBlock}🌐 View my live Proof of Work portfolio:
👉 ${ctx.portfolioUrl}

📄 View my verified digital Certificate & LOR:
👉 ${ctx.certUrl}

${trackApplyLine(ctx, 'internship_complete')}

Follow SkillMe on LinkedIn: https://www.linkedin.com/company/skill-me-intern/

#SkillMe #ProofOfWork #${ctx.domainHashtag} #${ctx.fieldHashtag} #TechInternship`;

    whatsAppInvite = `🏆 I just completed the SkillMe ${ctx.domain} internship with 100% tasks solved and ${ctx.totalPrs} submissions approved!

Check out my verified Proof of Work portfolio:
👉 ${ctx.portfolioUrl}

Join me on SkillMe and earn verified credentials for your resume:
👉 Join my SkillMe Squad: ${ctx.inviteLink}`;

  } else if (!ctx.hasCompletedTasks) {
    // ─── Case 2: 0 Submissions Approved (Offer Milestone) ───
    badgeText = `🎉 OFFICIAL OFFER UNLOCKED`;
    titleText = `You're Enrolled at SkillMe!`;
    subText = `Your official internship offer is confirmed. Share the news:`;

    linkedInPost = `I'm thrilled to share that I have been selected for the ${ctx.domain} Virtual Internship at SkillMe (@SkillMe)! 🚀

Over the next 4 weeks, I will be working on ${ctx.work}, sharing my progress on LinkedIn, and building verifiable Proof of Work.

🎯 Program Highlights:
• Track: ${ctx.domain}
• A new project milestone every week, reviewed by the SkillMe team
• MSME Recognized & Cryptographically Verifiable Credentials
• Lifetime Public Proof-of-Work Portfolio

📄 View my official verified digital Offer Letter:
👉 ${ctx.offerUrl}

${trackApplyLine(ctx, 'offer')}

Follow SkillMe on LinkedIn: https://www.linkedin.com/company/skill-me-intern/

#SkillMe #ProofOfWork #${ctx.domainHashtag} #${ctx.fieldHashtag} #TechInternship`;

    whatsAppInvite = `🚀 Hey! I've been selected for the SkillMe ${ctx.domain} Virtual Internship!

Check out my verified digital Offer Letter:
👉 ${ctx.offerUrl}

Join me to work on real projects and build verified Proof of Work for your resume:
👉 Join my SkillMe Squad: ${ctx.inviteLink}`;

  } else {
    // ─── Case 3: After Every Approved LinkedIn Submission / Task Completion ───
    badgeText = `🎉 SPRINT MILESTONE UNLOCKED`;
    titleText = `Week ${ctx.weekNum} Task Completed!`;
    subText = `Your LinkedIn submission for "${ctx.taskTitle}" was approved. Share your verifiable achievement:`;

    const linkedinBlock = ctx.validatedLinkedinUrl
      ? `🔗 Verified LinkedIn Milestone Post:\n👉 ${ctx.validatedLinkedinUrl}\n\n`
      : '';

    linkedInPost = `Week ${ctx.weekNum} task completed at SkillMe (@SkillMe)! 🚀

My submission for "${ctx.taskTitle}" was just approved for the ${ctx.domain} Virtual Internship.

At SkillMe, interns complete real-world projects week by week and build tamper-proof Proof of Work.

📊 Milestone Highlights:
• Milestone: Week ${ctx.weekNum} — ${ctx.taskTitle}
• Status: Submission Approved & Verified ✅
• Total Submissions Approved: ${ctx.totalPrs}
• Current Score: ${ctx.totalScore} pts

${linkedinBlock}🌐 View my live Proof of Work portfolio:
👉 ${ctx.portfolioUrl}

${trackApplyLine(ctx, 'milestone')}

Follow SkillMe on LinkedIn: https://www.linkedin.com/company/skill-me-intern/

#SkillMe #ProofOfWork #${ctx.domainHashtag} #${ctx.fieldHashtag} #TechInternship`;

    whatsAppInvite = `🚀 Milestone update! My Week ${ctx.weekNum} submission ("${ctx.taskTitle}") at SkillMe was just approved!

${ctx.validatedLinkedinUrl ? `Check out my verified milestone post:\n👉 ${ctx.validatedLinkedinUrl}\n\n` : ''}View my live Proof of Work portfolio:
👉 ${ctx.portfolioUrl}

Join me on SkillMe to work on real projects and level up your resume:
👉 Join my SkillMe Sprint Squad: ${ctx.inviteLink}`;
  }

  milestoneShareData = {
    linkedInText: linkedInPost,
    whatsAppText: whatsAppInvite,
    readmeText: buildReadmeSnippet(ctx),
    inviteLink: ctx.inviteLink,
    portfolioUrl: ctx.portfolioUrl,
    offerUrl: ctx.offerUrl,
    linkedinUrl: ctx.validatedLinkedinUrl || ''
  };

  // Populate DOM elements
  const modal = document.getElementById('milestone-modal');
  if (!modal) return;

  const titleEl = document.getElementById('milestone-title');
  const badgeEl = document.getElementById('milestone-badge');
  const subEl = document.getElementById('milestone-sub');
  const prsEl = document.getElementById('modal-stat-prs');
  const scoreEl = document.getElementById('modal-stat-score');
  const weekEl = document.getElementById('modal-stat-week');

  if (titleEl) titleEl.textContent = titleText;
  if (badgeEl) badgeEl.textContent = badgeText;
  if (subEl) subEl.textContent = subText;
  if (prsEl) prsEl.textContent = ctx.totalPrs;
  if (scoreEl) scoreEl.textContent = `${ctx.totalScore} pts`;
  if (weekEl) weekEl.textContent = ctx.hasCompletedTasks ? `W${ctx.weekNum} · T${ctx.taskNum}` : `Week ${ctx.maxWeek}`;

  switchShareTab(currentShareTab);

  const actionsRow = modal.querySelector('.milestone-actions-row');
  if (actionsRow) {
    let offerBtn = document.getElementById('btn-view-offer');
    if (!ctx.hasCompletedTasks && ctx.offerUrl) {
      if (!offerBtn) {
        offerBtn = document.createElement('button');
        offerBtn.id = 'btn-view-offer';
        offerBtn.className = 'btn-share-main btn-share-offer';
        offerBtn.innerHTML = 'View Official Offer Letter 📄';
        actionsRow.parentElement.appendChild(offerBtn);
      }
      offerBtn.onclick = () => window.open(ctx.offerUrl, '_blank');
      offerBtn.style.display = 'block';
    } else {
      if (offerBtn) offerBtn.style.display = 'none';
    }
  }

  modal.style.display = 'flex';
  void modal.offsetWidth;
  modal.classList.add('active');
  modalOpened(modal);

  // Trigger Confetti
  triggerMilestoneConfetti();
};

window.closeMilestoneModal = function() {
  const modal = document.getElementById('milestone-modal');
  if (modal && modal.classList.contains('active')) {
    modal.classList.remove('active');
    setTimeout(() => { modal.style.display = 'none'; }, 350);
    modalClosed();
  }
};

window.switchShareTab = function(tab) {
  currentShareTab = tab;
  const previewBox = document.getElementById('milestone-post-preview');
  const mainShareBtn = document.getElementById('btn-main-share');
  const copyBtn = document.getElementById('btn-copy-share');
  const TABS = {
    linkedin: { text: milestoneShareData.linkedInText, btnClass: 'btn-share-linkedin', btn: 'Share on LinkedIn ↗', copy: 'Copy Post Text 📋' },
    whatsapp: { text: milestoneShareData.whatsAppText, btnClass: 'btn-share-whatsapp', btn: 'Invite via WhatsApp 💬', copy: 'Copy Invite Link 🔗' },
    // No "share" target for a README: the main button copies the Markdown, so the copy button hides.
    github:   { text: milestoneShareData.readmeText, btnClass: 'btn-share-github', btn: 'Copy README section 📋', copy: null },
  };
  const t = TABS[tab] || TABS.linkedin;
  Object.keys(TABS).forEach(k => {
    const el = document.getElementById(`tab-btn-${k}`);
    if (el) {
      el.classList.toggle('active', k === tab);
      el.setAttribute('aria-selected', k === tab ? 'true' : 'false');
    }
  });
  if (previewBox) previewBox.textContent = t.text || '';
  if (mainShareBtn) {
    mainShareBtn.className = `btn-share-main ${t.btnClass}`;
    mainShareBtn.innerHTML = t.btn;
  }
  if (copyBtn) {
    copyBtn.hidden = !t.copy;
    if (t.copy) copyBtn.innerHTML = t.copy;
  }
};

window.executeShareAction = function() {
  if (currentShareTab === 'linkedin') {
    navigator.clipboard.writeText(milestoneShareData.linkedInText).catch(() => {});
    const shareUrl = `https://www.linkedin.com/feed/?shareActive=true&text=${encodeURIComponent(milestoneShareData.linkedInText)}`;
    window.open(shareUrl, '_blank', 'noopener,noreferrer');
  } else if (currentShareTab === 'github') {
    copyShareContent(document.getElementById('btn-main-share'));
  } else {
    const waUrl = `https://api.whatsapp.com/send?text=${encodeURIComponent(milestoneShareData.whatsAppText)}`;
    window.open(waUrl, '_blank', 'noopener,noreferrer');
  }
};

window.copyShareContent = function(feedbackBtn) {
  const textToCopy = currentShareTab === 'linkedin' ? milestoneShareData.linkedInText
    : currentShareTab === 'github' ? milestoneShareData.readmeText
    : milestoneShareData.inviteLink;
  const showCopied = () => {
    const btn = (feedbackBtn instanceof HTMLElement && feedbackBtn) || document.getElementById('btn-copy-share');
    if (!btn) return;
    btn.innerHTML = 'Copied! ✅';
    btn.style.borderColor = '#34d399';
    btn.style.color = '#34d399';
    setTimeout(() => {
      btn.style.borderColor = '';
      btn.style.color = '';
      // Re-label from the tab that's open now, not the one copied from (the user may have switched).
      switchShareTab(currentShareTab);
    }, 2000);
  };
  const fallbackCopy = () => {
    const ta = document.createElement('textarea');
    ta.value = textToCopy;
    ta.style.position = 'fixed';
    ta.style.left = '-9999px';
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    document.body.removeChild(ta);
    if (ok) showCopied();
  };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(textToCopy).then(showCopied).catch(fallbackCopy);
  } else {
    fallbackCopy();
  }
};

function triggerMilestoneConfetti() {
  const canvas = document.getElementById('milestone-confetti-canvas');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  canvas.width = canvas.offsetWidth;
  canvas.height = canvas.offsetHeight;

  const particles = Array.from({ length: 65 }, () => ({
    x: Math.random() * canvas.width,
    y: Math.random() * canvas.height * -0.5,
    r: Math.random() * 4 + 2,
    d: Math.random() * 25 + 10,
    color: ['#ef3e36', '#ff7a2f', '#fbbf24', '#a1a1aa', '#4ade80'][Math.floor(Math.random() * 5)],
    tilt: Math.floor(Math.random() * 10) - 10,
    tiltAngle: 0,
    tiltAngleInc: Math.random() * 0.08 + 0.04
  }));

  let angle = 0;
  let tick = 0;
  function draw() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    angle += 0.01;
    tick++;
    particles.forEach(p => {
      p.tiltAngle += p.tiltAngleInc;
      p.y += (Math.cos(angle + p.d) + 1 + p.r / 2) * 1.3;
      p.x += Math.sin(angle);
      p.tilt = Math.sin(p.tiltAngle) * 10;
      ctx.beginPath();
      ctx.lineWidth = p.r;
      ctx.strokeStyle = p.color;
      ctx.moveTo(p.x + p.tilt + p.r / 3, p.y);
      ctx.lineTo(p.x + p.tilt, p.y + p.tilt + p.r / 5);
      ctx.stroke();
      if (p.y > canvas.height) {
        p.y = -10;
        p.x = Math.random() * canvas.width;
      }
    });
    const modal = document.getElementById('milestone-modal');
    if (modal && modal.classList.contains('active')) {
      requestAnimationFrame(draw);
    }
  }
  requestAnimationFrame(draw);
}



