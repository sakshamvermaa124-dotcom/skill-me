"""
Admin Tests — Student profile sheet (/students/{id}/profile), the IST "today" count and the
progress fields on the student list.
"""
from datetime import datetime, timedelta

import pytest
from tests.conftest import (test_db, seed_student, seed_batch, seed_enrollment, seed_payment,
                            seed_certificate)


async def _submit(student_id, batch_id, week, status, url="https://linkedin.com/posts/x"):
    reviewed = "2026-11-20 10:00:00" if status != "pending" else None
    return await test_db.insert(
        """INSERT INTO submissions (student_id, batch_id, week, linkedin_url, status, submitted_at, reviewed_at)
           VALUES (?, ?, ?, ?, ?, '2026-11-19 10:00:00', ?)""",
        (student_id, batch_id, week, url, status, reviewed),
    )


@pytest.mark.admin
class TestStudentProfile:
    async def test_requires_admin(self, client, test_student):
        r = await client.get(f"/api/admin/students/{test_student['id']}/profile")
        assert r.status_code in (401, 403)

    async def test_unknown_student_is_404(self, client, admin_headers):
        r = await client.get("/api/admin/students/99999/profile", headers=admin_headers)
        assert r.status_code == 404

    async def test_applied_student(self, client, admin_headers):
        sid = await seed_student(test_db, email="new@example.com")
        r = await client.get(f"/api/admin/students/{sid}/profile", headers=admin_headers)
        assert r.status_code == 200
        p = r.json()
        assert p["student"]["email"] == "new@example.com"
        assert [s["key"] for s in p["stages"] if s["done"]] == ["applied"]
        assert p["next_step"]["key"] == "enrolled"
        assert p["next_step"]["label"] == "Waiting for you to shortlist or enroll"
        assert [w["status"] for w in p["weeks"]] == ["not_submitted"] * 4
        assert p["enrollment"] is None
        assert p["timeline"][0]["type"] == "applied"
        # Timestamps carry an explicit UTC marker so the browser never guesses the zone
        assert p["student"]["created_at"].endswith("Z")

    async def test_shortlisted_label(self, client, admin_headers):
        sid = await seed_student(test_db, email="sl@example.com", status="shortlisted")
        p = (await client.get(f"/api/admin/students/{sid}/profile", headers=admin_headers)).json()
        assert p["next_step"]["label"] == "Shortlisted, waiting for you to enroll"

    async def test_pending_week_needs_review(self, client, admin_headers):
        sid = await seed_student(test_db, email="mid@example.com", status="enrolled")
        bid = await seed_batch(test_db)
        await seed_enrollment(test_db, sid, bid)
        await _submit(sid, bid, 1, "approved")
        await _submit(sid, bid, 2, "pending")
        p = (await client.get(f"/api/admin/students/{sid}/profile", headers=admin_headers)).json()
        assert [w["status"] for w in p["weeks"]] == ["approved", "pending", "not_submitted", "not_submitted"]
        assert p["summary"]["weeks_approved"] == 1
        assert p["next_step"]["key"] == "week2"
        assert "waiting for your review" in p["next_step"]["label"]
        assert any("Week 2 is waiting for your review" in f["text"] for f in p["flags"])

    async def test_missing_login_is_not_recorded_not_next_step(self, client, admin_headers):
        """Old rows can lack a sign-in even though the student submitted a task."""
        sid = await seed_student(test_db, email="legacy@example.com", status="enrolled")
        bid = await seed_batch(test_db)
        await seed_enrollment(test_db, sid, bid)
        await _submit(sid, bid, 1, "approved")
        p = (await client.get(f"/api/admin/students/{sid}/profile", headers=admin_headers)).json()
        login = next(s for s in p["stages"] if s["key"] == "first_login")
        assert login["done"] is False and login["missing"] is True
        assert p["next_step"]["key"] == "week2"

    async def test_approved_week_wins_over_a_rejected_one_in_another_batch(self, client, admin_headers):
        sid = await seed_student(test_db, email="re@example.com", status="enrolled")
        b1 = await seed_batch(test_db, batch_number=1)
        b2 = await seed_batch(test_db, batch_number=2)
        await seed_enrollment(test_db, sid, b1)
        await seed_enrollment(test_db, sid, b2)
        await _submit(sid, b1, 1, "approved")
        await _submit(sid, b2, 1, "rejected")  # a later attempt must not hide the approval
        p = (await client.get(f"/api/admin/students/{sid}/profile", headers=admin_headers)).json()
        assert p["weeks"][0]["status"] == "approved"

    async def test_paid_and_certified_is_done_even_without_week4(self, client, admin_headers):
        sid = await seed_student(test_db, email="paid@example.com", status="enrolled")
        bid = await seed_batch(test_db)
        await seed_enrollment(test_db, sid, bid)
        for w in (1, 2, 3):
            await _submit(sid, bid, w, "approved")
        await seed_payment(test_db, sid, bid, status="paid", amount=12900)
        await test_db.execute("UPDATE payments SET razorpay_payment_id = 'pay_REAL123' WHERE student_id = ?", (sid,))
        await seed_certificate(test_db, sid, bid, cert_id="SM-PROF-0001")
        p = (await client.get(f"/api/admin/students/{sid}/profile", headers=admin_headers)).json()
        assert p["next_step"]["key"] == "done"
        assert p["next_step"]["label"] == "Paid and certified (3 of 4 weeks approved)"
        assert p["summary"]["has_paid"] and p["summary"]["has_cert"]
        assert p["summary"]["paid_rupees"] == 129
        assert p["certificates"][0]["cert_id"] == "SM-PROF-0001"
        done = {s["key"] for s in p["stages"] if s["done"]}
        assert {"eligible", "paid", "certificate"} <= done and "week4" not in done

    async def test_eligible_unpaid_next_step_is_payment(self, client, admin_headers):
        sid = await seed_student(test_db, email="elig@example.com", status="enrolled")
        bid = await seed_batch(test_db)
        await seed_enrollment(test_db, sid, bid)
        for w in (1, 2, 3):
            await _submit(sid, bid, w, "approved")
        p = (await client.get(f"/api/admin/students/{sid}/profile", headers=admin_headers)).json()
        assert p["next_step"]["key"] == "paid"

    async def test_email_health_requests_and_other_tracks(self, client, admin_headers):
        sid = await seed_student(test_db, email="Mixed@Example.com", domain="web-dev", status="enrolled")
        await seed_student(test_db, email="mixed@example.com", domain="python")
        bid = await seed_batch(test_db)
        await seed_enrollment(test_db, sid, bid)
        await test_db.insert(
            """INSERT INTO email_logs (recipient_email, email_type, subject, student_id, status, bounced_at, bounce_type)
               VALUES ('Mixed@Example.com', 'offer_letter', 'Offer', ?, 'sent', '2026-11-20 10:00:00', 'hard')""",
            (sid,))
        await test_db.insert(
            "INSERT INTO urgent_requests (student_id, batch_id, request_type, status) VALUES (?, ?, 'all', 'pending')",
            (sid, bid))
        p = (await client.get(f"/api/admin/students/{sid}/profile", headers=admin_headers)).json()
        assert p["emails"]["total"] == 1 and p["emails"]["hard_bounced"] == 1
        assert p["emails"]["recent"][0]["email_type"] == "offer_letter"
        texts = " ".join(f["text"] for f in p["flags"])
        assert "hard-bounced" in texts and "1 open urgent request" in texts
        assert [o["domain"] for o in p["other_applications"]] == ["python"]
        assert any(e["type"] == "email" for e in p["timeline"])


@pytest.mark.admin
class TestProfileEmailMatching:
    async def test_unlinked_lifecycle_emails_are_counted_by_address(self, client, admin_headers):
        """Application/offer emails are logged without a student_id. They must still show up,
        but an email linked to the same person's OTHER track must not."""
        sid = await seed_student(test_db, email="Mail@Example.com", domain="web-dev")
        other = await seed_student(test_db, email="mail@example.com", domain="python")
        for t, linked in (("application_confirmation", None), ("offer_letter", None),
                          ("otp_login", sid), ("task_approved", other)):
            await test_db.insert(
                "INSERT INTO email_logs (recipient_email, email_type, subject, student_id, status) "
                "VALUES ('mail@example.com', ?, 'x', ?, 'sent')", (t, linked))
        p = (await client.get(f"/api/admin/students/{sid}/profile", headers=admin_headers)).json()
        assert p["emails"]["total"] == 3
        assert {e["email_type"] for e in p["emails"]["recent"]} == {"application_confirmation", "offer_letter", "otp_login"}


@pytest.mark.admin
class TestEmailDirectoryCounts:
    async def test_directory_counts_unlinked_emails_by_address(self, client, admin_headers):
        sid = await seed_student(test_db, email="dir@example.com")
        await test_db.insert(
            "INSERT INTO email_logs (recipient_email, email_type, subject, student_id, status, sent_at) "
            "VALUES ('DIR@example.com', 'application_confirmation', 'x', NULL, 'sent', '2026-11-01 10:00:00')")
        await test_db.insert(
            "INSERT INTO email_logs (recipient_email, email_type, subject, student_id, status, sent_at) "
            "VALUES ('dir@example.com', 'otp_login', 'x', ?, 'failed', '2026-11-02 10:00:00')", (sid,))
        row = (await client.get("/api/admin/email/directory", headers=admin_headers)).json()["students"][0]
        assert row["emails_sent"] == 2 and row["emails_failed"] == 1
        assert row["last_email_type"] == "otp_login"


@pytest.mark.admin
class TestListProgressFields:
    async def test_weeks_approved_and_pending_on_list(self, client, admin_headers):
        sid = await seed_student(test_db, email="dots@example.com", status="enrolled")
        bid = await seed_batch(test_db)
        await seed_enrollment(test_db, sid, bid)
        await _submit(sid, bid, 1, "approved")
        await _submit(sid, bid, 2, "approved")
        await _submit(sid, bid, 3, "pending")
        s = (await client.get("/api/admin/students", headers=admin_headers)).json()["students"][0]
        assert sorted(s["weeks_approved"].split(",")) == ["1", "2"]
        assert s["weeks_pending"] == "3"


@pytest.mark.admin
class TestStatsTodayIsIST:
    async def test_apps_today_counts_the_ist_day(self, client, admin_headers):
        """created_at is UTC. 'Today' on the dashboard must be the IST calendar day."""
        ist_now = datetime.utcnow() + timedelta(hours=5, minutes=30)
        ist_midnight_utc = datetime(ist_now.year, ist_now.month, ist_now.day) - timedelta(hours=5, minutes=30)
        fmt = "%Y-%m-%d %H:%M:%S"
        inside = (ist_midnight_utc + timedelta(minutes=1)).strftime(fmt)    # 00:01 IST today
        outside = (ist_midnight_utc - timedelta(minutes=1)).strftime(fmt)   # 23:59 IST yesterday
        a = await seed_student(test_db, email="in@example.com")
        b = await seed_student(test_db, email="out@example.com")
        c = await seed_student(test_db, email="test@example.com")
        await test_db.execute("UPDATE students SET created_at = ? WHERE id IN (?, ?)", (inside, a, c))
        await test_db.execute("UPDATE students SET created_at = ? WHERE id = ?", (outside, b))
        await test_db.execute("UPDATE students SET is_test = 1 WHERE id = ?", (c,))
        data = (await client.get("/api/admin/stats", headers=admin_headers)).json()
        assert data["apps_today"] == 1
