// ─── SkillMe Admin — Student profile sheet ───
// Everything about one student in one place: where they are now, their journey, weekly tasks,
// money, emails, requests and a full timeline. Opens from any student card, any queue, any
// submission, and from the Analytics "Journey" buttons.
// Data: GET /api/admin/students/{id}/profile (one call; flags use the analytics definitions).

let _sheetId = null;
let _sheetReq = 0;
let _sheetData = null;

const STAGE_ICON = {
  applied: '📝', enrolled: '🎉', first_login: '🔑', first_task: '📤',
  week1: '1', week2: '2', week3: '3', week4: '4',
  eligible: '🔓', paid: '💸', certificate: '🏅',
};
const EVENT_ICON = {
  applied: '📝', enrolled: '🎉', login: '🔑', submission: '📤', review: '🔍', checkout: '🛒',
  paid: '💸', failed: '⚠️', certificate: '🏅', unlock: '🔓', completed: '🎓', request: '💬',
  name: '🪪', email: '✉️',
};
const EMAIL_LABEL = {
  application_confirmation: 'Application received', shortlisted: 'Shortlisted', offer_letter: 'Offer letter',
  weekly_tasks: 'Weekly tasks', certificate_ready: 'Certificate ready', task_approved: 'Task approved',
  task_rejected: 'Task rejected', github_invite_reminder: 'Invite reminder', task_reminder: 'Task reminder',
  application_rejected: 'Not accepted',
};
const PAY_STATE = {
  none: ['No checkout yet', ''], initiated: ['Checkout open', 'info'], pending: ['Payment in progress', 'info'],
  failed: ['Last payment failed', 'danger'], abandoned: ['Opened checkout, did not pay', 'warn'], paid: ['Paid', 'ok'],
};

function openStudent(id) {
  id = Number(id);
  if (!id) return;
  _sheetId = id;
  const ov = document.getElementById('student-sheet');
  if (!ov) return;
  ov.classList.add('open');
  ov.setAttribute('aria-hidden', 'false');
  document.body.classList.add('sheet-locked');
  document.getElementById('sheet-title').textContent = 'Loading…';
  document.getElementById('sheet-body').scrollTop = 0;
  document.getElementById('sheet-body').innerHTML = `<div class="sh-skel"></div><div class="sh-skel is-tall"></div><div class="sh-skel"></div>`;
  loadStudentSheet();
  setTimeout(() => ov.querySelector('.sheet-close')?.focus(), 50);
}

// Analytics drill-downs used a small read-only modal; send them to the full sheet instead.
function anJourney(id) { openStudent(id); }

function closeStudentSheet() {
  const ov = document.getElementById('student-sheet');
  if (!ov) return;
  ov.classList.remove('open');
  ov.setAttribute('aria-hidden', 'true');
  document.body.classList.remove('sheet-locked');
  _sheetId = null;
  _sheetData = null;
  _sheetReq++;
}

function refreshStudentSheet() { if (_sheetId) loadStudentSheet(true); }

document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && _sheetId) closeStudentSheet();
});

async function loadStudentSheet(silent = false) {
  const id = _sheetId;
  const req = ++_sheetReq;
  const body = document.getElementById('sheet-body');
  if (silent) body.classList.add('is-refreshing');
  try {
    const p = await api(`/api/admin/students/${id}/profile`);
    if (req !== _sheetReq) return;
    _sheetData = p;
    renderStudentSheet(p);
  } catch (e) {
    if (req !== _sheetReq) return;
    if (/not found/i.test(e.message)) { closeStudentSheet(); return; } // deleted meanwhile
    document.getElementById('sheet-title').textContent = 'Could not load';
    body.innerHTML = emptyCards('⚠️', `${esc(e.message)}<br><button class="pill-btn is-soft" style="margin-top:12px" onclick="loadStudentSheet()">Try again</button>`);
  } finally {
    body.classList.remove('is-refreshing');
  }
}

// ── small builders ──
const shSection = (title, inner, extra = '') => `<section class="sh-sec"${extra}><h3 class="sh-h">${title}</h3>${inner}</section>`;
const kv = (label, value) => value === null || value === undefined || value === '' ? ''
  : `<div class="sh-kv"><dt>${esc(label)}</dt><dd>${value}</dd></div>`;
const when = iso => iso ? `<span title="${esc(fmtDateTime(iso))}">${esc(fmtDate(iso))}</span>` : '';
const ext = (url, label) => safeUrl(url) ? `<a href="${safeUrl(url)}" target="_blank" rel="noopener noreferrer">${esc(label || url)} ↗</a>` : esc(url || '');

function renderStudentSheet(p) {
  const s = p.student, sum = p.summary, n = p.next_step;
  const full = `${s.first_name || ''} ${s.last_name || ''}`.trim();
  const nameArg = jsArg(full);
  document.getElementById('sheet-title').textContent = 'Student profile';

  // Contact buttons
  const phoneDigits = String(s.phone || '').replace(/\D/g, '');
  const gh = String(s.github_username || '').replace(/^@/, '');
  const contact = [
    `<a class="pill-btn is-soft" href="mailto:${esc(s.email)}">✉️ Email</a>`,
    `<button class="pill-btn is-soft" onclick="copyText(${jsArg(s.email)}, 'Email copied')">📋 Copy</button>`,
    phoneDigits.length >= 8 ? `<a class="pill-btn is-ok" href="https://wa.me/${esc(phoneDigits)}" target="_blank" rel="noopener noreferrer">💬 WhatsApp</a>` : '',
    safeUrl(s.linkedin_url) ? `<a class="pill-btn is-info" href="${safeUrl(s.linkedin_url)}" target="_blank" rel="noopener noreferrer">in LinkedIn</a>` : '',
    /^[A-Za-z0-9-]{1,39}$/.test(gh) ? `<a class="pill-btn is-soft" href="https://github.com/${esc(gh)}" target="_blank" rel="noopener noreferrer">🐙 GitHub</a>` : '',
  ].join('');

  const hero = `
    <div class="sh-hero">
      ${avatarHTML(full, 'is-lg')}
      <div class="sh-hero-txt">
        <div class="sh-name">${esc(full)}</div>
        <div class="sh-meta">${s.country && window.geoFlag ? geoFlag(s.country, 14) : ''}${esc(s.country_label || '')}${s.college ? ` · ${esc(s.college)}` : ''}</div>
        <div class="sh-badges">${studentStatusBadge(s.status)}<span class="sc-tag is-track">${esc(s.domain_label || s.domain || '—')}</span>${s.is_test ? '<span class="sc-tag">🧪 Test</span>' : ''}</div>
      </div>
    </div>
    <div class="sh-contact">${contact}</div>`;

  // Where they are now
  const since = n.since ? `${n.key === 'done' ? 'Certified' : 'Last step'} ${esc(timeAgo(n.since))}` : '';
  const nowCard = `
    <div class="sh-now is-${esc(n.tone)}">
      <div class="sh-now-label">Where they are now</div>
      <div class="sh-now-text">${esc(n.label)}</div>
      ${since ? `<div class="sh-now-since">${/your review/.test(n.label) ? `Sent ${esc(timeAgo(n.since))}` : since}${n.days >= 3 && n.key !== 'done' ? ` · ${/your review/.test(n.label) ? 'waiting' : 'no progress for'} ${Math.floor(n.days)} days` : ''}</div>` : ''}
    </div>`;

  // Quick numbers
  const stats = `
    <div class="sh-stats">
      <div class="sh-stat"><b>${sum.weeks_approved}/4</b><span>weeks approved</span></div>
      <div class="sh-stat"><b>${sum.logins}</b><span>sign-ins</span></div>
      <div class="sh-stat"><b>${sum.has_paid ? fmtINR(sum.paid_rupees) : '—'}</b><span>${sum.has_paid ? 'paid' : 'not paid'}</span></div>
      <div class="sh-stat"><b>${p.emails.total}</b><span>emails</span></div>
    </div>`;

  const flags = p.flags.length ? `<div class="sh-flags">${p.flags.map(f => `<div class="sh-flag is-${esc(f.tone)}">${esc(f.text)}</div>`).join('')}</div>` : '';

  // Journey stepper
  const nextKey = n.key;
  const stepper = `<ol class="sh-steps">${p.stages.map(st => {
    const cls = st.done ? 'is-done' : st.missing ? 'is-missing' : st.key === nextKey ? 'is-next' : '';
    const right = st.done ? when(st.at) || '<span class="sc-muted">date not recorded</span>'
      : st.missing ? '<span class="sc-muted">not recorded</span>'
      : st.key === nextKey ? '<span class="sh-next-tag">next</span>' : '';
    return `<li class="sh-step ${cls}"><span class="sh-step-dot">${st.done ? '✓' : esc(STAGE_ICON[st.key] || '')}</span>
      <span class="sh-step-label">${esc(st.label)}</span><span class="sh-step-at">${right}</span></li>`;
  }).join('')}</ol>`;

  // Weekly tasks
  const WEEK_TXT = { approved: 'Approved', pending: 'Waiting for review', rejected: 'Rejected', not_submitted: 'Not submitted' };
  const weeks = `<div class="sh-weeks">${p.weeks.map(w => `
    <div class="sh-week is-${esc(w.status)}">
      <div class="sh-week-top"><b>Week ${w.week}</b><span>${esc(WEEK_TXT[w.status] || w.status)}</span></div>
      ${w.submitted_at ? `<div class="sh-week-meta">Sent ${when(w.submitted_at)}${w.attempts > 1 ? ` · attempt ${w.attempts}` : ''}</div>` : ''}
      ${w.admin_note ? `<div class="sh-week-meta">📝 ${esc(w.admin_note)}</div>` : ''}
      <div class="sh-week-actions">
        ${safeUrl(w.linkedin_url) ? `<a class="pill-btn is-info is-xs" href="${safeUrl(w.linkedin_url)}" target="_blank" rel="noopener noreferrer">Post ↗</a>` : ''}
        ${w.status === 'pending' && w.submission_id ? `
          <button class="pill-btn is-ok is-xs" onclick="sheetReview(${Number(w.submission_id)}, 'approve', this)">✓ Approve</button>
          <button class="pill-btn is-danger is-xs" onclick="sheetReview(${Number(w.submission_id)}, 'reject', this)">✕ Reject</button>` : ''}
      </div>
    </div>`).join('')}</div>`;

  // Money
  const [payText, payTone] = PAY_STATE[sum.pay_state] || [sum.pay_state, ''];
  const enr = p.enrollment;
  const money = `
    <div class="sh-row"><span class="sh-pill ${payTone ? `is-${payTone}` : ''}">${esc(payText)}</span>
      ${sum.is_eligible && !sum.has_paid ? '<span class="sh-pill is-ok">🔓 Can buy the certificate</span>' : ''}</div>
    ${p.payments.length ? `<ul class="sh-list">${p.payments.map(x => `
      <li><span>${esc(x.charged)} · ${esc(x.status)}${x.is_test ? ' · test' : ''}${x.discount_code ? ` · code ${esc(x.discount_code)}` : ''}
        ${x.failure_reason ? `<small>${esc(x.failure_reason)}</small>` : ''}<small class="mono">${esc(x.payment_id || x.order_id || '')}</small></span>
        <span class="sh-list-at">${when(x.at)}</span></li>`).join('')}</ul>` : ''}
    ${p.certificates.length ? `<ul class="sh-list">${p.certificates.map(c => `
      <li><span>🏅 <a href="/certificate.html?cert_id=${encodeURIComponent(c.cert_id)}" target="_blank" rel="noopener">${esc(c.cert_id)} ↗</a>
        <small>issued by ${esc(c.issued_via)}</small></span><span class="sh-list-at">${when(c.issued_at)}</span></li>`).join('')}</ul>`
      : '<div class="sh-empty">No certificate yet</div>'}`;

  // Emails
  const e = p.emails;
  const emailChips = [['Sent', e.sent, 'ok'], ['Opened', e.opened, 'info'], ['Clicked', e.clicked, 'violet'],
    ['Failed', e.failed, 'danger'], ['Bounced', e.bounced, 'warn'], ['Queued', e.queued, '']]
    .filter(([, v], i) => v || i < 2)
    .map(([l, v, t]) => `<span class="sh-pill ${t ? `is-${t}` : ''}">${l} <b>${v}</b></span>`).join('');
  const emails = `<div class="sh-row">${emailChips}</div>
    ${e.recent.length ? `<ul class="sh-list">${e.recent.map(m => {
      const st = m.bounced_at ? `⚠️ bounced${m.bounce_type ? ` (${esc(m.bounce_type)})` : ''}` : m.status === 'failed' ? '❌ failed'
        : m.clicked_at ? '🖱️ clicked' : m.opened_at ? '👀 opened' : m.delivered_at ? '📬 delivered' : esc(m.status);
      return `<li><span>${esc(EMAIL_LABEL[m.email_type] || m.email_type)}<small>${st}</small></span><span class="sh-list-at">${when(m.sent_at)}</span></li>`;
    }).join('')}</ul>` : '<div class="sh-empty">No emails sent yet</div>'}`;

  // Requests + name changes
  const reqRows = [
    ...p.requests.change.map(r => ({ ...r, kind: 'Student request' })),
    ...p.requests.urgent.map(r => ({ ...r, kind: 'Urgent request' })),
    ...p.requests.support.map(r => ({ ...r, kind: 'Support' })),
  ];
  const requests = reqRows.length || p.name_changes.length ? shSection('💬 Requests', `<ul class="sh-list">
    ${reqRows.map(r => `<li><span>${esc(r.kind)}: ${esc(r.type || '')} ${statusBadge(r.status)}
      ${r.reason ? `<small>“${esc(r.reason)}”</small>` : ''}${r.admin_note ? `<small>Your note: ${esc(r.admin_note)}</small>` : ''}</span>
      <span class="sh-list-at">${when(r.created_at)}</span></li>`).join('')}
    ${p.name_changes.map(c => `<li><span>🪪 ${esc(c.old_name)} → <b>${esc(c.new_name)}</b><small>name change ${Number(c.change_number)} of 2</small></span>
      <span class="sh-list-at">${when(c.changed_at)}</span></li>`).join('')}</ul>`) : '';

  // Details
  const quiz = s.quiz_total ? `${esc(s.quiz_score)}/${esc(s.quiz_total)} (${Math.round(s.quiz_score * 100 / s.quiz_total)}%)` : '';
  const utm = [s.utm_source, s.utm_medium, s.utm_campaign, s.utm_content].filter(Boolean).map(esc).join(' / ');
  const details = `<dl class="sh-kvs">
    ${kv('Email', esc(s.email))}
    ${kv('Phone', esc(s.phone || ''))}
    ${kv('College', esc([s.college, s.year_of_study].filter(Boolean).join(' · ')))}
    ${kv('Country', `${esc(s.country_label || '')}${s.country_source && s.country_source !== 'selected' ? ` <small class="sc-muted">(guessed from ${esc(s.country_source)})</small>` : ''}`)}
    ${kv('Quiz', quiz)}
    ${kv('Applied', s.created_at ? esc(fmtDateTime(s.created_at)) : '')}
    ${enr ? kv('Batch', `#${esc(enr.batch_number ?? enr.batch_id)} · ${esc(enr.status)}${p.enrollments > 1 ? ` · ${p.enrollments} enrollments` : ''}`) : ''}
    ${enr && enr.start_date ? kv('Start date', esc(fmtDate(enr.start_date))) : ''}
    ${enr && enr.reminders_paused_until ? kv('Reminders paused until', esc(fmtDate(enr.reminders_paused_until))) : ''}
    ${kv('Last sign-in', sum.last_login_at ? esc(fmtDateTime(sum.last_login_at)) : 'Never')}
    ${kv('Last activity', sum.last_activity_at ? esc(timeAgo(sum.last_activity_at)) : '')}
    ${kv('Heard about us', esc(s.referral_source || ''))}
    ${kv('Tracked source', esc(s.source || ''))}
    ${kv('UTM', utm)}
    ${kv('Landing page', esc(s.landing_page || ''))}
    ${kv('Came from', s.referrer ? ext(s.referrer) : '')}
    ${kv('Referred by', esc(s.referred_by || s.referral_code || ''))}
    ${kv('Other tracks', p.other_applications.map(o => `<button class="link-btn" onclick="openStudent(${Number(o.id)})">${esc(o.domain)} (${esc(o.status)})</button>`).join(', '))}
    ${kv('Why they applied', s.motivation ? `<span class="sh-quote">${esc(s.motivation)}</span>` : '')}
  </dl>`;

  // Timeline
  const timeline = p.timeline.length ? `<details class="sh-details"${p.timeline.length <= 8 ? ' open' : ''}>
      <summary>Full timeline · ${p.timeline.length} events</summary>
      <ul class="sh-timeline">${p.timeline.map(ev => `
        <li><span class="sh-tl-ico">${EVENT_ICON[ev.type] || '•'}</span><span class="sh-tl-txt">${esc(ev.label)}</span>
          <span class="sh-tl-at">${ev.at ? esc(fmtDateTime(ev.at)) : ''}</span></li>`).join('')}</ul>
    </details>` : '';

  // Actions
  const st = s.status;
  const batchId = enr ? Number(enr.batch_id) : 0;
  const actions = [
    st === 'applied' ? `<button class="pill-btn is-accent" onclick="updateStatus(${s.id}, 'shortlisted', this)">⭐ Shortlist</button>` : '',
    ['applied', 'shortlisted', 'dropped', 'rejected'].includes(st) && !sum.has_paid ? `<button class="pill-btn is-ok" onclick="enrollStudent(${s.id}, ${nameArg}, this)">${st === 'dropped' ? '↺ Re-enroll' : '🎉 Enroll'}</button>` : '',
    ['applied', 'shortlisted'].includes(st) ? `<button class="pill-btn is-danger" onclick="notAcceptStudent(${s.id}, ${nameArg}, ${jsArg(s.email)}, this)">✋ Not accept</button>` : '',
    // Re-issuing always emails the student again, so an existing certificate is only linked.
    p.certificates.length
      ? `<a class="pill-btn is-violet" href="/certificate.html?cert_id=${encodeURIComponent(p.certificates[0].cert_id)}" target="_blank" rel="noopener">🏅 View certificate</a>`
      : batchId && sum.is_eligible ? `<button class="pill-btn is-violet" onclick="issueCertificate(${s.id}, ${batchId}, ${nameArg})">🏅 Issue certificate</button>` : '',
    `<button class="pill-btn is-soft" onclick="toggleTestFlag(${s.id}, ${s.is_test ? 'false' : 'true'}, this)">${s.is_test ? '✓ Mark as real' : '🧪 Mark as test'}</button>`,
  ].join('');
  const danger = [
    batchId && !p.certificates.length && !sum.is_eligible && ['enrolled', 'completed'].includes(st)
      ? `<button class="pill-btn is-violet" onclick="issueCertificate(${s.id}, ${batchId}, ${nameArg})">🏅 Issue certificate anyway (${sum.weeks_approved}/4 weeks)</button>` : '',
    // Not accepted is reversed only by enrolling; "Drop" would turn it into a confusing "enrollment closed".
    !['dropped', 'rejected'].includes(st) ? `<button class="pill-btn is-danger" onclick="dropStudent(${s.id}, ${nameArg}, this)">Drop</button>` : '',
    `<button class="pill-btn is-danger" onclick="deleteStudent(${s.id}, ${nameArg}, ${jsArg(s.email)})">🗑️ Delete forever</button>`,
  ].join('');

  document.getElementById('sheet-body').innerHTML = `
    ${hero}
    ${nowCard}
    ${stats}
    ${flags}
    <div class="sh-actions">${actions}</div>
    ${shSection('🧭 Journey', stepper)}
    ${shSection('📚 Weekly tasks', weeks)}
    ${shSection('💸 Payment & certificate', money)}
    ${shSection('✉️ Emails', emails)}
    ${requests}
    ${shSection('🗂️ Details', details)}
    ${timeline ? shSection('🕰️ Timeline', timeline) : ''}
    <details class="sh-details sh-danger"><summary>Danger zone</summary><div class="sh-actions">${danger}</div>
      <p class="sc-muted">Drop keeps their progress and payments. Delete wipes everything and cannot be undone.</p></details>`;
}

// Review a week straight from the sheet, then refresh it.
async function sheetReview(submissionId, action, btn) {
  let body = {};
  if (action === 'reject') {
    const note = promptRejectNote('this week');
    if (note === null) return;
    body = { admin_note: note };
  }
  const restore = setBusy(btn, action === 'approve' ? 'Approving…' : 'Rejecting…');
  try {
    await api(`/api/admin/submissions/${submissionId}/${action}`, { method: 'POST', body: JSON.stringify(body) });
    toast(action === 'approve' ? 'Week approved 🎉' : 'Week rejected');
    refreshStudentSheet();
    refreshCounts();
    if (currentPage === 'submissions') loadSubmissions();
  } catch (e) {
    toast(e.message, 'error');
    restore();
  }
}

async function toggleTestFlag(id, isTest, btn) {
  const restore = setBusy(btn, 'Saving…');
  try {
    await api(`/api/admin/students/${id}/test-flag`, { method: 'PATCH', body: JSON.stringify({ is_test: isTest }) });
    toast(isTest ? 'Marked as a test account' : 'Marked as a real student');
    refreshStudentViews();
  } catch (e) {
    toast(e.message, 'error');
    restore();
  }
}

async function copyText(text, msg) {
  try { await navigator.clipboard.writeText(text); toast(msg || 'Copied'); }
  catch (_) { prompt('Copy this:', text); }
}
