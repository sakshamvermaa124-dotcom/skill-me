// ============================================================
// SkillMe dashboard — Internships (one account, many internships)
// backend: GET /api/students/dashboard → applications[] + the full view of one of them
//
//   Sidebar      → .ix-switcher under the logo: the internship that's open; click to see all
//   Home header  → .ix-chip under the greeting (tablet / phone): same list, as a sheet on phones
//   Home         → #ix-next-slot: "what's next" once this internship is finished and issued
//   Under review → the person's other internships inside the under-review card, one tap each
//
// Switching reloads the page on purpose. Every piece of state on the dashboard (tasks, payment
// state, popups, cached certificate links) belongs to one internship, so a clean load is the
// simplest guarantee that nothing from one internship can appear inside another.
// The list itself only says whether credentials are issued, never their IDs or links: those
// stay behind each internship's own payment check on the server.
// ============================================================
(function () {
  'use strict';

  var SID_KEY = 'skillme_sid'; // sessionStorage, shared with dashboard.js

  // slug → [label, monogram, hue]. Labels match the apply form and quiz.
  var TRACKS = {
    'web-dev': ['Full Stack Engineer', 'FS', 14], 'python': ['Python Engineering', 'Py', 210],
    'ml': ['Machine Learning', 'ML', 265], 'devops': ['DevOps / CI-CD', 'DO', 190],
    'ui-ux': ['UI/UX Design', 'UX', 325], 'react': ['Frontend Engineer', 'FE', 196],
    'nodejs': ['Backend Engineer', 'BE', 145], 'java': ['Java / Spring Boot', 'Jv', 24],
    'data-science': ['Data Science', 'DS', 232], 'flutter': ['App Developer', 'AD', 202],
    'cpp': ['C++ / Algorithms', 'C+', 250], 'cloud': ['Cloud / AWS', 'AW', 34],
    'cybersecurity': ['Cybersecurity', 'CS', 356], 'genai': ['Generative AI', 'AI', 285],
    'sql': ['SQL / Databases', 'SQ', 174], 'ai-engineer': ['AI Engineer', 'AE', 300],
    'fde': ['Forward Deployed Engineer', 'FD', 160], 'sde': ['SDE / SWE', 'SW', 220],
    'ai-pm': ['AI Product Management', 'PM', 44], 'qa': ['Software Quality', 'QA', 100],
  };

  // A natural next track after each one (filtered by what the person already holds).
  var NEXT = {
    'web-dev': ['react', 'nodejs', 'devops'], 'python': ['data-science', 'ml', 'genai'],
    'ml': ['genai', 'ai-engineer', 'data-science'], 'data-science': ['ml', 'sql', 'genai'],
    'react': ['nodejs', 'web-dev', 'ui-ux'], 'nodejs': ['react', 'devops', 'sql'],
    'java': ['sde', 'sql', 'devops'], 'devops': ['cloud', 'cybersecurity', 'sde'],
    'cloud': ['devops', 'cybersecurity', 'ai-engineer'], 'cybersecurity': ['devops', 'cloud', 'python'],
    'ui-ux': ['react', 'ai-pm', 'web-dev'], 'flutter': ['react', 'nodejs', 'ui-ux'],
    'cpp': ['sde', 'python', 'java'], 'genai': ['ai-engineer', 'ml', 'fde'],
    'sql': ['data-science', 'python', 'nodejs'], 'ai-engineer': ['genai', 'fde', 'ml'],
    'fde': ['ai-engineer', 'genai', 'sde'], 'sde': ['cpp', 'java', 'devops'],
    'ai-pm': ['genai', 'ui-ux', 'ai-engineer'], 'qa': ['sde', 'devops', 'python'],
  };
  var POPULAR = ['genai', 'ai-engineer', 'sde', 'data-science', 'react', 'devops', 'python'];

  var STAGES = {
    in_progress: { label: 'In progress', tone: 'accent' },
    completed: { label: 'Completed', tone: 'ok' },
    under_review: { label: 'Under review', tone: 'info' },
    closed: { label: 'Closed', tone: 'muted' },
  };

  var ICON = {
    updown: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m7 15 5 5 5-5"/><path d="m7 9 5-5 5 5"/></svg>',
    down: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>',
    check: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>',
    plus: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>',
    arrow: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
    close: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>',
  };

  var state = { apps: [], current: null, data: null, open: false, lastTrigger: null };

  // ── Helpers ────────────────────────────────────────────────
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function slugOf(a) {
    var raw = String((a && (a.domain_slug || a.domain)) || '').toLowerCase().trim();
    if (TRACKS[raw]) return raw;
    var dashed = raw.replace(/[^a-z0-9+]+/g, '-').replace(/^-|-$/g, '');
    if (TRACKS[dashed]) return dashed;
    for (var k in TRACKS) if (TRACKS[k][0].toLowerCase() === raw) return k;
    return raw;
  }
  function meta(slug) { return TRACKS[slug] || [null, null, 220]; }
  function nameOf(a) { return meta(slugOf(a))[0] || a.domain_label || a.domain || 'Internship'; }
  function monogram(a) {
    var m = meta(slugOf(a))[1];
    if (m) return m;
    var words = nameOf(a).replace(/[^A-Za-z ]/g, ' ').trim().split(/\s+/);
    return ((words[0] || 'I')[0] + ((words[1] || '')[0] || '')).toUpperCase();
  }

  // Older backends send no stage: derive it the same way the server does.
  function stageOf(a) {
    if (a.stage && STAGES[a.stage]) return a.stage;
    var e = a.enrollment_status;
    if (e === 'dropped' || (!e && (a.status === 'dropped' || a.status === 'rejected'))) return 'closed';
    if (!e) return 'under_review';
    if (e === 'completed' || a.credentials === 'issued' || Number(a.weeks_done) >= 4) return 'completed';
    return 'in_progress';
  }

  function detail(a) {
    var st = stageOf(a);
    var done = Number(a.weeks_done) || 0, total = Number(a.total_weeks) || 4;
    if (st === 'under_review') return a.status === 'shortlisted' ? 'Shortlisted' : 'Application under review';
    if (st === 'closed') return a.status === 'rejected' && !a.enrollment_status ? 'Application not accepted' : 'No longer active';
    if (a.credentials === 'issued') return 'Credentials issued';
    if (a.credentials === 'ready') return 'Credentials ready to issue';
    if (st === 'completed') return 'All ' + total + ' weeks approved';
    return done + ' of ' + total + ' weeks approved';
  }

  function tile(a, size) {
    var h = meta(slugOf(a))[2];
    return '<span class="ix-tile' + (size ? ' ix-tile--' + size : '') + '" style="--ix-h:' + h + '" aria-hidden="true">' + esc(monogram(a)) + '</span>';
  }

  function pill(a) {
    var s = STAGES[stageOf(a)];
    return '<span class="ix-pill is-' + s.tone + '">' + esc(s.label) + '</span>';
  }

  function segments(a) {
    var st = stageOf(a);
    if (st === 'under_review' || st === 'closed') return '';
    var done = Math.min(4, Number(a.weeks_done) || 0), out = '';
    for (var i = 1; i <= 4; i++) out += '<i' + (i <= done ? ' class="on"' : '') + '></i>';
    return '<span class="ix-segs" aria-hidden="true">' + out + '</span>';
  }

  function isCurrent(a) { return state.current && Number(a.student_id) === Number(state.current.student_id); }

  // ── Switching ──────────────────────────────────────────────
  function choose(sid) {
    var app = state.apps.filter(function (a) { return Number(a.student_id) === Number(sid); })[0];
    if (!app) return;
    if (isCurrent(app)) { close(); return; }
    try { sessionStorage.setItem(SID_KEY, String(app.student_id)); } catch (e) { /* storage off */ }
    close(true);
    var veil = document.createElement('div');
    veil.className = 'ix-veil';
    veil.setAttribute('role', 'status');
    veil.innerHTML = '<div class="ix-veil-card">' + tile(app, 'lg') +
      '<div><p class="ix-veil-kicker">Opening</p><p class="ix-veil-name">' + esc(nameOf(app)) + '</p></div>' +
      '<span class="ix-spinner" aria-hidden="true"></span></div>';
    document.body.appendChild(veil);
    requestAnimationFrame(function () { veil.classList.add('is-in'); });
    // A full load: nothing from the internship we're leaving survives in memory.
    window.location.replace(window.location.pathname);
  }

  // ── The list (shared by the popover, the sheet and the under-review card) ──
  function itemHtml(a) {
    var cur = isCurrent(a);
    var attention = !cur && a.credentials === 'ready';
    return '<button type="button" class="ix-item' + (cur ? ' is-current' : '') + '" data-sid="' + esc(a.student_id) + '"' +
      (cur ? ' aria-current="true"' : '') + '>' +
      tile(a) +
      '<span class="ix-item-body">' +
        '<span class="ix-item-top"><span class="ix-item-name">' + esc(nameOf(a)) + '</span>' + pill(a) + '</span>' +
        '<span class="ix-item-sub">' + (attention ? '<i class="ix-attn" aria-hidden="true"></i>' : '') + esc(detail(a)) + '</span>' +
        segments(a) +
      '</span>' +
      '<span class="ix-item-end">' + (cur ? ICON.check : ICON.arrow) + '</span>' +
    '</button>';
  }

  function listHtml() {
    // Current first, then the rest in the server's order (newest first).
    var cur = state.apps.filter(isCurrent);
    var rest = state.apps.filter(function (a) { return !isCurrent(a); });
    return cur.concat(rest).map(itemHtml).join('');
  }

  function bindItems(root) {
    root.querySelectorAll('.ix-item[data-sid]').forEach(function (btn) {
      btn.addEventListener('click', function () { choose(btn.getAttribute('data-sid')); });
    });
  }

  // ── Popover / bottom sheet ─────────────────────────────────
  function ensureMenu() {
    var menu = document.getElementById('ix-menu');
    if (menu) return menu;
    var backdrop = document.createElement('div');
    backdrop.className = 'ix-backdrop';
    backdrop.id = 'ix-backdrop';
    backdrop.hidden = true;
    backdrop.addEventListener('click', function () { close(); });
    menu = document.createElement('div');
    menu.className = 'ix-menu';
    menu.id = 'ix-menu';
    menu.hidden = true;
    menu.setAttribute('role', 'dialog');
    menu.setAttribute('aria-modal', 'false');
    menu.setAttribute('aria-labelledby', 'ix-menu-title');
    menu.setAttribute('data-lenis-prevent', '');
    document.body.appendChild(backdrop);
    document.body.appendChild(menu);
    menu.addEventListener('keydown', onMenuKey);
    return menu;
  }

  function renderMenu() {
    var menu = ensureMenu();
    var n = state.apps.length;
    menu.innerHTML =
      '<div class="ix-grab" aria-hidden="true"></div>' +
      '<div class="ix-menu-head">' +
        '<p id="ix-menu-title" class="ix-menu-title">Your internships <span class="ix-count">' + n + '</span></p>' +
        '<button type="button" class="ix-menu-close" aria-label="Close">' + ICON.close + '</button>' +
      '</div>' +
      '<div class="ix-list">' + listHtml() + '</div>' +
      '<div class="ix-menu-foot">' +
        '<a class="ix-new" href="/quiz?next=1">' +
          '<span class="ix-new-icon">' + ICON.plus + '</span>' +
          '<span class="ix-new-text"><span class="ix-new-title">Start a new internship</span>' +
          '<span class="ix-new-sub">Same account and email. Each one gets its own tasks and documents.</span></span>' +
        '</a>' +
      '</div>';
    menu.querySelector('.ix-menu-close').addEventListener('click', function () { close(); });
    bindItems(menu);
  }

  function isSheet() { return window.matchMedia('(max-width: 767px)').matches; }

  function position(menu, trigger) {
    menu.style.left = menu.style.top = menu.style.width = '';
    if (isSheet()) return;
    var r = trigger.getBoundingClientRect();
    var width = 340, gap = 8, vw = window.innerWidth, vh = window.innerHeight;
    var rail = r.width < 120; // tablet rail: open beside it, not under it
    var left = rail ? r.right + 12 : r.left;
    var top = rail ? r.top : r.bottom + gap;
    left = Math.max(12, Math.min(left, vw - width - 12));
    menu.style.width = width + 'px';
    menu.style.left = left + 'px';
    menu.style.top = Math.max(12, Math.min(top, vh - 120)) + 'px';
    menu.style.maxHeight = Math.max(240, vh - top - 16) + 'px';
  }

  function open(trigger) {
    renderMenu();
    var menu = document.getElementById('ix-menu');
    var backdrop = document.getElementById('ix-backdrop');
    state.open = true;
    state.lastTrigger = trigger;
    menu.classList.toggle('is-sheet', isSheet());
    menu.hidden = false;
    backdrop.hidden = false;
    position(menu, trigger);
    document.querySelectorAll('.ix-trigger, .ix-chip').forEach(function (t) { t.setAttribute('aria-expanded', 'true'); });
    requestAnimationFrame(function () {
      menu.classList.add('is-open');
      backdrop.classList.add('is-open');
      var first = menu.querySelector('.ix-item.is-current') || menu.querySelector('.ix-item');
      if (first) first.focus({ preventScroll: true });
    });
    document.addEventListener('mousedown', onOutside, true);
    window.addEventListener('resize', onResize);
  }

  function close(silent) {
    var menu = document.getElementById('ix-menu');
    var backdrop = document.getElementById('ix-backdrop');
    if (!menu || !state.open) return;
    state.open = false;
    menu.classList.remove('is-open');
    if (backdrop) backdrop.classList.remove('is-open');
    document.querySelectorAll('.ix-trigger, .ix-chip').forEach(function (t) { t.setAttribute('aria-expanded', 'false'); });
    document.removeEventListener('mousedown', onOutside, true);
    window.removeEventListener('resize', onResize);
    setTimeout(function () { if (!state.open) { menu.hidden = true; if (backdrop) backdrop.hidden = true; } }, 180);
    if (!silent && state.lastTrigger) state.lastTrigger.focus({ preventScroll: true });
  }

  function onOutside(e) {
    var menu = document.getElementById('ix-menu');
    if (!menu || menu.contains(e.target)) return;
    if (e.target.closest && e.target.closest('.ix-trigger, .ix-chip')) return;
    close(true);
  }
  function onResize() { if (state.open && state.lastTrigger) position(document.getElementById('ix-menu'), state.lastTrigger); }

  function onMenuKey(e) {
    var menu = document.getElementById('ix-menu');
    if (e.key === 'Escape') { e.preventDefault(); close(); return; }
    if (e.key === 'Tab') {
      // Keep focus inside while open; leaving it closes the menu.
      var f = Array.prototype.slice.call(menu.querySelectorAll('button, a[href]'));
      if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
      return;
    }
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp' && e.key !== 'Home' && e.key !== 'End') return;
    var items = Array.prototype.slice.call(menu.querySelectorAll('.ix-item, .ix-new'));
    var i = items.indexOf(document.activeElement);
    e.preventDefault();
    var next = e.key === 'Home' ? 0 : e.key === 'End' ? items.length - 1
      : (i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
    if (items[next]) items[next].focus();
  }

  function toggle(trigger) { if (state.open) close(); else open(trigger); }

  // ── Triggers ───────────────────────────────────────────────
  function attentionElsewhere() {
    return state.apps.some(function (a) { return !isCurrent(a) && a.credentials === 'ready'; });
  }

  function renderSidebar() {
    var old = document.getElementById('ix-switcher');
    if (old) old.remove();
    var logo = document.querySelector('#dash-sidebar .dash-sidebar-logo');
    if (!logo || !state.current) return;
    var a = state.current, n = state.apps.length;
    var idx = state.apps.length - state.apps.indexOf(a); // oldest = 1
    var wrap = document.createElement('div');
    wrap.className = 'ix-switcher';
    wrap.id = 'ix-switcher';
    wrap.innerHTML =
      '<p class="ix-eyebrow">' + (n > 1 ? 'Internship ' + idx + ' of ' + n : 'Your internship') + '</p>' +
      '<button type="button" class="ix-trigger" aria-haspopup="dialog" aria-expanded="false" aria-controls="ix-menu" ' +
        'title="' + esc(nameOf(a)) + ': switch internship">' +
        tile(a) +
        '<span class="ix-trigger-text">' +
          '<span class="ix-trigger-name">' + esc(nameOf(a)) + '</span>' +
          '<span class="ix-trigger-sub"><i class="ix-dot is-' + STAGES[stageOf(a)].tone + '" aria-hidden="true"></i>' + esc(STAGES[stageOf(a)].label) + '</span>' +
        '</span>' +
        '<span class="ix-trigger-icon">' + ICON.updown + '</span>' +
        (attentionElsewhere() ? '<i class="ix-attn ix-attn--corner" aria-hidden="true"></i><span class="sr-only">Another internship needs your attention</span>' : '') +
      '</button>';
    logo.insertAdjacentElement('afterend', wrap);
    var btn = wrap.querySelector('.ix-trigger');
    btn.addEventListener('click', function () { toggle(btn); });
  }

  function renderChip() {
    var old = document.getElementById('ix-chip');
    if (old) old.remove();
    var host = document.querySelector('#dash-header-el .mobile-profile-inline');
    if (!host || !state.current) return;
    var a = state.current;
    var chip = document.createElement('button');
    chip.type = 'button';
    chip.className = 'ix-chip';
    chip.id = 'ix-chip';
    chip.setAttribute('aria-haspopup', 'dialog');
    chip.setAttribute('aria-expanded', 'false');
    chip.setAttribute('aria-controls', 'ix-menu');
    chip.innerHTML = tile(a, 'sm') + '<span class="ix-chip-name">' + esc(nameOf(a)) + '</span>' +
      (state.apps.length > 1 ? '<span class="ix-chip-count">' + state.apps.length + '</span>' : '') +
      ICON.down + (attentionElsewhere() ? '<i class="ix-attn ix-attn--corner" aria-hidden="true"></i>' : '');
    chip.setAttribute('aria-label', 'Internship: ' + nameOf(a) + '. Switch internship');
    host.appendChild(chip);
    chip.addEventListener('click', function () { toggle(chip); });
    document.body.classList.add('has-ix');
  }

  // ── Home: what's next ──────────────────────────────────────
  function suggestions() {
    var held = {};
    state.apps.forEach(function (a) { held[slugOf(a)] = true; });
    var picks = [];
    (NEXT[slugOf(state.current)] || []).concat(POPULAR).forEach(function (s) {
      if (picks.length < 3 && !held[s] && TRACKS[s] && picks.indexOf(s) < 0) picks.push(s);
    });
    return picks;
  }

  function renderNext() {
    var old = document.getElementById('ix-next');
    if (old) old.remove();
    var a = state.current;
    if (!a || stageOf(a) !== 'completed' || a.credentials !== 'issued') return; // issue credentials first
    var anchor = document.getElementById('progress-section-el');
    if (!anchor) return;
    var first = (state.data && state.data.student && state.data.student.first_name) || a.first_name || '';
    var live = state.apps.filter(function (x) {
      return !isCurrent(x) && (stageOf(x) === 'in_progress' || stageOf(x) === 'under_review');
    })[0];

    var el = document.createElement('section');
    el.id = 'ix-next';
    el.className = 'ix-next' + (live ? ' is-underway' : '');
    el.setAttribute('aria-labelledby', 'ix-next-title');

    if (live) {
      el.innerHTML =
        '<div class="ix-next-copy">' +
          '<p class="ix-next-kicker">Your next internship</p>' +
          '<h2 id="ix-next-title" class="ix-next-title">' + esc(nameOf(live)) + ' is ' + (stageOf(live) === 'under_review' ? 'under review' : 'underway') + '</h2>' +
          '<p class="ix-next-text">' + esc(nameOf(a)) + ' is done and its credentials stay here. Switch any time from the menu at the top.</p>' +
        '</div>' +
        '<button type="button" class="ix-next-open" data-sid="' + esc(live.student_id) + '">' + tile(live) +
          '<span class="ix-next-open-text"><span class="ix-item-name">' + esc(nameOf(live)) + '</span><span class="ix-item-sub">' + esc(detail(live)) + '</span></span>' +
          '<span class="ix-next-open-cta">Open ' + ICON.arrow + '</span>' +
        '</button>';
      el.querySelector('.ix-next-open').addEventListener('click', function () { choose(live.student_id); });
    } else {
      var picks = suggestions();
      el.innerHTML =
        '<div class="ix-next-copy">' +
          '<p class="ix-next-kicker">' + ICON.check + 'Internship complete</p>' +
          '<h2 id="ix-next-title" class="ix-next-title">What’s next' + (first ? ', ' + esc(first) : '') + '?</h2>' +
          '<p class="ix-next-text">Start another internship on this account. Your ' + esc(nameOf(a)) +
            ' certificate stays right here, and the new track gets its own tasks, dates and documents.</p>' +
        '</div>' +
        '<div class="ix-next-side">' +
          (picks.length ? '<p class="ix-next-label">Picked for you after ' + esc(nameOf(a)) + '</p><div class="ix-picks">' +
            picks.map(function (s) {
              var fake = { domain_slug: s };
              return '<a class="ix-pick" href="/quiz?domain=' + encodeURIComponent(s) + '&amp;next=1">' + tile(fake, 'sm') +
                '<span class="ix-pick-name">' + esc(TRACKS[s][0]) + '</span>' + ICON.arrow + '</a>';
            }).join('') + '</div>' : '') +
          '<a class="ix-next-all" href="/quiz?next=1">Browse every track ' + ICON.arrow + '</a>' +
        '</div>';
    }
    anchor.insertAdjacentElement('afterend', el);
  }

  // ── Under-review card: the person's other internships ──────
  function renderUnenrolled() {
    var old = document.getElementById('ix-unenrolled');
    if (old) old.remove();
    var card = document.querySelector('#unenrolled-view .login-card');
    var a = state.current;
    if (!card || !a) return;
    if (stageOf(a) === 'under_review') {
      var title = document.getElementById('unenrolled-title');
      if (title) title.textContent = 'Your ' + nameOf(a) + ' application is under review';
    }
    if (state.apps.length < 2) return;
    var box = document.createElement('div');
    box.id = 'ix-unenrolled';
    box.className = 'ix-unenrolled';
    box.innerHTML = '<p class="ix-unenrolled-label">Your internships</p><div class="ix-list">' + listHtml() + '</div>';
    card.insertBefore(box, card.querySelector('.login-btn'));
    bindItems(box);
  }

  // ── Entry point (called by dashboard.js once data has loaded) ──
  function render(data) {
    state.data = data || {};
    state.apps = (state.data._applications || state.data.applications || []).slice();
    var sid = state.data.student && state.data.student.id;
    state.current = state.apps.filter(function (a) { return Number(a.student_id) === Number(sid); })[0] || null;
    if (!state.current && sid) {
      // Old backend without the list: still show the one internship that is open.
      state.current = { student_id: sid, domain: state.data.student.domain, first_name: state.data.student.first_name,
        enrollment_status: state.data.summary && state.data.summary.enrollment_status,
        weeks_done: state.data.summary && state.data.summary.completed_tasks,
        credentials: state.data.summary && state.data.summary.payment_status === 'paid' ? 'issued' : null };
      state.apps = [state.current];
    }
    if (!state.current) return;
    renderSidebar();
    renderChip();
    renderNext();
    renderUnenrolled();
  }

  window.SkillMeInternships = { render: render, open: choose };
})();
