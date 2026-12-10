"""
Heavy CPU work must not freeze the server (11 Dec). On Render's 0.1 CPU, building analytics for
2,320 students (~430 ms on a laptop) blocked every other request. These checks pin that the heavy
builds run in worker threads and that the stall alarm notices a blocked thread. Also: the tasks
endpoint (it returns the student's name) needs the owner's login.
"""
import asyncio
import threading
import time
from unittest.mock import patch

import pytest

from services import analytics_service, loop_monitor
from tests.conftest import auth_headers, test_db, seed_student, seed_batch, seed_enrollment


def _record_thread(calls):
    real = analytics_service.build_students

    def wrapped(*a, **kw):
        calls.append(threading.current_thread() is threading.main_thread())
        return real(*a, **kw)
    return wrapped


async def test_admin_snapshot_builds_in_a_worker_thread(client, admin_headers):
    from routes import admin as admin_routes
    admin_routes._invalidate_analytics()
    calls = []
    with patch.object(analytics_service, "build_students", _record_thread(calls)):
        assert (await client.get("/api/admin/stats", headers=admin_headers)).status_code == 200
    assert calls == [False]


async def test_recovery_rows_build_in_a_worker_thread(client):
    from services import activation_service
    sid = await seed_student(test_db, email="stall@example.com", status="enrolled")
    await seed_enrollment(test_db, sid, await seed_batch(test_db))
    calls = []
    with patch.object(analytics_service, "build_students", _record_thread(calls)):
        rows, _ = await activation_service.load_recovery_rows(include_test=True)
    assert calls == [False]
    assert [r["id"] for r in rows] == [sid]


async def test_current_tasks_need_the_owners_login(client):
    """The tasks answer includes the student's name: strangers must not read it by trying ids."""
    sid = await seed_student(test_db, email="own@example.com", status="enrolled")
    bid = await seed_batch(test_db)
    await seed_enrollment(test_db, sid, bid)
    other = await seed_student(test_db, email="other@example.com", status="enrolled")
    url = f"/api/tasks/current/{sid}/{bid}"
    assert (await client.get(url)).status_code == 401
    assert (await client.get(url, headers=auth_headers(other, "other@example.com"))).status_code == 403
    r = await client.get(url, headers=auth_headers(sid, "own@example.com"))
    assert r.status_code == 200 and r.json()["student"]["first_name"]


async def test_unused_task_pdf_endpoint_is_gone(client):
    assert (await client.get("/api/tasks/latest/pdf?student_id=1")).status_code in (404, 405)


async def test_stall_alarm_logs_a_blocked_thread(caplog):
    with patch.object(loop_monitor, "INTERVAL_S", 0.05), patch.object(loop_monitor, "WARN_MS", 100):
        before = loop_monitor.snapshot()["stalls"]
        task = loop_monitor.start()
        await asyncio.sleep(0.01)
        time.sleep(0.3)  # block the event loop on purpose
        await asyncio.sleep(0.1)
        await loop_monitor.stop(task)
    assert loop_monitor.snapshot()["stalls"] > before
    assert "Server was blocked" in caplog.text
