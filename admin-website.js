// SkillMe admin console: Analytics → "Website" tab (DataFast).
// Loaded with defer AFTER admin-analytics.js and uses its building blocks (an, anPanel, anTable,
// anCanvas, anQueueChart, anBarOpts, C, num) plus admin.js helpers (api, esc). Styles: web-* in admin.css.
// Data: GET /api/admin/analytics/website, a read-only server-side proxy over the DataFast API
// (backend/services/datafast_service.py). The DataFast key never reaches the browser.
// Only the date range applies here; track/source/country/campaign are student fields, so
// admin-analytics.js hides them while this tab is open (an-web-mode).

(function () {
  'use strict';

  const web = { key: null, data: null, fresh: false };

  const LABEL_KEYS = ['path', 'referrer', 'country', 'region', 'city', 'device', 'browser', 'os',
    'operating_system', 'operatingSystem', 'hostname', 'url', 'goal', 'name'];
  const BOT_CATEGORY = { answer_fetch: 'AI answers', search_index: 'Indexing', training: 'Training', ai_crawler: 'Other AI' };
  const LIST_ROWS = 8; // rows shown before "Show all" (CSS: .web-list:not(.open) .web-row:nth-child(n+9))

  const rowLabel = r => {
    for (const k of LABEL_KEYS) if (typeof r[k] === 'string' && r[k]) return r[k];
    for (const [k, v] of Object.entries(r)) if (k !== 'image' && typeof v === 'string' && v) return v;
    return '(none)';
  };
  const campaignLabel = c => {
    c = c || {};
    const utm = [c.utm_source, c.utm_medium, c.utm_campaign, c.utm_term, c.utm_content].filter(Boolean).join(' / ');
    const params = ['ref', 'source', 'via'].filter(k => c[k]).map(k => `${k}=${c[k]}`).join(' · ');
    return [utm, params].filter(Boolean).join(' · ') || '(none)';
  };
  // DataFast reports avg_session_duration in milliseconds.
  const duration = ms => {
    const s = Math.round((Number(ms) || 0) / 1000);
    return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`;
  };
  const pct1 = v => (v === null || v === undefined) ? '—' : `${Math.round(Number(v) * 10) / 10}%`;
  const rows = s => (s && s.ok && Array.isArray(s.data)) ? s.data : [];
  const first = s => rows(s)[0] || {};
  const capitalize = t => t ? t[0].toUpperCase() + t.slice(1) : t;

  function sectionError(s) {
    if (!s || s.ok) return '';
    return `<div class="web-empty" style="color:var(--warn);">Couldn't load: ${esc(s.error || 'unknown error')}</div>`;
  }

  // ─── Building blocks ─────────────────────────────────────────────────────
  function kpi(label, value, sub, dot = '') {
    return `<div class="web-kpi"><div class="web-kpi-label">${dot}${esc(label)}</div>
      <div class="web-kpi-value">${value}</div>${sub ? `<div class="web-kpi-sub">${sub}</div>` : ''}</div>`;
  }

  function sec(id, title, note = '') {
    return `<div class="web-sec" id="web-${id}"><h3>${esc(title)}</h3>${note ? `<div class="an-note">${note}</div>` : ''}</div>`;
  }

  const grid = (inner, col = 420) => `<div class="web-grid" style="--web-col:${col}px">${inner}</div>`;

  // Ranked list: bar drawn behind each row, top LIST_ROWS shown, the rest behind "Show all".
  // labelFn(row) -> { html, title }; valueKey ranks; second = optional { key, label } shown dimmed.
  function rankList(title, subtitle, s, { labelFn, valueKey = 'visitors', valueLabel = 'Visitors', nameLabel = '', second } = {}) {
    if (s && !s.ok) return anPanel(title, subtitle, sectionError(s));
    const list = rows(s);
    if (!list.length) return anPanel(title, subtitle, '<div class="web-empty">No data for this range yet.</div>');
    const top = Math.max(1, ...list.map(r => Number(r[valueKey]) || 0));
    const body = list.map(r => {
      const v = Number(r[valueKey]) || 0;
      const lab = labelFn ? labelFn(r) : { html: esc(rowLabel(r)), title: rowLabel(r) };
      return `<div class="web-row"><div class="web-row-bar" style="width:${Math.max(1.5, (v / top) * 100)}%"></div>
        <div class="web-row-label" title="${esc(lab.title)}">${lab.html}</div>
        ${second ? `<div class="web-row-val2" title="${esc(second.label)}">${num(r[second.key])}</div>` : ''}
        <div class="web-row-val">${num(v)}</div></div>`;
    }).join('');
    const total = (s.pagination && s.pagination.total) || list.length;
    const more = list.length > LIST_ROWS
      ? `<button class="web-more" type="button" data-more="Show all ${list.length}" onclick="webToggle(this)">Show all ${list.length}</button>`
      : '';
    const cap = total > list.length ? `<div class="an-unit">Top ${list.length} of ${num(total)} shown</div>` : '';
    const head = `<div class="web-list-head"><span>${esc(nameLabel)}</span><span>${second ? `${esc(second.label)} · ` : ''}${esc(valueLabel)}</span></div>`;
    return anPanel(title, subtitle, head + `<div class="web-list">${body}</div>` + more + cap);
  }

  function setupPanel() {
    return anPanel('Connect DataFast', 'Website traffic needs a DataFast API key on the backend.',
      `<ol style="margin:0;padding-left:18px;font-size:0.85rem;line-height:1.8;">
        <li>In DataFast, open <b>Website settings → API</b> and create a website API key (starts with <code>df_</code>).</li>
        <li>Add it to the backend environment as <code>DATAFAST_API_KEY</code> and redeploy the backend.</li>
        <li>Come back here and press <b>↻ Refresh</b>.</li></ol>
        <div class="an-unit">The key stays on the server. The browser only receives the aggregated report.</div>`);
  }

  // ─── Traffic ─────────────────────────────────────────────────────────────
  function bucketLabel(ts, interval) {
    const t = String(ts || '');
    const d = new Date(`${t.slice(0, 10)}T00:00:00`);
    if (interval === 'hour') return t.slice(11, 16);
    if (isNaN(d)) return t.slice(0, 10);
    return d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
  }

  function trafficSection(d) {
    const S = d.sections, o = first(S.overview), live = first(S.realtime), ok = S.overview.ok;
    const vb = o.visitorBreakdown || {};
    const money = Number(o.revenue) > 0 || Number(o.payments) > 0;
    const kpis = `<div class="web-kpis">
      ${kpi('Live now', S.realtime.ok ? num(live.visitors) : '—', 'on the site right now', '<span class="web-live"></span>')}
      ${kpi('Visitors', ok ? num(o.visitors) : '—', ok ? `${pct1(vb.newPercentage)} new` : sectionError(S.overview))}
      ${kpi('Pageviews', ok ? num(o.pageviews) : '—', ok && o.visitors ? `${(o.pageviews / o.visitors).toFixed(1)} per visitor` : '')}
      ${kpi('Sessions', ok ? num(o.sessions) : '—', ok && o.visitors ? `${(o.sessions / o.visitors).toFixed(1)} per visitor` : '')}
      ${kpi('Bounce rate', ok ? pct1(o.bounce_rate) : '—', 'left after one page')}
      ${kpi('Avg. session', ok ? duration(o.avg_session_duration) : '—', '')}
      ${money ? kpi('Revenue', `${esc(o.currency || '')}${num(o.revenue)}`, `${num(o.payments)} payments`) : ''}
    </div>`;

    let ts = rows(S.timeseries);
    // All-time starts long before tracking did: drop the empty buckets before the first visit.
    if (!d.range.start) {
      const firstHit = ts.findIndex(p => (p.visitors || 0) + (p.pageviews || 0) > 0);
      if (firstHit > 1) ts = ts.slice(firstHit - 1);
    }
    anQueueChart('chart-web-ts', { type: 'line', data: { labels: ts.map(p => bucketLabel(p.timestamp || p.name, d.range.interval)), datasets: [
      { label: 'Visitors', data: ts.map(p => p.visitors || 0), borderColor: C().primary, backgroundColor: cssColor('--primary', 0.1),
        fill: true, tension: 0.3, pointRadius: ts.length > 40 ? 0 : 2, borderWidth: 2 },
      { label: 'Pageviews', data: ts.map(p => p.pageviews || 0), borderColor: C().info, backgroundColor: C().info,
        tension: 0.3, pointRadius: ts.length > 40 ? 0 : 2, borderWidth: 2, borderDash: [4, 3] },
    ] }, options: anBarOpts({
      interaction: { mode: 'index', intersect: false },
      plugins: { legend: { position: 'top', align: 'end', labels: { color: cssColor('--text-2'), boxWidth: 10, font: { size: 11 } } } },
      scales: {
        x: { ticks: { color: cssColor('--text-3'), font: { size: 10 }, maxRotation: 0, autoSkip: true, maxTicksLimit: 8 }, grid: { display: false } },
        y: { ticks: { color: cssColor('--text-3'), font: { size: 10 }, precision: 0, maxTicksLimit: 5 }, grid: { color: cssColor('--line') }, beginAtZero: true },
      } }) });
    const per = { hour: 'Hourly', day: 'Daily', week: 'Weekly' }[d.range.interval] || 'Daily';
    const chart = anPanel('Visitors over time', `${per}, IST`,
      S.timeseries.ok ? (ts.length ? anCanvas('chart-web-ts', 220) : '<div class="web-empty">No visits in this range.</div>') : sectionError(S.timeseries));
    return sec('traffic', 'Traffic') + kpis + chart;
  }

  // ─── Sources ─────────────────────────────────────────────────────────────
  function shortUrl(u) {
    try {
      const x = new URL(u);
      const path = x.pathname.length > 1 ? x.pathname.replace(/\/$/, '') : '';
      return { host: x.hostname.replace(/^www\./, ''), path };
    } catch { return { host: String(u), path: '' }; }
  }

  function sourcesSection(S) {
    const multiHost = new Set(rows(S.pages).map(r => r.hostname)).size > 1;
    const pageLabel = r => ({ title: (multiHost ? r.hostname : '') + (r.path || ''),
      html: esc(r.path || rowLabel(r)) + (multiHost && r.hostname ? ` <span class="web-dim">${esc(r.hostname)}</span>` : '') });
    const exitLabel = r => {
      const u = shortUrl(r.url);
      const safe = /^https?:\/\//i.test(r.url || '');
      const inner = `${esc(u.host)}<span class="web-dim">${esc(u.path)}</span>`;
      return { title: r.url, html: safe ? `<a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">${inner}</a>` : inner };
    };
    const goals = rows(S.goals);
    const goalsPanel = !S.goals.ok || goals.length
      ? rankList('Goals', 'Custom events tracked with DataFast', S.goals, { nameLabel: 'Goal', valueKey: 'completions', valueLabel: 'Completions',
          second: { key: 'visitors', label: 'Visitors' }, labelFn: r => ({ html: esc(r.goal || rowLabel(r)), title: r.goal || rowLabel(r) }) })
      : '';
    return sec('sources', 'Sources', 'Where visitors land and where they come from.') +
      grid(rankList('Top pages', '', S.pages, { nameLabel: 'Page', labelFn: pageLabel }) +
        rankList('Referrers', '', S.referrers, { nameLabel: 'Source' })) +
      grid(rankList('Campaigns', 'UTM tags and ref / source / via links', S.campaigns,
          { nameLabel: 'Campaign', labelFn: r => { const t = campaignLabel(r.campaign); return { html: esc(t), title: t }; } }) +
        rankList('Outbound clicks', 'External links visitors clicked', S.exit_clicks,
          { nameLabel: 'Link', valueKey: 'clicks', valueLabel: 'Clicks', second: { key: 'visitors', label: 'Visitors' }, labelFn: exitLabel }) +
        goalsPanel);
  }

  // ─── Audience ────────────────────────────────────────────────────────────
  function audienceSection(S) {
    const countryLabel = r => {
      const im = typeof r.image === 'string' ? r.image : '';
      const flag = /^https:\/\//.test(im) ? `<img class="web-flag" src="${esc(im)}" alt="">` : (im && im.length <= 8 ? `${esc(im)} ` : '');
      return { html: flag + esc(rowLabel(r)), title: rowLabel(r) };
    };
    const cap = r => ({ html: esc(capitalize(rowLabel(r))), title: rowLabel(r) });
    const hosts = rows(S.hostnames);
    const hostNote = hosts.length > 1 ? '' : (hosts[0] ? `All traffic on ${esc(hosts[0].hostname)}.` : '');
    return sec('audience', 'Audience', hostNote) +
      grid(rankList('Countries', '', S.countries, { labelFn: countryLabel }) +
        rankList('Regions', '', S.regions) +
        rankList('Cities', '', S.cities), 280) +
      grid(rankList('Devices', '', S.devices, { labelFn: cap }) +
        rankList('Browsers', '', S.browsers) +
        rankList('Operating systems', '', S.operating_systems) +
        (hosts.length > 1 ? rankList('Hostnames', '', S.hostnames) : ''), 280);
  }

  // ─── Crawlers ────────────────────────────────────────────────────────────
  function botSection(d) {
    const S = d.sections, b = first(S.bots);
    const note = `${d.bots_range_note ? `${esc(d.bots_range_note)} ` : ''}Requests from AI assistants and search engines, tracked server-side. Counts are requests, not visitors.`;
    const head = sec('crawlers', 'AI and search crawlers', note);
    if (!S.bots.ok) return head + anPanel('Bot traffic', '', sectionError(S.bots));

    const kpis = `<div class="web-kpis">
      ${kpi('Crawler requests', num(b.totalRequests), `${num(b.ipVerifiedRequests)} IP-verified`)}
      ${kpi('AI answers', num(b.aiAnswerRequests), 'fetched to answer a user')}
      ${kpi('Indexing', num(b.indexingRequests), 'search and answer indexes')}
      ${kpi('Training', num(b.trainingRequests), 'model training')}
      ${b.otherCrawlerRequests ? kpi('Other AI', num(b.otherCrawlerRequests), '') : ''}
    </div>`;

    const series = Array.isArray(b.timeseries) ? b.timeseries : [];
    anQueueChart('chart-web-bots', { type: 'bar', data: { labels: series.map(p => bucketLabel(p.date || p.timestamp, 'day')),
      datasets: [{ label: 'Requests', data: series.map(p => p.requestCount || 0), backgroundColor: C().violet, borderRadius: 4, maxBarThickness: 28 }] },
      options: anBarOpts({ plugins: { legend: { display: false } }, scales: {
        x: { ticks: { color: cssColor('--text-3'), font: { size: 10 }, maxRotation: 0, autoSkip: true, maxTicksLimit: 8 }, grid: { display: false } },
        y: { ticks: { color: cssColor('--text-3'), font: { size: 10 }, precision: 0, maxTicksLimit: 5 }, grid: { color: cssColor('--line') }, beginAtZero: true } } }) });

    const companies = Array.isArray(b.companies) ? b.companies : [];
    const crawlers = Array.isArray(b.crawlers) ? b.crawlers : [];
    const companyList = rankList('By company', '', { ok: true, data: companies },
      { nameLabel: 'Company', valueKey: 'requestCount', valueLabel: 'Requests', second: { key: 'aiAnswerRequests', label: 'AI answers' },
        labelFn: c => ({ html: esc(c.company), title: c.company }) });
    const crawlerTable = crawlers.length ? anTable(['Crawler', 'Type', 'Requests', 'IP-verified'],
      crawlers.map(c => `<tr><td><b>${esc(c.userAgent || c.id)}</b> <span class="an-bar-meta">${esc(c.company || '')}</span></td>
        <td><span class="an-sev an-sev-info">${esc(BOT_CATEGORY[c.category] || c.category || '')}</span></td>
        <td>${num(c.requestCount)}</td><td>${num(c.ipVerifiedRequests)}</td></tr>`)).replace('<table>', '<table class="web-table">')
      : '<div class="web-empty">No crawler has visited in this range yet.</div>';

    const pages = rows(S.bot_pages);
    const hasStatus = pages.some(p => (p.statusCodes || []).length);
    const pageTable = !S.bot_pages.ok ? sectionError(S.bot_pages) : pages.length ? anTable(
      ['Path', 'Requests', ...(hasStatus ? ['Status'] : []), 'Crawlers'],
      pages.map(p => `<tr><td class="web-trunc" title="${esc(p.path || p.id)}"><b>${esc(p.path || p.id)}</b></td><td>${num(p.requestCount)}</td>
        ${hasStatus ? `<td class="an-bar-meta">${(p.statusCodes || []).map(s => `${esc(s.statusCode ?? '?')}×${num(s.requestCount)}`).join(' ') || '—'}</td>` : ''}
        <td class="an-bar-meta web-trunc">${(p.crawlers || []).slice(0, 3).map(c => esc(c.userAgent || c.company)).join(', ')}</td></tr>`)
    ).replace('<table>', '<table class="web-table">') : '<div class="web-empty">No crawler has requested a page in this range yet.</div>';

    return head + kpis +
      grid(anPanel('Requests over time', '', series.length ? anCanvas('chart-web-bots', 190) : '<div class="web-empty">No requests yet.</div>') + companyList) +
      grid(anPanel('Exact crawlers', 'User agent and what it was doing', crawlerTable) +
        anPanel('Pages crawlers requested', 'Includes robots.txt, llms.txt and sitemap.xml', pageTable));
  }

  // ─── Entry points (called from admin-analytics.js) ───────────────────────
  window.anWebsiteInvalidate = function () { web.key = null; web.data = null; web.fresh = true; };

  window.webToggle = function (btn) {
    const open = btn.previousElementSibling.classList.toggle('open');
    btn.textContent = open ? 'Show less' : btn.dataset.more;
  };

  window.anWebsiteJump = function (id) {
    const el = document.getElementById(`web-${id}`);
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  window.anWebsite = async function () {
    const key = `${an.f.from}|${an.f.to}`;
    if (web.key !== key || !web.data) {
      document.getElementById('an-body').innerHTML = '<div class="loading-overlay"><div class="spinner"></div> Loading website analytics from DataFast...</div>';
      const q = new URLSearchParams();
      if (an.f.from) q.set('from', an.f.from);
      if (an.f.to) q.set('to', an.f.to);
      if (web.fresh) q.set('fresh', 'true');
      let data;
      try {
        data = await api(`/api/admin/analytics/website?${q}`);
      } catch (e) {
        if (an.tab !== 'website') return undefined;
        const msg = /404|not found/i.test(e.message) ? 'The backend is still running the previous version. Deploy the latest backend, then press Refresh.' : e.message;
        return `<div class="empty-state"><div class="empty-state-icon">⚠️</div><div class="empty-state-text">${esc(msg)}</div></div>`;
      }
      web.fresh = false;
      web.key = key;
      web.data = data;
    }
    if (an.tab !== 'website') return undefined; // the admin switched tabs while this was loading
    const d = web.data;
    if (!d.configured) return setupPanel();

    const range = d.range.start ? (d.range.start === d.range.end ? esc(d.range.start) : `${esc(d.range.start)} → ${esc(d.range.end)}`) : 'All time';
    const failed = Object.values(d.sections).filter(s => !s.ok).length;
    const updated = (d.generated_at || '').replace('T', ' ').slice(11, 16);
    const head = `<div class="web-head">
      <div class="an-note">${range} (IST) · from DataFast · updated ${esc(updated)} UTC
        ${failed ? ` · <b style="color:var(--warn);">${failed} section${failed > 1 ? 's' : ''} couldn't load</b>` : ''}</div>
      <nav class="web-jump" aria-label="Jump to section">
        ${[['traffic', 'Traffic'], ['sources', 'Sources'], ['audience', 'Audience'], ['crawlers', 'Crawlers']]
          .map(([id, l]) => `<a href="#web-${id}" onclick="event.preventDefault();anWebsiteJump('${id}')">${l}</a>`).join('')}
      </nav></div>`;
    return head + trafficSection(d) + sourcesSection(d.sections) + audienceSection(d.sections) + botSection(d);
  };
})();
