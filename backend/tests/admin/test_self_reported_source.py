"""
"How did you hear about us?" — the apply form stores "Choice: free text" in referral_source.
Admin analytics groups by the choice; the student's own row keeps the full text.
"""
import pytest

from tests.conftest import test_db


async def _student(email, referral):
    return await test_db.insert(
        "INSERT INTO students (first_name, last_name, email, domain, referral_source, created_at)"
        " VALUES (?, 'T', ?, 'web-dev', ?, '2026-02-01 10:00:00')",
        (email, f"{email}@x.com", referral))


@pytest.mark.admin
class TestSelfReportedSource:
    async def test_groups_by_choice_ignoring_free_text(self, client, admin_headers):
        await _student("a", "Unstop")
        await _student("b", "Unstop: hackathon page")
        await _student("c", "Other: my professor")
        await _student("d", "Other: a Discord server")
        await _student("e", None)
        r = await client.get("/api/admin/analytics?fresh=true", headers=admin_headers)
        assert r.status_code == 200
        by = {g["key"]: g["applications"] for g in r.json()["acquisition"]["self_reported"]}
        assert by == {"Unstop": 2, "Other": 2, "Not answered": 1}

    async def test_application_keeps_full_text(self, client):
        from tests.students.test_application import VALID_APPLICATION
        body = {**VALID_APPLICATION, "referral_source": "Other: my professor"}
        r = await client.post("/api/students/apply", json=body)
        assert r.status_code in (200, 201), r.text
        row = await test_db.fetch_one("SELECT referral_source FROM students WHERE email = ?", (body["email"],))
        assert row["referral_source"] == "Other: my professor"

    @pytest.mark.parametrize("bad", [None, "", "   "])
    async def test_answer_is_compulsory(self, client, bad):
        from tests.students.test_application import VALID_APPLICATION
        body = {k: v for k, v in VALID_APPLICATION.items() if k != "referral_source"}
        if bad is not None:
            body["referral_source"] = bad
        r = await client.post("/api/students/apply", json=body)
        assert r.status_code == 422, r.text
        assert "referral_source" in r.text

    @pytest.mark.parametrize("answer", ["LinkedIn", "Friend/College group", "Web search", "Unstop", "Indeed",
                                        "Other: my professor", "Google Search"])  # last one: an older cached form
    async def test_every_form_option_is_accepted(self, client, answer):
        from tests.students.test_application import VALID_APPLICATION
        r = await client.post("/api/students/apply", json={**VALID_APPLICATION, "referral_source": answer})
        assert r.status_code in (200, 201), r.text
