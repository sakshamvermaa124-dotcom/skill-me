"""
Repeat internships — one person (one email, one login) doing internship after internship.

- The session names only one application, but the person can act on ALL of theirs:
  view, pay for, and record failed checkouts on any internship, never on someone else's.
- GET /api/students/dashboard returns every internship plus one full view, in one request,
  and nothing from one internship shows up in another's view.
- A new application inherits the person's stored name; switched tracks count as applied.
- Emails: the second certificate email is not swallowed as a "duplicate" of the first,
  credential reminders are per internship, and dashboard links open the right internship.
- applications_for_email is one query however many internships there are (no N+1).
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.conftest import (
    auth_headers, seed_batch, seed_certificate, seed_enrollment, seed_payment, seed_student, test_db,
)
from services import credential_reminder_service as crs
from services.email_service import dashboard_link, email_service as real_email_service
from services.enrollment_service import enrollment_service

EMAIL = "repeat@example.com"


async def _approve_weeks(sid, bid, weeks):
    for w in range(1, weeks + 1):
        await test_db.execute(
            """INSERT INTO submissions (student_id, batch_id, week, linkedin_url, status, submitted_at, reviewed_at)
               VALUES (?, ?, ?, ?, 'approved', datetime('now', '-6 days'), datetime('now', '-5 days'))""",
            (sid, bid, w, f"https://linkedin.com/posts/{sid}-{w}"))
        await test_db.execute(
            "INSERT INTO progress (student_id, batch_id, week, issues_completed, score) VALUES (?, ?, ?, 1, 100)",
            (sid, bid, w))


async def _internship(domain, n, weeks=0, paid=False, cert=None, email=EMAIL, enrolled=True):
    sid = await seed_student(test_db, email=email, domain=domain, first_name="Riya", last_name="Sen",
                             github_username=f"{domain}{n}", status="enrolled" if enrolled else "applied")
    bid = None
    if enrolled:
        bid = await seed_batch(test_db, domain=domain, batch_number=100 + n)
        await test_db.execute("UPDATE batches SET start_date = date('now', '-40 days') WHERE id = ?", (bid,))
        await seed_enrollment(test_db, sid, bid)
        await _approve_weeks(sid, bid, weeks)
        if paid:
            await seed_payment(test_db, sid, bid)
        if cert:
            await seed_certificate(test_db, sid, bid, cert_id=cert)
    return sid, bid


async def _two_internships():
    """Internship 1 (python): all 4 weeks done, paid, certificate issued.
    Internship 2 (ml): enrolled, 1 week done. The login token names internship 2 (the newest)."""
    first = await _internship("python", 1, weeks=4, paid=True, cert="SM-AAAA-BBBB-CCCC")
    second = await _internship("ml", 2, weeks=1)
    return first, second


def _razorpay():
    client = MagicMock()
    resp = MagicMock(status_code=200)
    resp.json.return_value = {"id": "order_repeat_1", "amount": 9900, "currency": "INR", "status": "created"}
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.post = AsyncMock(return_value=resp)
    return client


@pytest.mark.students
class TestPayingForAnyOfYourInternships:
    async def test_can_pay_for_first_internship_while_logged_in_as_second(self, client):
        # Internship 1 is finished but unpaid; the token names internship 2.
        (s1, b1) = await _internship("python", 1, weeks=4)
        (s2, _) = await _internship("ml", 2, weeks=1)
        with patch("routes.payments.httpx.AsyncClient", return_value=_razorpay()):
            r = await client.post("/api/payments/create-order", headers=auth_headers(s2, EMAIL),
                                  json={"student_id": s1, "batch_id": b1})
        assert r.status_code == 200, r.text
        row = await test_db.fetch_one("SELECT student_id, batch_id FROM payments WHERE razorpay_order_id = 'order_repeat_1'")
        assert (row["student_id"], row["batch_id"]) == (s1, b1)  # charged to internship 1, not 2

    async def test_cannot_pay_for_someone_elses_internship(self, client):
        (s1, _) = await _internship("python", 1, weeks=4)
        (other, ob) = await _internship("python", 9, weeks=4, email="other@example.com")
        with patch("routes.payments.httpx.AsyncClient", return_value=_razorpay()):
            r = await client.post("/api/payments/create-order", headers=auth_headers(s1, EMAIL),
                                  json={"student_id": other, "batch_id": ob})
        assert r.status_code == 403

    async def test_failed_checkout_recorded_on_first_internship(self, client):
        (s1, b1) = await _internship("python", 1, weeks=4)
        (s2, _) = await _internship("ml", 2)
        await seed_payment(test_db, s1, b1, status="created")
        r = await client.post("/api/payments/failed", headers=auth_headers(s2, EMAIL), json={
            "razorpay_order_id": f"order_test_{s1}_{b1}", "code": "BAD_REQUEST_ERROR", "reason": "card declined"})
        assert r.status_code == 200
        assert r.json()["status"] == "recorded"


@pytest.mark.students
class TestDashboardEndpoint:
    async def test_lists_every_internship_and_opens_the_one_in_progress(self, client):
        (s1, _), (s2, _) = await _two_internships()
        data = (await client.get("/api/students/dashboard", headers=auth_headers(s1, EMAIL))).json()
        assert data["default_student_id"] == s2
        assert data["student"]["id"] == s2
        by_id = {a["student_id"]: a for a in data["applications"]}
        assert by_id[s1]["stage"] == "completed" and by_id[s1]["credentials"] == "issued"
        assert by_id[s2]["stage"] == "in_progress" and by_id[s2]["credentials"] == "locked"
        assert by_id[s1]["weeks_done"] == 4 and by_id[s2]["weeks_done"] == 1

    async def test_each_internship_shows_only_its_own_work_and_payment(self, client):
        (s1, b1), (s2, b2) = await _two_internships()
        h = auth_headers(s2, EMAIL)
        one = (await client.get(f"/api/students/dashboard?student_id={s1}", headers=h)).json()
        two = (await client.get(f"/api/students/dashboard?student_id={s2}", headers=h)).json()
        assert one["summary"]["payment_status"] == "paid"
        assert two["summary"]["payment_status"] == "unpaid"  # internship 1's payment never unlocks 2
        assert one["summary"]["completed_tasks"] == 4 and two["summary"]["completed_tasks"] == 1
        assert {s["linkedin_url"] for s in two["submissions"]} == {f"https://linkedin.com/posts/{s2}-1"}
        assert {p["batch_id"] for p in one["progress"]} == {b1}
        assert {p["batch_id"] for p in two["progress"]} == {b2}
        # The switcher list never carries certificate IDs or links, only whether they're issued
        assert "SM-AAAA-BBBB-CCCC" not in str(two["applications"])

    async def test_someone_elses_internship_is_refused(self, client):
        (s1, _), _ = await _two_internships()
        (stranger, _) = await _internship("python", 7, email="stranger@example.com")
        r = await client.get(f"/api/students/dashboard?student_id={stranger}", headers=auth_headers(s1, EMAIL))
        assert r.status_code == 403

    async def test_under_review_internship_is_not_the_default(self, client):
        (s1, _) = await _internship("python", 1, weeks=4, paid=True)
        (s3, _) = await _internship("devops", 3, enrolled=False)  # newer, but only applied
        data = (await client.get("/api/students/dashboard", headers=auth_headers(s3, EMAIL))).json()
        assert data["default_student_id"] == s1
        stages = {a["student_id"]: a["stage"] for a in data["applications"]}
        assert stages[s3] == "under_review"

    async def test_needs_login(self, client):
        assert (await client.get("/api/students/dashboard")).status_code == 401

    async def test_old_progress_endpoint_still_reports_payment_status(self, client):
        (s1, _), (s2, _) = await _two_internships()
        data = (await client.get(f"/api/students/progress/id/{s1}", headers=auth_headers(s2, EMAIL))).json()
        assert data["summary"]["payment_status"] == "paid"


@pytest.mark.students
class TestApplyingAgain:
    APP = {"first_name": "Different", "last_name": "Name", "email": EMAIL, "phone": "+91 98765 43210",
           "college": "Test College", "year_of_study": "3rd Year", "domain": "genai",
           "motivation": "I finished Python and want to build with LLMs next.", "referral_source": "LinkedIn"}

    async def test_new_application_keeps_the_persons_name(self, client):
        await _two_internships()
        r = (await client.post("/api/students/apply", json=self.APP)).json()
        assert r["status"] == "applied"
        assert r["name_kept"] is True
        assert "Riya" not in str(r)  # public endpoint: never echoes the stored name
        assert r["internship_count"] == 3
        row = await test_db.fetch_one("SELECT first_name, last_name FROM students WHERE id = ?", (r["student_id"],))
        assert (row["first_name"], row["last_name"]) == ("Riya", "Sen")

    async def test_first_application_uses_the_typed_name(self, client):
        r = (await client.post("/api/students/apply", json={**self.APP, "email": "new@example.com"})).json()
        assert r["name_kept"] is False and r["internship_count"] == 1
        row = await test_db.fetch_one("SELECT first_name FROM students WHERE id = ?", (r["student_id"],))
        assert row["first_name"] == "Different"

    async def test_switched_track_counts_as_already_applied(self, client):
        # Applied for Cloud, switched to DevOps by an approved request: DevOps is taken.
        sid = await seed_student(test_db, email=EMAIL, domain="cloud", status="enrolled")
        bid = await seed_batch(test_db, domain="devops", batch_number=55)
        await seed_enrollment(test_db, sid, bid)
        r = (await client.post("/api/students/apply", json={**self.APP, "domain": "devops"})).json()
        assert r["status"] == "already_applied"
        assert r["student_id"] == sid

    async def test_apply_profile_prefills_own_details_and_tracks(self, client):
        (s1, _), (s2, _) = await _two_internships()
        await test_db.execute("UPDATE students SET college = 'IIT Test', phone = '+91 90000 00000' WHERE id = ?", (s2,))
        data = (await client.get("/api/students/apply-profile", headers=auth_headers(s1, EMAIL))).json()
        assert data["email"] == EMAIL and data["first_name"] == "Riya"
        assert data["college"] == "IIT Test"  # from the newest application
        assert data["tracks"] == ["ml", "python"]

    async def test_apply_profile_needs_login(self, client):
        assert (await client.get("/api/students/apply-profile")).status_code == 401


@pytest.mark.students
class TestEmailsAcrossInternships:
    async def test_second_certificate_email_is_not_skipped_as_duplicate(self, client):
        (s1, b1), (s2, b2) = await _two_internships()
        await test_db.execute(
            """INSERT INTO email_logs (recipient_email, email_type, subject, status, student_id, batch_id)
               VALUES (?, 'certificate_ready', 'first', 'sent', ?, ?)""", (EMAIL, s1, b1))
        with patch("services.email_service._send_detailed", AsyncMock(return_value=(True, "acct", None))) as send:
            await real_email_service.send_certificate_ready("Riya", "Sen", EMAIL, "ml", "SM-DDDD-EEEE-FFFF",
                                                            student_id=s2, batch_id=b2)
            assert send.await_count == 1  # internship 2's email goes out
            await real_email_service.send_certificate_ready("Riya", "Sen", EMAIL, "python", "SM-AAAA-BBBB-CCCC",
                                                            student_id=s1, batch_id=b1)
            assert send.await_count == 1  # internship 1's was already sent: still deduplicated

    async def test_credential_reminder_for_second_internship_after_first_was_paid(self, client):
        (s1, b1) = await _internship("python", 1, weeks=4, paid=True, cert="SM-AAAA-BBBB-CCCC")
        (s2, b2) = await _internship("ml", 2, weeks=3)
        # Old reminders about internship 1 don't count against internship 2
        for _ in range(3):
            await test_db.execute(
                """INSERT INTO email_logs (recipient_email, email_type, subject, status, sent_at, student_id, batch_id)
                   VALUES (?, 'credentials_waiting', 's', 'sent', datetime('now', '-30 days'), ?, ?)""", (EMAIL, s1, b1))
        due = await crs.get_candidates()
        assert [(c["student_id"], c["batch_id"], c["step"], c["domain"]) for c in due] == [(s2, b2, 1, "ml")]

    async def test_dashboard_links_name_the_internship(self, client):
        assert dashboard_link(42, src="cred_email", anchor="checkout") == \
            "http://localhost/dashboard.html?sid=42&from=cred_email#checkout"
        assert dashboard_link() == "http://localhost/dashboard.html"

    async def test_offer_letter_button_opens_that_internship(self, client):
        sent = {}

        async def fake_send(to_email, to_name, subject, html, email_type="other", student_id=None, batch_id=None):
            sent.update(html=html, student_id=student_id)
            return True

        with patch("services.email_service._send_and_log", fake_send):
            await real_email_service.send_offer_letter("Riya", "Sen", EMAIL, "ml", student_id=77)
        assert "dashboard.html?sid=77" in sent["html"]
        assert sent["student_id"] == 77


@pytest.mark.students
class TestQueryCost:
    async def test_applications_is_one_query_however_many_internships(self, client):
        for n, d in enumerate(("python", "ml", "genai", "devops", "sql")):
            await _internship(d, n, weeks=n % 4)
        calls = {"n": 0}
        real = test_db.fetch_all

        async def counting(q, params=()):
            calls["n"] += 1
            return await real(q, params)

        with patch.object(test_db, "fetch_all", counting):
            apps = await enrollment_service.applications_for_email(EMAIL)
        assert len(apps) == 5
        assert calls["n"] == 1

    async def test_applications_match_get_current_enrollment(self, client):
        """The one-query loader must pick the same enrollment as the per-student lookup,
        including for a legacy student with a dropped and a live enrollment."""
        (s1, b1), (s2, b2) = await _two_internships()
        old = await seed_batch(test_db, domain="ml", batch_number=999)
        await test_db.execute("INSERT INTO enrollments (student_id, batch_id, status) VALUES (?, ?, 'dropped')", (s2, old))
        for app in await enrollment_service.applications_for_email(EMAIL):
            current = await enrollment_service.get_current_enrollment(app["id"])
            assert app["e_batch_id"] == current["batch_id"]
            assert app["e_status"] == current["status"]
