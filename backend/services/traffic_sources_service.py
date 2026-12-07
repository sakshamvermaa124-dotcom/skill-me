"""Admin "Traffic sources" tab: where applicants (and website visitors) come from.

Built from the same per-student rollup as every other analytics tab (analytics_service), so the
counts agree with Overview and Funnel. Each applicant is placed by FIRST touch, using the clean
source name and channel from source_classifier. Website visitors come from DataFast when it is
configured; they are optional, and the tab works without them.

Answers, for one date range (application date, IST):
  - how many applied, from which channel and which exact source, and how many of them paid
  - how many visitors each source sent and what share of them applied (when DataFast is on)
  - daily trend by channel, landing pages, referring pages, UTM campaigns
  - first touch vs last touch, and what "Direct" applicants said on the form
  - the list of applicants with their full source trail
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from services.analytics_service import IST_OFFSET, apply_filters, days_between, median, parse_ts, pct
from services.source_classifier import (
    BEFORE_TRACKING, CHANNEL_HELP, CHANNELS, DIRECT, classify, landing_path, referrer_label,
)

PEOPLE_LIMIT = 5000  # max rows per people request (CSV export)
WEEKLY_AFTER_DAYS = 120  # trend buckets switch from days to weeks beyond this many days


def _ist_day(ts: datetime | None) -> date | None:
    return (ts + IST_OFFSET).date() if ts else None


def _top(counter: Counter, n: int = 3) -> list[dict]:
    return [{"name": k, "count": v} for k, v in counter.most_common(n)]


def _stats() -> dict:
    return {"applications": 0, "enrolled": 0, "activated": 0, "completed": 0, "paid": 0, "revenue_rupees": 0.0}


def _add(g: dict, s: dict) -> None:
    g["applications"] += 1
    g["enrolled"] += s["is_enrolled"]
    g["activated"] += s["is_started"]
    g["completed"] += s["is_completed"]
    g["paid"] += s["has_paid"]
    g["revenue_rupees"] += s["paid_amount"] / 100


def _finish(g: dict, total: int) -> dict:
    g["revenue_rupees"] = round(g["revenue_rupees"], 2)
    g["share"] = pct(g["applications"], total)
    g["enroll_rate"] = pct(g["enrolled"], g["applications"])
    g["paid_rate"] = pct(g["paid"], g["applications"])
    return g


def _first_touch_ts(s: dict) -> datetime | None:
    v = (s.get("first_touch_at") or "").strip().rstrip("Z")
    return parse_ts(v)


def _minutes_to_apply(s: dict) -> float | None:
    d = days_between(_first_touch_ts(s), s["applied_ts"])
    return round(d * 1440, 1) if d is not None else None


def _last_source(s: dict) -> str:
    """Clean last-touch name. The browser stored only a name for the last touch, so a Gmail click
    reads "google" there. When the raw last touch equals the raw first touch it is the same visit,
    so reuse the (more precise) first-touch name instead of reporting a false switch."""
    raw = (s.get("last_touch_source") or "").strip()
    if not raw or raw.lower() == (s.get("first_touch_source") or "").strip().lower():
        return s["source_name"]
    return classify(raw)[0]


# ──────────────────────────────────────────────
# DataFast (optional)
# ──────────────────────────────────────────────

def _web_section(web: dict | None) -> dict:
    """Visitors per clean source / channel from a datafast_service.website_report()."""
    if not web:
        return {"configured": False}
    if not web.get("configured"):
        return {"configured": False}
    S = web.get("sections") or {}
    ov, refs = S.get("overview") or {}, S.get("referrers") or {}
    out = {"configured": True, "ok": bool(refs.get("ok")), "error": None if refs.get("ok") else refs.get("error"),
           "visitors": None, "by_source": {}, "by_channel": {}, "rows": [], "partial": False}
    if ov.get("ok") and ov.get("data"):
        out["visitors"] = (ov["data"][0] or {}).get("visitors")
    if not refs.get("ok"):
        return out
    by_source: dict[str, dict] = {}
    by_channel: Counter = Counter()
    for r in refs.get("data") or []:
        label = r.get("referrer") or r.get("name") or ""
        visitors = int(r.get("visitors") or 0)
        src, ch = classify(label)
        b = by_source.setdefault(src, {"visitors": 0, "channel": ch, "labels": []})
        b["visitors"] += visitors
        b["labels"].append(label or "(none)")
        by_channel[ch] += visitors
        out["rows"].append({"label": label or "(none)", "source": src, "channel": ch, "visitors": visitors})
    out["by_source"] = by_source
    out["by_channel"] = dict(by_channel)
    total = (refs.get("pagination") or {}).get("total")
    out["partial"] = bool(total and total > len(refs.get("data") or []))
    return out


# ──────────────────────────────────────────────
# Report
# ──────────────────────────────────────────────

def report(students_all: list[dict], flt: dict, web: dict | None = None, now: datetime | None = None) -> dict:
    now = now or datetime.utcnow()
    students = apply_filters(students_all, **flt)
    total = len(students)
    tracked = [s for s in students if s["channel"] != BEFORE_TRACKING]
    w = _web_section(web)

    # ── Channels and sources ──
    ch_groups: dict[str, dict] = {}
    src_groups: dict[str, dict] = {}
    src_extra: dict[str, dict] = defaultdict(lambda: {"tracks": Counter(), "countries": Counter(),
                                                     "landing": Counter(), "mins": []})
    ch_sources: dict[str, Counter] = defaultdict(Counter)
    for s in students:
        ch, src = s["channel"], s["source_name"]
        _add(ch_groups.setdefault(ch, {"channel": ch, **_stats()}), s)
        _add(src_groups.setdefault(src, {"source": src, "channel": ch, **_stats()}), s)
        ch_sources[ch][src] += 1
        x = src_extra[src]
        x["tracks"][s["domain_label"]] += 1
        if s["country_key"] != "unknown":
            x["countries"][s["country_label"]] += 1
        if ch != BEFORE_TRACKING:
            x["landing"][landing_path(s["landing_page"])] += 1
            x["mins"].append(_minutes_to_apply(s))

    channels = []
    for ch in CHANNELS:
        g = ch_groups.get(ch)
        v = w.get("by_channel", {}).get(ch) if w.get("ok") else None
        if not g and not v:
            continue
        g = _finish(g or {"channel": ch, **_stats()}, total)
        g["help"] = CHANNEL_HELP[ch]
        g["top_sources"] = _top(ch_sources[ch], 4)
        g["visitors"] = v
        g["visit_to_apply"] = pct(g["applications"], v) if v else None
        channels.append(g)

    sources = []
    web_src = w.get("by_source", {}) if w.get("ok") else {}
    for name in set(src_groups) | set(web_src):
        g = src_groups.get(name)
        if g is None:
            g = {"source": name, "channel": web_src[name]["channel"], **_stats()}
        g = _finish(g, total)
        x = src_extra.get(name)
        g["top_tracks"] = _top(x["tracks"], 2) if x else []
        g["top_countries"] = _top(x["countries"], 3) if x else []
        g["top_landing"] = _top(x["landing"], 1)[0]["name"] if x and x["landing"] else None
        mins = [m for m in x["mins"] if m is not None] if x else []
        g["median_minutes_to_apply"] = median(mins)
        g["within_hour_pct"] = pct(sum(m < 60 for m in mins), len(mins)) if mins else None
        v = web_src.get(name, {}).get("visitors")
        g["visitors"] = v
        g["visit_to_apply"] = pct(g["applications"], v) if v else None
        sources.append(g)
    sources.sort(key=lambda g: (-g["applications"], -(g["visitors"] or 0), g["source"]))

    # ── Trend: applications per day (or week) per channel ──
    days = [d for d in (_ist_day(s["applied_ts"]) for s in students) if d]
    start = date.fromisoformat(flt["date_from"]) if flt.get("date_from") else (min(days) if days else None)
    end = date.fromisoformat(flt["date_to"]) if flt.get("date_to") else _ist_day(now)
    trend = {"interval": "day", "buckets": [], "series": {}}
    if start and end and start <= end:
        weekly = (end - start).days + 1 > WEEKLY_AFTER_DAYS
        trend["interval"] = "week" if weekly else "day"
        first_bucket = start - timedelta(days=start.weekday()) if weekly else start
        step = 7 if weekly else 1
        buckets, d = [], first_bucket
        while d <= end:
            buckets.append(d)
            d += timedelta(days=step)
        index = {b: i for i, b in enumerate(buckets)}
        series: dict[str, list[int]] = {}
        for s in students:
            day = _ist_day(s["applied_ts"])
            if not day:
                continue
            b = day - timedelta(days=day.weekday()) if weekly else day
            if b in index:
                series.setdefault(s["channel"], [0] * len(buckets))[index[b]] += 1
        trend["buckets"] = [b.isoformat() for b in buckets]
        trend["series"] = {ch: series[ch] for ch in CHANNELS if ch in series}

    # ── Landing pages ──
    lp: dict[str, dict] = {}
    lp_src: dict[str, Counter] = defaultdict(Counter)
    for s in tracked:
        p = landing_path(s["landing_page"])
        _add(lp.setdefault(p, {"path": p, **_stats()}), s)
        lp_src[p][s["source_name"]] += 1
    landing = sorted((_finish(g, len(tracked)) | {"top_sources": _top(lp_src[g["path"]], 3)} for g in lp.values()),
                     key=lambda g: -g["applications"])

    # ── Referring pages (first-touch referrer URL) ──
    rf: dict[str, dict] = {}
    for s in tracked:
        label = referrer_label(s["referrer"])
        if not label:
            continue
        _add(rf.setdefault(label, {"referrer": label, "source": s["source_name"], "channel": s["channel"], **_stats()}), s)
    referrers = sorted((_finish(g, len(tracked)) for g in rf.values()), key=lambda g: -g["applications"])

    # ── UTM campaigns ──
    cp: dict[tuple, dict] = {}
    for s in tracked:
        if not (s["utm_source"] or s["utm_campaign"]):
            continue
        key = ((s["utm_source"] or "").lower(), (s["utm_medium"] or "").lower(), (s["utm_campaign"] or "").lower())
        _add(cp.setdefault(key, {"utm_source": key[0] or None, "utm_medium": key[1] or None,
                                 "utm_campaign": key[2] or None, **_stats()}), s)
    campaigns = sorted((_finish(g, len(tracked)) for g in cp.values()), key=lambda g: -g["applications"])

    # ── First touch vs last touch ──
    pairs: Counter = Counter()
    for s in tracked:
        last = _last_source(s)
        if last != s["source_name"]:
            pairs[(s["source_name"], last)] += 1
    touches = {
        "tracked": len(tracked), "switched": sum(pairs.values()),
        "switched_pct": pct(sum(pairs.values()), len(tracked)),
        "pairs": [{"first": a, "last": b, "count": n} for (a, b), n in pairs.most_common(15)],
    }

    # ── What people said ("How did you hear about us?") per tracked channel ──
    said: dict[str, Counter] = defaultdict(Counter)
    for s in students:
        said[s["channel"]][s["self_reported"]] += 1
    said_by_channel = [{"channel": ch, "applications": sum(said[ch].values()), "answers": _top(said[ch], 6)}
                       for ch in CHANNELS if ch in said]

    # ── Countries by channel ──
    ct: dict[str, dict] = {}
    ct_src: dict[str, Counter] = defaultdict(Counter)
    for s in tracked:
        k = s["country_label"]
        _add(ct.setdefault(k, {"country": k, **_stats()}), s)
        ct_src[k][s["source_name"]] += 1
    countries = sorted((_finish(g, len(tracked)) | {"top_sources": _top(ct_src[g["country"]], 3)} for g in ct.values()),
                       key=lambda g: -g["applications"])

    all_mins = [m for m in (_minutes_to_apply(s) for s in tracked) if m is not None]
    top_channel = max((c for c in channels if c["channel"] not in (BEFORE_TRACKING,) and c["applications"]),
                      key=lambda c: c["applications"], default=None)
    named = [g for g in sources if g["channel"] not in (DIRECT, BEFORE_TRACKING) and g["applications"]]
    paid = sum(s["has_paid"] for s in students)
    return {
        "filters": {**flt, "timezone": "Asia/Kolkata", "generated_at": now.strftime("%Y-%m-%d %H:%M:%S") + " UTC"},
        "summary": {
            "applications": total, "tracked": len(tracked), "tracked_pct": pct(len(tracked), total),
            "before_tracking": total - len(tracked),
            "enrolled": sum(s["is_enrolled"] for s in students), "paid": paid,
            "revenue_rupees": round(sum(s["paid_amount"] for s in students) / 100, 2),
            "paid_rate": pct(paid, total),
            "source_count": len([g for g in sources if g["applications"]]),
            "top_channel": top_channel and {"name": top_channel["channel"], "applications": top_channel["applications"],
                                            "share": top_channel["share"]},
            "top_source": named[0] and {"name": named[0]["source"], "applications": named[0]["applications"],
                                        "share": named[0]["share"]} if named else None,
            "median_minutes_to_apply": median(all_mins),
            "within_hour_pct": pct(sum(m < 60 for m in all_mins), len(all_mins)) if all_mins else None,
            "visitors": w.get("visitors"),
            "visit_to_apply": pct(total, w["visitors"]) if w.get("visitors") else None,
        },
        "channels": channels,
        "sources": sources,
        "trend": trend,
        "landing_pages": landing[:100],
        "referrers": referrers[:100],
        "campaigns": campaigns[:100],
        "touches": touches,
        "said_by_channel": said_by_channel,
        "countries": countries[:60],
        "web": {k: v for k, v in w.items() if k not in ("by_source", "by_channel")},
        "channel_order": CHANNELS,
        "channel_help": CHANNEL_HELP,
    }


def people(students_all: list[dict], flt: dict, *, channel: str | None = None, source: str | None = None,
           landing: str | None = None, q: str | None = None, page: int = 1, limit: int = 50,
           sort: str = "newest") -> dict:
    """Applicants in the range with their full source trail, newest first. limit up to PEOPLE_LIMIT
    so the admin can export the whole filtered list as CSV."""
    rows = apply_filters(students_all, **flt)
    if channel:
        rows = [s for s in rows if s["channel"] == channel]
    if source:
        rows = [s for s in rows if s["source_name"] == source]
    if landing:
        rows = [s for s in rows if s["channel"] != BEFORE_TRACKING and landing_path(s["landing_page"]) == landing]
    if q:
        needle = q.strip().lower()
        rows = [s for s in rows if needle in " ".join(str(v or "") for v in (
            s["name"], s["email"], s["domain_label"], s["source_name"], s["landing_page"], s["referrer"],
            s["utm_campaign"], s["referral_source"], s["country_label"])).lower()]
    # Ties (same second) fall back to id so pages never repeat or skip a row while scrolling.
    rows.sort(key=lambda s: (s["applied_at"] or "", s["id"]), reverse=(sort != "oldest"))
    total = len(rows)
    limit = max(1, min(limit, PEOPLE_LIMIT))
    page = max(1, page)
    chunk = rows[(page - 1) * limit: page * limit]
    return {
        "total": total, "page": page, "limit": limit, "total_pages": max(1, -(-total // limit)),
        "sort": "oldest" if sort == "oldest" else "newest",
        "people": [{
            "id": s["id"], "name": s["name"], "email": s["email"], "applied_at": s["applied_at"],
            "track": s["domain_label"], "country": s["country_label"],
            "channel": s["channel"], "source": s["source_name"],
            "last_source": _last_source(s) if s["channel"] != BEFORE_TRACKING else None,
            "landing": landing_path(s["landing_page"]) if s["channel"] != BEFORE_TRACKING else None,
            "landing_full": s["landing_page"],
            "referrer": referrer_label(s["referrer"]),
            # utm_medium alone is "referral", filled in by attribution.js for any referrer: not a campaign
            "utm": " / ".join(x for x in (s["utm_source"], s["utm_medium"], s["utm_campaign"]) if x)
                   if (s["utm_source"] or s["utm_campaign"]) else None,
            "said": s["referral_source"] or None,
            "minutes_to_apply": _minutes_to_apply(s),
            "enrolled": s["is_enrolled"], "paid": s["has_paid"], "is_test": bool(s["is_test"]),
        } for s in chunk],
    }
