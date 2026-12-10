"""
Admin Tests — Bulk student actions (shortlist / enroll / drop many at once).
Each student goes through the same path as the single-student action.
"""
import pytest
import routes.admin as admin_routes
from tests.conftest import test_db, seed_student

URL = "/api/admin/students/bulk-status"


async def _status(sid: int) -> str:
    row = await test_db.fetch_one("SELECT status FROM students WHERE id = ?", (sid,))
    return row["status"]


@pytest.mark.admin
class TestBulkStudentStatus:
    async def test_bulk_shortlist_by_ids_sends_one_email_each(self, client, admin_headers):
        ids = [await seed_student(test_db, email=f"s{i}@example.com") for i in range(3)]
        r = await client.post(URL, json={"status": "shortlisted", "student_ids": ids}, headers=admin_headers)
        assert r.status_code == 200
        data = r.json()
        assert data["updated"] == 3
        assert sorted(data["updated_ids"]) == sorted(ids)
        for sid in ids:
            assert await _status(sid) == "shortlisted"
        assert admin_routes.email_service.send_shortlist_notification.call_count == 3

    async def test_bulk_enroll_creates_enrollments_and_offer_letters(self, client, admin_headers):
        a = await seed_student(test_db, email="a@example.com", status="applied")
        b = await seed_student(test_db, email="b@example.com", status="shortlisted")
        r = await client.post(URL, json={"status": "enrolled", "student_ids": [a, b]}, headers=admin_headers)
        assert r.json()["updated"] == 2
        for sid in (a, b):
            assert await _status(sid) == "enrolled"
            enr = await test_db.fetch_one("SELECT status FROM enrollments WHERE student_id = ?", (sid,))
            assert enr["status"] == "enrolled"
        assert admin_routes.email_service.send_offer_letter.call_count == 2

    async def test_ineligible_students_are_skipped_not_reprocessed(self, client, admin_headers):
        applied = await seed_student(test_db, email="ap@example.com", status="applied")
        already = await seed_student(test_db, email="sh@example.com", status="shortlisted")
        r = await client.post(
            URL, json={"status": "shortlisted", "student_ids": [applied, already, 99999]}, headers=admin_headers
        )
        data = r.json()
        assert data["updated_ids"] == [applied]
        reasons = {s["student_id"]: s["reason"] for s in data["skipped"]}
        assert reasons == {already: "already shortlisted", 99999: "not found"}
        # Only the newly-shortlisted student is emailed
        assert admin_routes.email_service.send_shortlist_notification.call_count == 1

    async def test_bulk_emails_go_through_the_durable_outbox(self, client, admin_headers):
        """Offer letters are stored (queue mode) before the response, not left in memory."""
        from services import email_service as es
        modes = []

        async def capture(**_):
            modes.append(es._queue_only.get())
            return True

        admin_routes.email_service.send_offer_letter.side_effect = capture
        ids = [await seed_student(test_db, email=f"q{i}@example.com") for i in range(3)]
        r = await client.post(URL, json={"status": "enrolled", "student_ids": ids}, headers=admin_headers)
        assert r.json()["updated"] == 3
        assert modes == [True, True, True]

    async def test_bulk_by_filter_only_touches_matching_students(self, client, admin_headers):
        match = [await seed_student(test_db, email=f"web{i}@example.com", domain="web-dev") for i in range(2)]
        other = await seed_student(test_db, email="ds@example.com", domain="data-science")
        r = await client.post(
            URL, json={"status": "shortlisted", "filter": {"status": "applied", "q": "web"}}, headers=admin_headers
        )
        data = r.json()
        assert sorted(data["updated_ids"]) == sorted(match)
        assert data["remaining"] == 0
        assert await _status(other) == "applied"

    async def test_bulk_by_filter_is_capped_and_reports_remaining(self, client, admin_headers, monkeypatch):
        monkeypatch.setattr(admin_routes, "BULK_STUDENTS_MAX", 2)
        ids = [await seed_student(test_db, email=f"c{i}@example.com") for i in range(5)]
        r = await client.post(URL, json={"status": "shortlisted", "filter": {"status": "applied"}}, headers=admin_headers)
        data = r.json()
        assert data["updated"] == 2
        assert data["remaining"] == 3
        # Oldest applicants first
        assert data["updated_ids"] == ids[:2]
        r2 = await client.post(URL, json={"status": "shortlisted", "filter": {"status": "applied"}}, headers=admin_headers)
        assert r2.json()["updated_ids"] == ids[2:4]

    async def test_bulk_drop_deactivates_enrollment(self, client, admin_headers):
        sid = await seed_student(test_db, email="d@example.com")
        await client.post(URL, json={"status": "enrolled", "student_ids": [sid]}, headers=admin_headers)
        r = await client.post(URL, json={"status": "dropped", "student_ids": [sid]}, headers=admin_headers)
        assert r.json()["updated"] == 1
        enr = await test_db.fetch_one("SELECT status FROM enrollments WHERE student_id = ?", (sid,))
        assert enr["status"] == "dropped"

    @pytest.mark.parametrize("body", [
        {"status": "completed", "student_ids": [1]},          # not a bulk action
        {"status": "shortlisted"},                            # no target
        {"status": "shortlisted", "student_ids": [1], "filter": {"status": "applied"}},  # both
    ])
    async def test_bad_requests_rejected(self, client, admin_headers, body):
        r = await client.post(URL, json=body, headers=admin_headers)
        assert r.status_code == 400

    async def test_too_many_ids_rejected(self, client, admin_headers, monkeypatch):
        monkeypatch.setattr(admin_routes, "BULK_STUDENTS_MAX", 2)
        r = await client.post(URL, json={"status": "shortlisted", "student_ids": [1, 2, 3]}, headers=admin_headers)
        assert r.status_code == 400

    async def test_requires_admin(self, client):
        r = await client.post(URL, json={"status": "shortlisted", "student_ids": [1]})
        assert r.status_code in (401, 403)


@pytest.mark.admin
class TestStudentStatusCounts:
    COUNTS = "/api/admin/students/status-counts"

    async def test_counts_and_eligible_actions_follow_the_filters(self, client, admin_headers):
        await seed_student(test_db, email="a1@example.com", status="applied")
        await seed_student(test_db, email="a2@example.com", status="applied")
        await seed_student(test_db, email="s1@example.com", status="shortlisted")
        await seed_student(test_db, email="e1@example.com", status="enrolled")
        await seed_student(test_db, email="x1@example.com", status="applied", domain="data-science")

        r = await client.get(f"{self.COUNTS}?q=web", headers=admin_headers)
        assert r.status_code == 200
        data = r.json()
        assert data["total"] == 4
        assert data["by_status"] == {"applied": 2, "shortlisted": 1, "enrolled": 1}
        # Shortlist only applies to applied; enroll to applied+shortlisted; drop to everyone active
        assert data["eligible"] == {"shortlisted": 2, "enrolled": 3, "dropped": 4}

        only_shortlisted = (await client.get(f"{self.COUNTS}?status=shortlisted", headers=admin_headers)).json()
        assert only_shortlisted["eligible"]["shortlisted"] == 0
        assert only_shortlisted["eligible"]["enrolled"] == 1

    async def test_requires_admin(self, client):
        r = await client.get(self.COUNTS)
        assert r.status_code in (401, 403)


async def _wait_for_job(client, admin_headers, job_id):
    import asyncio
    for _ in range(500):
        r = await client.get(f"/api/admin/bulk-jobs/{job_id}", headers=admin_headers)
        assert r.status_code == 200
        if r.json()["status"] == "done":
            return r.json()
        await asyncio.sleep(0.01)
    raise AssertionError("bulk job never finished")


JOB_URL = "/api/admin/students/bulk-jobs"


@pytest.mark.admin
class TestBulkStudentJob:
    """The panel's bulk shortlist/enroll/drop: a server-side job, so closing the tab can't stop it."""

    async def test_shortlist_job_by_ids_goes_past_one_round(self, client, admin_headers):
        n = admin_routes.BULK_STUDENTS_MAX + 5  # needs two rounds on the server
        ids = [await seed_student(test_db, email=f"job{i}@example.com") for i in range(n)]
        r = await client.post(JOB_URL, json={"status": "shortlisted", "student_ids": ids + [ids[0]]},
                              headers=admin_headers)
        assert r.status_code == 200
        assert r.json()["total"] == n  # the duplicate is dropped
        job = await _wait_for_job(client, admin_headers, r.json()["id"])
        assert (job["done"], job["changed"], job["already"], job["errors"]) == (n, n, 0, [])
        assert {await _status(sid) for sid in ids} == {"shortlisted"}
        assert admin_routes.email_service.send_shortlist_notification.call_count == n

    async def test_enroll_job_by_filter_counts_and_enrolls_everyone_eligible(self, client, admin_headers):
        applied = [await seed_student(test_db, email=f"fa{i}@example.com", status="applied") for i in range(3)]
        short = await seed_student(test_db, email="fs@example.com", status="shortlisted")
        r = await client.post(JOB_URL, json={"status": "enrolled", "filter": {"paid": False}}, headers=admin_headers)
        assert r.json()["total"] == 4
        job = await _wait_for_job(client, admin_headers, r.json()["id"])
        assert (job["done"], job["changed"], job["errors"]) == (4, 4, [])
        for sid in applied + [short]:
            assert await _status(sid) == "enrolled"
        assert admin_routes.email_service.send_offer_letter.call_count == 4

    async def test_job_counts_students_no_longer_eligible(self, client, admin_headers):
        a = await seed_student(test_db, email="ja@example.com", status="applied")
        b = await seed_student(test_db, email="jb@example.com", status="enrolled")
        r = await client.post(JOB_URL, json={"status": "shortlisted", "student_ids": [a, b]}, headers=admin_headers)
        job = await _wait_for_job(client, admin_headers, r.json()["id"])
        assert (job["done"], job["changed"], job["already"]) == (2, 1, 1)
        assert admin_routes.email_service.send_shortlist_notification.call_count == 1

    async def test_job_validates_like_bulk_status(self, client, admin_headers):
        r = await client.post(JOB_URL, json={"status": "completed", "student_ids": [1]}, headers=admin_headers)
        assert r.status_code == 400
        r = await client.post(JOB_URL, json={"status": "enrolled"}, headers=admin_headers)
        assert r.status_code == 400
        r = await client.post(JOB_URL, json={"status": "enrolled", "student_ids": [1]})
        assert r.status_code in (401, 403)
