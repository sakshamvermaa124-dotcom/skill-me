"""
Automatic resend of failed emails: an email that fails when sent inline is resent by
retry_failed_emails() at most twice (15 min after the failure, then 60 min later), never for a
refused recipient or an OTP, without using up a try when Brevo is out of quota, and not at all if
the same email reached the person later.
"""
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from services import email_service as es
from tests.conftest import test_db


@pytest.fixture(autouse=True)
def _db():
    test_db.reset()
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


SMTP_ERR = "smtp_error: acct: 421 try again later"


async def _send_inline(email="a@example.com"):
    await es.email_service.send_shortlist_notification(
        first_name="A", last_name="B", email=email, domain="web-dev")


async def _rows():
    return await test_db.fetch_all("SELECT * FROM email_logs ORDER BY id")


async def _make_due(log_id=None):
    """Pretend the wait is over."""
    where = "WHERE id = ?" if log_id else "WHERE next_attempt_at IS NOT NULL"
    await test_db.execute(f"UPDATE email_logs SET next_attempt_at = '2000-01-01 00:00:00' {where}",
                          (log_id,) if log_id else ())


def _utc(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_inline_failure_is_scheduled_15_minutes_out_and_not_sent_early(monkeypatch):
    smtp = FakeSMTP(SMTP_ERR)
    monkeypatch.setattr(es, "_send_detailed", smtp)
    await _send_inline()
    row = (await _rows())[0]
    assert row["status"] == "failed"
    wait = _utc(row["next_attempt_at"]) - datetime.now(timezone.utc)
    assert timedelta(minutes=14) < wait <= timedelta(minutes=15)

    counts = await es.retry_failed_emails()
    assert counts["sent"] == 0 and smtp.sent_to == ["a@example.com"]  # not due yet


@pytest.mark.asyncio
async def test_due_failure_is_resent_on_the_same_row(monkeypatch):
    smtp = FakeSMTP(SMTP_ERR, "ok")
    monkeypatch.setattr(es, "_send_detailed", smtp)
    await _send_inline()
    await _make_due()

    counts = await es.retry_failed_emails()
    assert counts["sent"] == 1
    rows = await _rows()
    assert len(rows) == 1  # same row updated, no duplicate log
    r = rows[0]
    assert r["status"] == "sent" and r["auto_resends"] == 1
    assert r["error_message"] is None and r["next_attempt_at"] is None and r["claim_token"] is None
    assert r["message_tag"] == f"log{r['id']}" and r["smtp_account"] == "acct@smtp-brevo.com"


@pytest.mark.asyncio
async def test_resends_at_most_twice_then_stops(monkeypatch):
    smtp = FakeSMTP(SMTP_ERR, SMTP_ERR, SMTP_ERR, "ok")
    monkeypatch.setattr(es, "_send_detailed", smtp)
    await _send_inline()

    await _make_due()
    assert (await es.retry_failed_emails())["retry"] == 1
    r = (await _rows())[0]
    assert r["auto_resends"] == 1 and r["status"] == "failed"
    wait = _utc(r["next_attempt_at"]) - datetime.now(timezone.utc)
    assert timedelta(minutes=59) < wait <= timedelta(minutes=60)  # second try an hour later

    await _make_due()
    assert (await es.retry_failed_emails())["gave_up"] == 1
    r = (await _rows())[0]
    assert r["auto_resends"] == 2 and r["status"] == "failed" and r["next_attempt_at"] is None
    assert r["error_message"] == SMTP_ERR

    # Nothing is due any more, however many times the job runs
    for _ in range(3):
        await es.retry_failed_emails()
    assert len(smtp.sent_to) == 3  # the original send + 2 automatic resends


@pytest.mark.asyncio
async def test_refused_recipient_and_otp_are_never_auto_resent(monkeypatch):
    smtp = FakeSMTP("recipient_refused: 550 no such user", SMTP_ERR)
    monkeypatch.setattr(es, "_send_detailed", smtp)
    await _send_inline("bad@example.com")
    await es._send_and_log("otp@example.com", "", "Your code", "<p>123456</p>", email_type="otp_login")
    rows = await _rows()
    assert [r["status"] for r in rows] == ["failed", "failed"]
    assert all(r["next_attempt_at"] is None for r in rows)
    assert (await es.retry_failed_emails())["sent"] == 0

    # A refusal on an automatic resend also ends it
    await test_db.execute("DELETE FROM email_logs")
    smtp2 = FakeSMTP(SMTP_ERR, "recipient_refused: 550 mailbox full")
    monkeypatch.setattr(es, "_send_detailed", smtp2)
    await _send_inline()
    await _make_due()
    assert (await es.retry_failed_emails())["gave_up"] == 1
    assert (await _rows())[0]["next_attempt_at"] is None


@pytest.mark.asyncio
async def test_quota_exhausted_waits_for_reset_without_using_a_try(monkeypatch):
    quota = "quota_exhausted: every Brevo account is out of today's quota"
    smtp = FakeSMTP(quota, quota)
    monkeypatch.setattr(es, "_send_detailed", smtp)
    await _send_inline()
    r = (await _rows())[0]
    reset = _utc(r["next_attempt_at"])
    assert (reset.hour, reset.minute) == (0, 10) and reset > datetime.now(timezone.utc)

    await _make_due()
    assert (await es.retry_failed_emails())["deferred"] == 1
    r = (await _rows())[0]
    assert r["auto_resends"] == 0  # try given back
    assert (_utc(r["next_attempt_at"]).hour, _utc(r["next_attempt_at"]).minute) == (0, 10)


@pytest.mark.asyncio
async def test_not_resent_when_the_same_email_was_delivered_later(monkeypatch):
    smtp = FakeSMTP(SMTP_ERR, "ok")
    monkeypatch.setattr(es, "_send_detailed", smtp)
    await _send_inline()   # fails
    await _send_inline()   # admin re-triggered it; delivered
    await _make_due()
    counts = await es.retry_failed_emails()
    assert counts["superseded"] == 1 and counts["sent"] == 0
    rows = await _rows()
    assert [r["status"] for r in rows] == ["failed", "sent"]
    assert rows[0]["next_attempt_at"] is None
    assert len(smtp.sent_to) == 2


@pytest.mark.asyncio
async def test_a_row_can_only_be_claimed_once(monkeypatch):
    smtp = FakeSMTP(SMTP_ERR, SMTP_ERR)
    monkeypatch.setattr(es, "_send_detailed", smtp)
    await _send_inline()
    log_id = (await _rows())[0]["id"]
    await _make_due(log_id)
    first = await es._auto_resend_row(test_db, log_id)
    second = await es._auto_resend_row(test_db, log_id)  # e.g. a second server instance
    assert first == "retry" and second == "not_claimed"
    assert len(smtp.sent_to) == 2


@pytest.mark.asyncio
async def test_backfill_schedules_recent_old_failures_once():
    def ins(email, *, days_ago=1, error=SMTP_ERR, attempts=0, email_type="welcome", body="<p>hi</p>"):
        sent_at = (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S")
        return test_db.insert(
            "INSERT INTO email_logs (recipient_email, email_type, subject, status, error_message, body, "
            "attempts, sent_at) VALUES (?, ?, 'S', 'failed', ?, ?, ?, ?)",
            (email, email_type, error, body, attempts, sent_at))

    await ins("recent@x.com")
    await ins("old@x.com", days_ago=10)
    await ins("refused@x.com", error="recipient_refused: 550")
    await ins("outbox@x.com", attempts=6)                 # outbox already retried it 6 times
    await ins("otp@x.com", email_type="otp_login")
    await ins("nobody@x.com", body=None)                  # nothing stored to resend

    sql = es.auto_resend_backfill_sql()
    await test_db.execute(sql)
    scheduled = {r["recipient_email"] for r in await _rows() if r["next_attempt_at"]}
    assert scheduled == {"recent@x.com"}

    # After its two resends the row isn't picked up again on the next startup
    await test_db.execute("UPDATE email_logs SET auto_resends = 2, next_attempt_at = NULL")
    await test_db.execute(sql)
    assert all(r["next_attempt_at"] is None for r in await _rows())
