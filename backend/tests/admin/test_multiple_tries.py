"""
Admin Tests — "Not accept" for an application, and "Multiple tries": one person applying again
under a different email (same phone, LinkedIn or full name).
"""
import pytest
import routes.admin as admin_routes
from services import multiple_tries_service as mt
from services.enrollment_service import application_stage
from tests.conftest import test_db, seed_student, seed_batch, seed_enrollment

STATUS_URL = "/api/admin/students/{}/status"
MT_URL = "/api/admin/multiple-tries"
# The matching tests look at every matched group, submissions or not.
MT_ANY = f"{MT_URL}?min_submissions=0"


async def _applicant(email, first="Asha", last="Rao", phone=None, linkedin=None, college=None,
                     domain="web-dev", status="applied", is_test=0) -> int:
    return await test_db.insert(
        """INSERT INTO students (first_name, last_name, email, phone, linkedin_url, college, domain, status, is_test)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (first, last, email, phone, linkedin, college, domain, status, is_test),
    )


async def _status(sid: int) -> str:
    return (await test_db.fetch_one("SELECT status FROM students WHERE id = ?", (sid,)))["status"]


class _ReadSpy:
    """Records every students-table read the matching index makes, with how many rows came back."""

    def __init__(self, monkeypatch):
        self.calls: list[tuple[str, int]] = []
        real = test_db.fetch_all

        async def spy(query, params=()):
            rows = await real(query, params)
            if "linkedin_url, college" in query:  # the index's own SELECT (multiple_tries_service._COLS)
                self.calls.append((" ".join(query.split()), len(rows)))
            return rows

        monkeypatch.setattr(test_db, "fetch_all", spy)


# ── Not accept ────────────────────────────────────────────────────────────────

@pytest.mark.admin
class TestNotAccept:
    async def test_applied_student_is_not_accepted_and_emailed_once(self, client, admin_headers):
        sid = await _applicant("na@example.com")
        r = await client.patch(STATUS_URL.format(sid), json={"status": "rejected"}, headers=admin_headers)
        assert r.status_code == 200, r.text
        assert await _status(sid) == "rejected"
        send = admin_routes.email_service.send_application_rejected
        assert send.call_count == 1
        assert send.call_args.kwargs["email"] == "na@example.com"
        assert send.call_args.kwargs["student_id"] == sid
        # Saying it twice doesn't email twice
        await client.patch(STATUS_URL.format(sid), json={"status": "rejected"}, headers=admin_headers)
        assert send.call_count == 1

    async def test_shortlisted_student_can_be_not_accepted(self, client, admin_headers):
        sid = await _applicant("sl@example.com", status="shortlisted")
        r = await client.patch(STATUS_URL.format(sid), json={"status": "rejected"}, headers=admin_headers)
        assert r.status_code == 200
        assert await _status(sid) == "rejected"

    async def test_enrolled_student_cannot_be_not_accepted(self, client, admin_headers):
        sid = await _applicant("en@example.com", status="enrolled")
        await seed_enrollment(test_db, sid, await seed_batch(test_db))
        r = await client.patch(STATUS_URL.format(sid), json={"status": "rejected"}, headers=admin_headers)
        assert r.status_code == 409
        assert await _status(sid) == "enrolled"
        assert admin_routes.email_service.send_application_rejected.call_count == 0

    async def test_not_accepted_student_can_still_be_enrolled(self, client, admin_headers):
        sid = await _applicant("change-mind@example.com", status="rejected")
        r = await client.post(f"/api/admin/students/{sid}/enroll", headers=admin_headers)
        assert r.status_code == 200, r.text
        assert await _status(sid) == "enrolled"

    async def test_not_accepted_shows_as_closed_to_the_student(self):
        assert application_stage({"status": "rejected", "e_status": None}) == "closed"
        assert application_stage({"status": "applied", "e_status": None}) == "under_review"

    async def test_status_filter_lists_not_accepted(self, client, admin_headers):
        sid = await _applicant("filter@example.com", status="rejected")
        await _applicant("other@example.com")
        r = await client.get("/api/admin/students?status=rejected", headers=admin_headers)
        assert [s["id"] for s in r.json()["students"]] == [sid]


# ── Matching rules (pure) ─────────────────────────────────────────────────────

class TestMatchingKeys:
    def test_phone_formats_are_one_number_and_placeholders_are_ignored(self):
        assert mt.phone_key("+91 98450 12345") == mt.phone_key("098450-12345") == "9845012345"
        assert mt.phone_key("9876543210") is None
        assert mt.phone_key("9999999999") is None
        assert mt.phone_key("12345") is None
        assert mt.phone_key(None) is None

    def test_linkedin_variants_are_one_profile(self):
        a = mt.linkedin_key("https://www.linkedin.com/in/Asha-Rao/")
        b = mt.linkedin_key("linkedin.com/in/asha-rao?utm_source=share")
        assert a == b == "asha-rao"
        assert mt.linkedin_key("NA") is None
        assert mt.linkedin_key("https://www.linkedin.com/company/skill-me-intern/") is None

    def test_name_ignores_case_spacing_and_single_names(self):
        assert mt.name_key("  ASHA ", "rao.") == mt.name_key("Asha", "Rao") == "asha rao"
        assert mt.name_key("Asha", "") is None


def _k(email, phone=None, linkedin=None, name=None, college=None):
    return mt.Keys(email, phone, linkedin, name, college)


class TestBuildGroups:
    def test_same_phone_different_email_is_one_group(self):
        groups = mt.build_groups({1: _k("a@x.com", phone="9845012345"), 2: _k("b@x.com", phone="9845012345"),
                                  3: _k("c@x.com", phone="9000011111")})
        assert [g["ids"] for g in groups] == [[1, 2]]
        assert groups[0]["reasons"] == ["phone"]
        assert groups[0]["matched"] == {1: ["phone"], 2: ["phone"]}

    def test_same_email_on_two_tracks_is_not_a_multiple_try(self):
        assert mt.build_groups({1: _k("a@x.com", phone="9845012345"), 2: _k("a@x.com", phone="9845012345")}) == []

    def test_same_college_alone_is_not_a_match(self):
        assert mt.build_groups({1: _k("a@x.com", college="iit delhi"), 2: _k("b@x.com", college="iit delhi")}) == []

    def test_name_and_college_together_are_reported_as_one_stronger_reason(self):
        groups = mt.build_groups({1: _k("a@x.com", name="asha rao", college="iit delhi"),
                                  2: _k("b@x.com", name="asha rao", college="iit delhi")})
        assert groups[0]["reasons"] == ["name_college"]

    def test_second_track_of_a_matched_email_joins_the_group(self):
        groups = mt.build_groups({1: _k("a@x.com", phone="9845012345"), 2: _k("a@x.com"),
                                  3: _k("b@x.com", phone="9845012345")})
        assert groups[0]["ids"] == [1, 2, 3]
        assert groups[0]["matched"][2] == []  # joined through its email, matched nothing itself

    def test_value_shared_by_many_emails_is_a_placeholder_not_a_person(self):
        rows = {i: _k(f"p{i}@x.com", phone="9845012345") for i in range(1, mt.MAX_EMAILS_PER_VALUE + 2)}
        assert mt.build_groups(rows) == []

    def test_newest_attempt_first(self):
        groups = mt.build_groups({1: _k("a@x.com", phone="9845012345"), 2: _k("b@x.com", phone="9845012345"),
                                  3: _k("c@x.com", linkedin="zed"), 4: _k("d@x.com", linkedin="zed")})
        assert [g["ids"] for g in groups] == [[3, 4], [1, 2]]


# ── Endpoints and database reads ─────────────────────────────────────────────

@pytest.mark.admin
class TestMultipleTriesEndpoint:
    async def test_lists_both_accounts_with_what_matched(self, client, admin_headers):
        a = await _applicant("first@example.com", phone="+91 98450 12345", linkedin="linkedin.com/in/asha-rao")
        b = await _applicant("second@example.com", first="Asha", last="R", phone="9845012345")
        await _applicant("unrelated@example.com", first="Ravi", last="Kumar", phone="9000011111")
        r = await client.get(MT_ANY, headers=admin_headers)
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["total"] == 1 and data["people"] == 2
        g = data["groups"][0]
        assert g["reasons"] == ["phone"]
        assert [m["id"] for m in g["members"]] == [a, b]
        assert all(m["matched_on"] == ["phone"] for m in g["members"])
        assert {m["status"] for m in g["members"]} == {"applied"}  # live card fields come along

    async def test_test_accounts_are_left_out(self, client, admin_headers):
        await _applicant("real@example.com", phone="9845012345")
        await _applicant("qa@example.com", phone="9845012345", is_test=1)
        assert (await client.get(MT_ANY, headers=admin_headers)).json()["total"] == 0

    async def test_status_is_read_live_after_not_accepting(self, client, admin_headers):
        a = await _applicant("one@example.com", phone="9845012345")
        await _applicant("two@example.com", phone="9845012345")
        await client.get(MT_ANY, headers=admin_headers)
        await client.patch(STATUS_URL.format(a), json={"status": "rejected"}, headers=admin_headers)
        members = (await client.get(MT_ANY, headers=admin_headers)).json()["groups"][0]["members"]
        assert {m["id"]: m["status"] for m in members}[a] == "rejected"

    async def test_normal_lists_tag_the_flagged_people(self, client, admin_headers):
        a = await _applicant("one@example.com", linkedin="https://linkedin.com/in/same-person")
        b = await _applicant("two@example.com", linkedin="https://www.linkedin.com/in/Same-Person/")
        c = await _applicant("three@example.com", first="Ravi", last="Kumar")
        students = (await client.get("/api/admin/students", headers=admin_headers)).json()["students"]
        assert {s["id"]: s["multiple_tries"] for s in students} == {a: True, b: True, c: False}
        assert (await client.get(f"{MT_URL}/summary?min_submissions=0", headers=admin_headers)).json() == {"groups": 1, "people": 2}

    async def test_deleted_student_disappears_from_the_group(self, client, admin_headers):
        await _applicant("one@example.com", phone="9845012345")
        b = await _applicant("two@example.com", phone="9845012345")
        assert (await client.get(MT_ANY, headers=admin_headers)).json()["total"] == 1
        assert (await client.delete(f"/api/admin/students/{b}", headers=admin_headers)).status_code == 200
        assert (await client.get(MT_ANY, headers=admin_headers)).json()["total"] == 0

    async def test_page_views_do_not_rescan_the_students_table(self, client, admin_headers, monkeypatch):
        for i in range(6):
            await _applicant(f"s{i}@example.com", first=f"Name{i}", last="X", phone=f"98450{i:05d}")
        await _applicant("dup@example.com", phone="9845000001")
        spy = _ReadSpy(monkeypatch)

        await client.get(MT_ANY, headers=admin_headers)          # first use: one full scan
        await client.get(MT_ANY, headers=admin_headers)          # within a minute: no index read at all
        await client.get(f"{MT_URL}/summary?min_submissions=0", headers=admin_headers)
        await client.get("/api/admin/students", headers=admin_headers)
        assert len(spy.calls) == 1
        assert "WHERE" not in spy.calls[0][0] and spy.calls[0][1] == 7

        # A new applicant arrives; after the once-a-minute check the index reads only that row.
        new = await _applicant("late@example.com", phone="9845000002")
        mt._index.checked_at -= mt.NEW_ROWS_CHECK_SECONDS + 1
        data = (await client.get(MT_ANY, headers=admin_headers)).json()
        assert len(spy.calls) == 2
        assert "WHERE id > ?" in spy.calls[1][0] and spy.calls[1][1] == 1
        assert any(new in [m["id"] for m in g["members"]] for g in data["groups"])

    async def test_fresh_rescans_to_pick_up_edits(self, client, admin_headers):
        await _applicant("one@example.com", phone="9845012345")
        b = await _applicant("two@example.com", first="Ravi", last="Kumar", phone="9000011111")
        assert (await client.get(MT_ANY, headers=admin_headers)).json()["total"] == 0
        await test_db.execute("UPDATE students SET phone = '9845012345' WHERE id = ?", (b,))
        assert (await client.get(MT_ANY, headers=admin_headers)).json()["total"] == 0  # edit not seen yet
        assert (await client.get(f"{MT_ANY}&fresh=true", headers=admin_headers)).json()["total"] == 1

    async def test_paginates_groups(self, client, admin_headers):
        for i in range(3):
            await _applicant(f"a{i}@example.com", first=f"P{i}", last="X", phone=f"98450{i:05d}")
            await _applicant(f"b{i}@example.com", first=f"Q{i}", last="Y", phone=f"98450{i:05d}")
        data = (await client.get(f"{MT_ANY}&limit=2&page=2", headers=admin_headers)).json()
        assert data["total"] == 3 and data["total_pages"] == 2 and len(data["groups"]) == 1

    async def test_requires_admin(self, client):
        assert (await client.get(MT_URL)).status_code in (401, 403)


@pytest.mark.admin
class TestMultipleTriesSubmissions:
    async def _submit(self, sid, batch, week=1, status="pending"):
        return await test_db.insert(
            "INSERT INTO submissions (student_id, batch_id, week, linkedin_url, status) VALUES (?, ?, ?, ?, ?)",
            (sid, batch, week, f"https://www.linkedin.com/posts/x-{sid}-{week}", status),
        )

    async def test_groups_submissions_by_person_and_skips_everyone_else(self, client, admin_headers):
        a = await _applicant("first@example.com", phone="9845012345", status="enrolled")
        b = await _applicant("second@example.com", phone="9845012345")
        c = await _applicant("solo@example.com", first="Ravi", last="Kumar", phone="9000011111", status="enrolled")
        batch = await seed_batch(test_db)
        await seed_enrollment(test_db, a, batch)
        await seed_enrollment(test_db, c, batch)
        sub_a = await self._submit(a, batch)
        await self._submit(a, batch, week=2, status="approved")
        await self._submit(c, batch)

        data = (await client.get(f"{MT_URL}/submissions?status=pending", headers=admin_headers)).json()
        assert data["count"] == 1
        g = data["groups"][0]
        assert [s["id"] for s in g["submissions"]] == [sub_a]
        # Both accounts are shown, even the one that never submitted
        assert {m["id"] for m in g["members"]} == {a, b}

        everything = (await client.get(f"{MT_URL}/submissions", headers=admin_headers)).json()
        assert everything["count"] == 2

    async def test_review_queue_tags_submissions_from_flagged_people(self, client, admin_headers):
        a = await _applicant("first@example.com", phone="9845012345", status="enrolled")
        await _applicant("second@example.com", phone="9845012345")
        c = await _applicant("solo@example.com", first="Ravi", last="Kumar", status="enrolled")
        batch = await seed_batch(test_db)
        await self._submit(a, batch)
        await self._submit(c, batch)
        subs = (await client.get("/api/admin/submissions?status=pending", headers=admin_headers)).json()["submissions"]
        assert {s["student_id"]: s["multiple_tries"] for s in subs} == {a: True, c: False}


@pytest.mark.admin
class TestOnlyPeopleWhoSubmittedMoreThanOneTask:
    """Both views list only people with 2+ emails AND 2+ task submissions across those accounts."""

    async def _submit(self, sid, batch, week=1, status="pending"):
        return await TestMultipleTriesSubmissions._submit(self, sid, batch, week, status)

    async def _three_groups(self):
        batch = await seed_batch(test_db)
        # Two accounts, one task each: 2 in total, so listed
        a1 = await _applicant("a1@example.com", first="Asha", last="Rao", phone="9845012345")
        a2 = await _applicant("a2@example.com", first="Asha", last="Rao", phone="9845012345")
        await self._submit(a1, batch, week=1, status="approved")
        await self._submit(a2, batch, week=1)
        # One task in total: left out
        b1 = await _applicant("b1@example.com", first="Ravi", last="Kumar", phone="9000011111")
        await _applicant("b2@example.com", first="Ravi", last="Kumar", phone="9000011111")
        await self._submit(b1, batch, week=1)
        # Never submitted: left out
        await _applicant("c1@example.com", first="Meera", last="Iyer", phone="9111122222")
        await _applicant("c2@example.com", first="Meera", last="Iyer", phone="9111122222")
        return a1, a2

    async def test_students_view_lists_only_people_with_two_or_more_tasks(self, client, admin_headers):
        a1, a2 = await self._three_groups()
        data = (await client.get(MT_URL, headers=admin_headers)).json()
        assert data["total"] == 1 and data["people"] == 2
        g = data["groups"][0]
        assert {m["id"] for m in g["members"]} == {a1, a2}
        assert g["tasks"] == {"submitted": 2, "approved": 1, "pending": 1, "rejected": 0}
        by_id = {m["id"]: m for m in g["members"]}
        assert by_id[a1]["tasks"]["approved"] == 1 and by_id[a2]["tasks"]["pending"] == 1
        # Only the fields the card shows
        assert set(by_id[a1]) == {"id", "first_name", "last_name", "email", "domain", "status",
                                  "created_at", "tasks", "matched_on"}
        assert (await client.get(f"{MT_URL}/summary", headers=admin_headers)).json() == {"groups": 1, "people": 2}
        # Opting out of the minimum still shows every matched group
        assert (await client.get(MT_ANY, headers=admin_headers)).json()["total"] == 3

    async def test_submissions_view_lists_only_the_same_people(self, client, admin_headers):
        a1, a2 = await self._three_groups()
        data = (await client.get(f"{MT_URL}/submissions", headers=admin_headers)).json()
        assert data["count"] == 2 and len(data["groups"]) == 1
        assert {s["student_id"] for s in data["groups"][0]["submissions"]} == {a1, a2}

    async def test_status_filter_narrows_what_is_shown_not_who_qualifies(self, client, admin_headers):
        a1, a2 = await self._three_groups()
        data = (await client.get(f"{MT_URL}/submissions?status=pending", headers=admin_headers)).json()
        # Asha has only one pending task but two in total, so she still shows, with that one task
        assert data["count"] == 1
        assert [s["student_id"] for s in data["groups"][0]["submissions"]] == [a2]
        assert data["groups"][0]["tasks"]["submitted"] == 2


class TestNotAcceptedEmail:
    def test_renders_name_track_and_a_way_to_appeal(self):
        from services.email_service import _render, _domain_label
        html = _render("application_not_accepted.html", first_name="Priya", last_name="Sharma",
                       domain_label=_domain_label("python"))
        assert "Priya" in html
        assert _domain_label("python") in html
        assert "can't accept it" in html
        assert "mailto:admin@skill-me-intern.in" in html


# ── Not accept: races and the database helper behind them ───────────────────

@pytest.mark.admin
class TestNotAcceptIsAtomic:
    async def test_second_click_is_a_no_op_not_an_error_and_sends_no_second_email(self, client, admin_headers):
        sid = await _applicant("twice@example.com")
        first = await client.patch(STATUS_URL.format(sid), json={"status": "rejected"}, headers=admin_headers)
        second = await client.patch(STATUS_URL.format(sid), json={"status": "rejected"}, headers=admin_headers)
        assert first.status_code == 200 and not first.json().get("already")
        assert second.status_code == 200 and second.json()["already"] is True
        assert admin_routes.email_service.send_application_rejected.call_count == 1

    async def test_enrolled_a_moment_earlier_is_refused_and_not_emailed(self, client, admin_headers):
        # The row still says "applied" but an active enrollment already exists: exactly the state
        # an enroll racing with this click would leave. The UPDATE must not apply.
        sid = await _applicant("race@example.com", status="applied")
        await seed_enrollment(test_db, sid, await seed_batch(test_db))
        r = await client.patch(STATUS_URL.format(sid), json={"status": "rejected"}, headers=admin_headers)
        assert r.status_code in (400, 409)
        assert await _status(sid) == "applied"
        assert admin_routes.email_service.send_application_rejected.call_count == 0

    async def test_dropped_student_cannot_be_not_accepted(self, client, admin_headers):
        sid = await _applicant("dropped@example.com", status="dropped")
        r = await client.patch(STATUS_URL.format(sid), json={"status": "rejected"}, headers=admin_headers)
        assert r.status_code == 409
        assert await _status(sid) == "dropped"
        assert admin_routes.email_service.send_application_rejected.call_count == 0

    async def test_no_other_fields_change(self, client, admin_headers):
        sid = await _applicant("keep@example.com", phone="9845012345", linkedin="linkedin.com/in/keep-me",
                               college="SRM University")
        before = await test_db.fetch_one("SELECT * FROM students WHERE id = ?", (sid,))
        await client.patch(STATUS_URL.format(sid), json={"status": "rejected"}, headers=admin_headers)
        after = await test_db.fetch_one("SELECT * FROM students WHERE id = ?", (sid,))
        changed = {k for k in before if before[k] != after[k]}
        assert changed <= {"status", "updated_at"} and after["status"] == "rejected"


class TestExecuteCount:
    def test_turso_returns_the_affected_row_count(self, monkeypatch):
        import asyncio
        from db.database import Database

        class _Resp:
            def __init__(self, p): self.p = p
            def raise_for_status(self): pass
            def json(self): return self.p

        class _Client:
            def post(self, *a, **k):
                return _Resp({"results": [{"type": "ok", "response": {"type": "execute", "result": {
                    "cols": [], "rows": [], "affected_row_count": 1, "rows_read": 1, "rows_written": 1}}},
                    {"type": "ok"}]})

        d = Database("libsql://example.turso.io", "token")
        d._http = _Client()
        monkeypatch.setattr(d, "_uses_http", lambda: True)
        assert asyncio.run(d.execute_count("UPDATE students SET status = 'rejected' WHERE id = 1")) == 1
        # Existing callers that don't ask for counts are unchanged
        assert d._run_turso_batch([("UPDATE x SET y = 1", ())])[0] == ([], None)

    def test_local_sqlite_returns_rows_changed(self, tmp_path):
        import asyncio
        import sqlite3
        from db.database import Database
        path = str(tmp_path / "t.db")
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, s TEXT)")
        con.executemany("INSERT INTO t (s) VALUES (?)", [("a",), ("a",), ("b",)])
        con.commit(); con.close()
        d = Database(path, "")

        async def go():
            n1 = await d.execute_count("UPDATE t SET s = 'x' WHERE s = ?", ("a",))
            n2 = await d.execute_count("UPDATE t SET s = 'x' WHERE s = ?", ("a",))
            return n1, n2
        assert asyncio.run(go()) == (2, 0)
        con = sqlite3.connect(path)
        assert con.execute("SELECT COUNT(*) FROM t WHERE s = 'x'").fetchone()[0] == 2  # committed
        con.close()


# ── Review fixes: stale pages, deletes during a rescan, test accounts ────────

@pytest.mark.admin
class TestNotAcceptedStaysDecided:
    @pytest.mark.parametrize("target", ["shortlisted", "applied", "dropped"])
    async def test_a_stale_page_cannot_quietly_overturn_it(self, client, admin_headers, target):
        sid = await _applicant("decided@example.com", status="rejected")
        r = await client.patch(STATUS_URL.format(sid), json={"status": target}, headers=admin_headers)
        assert r.status_code == 409
        assert await _status(sid) == "rejected"
        assert admin_routes.email_service.send_shortlist_notification.call_count == 0

    async def test_other_status_changes_still_work(self, client, admin_headers):
        sid = await _applicant("normal@example.com", status="applied")
        r = await client.patch(STATUS_URL.format(sid), json={"status": "shortlisted"}, headers=admin_headers)
        assert r.status_code == 200 and await _status(sid) == "shortlisted"
        assert admin_routes.email_service.send_shortlist_notification.call_count == 1


@pytest.mark.admin
class TestIndexStaysConsistent:
    async def test_a_rescan_does_not_bring_back_a_deleted_student(self, client, admin_headers):
        await _applicant("one@example.com", phone="9845012345")
        b = await _applicant("two@example.com", phone="9845012345")
        assert (await client.get(MT_ANY, headers=admin_headers)).json()["total"] == 1
        # The delete lands while a scan that still saw the row is in flight: simulate by forgetting
        # first and then letting a full scan read the (still present) row.
        mt.forget(b)
        assert (await client.get(f"{MT_ANY}&fresh=true", headers=admin_headers)).json()["total"] == 0

    async def test_marking_as_test_removes_and_marking_real_restores(self, client, admin_headers):
        await _applicant("one@example.com", phone="9845012345")
        b = await _applicant("two@example.com", phone="9845012345")
        assert (await client.get(MT_ANY, headers=admin_headers)).json()["total"] == 1
        await client.patch(f"/api/admin/students/{b}/test-flag", json={"is_test": True}, headers=admin_headers)
        assert (await client.get(MT_ANY, headers=admin_headers)).json()["total"] == 0
        await client.patch(f"/api/admin/students/{b}/test-flag", json={"is_test": False}, headers=admin_headers)
        assert (await client.get(MT_ANY, headers=admin_headers)).json()["total"] == 1
