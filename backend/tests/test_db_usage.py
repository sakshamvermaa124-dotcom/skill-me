"""
Turso rows-read accounting (db/database.py ReadStats + main.py middleware + /api/admin/db-usage).
Turso bills, and on the free plan blocks the account, by rows read, so production needs to
know which statement and which route reads the most.
"""
import pytest

from db.database import Database, ReadStats, read_stats


@pytest.fixture(autouse=True)
def _fresh_stats():
    read_stats.reset()
    yield
    read_stats.reset()


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


class _FakeClient:
    def __init__(self, payload):
        self.payload = payload

    def post(self, *a, **k):
        return _FakeResponse(self.payload)


def _result(rows_read, rows_written=0):
    return {"type": "ok", "response": {"type": "execute", "result": {
        "cols": [{"name": "n"}], "rows": [[{"type": "integer", "value": "1"}]],
        "rows_read": rows_read, "rows_written": rows_written}}}


class TestReadStats:
    def test_totals_and_ordering(self):
        s = ReadStats()
        s.record_statement("SELECT * FROM a", 10, 0)
        s.record_statement("SELECT   *\n FROM a", 30, 0)  # same statement, whitespace differs
        s.record_statement("UPDATE b SET x = 1", 5, 5)
        snap = s.snapshot()
        assert snap["statements"] == 3 and snap["rows_read"] == 45 and snap["rows_written"] == 5
        top = snap["top_queries"][0]
        assert top["sql"] == "SELECT * FROM a" and top["calls"] == 2
        assert top["rows_read"] == 40 and top["max_rows_read"] == 30 and top["avg_rows_read"] == 20
        # Nothing ran inside a request, so all of it is background (scheduler) work.
        assert snap["rows_read_background"] == 45

    def test_distinct_statements_are_capped(self):
        s = ReadStats()
        s.MAX_STATEMENTS = 2
        for i in range(5):
            s.record_statement(f"SELECT {i}", 1, 0)
        keys = {q["sql"] for q in s.snapshot()["top_queries"]}
        assert keys == {"SELECT 0", "SELECT 1", "(other)"}

    def test_turso_http_results_are_recorded(self):
        d = Database("libsql://example.turso.io", "token")
        d._http = _FakeClient({"results": [_result(1234), _result(7, 2), {"type": "ok"}]})
        out = d._run_turso_batch([("SELECT count(*) FROM students", ()), ("UPDATE x SET y = 1", ())])
        assert out[0][0] == [{"n": 1}]
        snap = read_stats.snapshot()
        assert snap["rows_read"] == 1241 and snap["rows_written"] == 2
        assert snap["top_queries"][0]["sql"] == "SELECT count(*) FROM students"


class TestRouteAttribution:
    @pytest.mark.asyncio
    async def test_reads_are_attributed_to_the_route(self, client, admin_headers, monkeypatch):
        from routes import students as mod
        real = mod.db.fetch_one

        async def counted_fetch_one(q, params=()):
            read_stats.record_statement(q, 100, 0)  # what _run_turso_batch does on Turso
            return await real(q, params)
        monkeypatch.setattr(mod.db, "fetch_one", counted_fetch_one)

        assert (await client.get("/api/students/public-activity")).status_code == 200
        r = await client.get("/api/admin/db-usage", headers=admin_headers)
        assert r.status_code == 200
        routes = {x["route"]: x for x in r.json()["top_routes"]}
        row = routes["GET /api/students/public-activity"]
        assert row["requests"] == 1 and row["rows_read"] >= 100
        assert r.json()["rows_read_background"] == 0

    @pytest.mark.asyncio
    async def test_admin_only_and_reset(self, client, admin_headers):
        read_stats.record_statement("SELECT 1", 5, 0)
        assert (await client.get("/api/admin/db-usage")).status_code in (401, 403)
        r = await client.get("/api/admin/db-usage?reset=true", headers=admin_headers)
        assert r.json()["rows_read"] == 5
        assert read_stats.snapshot()["rows_read"] == 0
