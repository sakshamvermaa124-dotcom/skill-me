"""DataFast website analytics for the admin "Website" tab.

Read-only proxy over the DataFast REST API (https://datafa.st/docs/api). The df_ website key stays
on the server; the admin console only ever sees the aggregated report built here.

One report = every DataFast section for a date range, fetched in parallel. Each section succeeds
or fails on its own, so one slow or rate-limited endpoint never blanks the whole tab. Reports are
cached in memory for CACHE_TTL_SECONDS because DataFast rate-limits each key (60 requests per
window) and one report costs len(SECTIONS) requests.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import date, datetime, timezone
from typing import Any

import httpx

from config import settings

logger = logging.getLogger(__name__)

BASE_URL = "https://datafa.st/api/v1"
TIMEZONE = "Asia/Kolkata"  # match the rest of the admin console, which reports in IST
CACHE_TTL_SECONDS = 300
TOP_N = 50  # rows per ranked list; the tab shows 8 and expands to the rest
MAX_PARALLEL = 6

# section key -> (DataFast path, extra query params)
SECTIONS: dict[str, tuple[str, dict[str, Any]]] = {
    "overview": ("analytics/overview", {}),
    "realtime": ("analytics/realtime", {}),
    "pages": ("analytics/pages", {"limit": TOP_N}),
    "referrers": ("analytics/referrers", {"limit": TOP_N}),
    "campaigns": ("analytics/campaigns", {"limit": TOP_N}),
    "exit_clicks": ("analytics/exit-clicks", {"limit": TOP_N}),
    "countries": ("analytics/countries", {"limit": TOP_N}),
    "regions": ("analytics/regions", {"limit": TOP_N}),
    "cities": ("analytics/cities", {"limit": TOP_N}),
    "devices": ("analytics/devices", {"limit": TOP_N}),
    "browsers": ("analytics/browsers", {"limit": TOP_N}),
    "operating_systems": ("analytics/operating-systems", {"limit": TOP_N}),
    "hostnames": ("analytics/hostnames", {"limit": TOP_N}),
    "goals": ("analytics/goals", {"limit": 50}),
    "bots": ("analytics/bot-traffic", {}),
    "bot_pages": ("analytics/bot-traffic/pages", {"limit": TOP_N}),
}
# Realtime ignores the date range; every other section takes startAt/endAt/timezone.
UNDATED = {"realtime"}

_cache: dict[tuple, tuple[float, dict]] = {}
# Tests swap in an httpx.MockTransport; None = real network.
_transport: httpx.AsyncBaseTransport | None = None


def _key() -> str:
    return settings.datafast_api_key.strip()


def is_configured() -> bool:
    """A df_ website key works alone; a dft_ account token also needs the website's id."""
    key = _key()
    if key.startswith("dft_"):
        return bool(settings.datafast_website_id.strip())
    return bool(key)


def _range_params(start: str | None, end: str | None) -> dict[str, str]:
    """Whole IST days as explicit timestamps. Some DataFast breakdowns (pages, devices, exit clicks,
    goals) read a bare endAt date as 00:00 of that day and silently drop the last day, while others
    include it, so plain dates would make the sections disagree."""
    if not (start and end):
        return {}
    return {"startAt": f"{start}T00:00:00+05:30", "endAt": f"{end}T23:59:59.999+05:30"}


def _interval(start: str | None, end: str | None) -> str:
    """Bucket size for the visitors chart: hourly for a day or two, daily up to ~4 months, else weekly."""
    if not start or not end:
        return "day"
    days = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    if days <= 2:
        return "hour"
    return "day" if days <= 120 else "week"


def _error_text(resp: httpx.Response) -> str:
    try:
        body = resp.json()
        msg = body.get("error") or body.get("message")
        if isinstance(msg, dict):
            msg = msg.get("message")
        if msg:
            return f"{resp.status_code}: {msg}"
    except ValueError:
        pass
    if resp.status_code == 429:
        return "429: DataFast rate limit reached, try again in a minute"
    return f"DataFast returned HTTP {resp.status_code}"


async def _fetch(client: httpx.AsyncClient, sem: asyncio.Semaphore, path: str, params: dict) -> dict:
    async with sem:
        try:
            resp = await client.get(f"{BASE_URL}/{path}", params=params)
        except httpx.HTTPError as exc:
            logger.warning("DataFast %s failed: %s", path, exc)
            return {"ok": False, "error": f"Could not reach DataFast ({type(exc).__name__})"}
    if resp.status_code != 200:
        logger.warning("DataFast %s -> %s", path, resp.status_code)
        return {"ok": False, "error": _error_text(resp)}
    try:
        body = resp.json()
    except ValueError:
        return {"ok": False, "error": "DataFast returned a non-JSON response"}
    out = {"ok": True, "data": body.get("data")}
    for key in ("totals", "pagination", "interval", "currency"):
        if key in body:
            out[key] = body[key]
    return out


async def website_report(start: str | None, end: str | None, fresh: bool = False) -> dict:
    """All DataFast sections for [start, end] (YYYY-MM-DD, IST). None/None = all time.

    Bot traffic has no all-time mode: DataFast uses the last 30 days when no range is given,
    which the response says in bots_range_note.
    """
    if not is_configured():
        return {"configured": False}

    key = (start, end)
    hit = _cache.get(key)
    if not fresh and hit and time.monotonic() - hit[0] < CACHE_TTL_SECONDS:
        return hit[1]

    dated: dict[str, Any] = {"timezone": TIMEZONE, **_range_params(start, end)}

    interval = _interval(start, end)
    calls: dict[str, tuple[str, dict]] = {
        name: (path, {**extra, **({} if name in UNDATED else dated)})
        for name, (path, extra) in SECTIONS.items()
    }
    calls["timeseries"] = ("analytics/timeseries", {
        **dated, "interval": interval, "limit": 1000,
        "fields": "visitors,pageviews,sessions,revenue,payments",
    })
    calls["bots"][1]["interval"] = interval

    if _key().startswith("dft_"):
        for _, params in calls.values():
            params["websiteId"] = settings.datafast_website_id.strip()

    headers = {"Authorization": f"Bearer {_key()}", "Accept": "application/json"}
    sem = asyncio.Semaphore(MAX_PARALLEL)
    async with httpx.AsyncClient(timeout=15.0, headers=headers, transport=_transport) as client:
        results = await asyncio.gather(*(_fetch(client, sem, p, q) for p, q in calls.values()))

    report = {
        "configured": True,
        "range": {"start": start, "end": end, "timezone": TIMEZONE, "interval": interval},
        "bots_range_note": None if (start and end) else "Bot traffic shows the last 30 days (DataFast has no all-time view for bots).",
        "sections": dict(zip(calls.keys(), results)),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    # Don't cache a report where everything failed (bad key, outage): the next load should retry.
    if any(r["ok"] for r in results):
        _cache[key] = (time.monotonic(), report)
        if len(_cache) > 50:
            _cache.pop(next(iter(_cache)))
    return report
