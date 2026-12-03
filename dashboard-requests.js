// ============================================================
// SkillMe dashboard — Requests (one chance each, reviewed by the team)
// backend: services/change_request_service.py
//
//   Help panel  → #requests-card-slot   pick a request, give a reason, confirm, send; history below
//   Home panel  → #requests-notice-slot one line: under review / answered / AWS → DevOps hint
//
// The server decides what is offered (student.change_requests). The AWS → DevOps option and hint
// appear only when it lists switch_track, which it does only for an active Cloud / AWS internship.
// ============================================================
(function () {
  'use strict';

  var REASON_MIN = 10, REASON_MAX = 500;
  var DISMISS_KEY = 'skillme_req_notice_dismissed';

  var COPY = {
    start_date: {
      icon: '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
      what: 'Move your start up to 30 days later.',
      placeholder: 'e.g. My exams end on the 14th.',
    },
    withdraw: {
      icon: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5"/><path d="M21 12H9"/>',
      what: 'Leave the internship. All emails stop.',
      placeholder: 'e.g. I\'ve started a full-time job.',
    },
    switch_track: {
      icon: '<path d="M17 3l4 4-4 4"/><path d="M3 7h18"/><path d="M7 21l-4-4 4-4"/><path d="M21 17H3"/>',
      what: 'No card for AWS? DevOps uses free tools.',
      placeholder: 'e.g. AWS needs a card I can\'t add.',
    },
  };

  var STATUS = {
    pending: { label: 'Under review', tone: 'info' },
    approved: { label: 'Approved', tone: 'ok' },
    rejected: { label: 'Not approved', tone: 'warn' },
  };

  var ICON_INFO = '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>';
  var ICON_OK = '<path d="M20 6 9 17l-5-5"/>';
  var ICON_WARN = '<circle cx="12" cy="12" r="9"/><path d="M12 8v4M12 16h.01"/>';

  var open = null;       // request type whose form is open
  var flash = '';        // one-time confirmation after sending

  function esc(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }
  function ymd(v) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(v || ''));
    return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null;
  }
  function day(v) {
    var d = ymd(v);
    return d ? d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '';
  }
  function icon(paths, size) {
    return '<svg width="' + (size || 18) + '" height="' + (size || 18) + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + paths + '</svg>';
  }
  function state(student) { return student && student.change_requests; }
  function optionOf(st, type) { return (st.options || []).filter(function (o) { return o.type === type; })[0]; }

  function effect(type, date) {
    if (type === 'start_date') return date ? 'Your start date becomes ' + day(date) + '.' : 'Your start date moves to the day you pick.';
    if (type === 'switch_track') return 'You move to DevOps and start at Week 1.';
    if (type === 'withdraw') return 'Your internship closes. This can\'t be undone online.';
    return '';
  }

  // ── Home: one-line notice ─────────────────────────────────────────────────
  function renderNotice(student) {
    var slot = document.getElementById('requests-notice-slot');
    if (!slot) return;
    var st = state(student);
    if (!st) { slot.innerHTML = ''; return; }
    var reqs = st.requests || [];
    var pending = reqs.filter(function (r) { return r.status === 'pending'; })[0];
    var dismissed = '';
    try { dismissed = localStorage.getItem(DISMISS_KEY) || ''; } catch (e) { /* private mode */ }
    var recent = reqs.filter(function (r) {
      if (r.status === 'pending' || !r.resolved_at) return false;
      var t = new Date(String(r.resolved_at).replace(' ', 'T') + 'Z');
      return !isNaN(t) && (Date.now() - t.getTime()) < 14 * 864e5 && String(r.id) !== dismissed;
    })[0];
    var sw = optionOf(st, 'switch_track');

    var tone, ic, title, body, action, dismissId = '';
    if (pending) {
      tone = 'info'; ic = ICON_INFO;
      title = pending.label + ': under review';
      body = 'You\'ll see our answer here and by email.';
      action = 'View';
    } else if (recent) {
      var ok = recent.status === 'approved';
      tone = ok ? 'ok' : 'warn'; ic = ok ? ICON_OK : ICON_WARN;
      title = recent.label + ': ' + (ok ? 'approved' : 'not approved');
      body = ok ? (recent.outcome || 'Done.') : (recent.admin_note || 'Your internship continues as before.');
      action = 'Details';
      dismissId = String(recent.id);
    } else if (sw && sw.available) {
      tone = 'neutral'; ic = ICON_INFO;
      title = 'AWS asking for a card?';
      body = 'You can switch to DevOps instead. No card needed.';
      action = 'Switch';
    } else {
      slot.innerHTML = '';
      return;
    }
    slot.innerHTML =
      '<div class="req-notice" data-tone="' + tone + '" role="status">' +
        '<span class="req-notice-icon">' + icon(ic, 16) + '</span>' +
        '<p class="req-notice-text"><strong>' + esc(title) + '</strong> <span>' + esc(body) + '</span></p>' +
        '<button type="button" class="req-notice-btn" data-act="open">' + esc(action) + '</button>' +
        (dismissId ? '<button type="button" class="req-notice-x" data-act="dismiss" aria-label="Dismiss">' + icon('<path d="M18 6 6 18M6 6l12 12"/>', 14) + '</button>' : '') +
      '</div>';
    slot.querySelector('[data-act="open"]').addEventListener('click', function () {
      if (!pending && !recent && sw && sw.available) open = 'switch_track';
      if (current) renderCard(current);
      goToCard();
    });
    var x = slot.querySelector('[data-act="dismiss"]');
    if (x) x.addEventListener('click', function () {
      try { localStorage.setItem(DISMISS_KEY, dismissId); } catch (e) { /* ignore */ }
      slot.innerHTML = '';
    });
  }

  function goToCard() {
    if (typeof window.dashShowPanel === 'function') window.dashShowPanel('panel-guide');
    setTimeout(function () {
      var card = document.getElementById('requests-card');
      if (card) card.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 60);
  }

  // ── Help: the Requests card ───────────────────────────────────────────────
  function optionTile(o, st) {
    var c = COPY[o.type] || { icon: '', what: '' };
    var pendingHere = (st.requests || []).some(function (r) { return r.type === o.type && r.status === 'pending'; });
    var chip = '', sub = c.what, off = !o.available;
    if (pendingHere) chip = '<span class="req-chip" data-tone="info">Under review</span>';
    else if (o.used) chip = '<span class="req-chip">Used</span>';
    else if (!o.available && o.blocked_reason) sub = o.blocked_reason;
    return '<button type="button" class="req-opt' + (off ? ' is-off' : '') + (open === o.type ? ' is-open' : '') + (o.type === 'withdraw' ? ' is-danger' : '') + '"' +
      ' data-type="' + esc(o.type) + '"' + (o.available ? '' : ' disabled') +
      ' aria-expanded="' + (open === o.type) + '"' + (open === o.type ? ' aria-controls="req-form"' : '') + '>' +
        '<span class="req-opt-icon">' + icon(c.icon) + '</span>' +
        '<span class="req-opt-body"><span class="req-opt-label">' + esc(o.label) + '</span>' +
        '<span class="req-opt-what">' + esc(sub) + '</span></span>' +
        (chip || (o.available ? '<span class="req-opt-go">' + icon('<path d="m9 18 6-6-6-6"/>', 16) + '</span>' : '')) +
      '</button>';
  }

  function formHtml(type, st) {
    var c = COPY[type];
    var date = type === 'start_date'
      ? '<label class="req-field"><span class="req-label">New start date</span>' +
          '<input type="date" class="dash-input" id="req-date" min="' + esc(st.postpone_min) + '" max="' + esc(st.postpone_max) + '" required>' +
          '<span class="req-hint">' + esc(day(st.postpone_min)) + ' to ' + esc(day(st.postpone_max)) + '</span></label>'
      : '';
    return '<form class="req-form" id="req-form" novalidate data-type="' + esc(type) + '">' +
        date +
        '<label class="req-field"><span class="req-label">Reason <span class="req-count" id="req-reason-count">0/' + REASON_MAX + '</span></span>' +
          '<textarea class="dash-input" id="req-reason" maxlength="' + REASON_MAX + '" rows="2" placeholder="' + esc(c.placeholder) + '" required></textarea></label>' +
        '<p class="req-effect" id="req-effect">' + esc(effect(type)) + '</p>' +
        '<label class="req-ack"><input type="checkbox" id="req-ack"><span>I understand this is my only chance for this request.</span></label>' +
        '<p class="name-card-error" id="req-error" role="alert"></p>' +
        '<div class="req-actions">' +
          '<button type="button" class="cert-btn cert-btn-secondary" id="req-cancel">Cancel</button>' +
          '<button type="submit" class="cert-btn cert-btn-primary" id="req-send" disabled>Send request</button>' +
        '</div>' +
      '</form>';
  }

  function historyHtml(reqs) {
    if (!reqs.length) return '';
    return '<div class="req-history"><h4 class="req-history-title">Your requests</h4><ol class="req-list" role="list">' +
      reqs.map(function (r) {
        var s = STATUS[r.status] || STATUS.pending;
        var when = day(r.status === 'pending' ? r.created_at : r.resolved_at);
        var msg = r.status === 'approved' ? r.outcome
          : r.status === 'rejected' ? 'Your internship continues as before.'
          : 'We\'ll answer here and by email.';
        return '<li class="req-item" data-tone="' + s.tone + '">' +
          '<div class="req-item-top"><span class="req-item-label">' + esc(r.label) +
            (r.new_start_date ? ' <span class="req-item-meta">→ ' + esc(day(r.new_start_date)) + '</span>' : '') + '</span>' +
            '<span class="req-chip" data-tone="' + s.tone + '">' + esc(s.label) + '</span></div>' +
          (msg ? '<p class="req-item-msg">' + esc(msg) + '</p>' : '') +
          (r.admin_note ? '<p class="req-item-note">“' + esc(r.admin_note) + '” <span>SkillMe team</span></p>' : '') +
          '<p class="req-item-when">' + esc(when) + '</p>' +
        '</li>';
      }).join('') + '</ol></div>';
  }

  function renderCard(student) {
    var slot = document.getElementById('requests-card-slot');
    if (!slot) return;
    var st = state(student);
    if (!st) { slot.innerHTML = ''; return; }
    var opts = st.options || [];
    if (open && !(optionOf(st, open) || {}).available) open = null;

    slot.innerHTML =
      '<section class="name-card req-card" id="requests-card" aria-labelledby="req-title">' +
        '<div class="req-head">' +
          '<h3 class="name-card-title" id="req-title">Requests</h3>' +
          '<p class="name-card-sub">Ask for a change. If we approve it, it\'s done for you.</p>' +
        '</div>' +
        '<p class="req-rule">' + icon(ICON_INFO, 14) + '<span>One chance per request, even if it\'s not approved. One at a time.</span></p>' +
        (flash ? '<p class="req-flash" role="status">' + icon(ICON_OK, 15) + '<span>' + esc(flash) + '</span></p>' : '') +
        '<div class="req-list-opts">' + opts.map(function (o) {
          return '<div class="req-row' + (open === o.type ? ' is-open' : '') + '">' + optionTile(o, st) +
            (open === o.type ? formHtml(o.type, st) : '') + '</div>';
        }).join('') + '</div>' +
        historyHtml(st.requests || []) +
      '</section>';
    flash = '';

    Array.prototype.forEach.call(slot.querySelectorAll('.req-opt:not([disabled])'), function (btn) {
      btn.addEventListener('click', function () {
        open = open === btn.dataset.type ? null : btn.dataset.type;
        renderCard(student);
        var r = document.getElementById(open === 'start_date' ? 'req-date' : 'req-reason');
        if (r) r.focus();
      });
    });
    if (open) wireForm(student, st);
  }

  function wireForm(student, st) {
    var form = document.getElementById('req-form');
    var type = form.dataset.type;
    var reason = document.getElementById('req-reason');
    var date = document.getElementById('req-date');
    var ack = document.getElementById('req-ack');
    var send = document.getElementById('req-send');
    var err = document.getElementById('req-error');
    var count = document.getElementById('req-reason-count');
    var eff = document.getElementById('req-effect');

    function dateOk() { return !date || (date.value && date.value >= st.postpone_min && date.value <= st.postpone_max); }
    function update() {
      var n = reason.value.trim().length;
      count.textContent = reason.value.length + '/' + REASON_MAX;
      count.dataset.ok = n >= REASON_MIN ? '1' : '0';
      if (date) {
        eff.textContent = effect(type, dateOk() ? date.value : null);
        err.textContent = date.value && !dateOk() ? 'Pick a day from ' + day(st.postpone_min) + ' to ' + day(st.postpone_max) + '.' : '';
      }
      send.disabled = !(n >= REASON_MIN && dateOk() && ack.checked);
    }
    [reason, ack, date].forEach(function (el) { if (el) { el.addEventListener('input', update); el.addEventListener('change', update); } });
    document.getElementById('req-cancel').addEventListener('click', function () { open = null; renderCard(student); });
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      update();
      if (send.disabled) return;
      send.disabled = true;
      send.textContent = 'Sending…';
      err.textContent = '';
      var body = { student_id: student.id, request_type: type, reason: reason.value.trim() };
      if (date) body.new_start_date = date.value;
      fetch(API + '/api/students/change-requests', {
        method: 'POST',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(body),
      }).then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (data) {
          if (!res.ok) throw new Error(data.detail || 'Couldn\'t send your request. Please try again.');
          return data;
        });
      }).then(function (data) {
        student.change_requests = data;
        open = null;
        flash = 'Request sent. We\'ll answer here and by email.';
        render(student);
        var card = document.getElementById('requests-card');
        if (card) card.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }).catch(function (e2) {
        err.textContent = e2.message;
        send.textContent = 'Send request';
        update();
      });
    });
    update();
  }

  var current = null;
  function render(student) {
    current = student;
    renderCard(student);
    renderNotice(student);
  }

  window.renderChangeRequests = render;
  window.dashOpenRequests = goToCard;
  // dashboard.js can render before this deferred file loads: catch up with what it stored.
  if (window._dashStudent && !current) render(window._dashStudent);
})();
