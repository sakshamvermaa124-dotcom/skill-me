"""
SkillMe — Student change requests (one chance per type, admin-approved, applied automatically)

An intern can ask for these changes to their internship from the dashboard:

    start_date    a later joining date (before any task is submitted): the offer letter, the
                  dashboard week counter and reminders all follow the new date
    withdraw      leave the internship: the enrollment is dropped and all emails stop
    switch_track  only shown to, and only accepted from, interns whose current, active internship
                  is Cloud / AWS: move to the DevOps track (no cloud payment card needed); the
                  dashboard shows DevOps tasks from then on

Rules, enforced here and by UNIQUE(batch_id, request_type) on change_requests:
  * each type can be requested once per internship, whatever the outcome
  * one request can be under review at a time
  * the request is checked again on approval, so a stale request can't be applied
    (e.g. a later start after the intern already submitted a task)

Approving does every change itself; nothing is left for the admin to do by hand. The admin
claims a request (pending -> processing) before applying it, so two clicks can't apply it twice.
"""

from __future__ import annotations

import json
import logging
import secrets
from datetime import date, datetime, timedelta

from db.database import db
from services.doc_dates_service import fmt_long, parse_day
from services.enrollment_service import enrollment_service
from services.task_service import task_service

logger = logging.getLogger("skillme.change_requests")

SUPPORT_EMAIL = "admin@skill-me-intern.in"
POSTPONE_MAX_DAYS = 30          # a new joining date can be at most this many days from today
INTERNSHIP_DAYS = 28
REASON_MIN, REASON_MAX = 10, 500
SWITCH_FROM, SWITCH_TO = "cloud", "devops"

TYPES = ("start_date", "withdraw", "switch_track")
LABELS = {
    "start_date": "Later start date",
    "withdraw": "Withdraw",
    "switch_track": "Switch to DevOps",
}


class ChangeRequestError(Exception):
    """A request that can't be made or applied. `status` is the HTTP status."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _today() -> date:
    return datetime.utcnow().date()


def _norm_email(email: str | None) -> str:
    return (email or "").strip().lower()


def _payload(row: dict) -> dict:
    try:
        return json.loads(row.get("payload") or "{}") or {}
    except (TypeError, ValueError):
        return {}


def postpone_window(today: date | None = None) -> tuple[date, date]:
    today = today or _today()
    return today + timedelta(days=1), today + timedelta(days=POSTPONE_MAX_DAYS)


# ── Context ──────────────────────────────────────────────────────────────────

async def _context(student_id: int) -> dict | None:
    """Everything the rules need about the intern's current internship, or None."""
    enrollment = await enrollment_service.get_current_enrollment(student_id)
    if not enrollment:
        return None
    sid, bid = student_id, enrollment["batch_id"]
    row = await db.fetch_one(
        """SELECT s.email, s.first_name, s.last_name, s.domain AS student_domain,
                  e.reminders_paused_until,
                  (SELECT COUNT(*) FROM submissions WHERE student_id = ? AND batch_id = ?) AS submissions,
                  (SELECT COUNT(DISTINCT week) FROM submissions
                    WHERE student_id = ? AND batch_id = ? AND status = 'approved') AS approved,
                  EXISTS (SELECT 1 FROM payments WHERE student_id = ? AND batch_id = ? AND status = 'paid') AS paid,
                  EXISTS (SELECT 1 FROM certificates WHERE student_id = ? AND batch_id = ?) AS certified,
                  (SELECT COUNT(*) FROM enrollments WHERE batch_id = ?) AS members
           FROM students s JOIN enrollments e ON e.id = ?
           WHERE s.id = ?""",
        (sid, bid, sid, bid, sid, bid, sid, bid, bid, enrollment["enrollment_id"], sid),
    )
    if not row:
        return None
    return {
        **row,
        "student_id": sid,
        "batch_id": bid,
        "enrollment_id": enrollment["enrollment_id"],
        "status": enrollment["status"],
        "domain": task_service.normalize_domain_slug(enrollment["domain"] or row["student_domain"]),
        "start": parse_day(enrollment["start_date"]),
        "submissions": int(row["submissions"] or 0),
        "approved": int(row["approved"] or 0),
        "paid": bool(row["paid"]),
        "certified": bool(row["certified"]),
        "members": int(row["members"] or 0),
    }


def _on_aws(ctx: dict) -> bool:
    """The AWS -> DevOps switch exists only for an active Cloud / AWS internship."""
    return ctx["domain"] == SWITCH_FROM and ctx["status"] != "dropped"


async def _has_other_track(ctx: dict, slug: str) -> bool:
    """True when the same person already has an application on `slug` (one row per email + track)."""
    rows = await db.fetch_all(
        "SELECT id, domain FROM students WHERE lower(email) = ? AND id != ?",
        (_norm_email(ctx["email"]), ctx["student_id"]),
    )
    return any(task_service.normalize_domain_slug(r["domain"]) == slug for r in rows)


async def _blocker(kind: str, ctx: dict) -> str | None:
    """Why `kind` can't be requested (or applied) right now, as a sentence for the intern. None = allowed."""
    if ctx["status"] == "dropped":
        return "Your internship is no longer active."
    finished = ctx["paid"] or ctx["certified"]
    if kind == "start_date":
        if finished or ctx["submissions"] > 0:
            return "Only before your first task."
        if ctx["members"] != 1:
            return f"Email {SUPPORT_EMAIL} to change your dates."
        return None
    if kind == "withdraw":
        if finished:
            return "Not available after your certificate is issued."
        return None
    if kind == "switch_track":
        if not _on_aws(ctx):
            return "Only available on the Cloud / AWS track."
        if finished or ctx["submissions"] > 0:
            return "Only before your first task."
        if ctx["members"] != 1:
            return f"Email {SUPPORT_EMAIL} to change your track."
        if await _has_other_track(ctx, SWITCH_TO):
            return "You already have a DevOps internship."
        return None
    return "Unknown request."


# ── Dashboard state ──────────────────────────────────────────────────────────

def _public(row: dict) -> dict:
    p = _payload(row)
    return {
        "id": row["id"],
        "type": row["request_type"],
        "label": LABELS.get(row["request_type"], row["request_type"]),
        "status": "pending" if row["status"] == "processing" else row["status"],
        "reason": row["reason"],
        "new_start_date": p.get("new_start_date"),
        "admin_note": row["admin_note"],
        "outcome": row["outcome"],
        "created_at": row["created_at"],
        "resolved_at": row["resolved_at"],
    }


async def status_for_student(student_id: int) -> dict | None:
    """What the dashboard's Requests card needs. None when the intern has no internship yet."""
    ctx = await _context(student_id)
    if not ctx:
        return None
    rows = await db.fetch_all(
        "SELECT * FROM change_requests WHERE batch_id = ? ORDER BY created_at DESC, id DESC",
        (ctx["batch_id"],),
    )
    used = {r["request_type"] for r in rows}
    pending = any(r["status"] in ("pending", "processing") for r in rows)
    options = []
    for kind in TYPES:
        if kind == "switch_track" and not _on_aws(ctx):
            continue  # never shown outside an active Cloud / AWS internship
        blocker = None if kind in used else await _blocker(kind, ctx)
        options.append({
            "type": kind,
            "label": LABELS[kind],
            "used": kind in used,
            "available": kind not in used and not pending and blocker is None,
            "blocked_reason": blocker,
        })
    lo, hi = postpone_window()
    paused = parse_day(ctx["reminders_paused_until"])
    return {
        "options": options,
        "requests": [_public(r) for r in rows],
        "has_pending": pending,
        "track": ctx["domain"],
        "start_date": ctx["start"].isoformat() if ctx["start"] else None,
        "postpone_min": lo.isoformat(),
        "postpone_max": hi.isoformat(),
        "reminders_paused_until": paused.isoformat() if paused and paused >= _today() else None,
    }


# ── Student files a request ──────────────────────────────────────────────────

async def create_request(student_id: int, kind: str, reason: str | None, new_start_date: str | None = None) -> dict:
    if kind not in TYPES:
        raise ChangeRequestError(400, "Please choose what you'd like to change.")
    text = " ".join((reason or "").split())
    if len(text) < REASON_MIN:
        raise ChangeRequestError(400, f"Please tell us why in at least {REASON_MIN} characters.")
    if len(text) > REASON_MAX:
        raise ChangeRequestError(400, f"Please keep your reason under {REASON_MAX} characters.")

    ctx = await _context(student_id)
    if not ctx:
        raise ChangeRequestError(404, "You don't have an internship to change yet.")

    used = await db.fetch_one(
        "SELECT status FROM change_requests WHERE batch_id = ? AND request_type = ?",
        (ctx["batch_id"], kind),
    )
    if used:
        raise ChangeRequestError(409, "You've already used your one request of this kind.")
    pending = await db.fetch_one(
        "SELECT 1 AS p FROM change_requests WHERE batch_id = ? AND status IN ('pending', 'processing')",
        (ctx["batch_id"],),
    )
    if pending:
        raise ChangeRequestError(409, "You already have a request under review. Wait for our answer first.")
    blocker = await _blocker(kind, ctx)
    if blocker:
        raise ChangeRequestError(409, blocker)

    payload: dict = {}
    if kind == "start_date":
        day = parse_day(new_start_date)
        lo, hi = postpone_window()
        if day is None:
            raise ChangeRequestError(400, "Please pick your new start date.")
        if day < lo or day > hi:
            raise ChangeRequestError(400, f"Pick a start date between {fmt_long(lo)} and {fmt_long(hi)}.")
        if ctx["start"] and day == ctx["start"]:
            raise ChangeRequestError(400, "That's already your start date.")
        payload["new_start_date"] = day.isoformat()
    elif kind == "switch_track":
        payload["to_track"] = SWITCH_TO

    try:
        request_id = await db.insert(
            """INSERT INTO change_requests (student_id, batch_id, request_type, payload, reason, status)
               VALUES (?, ?, ?, ?, ?, 'pending')""",
            (student_id, ctx["batch_id"], kind, json.dumps(payload), text),
        )
    except Exception as e:
        # UNIQUE(batch_id, request_type): a second tab filed the same request first.
        if "unique" in str(e).lower():
            raise ChangeRequestError(409, "You've already used your one request of this kind.")
        raise
    logger.info("Student #%s filed change request #%s (%s) %s", student_id, request_id, kind, payload or "")
    return await status_for_student(student_id)


# ── Admin ────────────────────────────────────────────────────────────────────

def _effect(kind: str, payload: dict, start: date | None) -> str:
    """What approving does, in one line for the admin's confirm dialog."""
    if kind == "start_date":
        new = parse_day(payload.get("new_start_date"))
        when = fmt_long(new) if new else "the new date"
        was = f" (was {fmt_long(start)})" if start else ""
        return f"Start date moves to {when}{was}. Offer letter and reminders follow."
    if kind == "withdraw":
        return "Internship closes. All emails stop."
    if kind == "switch_track":
        return "Moves to DevOps, starting at Week 1."
    return ""


HISTORY_LIMIT = 200  # decided requests shown at most; the open queue is always complete


async def list_requests(status: str | None = None, history_limit: int = HISTORY_LIMIT) -> list[dict]:
    """The open queue (pending/processing) in full; decided requests only the newest
    `history_limit`, so the history view stays one bounded read as it grows."""
    newest = ("SELECT id FROM change_requests WHERE {cond} "
              "ORDER BY created_at DESC, id DESC LIMIT ?")
    if status == "pending":
        where, params = "WHERE c.status IN ('pending', 'processing')", ()
    elif status:
        where, params = f"WHERE c.id IN ({newest.format(cond='status = ?')})", (status, history_limit)
    else:
        where = ("WHERE c.status IN ('pending', 'processing') OR c.id IN ("
                 + newest.format(cond="status NOT IN ('pending', 'processing')") + ")")
        params = (history_limit,)
    rows = await db.fetch_all(
        f"""SELECT c.*, s.first_name, s.last_name, s.email,
                   COALESCE(b.domain, s.domain) AS domain, b.start_date,
                   (SELECT COUNT(*) FROM submissions sub
                     WHERE sub.student_id = c.student_id AND sub.batch_id = c.batch_id) AS submissions,
                   (SELECT COUNT(DISTINCT week) FROM submissions sub
                     WHERE sub.student_id = c.student_id AND sub.batch_id = c.batch_id
                       AND sub.status = 'approved') AS approved
            FROM change_requests c
            JOIN students s ON s.id = c.student_id
            LEFT JOIN batches b ON b.id = c.batch_id
            {where}
            ORDER BY CASE WHEN c.status IN ('pending', 'processing') THEN 0 ELSE 1 END,
                     c.created_at ASC, c.id ASC""",
        params,
    )
    out = []
    for r in rows:
        p = _payload(r)
        out.append({
            **_public(r),
            "student_id": r["student_id"],
            "name": f"{r['first_name']} {r['last_name']}".strip(),
            "email": r["email"],
            "domain": r["domain"],
            "start_date": r["start_date"],
            "submissions": int(r["submissions"] or 0),
            "approved_weeks": int(r["approved"] or 0),
            "effect": _effect(r["request_type"], p, parse_day(r["start_date"])),
        })
    return out


async def count_requests(status: str | None = None) -> int:
    """How many requests the list would hold with no cap (same filters as list_requests)."""
    if status == "pending":
        return await pending_count()
    sql, params = "SELECT COUNT(*) AS n FROM change_requests", ()
    if status:
        sql, params = sql + " WHERE status = ?", (status,)
    row = await db.fetch_one(sql, params)
    return int(row["n"]) if row else 0


async def pending_count() -> int:
    row = await db.fetch_one(
        "SELECT COUNT(*) AS n FROM change_requests WHERE status IN ('pending', 'processing')"
    )
    return int(row["n"]) if row else 0


async def _claim(request_id: int) -> dict:
    """pending -> processing, owned by this call. Raises if missing or already handled."""
    token = secrets.token_hex(8)
    await db.execute(
        "UPDATE change_requests SET status = 'processing', resolve_token = ? WHERE id = ? AND status = 'pending'",
        (token, request_id),
    )
    row = await db.fetch_one("SELECT * FROM change_requests WHERE id = ?", (request_id,))
    if not row:
        raise ChangeRequestError(404, f"Request {request_id} not found.")
    if row["status"] != "processing" or row["resolve_token"] != token:
        raise ChangeRequestError(409, "This request has already been handled. Refresh the list.")
    return row


async def _release(request_id: int) -> None:
    await db.execute(
        "UPDATE change_requests SET status = 'pending', resolve_token = NULL WHERE id = ? AND status = 'processing'",
        (request_id,),
    )


async def _apply(kind: str, payload: dict, ctx: dict) -> str:
    """Make the change. Returns what changed, as a sentence for the intern."""
    if kind == "start_date":
        new = parse_day(payload.get("new_start_date"))
        if new is None:
            raise ChangeRequestError(409, "This request has no valid date. Reject it instead.")
        if new < _today():
            raise ChangeRequestError(409, f"The requested date ({fmt_long(new)}) has already passed. Reject it instead.")
        await db.execute(
            """UPDATE batches SET start_date = ?, end_date = ?, updated_at = CURRENT_TIMESTAMP
               WHERE id = ?""",
            (new.isoformat(), (new + timedelta(days=INTERNSHIP_DAYS)).isoformat(), ctx["batch_id"]),
        )
        await db.execute(
            "UPDATE enrollments SET reminders_paused_until = ? WHERE id = ?",
            (new.isoformat(), ctx["enrollment_id"]),
        )
        return f"Your start date is now {fmt_long(new)}. Your offer letter shows it, and reminders wait until then."

    if kind == "withdraw":
        await enrollment_service.drop_student(ctx["student_id"])
        await db.execute(
            "UPDATE students SET status = 'dropped', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (ctx["student_id"],),
        )
        return "You've left the internship. We've stopped all internship emails."

    if kind == "switch_track":
        nxt = await db.fetch_one(
            "SELECT COALESCE(MAX(batch_number), 0) + 1 AS n FROM batches WHERE domain = ?", (SWITCH_TO,)
        )
        await db.execute(
            """UPDATE batches SET domain = ?, batch_number = ?, updated_at = CURRENT_TIMESTAMP
               WHERE id = ?""",
            (SWITCH_TO, nxt["n"] if nxt else 1, ctx["batch_id"]),
        )
        await db.execute(
            "UPDATE students SET domain = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (SWITCH_TO, ctx["student_id"]),
        )
        return "You're now on DevOps. Week 1 is waiting in Tasks, and it needs no payment card."

    raise ChangeRequestError(400, "Unknown request.")


async def _student_info(row: dict) -> dict:
    info = await db.fetch_one(
        """SELECT s.first_name, s.last_name, s.email, COALESCE(b.domain, s.domain) AS domain
           FROM students s LEFT JOIN batches b ON b.id = ?
           WHERE s.id = ?""",
        (row["batch_id"], row["student_id"]),
    )
    return {**(dict(info) if info else {}), "student_id": row["student_id"], "batch_id": row["batch_id"]}


async def approve(request_id: int, admin_note: str | None = None) -> dict:
    """Re-check the rules, apply the change and mark the request approved."""
    row = await _claim(request_id)
    note = (admin_note or "").strip() or None
    try:
        ctx = await _context(row["student_id"])
        if not ctx or ctx["batch_id"] != row["batch_id"]:
            raise ChangeRequestError(409, "This internship has changed since the request. Reject it instead.")
        blocker = await _blocker(row["request_type"], ctx)
        if blocker:
            raise ChangeRequestError(409, f"Can't approve any more: {blocker} Reject it instead.")
        outcome = await _apply(row["request_type"], _payload(row), ctx)
    except Exception:
        await _release(request_id)
        raise
    await db.execute(
        """UPDATE change_requests
           SET status = 'approved', admin_note = ?, outcome = ?, resolved_at = CURRENT_TIMESTAMP
           WHERE id = ?""",
        (note, outcome, request_id),
    )
    logger.info("Change request #%s (%s) approved for student #%s", request_id, row["request_type"], row["student_id"])
    # Info is read after the change, so a track switch is emailed with the new track.
    return {"request_id": request_id, "status": "approved", "request_type": row["request_type"],
            "outcome": outcome, "admin_note": note, **(await _student_info(row))}


async def reject(request_id: int, admin_note: str | None = None) -> dict:
    row = await _claim(request_id)
    note = (admin_note or "").strip() or None
    await db.execute(
        """UPDATE change_requests
           SET status = 'rejected', admin_note = ?, resolved_at = CURRENT_TIMESTAMP
           WHERE id = ?""",
        (note, request_id),
    )
    logger.info("Change request #%s (%s) rejected for student #%s", request_id, row["request_type"], row["student_id"])
    return {"request_id": request_id, "status": "rejected", "request_type": row["request_type"],
            "outcome": None, "admin_note": note, **(await _student_info(row))}
