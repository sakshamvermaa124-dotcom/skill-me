"""
Admin panel read-cost changes (10 Dec): reviewed submission lists are capped and newest first,
the admin read cache covers more endpoints with their own lifetimes, and the Recovery page
shares the panel's analytics snapshot instead of loading its own on every call.
"""
from unittest.mock import patch

import pytest

from middleware import admin_cache
from tests.conftest import test_db, seed_student, seed_batch, seed_enrollment


async def _sub(student_id, batch_id, week, status, submitted, reviewed=None):
    return await test_db.insert(
        """INSERT INTO submissions (student_id, batch_id, week, linkedin_url, status, submitted_at, reviewed_at)
           VALUES (?, ?, ?, 'https://linkedin.com/posts/x', ?, ?, ?)""",
        (student_id, batch_id, week, status, submitted, reviewed))


@pytest.mark.admin
class TestReviewedSubmissionsAreCapped:
    async def _seed(self):
        sid = await seed_student(test_db, email="subs@example.com", status="enrolled")
        bid = await seed_batch(test_db)
        await seed_enrollment(test_db, sid, bid)
        ids = []
        for week, day in ((1, 1), (2, 2), (3, 3)):
            ids.append(await _sub(sid, bid, week, "approved", f"2026-12-0{day} 10:00:00", f"2026-12-0{day} 12:00:00"))
        p1 = await _sub(sid, bid, 4, "pending", "2026-12-05 10:00:00")
        other = await seed_student(test_db, email="subs2@example.com", status="enrolled")
        await seed_enrollment(test_db, other, bid)
        p2 = await _sub(other, bid, 1, "pending", "2026-12-04 10:00:00")
        return ids, (p1, p2)

    async def test_approved_is_newest_first_with_limit_and_total(self, client, admin_headers):
        approved, _ = await self._seed()
        d = (await client.get("/api/admin/submissions?status=approved&limit=2", headers=admin_headers)).json()
        assert [s["id"] for s in d["submissions"]] == [approved[2], approved[1]]
        assert d["total"] == 3 and d["newest_first"] is True

    async def test_pending_queue_is_complete_and_oldest_first(self, client, admin_headers):
        _, (p1, p2) = await self._seed()
        d = (await client.get("/api/admin/submissions?status=pending&limit=1", headers=admin_headers)).json()
        assert [s["id"] for s in d["submissions"]] == [p2, p1]  # limit ignored for the queue
        assert d["total"] == 2 and d["newest_first"] is False

    async def test_all_counts_everything(self, client, admin_headers):
        await self._seed()
        d = (await client.get("/api/admin/submissions", headers=admin_headers)).json()
        assert d["total"] == 5 and len(d["submissions"]) == 5


@pytest.mark.admin
class TestAdminCacheRules:
    def test_lifetimes(self):
        assert admin_cache._ttl("/api/admin/stats") == 300
        assert admin_cache._ttl("/api/admin/students/status-counts") == 60
        assert admin_cache._ttl("/api/admin/reminders/preview") == 120
        assert admin_cache._ttl("/api/admin/analytics/data-quality") == 300
        assert admin_cache._ttl("/api/admin/submissions") is None  # the review queue is always live
        assert admin_cache._ttl("/api/admin/students") is None

    async def test_status_counts_are_cached_until_an_admin_write(self, client, admin_headers):
        await seed_student(test_db, email="c1@example.com")
        r1 = await client.get("/api/admin/students/status-counts", headers=admin_headers)
        await seed_student(test_db, email="c2@example.com")
        r2 = await client.get("/api/admin/students/status-counts", headers=admin_headers)
        assert r2.headers.get("X-Admin-Cache") == "hit" and r1.json() == r2.json()
        await client.post("/api/admin/email/failed/resend", headers=admin_headers)  # any admin write
        r3 = await client.get("/api/admin/students/status-counts", headers=admin_headers)
        assert r3.headers.get("X-Admin-Cache") is None


@pytest.mark.admin
async def test_recovery_and_overview_share_one_dataset_load(client, admin_headers):
    from routes import admin as admin_routes
    from services import analytics_service
    admin_routes._invalidate_analytics()
    real = analytics_service.load_raw
    calls = {"n": 0}

    async def counting(db):
        calls["n"] += 1
        return await real(db)
    with patch.object(analytics_service, "load_raw", counting):
        for url in ("/api/admin/activation/summary", "/api/admin/activation/students", "/api/admin/stats"):
            assert (await client.get(url, headers=admin_headers)).status_code == 200
    assert calls["n"] == 1


@pytest.mark.admin
async def test_badges_match_stats(client, admin_headers):
    sid = await seed_student(test_db, email="b1@example.com", status="applied")
    await seed_student(test_db, email="b2@example.com", status="enrolled")
    bid = await seed_batch(test_db)
    await seed_enrollment(test_db, sid, bid)
    await _sub(sid, bid, 1, "pending", "2026-12-05 10:00:00")
    badges = (await client.get("/api/admin/badges", headers=admin_headers)).json()
    stats = (await client.get("/api/admin/stats", headers=admin_headers)).json()
    for k, v in badges.items():
        assert stats[k] == v, k
    assert badges["pending_applications"] >= 1 and badges["pending_submissions"] == 1
