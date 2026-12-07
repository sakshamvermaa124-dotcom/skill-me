// SkillMe admin console: Analytics → "Traffic sources" tab (key 'acquisition').
// Loaded with defer AFTER admin-analytics.js and uses its building blocks (an, anQuery, anPanel, anTable,
// anCanvas, anQueueChart, anBarOpts, num, pctTxt) plus admin.js helpers (api, esc, jsArg, fmtINR, cssColor).
// Data: GET /api/admin/analytics/sources (backend/services/traffic_sources_service.py) and
// GET /api/admin/analytics/sources/people for the applicant list. Every applicant is placed by FIRST
// touch, cleaned by backend/services/source_classifier.py. Styles: src-* in admin.css.

(function () {
  'use strict';

  const st = { key: null, data: null, people: null, peopleReq: 0, obs: null };

  // One colour per channel, the same everywhere in the tab (cards, bar, chart, chips).
  const CH_COLOR = {
    'Search': () => cssColor('--info'),
    'AI assistants': () => cssColor('--violet'),
    'Social': () => cssColor('--primary'),
    'Email': () => cssColor('--warn'),
    'Job & career sites': () => cssColor('--ok'),
    'Paid ads': () => cssColor('--danger'),
    'Other websites': () => '#0d9488',
    'Direct': () => cssColor('--text-3'),
    'Before tracking': () => cssColor('--line-strong'),
  };
  const chColor = ch => (CH_COLOR[ch] || (() => cssColor('--text-3')))();
  const dot = ch => `<span class="src-dot" style="background:${chColor(ch)}"></span>`;

  const mins = m => {
    if (m === null || m === undefined) return '—';
    if (m < 1) return '<1 min';
    if (m < 60) return `${Math.round(m)} min`;
    if (m < 1440) return `${Math.round(m / 60 * 10) / 10} h`;
    return `${Math.round(m / 1440 * 10) / 10} days`;
  };
  const visitorsCell = (v, rate) => v ? `${num(v)}${rate !== null && rate !== undefined ? ` <span class="an-bar-meta">${pctTxt(rate)} applied</span>` : ''}` : '<span class="an-bar-meta">—</span>';

  function kpi(label, value, sub) {
    return `<div class="web-kpi"><div class="web-kpi-label">${esc(label)}</div>
      <div class="web-kpi-value">${value}</div>${sub ? `<div class="web-kpi-sub">${sub}</div>` : ''}</div>`;
  }
  const sec = (id, title, note = '') =>
    `<div class="web-sec" id="src-${id}"><h3>${esc(title)}</h3>${note ? `<div class="an-note">${note}</div>` : ''}</div>`;
  const grid = (inner, col = 420) => `<div class="web-grid" style="--web-col:${col}px">${inner}</div>`;
  const showPeople = (attrs, title) => ` role="button" tabindex="0" title="${esc(title)}"
    onclick="srcPeopleFor(${attrs})" onkeydown="if(event.key==='Enter')this.click()"`;

  // ─── Summary ─────────────────────────────────────────────────────────────
  function summary(d) {
    const s = d.summary, w = d.web || {};
    const visitors = w.configured
      ? kpi('Website visitors', s.visitors !== null && s.visitors !== undefined ? num(s.visitors) : '—',
          s.visit_to_apply !== null && s.visit_to_apply !== undefined ? `${pctTxt(s.visit_to_apply)} of them applied` : 'from DataFast')
      : '';
    return `<div class="web-kpis">
      ${kpi('Applicants', num(s.applications), `${num(s.source_count)} different sources`)}
      ${visitors}
      ${kpi('Biggest channel', s.top_channel ? `${dot(s.top_channel.name)}${esc(s.top_channel.name)}` : '—',
        s.top_channel ? `${num(s.top_channel.applications)} applicants · ${pctTxt(s.top_channel.share)}` : '')}
      ${kpi('Top named source', s.top_source ? esc(s.top_source.name) : '—',
        s.top_source ? `${num(s.top_source.applications)} applicants · ${pctTxt(s.top_source.share)}` : 'not counting Direct')}
      ${kpi('Paid', num(s.paid), `${pctTxt(s.paid_rate)} of applicants · ${fmtINR(s.revenue_rupees)}`)}
      ${kpi('Time to apply', mins(s.median_minutes_to_apply), s.within_hour_pct !== null ? `median · ${pctTxt(s.within_hour_pct)} applied within an hour of their first visit` : '')}
    </div>`;
  }

  // ─── Channels ────────────────────────────────────────────────────────────
  function channels(d) {
    const list = d.channels.filter(c => c.applications || c.visitors);
    const total = list.reduce((a, c) => a + c.applications, 0) || 1;
    const bar = `<div class="src-share" role="img" aria-label="Share of applicants by channel">${list.filter(c => c.applications).map(c =>
      `<span style="width:${c.applications / total * 100}%;background:${chColor(c.channel)}" title="${esc(c.channel)}: ${num(c.applications)} (${pctTxt(c.share)})"></span>`).join('')}</div>`;
    const cards = list.map(c => `<div class="src-card an-click"${showPeople(jsArg(JSON.stringify({ channel: c.channel })), `See the ${c.applications} applicants from ${c.channel}`)}>
        <div class="src-card-top">${dot(c.channel)}<b>${esc(c.channel)}</b><span class="src-card-share">${pctTxt(c.share)}</span></div>
        <div class="src-card-num">${num(c.applications)} <small>applicants</small></div>
        <div class="src-card-meta">${num(c.paid)} paid${c.revenue_rupees ? ` · ${fmtINR(c.revenue_rupees)}` : ''} · ${pctTxt(c.paid_rate)} paid rate</div>
        ${c.visitors ? `<div class="src-card-meta">${num(c.visitors)} visitors · ${pctTxt(c.visit_to_apply)} applied</div>` : ''}
        <div class="src-card-help">${esc(c.help)}</div>
        ${c.top_sources.length && c.channel !== 'Direct' && c.channel !== 'Before tracking'
          ? `<div class="src-chips">${c.top_sources.map(t => `<span class="src-chip">${esc(t.name)} <b>${num(t.count)}</b></span>`).join('')}</div>` : ''}
      </div>`).join('');
    return sec('channels', 'Where people came from', 'Each applicant is counted once, by the first place they found SkillMe. Click a card to see the people.') +
      bar + `<div class="src-cards">${cards}</div>`;
  }

  // ─── Trend ───────────────────────────────────────────────────────────────
  function trend(d) {
    const t = d.trend;
    if (!t.buckets.length) return '';
    const label = iso => new Date(`${iso}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
    anQueueChart('chart-src-trend', { type: 'bar', data: {
      labels: t.buckets.map(label),
      datasets: Object.entries(t.series).map(([ch, data]) => ({ label: ch, data, backgroundColor: chColor(ch), borderRadius: 2, maxBarThickness: 36 })),
    }, options: anBarOpts({
      interaction: { mode: 'index', intersect: false },
      plugins: { legend: { position: 'top', align: 'start', labels: { color: cssColor('--text-2'), boxWidth: 10, font: { size: 11 } } } },
      scales: {
        x: { stacked: true, ticks: { color: cssColor('--text-3'), font: { size: 10 }, maxRotation: 0, autoSkip: true, maxTicksLimit: 10 }, grid: { display: false } },
        y: { stacked: true, beginAtZero: true, ticks: { color: cssColor('--text-3'), font: { size: 10 }, precision: 0, maxTicksLimit: 5 }, grid: { color: cssColor('--line') } },
      } }) });
    return sec('trend', 'Applicants over time', `${t.interval === 'week' ? 'Weekly (weeks start Monday)' : 'Daily'}, by application date in IST, coloured by channel. Hover a bar for the split.`) +
      anPanel('', '', anCanvas('chart-src-trend', 260));
  }

  // ─── Sources table ───────────────────────────────────────────────────────
  function sources(d) {
    const hasWeb = d.sources.some(s => s.visitors);
    const head = ['Source', ...(hasWeb ? ['Visitors'] : []), 'Applicants', 'Enrolled', 'Paid', 'Revenue', 'Time to apply', 'Top tracks', 'Top countries', 'Usual first page'];
    const rows = d.sources.map(s => `<tr${s.applications ? ' class="an-click"' + showPeople(jsArg(JSON.stringify({ source: s.source })), `See the applicants from ${s.source}`) : ''}>
      <td class="src-nowrap"><b>${dot(s.channel)}${esc(s.source)}</b><div class="an-bar-meta">${esc(s.channel)}</div></td>
      ${hasWeb ? `<td>${visitorsCell(s.visitors, s.visit_to_apply)}</td>` : ''}
      <td><b>${num(s.applications)}</b> <span class="an-bar-meta">${pctTxt(s.share)}</span></td>
      <td>${num(s.enrolled)}</td>
      <td>${num(s.paid)} <span class="an-bar-meta">${pctTxt(s.paid_rate)}</span></td>
      <td>${s.revenue_rupees ? fmtINR(s.revenue_rupees) : '—'}</td>
      <td>${mins(s.median_minutes_to_apply)}</td>
      <td class="an-bar-meta">${s.top_tracks.map(t => `${esc(t.name)} (${t.count})`).join('<br>') || '—'}</td>
      <td class="an-bar-meta">${s.top_countries.map(t => `${esc(t.name)} (${t.count})`).join(', ') || '—'}</td>
      <td class="an-bar-meta web-trunc" title="${esc(s.top_landing || '')}">${esc(s.top_landing || '—')}</td></tr>`);
    const note = hasWeb
      ? 'Visitors come from DataFast (anonymous, so some ad-blocked visits are missing). Applicants come from our own database. "Time to apply" is the median gap between their first visit and the application.'
      : '"Time to apply" is the median gap between a person\'s first visit and their application.';
    return sec('sources', 'Every source', `${note} Click a row to see the people.`) +
      anPanel('', '', anTable(head, rows, 'No applicants in this range.').replace('<table>', '<table class="src-table">'));
  }

  // ─── Pages, referrers ────────────────────────────────────────────────────
  function rankRows(items, labelFn, valueFn, clickFn) {
    if (!items.length) return '<div class="web-empty">Nothing in this range.</div>';
    const top = Math.max(1, ...items.map(valueFn));
    const body = items.map(r => {
      const lab = labelFn(r), v = valueFn(r);
      const click = clickFn ? showPeople(clickFn(r), 'See these applicants') : '';
      return `<div class="web-row${clickFn ? ' an-click src-row-click' : ''}"${click}><div class="web-row-bar" style="width:${Math.max(1.5, v / top * 100)}%"></div>
        <div class="web-row-label" title="${esc(lab.title)}">${lab.html}</div>
        <div class="web-row-val2" title="Paid">${num(r.paid)} paid</div><div class="web-row-val">${num(v)}</div></div>`;
    }).join('');
    const more = items.length > 8 ? `<button class="web-more" type="button" data-more="Show all ${items.length}" onclick="webToggle(this)">Show all ${items.length}</button>` : '';
    return `<div class="web-list-head"><span></span><span>Paid · Applicants</span></div><div class="web-list">${body}</div>${more}`;
  }

  function pages(d) {
    const lp = rankRows(d.landing_pages,
      r => ({ html: `${esc(r.path)} <span class="web-dim">${r.top_sources.map(t => esc(t.name)).join(', ')}</span>`, title: r.path }),
      r => r.applications, r => jsArg(JSON.stringify({ landing: r.path })));
    const rf = rankRows(d.referrers,
      r => ({ html: `${dot(r.channel)}${esc(r.referrer)}`, title: `${r.referrer} → counted as ${r.source}` }),
      r => r.applications, null);
    return sec('pages', 'First page and referring site', 'The page each applicant first landed on, and the exact site or app that sent them there.') +
      grid(anPanel('First page they landed on', 'Grey text = top sources for that page. Click to see the people.', lp) +
        anPanel('Referring site or app', '"Android app" means the link was opened from inside that app.', rf));
  }

  // ─── Campaigns, switches, what they said ─────────────────────────────────
  function campaigns(d) {
    const c = d.campaigns.map(r => `<tr><td><b>${esc(r.utm_source || '—')}</b></td><td>${esc(r.utm_medium || '—')}</td><td>${esc(r.utm_campaign || '—')}</td>
      <td><b>${num(r.applications)}</b></td><td>${num(r.enrolled)}</td><td>${num(r.paid)}</td><td>${r.revenue_rupees ? fmtINR(r.revenue_rupees) : '—'}</td></tr>`);
    const t = d.touches;
    const sw = t.pairs.map(p => `<tr><td>${esc(p.first)}</td><td>→ <b>${esc(p.last)}</b></td><td>${num(p.count)}</td></tr>`);
    return sec('campaigns', 'Campaign links and return visits') +
      grid(anPanel('UTM campaign links', 'Links tagged with utm_source / utm_medium / utm_campaign. ChatGPT adds utm_source=chatgpt.com by itself.',
          anTable(['utm_source', 'utm_medium', 'utm_campaign', 'Applicants', 'Enrolled', 'Paid', 'Revenue'], c, 'No tagged links in this range.')) +
        anPanel('First found us here → came back from there', `${num(t.switched)} of ${num(t.tracked)} tracked applicants (${pctTxt(t.switched_pct)}) came back through a different source before applying.`,
          anTable(['First visit', 'Applied after visit from', 'People'], sw, 'Everyone applied from the same source they first found us on.')));
  }

  function said(d) {
    const cards = d.said_by_channel.map(c => {
      const top = Math.max(1, ...c.answers.map(a => a.count));
      return anPanel(`${dot(c.channel)}${esc(c.channel)}`, `${num(c.applications)} applicants said:`,
        c.answers.map(a => `<div class="web-row"><div class="web-row-bar" style="width:${a.count / top * 100}%"></div>
          <div class="web-row-label">${esc(a.name)}</div><div class="web-row-val">${num(a.count)}</div></div>`).join(''));
    }).join('');
    return sec('said', 'What they told us on the form', 'Answers to "How did you hear about SkillMe?", grouped by the channel we tracked. This is most useful for <b>Direct</b>: the app hid where they came from, but they told us.') +
      grid(cards, 280);
  }

  function countries(d) {
    const rows = d.countries.map(r => `<tr><td><b>${esc(r.country)}</b></td><td>${num(r.applications)} <span class="an-bar-meta">${pctTxt(r.share)}</span></td>
      <td>${num(r.paid)}</td><td class="an-bar-meta">${r.top_sources.map(t => `${esc(t.name)} (${t.count})`).join(', ')}</td></tr>`);
    return anPanel('Countries and their sources', 'Tracked applicants only', anTable(['Country', 'Applicants', 'Paid', 'Top sources'], rows, 'No data.'));
  }

  // ─── Who applied (kept from the old Acquisition tab) ─────────────────────
  function audience() {
    const au = an.data && an.data.audience;
    if (!au) return '';
    const quiz = au.quiz_bands.map(q => `<tr><td style="font-weight:600;">${esc(q.key)}</td><td>${num(q.applications)}</td><td>${pctTxt(q.completion_rate)}</td><td>${pctTxt(q.paid_rate)}</td></tr>`);
    const cols = au.colleges.map(c => `<tr><td>${esc(c.label)}</td><td>${num(c.applications)}</td><td>${num(c.completed)}</td><td>${num(c.paid)}</td></tr>`);
    const yrs = au.years.map(c => `<tr><td>${esc(c.label)}</td><td>${num(c.applications)}</td><td>${num(c.completed)}</td><td>${num(c.paid)}</td></tr>`);
    return grid(anPanel('Top colleges', '', anTable(['College', 'Applicants', 'Completed', 'Paid'], cols, 'No college data.')) +
      anPanel('Year of study', '', anTable(['Year', 'Applicants', 'Completed', 'Paid'], yrs, 'No data.')) +
      anPanel('Quiz score bands', '', anTable(['Band', 'Applicants', 'Completion', 'Paid'], quiz)), 320);
  }

  // ─── People ──────────────────────────────────────────────────────────────
  function peopleShell(d) {
    const opts = d.channels.filter(c => c.applications).map(c => `<option value="${esc(c.channel)}">${esc(c.channel)} (${num(c.applications)})</option>`).join('');
    return sec('people', 'The people', 'Every applicant in this range with their full trail. Search by name, email, page, campaign or answer. More rows load as you scroll.') +
      `<div class="panel"><div class="panel-body" style="max-height:none;">
        <div class="src-people-bar">
          <input class="form-input" id="src-q" type="search" placeholder="Search people…" style="max-width:280px;"
            oninput="clearTimeout(window._srcT);window._srcT=setTimeout(()=>srcPeopleSet({q:this.value}),300)">
          <select class="filter-select" id="src-ch" aria-label="Channel" onchange="srcPeopleSet({channel:this.value,source:'',landing:''})"><option value="">All channels</option>${opts}</select>
          <select class="filter-select" id="src-sort" aria-label="Sort by date" onchange="srcPeopleSet({sort:this.value})">
            <option value="newest">Newest first</option><option value="oldest">Oldest first</option></select>
          <span id="src-active"></span>
          <button class="btn btn-secondary" style="margin-left:auto;font-size:0.78rem;" onclick="srcExport()">⬇ Export CSV</button>
        </div>
        <div id="src-plist"><div class="web-empty">Loading…</div></div></div></div>`;
  }

  const PAGE_SIZE = 30;

  function personRow(x) {
    return `<tr>
      <td><b>${esc(x.name)}</b><div class="an-bar-meta">${esc(x.email)}</div><div class="an-bar-meta">${esc(x.track)} · ${esc(x.country)}</div></td>
      <td class="an-bar-meta src-nowrap">${esc((x.applied_at || '').slice(0, 10))}<br>${esc((x.applied_at || '').slice(11, 16))}</td>
      <td class="src-nowrap">${dot(x.channel)}<b>${esc(x.source)}</b>${x.last_source && x.last_source !== x.source ? `<div class="an-bar-meta">came back via ${esc(x.last_source)}</div>` : ''}</td>
      <td class="web-trunc" title="${esc(x.landing_full || '')}">${esc(x.landing || '—')}</td>
      <td class="an-bar-meta web-trunc" title="${esc(x.referrer || '')}">${esc(x.referrer || '—')}</td>
      <td class="an-bar-meta web-trunc" title="${esc(x.utm || '')}">${esc(x.utm || '—')}</td>
      <td class="an-bar-meta web-trunc" title="${esc(x.said || '')}">${esc(x.said || '—')}</td>
      <td>${mins(x.minutes_to_apply)}</td>
      <td>${x.paid ? '<span class="an-sev an-sev-ok">Paid</span>' : x.enrolled ? '<span class="an-sev an-sev-info">Enrolled</span>' : '<span class="an-sev">Applied</span>'}</td></tr>`;
  }

  // Infinite scroll: a sentinel under the table loads the next page as it comes into view.
  function watchSentinel() {
    if (st.obs) st.obs.disconnect();
    const el = document.getElementById('src-sentinel');
    if (!el || !('IntersectionObserver' in window)) return;
    st.obs = new IntersectionObserver(entries => {
      if (entries.some(e => e.isIntersecting)) loadMore();
    }, { rootMargin: '400px 0px' });
    st.obs.observe(el);
  }

  function setSentinel() {
    const el = document.getElementById('src-sentinel');
    if (!el) return;
    const p = st.people;
    el.innerHTML = p.loading ? '<span class="spinner" style="width:14px;height:14px;display:inline-block;vertical-align:-2px;"></span> Loading more…'
      : p.hasMore ? `<button class="web-more" type="button" onclick="srcLoadMore()">Load more (${num(p.total - p.shown)} left)</button>`
      : p.total ? `All ${num(p.total)} shown` : '';
  }

  function fetchPage(page) {
    const p = st.people;
    return api(`/api/admin/analytics/sources/people?${anQuery({ channel: p.channel, source_name: p.source, landing: p.landing,
      q: p.q, sort: p.sort, page, limit: PAGE_SIZE })}`);
  }

  async function loadPeople() {
    const box = document.getElementById('src-plist');
    if (!box) return;
    const p = st.people, req = ++st.peopleReq;
    p.page = 1; p.loading = true; p.hasMore = false;
    const active = document.getElementById('src-active');
    const chip = (k, v) => v ? `<span class="src-chip src-chip-x" onclick="srcPeopleSet({${k}:''})" title="Remove filter">${esc(v)} ✕</span>` : '';
    if (active) active.innerHTML = chip('source', p.source) + chip('landing', p.landing);
    const sel = document.getElementById('src-ch');
    if (sel) sel.value = p.channel;
    const sortSel = document.getElementById('src-sort');
    if (sortSel) sortSel.value = p.sort;
    let r;
    try { r = await fetchPage(1); }
    catch (e) { if (req === st.peopleReq) box.innerHTML = `<div class="web-empty" style="color:var(--danger)">${esc(e.message)}</div>`; return; }
    if (req !== st.peopleReq) return;
    p.loading = false; p.total = r.total; p.shown = r.people.length; p.hasMore = r.page < r.total_pages;
    const next = p.sort === 'oldest' ? 'newest' : 'oldest';
    const dateHead = `<button class="src-sort-btn" type="button" onclick="srcPeopleSet({sort:'${next}'})" title="Show ${next} first">Applied (UTC) ${p.sort === 'oldest' ? '↑' : '↓'}</button>`;
    box.innerHTML = `<div class="an-unit" style="margin:0 0 8px;">${num(r.total)} applicant${r.total === 1 ? '' : 's'} · ${p.sort} first</div>` +
      anTable(['Person', dateHead, 'Source', 'First page', 'Referring site', 'Campaign', 'They said', 'Time to apply', 'Status'],
        r.people.map(personRow), 'Nobody matches.').replace('<table>', '<table class="src-table">').replace('<tbody>', '<tbody id="src-tbody">') +
      '<div id="src-sentinel" class="src-sentinel" aria-live="polite"></div>';
    setSentinel();
    watchSentinel();
  }

  async function loadMore() {
    const p = st.people;
    if (p.loading || !p.hasMore) return;
    const req = st.peopleReq;
    p.loading = true;
    setSentinel();
    let r;
    try { r = await fetchPage(p.page + 1); }
    catch (e) { if (req === st.peopleReq) { p.loading = false; setSentinel(); toast(e.message, 'error'); } return; }
    if (req !== st.peopleReq) return; // filters or sort changed while this page was loading
    const tbody = document.getElementById('src-tbody');
    if (!tbody) return;
    tbody.insertAdjacentHTML('beforeend', r.people.map(personRow).join(''));
    p.page = r.page; p.shown += r.people.length; p.hasMore = r.page < r.total_pages; p.loading = false;
    setSentinel();
    // On a tall screen the sentinel can still be in view after a page: keep filling until it isn't.
    const el = document.getElementById('src-sentinel');
    if (p.hasMore && el && el.getBoundingClientRect().top < window.innerHeight + 400) loadMore();
  }

  window.srcLoadMore = loadMore;

  const freshPeople = (f = {}) => ({ channel: f.channel || '', source: f.source || '', landing: f.landing || '', q: '',
    sort: f.sort || 'newest', page: 1, total: 0, shown: 0, hasMore: false, loading: false });

  window.srcPeopleSet = function (patch) {
    Object.assign(st.people, patch);
    // Back to the top of the list, so the scroll sentinel isn't still in view and loading pages of the new order.
    const head = document.getElementById('src-people');
    if (head && head.getBoundingClientRect().top < 0) head.scrollIntoView({ block: 'start' });
    loadPeople();
  };

  window.srcPeopleFor = function (json) {
    const f = JSON.parse(json);
    st.people = freshPeople({ ...f, sort: st.people.sort });
    const q = document.getElementById('src-q');
    if (q) q.value = '';
    loadPeople();
    const el = document.getElementById('src-people');
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  window.srcExport = async function () {
    const p = st.people;
    let r;
    try {
      r = await api(`/api/admin/analytics/sources/people?${anQuery({ channel: p.channel, source_name: p.source, landing: p.landing, q: p.q, sort: p.sort, limit: 5000 })}`);
    } catch (e) { toast(e.message, 'error'); return; }
    const cols = ['name', 'email', 'applied_at', 'channel', 'source', 'last_source', 'landing_full', 'referrer', 'utm', 'said', 'track', 'country', 'minutes_to_apply', 'enrolled', 'paid'];
    // Names and answers are typed by applicants: a leading = + - @ would run as a formula in Excel/Sheets.
    const cell = v => {
      let s = v === null || v === undefined ? '' : String(v);
      if (/^[=+\-@\t\r]/.test(s)) s = `'${s}`;
      return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const csv = [cols.join(','), ...r.people.map(x => cols.map(c => cell(x[c])).join(','))].join('\n');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
    a.download = `skillme-sources-${an.f.from || 'all'}-${an.f.to || 'time'}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  window.srcJump = function (id) {
    const el = document.getElementById(`src-${id}`);
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  window.anSourcesInvalidate = function () { st.key = null; st.data = null; };

  // ─── Entry point (called from admin-analytics.js) ────────────────────────
  window.anSources = async function () {
    const key = anQuery();
    if (st.key !== key || !st.data) {
      document.getElementById('an-body').innerHTML = '<div class="loading-overlay"><div class="spinner"></div> Working out where people came from…</div>';
      try {
        st.data = await api(`/api/admin/analytics/sources?${key}`);
        st.key = key;
      } catch (e) {
        if (an.tab !== 'acquisition') return undefined;
        const msg = /404|not found/i.test(e.message) ? 'The backend is still running the previous version. Deploy the latest backend, then press Refresh.' : e.message;
        return `<div class="empty-state"><div class="empty-state-icon">⚠️</div><div class="empty-state-text">${esc(msg)}</div></div>`;
      }
      st.people = freshPeople();
    }
    if (an.tab !== 'acquisition') return undefined;
    const d = st.data, f = d.filters, s = d.summary, w = d.web || {};
    const range = f.date_from || f.date_to ? `${esc(f.date_from || '…')} → ${esc(f.date_to || 'today')}` : 'All time';
    const webNote = !w.configured ? 'Website visitor counts appear here once DataFast is connected (see the Website tab).'
      : !w.ok ? `Website visitors couldn't load (${esc(w.error || 'DataFast error')}); applicant numbers are complete.`
      : w.partial ? 'Visitors: top 50 referrers from DataFast.' : 'Visitors from DataFast.';
    const before = s.before_tracking ? ` · <b>${num(s.before_tracking)}</b> applied before tracking began (7 Nov 2026), shown as "Before tracking"` : '';
    const head = `<div class="web-head">
      <div class="an-note">${range} (IST, by application date)${before} · ${webNote}</div>
      <nav class="web-jump" aria-label="Jump to section">
        ${[['channels', 'Channels'], ['trend', 'Over time'], ['sources', 'Sources'], ['pages', 'Pages'], ['campaigns', 'Campaigns'], ['said', 'What they said'], ['people', 'People']]
          .map(([id, l]) => `<a href="#src-${id}" onclick="event.preventDefault();srcJump('${id}')">${l}</a>`).join('')}
      </nav></div>`;
    setTimeout(loadPeople, 0);
    return head + summary(d) + channels(d) + trend(d) + sources(d) + pages(d) + campaigns(d) + said(d) +
      sec('audience', 'Who applied') + grid(countries(d), 600) + audience() + peopleShell(d);
  };
})();
