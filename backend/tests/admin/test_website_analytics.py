"""Admin → Analytics → Website tab: GET /api/admin/analytics/website (DataFast proxy).

DataFast is never called for real: an httpx.MockTransport stands in for https://datafa.st.
"""

import httpx
import pytest

from config import settings
from services import datafast_service

URL = "/api/admin/analytics/website"
pytestmark = pytest.mark.asyncio


@pytest.fixture
def datafast(monkeypatch):
    """Configure a fake key and record every request the service makes."""
    seen: list[httpx.Request] = []
    responses: dict[str, httpx.Response] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path.removeprefix("/api/v1/")
        if path in responses:
            return responses[path]
        if path == "analytics/overview":
            return httpx.Response(200, json={"status": "success", "data": [{"visitors": 120, "pageviews": 300}]})
        if path == "analytics/bot-traffic":
            return httpx.Response(200, json={"status": "success", "data": [{"totalRequests": 7, "crawlers": []}]})
        return httpx.Response(200, json={"status": "success", "data": [], "pagination": {"total": 0}})

    monkeypatch.setattr(settings, "datafast_api_key", "df_test_key")
    monkeypatch.setattr(datafast_service, "_transport", httpx.MockTransport(handler))
    datafast_service._cache.clear()
    yield seen, responses
    datafast_service._cache.clear()


async def test_requires_admin(client):
    r = await client.get(URL)
    assert r.status_code in (401, 403)


async def test_not_configured_without_key(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "datafast_api_key", "")
    r = await client.get(URL, headers=admin_headers)
    assert r.status_code == 200
    assert r.json() == {"configured": False}


async def test_report_has_every_section_and_sends_key_server_side(client, admin_headers, datafast):
    seen, _ = datafast
    r = await client.get(f"{URL}?from=2026-11-01&to=2026-11-30", headers=admin_headers)
    assert r.status_code == 200
    d = r.json()
    assert d["configured"] is True
    assert set(d["sections"]) == set(datafast_service.SECTIONS) | {"timeseries"}
    assert d["sections"]["overview"]["data"][0]["visitors"] == 120
    assert d["sections"]["bots"]["data"][0]["totalRequests"] == 7
    assert d["range"] == {"start": "2026-11-01", "end": "2026-11-30", "timezone": "Asia/Kolkata", "interval": "day"}
    assert "df_test_key" not in r.text

    assert all(req.headers["authorization"] == "Bearer df_test_key" for req in seen)
    by_path = {req.url.path: req.url.params for req in seen}
    # Whole IST days as timestamps: some breakdowns drop the last day when given a bare endAt date.
    assert by_path["/api/v1/analytics/pages"]["startAt"] == "2026-11-01T00:00:00+05:30"
    assert by_path["/api/v1/analytics/pages"]["endAt"] == "2026-11-30T23:59:59.999+05:30"
    assert "websiteId" not in by_path["/api/v1/analytics/pages"]
    assert "startAt" not in by_path["/api/v1/analytics/realtime"]
    assert by_path["/api/v1/analytics/timeseries"]["interval"] == "day"


async def test_one_failing_section_does_not_break_the_rest(client, admin_headers, datafast):
    _, responses = datafast
    responses["analytics/cities"] = httpx.Response(429, json={"error": "Too many requests"})
    d = (await client.get(URL, headers=admin_headers)).json()
    assert d["sections"]["cities"] == {"ok": False, "error": "429: Too many requests"}
    assert d["sections"]["overview"]["ok"] is True
    assert d["bots_range_note"]  # all-time view explains the 30-day bot window


async def test_cached_until_fresh(client, admin_headers, datafast):
    seen, _ = datafast
    await client.get(URL, headers=admin_headers)
    n = len(seen)
    await client.get(URL, headers=admin_headers)
    assert len(seen) == n
    await client.get(f"{URL}?fresh=true", headers=admin_headers)
    assert len(seen) == 2 * n


async def test_bad_dates_rejected(client, admin_headers, datafast):
    assert (await client.get(f"{URL}?from=nope&to=2026-11-30", headers=admin_headers)).status_code == 400
    assert (await client.get(f"{URL}?from=2026-12-01&to=2026-11-01", headers=admin_headers)).status_code == 400


async def test_account_token_needs_website_id(client, admin_headers, datafast, monkeypatch):
    seen, _ = datafast
    monkeypatch.setattr(settings, "datafast_api_key", "dft_account_token")
    monkeypatch.setattr(settings, "datafast_website_id", "")
    assert (await client.get(URL, headers=admin_headers)).json() == {"configured": False}

    monkeypatch.setattr(settings, "datafast_website_id", "6b0e648774b878166570a25b")
    d = (await client.get(URL, headers=admin_headers)).json()
    assert d["configured"] is True
    assert seen and all(req.url.params["websiteId"] == "6b0e648774b878166570a25b" for req in seen)
