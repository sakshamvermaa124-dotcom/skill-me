"""
Student change requests: a later start date, withdrawal, and (active Cloud / AWS interns only)
a switch to DevOps. One chance per kind per internship, one under review at a time, approved
or rejected by an admin; approving applies the change with no manual work.
"""
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest

from services.email_service import _render
from tests.conftest import test_db, seed_student, seed_batch, seed_enrollment, seed_payment, auth_headers

ADMIN = {"X-Admin-Key": "test-admin-key"}
REASON = "I have college exams until the 14th and want to start after them."


def _day(offset: int) -> str:
    return (datetime.utcnow().date() + timedelta(days=offset)).isoformat()


async def _intern(domain="web-dev", email="test@example.com", start_offset=-3):
    sid = await seed_student(test_db, email=email, domain=domain, status="enrolled")
    slug = "cloud" if domain == "cloud" else domain
    bid = await seed_batch(test_db, domain=slug, batch_number=sid)
    await test_db.execute("UPDATE batches SET start_date = ? WHERE id = ?", (_day(start_offset), bid))
    await seed_enrollment(test_db, sid, bid)
    return sid, bid


async def _state(client, sid, email="test@example.com"):
    r = await client.get(f"/api/students/progress/id/{sid}", headers=auth_headers(sid, email))
    assert r.status_code == 200, r.text
    return r.json()["student"]["change_requests"]


async def _file(client, sid, kind, reason=REASON, email="test@example.com", **extra):
    return await client.post(
        "/api/students/change-requests",
        json={"student_id": sid, "request_type": kind, "reason": reason, **extra},
        headers=auth_headers(sid, email),
    )


async def _pending_id(client):
    r = await client.get("/api/admin/change-requests", headers=ADMIN)
    assert r.status_code == 200
    rows = r.json()["requests"]
    assert rows, "expected a pending request"
    return rows[0]["id"]


def _options(state):
    return {o["type"]: o for o in state["options"]}


def _mail():
    from routes import admin as admin_routes
    return admin_routes.email_service.send_change_request_decision


# ── What the dashboard offers ────────────────────────────────────────────────

class TestOptions:
    @pytest.mark.asyncio
    async def test_no_extra_days_request(self, client):
        sid, _ = await _intern("web-dev")
        assert set(_options(await _state(client, sid))) == {"start_date", "withdraw"}
        assert (await _file(client, sid, "extension")).status_code == 400

    @pytest.mark.asyncio
    async def test_switch_only_offered_on_cloud(self, client):
        cid, _ = await _intern("cloud", email="aws@example.com")
        opts = _options(await _state(client, cid, "aws@example.com"))
        assert set(opts) == {"start_date", "withdraw", "switch_track"}
        assert opts["switch_track"]["available"] is True

    @pytest.mark.asyncio
    @pytest.mark.parametrize("track", ["web-dev", "devops", "python", "ml"])
    async def test_switch_hidden_and_refused_on_other_tracks(self, client, track):
        sid, _ = await _intern(track)
        assert "switch_track" not in _options(await _state(client, sid))
        r = await _file(client, sid, "switch_track")
        assert r.status_code == 409
        assert "Cloud / AWS" in r.json()["detail"]

    @pytest.mark.asyncio
    async def test_switch_hidden_for_dropped_aws_intern(self, client):
        sid, bid = await _intern("cloud", email="aws@example.com")
        await test_db.execute("UPDATE enrollments SET status = 'dropped' WHERE batch_id = ?", (bid,))
        assert "switch_track" not in _options(await _state(client, sid, "aws@example.com"))
        assert (await _file(client, sid, "switch_track", email="aws@example.com")).status_code == 409

    @pytest.mark.asyncio
    async def test_aws_applicant_not_enrolled_sees_nothing(self, client):
        sid = await seed_student(test_db, email="new@example.com", domain="cloud", status="applied")
        assert await _state(client, sid, "new@example.com") is None
        assert (await _file(client, sid, "switch_track", email="new@example.com")).status_code == 404

    @pytest.mark.asyncio
    async def test_later_start_blocked_after_first_submission(self, client):
        sid, bid = await _intern()
        await test_db.insert(
            "INSERT INTO submissions (student_id, batch_id, week, linkedin_url) VALUES (?, ?, 1, 'https://linkedin.com/posts/x')",
            (sid, bid),
        )
        opts = _options(await _state(client, sid))
        assert opts["start_date"]["available"] is False
        assert "first task" in opts["start_date"]["blocked_reason"]
        r = await _file(client, sid, "start_date", new_start_date=_day(5))
        assert r.status_code == 409



# ── Filing ───────────────────────────────────────────────────────────────────

class TestFiling:
    @pytest.mark.asyncio
    async def test_reason_required(self, client):
        sid, _ = await _intern()
        r = await _file(client, sid, "withdraw", reason="busy")
        assert r.status_code == 400

    @pytest.mark.asyncio
    async def test_date_must_be_in_window(self, client):
        sid, _ = await _intern()
        assert (await _file(client, sid, "start_date", new_start_date=_day(0))).status_code == 400
        assert (await _file(client, sid, "start_date", new_start_date=_day(31))).status_code == 400
        assert (await _file(client, sid, "start_date", new_start_date=_day(30))).status_code == 200

    @pytest.mark.asyncio
    async def test_one_under_review_at_a_time(self, client):
        sid, _ = await _intern()
        r = await _file(client, sid, "start_date", new_start_date=_day(5))
        assert r.status_code == 200
        state = r.json()
        assert state["has_pending"] is True
        assert all(not o["available"] for o in state["options"])
        assert (await _file(client, sid, "withdraw")).status_code == 409

    @pytest.mark.asyncio
    async def test_cannot_file_for_someone_else(self, client):
        sid, _ = await _intern()
        other, _ = await _intern(email="other@example.com")
        r = await client.post(
            "/api/students/change-requests",
            json={"student_id": sid, "request_type": "withdraw", "reason": REASON},
            headers=auth_headers(other, "other@example.com"),
        )
        assert r.status_code == 403


# ── Admin decisions apply themselves ─────────────────────────────────────────

class TestApprove:
    @pytest.mark.asyncio
    async def test_approved_request_shows_outcome_and_uses_the_chance(self, client):
        sid, bid = await _intern()
        await _file(client, sid, "start_date", new_start_date=_day(9))
        rid = await _pending_id(client)
        r = await client.post(f"/api/admin/change-requests/{rid}/approve", json={"admin_note": "Good luck!"}, headers=ADMIN)
        assert r.status_code == 200, r.text

        state = await _state(client, sid)
        req = state["requests"][0]
        assert (req["status"], req["admin_note"]) == ("approved", "Good luck!")
        assert "start date is now" in req["outcome"]
        opts = _options(state)
        assert opts["start_date"]["used"] is True and opts["start_date"]["available"] is False
        assert opts["withdraw"]["available"] is True   # other kinds open again once answered

        mail = _mail()
        mail.assert_awaited_once()
        assert mail.await_args.kwargs["approved"] is True
        assert mail.await_args.kwargs["request_type"] == "start_date"

        # One chance: the same kind can't be asked again.
        assert (await _file(client, sid, "start_date", new_start_date=_day(12))).status_code == 409

    @pytest.mark.asyncio
    async def test_later_start_moves_dates(self, client):
        sid, bid = await _intern()
        new = _day(10)
        await _file(client, sid, "start_date", new_start_date=new)
        rid = await _pending_id(client)
        assert (await client.post(f"/api/admin/change-requests/{rid}/approve", headers=ADMIN)).status_code == 200
        b = await test_db.fetch_one("SELECT start_date, end_date FROM batches WHERE id = ?", (bid,))
        assert b["start_date"] == new
        assert b["end_date"] == (datetime.fromisoformat(new) + timedelta(days=28)).date().isoformat()
        e = await test_db.fetch_one("SELECT reminders_paused_until FROM enrollments WHERE batch_id = ?", (bid,))
        assert e["reminders_paused_until"] == new

    @pytest.mark.asyncio
    async def test_withdraw_drops_internship(self, client):
        sid, bid = await _intern()
        await _file(client, sid, "withdraw")
        rid = await _pending_id(client)
        assert (await client.post(f"/api/admin/change-requests/{rid}/approve", headers=ADMIN)).status_code == 200
        e = await test_db.fetch_one("SELECT status FROM enrollments WHERE batch_id = ?", (bid,))
        s = await test_db.fetch_one("SELECT status FROM students WHERE id = ?", (sid,))
        assert (e["status"], s["status"]) == ("dropped", "dropped")

    @pytest.mark.asyncio
    async def test_switch_moves_cloud_to_devops(self, client):
        sid, bid = await _intern("cloud", email="aws@example.com")
        await _file(client, sid, "switch_track", email="aws@example.com")
        rid = await _pending_id(client)
        r = await client.post(f"/api/admin/change-requests/{rid}/approve", headers=ADMIN)
        assert r.status_code == 200, r.text
        assert (await test_db.fetch_one("SELECT domain FROM students WHERE id = ?", (sid,)))["domain"] == "devops"
        assert (await test_db.fetch_one("SELECT domain FROM batches WHERE id = ?", (bid,)))["domain"] == "devops"
        assert _mail().await_args.kwargs["domain"] == "devops"   # emailed with the new track
        # The Tasks tab now serves the DevOps project, with no manual step.
        from services.project_curriculum import get_project_track_for_student
        tasks = await client.get(f"/api/tasks/current/{sid}/{bid}", headers=auth_headers(sid, "aws@example.com"))
        assert tasks.status_code == 200, tasks.text
        assert get_project_track_for_student("devops", sid)["project_name"] in tasks.text
        assert get_project_track_for_student("cloud", sid)["project_name"] not in tasks.text
        # Now on DevOps: the switch is no longer offered (it stays in their history).
        state = await _state(client, sid, "aws@example.com")
        assert "switch_track" not in _options(state)
        assert state["requests"][0]["type"] == "switch_track"

    @pytest.mark.asyncio
    async def test_switch_blocked_with_existing_devops_application(self, client):
        sid, _ = await _intern("cloud", email="aws@example.com")
        await seed_student(test_db, email="aws@example.com", domain="devops")
        opts = _options(await _state(client, sid, "aws@example.com"))
        assert opts["switch_track"]["available"] is False
        assert "DevOps internship" in opts["switch_track"]["blocked_reason"]

    @pytest.mark.asyncio
    async def test_stale_request_is_not_applied(self, client):
        sid, bid = await _intern()
        old_start = (await test_db.fetch_one("SELECT start_date FROM batches WHERE id = ?", (bid,)))["start_date"]
        await _file(client, sid, "start_date", new_start_date=_day(10))
        # The intern submits a task while the request waits for review.
        await test_db.insert(
            "INSERT INTO submissions (student_id, batch_id, week, linkedin_url) VALUES (?, ?, 1, 'https://linkedin.com/posts/x')",
            (sid, bid),
        )
        rid = await _pending_id(client)
        r = await client.post(f"/api/admin/change-requests/{rid}/approve", headers=ADMIN)
        assert r.status_code == 409
        assert (await test_db.fetch_one("SELECT start_date FROM batches WHERE id = ?", (bid,)))["start_date"] == old_start
        # Back in the queue so the admin can reject it.
        assert (await test_db.fetch_one("SELECT status FROM change_requests WHERE id = ?", (rid,)))["status"] == "pending"
        _mail().assert_not_awaited()

    @pytest.mark.asyncio
    async def test_cannot_decide_twice(self, client):
        sid, _ = await _intern()
        await _file(client, sid, "withdraw")
        rid = await _pending_id(client)
        assert (await client.post(f"/api/admin/change-requests/{rid}/approve", headers=ADMIN)).status_code == 200
        assert (await client.post(f"/api/admin/change-requests/{rid}/approve", headers=ADMIN)).status_code == 409
        assert (await client.post(f"/api/admin/change-requests/{rid}/reject", headers=ADMIN)).status_code == 409

    @pytest.mark.asyncio
    async def test_paid_intern_cannot_withdraw(self, client):
        sid, bid = await _intern()
        await seed_payment(test_db, sid, bid)
        assert _options(await _state(client, sid))["withdraw"]["available"] is False


class TestReject:
    @pytest.mark.asyncio
    async def test_reject_changes_nothing_and_uses_the_chance(self, client):
        sid, bid = await _intern()
        await _file(client, sid, "withdraw")
        rid = await _pending_id(client)
        r = await client.post(f"/api/admin/change-requests/{rid}/reject", json={"admin_note": "Please try one more week."}, headers=ADMIN)
        assert r.status_code == 200
        e = await test_db.fetch_one("SELECT status FROM enrollments WHERE batch_id = ?", (bid,))
        assert e["status"] == "enrolled"
        req = (await _state(client, sid))["requests"][0]
        assert (req["status"], req["admin_note"]) == ("rejected", "Please try one more week.")
        assert _mail().await_args.kwargs["approved"] is False
        assert (await _file(client, sid, "withdraw")).status_code == 409

    @pytest.mark.asyncio
    async def test_admin_list_and_stats(self, client):
        sid, _ = await _intern()
        await _file(client, sid, "withdraw")
        r = await client.get("/api/admin/change-requests", headers=ADMIN)
        body = r.json()
        assert body["pending"] == 1
        row = body["requests"][0]
        assert row["email"] == "test@example.com" and "Internship closes" in row["effect"]
        assert (await client.get("/api/admin/change-requests", headers={})).status_code in (401, 403)


# ── Reminders follow approved changes ────────────────────────────────────────

class TestReminders:
    @pytest.mark.asyncio
    async def test_paused_intern_gets_no_task_reminder(self, client):
        from services import reminder_service
        sid, bid = await _intern(start_offset=-12)
        await test_db.execute("UPDATE enrollments SET joined_at = ? WHERE batch_id = ?", (_day(-12) + " 09:00:00", bid))
        with patch.object(reminder_service, "db", test_db):
            assert [r["student_id"] for r in await reminder_service.get_inactive_students()] == [sid]
            await test_db.execute("UPDATE enrollments SET reminders_paused_until = ? WHERE batch_id = ?", (_day(3), bid))
            assert await reminder_service.get_inactive_students() == []

    @pytest.mark.asyncio
    async def test_recent_reminder_cooldown(self, client):
        """Only a *sent* task_reminder inside the cooldown blocks a new one; other mail never does."""
        from services import reminder_service
        sid, bid = await _intern(start_offset=-12)
        await test_db.execute("UPDATE enrollments SET joined_at = ? WHERE batch_id = ?", (_day(-12) + " 09:00:00", bid))

        async def log(email_type, status, days_ago, to="test@example.com"):
            await test_db.execute(
                "INSERT INTO email_logs (recipient_email, email_type, subject, status, sent_at) "
                "VALUES (?, ?, 's', ?, datetime('now', ?))", (to, email_type, status, f"-{days_ago} days"))

        with patch.object(reminder_service, "db", test_db):
            await log("offer_letter", "sent", 1)        # other email types don't count
            await log("task_reminder", "failed", 1)     # a failed reminder doesn't count
            await log("task_reminder", "sent", 10)      # outside the 7-day cooldown
            await log("task_reminder", "sent", 1, to="someone-else@example.com")
            assert [r["student_id"] for r in await reminder_service.get_inactive_students()] == [sid]
            await log("task_reminder", "sent", 2)       # inside the cooldown: skipped
            assert await reminder_service.get_inactive_students() == []

    @pytest.mark.asyncio
    async def test_later_start_resets_inactivity_clock(self, client):
        from services import reminder_service
        sid, bid = await _intern(start_offset=-1)
        await test_db.execute("UPDATE enrollments SET joined_at = ? WHERE batch_id = ?", (_day(-20) + " 09:00:00", bid))
        with patch.object(reminder_service, "db", test_db):
            # Joined 20 days ago but only started yesterday: not "inactive" yet.
            assert await reminder_service.get_inactive_students() == []


# ── Email ────────────────────────────────────────────────────────────────────

class TestEmail:
    def test_approved_email(self):
        html = _render("change_request_decision.html", first_name="Asha", domain_label="DevOps",
                       request_label="A later start date", approved=True, outcome="Your new start date is 15 December 2026.",
                       admin_note=None)
        assert "Approved, Asha" in html and "Your new start date is 15 December 2026." in html
        assert "can't be sent again" not in html

    def test_rejected_email_escapes_note(self):
        html = _render("change_request_decision.html", first_name="Asha", domain_label="DevOps",
                       request_label="Withdraw from the internship", approved=False, outcome=None,
                       admin_note="<b>finish week 1</b>")
        assert "Not approved" in html and "can't be sent again" in html
        assert "&lt;b&gt;finish week 1&lt;/b&gt;" in html
