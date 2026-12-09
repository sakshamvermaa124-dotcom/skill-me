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
