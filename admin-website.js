// SkillMe admin console: Analytics → "Website" tab (DataFast).
// Loaded with defer AFTER admin-analytics.js and uses its building blocks (an, anPanel, anTable,
// anCanvas, anGrid, anCards, anQueueChart, anBarOpts, C, num) plus admin.js helpers (api, esc, analyticsCard).
// Data: GET /api/admin/analytics/website, a read-only server-side proxy over the DataFast API
// (backend/services/datafast_service.py). The DataFast key never reaches the browser.
// Only the date range applies here; track/source/country/campaign are student fields, not traffic.

(function () {
  'use strict';

  const web = { key: null, data: null, fresh: false };

  const LABEL_KEYS = ['path', 'referrer', 'country', 'region', 'city', 'device', 'browser', 'os',
    'operating_system', 'operatingSystem', 'hostname', 'url', 'goal', 'name'];
  const BOT_CATEGORY = { answer_fetch: 'AI answers', search_index: 'Indexing', training: 'Training', ai_crawler: 'Other AI' };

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

  function sectionError(s) {
    if (!s || s.ok) return '';
    return `<div class="an-note" style="color:var(--warn);margin:0;">Couldn't load: ${esc(s.error || 'unknown error')}</div>`;
  }

  // Ranked list with a share bar. labelFn(row) -> HTML-safe label; valueKey picks the number to rank by.
  function rankPanel(title, subtitle, s, { labelFn, valueKey = 'visitors', valueLabel = 'Visitors', extra } = {}) {
    if (s && !s.ok) return anPanel(title, subtitle, sectionError(s));
    const list = rows(s);
    const top = Math.max(1, ...list.map(r => Number(r[valueKey]) || 0));
    const body = anTable(['', valueLabel, ...(extra ? [extra.head] : [])], list.map(r => {
      const v = Number(r[valueKey]) || 0;
      return `<tr><td style="min-width:160px;"><div style="font-weight:600;font-size:0.82rem;word-break:break-all;">${labelFn ? labelFn(r) : esc(rowLabel(r))}</div>
        <div class="an-bar-track" style="height:6px;margin-top:4px;"><div class="an-bar-fill" style="width:${(v / top) * 100}%"></div></div></td>
        <td style="white-space:nowrap;"><b>${num(v)}</b></td>${extra ? `<td class="an-bar-meta">${extra.cell(r)}</td>` : ''}</tr>`;
    }), 'No data for this range yet.');
    const total = s && s.pagination && s.pagination.total;
    const more = total && total > list.length ? `<div class="an-unit">Top ${list.length} of ${num(total)}</div>` : '';
    return anPanel(title, subtitle, body + more);
  }

  function setupPanel() {
    return anPanel('Connect DataFast', 'Website traffic needs a DataFast API key on the backend.',
      `<ol style="margin:0;padding-left:18px;font-size:0.85rem;line-height:1.8;">
        <li>In DataFast, open <b>Website settings → API</b> and create a website API key (starts with <code>df_</code>).</li>
        <li>Add it to the backend environment as <code>DATAFAST_API_KEY</code> and redeploy the backend.</li>
        <li>Come back here and press <b>↻ Refresh</b>.</li></ol>
        <div class="an-unit">The key stays on the server. The browser only receives the aggregated report.</div>`);
  }

  function trafficSection(d) {
    const S = d.sections, o = first(S.overview), live = first(S.realtime);
    const vb = o.visitorBreakdown || {};
    const money = Number(o.revenue) > 0 || Number(o.payments) > 0;
    const cur = esc(o.currency || '');
    const cards = anCards(
      analyticsCard('🟢', S.realtime && S.realtime.ok ? num(live.visitors) : '—', 'Live now', 'active visitors right now') +
      analyticsCard('👥', S.overview.ok ? num(o.visitors) : '—', 'Visitors', S.overview.ok ? `${pct1(vb.newPercentage)} new · ${pct1(vb.returningPercentage)} returning` : sectionError(S.overview)) +
      analyticsCard('📄', S.overview.ok ? num(o.pageviews) : '—', 'Pageviews', S.overview.ok && o.visitors ? `${(o.pageviews / o.visitors).toFixed(1)} per visitor` : '') +
      analyticsCard('🔁', S.overview.ok ? num(o.sessions) : '—', 'Sessions', '') +
      analyticsCard('↩️', S.overview.ok ? pct1(o.bounce_rate) : '—', 'Bounce rate', 'sessions with no further interaction') +
      analyticsCard('⏱️', S.overview.ok ? duration(o.avg_session_duration) : '—', 'Avg. session', '') +
      (money ? analyticsCard('💰', `${cur} ${num(o.revenue)}`, 'Revenue (DataFast)', `${num(o.payments)} payments · ${pct1(o.conversion_rate)} conversion`) : ''));

    const ts = rows(S.timeseries), hourly = d.range.interval === 'hour';
    const labels = ts.map(p => {
      const t = String(p.timestamp || p.name || '');
      return hourly ? `${t.slice(5, 10)} ${t.slice(11, 16)}` : t.slice(0, 10);
    });
    anQueueChart('chart-web-ts', { type: 'line', data: { labels, datasets: [
      { label: 'Visitors', data: ts.map(p => p.visitors || 0), borderColor: C().primary, backgroundColor: C().primary, tension: 0.3, pointRadius: 2 },
      { label: 'Pageviews', data: ts.map(p => p.pageviews || 0), borderColor: C().info, backgroundColor: C().info, tension: 0.3, pointRadius: 2 },
    ] }, options: anBarOpts() });
    const chart = anPanel('Visitors over time', `Per ${esc(d.range.interval)}, IST`,
      S.timeseries.ok ? (ts.length ? anCanvas('chart-web-ts', 240) : '<div class="an-note">No visits in this range.</div>') : sectionError(S.timeseries));
    return cards + chart;
  }

  function sourcesSection(S) {
    // Only name the hostname when the script runs on more than one (e.g. www and the apex domain).
    const multiHost = new Set(rows(S.pages).map(r => r.hostname)).size > 1;
    const pagesLabel = r => esc(r.path || rowLabel(r)) + (multiHost && r.hostname ? ` <span class="an-bar-meta">${esc(r.hostname)}</span>` : '');
    return anGrid(420,
      rankPanel('Top pages', 'Unique visitors per page', S.pages, { labelFn: pagesLabel }) +
      rankPanel('Referrers', 'Where visitors came from', S.referrers)) +
      anGrid(420,
        rankPanel('Campaigns', 'UTM tags and ref / source / via links', S.campaigns, { labelFn: r => esc(campaignLabel(r.campaign)) }) +
        rankPanel('Outbound clicks', 'External links visitors clicked', S.exit_clicks,
          { valueKey: 'clicks', valueLabel: 'Clicks', extra: { head: 'Visitors', cell: r => num(r.visitors) } }));
  }

  function audienceSection(S) {
    const countryLabel = r => {
      // DataFast sends a flag image URL (older responses used an emoji).
      const im = typeof r.image === 'string' ? r.image : '';
      const img = /^https:\/\//.test(im)
        ? `<img src="${esc(im)}" alt="" width="18" height="12" loading="lazy" style="vertical-align:-1px;margin-right:6px;border-radius:2px;">`
        : (im && im.length <= 8 ? `${esc(im)} ` : '');
      return img + esc(rowLabel(r));
    };
    return anGrid(300,
      rankPanel('Countries', '', S.countries, { labelFn: countryLabel }) +
      rankPanel('Regions', '', S.regions) +
      rankPanel('Cities', '', S.cities)) +
      anGrid(300,
        rankPanel('Devices', '', S.devices) +
        rankPanel('Browsers', '', S.browsers) +
        rankPanel('Operating systems', '', S.operating_systems));
  }

  function goalsSection(S) {
    return anGrid(420,
      rankPanel('Goals', 'Custom events tracked with DataFast', S.goals,
        { labelFn: r => esc(r.goal || rowLabel(r)), valueKey: 'completions', valueLabel: 'Completions', extra: { head: 'Visitors', cell: r => num(r.visitors) } }) +
      rankPanel('Hostnames', 'Domains the tracking script ran on', S.hostnames));
  }

  function botSection(d) {
    const S = d.sections, b = first(S.bots);
    const note = d.bots_range_note ? `${esc(d.bots_range_note)} ` : '';
    const head = `<h3 style="margin:28px 0 6px;font-size:1rem;">AI and search crawlers</h3>
      <div class="an-note">${note}Server-side tracking in middleware.ts. Counts are requests, not visitors.</div>`;
    if (!S.bots.ok) return head + anPanel('Bot traffic', '', sectionError(S.bots));

    const cards = anCards(
      analyticsCard('🤖', num(b.totalRequests), 'Crawler requests', `${num(b.ipVerifiedRequests)} IP-verified`) +
      analyticsCard('💬', num(b.aiAnswerRequests), 'AI answers', 'fetched to answer a user (ChatGPT, Claude…)') +
      analyticsCard('🔎', num(b.indexingRequests), 'Indexing', 'search and answer indexes') +
      analyticsCard('🧠', num(b.trainingRequests), 'Training', 'model-training crawlers') +
      (b.otherCrawlerRequests ? analyticsCard('🕸️', num(b.otherCrawlerRequests), 'Other AI crawlers', '') : ''));

    const series = Array.isArray(b.timeseries) ? b.timeseries : [];
    anQueueChart('chart-web-bots', { type: 'bar', data: { labels: series.map(p => String(p.date || p.timestamp || '').slice(0, 10)),
      datasets: [{ label: 'Requests', data: series.map(p => p.requestCount || 0), backgroundColor: C().violet, borderRadius: 4 }] },
      options: anBarOpts({ plugins: { legend: { display: false } } }) });

    const companies = Array.isArray(b.companies) ? b.companies : [];
    const crawlers = Array.isArray(b.crawlers) ? b.crawlers : [];
    const companyTable = anTable(['Company', 'Requests', 'AI answers', 'IP-verified', 'Share'],
      companies.map(c => `<tr><td><b>${esc(c.company)}</b></td><td>${num(c.requestCount)}</td><td>${num(c.aiAnswerRequests)}</td>
        <td>${num(c.ipVerifiedRequests)}</td><td>${pct1(c.percentage)}</td></tr>`), 'No crawler has visited in this range yet.');
    const crawlerTable = anTable(['Crawler', 'Type', 'Requests', 'IP-verified'],
      crawlers.map(c => `<tr><td><b>${esc(c.userAgent || c.id)}</b><br><span class="an-bar-meta">${esc(c.company || '')}</span></td>
        <td><span class="an-sev an-sev-info">${esc(BOT_CATEGORY[c.category] || c.category || '')}</span></td>
        <td>${num(c.requestCount)}</td><td>${num(c.ipVerifiedRequests)}</td></tr>`), 'No crawler has visited in this range yet.');

    const pages = rows(S.bot_pages);
    const pageTable = S.bot_pages.ok ? anTable(['Path', 'Requests', 'Status codes', 'Top crawlers'],
      pages.map(p => `<tr><td style="word-break:break-all;"><b>${esc(p.path || p.id)}</b></td><td>${num(p.requestCount)}</td>
        <td class="an-bar-meta">${(p.statusCodes || []).map(s => `${esc(s.statusCode ?? 'unknown')}×${num(s.requestCount)}`).join(' ') || '—'}</td>
        <td class="an-bar-meta">${(p.crawlers || []).slice(0, 3).map(c => `${esc(c.userAgent || c.company)} (${num(c.requestCount)})`).join(', ')}</td></tr>`),
      'No crawler has requested a page in this range yet.') : sectionError(S.bot_pages);

    return head + cards +
      anGrid(420, anPanel('Crawler requests over time', '', series.length ? anCanvas('chart-web-bots', 200) : '<div class="an-note">No requests yet.</div>') +
        anPanel('By company', '', companyTable)) +
      anGrid(420, anPanel('Exact crawlers', 'User agent and what it was doing', crawlerTable) +
        anPanel('Pages crawlers requested', 'Includes robots.txt, llms.txt and sitemap.xml', pageTable));
  }

  window.anWebsiteInvalidate = function () { web.key = null; web.data = null; web.fresh = true; };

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
        const old = /404|not found/i.test(e.message) ? 'The backend is still running the previous version. Deploy the latest backend, then press Refresh.' : e.message;
        return `<div class="empty-state"><div class="empty-state-icon">⚠️</div><div class="empty-state-text">${esc(old)}</div></div>`;
      }
      web.fresh = false;
      web.key = key;
      web.data = data;
    }
    if (an.tab !== 'website') return undefined; // the admin switched tabs while this was loading
    const d = web.data;
    if (!d.configured) return setupPanel();

    const range = d.range.start ? `${esc(d.range.start)} to ${esc(d.range.end)} (IST)` : 'all time';
    const failed = Object.values(d.sections).filter(s => !s.ok).length;
    const note = `<div class="an-note">Website traffic from DataFast · ${range} · updated ${esc((d.generated_at || '').replace('T', ' ').slice(0, 16))} UTC.
      Only the date range applies on this tab; the track, source, country and campaign filters are student fields.
      ${failed ? `<b style="color:var(--warn);">${failed} section${failed > 1 ? 's' : ''} couldn't load.</b>` : ''}</div>`;
    return note + trafficSection(d) + sourcesSection(d.sections) + audienceSection(d.sections) + goalsSection(d.sections) + botSection(d);
  };
})();
