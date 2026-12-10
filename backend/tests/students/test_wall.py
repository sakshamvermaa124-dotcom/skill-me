"""
Student Tests — Wall of work
Tests GET /api/students/wall.
"""
import pytest
from tests.conftest import test_db, seed_student, seed_batch


async def _approved(student_id: int, batch_id: int, week: int, url: str, status: str = "approved"):
    await test_db.insert(
        """INSERT INTO submissions (student_id, batch_id, week, linkedin_url, status, reviewed_at)
           VALUES (?, ?, ?, ?, ?, datetime('now', ?))""",
        (student_id, batch_id, week, url, status, f"-{10 - week} minutes"),
    )


@pytest.mark.students
class TestWallOfWork:
    async def test_only_real_posts_one_per_student(self, client):
        batch = await seed_batch(test_db)
        a = await seed_student(test_db, email="a@x.com", first_name="asha", last_name="rao")
        b = await seed_student(test_db, email="b@x.com", first_name="Bilal", last_name="Khan")
        c = await seed_student(test_db, email="c@x.com", first_name="Chidi", last_name="Okafor")
        # a: two real posts -> only the latest shown
        await _approved(a, batch, 1, "https://www.linkedin.com/posts/asha_skillme-activity-7512880925748408320-abcd")
        await _approved(a, batch, 2, "https://www.linkedin.com/feed/update/urn:li:activity:7512880925748408321")
        # b: profile / feed links are not posts -> hidden
        await _approved(b, batch, 1, "https://www.linkedin.com/in/bilal-khan?utm_source=share")
        await _approved(b, batch, 2, "https://www.linkedin.com/feed/?shareActive=true")
        # c: real post but not approved -> hidden
        await _approved(c, batch, 1, "https://www.linkedin.com/posts/chidi_x-activity-1-a", status="pending")

        r = await client.get("/api/students/wall")
        assert r.status_code == 200
        posts = r.json()["posts"]
        assert len(posts) == 1
        assert posts[0]["name"] == "Asha R."
        assert posts[0]["week"] == 2
        assert "urn:li:activity:7512880925748408321" in posts[0]["url"]

    async def test_empty_wall(self, client):
        r = await client.get("/api/students/wall")
        assert r.status_code == 200
        assert r.json() == {"posts": []}


@pytest.mark.students
class TestPublicFeedCache:
    """Homepage feeds are cached so Turso row reads don't grow with visitor count."""

    async def test_wall_second_call_served_from_cache(self, client):
        batch = await seed_batch(test_db)
        a = await seed_student(test_db, email="a@x.com", first_name="Asha", last_name="Rao")
        await _approved(a, batch, 1, "https://www.linkedin.com/posts/asha_x-activity-1-a")
        first = (await client.get("/api/students/wall")).json()
        # New data written after the first call is not visible until the cache expires.
        b = await seed_student(test_db, email="b@x.com", first_name="Bilal", last_name="Khan")
        await _approved(b, batch, 1, "https://www.linkedin.com/posts/bilal_x-activity-2-b")
        second = (await client.get("/api/students/wall")).json()
        assert second == first

    async def test_public_activity_second_call_skips_db(self, client, monkeypatch):
        first = await client.get("/api/students/public-activity")
        assert first.json()["status"] == "success"
        from routes import students as mod

        async def _boom(*a, **k):
            raise AssertionError("database was queried despite a warm cache")
        monkeypatch.setattr(mod.db, "fetch_one", _boom)
        monkeypatch.setattr(mod.db, "fetch_all", _boom)
        second = await client.get("/api/students/public-activity")
        assert second.json() == first.json()

    async def test_failure_is_not_cached(self, client, monkeypatch):
        from routes import students as mod
        real = mod.db.fetch_one

        async def _fail(*a, **k):
            raise RuntimeError("turso down")
        monkeypatch.setattr(mod.db, "fetch_one", _fail)
        assert (await client.get("/api/students/public-activity")).json()["status"] == "unavailable"
        monkeypatch.setattr(mod.db, "fetch_one", real)
        assert (await client.get("/api/students/public-activity")).json()["status"] == "success"

    async def test_counts_outlive_the_activity_list(self, client, monkeypatch):
        """The counts scan whole tables, so they're cached 30 min; the list only 5 min."""
        from routes import students as mod
        first = (await client.get("/api/students/public-activity")).json()
        mod._public_cache.pop("public-activity")  # as if the 5-minute list cache expired
        seen = []
        real = mod.db.fetch_one

        async def spy(q, params=()):
            seen.append(q)
            return await real(q, params)
        monkeypatch.setattr(mod.db, "fetch_one", spy)
        second = (await client.get("/api/students/public-activity")).json()
        assert seen == []  # no count queries: they came from the 30-minute cache
        assert second["stats"] == first["stats"] and second["status"] == "success"


async def _student_at(email: str, college):
    sid = await seed_student(test_db, email=email, first_name="Ann", last_name="Lee")
    await test_db.execute("UPDATE students SET college = ? WHERE id = ?", (college, sid))
    return sid


def _expire_list(mod):
    mod._public_cache.pop("public-activity", None)  # as if the 5-minute list cache expired


@pytest.mark.students
class TestHomepageCountsStayCheap:
    """Counts the homepage shows (approved tasks, colleges) without rescanning whole tables."""

    async def test_shows_only_the_two_counts_the_page_uses(self, client):
        stats = (await client.get("/api/students/public-activity")).json()["stats"]
        assert set(stats) == {"total_submissions_approved", "total_colleges"}

    async def test_colleges_match_sql_distinct(self, client):
        for i, c in enumerate(["IIT Delhi", "IIT Delhi", "iit delhi", "  ", "", None, " NIT ", "NIT"]):
            await _student_at(f"s{i}@x.com", c)
        stats = (await client.get("/api/students/public-activity")).json()["stats"]
        sql = await test_db.fetch_one(
            "SELECT count(DISTINCT college) AS n FROM students WHERE college IS NOT NULL AND TRIM(college) != ''")
        assert stats["total_colleges"] == sql["n"] == 4

    async def test_new_students_are_added_without_a_full_scan(self, client, monkeypatch):
        from routes import students as mod
        await _student_at("a@x.com", "IIT Delhi")
        assert (await client.get("/api/students/public-activity")).json()["stats"]["total_colleges"] == 1
        for i, c in enumerate(["IIT Delhi", "BITS Pilani", "  ", None]):
            await _student_at(f"n{i}@x.com", c)
        seen, real = [], mod.db.fetch_all

        async def spy(q, params=()):
            seen.append(q)
            return await real(q, params)
        monkeypatch.setattr(mod.db, "fetch_all", spy)
        _expire_list(mod)
        stats = (await client.get("/api/students/public-activity")).json()["stats"]
        assert stats["total_colleges"] == 2
        assert not any("DISTINCT" in q for q in seen)
        assert any("WHERE id > ?" in q for q in seen)

    async def test_approved_recounts_only_after_a_new_approval(self, client, monkeypatch):
        from routes import students as mod
        batch = await seed_batch(test_db)
        a = await seed_student(test_db, email="a@x.com", first_name="Asha", last_name="Rao")
        await _approved(a, batch, 1, "https://www.linkedin.com/posts/a-1")
        assert (await client.get("/api/students/public-activity")).json()["stats"]["total_submissions_approved"] == 1

        counts, real = [], mod.db.fetch_one

        async def spy(q, params=()):
            if "count(id)" in q:
                counts.append(q)
            return await real(q, params)
        monkeypatch.setattr(mod.db, "fetch_one", spy)

        mod._stats_state["approved_at"] -= mod._APPROVED_RECOUNT_MIN  # 30 minutes later
        _expire_list(mod)
        await client.get("/api/students/public-activity")
        assert counts == []  # nothing approved since: no recount

        await _approved(a, batch, 2, "https://www.linkedin.com/posts/a-2")
        _expire_list(mod)
        assert (await client.get("/api/students/public-activity")).json()["stats"]["total_submissions_approved"] == 2
        assert len(counts) == 1

    async def test_new_approval_waits_for_the_30_minute_window(self, client):
        from routes import students as mod
        batch = await seed_batch(test_db)
        a = await seed_student(test_db, email="a@x.com", first_name="Asha", last_name="Rao")
        await _approved(a, batch, 1, "https://www.linkedin.com/posts/a-1")
        await client.get("/api/students/public-activity")
        await _approved(a, batch, 2, "https://www.linkedin.com/posts/a-2")
        _expire_list(mod)
        assert (await client.get("/api/students/public-activity")).json()["stats"]["total_submissions_approved"] == 1
        mod._stats_state["approved_at"] -= mod._APPROVED_RECOUNT_MIN
        _expire_list(mod)
        assert (await client.get("/api/students/public-activity")).json()["stats"]["total_submissions_approved"] == 2

    async def test_full_recount_catches_deletes_and_reversals(self, client):
        from routes import students as mod
        batch = await seed_batch(test_db)
        a = await _student_at("a@x.com", "IIT Delhi")
        b = await _student_at("b@x.com", "NIT Trichy")
        await _approved(a, batch, 1, "https://www.linkedin.com/posts/a-1")
        await _approved(b, batch, 2, "https://www.linkedin.com/posts/b-1")
        first = (await client.get("/api/students/public-activity")).json()["stats"]
        assert first == {"total_submissions_approved": 2, "total_colleges": 2}

        await test_db.execute("UPDATE submissions SET status = 'rejected' WHERE student_id = ?", (b,))
        await test_db.execute("DELETE FROM students WHERE id = ?", (b,))
        _expire_list(mod)
        assert (await client.get("/api/students/public-activity")).json()["stats"] == first  # not seen yet

        mod._stats_state["full_at"] -= mod._STATS_FULL_RECOUNT  # 6 hours later
        _expire_list(mod)
        assert (await client.get("/api/students/public-activity")).json()["stats"] == {
            "total_submissions_approved": 1, "total_colleges": 1}


@pytest.mark.students
class TestWallReadsFewRows:
    async def test_enough_posts_in_the_first_rows_reads_once(self, client, monkeypatch):
        from routes import students as mod
        batch = await seed_batch(test_db)
        for i in range(3):
            sid = await seed_student(test_db, email=f"w{i}@x.com", first_name="Asha", last_name="Rao")
            await _approved(sid, batch, 1, f"https://www.linkedin.com/posts/w{i}-activity-{i}")
        limits, real = [], mod.db.fetch_all

        async def spy(q, params=()):
            limits.append(params)
            return await real(q, params)
        monkeypatch.setattr(mod.db, "fetch_all", spy)
        posts = (await client.get("/api/students/wall?limit=2")).json()["posts"]
        assert len(posts) == 2 and limits == [(mod._WALL_FIRST_ROWS,)]

    async def test_falls_back_to_the_full_window_with_the_same_result(self, client, monkeypatch):
        """The 60 newest approvals are profile links; the real post sits behind them."""
        from routes import students as mod
        batch = await seed_batch(test_db)
        real_post = await seed_student(test_db, email="old@x.com", first_name="Old", last_name="Post")
        await test_db.insert(
            """INSERT INTO submissions (student_id, batch_id, week, linkedin_url, status, reviewed_at)
               VALUES (?, ?, 1, 'https://www.linkedin.com/posts/old-activity-1', 'approved', datetime('now', '-2 days'))""",
            (real_post, batch))
        for i in range(mod._WALL_FIRST_ROWS):
            noisy = await seed_student(test_db, email=f"noisy{i}@x.com", first_name="Noisy", last_name="Links")
            await test_db.insert(
                """INSERT INTO submissions (student_id, batch_id, week, linkedin_url, status, reviewed_at)
                   VALUES (?, ?, 1, 'https://www.linkedin.com/in/noisy', 'approved', datetime('now', ?))""",
                (noisy, batch, f"-{i} minutes"))
        limits, real = [], mod.db.fetch_all

        async def spy(q, params=()):
            limits.append(params)
            return await real(q, params)
        monkeypatch.setattr(mod.db, "fetch_all", spy)
        posts = (await client.get("/api/students/wall")).json()["posts"]
        assert [p["name"] for p in posts] == ["Old P."]
        assert limits == [(mod._WALL_FIRST_ROWS,), (mod._WALL_MAX_ROWS,)]
