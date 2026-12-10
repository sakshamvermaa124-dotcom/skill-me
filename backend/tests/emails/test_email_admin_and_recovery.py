"""
Admin email page and send-path hardening (10 Dec):
  • emails stuck in 'pending' (send went out, final update lost) are settled, not left forever
  • a Brevo delivery event marks a stuck 'pending' row as sent
  • the duplicate guard matches the address case-insensitively (and uses the indexed lookup)
  • the log list carries no bodies, resolves every name to a student, and filters by address prefix
  • the Failed emails view sorts failures into what needs doing
"""
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from services import email_service as es
from tests.conftest import test_db, seed_student


@pytest.fixture(autouse=True)
def _db():
    with patch("db.database.db", test_db):
        yield


def _ago(minutes: int) -> str:
    return es._utc_str(datetime.now(timezone.utc) - timedelta(minutes=minutes))


async def _log(email="a@example.com", email_type="application_confirmation", status="sent",
               student_id=None, sent_at=None, body="<p>hi</p>", **cols) -> int:
    fields = {"recipient_email": email, "email_type": email_type, "subject": "Subject", "status": status,
              "student_id": student_id, "body": body, "sent_at": sent_at or _ago(1), **cols}
    names = ", ".join(fields)
    return await test_db.insert(f"INSERT INTO email_logs ({names}) VALUES ({', '.join('?' * len(fields))})",
                                tuple(fields.values()))


async def _row(log_id: int) -> dict:
    return await test_db.fetch_one("SELECT * FROM email_logs WHERE id = ?", (log_id,))


# ── Stuck 'pending' rows ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_stuck_inline_send_that_was_delivered_becomes_sent():
    lid = await _log(status="pending", sent_at=_ago(30), delivered_at="2026-12-10T05:00:00+00:00")
    assert await es._recover_stale_outbox(test_db) == 1
    row = await _row(lid)
    assert row["status"] == "sent" and row["error_message"] is None


@pytest.mark.asyncio
async def test_stuck_inline_send_without_proof_fails_visibly_and_is_not_auto_resent():
    lid = await _log(status="pending", sent_at=_ago(30))
    await es._recover_stale_outbox(test_db)
    row = await _row(lid)
    assert row["status"] == "failed"
    assert row["error_message"].startswith("interrupted:")
    assert row["next_attempt_at"] is None  # it may have gone out: an admin decides


@pytest.mark.asyncio
async def test_inline_send_in_progress_is_left_alone():
    lid = await _log(status="pending", sent_at=_ago(1))
    assert await es._recover_stale_outbox(test_db) == 0
    assert (await _row(lid))["status"] == "pending"


@pytest.mark.asyncio
async def test_final_update_is_retried_once(monkeypatch):
    async def ok(*a, **k):
        return True, "acct@smtp-brevo.com", None
    monkeypatch.setattr(es, "_send_detailed", ok)
    real = test_db.execute
    calls = {"n": 0}

    async def flaky(sql, params=()):
        if sql.startswith("UPDATE email_logs SET status = ?") and calls["n"] == 0:
            calls["n"] += 1
            raise RuntimeError("blip")
        return await real(sql, params)
    monkeypatch.setattr(test_db, "execute", flaky)
    monkeypatch.setattr(es.asyncio, "sleep", lambda *_: _noop())
    assert await es._send_and_log("r@example.com", "R", "S", "<p>x</p>", email_type="welcome")
    row = await test_db.fetch_one("SELECT status FROM email_logs WHERE recipient_email = 'r@example.com'")
    assert row["status"] == "sent"


async def _noop():
    return None


# ── Brevo webhook ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_delivery_event_settles_a_pending_row(client):
    lid = await _log(status="pending")
    r = await client.post("/api/webhooks/brevo", json={"event": "delivered", "tag": f"log{lid}"})
    assert r.status_code == 200
    row = await _row(lid)
    assert row["status"] == "sent" and row["delivered_at"]


@pytest.mark.asyncio
async def test_delivery_event_does_not_change_a_failed_row(client):
    lid = await _log(status="failed")
    await client.post("/api/webhooks/brevo", json={"event": "delivered", "tag": f"log{lid}"})
    assert (await _row(lid))["status"] == "failed"


# ── Duplicate guard ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_duplicate_guard_ignores_address_case(monkeypatch):
    sent = []

    async def fake(to, *a, **k):
        sent.append(to)
        return True, "acct@smtp-brevo.com", None
    monkeypatch.setattr(es, "_send_detailed", fake)
    await _log(email="Cert@Example.com", email_type="certificate_ready")
    assert await es._send_and_log("cert@example.com", "C", "S", "<p>x</p>", email_type="certificate_ready")
    assert sent == []


# ── Admin email log ───────────────────────────────────────────────────────────

@pytest.mark.admin
class TestEmailLogList:
    async def test_list_has_no_bodies_and_resolves_the_student(self, client, admin_headers):
        sid = await seed_student(test_db, email="Mira@example.com", first_name="Mira", last_name="K")
        lid = await _log(email="mira@example.com", student_id=None, body="<p>secret body</p>")
        data = (await client.get("/api/admin/email/logs", headers=admin_headers)).json()
        log = data["logs"][0]
        assert "body" not in log and log["has_body"] == 1
        assert log["student_id"] == sid and log["student_name"] == "Mira K"
        one = (await client.get(f"/api/admin/email/logs/{lid}", headers=admin_headers)).json()
        assert one["body"] == "<p>secret body</p>"

    async def test_unknown_email_is_404(self, client, admin_headers):
        r = await client.get("/api/admin/email/logs/99999", headers=admin_headers)
        assert r.status_code == 404

    async def test_recipient_filter_matches_address_or_its_start(self, client, admin_headers):
        await _log(email="Priya.S@gmail.com")
        await _log(email="other@gmail.com")
        get = lambda q: client.get(f"/api/admin/email/logs?recipient={q}", headers=admin_headers)
        assert (await get("priya")).json()["total"] == 1
        assert (await get("PRIYA.S@GMAIL.COM")).json()["total"] == 1
        assert (await get("gmail")).json()["total"] == 0  # not a substring search any more

    async def test_newest_first_within_a_status(self, client, admin_headers):
        await _log(status="failed", sent_at="2026-12-01 10:00:00", email="old@example.com")
        await _log(status="failed", sent_at="2026-12-09 10:00:00", email="new@example.com")
        await _log(status="sent", sent_at="2026-12-10 10:00:00", email="sent@example.com")
        logs = (await client.get("/api/admin/email/logs?status=failed", headers=admin_headers)).json()["logs"]
        assert [l["recipient_email"] for l in logs] == ["new@example.com", "old@example.com"]

    async def test_next_page_is_known_exactly_without_the_total(self, client, admin_headers):
        for i in range(5):
            await _log(email=f"p{i}@example.com")
        get = lambda off: client.get(f"/api/admin/email/logs?limit=2&offset={off}", headers=admin_headers)
        first, last = (await get(0)).json(), (await get(4)).json()
        assert first["count"] == 2 and first["has_more"] is True and first["total"] == 5
        assert last["count"] == 1 and last["has_more"] is False

    async def test_total_is_counted_once_per_filter_not_per_page(self, client, admin_headers, monkeypatch):
        for i in range(3):
            await _log(email=f"c{i}@example.com")
        counts = []
        real = test_db.fetch_one

        async def spy(query, params=()):
            if "COUNT(*)" in query and "email_logs" in query:
                counts.append(query)
            return await real(query, params)

        monkeypatch.setattr(test_db, "fetch_one", spy)
        for off in (0, 1, 2, 0):
            await client.get(f"/api/admin/email/logs?limit=1&offset={off}", headers=admin_headers)
        assert len(counts) == 1
        await client.get("/api/admin/email/logs?status=sent", headers=admin_headers)
        assert len(counts) == 2  # another filter is another count

    async def test_a_new_email_still_shows_even_while_the_total_is_cached(self, client, admin_headers):
        await _log(email="one@example.com")
        assert (await client.get("/api/admin/email/logs?limit=1", headers=admin_headers)).json()["total"] == 1
        await _log(email="two@example.com")
        page = (await client.get("/api/admin/email/logs?limit=1", headers=admin_headers)).json()
        # The cached total (1) is stale, but Next is still offered and the total never claims less than is there
        assert page["has_more"] is True and page["total"] == 2


@pytest.mark.admin
class TestFailedEmails:
    async def test_groups(self, client, admin_headers):
        needs = await _log(status="failed", email="n@example.com", error_message="smtp_error: timed out")
        otp = await _log(status="failed", email="o@example.com", email_type="otp_login")
        resolved = await _log(status="failed", email="r@example.com", delivered_at="2026-12-01T00:00:00+00:00")
        retry = await _log(status="queued", email="q@example.com")
        later = await _log(status="failed", email="l@example.com", email_type="offer_letter")
        await _log(status="sent", email="L@example.com", email_type="offer_letter")
        dead = await _log(status="failed", email="d@example.com", error_message="recipient_refused: 550")
        data = (await client.get("/api/admin/email/failed", headers=admin_headers)).json()
        ids = {g: {r["id"] for r in rows} for g, rows in data["groups"].items()}
        assert ids["needs_action"] == {needs}
        assert ids["no_action"] == {otp, dead}
        assert ids["resolved"] == {resolved, later}
        assert ids["retrying"] == {retry}
        assert data["counts"]["needs_action"] == 1

    async def test_resend_all_sends_only_what_needs_action(self, client, admin_headers, monkeypatch):
        sent = []

        async def fake(to, *a, **k):
            sent.append(to)
            return True, "acct@smtp-brevo.com", None
        monkeypatch.setattr(es, "_send_detailed", fake)
        needs = await _log(status="failed", email="n@example.com")
        await _log(status="failed", email="o@example.com", email_type="otp_login")
        res = (await client.post("/api/admin/email/failed/resend", headers=admin_headers)).json()
        assert res["sent"] == 1 and sent == ["n@example.com"]
        assert (await _row(needs))["status"] == "sent"

    async def test_requires_admin(self, client):
        assert (await client.get("/api/admin/email/failed")).status_code in (401, 403)
        assert (await client.post("/api/admin/email/failed/resend")).status_code in (401, 403)


@pytest.mark.admin
async def test_email_stats_are_cached(client, admin_headers):
    await _log()
    first = (await client.get("/api/admin/email/stats", headers=admin_headers)).json()
    await _log()
    from middleware import admin_cache
    admin_cache.clear()
    again = (await client.get("/api/admin/email/stats", headers=admin_headers)).json()
    assert first["total"] == again["total"] == 1


@pytest.mark.admin
async def test_directory_is_gone(client, admin_headers):
    r = await client.get("/api/admin/email/directory", headers=admin_headers)
    assert r.status_code in (404, 405)
