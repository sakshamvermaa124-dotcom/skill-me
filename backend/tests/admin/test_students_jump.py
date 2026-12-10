"""
Students list: Jump to page, and cheaper Prev/Next (11 Dec).

When only the page changes, the panel sends back the total it already has (`known_total`), so the
server skips the COUNT over every matching student. Prev/Next start from the card at the edge of
the current page (keyset), so they read one page however deep the list is. A jumped-to page past
the middle is read from the oldest end, so a jump never steps over more than half the list.
"""
import pytest

from tests.conftest import test_db, seed_student, seed_batch, seed_payment

URL = "/api/admin/students"


@pytest.fixture
def sql_log(monkeypatch):
    """Every (sql, params) the students list runs."""
    log: list[tuple[str, tuple]] = []
    real_all = test_db.fetch_all

    async def fetch_all(q, p=()):
        log.append((q, tuple(p)))
        return await real_all(q, p)

    async def fetch_batch(queries):
        return [await fetch_all(q, p) for q, p in queries]

    monkeypatch.setattr(test_db, "fetch_all", fetch_all)
    monkeypatch.setattr(test_db, "fetch_batch", fetch_batch)
    return log


COUNT_SQL = "COUNT(*) AS count FROM students"  # the card query has its own COUNT(*) subquery


def _counted(log) -> bool:
    return any(COUNT_SQL in q for q, _ in log)


def _page_queries(log):
    return [(q, p) for q, p in log if "FROM students s" in q and "LIMIT ? OFFSET ?" in q]


async def _seed(n: int) -> list[int]:
    """n students, every third shortlisted. All share one created_at second, so the order
    also leans on the id tie-break."""
    return [await seed_student(test_db, email=f"j{i}@example.com",
                               status="shortlisted" if i % 3 == 0 else "applied") for i in range(n)]


async def _get(client, headers, **params) -> dict:
    r = await client.get(URL, params=params, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _ids(d):
    return [s["id"] for s in d["students"]]


@pytest.mark.admin
class TestJumpToPage:
    @pytest.mark.parametrize("status", [None, "applied"])
    async def test_every_jumped_page_matches_the_counted_list(self, client, admin_headers, status):
        await _seed(37)
        alum = await seed_student(test_db, email="alum@example.com")  # never on the Students page
        await seed_payment(test_db, alum, await seed_batch(test_db), status="paid")
        base = {"paid": "false", "limit": 5, **({"status": status} if status else {})}
        first = await _get(client, admin_headers, page=1, **base)
        total, pages = first["total"], first["total_pages"]
        assert total == (37 if not status else 24)
        for page in range(1, pages + 1):
            counted = await _get(client, admin_headers, page=page, **base)
            jumped = await _get(client, admin_headers, page=page, known_total=total, **base)
            assert _ids(jumped) == _ids(counted), page
            assert jumped["total"] == total and jumped["total_pages"] == pages
            assert jumped["has_more"] is (page < pages) and counted["has_more"] is (page < pages)
            assert alum not in _ids(jumped)

    async def test_known_total_skips_the_count(self, client, admin_headers, sql_log):
        await _seed(12)
        await _get(client, admin_headers, page=2, limit=5)
        assert _counted(sql_log)  # first load / new filters: counted
        sql_log.clear()
        await _get(client, admin_headers, page=2, limit=5, known_total=12)
        assert sql_log and not _counted(sql_log)

    async def test_far_pages_are_read_from_the_oldest_end(self, client, admin_headers, sql_log):
        ids = await _seed(23)
        # Last page (rows 21-23 of 23): skips nothing, reads only its 3 rows, still newest first.
        d = await _get(client, admin_headers, page=5, limit=5, known_total=23)
        q, p = _page_queries(sql_log)[-1]
        assert "ASC" in q and p[-2:] == (3, 0)
        assert _ids(d) == list(reversed(ids[:3])) and d["has_more"] is False
        # Page 4 (rows 16-20) skips 3 from the end instead of 15 from the start.
        await _get(client, admin_headers, page=4, limit=5, known_total=23)
        assert _page_queries(sql_log)[-1][1][-2:] == (5, 3)
        # Page 2 is nearer the start: newest first, one extra row to know there is a next page.
        await _get(client, admin_headers, page=2, limit=5, known_total=23)
        q, p = _page_queries(sql_log)[-1]
        assert "DESC" in q and p[-2:] == (6, 5)

    async def test_total_too_high_still_shows_real_students(self, client, admin_headers):
        ids = await _seed(6)
        # 6 left the list since the panel counted 12: the last page shows the oldest students
        # (not a blank page); the next recount (refresh, filter, any action) fixes the numbers.
        d = await _get(client, admin_headers, page=3, limit=5, known_total=12)
        assert _ids(d) == [ids[1], ids[0]] and d["has_more"] is False

    async def test_end_read_coming_back_short_recounts(self, client, admin_headers):
        await _seed(1)
        d = await _get(client, admin_headers, page=3, limit=5, known_total=12)
        assert d["students"] == [] and d["total"] == 1 and d["total_pages"] == 1

    async def test_bad_known_total_is_ignored(self, client, admin_headers):
        await _seed(7)
        d = await _get(client, admin_headers, page=2, limit=5, known_total=-4)
        assert d["total"] == 7 and d["count"] == 2


@pytest.mark.admin
class TestPrevNextFromTheEdgeCard:
    async def test_next_and_prev_walk_the_whole_list_exactly(self, client, admin_headers):
        await _seed(23)
        base = {"paid": "false", "limit": 5}
        expected = [_ids(await _get(client, admin_headers, page=p, **base)) for p in range(1, 6)]
        cur = await _get(client, admin_headers, page=1, **base)
        for page in range(2, 6):  # Next, Next, ...
            last = cur["students"][-1]
            cur = await _get(client, admin_headers, page=page, known_total=23,
                             after_created_at=last["created_at"], after_id=last["id"], **base)
            assert _ids(cur) == expected[page - 1], page
            assert cur["has_more"] is (page < 5)
        for page in range(4, 1, -1):  # ... Prev, Prev
            first = cur["students"][0]
            cur = await _get(client, admin_headers, page=page, known_total=23,
                             before_created_at=first["created_at"], before_id=first["id"], **base)
            assert _ids(cur) == expected[page - 1], page
            assert cur["has_more"] is True

    async def test_next_reads_one_page_however_deep(self, client, admin_headers, sql_log):
        await _seed(30)
        d = await _get(client, admin_headers, page=5, limit=5, known_total=30)
        last = d["students"][-1]
        sql_log.clear()
        await _get(client, admin_headers, page=6, limit=5, known_total=30,
                   after_created_at=last["created_at"], after_id=last["id"])
        (q, p), = _page_queries(sql_log)
        assert "(s.created_at, s.id) < (?, ?)" in q and p[-2:] == (6, 0)  # no OFFSET walk
        assert not _counted(sql_log)

    async def test_next_never_skips_anyone_when_new_students_apply(self, client, admin_headers):
        await _seed(10)
        page1 = await _get(client, admin_headers, page=1, limit=5)
        late = await seed_student(test_db, email="late@example.com")  # applies while page 1 is open
        last = page1["students"][-1]
        page2 = await _get(client, admin_headers, page=2, limit=5, known_total=10,
                           after_created_at=last["created_at"], after_id=last["id"])
        seen = set(_ids(page1)) | set(_ids(page2))
        everyone_before = {r["id"] for r in await test_db.fetch_all("SELECT id FROM students")} - {late}
        assert seen == everyone_before and len(seen) == 10
