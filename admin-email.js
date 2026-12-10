// SkillMe admin console: email log page + page titles.
// Loaded with defer AFTER admin.js, so these definitions intentionally replace
// admin.js's loadEmailLogs / debounceEmailLogs / loadEmailAggStats.
// ─── Email Logs ───────────────────────────────────────────────────────────────
const EMAIL_TYPE_LABELS = {
  application_confirmation: { label: 'Application',        color: 'var(--info)', bg: 'var(--info-wash)' },
  shortlisted:              { label: 'Shortlisted',         color: 'var(--violet)', bg: 'var(--violet-wash)' },
  application_rejected:     { label: 'Not accepted',        color: 'var(--danger)', bg: 'var(--danger-wash)' },
  offer_letter:             { label: 'Offer Letter',        color: 'var(--ok)', bg: 'var(--ok-wash)' },
  weekly_tasks:             { label: 'Weekly Tasks',        color: 'var(--warn)', bg: 'var(--warn-wash)'  },
  certificate_ready:        { label: 'Certificate',         color: 'var(--danger)', bg: 'var(--danger-wash)' },
  github_invite_reminder:   { label: 'Invite Reminder',     color: 'var(--warn)', bg: 'var(--warn-wash)'  },
  test:                     { label: 'Test',                color: 'var(--text-3)', bg: 'var(--neutral-wash)' },
  task_approved:             { label: 'Task Approved',       color: 'var(--ok)', bg: 'var(--ok-wash)' },
  task_rejected:             { label: 'Task Rejected',       color: 'var(--danger)', bg: 'var(--danger-wash)' },
  task_reminder:            { label: 'Task Reminder',       color: 'var(--warn)', bg: 'var(--warn-wash)' },
  submission_flow_update:    { label: 'Flow Update',         color: 'var(--violet)', bg: 'var(--violet-wash)' },
  urgent_request_fulfilled:  { label: 'Urgent Fulfilled',    color: 'var(--primary)', bg: 'var(--primary-wash)' },
  otp_login:                { label: 'Login code',          color: 'var(--text-3)', bg: 'var(--neutral-wash)' },
  submission_feedback:      { label: 'Feedback',            color: 'var(--info)', bg: 'var(--info-wash)' },
  credentials_waiting:      { label: 'Credentials waiting', color: 'var(--warn)', bg: 'var(--warn-wash)' },
  next_internship_invite:   { label: 'Next internship',     color: 'var(--violet)', bg: 'var(--violet-wash)' },
  stipend_entry_confirmed:  { label: 'Stipend entry',       color: 'var(--ok)', bg: 'var(--ok-wash)' },
  dates_update:             { label: 'Dates update',        color: 'var(--info)', bg: 'var(--info-wash)' },
  change_request_approved:  { label: 'Change request',      color: 'var(--info)', bg: 'var(--info-wash)' },
  quota_alert:              { label: 'Quota alert',         color: 'var(--warn)', bg: 'var(--warn-wash)' },
};

// ─── PAGE_META entry for Submissions ─────────────────────────────────────────
if (typeof PAGE_META !== 'undefined') {
  PAGE_META['submissions'] = { title: 'Submissions', subtitle: 'Review and approve/reject weekly LinkedIn submissions' };
  PAGE_META['urgent-requests'] = { title: 'Urgent Requests', subtitle: 'Expedited (24h) certificate/LOR/portfolio processing requests' };
  PAGE_META['reminders'] = { title: 'Task Reminders', subtitle: 'Nudge inactive students who haven\'t submitted their weekly tasks' };
}

let _emailLogOffset = 0;
const _emailLogLimit = 20;
let _emailLogDebounce = null;

function debounceEmailLogs() {
  clearTimeout(_emailLogDebounce);
  _emailLogDebounce = setTimeout(loadEmailLogs, 300);
}

async function loadEmailLogs(offset = 0) {
  _emailLogOffset = offset;
  const type      = document.getElementById('email-log-type-filter')?.value || '';
  const recipient = document.getElementById('email-log-recipient-filter')?.value || '';
  const status    = document.getElementById('email-log-status-filter')?.value || '';
  const tbody     = document.getElementById('email-log-grid');
  const statsEl   = document.getElementById('email-log-stats');
  const pageEl    = document.getElementById('email-log-pagination');
  if (!tbody) return;

  tbody.innerHTML = LOADING_CARDS;

  const params = new URLSearchParams({ limit: _emailLogLimit, offset });
  if (type)      params.set('email_type', type);
  if (recipient) params.set('recipient',  recipient);
  if (status)    params.set('status',     status);

  try {
    const data = await api(`/api/admin/email/logs?${params}`);
    const logs = data.logs || [];
    const total = data.total || 0;

    // ── Stats bar ──────────────────────────────────────────────────────
    const sentCount   = logs.filter(l => l.status === 'sent').length;
    const failedCount = logs.filter(l => l.status === 'failed').length;
    if (statsEl) {
      statsEl.innerHTML = [
        { label: 'Total (page)', val: logs.length, color: 'var(--text-3)', bg: 'var(--neutral-wash)' },
        { label: 'Sent', val: sentCount, color: 'var(--ok)', bg: 'var(--ok-wash)' },
        { label: 'Failed', val: failedCount, color: 'var(--danger)', bg: 'var(--danger-wash)' },
        { label: 'Grand Total', val: total, color: 'var(--violet)', bg: 'var(--violet-wash)' },
      ].map(s => `<div style="padding:8px 16px;border-radius:8px;background:${s.bg};border:1px solid ${tint(s.color,20)};font-size:0.8rem;">
        <span style="color:var(--text-secondary);">${s.label}: </span>
        <strong style="color:${s.color};">${s.val}</strong>
      </div>`).join('');
    }

    // ── Table rows ────────────────────────────────────────────────────
    if (logs.length === 0) {
      tbody.innerHTML = emptyCards('📭', 'No emails match these filters');
    } else {
      tbody.innerHTML = logs.map(log => {
        const t = EMAIL_TYPE_LABELS[log.email_type] || { label: log.email_type, color: 'var(--text-3)', bg: 'var(--neutral-wash)' };
        const statusBadge = log.status === 'sent'
          ? '<span style="padding:2px 8px;border-radius:10px;background:var(--ok-wash);color:var(--ok);font-size:0.72rem;font-weight:600;">✅ Sent</span>'
          : log.status === 'failed'
            ? '<span style="padding:2px 8px;border-radius:10px;background:var(--danger-wash);color:var(--danger);font-size:0.72rem;font-weight:600;">❌ Failed</span>' + emailFailureDetail(log)
            : log.status === 'queued'
              // Durable outbox: waiting to send, or waiting to retry after an error / quota reset
              ? `<span title="${esc(log.error_message ? `Will retry automatically. Last error: ${log.error_message}` : 'Waiting to be sent')}" style="padding:2px 8px;border-radius:10px;background:var(--warn-wash);color:var(--warn);font-size:0.72rem;font-weight:600;">⏳ ${log.error_message ? 'Retrying' : 'Queued'}</span>`
              : `<span style="padding:2px 8px;border-radius:10px;background:var(--neutral-wash);color:var(--text-3);font-size:0.72rem;font-weight:600;">⏳ ${esc(log.status || 'pending')}</span>`;
        const subject = log.subject || '—';
        return emailCard(log, statusBadge, t);
      }).join('');
    }
    renderEmailLogPager(pageEl, offset, total, data.has_more);
  } catch (err) {
    tbody.innerHTML = emptyCards('⚠️', `Error loading logs: ${esc(err.message)}`);
  }
}

// One email as a card. The name opens that person's journey; the rest of the card opens the
// email itself (its body is fetched only then, so the list stays small).
function emailCard(log, statusBadge, t, extra = '') {
        const subject = log.subject || '—';
        const who = log.student_name || log.recipient_name || log.recipient_email || '—';
        const open = log.has_body ? ` onclick="openEmailLog(${Number(log.id)})" title="Open the email"` : ' style="cursor:default"';
        return `
        <article class="sc-card is-mail"${open}>
          ${personTop(who, log.student_id, esc(log.recipient_email || ''), `<span class="sc-type" style="background:${t.bg};color:${t.color};">${esc(t.label)}</span>`)}
          <div class="sc-subject">📄 ${esc(subject)}</div>
          <div class="sc-tags">${statusBadge}</div>
          <div class="sc-foot"><span class="sc-when" title="${esc(fmtDateTime(log.sent_at))}">${esc(fmtDateTime(log.sent_at))}</span>
            <div class="sc-engage">${emailEngagementBadges(log)}</div></div>${extra}
        </article>`;
}

// `hasMore` comes from the server fetching one extra row, so Next is exact even while the
// total (cached for a few minutes) lags behind.
function renderEmailLogPager(pageEl, offset, total, hasMore) {
    const more = typeof hasMore === 'boolean' ? hasMore : offset + _emailLogLimit < total;
    if (pageEl) {
      const page = Math.floor(offset / _emailLogLimit) + 1;
      const totalPages = Math.ceil(total / _emailLogLimit);
      pageEl.innerHTML = `
        <span>${total} total emails · Page ${page} of ${Math.max(1, totalPages)}</span>
        <div style="display:flex;gap:8px;">
          <button class="btn btn-ghost" style="padding:4px 12px;font-size:0.78rem;"
            onclick="loadEmailLogs(${Math.max(0, offset - _emailLogLimit)})" ${offset === 0 ? 'disabled' : ''}>← Prev</button>
          <button class="btn btn-ghost" style="padding:4px 12px;font-size:0.78rem;"
            onclick="loadEmailLogs(${offset + _emailLogLimit})" ${more ? '' : 'disabled'}>Next →</button>
        </div>`;
    }
}

const EMAIL_FAILURE_LABELS = {
  quota_exhausted:   'Out of daily quota',
  recipient_refused: 'Recipient refused',
  smtp_error:        'SMTP error',
  not_configured:    'SMTP not configured',
  interrupted:       'Interrupted mid-send (may not have gone out)',
};

// Reason (stored in error_message as "<code>: <detail>") + a Resend button, under a Failed badge.
// Rows that failed before reasons were recorded have no error_message and show "Reason not recorded".
function emailFailureDetail(log, allowResend = true) {
  const raw = log.error_message || '';
  const m = raw.match(/^(\w+):\s*([\s\S]*)$/);
  const label = m ? (EMAIL_FAILURE_LABELS[m[1]] || m[1]) : (raw ? raw.split(':')[0] : 'Reason not recorded');
  const detail = m ? m[2] : raw;
  const canResend = allowResend && !!log.has_body;
  return `<div style="margin-top:4px;font-size:0.7rem;color:var(--text-secondary);max-width:180px;" title="${esc(detail)}">
      ${esc(label)}
    </div>${canResend ? `<button class="btn btn-ghost" style="margin-top:4px;padding:2px 10px;font-size:0.72rem;"
      onclick="event.stopPropagation(); resendEmailLog(${Number(log.id)}, this)">↻ Resend</button>` : ''}`;
}

async function resendEmailLog(id, btn) {
  if (btn) { btn.disabled = true; btn.textContent = 'Sending…'; }
  try {
    const res = await api(`/api/admin/email/logs/${id}/resend`, { method: 'POST' });
    if (res.status === 'sent') toast('Email resent');
    else toast(`Resend failed: ${res.error || 'unknown error'}`, 'error');
  } catch (err) {
    toast(`Resend failed: ${err.message}`, 'error');
  }
  loadEmailLogs(_emailLogOffset);
  loadFailedEmails();
}

// Renders per-row delivery/open/click/bounce/spam badges from email_logs tracking columns.
// These columns are only populated once the Brevo webhook is configured (see /api/webhooks/brevo) —
// rows sent before that will show "No tracking data" here even though they were sent successfully.
function emailEngagementBadges(log) {
  const chips = [];
  if (log.opened_at) chips.push(`<span title="Opened${log.opened_count > 1 ? ' ' + log.opened_count + 'x' : ''}" style="color:var(--ok);">👁️ Opened${log.opened_count > 1 ? ' ×' + log.opened_count : ''}</span>`);
  if (log.clicked_at) chips.push(`<span title="Link clicked${log.clicked_count > 1 ? ' ' + log.clicked_count + 'x' : ''}" style="color:var(--info);">🔗 Clicked</span>`);
  if (log.spam_reported_at) chips.push(`<span title="Recipient marked this as spam" style="color:var(--danger);">🚫 Spam</span>`);
  if (log.bounced_at) chips.push(`<span title="Bounce type: ${log.bounce_type || 'unknown'}" style="color:var(--warn);">⚠️ Bounced</span>`);
  if (log.unsubscribed_at) chips.push(`<span style="color:var(--text-3);">🔕 Unsubscribed</span>`);
  if (!chips.length && log.delivered_at) chips.push(`<span style="color:var(--text-3);">📬 Delivered</span>`);
  if (!chips.length) return '<span style="color:var(--text-muted);font-size:0.72rem;">—</span>';
  return `<div style="display:flex;flex-wrap:wrap;gap:4px 10px;font-size:0.72rem;font-weight:600;">${chips.join('')}</div>`;
}

// All-time aggregate deliverability/engagement stats (independent of the current page/filters)
async function loadEmailAggStats() {
  const el = document.getElementById('email-agg-stats');
  if (!el) return;
  try {
    const data = await api('/api/admin/email/stats');
    const total = data.total || 0;
    const pct = (n) => total ? Math.round((n || 0) / total * 100) : 0;
    const cards = [
      { label: 'Sent',      val: data.sent || 0,      color: 'var(--text-3)' },
      { label: 'Failed',    val: data.failed || 0,     color: 'var(--danger)' },
      { label: 'Delivered', val: data.delivered || 0,  color: 'var(--info)', pct: pct(data.delivered) },
      { label: 'Opened',    val: data.opened || 0,     color: 'var(--ok)', pct: pct(data.opened) },
      { label: 'Clicked',   val: data.clicked || 0,    color: 'var(--violet)', pct: pct(data.clicked) },
      { label: 'Bounced',   val: data.bounced || 0,    color: 'var(--warn)', pct: pct(data.bounced) },
      { label: 'Marked Spam', val: data.spam_reported || 0, color: 'var(--danger)', pct: pct(data.spam_reported) },
    ];
    el.innerHTML = cards.map(c => `<div style="padding:10px 16px;border-radius:8px;background:${tint(c.color,8)};border:1px solid ${tint(c.color,20)};font-size:0.8rem;min-width:110px;">
      <div style="color:var(--text-secondary);font-size:0.72rem;text-transform:uppercase;letter-spacing:.04em;margin-bottom:4px;">${c.label}</div>
      <div style="color:${c.color};font-weight:700;font-size:1.1rem;">${c.val}${c.pct !== undefined ? ` <span style="font-size:0.72rem;font-weight:600;opacity:0.8;">(${c.pct}%)</span>` : ''}</div>
    </div>`).join('');
    if (!total) {
      el.innerHTML += `<div style="font-size:0.78rem;color:var(--text-secondary);align-self:center;">No emails logged yet.</div>`;
    }
  } catch (err) {
    el.innerHTML = `<div style="font-size:0.78rem;color:var(--danger);">Failed to load stats: ${err.message}</div>`;
  }
}

// Per-account Brevo credits left today (Brevo's own counter when its API key works, else our estimate)
async function loadEmailQuota() {
  const el = document.getElementById('email-quota-accounts');
  if (!el) return;
  try {
    const data = await api('/api/admin/email/quota');
    const accounts = data.accounts || [];
    setEmailStatusBadge(data, accounts);
    if (!accounts.length) {
      el.innerHTML = '<div style="font-size:0.8rem;color:var(--text-secondary);">No Brevo accounts configured.</div>';
      return;
    }
    el.innerHTML = accounts.map((a, i) => {
      const cap = a.daily_credits || 300;
      const left = Math.max(0, a.credits_left ?? 0);
      const pctLeft = Math.round(left / cap * 100);
      const color = a.exhausted || pctLeft <= 0 ? 'var(--danger)' : pctLeft <= 10 ? 'var(--warn)' : 'var(--ok)';
      const source = a.credits_source === 'brevo'
        ? 'live from Brevo'
        : `estimated from our logs (${a.used_today} sent today) — Brevo API key not working`;
      return `<div style="background:var(--bg-card-hover);border:1px solid var(--border);border-radius:10px;padding:14px 16px;">
        <div style="display:flex;justify-content:space-between;gap:8px;margin-bottom:8px;">
          <div style="font-family:var(--font-mono);font-size:0.8rem;color:var(--text-primary);overflow:hidden;text-overflow:ellipsis;">${esc(a.account)}</div>
          <div style="font-size:0.7rem;color:var(--text-secondary);flex-shrink:0;">${i === 0 ? 'Primary' : 'Backup'}</div>
        </div>
        <div style="font-size:1.25rem;font-weight:700;color:${color};">${left} <span style="font-size:0.8rem;font-weight:500;color:var(--text-secondary);">/ ${cap} left${a.exhausted ? ' · OUT' : ''}</span></div>
        <div style="height:6px;border-radius:3px;background:var(--border);margin:8px 0 6px;overflow:hidden;">
          <div style="height:100%;width:${pctLeft}%;background:${color};"></div>
        </div>
        <div style="font-size:0.72rem;color:var(--text-secondary);">${source}</div>
      </div>`;
    }).join('');
  } catch (err) {
    el.innerHTML = `<div style="font-size:0.8rem;color:var(--danger);">Failed to load quota: ${esc(err.message)}</div>`;
  }
}

// ─── Status badge ─────────────────────────────────────────────────────────────
function setEmailStatusBadge(data, accounts) {
  const badge = document.getElementById('email-status-badge');
  const fromEl = document.getElementById('email-from-display');
  if (fromEl && data.from_email) fromEl.textContent = data.from_email;
  if (!badge) return;
  const live = accounts.filter(a => !a.exhausted).length;
  const [text, tone] = data.email_enabled === false ? ['Email switched off', 'danger']
    : !accounts.length ? ['No Brevo account set up', 'danger']
    : live ? [`Sending · ${live} of ${accounts.length} accounts have credits`, 'ok']
    : ['Out of credits until 05:30 IST', 'warn'];
  badge.style.background = `var(--${tone}-wash)`;
  badge.style.borderColor = `var(--${tone}-line)`;
  badge.style.color = `var(--${tone})`;
  badge.textContent = `● ${text}`;
}

// ─── Open one email ───────────────────────────────────────────────────────────
async function openEmailLog(id) {
  const iframe = document.getElementById('email-body-iframe');
  if (iframe) iframe.srcdoc = '<p style="font-family:sans-serif;color:#71717a;padding:24px;">Loading…</p>';
  openModal('email-body-modal');
  try {
    const e = await api(`/api/admin/email/logs/${Number(id)}`);
    if (iframe) iframe.srcdoc = e.body || '<p style="font-family:sans-serif;padding:24px;">No copy of this email was stored.</p>';
  } catch (err) {
    if (iframe) iframe.srcdoc = `<p style="font-family:sans-serif;color:#b91c1c;padding:24px;">${esc(err.message)}</p>`;
  }
}

// ─── Failed emails ────────────────────────────────────────────────────────────
const FAILED_GROUPS = [
  { key: 'needs_action', label: 'Needs action', tone: 'danger', empty: 'Nothing to resend. Every failed email is handled.' },
  { key: 'retrying',     label: 'Retrying',     tone: 'warn',   empty: 'Nothing waiting for an automatic retry.' },
  { key: 'no_action',    label: 'No action needed', tone: 'neutral', empty: 'None.' },
  { key: 'resolved',     label: 'Resolved later', tone: 'ok',   empty: 'None.' },
];
let _failedData = null;
let _failedGroup = 'needs_action';

async function loadFailedEmails() {
  const grid = document.getElementById('failed-email-grid');
  if (!grid) return;
  grid.innerHTML = LOADING_CARDS;
  try {
    _failedData = await api('/api/admin/email/failed');
    renderFailedEmails();
  } catch (err) {
    grid.innerHTML = emptyCards('⚠️', esc(err.message));
  }
}

function setFailedGroup(key) {
  _failedGroup = key;
  renderFailedEmails();
}

function renderFailedEmails() {
  const grid = document.getElementById('failed-email-grid');
  const chips = document.getElementById('failed-email-chips');
  const btn = document.getElementById('failed-resend-all-btn');
  if (!grid || !_failedData) return;
  const counts = _failedData.counts || {};
  if (chips) chips.innerHTML = FAILED_GROUPS.map(g => {
    const on = g.key === _failedGroup;
    return `<button type="button" class="chip${on ? ' is-on' : ''}" aria-pressed="${on}" onclick="setFailedGroup('${g.key}')">${esc(g.label)} · ${Number(counts[g.key] || 0)}</button>`;
  }).join('');
  if (btn) btn.hidden = !(counts.needs_action > 0);
  const group = FAILED_GROUPS.find(g => g.key === _failedGroup);
  const rows = (_failedData.groups || {})[_failedGroup] || [];
  if (!rows.length) { grid.innerHTML = emptyCards(_failedGroup === 'needs_action' ? '✅' : '📭', esc(group.empty)); return; }
  grid.innerHTML = rows.map(log => {
    const t = EMAIL_TYPE_LABELS[log.email_type] || { label: log.email_type, color: 'var(--text-3)', bg: 'var(--neutral-wash)' };
    const reason = log.status === 'queued'
      ? `<span style="padding:2px 8px;border-radius:10px;background:var(--warn-wash);color:var(--warn);font-size:0.72rem;font-weight:600;">⏳ ${log.next_attempt_at ? 'Next try ' + esc(fmtDateTime(log.next_attempt_at)) : 'Queued'}</span>`
      : `<span style="padding:2px 8px;border-radius:10px;background:var(--danger-wash);color:var(--danger);font-size:0.72rem;font-weight:600;">❌ Failed</span>` + emailFailureDetail(log, _failedGroup === 'needs_action');
    const why = `<div style="font-size:0.74rem;color:var(--text-secondary);margin-top:6px;">${esc(log.why || '')}</div>`;
    return emailCard(log, reason, t, why);
  }).join('') + (_failedData.capped ? `<div class="sc-empty"><div>Showing the newest ${rows.length}. Older failures are in the log below.</div></div>` : '');
}

async function resendAllFailed(btn) {
  const n = (_failedData?.counts || {}).needs_action || 0;
  if (!n || !confirm(`Resend ${n} failed email${n === 1 ? '' : 's'} now?`)) return;
  if (btn) { btn.disabled = true; btn.textContent = 'Sending…'; }
  try {
    const r = await api('/api/admin/email/failed/resend', { method: 'POST' });
    const msg = `${r.sent} sent${r.failed ? `, ${r.failed} failed` : ''}${r.left ? `, ${r.left} left (out of credits?)` : ''}`;
    toast(msg, r.failed ? 'error' : undefined);
  } catch (err) {
    toast(`Resend failed: ${err.message}`, 'error');
  }
  if (btn) { btn.disabled = false; btn.textContent = '↻ Resend all that need it'; }
  loadFailedEmails();
  loadEmailLogs(_emailLogOffset);
}
