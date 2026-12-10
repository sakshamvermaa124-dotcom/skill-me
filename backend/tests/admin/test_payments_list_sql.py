"""
/api/admin/payments filters, searches and pages in SQL (11 Dec). It used to load every payment
with its student on each page flip, filter and search, then slice one page in Python.

The old Python version is kept here as the reference: for every filter, search and page the SQL
version must return exactly the same rows, in the same order, with the same totals.
"""
from datetime import datetime, timedelta

import pytest

from services import analytics_service
from tests.conftest import test_db, seed_student, seed_batch

STATUSES = ["", "paid", "pending", "created", "failed", "abandoned", "test", "nonsense"]


async def _old_list(status=None, q=None, page=1, limit=25):
    """The pre-11-Dec implementation, verbatim apart from returning instead of responding."""
    rows = await test_db.fetch_all(
        """SELECT p.id, p.student_id, p.razorpay_order_id, p.razorpay_payment_id, p.amount, p.status,
                  COALESCE(p.currency, 'INR') AS currency, COALESCE(p.amount_inr, p.amount) AS amount_inr,
                  COALESCE(p.is_test, 0) AS is_test, p.created_at, p.initiated_at, p.completed_at, p.updated_at,
                  p.failure_code, p.failure_reason, p.discount_code, p.confirmed_via,
                  s.first_name || ' ' || s.last_name AS student_name, s.email, s.domain
           FROM payments p LEFT JOIN students s ON s.id = p.student_id ORDER BY p.id DESC"""
    )
    now = datetime.utcnow()
    out = []
    for r in rows:
        shown = r["status"]
        if r["status"] in ("created", "pending"):
            started = analytics_service.parse_ts(r["initiated_at"] or r["created_at"])
            limit_age = timedelta(hours=analytics_service.PENDING_ABANDON_HOURS) if r["status"] == "pending" \
                else timedelta(minutes=analytics_service.FIRST_STEP_ABANDON_MIN)
            if started and now - started > limit_age:
                shown = "abandoned"
        r["lifecycle"] = shown
        r["legacy"] = not r["initiated_at"]
        r["paid_at"] = (r["completed_at"] or r["updated_at"]) if r["status"] == "paid" else None
        out.append(r)
    if status == "test":
        out = [r for r in out if r["is_test"]]
    elif status:
        out = [r for r in out if r["lifecycle"] == status and not r["is_test"]]
    if q and q.strip():
        n = q.strip().lower()
        out = [r for r in out if n in f"{r['student_name']} {r['email']} {r['razorpay_order_id']} {r['razorpay_payment_id']}".lower()]
    total = len(out)
    limit = max(1, min(limit, 100))
    page = max(1, page)
    return {"payments": out[(page - 1) * limit: page * limit], "total": total, "page": page,
            "limit": limit, "total_pages": max(1, -(-total // limit))}


async def _pay(student_id, batch_id, order, status, started_sql, *, initiated=True, is_test=0,
               payment_id=None, completed_sql=None, failure=None):
    """`started_sql` is an SQL expression for the checkout time, far from any age limit."""
    init = started_sql if initiated else "NULL"
    created = started_sql
    await test_db.insert(
        f"""INSERT INTO payments (student_id, batch_id, razorpay_order_id, razorpay_payment_id, amount, status,
                                  is_test, initiated_at, created_at, completed_at, failure_reason)
            VALUES (?, ?, ?, ?, 12900, ?, ?, {init}, {created}, {completed_sql or 'NULL'}, ?)""",
        (student_id, batch_id, order, payment_id, status, is_test, failure))


async def _world():
    b = await seed_batch(test_db)
    asha = await seed_student(test_db, email="asha.k@example.com", first_name="Asha", last_name="Kumar")
    ravi = await seed_student(test_db, email="ravi_100%@example.com", first_name="Ravi", last_name="Singh")
    zoe = await seed_student(test_db, email="zoe@example.org", first_name="Zoe", last_name="None")
    # Paid, live and test; one with no completed_at (paid_at falls back to updated_at).
    await _pay(asha, b, "order_A1", "paid", "datetime('now', '-3 days')", payment_id="pay_A1",
               completed_sql="datetime('now', '-3 days')")
    await _pay(asha, b, "order_A2", "paid", "datetime('now', '-2 days')", payment_id="pay_A2")
    await _pay(ravi, b, "order_R1", "paid", "datetime('now', '-1 days')", payment_id="pay_R1", is_test=1)
    # 'created': fresh (stays created) and old (abandoned); old legacy one with no initiated_at.
    await _pay(ravi, b, "order_R2", "created", "datetime('now', '-10 minutes')")
    await _pay(ravi, b, "order_R3", "created", "datetime('now', '-3 hours')")
    await _pay(zoe, b, "order_Z1", "created", "datetime('now', '-5 hours')", initiated=False)
    # 'pending': fresh, old, and old in ISO 'T' format with fractional seconds.
    await _pay(zoe, b, "order_Z2", "pending", "datetime('now', '-2 hours')", payment_id="pay_Z2")
    await _pay(zoe, b, "order_Z3", "pending", "datetime('now', '-30 hours')", payment_id="pay_Z3")
    await _pay(asha, b, "order_A3", "pending", "strftime('%Y-%m-%dT%H:%M:%f', 'now', '-40 hours')")
    # An old 'created' test order: listed under Test, never under Abandoned.
    await _pay(asha, b, "order_A4", "created", "datetime('now', '-9 hours')", is_test=1)
    await _pay(ravi, b, "order_R4", "failed", "datetime('now', '-6 hours')", failure="card declined")
    # initiated_at = '' (treated as legacy, aged from created_at).
    await test_db.insert(
        """INSERT INTO payments (student_id, batch_id, razorpay_order_id, amount, status, initiated_at, created_at)
           VALUES (?, ?, 'order_Z4', 12900, 'created', '', datetime('now', '-4 hours'))""", (zoe, b))
    return {"asha": asha, "ravi": ravi, "zoe": zoe, "batch": b}


async def _new(client, admin_headers, **params):
    r = await client.get("/api/admin/payments", params={k: v for k, v in params.items() if v is not None},
                         headers=admin_headers)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.admin
class TestPaymentsListMatchesTheOldVersion:
    async def test_every_status_and_page_matches(self, client, admin_headers):
        await _world()
        for status in STATUSES:
            for limit in (25, 3):
                for page in (1, 2, 3, 9):
                    old = await _old_list(status or None, None, page, limit)
                    new = await _new(client, admin_headers, status=status or None, page=page, limit=limit)
                    assert new == old, (status, limit, page)

    async def test_searches_match(self, client, admin_headers):
        await _world()
        for q in ("asha", "ASHA", "kumar", "asha kumar", "a.k@ex", "order_r", "pay_z3", "@example.org",
                  "100%", "ravi_", "_", "%", "zzz", "  singh  ", "none"):
            for status in ("", "abandoned", "paid", "test"):
                old = await _old_list(status or None, q, 1, 25)
                new = await _new(client, admin_headers, status=status or None, q=q)
                if q == "none":
                    # The old search matched the literal text "None" that Python printed for a
                    # missing payment id; only a real match (Zoe None) is a match now.
                    assert all("none" in f"{p['student_name']} {p['email']}".lower() for p in new["payments"])
                    continue
                assert new == old, (q, status)

    async def test_lifecycle_values(self, client, admin_headers):
        await _world()
        life = {p["razorpay_order_id"]: p["lifecycle"] for p in (await _new(client, admin_headers, limit=100))["payments"]}
        assert life == {
            "order_A1": "paid", "order_A2": "paid", "order_R1": "paid", "order_R2": "created",
            "order_R3": "abandoned", "order_Z1": "abandoned", "order_Z2": "pending", "order_Z3": "abandoned",
            "order_A3": "abandoned", "order_A4": "abandoned", "order_R4": "failed", "order_Z4": "abandoned",
        }
        abandoned = await _new(client, admin_headers, status="abandoned")
        assert sorted(p["razorpay_order_id"] for p in abandoned["payments"]) == [
            "order_A3", "order_R3", "order_Z1", "order_Z3", "order_Z4"]  # test order A4 excluded
        assert abandoned["total"] == 5

    async def test_payment_whose_student_is_gone_still_lists(self, client, admin_headers):
        w = await _world()
        await test_db.execute("PRAGMA foreign_keys = OFF")
        await _pay(99999, w["batch"], "order_orphan", "failed", "datetime('now', '-1 hours')")
        new = await _new(client, admin_headers, status="failed")
        assert new == await _old_list("failed")
        assert any(p["razorpay_order_id"] == "order_orphan" and p["student_name"] is None for p in new["payments"])

    async def test_a_page_reads_only_its_rows(self, client, admin_headers, monkeypatch):
        """The list query is paged in SQL (LIMIT), never a fetch of the whole table."""
        await _world()
        from db.database import db
        seen = []
        real = db.fetch_batch

        async def spy(queries):
            seen.extend(q for q, _ in queries)
            return await real(queries)
        monkeypatch.setattr(db, "fetch_batch", spy)
        d = await _new(client, admin_headers, limit=2, page=2)
        assert len(d["payments"]) == 2 and d["total"] == 12 and d["total_pages"] == 6
        assert any("LIMIT ? OFFSET ?" in q for q in seen)
