"""
60-second admin read cache (middleware/admin_cache.py): heavy admin GETs are served from memory,
never to a caller without the admin key, and any admin write makes the next read fresh.
"""
import pytest

from middleware import admin_cache

ADMIN = {"X-Admin-Key": "test-admin-key"}


def _forbid_db(monkeypatch):
    from db.database import db

    async def boom(*a, **k):
        raise AssertionError("database was queried despite a warm admin cache")
    monkeypatch.setattr(db, "fetch_one", boom)
    monkeypatch.setattr(db, "fetch_all", boom)


@pytest.mark.asyncio
async def test_second_stats_load_is_served_from_cache(client, monkeypatch):
    first = await client.get("/api/admin/stats", headers=ADMIN)
    assert first.status_code == 200 and "x-admin-cache" not in first.headers
    _forbid_db(monkeypatch)
    second = await client.get("/api/admin/stats", headers=ADMIN)
    assert second.status_code == 200 and second.headers["x-admin-cache"] == "hit"
    assert second.json() == first.json()
    assert second.headers["content-type"].startswith("application/json")


@pytest.mark.asyncio
async def test_cache_never_serves_a_caller_without_the_key(client):
    assert (await client.get("/api/admin/stats", headers=ADMIN)).status_code == 200
    assert (await client.get("/api/admin/stats")).status_code in (401, 403)
    assert (await client.get("/api/admin/stats", headers={"X-Admin-Key": "wrong"})).status_code in (401, 403)


@pytest.mark.asyncio
async def test_errors_are_not_cached(client):
    await client.get("/api/admin/stats", headers={"X-Admin-Key": "wrong"})
    assert admin_cache._store == {}


@pytest.mark.asyncio
async def test_admin_write_empties_the_cache_but_preflight_does_not(client):
    await client.get("/api/admin/stats", headers=ADMIN)
    assert admin_cache._store
    # A CORS preflight comes before every cross-origin admin GET; it must not clear the cache.
    await client.options("/api/admin/stats", headers={
        "Origin": "https://example.com", "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "x-admin-key"})
    assert admin_cache._store
    await client.post("/api/admin/does-not-exist", headers=ADMIN, json={})
    assert admin_cache._store == {}


@pytest.mark.asyncio
async def test_cached_answer_still_gets_cors_headers(client):
    hdrs = {**ADMIN, "Origin": "https://example.com"}
    first = await client.get("/api/admin/stats", headers=hdrs)
    second = await client.get("/api/admin/stats", headers=hdrs)
    assert second.headers.get("x-admin-cache") == "hit"
    assert first.headers.get("access-control-allow-origin")
    assert second.headers.get("access-control-allow-origin") == first.headers.get("access-control-allow-origin")


@pytest.mark.asyncio
async def test_other_admin_endpoints_are_not_cached(client):
    await client.get("/api/admin/students", headers=ADMIN)
    assert admin_cache._store == {}


@pytest.mark.asyncio
async def test_read_only_preview_post_keeps_the_cache(client):
    """Recovery's "who would get a reminder" check is a POST that only reads; opening that
    dialog must not throw away the 5-minute dashboard numbers. A real write still clears."""
    await client.get("/api/admin/stats", headers=ADMIN)
    assert admin_cache._store
    r = await client.post("/api/admin/activation/preview", headers=ADMIN, json={"student_ids": [1]})
    assert r.status_code == 200
    assert admin_cache._store
    await client.post("/api/admin/activation/run", headers=ADMIN, json={})
    assert admin_cache._store == {}
