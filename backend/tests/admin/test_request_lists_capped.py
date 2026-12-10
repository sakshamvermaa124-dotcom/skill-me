"""
Change-request and urgent-request lists (11 Dec): the open queue is always complete, decided
requests are capped to the newest N, and `total` gives the real count. Order is unchanged
(oldest first), so with no cap reached the lists are exactly what they were before.
"""
import pytest

from services import change_request_service as cr
from services.urgent_request_service import urgent_request_service as ur
from tests.conftest import test_db, seed_student, seed_batch


async def _seed_change(sid, bid, status, day):
    return await test_db.insert(
        "INSERT INTO change_requests (student_id, batch_id, request_type, payload, status, created_at)"
        " VALUES (?, ?, 'withdraw', '{}', ?, ?)", (sid, bid, status, f"2026-11-{day:02d} 10:00:00"))


async def _seed_urgent(sid, bid, status, day):
    return await test_db.insert(
        "INSERT INTO urgent_requests (student_id, batch_id, request_type, status, created_at)"
        " VALUES (?, ?, 'all', ?, ?)", (sid, bid, status, f"2026-11-{day:02d} 10:00:00"))


async def _world(seed):
    sid = await seed_student(test_db, email="req@example.com", status="enrolled")
    ids = {}
    # day: 1..8, statuses interleaved so "newest" is decided by created_at, not by id alone
    plan = [("pending", 1), ("approved", 2), ("rejected", 3), ("approved", 4),
            ("pending", 5), ("approved", 6), ("rejected", 7), ("approved", 8)]
    if seed is _seed_urgent:
        plan = [(("fulfilled" if s == "approved" else s), d) for s, d in plan]
    for status, day in plan:  # one batch each: a batch holds one request of each type
        bid = await seed_batch(test_db, batch_number=day)
        ids[day] = await seed(sid, bid, status, day)
    return ids


@pytest.mark.admin
class TestChangeRequestsCapped:
    async def test_uncapped_lists_are_unchanged(self, client, admin_headers):
        ids = await _world(_seed_change)
        allr = (await client.get("/api/admin/change-requests?status=", headers=admin_headers)).json()
        # pending first, then the rest, each oldest first (same order as before the cap)
        assert [r["id"] for r in allr["requests"]] == [ids[1], ids[5], ids[2], ids[3], ids[4], ids[6], ids[7], ids[8]]
        assert allr["total"] == 8 and allr["pending"] == 2
        pend = (await client.get("/api/admin/change-requests", headers=admin_headers)).json()
        assert [r["id"] for r in pend["requests"]] == [ids[1], ids[5]] and pend["total"] == 2
        appr = (await client.get("/api/admin/change-requests?status=approved", headers=admin_headers)).json()
        assert [r["id"] for r in appr["requests"]] == [ids[2], ids[4], ids[6], ids[8]] and appr["total"] == 4

    async def test_cap_keeps_the_newest_decided_and_every_open_one(self, client):
        ids = await _world(_seed_change)
        rows = await cr.list_requests(None, history_limit=2)
        assert [r["id"] for r in rows] == [ids[1], ids[5], ids[7], ids[8]]  # both open + 2 newest decided
        rows = await cr.list_requests("approved", history_limit=2)
        assert [r["id"] for r in rows] == [ids[6], ids[8]]                   # newest 2, oldest first
        assert len(await cr.list_requests("pending", history_limit=1)) == 2  # the queue is never capped
        assert await cr.count_requests("approved") == 4 and await cr.count_requests(None) == 8


@pytest.mark.admin
class TestUrgentRequestsCapped:
    async def test_uncapped_lists_are_unchanged(self, client, admin_headers):
        ids = await _world(_seed_urgent)
        allr = (await client.get("/api/admin/urgent-requests", headers=admin_headers)).json()
        assert [r["id"] for r in allr["requests"]] == [ids[d] for d in range(1, 9)]  # oldest first
        assert allr["total"] == 8 and allr["count"] == 8
        pend = (await client.get("/api/admin/urgent-requests?status=pending", headers=admin_headers)).json()
        assert [r["id"] for r in pend["requests"]] == [ids[1], ids[5]] and pend["total"] == 2
        done = (await client.get("/api/admin/urgent-requests?status=fulfilled", headers=admin_headers)).json()
        assert [r["id"] for r in done["requests"]] == [ids[2], ids[4], ids[6], ids[8]] and done["total"] == 4

    async def test_cap_keeps_the_newest_decided_and_every_pending_one(self, client):
        ids = await _world(_seed_urgent)
        rows = await ur.list_requests(None, history_limit=2)
        assert [r["id"] for r in rows] == [ids[1], ids[5], ids[7], ids[8]]
        rows = await ur.list_requests("fulfilled", history_limit=2)
        assert [r["id"] for r in rows] == [ids[6], ids[8]]
        assert len(await ur.list_requests("pending", history_limit=1)) == 2
        assert await ur.count_requests("fulfilled") == 4 and await ur.count_requests(None) == 8
