"""
Durable email outbox: admin lifecycle emails are stored as 'queued' before the request returns
and sent by drain_outbox(), so a restart can't lose them. Covers retries, quota deferral,
claim safety (no double send) and recovery of sends interrupted mid-flight.
"""
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from services import email_service as es
from tests.conftest import test_db


@pytest.fixture(autouse=True)
def _db():
    with patch("db.database.db", test_db):
        yield


class FakeSMTP:
    """Replaces _send_detailed; returns scripted outcomes and records who was sent to."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.sent_to: list[str] = []

    async def __call__(self, to_email, to_name, subject, body, tag=None):
        self.sent_to.append(to_email)
        out = self.outcomes.pop(0) if self.outcomes else "ok"
        if out == "ok":
            return True, "acct@smtp-brevo.com", None
        return False, None, out


async def _queue(email="a@example.com", n=1):
    with es.queue_emails():
        for i in range(n):
            await es.email_service.send_shortlist_notification(
                first_name="A", last_name="B", email=email if n == 1 else f"{i}{email}", domain="web-dev")


async def _rows():
    return await test_db.fetch_all("SELECT * FROM email_logs ORDER BY id")


@pytest.mark.asyncio
async def test_queue_mode_stores_without_sending(monkeypatch):
    smtp = FakeSMTP()
    monkeypatch.setattr(es, "_send_detailed", smtp)
    await _queue()
    rows = await _rows()
    assert [r["status"] for r in rows] == ["queued"]
    assert rows[0]["body"] and rows[0]["email_type"] == "shortlisted"
    assert smtp.sent_to == []


@pytest.mark.asyncio
async def test_outside_queue_mode_sends_inline(monkeypatch):
    smtp = FakeSMTP()
    monkeypatch.setattr(es, "_send_detailed", smtp)
    await es.email_service.send_shortlist_notification(first_name="A", last_name="B", email="x@example.com", domain="web-dev")
    assert smtp.sent_to == ["x@example.com"]
    assert (await _rows())[0]["status"] == "sent"


@pytest.mark.asyncio
async def test_drain_sends_every_queued_email_once(monkeypatch):
    smtp = FakeSMTP()
    monkeypatch.setattr(es, "_send_detailed", smtp)
    await _queue(n=60)  # more than one drain batch
    counts = await es.drain_outbox()
    assert counts["sent"] == 60
    rows = await _rows()
    assert all(r["status"] == "sent" for r in rows)
    assert all(r["smtp_account"] == "acct@smtp-brevo.com" and r["message_tag"] == f"log{r['id']}" for r in rows)
    assert len(smtp.sent_to) == len(set(smtp.sent_to)) == 60
    # A second drain has nothing to do
    assert (await es.drain_outbox())["sent"] == 0
    assert len(smtp.sent_to) == 60


@pytest.mark.asyncio
async def test_transient_error_retries_then_succeeds(monkeypatch):
    smtp = FakeSMTP("smtp_error: timeout", "ok")
    monkeypatch.setattr(es, "_send_detailed", smtp)
    await _queue()
    assert (await es.drain_outbox())["retry"] == 1
    row = (await _rows())[0]
    assert row["status"] == "queued" and row["error_message"].startswith("smtp_error")
    assert row["next_attempt_at"] > es._utc_str(datetime.now(timezone.utc))
    # Not due yet — nothing happens
    assert (await es.drain_outbox())["sent"] == 0
    # Make it due and drain again
    await test_db.execute("UPDATE email_logs SET next_attempt_at = NULL")
    assert (await es.drain_outbox())["sent"] == 1
    row = (await _rows())[0]
    assert row["status"] == "sent" and row["error_message"] is None and row["attempts"] == 2


@pytest.mark.asyncio
async def test_gives_up_after_max_attempts_and_is_resendable(monkeypatch):
    smtp = FakeSMTP(*["smtp_error: down"] * es.OUTBOX_MAX_ATTEMPTS)
    monkeypatch.setattr(es, "_send_detailed", smtp)
    await _queue()
    for _ in range(es.OUTBOX_MAX_ATTEMPTS):
        await test_db.execute("UPDATE email_logs SET next_attempt_at = NULL")
        await es.drain_outbox()
    row = (await _rows())[0]
    assert row["status"] == "failed"
    assert row["attempts"] == es.OUTBOX_MAX_ATTEMPTS
    # Shows up for the existing manual "Resend" button
    monkeypatch.setattr(es, "_send_detailed", FakeSMTP("ok"))
    assert (await es.resend_failed_email(row["id"]))["status"] == "sent"


@pytest.mark.asyncio
async def test_quota_exhausted_waits_for_reset_without_using_attempts(monkeypatch):
    monkeypatch.setattr(es, "_send_detailed", FakeSMTP("quota_exhausted: all accounts out"))
    await _queue()
    assert (await es.drain_outbox())["deferred"] == 1
    row = (await _rows())[0]
    assert row["status"] == "queued" and row["attempts"] == 0
    tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%d")
    assert row["next_attempt_at"].startswith(tomorrow)


@pytest.mark.asyncio
async def test_refused_recipient_fails_immediately(monkeypatch):
    monkeypatch.setattr(es, "_send_detailed", FakeSMTP("recipient_refused: 550 no such user"))
    await _queue()
    assert (await es.drain_outbox())["failed"] == 1
    assert (await _rows())[0]["status"] == "failed"


@pytest.mark.asyncio
async def test_row_claimed_by_another_sender_is_not_sent_twice(monkeypatch):
    smtp = FakeSMTP()
    monkeypatch.setattr(es, "_send_detailed", smtp)
    await _queue()
    row_id = (await _rows())[0]["id"]
    # Another instance claimed it a moment ago
    await test_db.execute(
        "UPDATE email_logs SET status = 'pending', claim_token = 'other', claimed_at = ? WHERE id = ?",
        (es._utc_str(datetime.now(timezone.utc)), row_id))
    assert await es._send_outbox_row(test_db, row_id) == "not_claimed"
    assert smtp.sent_to == []


@pytest.mark.asyncio
async def test_send_interrupted_by_restart_is_recovered(monkeypatch):
    smtp = FakeSMTP()
    monkeypatch.setattr(es, "_send_detailed", smtp)
    await _queue(n=2)
    rows = await _rows()
    old = es._utc_str(datetime.now(timezone.utc) - timedelta(minutes=es.OUTBOX_STALE_MINUTES + 5))
    # Both were mid-send when the server died; Brevo's webhook confirms the second one went out.
    await test_db.execute("UPDATE email_logs SET status = 'pending', claim_token = 't', claimed_at = ?", (old,))
    await test_db.execute("UPDATE email_logs SET last_event = 'delivered' WHERE id = ?", (rows[1]["id"],))
    counts = await es.drain_outbox()
    assert counts["recovered"] == 2 and counts["sent"] == 1
    assert smtp.sent_to == [rows[0]["recipient_email"]]  # the delivered one is not re-sent
    assert all(r["status"] == "sent" for r in await _rows())


@pytest.mark.asyncio
async def test_recent_inflight_send_is_left_alone(monkeypatch):
    smtp = FakeSMTP()
    monkeypatch.setattr(es, "_send_detailed", smtp)
    await _queue()
    await test_db.execute("UPDATE email_logs SET status = 'pending', claim_token = 't', claimed_at = ?",
                          (es._utc_str(datetime.now(timezone.utc)),))
    assert (await es.drain_outbox())["recovered"] == 0
    assert smtp.sent_to == []
