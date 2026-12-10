"""
SkillMe — Admin API Routes
Protected endpoints for student shortlisting/enrollment
and LinkedIn submission review. Requires X-Admin-Key header.
"""

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Query
from pydantic import BaseModel, Field
import logging
import asyncio
import time
from datetime import date, datetime
from typing import Literal
from middleware.auth import require_admin
from services.enrollment_service import enrollment_service
from services.submission_service import submission_service, SCORE_PER_APPROVAL
from services.urgent_request_service import urgent_request_service
from services.email_service import email_service, queue_emails, drain_outbox
from services import analytics_service, datafast_service, traffic_sources_service
from db.database import db
from config import settings

logger = logging.getLogger("skillme.admin")
router = APIRouter(prefix="/api/admin", tags=["admin"])


# ──────────────────────────────────────────────
# Request / Response Models
# ──────────────────────────────────────────────

# applied → shortlisted → enrolled → completed, or dropped at any point.
# rejected = "not accepted": an application turned down before enrollment (applied/shortlisted only).
STUDENT_STATUSES = ("applied", "shortlisted", "enrolled", "completed", "dropped", "rejected")
NOT_ACCEPTABLE_FROM = ("applied", "shortlisted")
STUDENTS_PAGE_SIZE = 15
STUDENTS_MAX_PAGE_SIZE = 100


class UpdateStudentStatusRequest(BaseModel):
    status: str = Field(..., description="New status: applied | shortlisted | enrolled | completed | dropped | rejected")


class StudentFilter(BaseModel):
    """Same filters as GET /students — lets a bulk action target 'everyone matching this view'."""
    status: str | None = None
    q: str | None = None
    country: str | None = None
    paid: bool | None = None


class BulkStudentStatusRequest(BaseModel):
    status: str = Field(..., description="Target status: shortlisted | enrolled | dropped")
    student_ids: list[int] | None = Field(None, description="Explicit students to update")
    filter: StudentFilter | None = Field(None, description="Or: every student matching these filters")


# Bulk actions and which current statuses each one applies to. Anything else is skipped, so
# "everyone matching" never re-processes students who are already in (or past) the target state.
BULK_STUDENT_SOURCES = {
    "shortlisted": ("applied",),
    "enrolled": ("applied", "shortlisted", "dropped"),
    "dropped": ("applied", "shortlisted", "enrolled", "completed"),
}
# Each enroll is several DB round-trips, so one request handles at most this many; the panel
# calls again until nothing is left.
BULK_STUDENTS_MAX = 100


class ReviewSubmissionRequest(BaseModel):
    admin_note: str | None = Field(None, max_length=500)


class BulkSubmissionRequest(BaseModel):
    submission_ids: list[int] = Field(..., min_length=1)
    admin_note: str | None = Field(None, max_length=500)


class SendAnnouncementRequest(BaseModel):
    status: str = Field("enrolled", description="Target student status filter (ignored if student_ids given)")
    student_ids: list[int] | None = Field(None, description="Explicit recipient list, overrides the status filter")


# Registry of one-off / recurring announcements admins can send from the panel.
# `fn` is the email_service method name — resolved dynamically at send time (not
# bound at import time) so it always dispatches through the current email_service.
ANNOUNCEMENTS = {
    "submission-flow-update": {
        "label": "Submission Flow Update (GitHub PRs → LinkedIn)",
        "fn": "send_submission_flow_update",
        "email_type": "submission_flow_update",
    },
}


# ──────────────────────────────────────────────
# Dashboard Stats
# ──────────────────────────────────────────────

@router.get("/stats", summary="Get admin dashboard stats")
async def get_stats(_: str = Depends(require_admin)):
    """Get aggregated stats for the admin dashboard (single round-trip)."""
    # One pass per table (students, submissions) instead of a COUNT subquery per number:
    # 23,884 -> 12,561 Turso rows read per load on production (10 Dec), identical values.
    # total_alumni / completed_total / eligible_unpaid come from the rollup below.
    row = await db.fetch_one(
        f"""SELECT
             st.total_students, st.pending_applications, st.shortlisted_students, st.enrolled_students,
             st.apps_today, st.apps_7d, st.apps_prev_7d,
             sb.pending_submissions, sb.subs_7d, sb.subs_prev_7d, sb.approved_30d, sb.rejected_30d,
             sb.oldest_pending_days,
             (SELECT COUNT(*) FROM urgent_requests WHERE status = 'pending') AS pending_urgent_requests,
             (SELECT COUNT(*) FROM change_requests
                WHERE status IN ('pending', 'processing')) AS pending_change_requests,
             (SELECT COUNT(*) FROM enrollments
                WHERE datetime(joined_at) >= datetime('now', '-7 days')) AS enrolled_7d,
             (SELECT COUNT(DISTINCT e) FROM (
                SELECT lower(email) AS e FROM otp_tokens
                  WHERE used = 1 AND datetime(created_at) >= datetime('now', '-7 days')
                UNION
                SELECT lower(s.email) FROM submissions sub JOIN students s ON s.id = sub.student_id
                  WHERE datetime(sub.submitted_at) >= datetime('now', '-7 days')
             )) AS active_7d
           FROM
             (SELECT
                SUM(COALESCE(is_test, 0) = 0) AS total_students,
                SUM(status = 'applied') AS pending_applications,
                SUM(status = 'shortlisted') AS shortlisted_students,
                SUM(status = 'enrolled') AS enrolled_students,
                -- "Today" is the IST calendar day (created_at is UTC): from IST midnight, in UTC.
                SUM(COALESCE(is_test, 0) = 0 AND created_at >= {IST_TODAY_START_UTC_SQL}) AS apps_today,
                SUM(COALESCE(is_test, 0) = 0 AND created_at >= datetime('now', '-7 days')) AS apps_7d,
                SUM(COALESCE(is_test, 0) = 0 AND created_at >= datetime('now', '-14 days')
                    AND created_at < datetime('now', '-7 days')) AS apps_prev_7d
              FROM students) st,
             (SELECT
                SUM(status = 'pending') AS pending_submissions,
                SUM(datetime(submitted_at) >= datetime('now', '-7 days')) AS subs_7d,
                SUM(datetime(submitted_at) >= datetime('now', '-14 days')
                    AND datetime(submitted_at) < datetime('now', '-7 days')) AS subs_prev_7d,
                SUM(status = 'approved' AND datetime(reviewed_at) >= datetime('now', '-30 days')) AS approved_30d,
                SUM(status = 'rejected' AND datetime(reviewed_at) >= datetime('now', '-30 days')) AS rejected_30d,
                julianday('now') - julianday(MIN(CASE WHEN status = 'pending'
                    THEN datetime(submitted_at) END)) AS oldest_pending_days
              FROM submissions) sb"""
    ) or {}
    keys = ("total_students", "pending_applications", "shortlisted_students", "enrolled_students",
            "total_alumni", "pending_submissions", "pending_urgent_requests", "pending_change_requests",
            "apps_today", "apps_7d", "apps_prev_7d", "active_7d", "eligible_unpaid",
            "subs_7d", "subs_prev_7d", "enrolled_7d", "approved_30d", "rejected_30d", "completed_total")
    out = {k: row.get(k) or 0 for k in keys}
    # Completed / eligible-unpaid / paying students come from the shared per-student rollup so the
    # Overview page and the Analytics page can never show different numbers for the same metric.
    _, students = await _dataset()
    now = datetime.utcnow()
    real = analytics_service.apply_filters(students)
    ov = analytics_service.overview(real, now)
    out["completed_total"] = ov["completed"]
    out["applicants"] = ov["applicants"]
    out["enrolled_total"] = ov["enrolled"]
    out["revenue_rupees"] = ov["revenue_rupees"]
    out["revenue_30d_rupees"] = ov["revenue_30d_rupees"]
    out["revenue_prev_30d_rupees"] = ov["revenue_prev_30d_rupees"]
    out["paying_30d"] = ov["paying_30d"]
    out["completion_rate"] = _pct(ov["completed"], ov["enrolled"])
    out["paid_rate_of_enrolled"] = _pct(ov["paying_students"], ov["enrolled"])
    out["geo"] = analytics_service.geography_section(real, now)
    out["eligible_unpaid"] = ov["eligible_unpaid"]
    out["total_alumni"] = ov["paying_students"]
    reviewed = out["approved_30d"] + out["rejected_30d"]
    out["approval_rate_30d"] = _pct(out["approved_30d"], reviewed)
    oldest = row.get("oldest_pending_days")
    out["oldest_pending_days"] = round(max(0.0, oldest), 1) if oldest is not None else None
    return out


@router.get("/badges", summary="Only the nav badge counts (cheap, indexed)")
async def get_badges(_: str = Depends(require_admin)):
    """The panel used to re-run the whole /stats after every approve/reject/enrol just to refresh
    the sidebar badges, and each admin write empties the read cache, so every click cost a full
    /stats (~12,700 rows). These four counts are the same definitions as /stats, each answered from
    an index on status, so only the matching rows are read."""
    row = await db.fetch_one(
        """SELECT
             (SELECT COUNT(*) FROM students WHERE status = 'applied') AS pending_applications,
             (SELECT COUNT(*) FROM submissions WHERE status = 'pending') AS pending_submissions,
             (SELECT COUNT(*) FROM urgent_requests WHERE status = 'pending') AS pending_urgent_requests,
             (SELECT COUNT(*) FROM change_requests
                WHERE status IN ('pending', 'processing')) AS pending_change_requests"""
    ) or {}
    return {k: row.get(k) or 0 for k in ("pending_applications", "pending_submissions",
                                         "pending_urgent_requests", "pending_change_requests")}


# ──────────────────────────────────────────────
# Enrollment
# ──────────────────────────────────────────────

async def _queue_email(background_tasks: BackgroundTasks | None, send, **kwargs) -> None:
    """Store a lifecycle email in the durable outbox before the response goes out, then make sure
    the outbox is drained right after it. Stored emails survive a restart (see drain_outbox)."""
    try:
        with queue_emails():
            await send(**kwargs)
    except Exception as e:
        logger.error(f"Could not queue {getattr(send, '__name__', 'email')} for {kwargs.get('email')}: {e}",
                     exc_info=True)
    if background_tasks is not None and not any(t.func is drain_outbox for t in background_tasks.tasks):
        background_tasks.add_task(drain_outbox)


async def _enroll_and_notify(student_id: int, background_tasks: BackgroundTasks) -> dict:
    """Enroll a student and queue the offer letter. Raises ValueError on invalid state."""
    result = await enrollment_service.enroll_student(student_id)
    student = await db.fetch_one(
        "SELECT first_name, last_name, email FROM students WHERE id = ?", (student_id,)
    )
    if student:
        await _queue_email(
            background_tasks,
            email_service.send_offer_letter,
            first_name=student["first_name"],
            last_name=student["last_name"],
            email=student["email"],
            domain=result["domain"],
            student_id=student_id,
        )
    from services.activation_events import track_enrollment  # additive, never raises
    await track_enrollment(student_id, result.get("batch_id"))
    return result


@router.post("/students/{student_id}/enroll", summary="Enroll a student")
async def enroll_student_endpoint(
    student_id: int,
    background_tasks: BackgroundTasks,
    _: str = Depends(require_admin),
):
    """Enrolls a student (applied, shortlisted or previously dropped) and sends the offer letter."""
    try:
        result = await _enroll_and_notify(student_id, background_tasks)
        return {"status": "enrolled", **result}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error enrolling student {student_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to enroll student: {str(e)}")


# ──────────────────────────────────────────────
# Student Management
# ──────────────────────────────────────────────

# Correlated subquery returning the student's current enrollment reference
# (same ordering as enrollment_service.get_current_enrollment). Needed by the
# admin "Certificate" action; never rendered.
_CURRENT_BATCH_ID_SUBQUERY = """(
    SELECT e.batch_id FROM enrollments e
    WHERE e.student_id = s.id
    ORDER BY CASE WHEN e.status = 'dropped' THEN 1 ELSE 0 END,
             EXISTS (SELECT 1 FROM payments pay WHERE pay.student_id = e.student_id
                     AND pay.batch_id = e.batch_id AND pay.status = 'paid') DESC,
             EXISTS (SELECT 1 FROM certificates c WHERE c.student_id = e.student_id
                     AND c.batch_id = e.batch_id) DESC,
             (SELECT COUNT(*) FROM progress p WHERE p.student_id = e.student_id
                     AND p.batch_id = e.batch_id AND p.issues_completed > 0) DESC,
             e.id DESC
    LIMIT 1
)"""


@router.get("/name-changes", summary="History of students changing their name")
async def list_name_changes(
    q: str | None = None,
    page: int = 1,
    limit: int = STUDENTS_PAGE_SIZE,
    _: str = Depends(require_admin),
):
    """Every name change, newest first: old → new name, which change it was (of 2),
    the person's current name and whether their name is now locked by a payment.
    `q` searches email and old/new names."""
    from services.name_change_service import list_changes
    limit = max(1, min(limit, STUDENTS_MAX_PAGE_SIZE))
    return await list_changes((q or "").strip() or None, max(1, page), limit)


_PAID_EXISTS = "EXISTS (SELECT 1 FROM payments p WHERE p.student_id = s.id AND p.status = 'paid')"


def _student_conditions(status: str | None, q: str | None, country: str | None,
                        paid: bool | None) -> tuple[list[str], list]:
    """WHERE conditions (over `students s`) shared by the student list and bulk actions."""
    conditions: list[str] = []
    params: list = []
    if status:
        conditions.append("s.status = ?")
        params.append(status)
    if country:
        conditions.append("s.country = ?")
        params.append(country.strip().upper())
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        conditions.append(
            "(LOWER(s.first_name || ' ' || s.last_name) LIKE ? OR LOWER(s.email) LIKE ?"
            " OR LOWER(COALESCE(s.college, '')) LIKE ? OR LOWER(COALESCE(s.domain, '')) LIKE ?)"
        )
        params.extend([like, like, like, like])
    if paid is True:
        conditions.append(_PAID_EXISTS)
    elif paid is False:
        conditions.append(f"NOT {_PAID_EXISTS}")
    return conditions, params


# Everything one student card in the panel shows. Every subquery is an indexed lookup for that
# one student, so the rows read grow with the page size, not with the table.
_STUDENT_CARD_SELECT = f"""SELECT s.id, s.first_name, s.last_name, s.email, s.phone, s.country, s.github_username,
           s.linkedin_url, s.college, s.year_of_study, s.domain, s.status,
           s.quiz_score, s.quiz_total, s.created_at, s.updated_at,
           (SELECT group_concat(o.domain, ', ') FROM students o
             WHERE lower(o.email) = lower(s.email) AND o.id != s.id) AS other_domains,
           {_CURRENT_BATCH_ID_SUBQUERY} AS batch_id,
           CASE WHEN {_PAID_EXISTS} THEN 1 ELSE 0 END AS has_paid,
           (SELECT p.updated_at FROM payments p
             WHERE p.student_id = s.id AND p.status = 'paid'
             ORDER BY p.updated_at DESC LIMIT 1) AS paid_at,
           -- For the progress dots on each student card
           (SELECT group_concat(DISTINCT sub.week) FROM submissions sub
             WHERE sub.student_id = s.id AND sub.status = 'approved') AS weeks_approved,
           (SELECT group_concat(DISTINCT sub.week) FROM submissions sub
             WHERE sub.student_id = s.id AND sub.status = 'pending') AS weeks_pending
    FROM students s"""


@router.get("/students", summary="List students (server-side paginated)")
async def list_students(
    status: str | None = None,
    q: str | None = None,
    paid: bool | None = None,
    country: str | None = None,
    page: int | None = None,
    limit: int = STUDENTS_PAGE_SIZE,
    offset: int = 0,
    known_total: int | None = None,
    after_created_at: str | None = None,
    after_id: int | None = None,
    before_created_at: str | None = None,
    before_id: int | None = None,
    _: str = Depends(require_admin),
):
    """
    List students, newest first, `limit` (default 15) per page.
    - status: applied | shortlisted | enrolled | completed | dropped | rejected
    - q:      case-insensitive search over name, email, college and domain
    - paid:   true → alumni (have a paid certificate), false → everyone else
    - page:   1-based page number (takes precedence over offset)
    - known_total: the total the panel already has for these filters, sent when only the page
      changes. Skips the COUNT(*), which reads every matching student.
    - after_created_at + after_id: Next. The students right after the last card on screen.
    - before_created_at + before_id: Prev. The students right before the first card on screen.
    `has_more` says whether there is a next page.
    """
    limit = max(1, min(limit, STUDENTS_MAX_PAGE_SIZE))
    if page is not None:
        offset = (max(1, page) - 1) * limit
    offset = max(0, offset)
    if known_total is not None and known_total < 0:
        known_total = None

    conditions, params = _student_conditions(status, q, country, paid)
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    # How the page is found. Every way walks idx_students_created (idx_students_status_created
    # with a status filter) and runs the per-card subqueries only for the rows it returns:
    # - Prev/Next start right next to a card already on screen (keyset), so they read one page
    #   however deep the list is, and never skip or repeat anyone when new students apply.
    # - A jumped-to page steps over every row before it (OFFSET). Past the middle it counts from
    #   the oldest end instead, so a jump never steps over more than half the list.
    page_where, page_params, order = where, list(params), "DESC"
    page_limit, page_offset = limit + 1, offset  # one extra row → has_more without a count
    mode = "offset"
    if after_created_at is not None and after_id is not None:
        mode = "after"
        page_where = f"WHERE {' AND '.join([*conditions, '(s.created_at, s.id) < (?, ?)'])}"
        page_params += [after_created_at, after_id]
        page_offset = 0
    elif before_created_at is not None and before_id is not None:
        mode, order = "before", "ASC"
        page_where = f"WHERE {' AND '.join([*conditions, '(s.created_at, s.id) > (?, ?)'])}"
        page_params += [before_created_at, before_id]
        page_limit, page_offset = limit, 0
    elif known_total:
        end = min(known_total, offset + limit)
        if end > offset and known_total - end < offset:
            mode, order = "from_end", "ASC"
            page_limit, page_offset = end - offset, known_total - end

    page_query = (
        f"""{_STUDENT_CARD_SELECT}
            {page_where}
            ORDER BY s.created_at {order}, s.id {order}
            LIMIT ? OFFSET ?""",
        (*page_params, page_limit, page_offset),
    )
    count_query = (f"SELECT COUNT(*) AS count FROM students s {where}", tuple(params))

    def _total(count_rows) -> int:
        row = count_rows[0] if count_rows else None
        return int(row["count"]) if row and row["count"] is not None else 0

    counted = known_total is None
    if counted:
        students, count_rows = await db.fetch_batch([page_query, count_query])
        total = _total(count_rows)
    else:
        students = await db.fetch_all(*page_query)
        total = known_total
        if mode == "from_end" and len(students) < page_limit:
            # The total the panel sent is too high (students deleted since): recount and read
            # this page newest first instead. Rare, and still one round trip.
            mode, counted = "offset", True
            students, count_rows = await db.fetch_batch([(
                f"""{_STUDENT_CARD_SELECT}
                    {where}
                    ORDER BY s.created_at DESC, s.id DESC
                    LIMIT ? OFFSET ?""",
                (*params, limit + 1, offset),
            ), count_query])
            total = _total(count_rows)

    if mode in ("before", "from_end"):
        students.reverse()
        has_more = mode == "before" or page_offset > 0  # Prev: the page we came from is next
    else:
        has_more = len(students) > limit
        students = students[:limit]
        if not counted:  # the panel's total can be behind (new applications); never contradict the page
            total = max(total, offset + len(students) + (1 if has_more else 0))
    await _tag_multiple_tries(students, "id")

    return {
        "students": students,
        "count": len(students),
        "has_more": has_more,
        "total": total,
        "limit": limit,
        "offset": offset,
        "page": offset // limit + 1,
        "total_pages": max(1, -(-total // limit)),
    }


@router.get("/students/status-counts", summary="How many students match the filters, per status")
async def student_status_counts(
    status: str | None = None,
    q: str | None = None,
    paid: bool | None = None,
    country: str | None = None,
    _: str = Depends(require_admin),
):
    """Counts per status for everyone matching the same filters as GET /students, plus how many
    each bulk action would apply to. Lets the panel show only the bulk actions that make sense
    for a "select all matching" selection, with real numbers, without loading every row."""
    conditions, params = _student_conditions(status, q, country, paid)
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    rows = await db.fetch_all(
        f"SELECT s.status AS status, COUNT(*) AS count FROM students s {where} GROUP BY s.status",
        tuple(params),
    )
    by_status = {r["status"]: int(r["count"] or 0) for r in rows}
    return {
        "total": sum(by_status.values()),
        "by_status": by_status,
        "eligible": {
            action: sum(by_status.get(src, 0) for src in sources)
            for action, sources in BULK_STUDENT_SOURCES.items()
        },
    }


# ──────────────────────────────────────────────
# Multiple tries: one person, several emails
# ──────────────────────────────────────────────

async def _tag_multiple_tries(rows: list[dict], id_key: str) -> None:
    """Set row["multiple_tries"] for the "🔁" tag on cards. Comes from the in-memory index, so it
    adds no per-row reads; if the index can't load, the list still loads without the tag."""
    from services import multiple_tries_service as mt
    try:
        flagged = await mt.flagged_ids()
    except Exception as e:
        logger.warning(f"Multiple-tries tag skipped: {e}")
        return
    for r in rows:
        r["multiple_tries"] = r.get(id_key) in flagged


MULTIPLE_TRIES_PAGE_SIZE = 10
MULTIPLE_TRIES_MAX_PAGE_SIZE = 50
# The Multiple tries views show only people who also did the work: task submissions across all
# their accounts, counted together. `min_submissions=0` lists every matched group.
MULTIPLE_TRIES_MIN_SUBMISSIONS = 2


async def _submission_tallies(ids: list[int]) -> dict[int, dict]:
    """{student_id: {"submitted", "approved", "pending", "rejected"}} for students with any
    submission. One GROUP BY per 500 ids on idx_submissions_student, so it reads only these
    students' submissions."""
    tallies: dict[int, dict] = {}
    for i in range(0, len(ids), 500):  # stay well under SQLite's bound-parameter limit
        chunk = ids[i:i + 500]
        rows = await db.fetch_all(
            f"""SELECT student_id, status, COUNT(*) AS n FROM submissions
                WHERE student_id IN ({','.join('?' * len(chunk))}) GROUP BY student_id, status""",
            tuple(chunk),
        )
        for r in rows:
            t = tallies.setdefault(r["student_id"], {"submitted": 0, "approved": 0, "pending": 0, "rejected": 0})
            n = int(r["n"] or 0)
            t["submitted"] += n
            if r["status"] in t:
                t[r["status"]] += n
    return tallies


async def _active_groups(force: bool, min_submissions: int) -> tuple[list[dict], dict[int, dict]]:
    """Matched groups whose accounts together sent at least `min_submissions` tasks, plus the
    per-account tallies."""
    from services import multiple_tries_service as mt
    groups = await mt.get_groups(force=force)
    tallies = await _submission_tallies([sid for g in groups for sid in g["ids"]])
    if min_submissions <= 0:
        return groups, tallies
    kept = [g for g in groups
            if sum(tallies.get(i, {}).get("submitted", 0) for i in g["ids"]) >= min_submissions]
    return kept, tallies


_NO_TASKS = {"submitted": 0, "approved": 0, "pending": 0, "rejected": 0}


def _members(group: dict, people: dict[int, dict], tallies: dict[int, dict]) -> list[dict]:
    return [{**people[i], "tasks": tallies.get(i, _NO_TASKS), "matched_on": group["matched"].get(i, [])}
            for i in group["ids"] if i in people]


async def _people(ids: list[int]) -> dict[int, dict]:
    """Only what the Multiple tries cards show: who, which email, where they stand."""
    if not ids:
        return {}
    rows = await db.fetch_all(
        f"""SELECT id, first_name, last_name, email, domain, status, created_at FROM students
            WHERE id IN ({','.join('?' * len(ids))})""",
        tuple(ids),
    )
    return {r["id"]: r for r in rows}


def _group_tasks(members: list[dict]) -> dict:
    return {k: sum(m["tasks"][k] for m in members) for k in _NO_TASKS}


@router.get("/multiple-tries", summary="People who applied again under a different email")
async def list_multiple_tries(
    page: int = 1,
    limit: int = MULTIPLE_TRIES_PAGE_SIZE,
    fresh: bool = False,
    min_submissions: int = MULTIPLE_TRIES_MIN_SUBMISSIONS,
    _: str = Depends(require_admin),
):
    """
    People who applied under two or more emails (sharing a phone number, LinkedIn profile or full
    name) and sent at least `min_submissions` tasks across those accounts, newest attempt first,
    `limit` per page. Each member carries name, email, track, status, applied date, task tallies
    and `matched_on` (phone | linkedin | name_college | name). Matching runs on an in-memory index
    (see services/multiple_tries_service.py), so a page view reads only the students on that page
    plus the flagged people's submission counts. `fresh=true` rescans the students table first.
    """
    limit = max(1, min(limit, MULTIPLE_TRIES_MAX_PAGE_SIZE))
    groups, tallies = await _active_groups(fresh, min_submissions)
    total = len(groups)
    total_pages = max(1, -(-total // limit))
    page = max(1, min(page, total_pages))
    chunk = groups[(page - 1) * limit: page * limit]
    people = await _people([sid for g in chunk for sid in g["ids"]])

    out = []
    for g in chunk:
        members = _members(g, people, tallies)
        emails = {(m["email"] or "").strip().lower() for m in members}
        # The index can lag behind an email change or a delete; never show a "group" of one person.
        if len(emails) >= 2:
            out.append({"reasons": g["reasons"], "emails": len(emails), "members": members,
                        "tasks": _group_tasks(members)})
    return {
        "groups": out,
        "total": total,
        "people": sum(len(g["ids"]) for g in groups),
        "limit": limit,
        "page": page,
        "total_pages": total_pages,
    }


@router.get("/multiple-tries/summary", summary="How many multiple-try groups there are")
async def multiple_tries_summary(
    min_submissions: int = MULTIPLE_TRIES_MIN_SUBMISSIONS,
    _: str = Depends(require_admin),
):
    """Counts only, for the chip on the Students page: the same people the view lists."""
    groups, _tallies = await _active_groups(False, min_submissions)
    return {"groups": len(groups), "people": sum(len(g["ids"]) for g in groups)}


@router.get("/multiple-tries/submissions", summary="Submissions from people with multiple tries")
async def multiple_tries_submissions(
    status: str | None = None,
    fresh: bool = False,
    min_submissions: int = MULTIPLE_TRIES_MIN_SUBMISSIONS,
    _: str = Depends(require_admin),
):
    """
    Task submissions from people who applied under two or more emails and sent at least
    `min_submissions` tasks across them, grouped by person, so a review can see the same person
    submitting from two accounts. `status` (pending | approved | rejected) filters the
    submissions shown, not who qualifies; groups with nothing left after it are dropped.
    """
    groups, tallies = await _active_groups(fresh, min_submissions)
    group_of = {sid: gi for gi, g in enumerate(groups) for sid in g["ids"]}

    subs: list[dict] = []
    ids = list(group_of)
    for i in range(0, len(ids), 500):  # stay well under SQLite's bound-parameter limit
        subs += await submission_service.list_submissions(status=status or None, student_ids=ids[i:i + 500])
    subs.sort(key=lambda r: str(r.get("submitted_at") or ""))

    by_group: dict[int, list[dict]] = {}
    for sub in subs:
        by_group.setdefault(group_of[sub["student_id"]], []).append(sub)

    people = await _people([sid for gi in by_group for sid in groups[gi]["ids"]])

    # Groups whose newest submission is newest come first.
    order = sorted(by_group, key=lambda gi: str(by_group[gi][-1].get("submitted_at") or ""), reverse=True)
    out = []
    for gi in order:
        members = _members(groups[gi], people, tallies)
        out.append({"reasons": groups[gi]["reasons"], "members": members,
                    "tasks": _group_tasks(members), "submissions": by_group[gi]})
    return {"groups": out, "count": len(subs)}


@router.get("/students/{student_id}", summary="Get student details")
async def get_student(student_id: int, _: str = Depends(require_admin)):
    """Get a specific student with their enrollment and progress info."""
    student = await db.fetch_one("SELECT * FROM students WHERE id = ?", (student_id,))
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")

    return {
        "student": student,
        "enrollment": await enrollment_service.get_current_enrollment(student_id),
        "progress": await enrollment_service.get_student_progress(student_id),
    }


@router.patch("/students/{student_id}/status", summary="Update student status")
async def update_student_status(
    student_id: int, req: UpdateStudentStatusRequest,
    background_tasks: BackgroundTasks,
    _: str = Depends(require_admin)
):
    """Update a student's application status and send lifecycle emails."""
    new_status = (req.status or "").strip().lower()
    if new_status not in STUDENT_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status '{req.status}'. Allowed: {', '.join(STUDENT_STATUSES)}",
        )

    student = await db.fetch_one(
        "SELECT id, first_name, last_name, email, domain, status FROM students WHERE id = ?",
        (student_id,)
    )
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    return await _apply_student_status(student, new_status, background_tasks)


@router.post("/students/bulk-status", summary="Shortlist, enroll or drop many students at once")
async def bulk_update_student_status(
    req: BulkStudentStatusRequest,
    background_tasks: BackgroundTasks,
    _: str = Depends(require_admin),
):
    """
    Apply one action to many students — each goes through the same path as the single-student
    action (same emails, same enrollment rules). Target either `student_ids` or every student
    matching `filter`. Students not in a valid starting state for the action are skipped.
    At most BULK_STUDENTS_MAX are handled per call; `remaining` says how many still match.
    """
    new_status = _validate_bulk_student_request(req)
    if req.student_ids and len(set(req.student_ids)) > BULK_STUDENTS_MAX:
        raise HTTPException(status_code=400, detail=f"At most {BULK_STUDENTS_MAX} students per request.")
    return await _bulk_status_round(new_status, req.student_ids, req.filter, background_tasks)


def _validate_bulk_student_request(req: BulkStudentStatusRequest) -> str:
    new_status = (req.status or "").strip().lower()
    if new_status not in BULK_STUDENT_SOURCES:
        raise HTTPException(
            status_code=400,
            detail=f"Bulk action must be one of: {', '.join(BULK_STUDENT_SOURCES)}",
        )
    if bool(req.student_ids) == bool(req.filter):
        raise HTTPException(status_code=400, detail="Send either student_ids or filter (exactly one).")
    return new_status


def _bulk_filter_where(f: StudentFilter, sources: tuple) -> tuple[str, list]:
    """WHERE clause for 'every eligible student matching this view'."""
    conditions, params = _student_conditions(
        (f.status or "").strip().lower() or None, f.q, f.country, f.paid
    )
    conditions.append(f"s.status IN ({','.join('?' * len(sources))})")
    params.extend(sources)
    return " AND ".join(conditions), params


async def _bulk_status_round(new_status: str, student_ids: list[int] | None, f: StudentFilter | None,
                             background_tasks: BackgroundTasks | None) -> dict:
    """One round of a bulk student action: at most BULK_STUDENTS_MAX students. Each one's email
    is stored in the outbox as soon as that student is updated (see _apply_student_status)."""
    sources = BULK_STUDENT_SOURCES[new_status]
    cols = "s.id, s.first_name, s.last_name, s.email, s.domain, s.status"
    skipped: list[dict] = []
    if student_ids:
        ids = list(dict.fromkeys(student_ids))  # de-dupe, keep order
        marks = ",".join("?" * len(ids))
        rows = await db.fetch_all(f"SELECT {cols} FROM students s WHERE s.id IN ({marks})", tuple(ids))
        by_id = {r["id"]: r for r in rows}
        targets = []
        for sid in ids:
            row = by_id.get(sid)
            if not row:
                skipped.append({"student_id": sid, "reason": "not found"})
            elif row["status"] not in sources:
                skipped.append({"student_id": sid, "reason": f"already {row['status']}"})
            else:
                targets.append(row)
        remaining = 0
    else:
        where, params = _bulk_filter_where(f, sources)
        # Oldest applicants first, so a capped run is first-come-first-served.
        targets, count_rows = await db.fetch_batch([
            (f"SELECT {cols} FROM students s WHERE {where} ORDER BY s.created_at ASC, s.id ASC LIMIT ?",
             (*params, BULK_STUDENTS_MAX)),
            (f"SELECT COUNT(*) AS count FROM students s WHERE {where}", tuple(params)),
        ])
        total = int(count_rows[0]["count"] or 0) if count_rows else 0
        remaining = max(0, total - len(targets))

    updated: list[int] = []
    failed: list[dict] = []
    for student in targets:
        try:
            await _apply_student_status(student, new_status, background_tasks)
            updated.append(student["id"])
        except HTTPException as e:
            failed.append({"student_id": student["id"], "error": e.detail})
        except Exception as e:  # one bad row must not abort the rest of the batch
            logger.error(f"Bulk {new_status} failed for student {student['id']}: {e}", exc_info=True)
            failed.append({"student_id": student["id"], "error": "internal error"})

    logger.info(f"Bulk {new_status}: {len(updated)} updated, {len(skipped)} skipped, {len(failed)} failed")
    return {
        "status": new_status,
        "updated": len(updated),
        "updated_ids": updated,
        "skipped": skipped,
        "failed": failed,
        "remaining": remaining,
    }


async def _apply_student_status(student: dict, new_status: str, background_tasks: BackgroundTasks) -> dict:
    """Move one student to `new_status` (already validated) and queue lifecycle emails.
    `student` needs id, first_name, last_name, email, domain, status. Raises HTTPException."""
    if new_status == "rejected":
        return await _not_accept(student, background_tasks)
    student_id = student["id"]
    active = await enrollment_service.get_current_enrollment(student_id, include_dropped=False)

    # "enrolled" must go through the enrollment flow so the student actually gets an
    # enrollment (tasks, submissions, certificate) — never just a bare status flip.
    if new_status == "enrolled" and not active:
        try:
            await _enroll_and_notify(student_id, background_tasks)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {"status": "updated", "student_id": student_id, "new_status": "enrolled"}

    if new_status in ("applied", "shortlisted") and active:
        raise HTTPException(
            status_code=400,
            detail="Student is already enrolled. Drop them first if you need to move them back.",
        )

    # "Not accepted" is only reversed by enrolling (the Enroll button). A page opened before the
    # decision must not quietly move it to shortlisted/applied/dropped and send a contradicting
    # email, so the change is conditional and atomic, like _not_accept.
    changed = await db.execute_count(
        "UPDATE students SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND status != 'rejected'",
        (new_status, student_id),
    )
    if not changed:
        raise HTTPException(
            status_code=409,
            detail="This application was marked not accepted. To reverse that, enroll the student; "
                   "otherwise refresh the page.",
        )

    if new_status == "shortlisted" and student["status"] != "shortlisted":
        await _queue_email(
            background_tasks,
            email_service.send_shortlist_notification,
            first_name=student["first_name"],
            last_name=student["last_name"],
            email=student["email"],
            domain=student.get("domain") or "open-source",
        )
    elif new_status == "dropped":
        dropped = await enrollment_service.drop_student(student_id)
        if dropped:
            logger.info(f"Dropped student {student_id} ({dropped} enrollment(s) deactivated)")

    return {"status": "updated", "student_id": student_id, "new_status": new_status}


async def _not_accept(student: dict, background_tasks: BackgroundTasks) -> dict:
    """Turn down an application that is still under review, and email the applicant once.

    One conditional UPDATE does the check and the change together, so it is safe against races:
    if two admins click at once, or the student is enrolled a moment earlier, only a request that
    really moved the row from applied/shortlisted to rejected sends the email."""
    student_id = student["id"]
    changed = await db.execute_count(
        f"""UPDATE students SET status = 'rejected', updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND status IN ({','.join('?' * len(NOT_ACCEPTABLE_FROM))})
              AND NOT EXISTS (SELECT 1 FROM enrollments e
                              WHERE e.student_id = students.id AND e.status != 'dropped')""",
        (student_id, *NOT_ACCEPTABLE_FROM),
    )
    if not changed:
        now = await db.fetch_one("SELECT status FROM students WHERE id = ?", (student_id,))
        current = (now or {}).get("status")
        if current == "rejected":  # already not accepted (a double click, another admin): no second email
            return {"status": "updated", "student_id": student_id, "new_status": "rejected", "already": True}
        raise HTTPException(
            status_code=409,
            detail="Only an application still under review (applied or shortlisted) can be marked not accepted. "
                   f"This student is now {current or 'gone'}; refresh the page.",
        )
    await _queue_email(
        background_tasks,
        email_service.send_application_rejected,
        first_name=student["first_name"],
        last_name=student["last_name"],
        email=student["email"],
        domain=student.get("domain") or "open-source",
        student_id=student_id,
    )
    return {"status": "updated", "student_id": student_id, "new_status": "rejected"}


@router.delete("/students/{student_id}", summary="Delete student and all associated records")
async def delete_student(student_id: int, force: bool = False, _: str = Depends(require_admin)):
    """
    Permanently delete a student and all their associated records from the database:
    - Submissions, weekly progress, certificates, payment records, enrollments,
      urgent requests, referral codes & conversions, OTP login tokens and email logs.

    After deletion, when this user returns they will act as a completely new user.
    """
    student = await db.fetch_one("SELECT * FROM students WHERE id = ?", (student_id,))
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")

    email = student["email"]

    # Revenue history is not deleted by accident: a student with a real (non-test) paid payment or an
    # issued certificate needs an explicit ?force=true. Test accounts / test payments never block.
    if not force:
        kept = await db.fetch_one(
            f"""SELECT (SELECT COUNT(*) FROM payments WHERE student_id = ? AND status = 'paid' AND {REAL_PAYMENT_SQL}) AS paid,
                       (SELECT COUNT(*) FROM certificates WHERE student_id = ?) AS certs""",
            (student_id, student_id),
        )
        if kept and not student.get("is_test") and ((kept["paid"] or 0) or (kept["certs"] or 0)):
            raise HTTPException(
                status_code=409,
                detail=f"Student #{student_id} has {kept['paid']} paid payment(s) and {kept['certs']} certificate(s). "
                       "Deleting erases that revenue history. Re-send with ?force=true if you are sure.",
            )

    try:
        enrolled = await db.fetch_all(
            "SELECT batch_id FROM enrollments WHERE student_id = ?", (student_id,)
        )
        batch_ids = {row["batch_id"] for row in enrolled}

        await db.execute("DELETE FROM submissions WHERE student_id = ?", (student_id,))
        await db.execute("DELETE FROM progress WHERE student_id = ?", (student_id,))
        await db.execute("DELETE FROM certificates WHERE student_id = ?", (student_id,))
        await db.execute("DELETE FROM payments WHERE student_id = ?", (student_id,))
        await db.execute("DELETE FROM urgent_requests WHERE student_id = ?", (student_id,))
        await db.execute("DELETE FROM change_requests WHERE student_id = ?", (student_id,))
        await db.execute("DELETE FROM enrollments WHERE student_id = ?", (student_id,))
        await db.execute("DELETE FROM referral_codes WHERE student_id = ?", (student_id,))
        await db.execute(
            "DELETE FROM referral_conversions WHERE referrer_student_id = ? OR referred_student_id = ? OR LOWER(referred_email) = LOWER(?)",
            (student_id, student_id, email),
        )
        await db.execute("DELETE FROM email_logs WHERE student_id = ? OR LOWER(recipient_email) = LOWER(?)", (student_id, email))
        await db.execute("DELETE FROM otp_tokens WHERE LOWER(email) = LOWER(?)", (email,))

        # Remove the student's private enrollment rows once nothing else references them
        for b_id in batch_ids:
            refs = await db.fetch_one(
                """SELECT (SELECT COUNT(*) FROM enrollments WHERE batch_id = ?)
                        + (SELECT COUNT(*) FROM certificates WHERE batch_id = ?)
                        + (SELECT COUNT(*) FROM payments WHERE batch_id = ?) AS refs""",
                (b_id, b_id, b_id),
            )
            if not refs or refs["refs"] == 0:
                await db.execute("DELETE FROM progress WHERE batch_id = ?", (b_id,))
                await db.execute("DELETE FROM submissions WHERE batch_id = ?", (b_id,))
                await db.execute("DELETE FROM urgent_requests WHERE batch_id = ?", (b_id,))
                await db.execute("DELETE FROM change_requests WHERE batch_id = ?", (b_id,))
                await db.execute("UPDATE email_logs SET batch_id = NULL WHERE batch_id = ?", (b_id,))
                await db.execute("DELETE FROM batches WHERE id = ?", (b_id,))

        try:
            await db.execute("DELETE FROM monitor_alerts WHERE student_id = ? OR LOWER(student_email) = LOWER(?)", (student_id, email))
            await db.execute("DELETE FROM frontend_errors WHERE LOWER(student_email) = LOWER(?)", (email,))
        except Exception:
            pass

        await db.execute("DELETE FROM students WHERE id = ?", (student_id,))
        from services import multiple_tries_service
        multiple_tries_service.forget(student_id)
        # Name-change history is per person (email): drop it once their last application is gone.
        await db.execute(
            "DELETE FROM name_changes WHERE email = LOWER(?) AND NOT EXISTS (SELECT 1 FROM students WHERE LOWER(email) = LOWER(?))",
            (email, email),
        )

        _invalidate_analytics()
        logger.info(f"Admin permanently deleted student #{student_id} ({student['first_name']} {student['last_name']} - {email})")
        return {
            "status": "deleted",
            "student_id": student_id,
            "email": email,
            "message": f"Student #{student_id} ({email}) has been completely wiped from the database. When they return, they will be treated as a brand-new user."
        }
    except Exception as e:
        logger.error(f"Failed to delete student {student_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Database error while deleting student: {str(e)}")


# ──────────────────────────────────────────────
# LinkedIn Submission Review Queue
# ──────────────────────────────────────────────

# Reviewed lists (approved / rejected / all) grow forever: "approved" was 4,665 rows and
# 1.75 MB per open on 10 Dec. They show the newest REVIEWED_SUBMISSIONS_LIMIT; the pending
# queue is always complete, oldest first.
REVIEWED_SUBMISSIONS_LIMIT = 200


@router.get("/submissions", summary="List LinkedIn task submissions")
async def list_submissions(status: str | None = None, limit: int | None = None,
                           _: str = Depends(require_admin)):
    """
    pending: the whole review queue, oldest first.
    approved | rejected | (all): the newest `limit` (default 200, max 1000), newest first,
    with `total` for how many exist.
    """
    if status == "pending":
        submissions = await submission_service.list_submissions(status=status)
        total = len(submissions)
    else:
        limit = max(1, min(limit or REVIEWED_SUBMISSIONS_LIMIT, 1000))
        submissions = await submission_service.list_submissions(status=status, limit=limit)
        where, params = ("WHERE status = ?", (status,)) if status else ("", ())
        row = await db.fetch_one(f"SELECT COUNT(*) AS n FROM submissions {where}", params)
        total = int((row or {}).get("n") or 0)
    await _tag_multiple_tries(submissions, "student_id")
    return {"count": len(submissions), "total": total, "submissions": submissions,
            "newest_first": status != "pending"}


async def _notify_task_approved(background_tasks: BackgroundTasks, submission_id: int, admin_note: str | None) -> None:
    """Look up the submission's student and queue a congratulations email."""
    from services.activation_events import track_approval  # additive, never raises
    await track_approval(submission_id)
    info = await db.fetch_one(
        """SELECT sub.week, sub.student_id, sub.batch_id, s.first_name, s.last_name, s.email,
                  COALESCE(b.domain, s.domain) AS domain
           FROM submissions sub
           JOIN students s ON sub.student_id = s.id
           LEFT JOIN batches b ON sub.batch_id = b.id
           WHERE sub.id = ?""",
        (submission_id,),
    )
    if not info:
        return
    await _queue_email(
        background_tasks,
        email_service.send_task_approved,
        first_name=info["first_name"],
        last_name=info["last_name"],
        email=info["email"],
        domain=info["domain"],
        week=info["week"],
        score=SCORE_PER_APPROVAL,
        admin_note=admin_note,
        student_id=info["student_id"],
        batch_id=info["batch_id"],
    )


@router.post("/submissions/{submission_id}/approve", summary="Approve a submission")
async def approve_submission(
    submission_id: int, req: ReviewSubmissionRequest = ReviewSubmissionRequest(),
    background_tasks: BackgroundTasks = None,
    _: str = Depends(require_admin),
):
    """Approve a LinkedIn submission — increments the student's progress and score, and emails the student."""
    try:
        result = await submission_service.approve_submission(submission_id, req.admin_note)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    if not result.get("already"):
        await _notify_task_approved(background_tasks, submission_id, req.admin_note)
    return result


async def _notify_task_rejected(background_tasks: BackgroundTasks, submission_id: int, admin_note: str | None) -> None:
    """Look up the submission's student and queue a 'changes needed, please resubmit' email."""
    info = await db.fetch_one(
        """SELECT sub.week, sub.student_id, sub.batch_id, s.first_name, s.last_name, s.email,
                  COALESCE(b.domain, s.domain) AS domain
           FROM submissions sub
           JOIN students s ON sub.student_id = s.id
           LEFT JOIN batches b ON sub.batch_id = b.id
           WHERE sub.id = ?""",
        (submission_id,),
    )
    if not info:
        return
    await _queue_email(
        background_tasks,
        email_service.send_task_rejected,
        first_name=info["first_name"],
        last_name=info["last_name"],
        email=info["email"],
        domain=info["domain"],
        week=info["week"],
        admin_note=admin_note,
        student_id=info["student_id"],
        batch_id=info["batch_id"],
    )


@router.post("/submissions/{submission_id}/reject", summary="Reject a submission")
async def reject_submission(
    submission_id: int, req: ReviewSubmissionRequest = ReviewSubmissionRequest(),
    background_tasks: BackgroundTasks = None,
    _: str = Depends(require_admin),
):
    """Reject a LinkedIn submission — the student can resubmit for this week, and is emailed why."""
    try:
        result = await submission_service.reject_submission(submission_id, req.admin_note)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    if not result.get("already"):
        await _notify_task_rejected(background_tasks, submission_id, result["admin_note"])
    return result


async def _review_one(action: str, submission_id: int, admin_note: str | None,
                      background_tasks: BackgroundTasks | None = None) -> dict:
    """Approve or reject one submission and store its email in the outbox right away, so the
    review and its email are saved together: an interruption later in a bulk run can't leave
    an earlier student reviewed but never emailed."""
    try:
        if action == "approve":
            r = await submission_service.approve_submission(submission_id)
        else:
            r = await submission_service.reject_submission(submission_id, admin_note)
    except ValueError as e:
        return {"submission_id": submission_id, "status": "error", "error": str(e)}
    if not r.get("already"):
        if action == "approve":
            await _notify_task_approved(background_tasks, submission_id, None)
        else:
            await _notify_task_rejected(background_tasks, submission_id, r["admin_note"])
    return r


@router.post("/submissions/bulk-approve", summary="Approve multiple submissions at once")
async def bulk_approve_submissions(
    req: BulkSubmissionRequest, background_tasks: BackgroundTasks, _: str = Depends(require_admin)
):
    """Approve multiple submissions in one call (the panel uses /submissions/bulk-jobs instead)."""
    results = [await _review_one("approve", sid, None, background_tasks) for sid in req.submission_ids]
    return {"status": "done", "results": results}


@router.post("/submissions/bulk-reject", summary="Reject multiple submissions at once")
async def bulk_reject_submissions(
    req: BulkSubmissionRequest, background_tasks: BackgroundTasks, _: str = Depends(require_admin)
):
    """Reject multiple submissions in one call (the panel uses /submissions/bulk-jobs instead)."""
    results = [await _review_one("reject", sid, req.admin_note, background_tasks) for sid in req.submission_ids]
    return {"status": "done", "results": results}


# ── Bulk actions as server-side jobs ─────────────────────────────────────────
# Used for bulk approve/reject of submissions and bulk shortlist/enroll/drop of students.
# The panel starts a job and polls its progress. The job runs on the server, on its own, so
# closing the admin tab or losing the connection doesn't stop it: every selected item is still
# processed and its email stored in the outbox (sent every minute, survives a restart).
# Progress lives in memory (one uvicorn worker); a restart mid-job loses only the progress view
# and the items not reached yet, which simply stay as they were (pending / applied ...).

class BulkReviewJobRequest(BulkSubmissionRequest):
    action: Literal["approve", "reject"]


_bulk_jobs: dict[str, dict] = {}
_bulk_tasks: set[asyncio.Task] = set()  # strong refs, so a running job is never garbage-collected
_BULK_JOB_KEEP_SECONDS = 6 * 3600


def _bulk_job_view(job: dict) -> dict:
    return {k: v for k, v in job.items() if not k.startswith("_")}


def _start_bulk_job(kind: str, action: str, total: int, run) -> dict:
    """Register a job and run `run(job)` as a task detached from the request."""
    import contextvars
    import uuid
    now = time.time()
    for jid in [j for j, job in _bulk_jobs.items()
                if job["status"] == "done" and now - job["finished_at"] > _BULK_JOB_KEEP_SECONDS]:
        _bulk_jobs.pop(jid, None)
    job = {"id": uuid.uuid4().hex[:12], "kind": kind, "action": action, "status": "running",
           "total": total, "done": 0, "changed": 0, "already": 0, "errors": [],
           "started_at": now, "finished_at": None}
    _bulk_jobs[job["id"]] = job

    async def wrapper():
        try:
            await run(job)
        except Exception as e:  # never leave a job "running" forever
            logger.error(f"Bulk {kind} {action} job {job['id']} stopped: {e}", exc_info=True)
            job["errors"].append({"id": None, "error": "The job stopped early, see server logs. "
                                                      "Anything not reached is unchanged."})
        finally:
            job["status"] = "done"
            job["finished_at"] = time.time()
            job["total"] = max(job["total"], job["done"])
            from middleware import admin_cache
            admin_cache.clear()  # these writes happened after the POST that would normally clear it
            logger.info(f"Bulk {kind} {action} job {job['id']}: {job['changed']} changed, "
                        f"{job['already']} already, {len(job['errors'])} errors of {job['total']}")
            await drain_outbox()  # send now; the every-minute drain covers anything left

    # A fresh context: the job outlives this request, so it must not write into its DB-usage counter.
    task = asyncio.create_task(wrapper(), context=contextvars.Context())
    _bulk_tasks.add(task)
    task.add_done_callback(_bulk_tasks.discard)
    return _bulk_job_view(job)


@router.post("/submissions/bulk-jobs", summary="Start a bulk approve/reject that runs on the server")
async def start_bulk_review_job(req: BulkReviewJobRequest, _: str = Depends(require_admin)):
    """Returns at once with a job id; poll GET /bulk-jobs/{id} for progress."""
    ids = list(dict.fromkeys(req.submission_ids))  # drop duplicates, keep order

    async def run(job):
        for sid in ids:
            try:
                r = await _review_one(req.action, sid, req.admin_note)
            except Exception as e:  # one bad row must not stop the rest
                logger.error(f"Bulk {req.action} failed on submission {sid}: {e}", exc_info=True)
                r = {"submission_id": sid, "status": "error", "error": "Unexpected error, see server logs"}
            if r.get("status") == "error":
                job["errors"].append({"id": sid, "error": r.get("error")})
            elif r.get("already"):
                job["already"] += 1
            else:
                job["changed"] += 1
            job["done"] += 1

    return _start_bulk_job("submissions", req.action, len(ids), run)


@router.post("/students/bulk-jobs", summary="Start a bulk shortlist/enroll/drop that runs on the server")
async def start_bulk_student_job(req: BulkStudentStatusRequest, _: str = Depends(require_admin)):
    """Same body as /students/bulk-status, but with no size limit: the server works through the
    students BULK_STUDENTS_MAX at a time. Returns at once; poll GET /bulk-jobs/{id}."""
    new_status = _validate_bulk_student_request(req)
    ids = list(dict.fromkeys(req.student_ids)) if req.student_ids else None
    if ids is not None:
        total = len(ids)
    else:
        where, params = _bulk_filter_where(req.filter, BULK_STUDENT_SOURCES[new_status])
        row = await db.fetch_one(f"SELECT COUNT(*) AS n FROM students s WHERE {where}", tuple(params))
        total = int((row or {}).get("n") or 0)

    async def run(job):
        failed: dict[int, str] = {}  # student_id -> error; a later round can still succeed

        def absorb(r: dict) -> None:
            job["changed"] += r["updated"]
            job["already"] += len(r["skipped"])
            for sid in r["updated_ids"]:
                failed.pop(sid, None)
            for f in r["failed"]:
                failed[f["student_id"]] = f["error"]
            job["errors"] = [{"id": sid, "error": err} for sid, err in failed.items()]
            job["done"] = job["changed"] + job["already"] + len(failed)

        if ids is not None:
            for i in range(0, len(ids), BULK_STUDENTS_MAX):
                absorb(await _bulk_status_round(new_status, ids[i:i + BULK_STUDENTS_MAX], None, None))
        else:
            # Each round picks the oldest eligible students still matching. Stop when none are
            # left, or when a round changes nobody (only students that keep failing are left).
            for _ in range(10_000):
                r = await _bulk_status_round(new_status, None, req.filter, None)
                absorb(r)
                if not r["remaining"] or not r["updated"]:
                    break

    return _start_bulk_job("students", new_status, total, run)


@router.get("/bulk-jobs/{job_id}", summary="Progress of a bulk job (submissions or students)")
@router.get("/submissions/bulk-jobs/{job_id}", include_in_schema=False)  # older panel builds
async def get_bulk_job(job_id: str, _: str = Depends(require_admin)):
    """In memory only, so polling it reads no database rows."""
    job = _bulk_jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="This job is no longer known to the server (it may have restarted).")
    return _bulk_job_view(job)


# ──────────────────────────────────────────────
# Student change requests (later start, withdraw, AWS -> DevOps)
# Approving applies the change itself; the student gets one email either way.
# ──────────────────────────────────────────────

@router.get("/change-requests", summary="List student change requests")
async def list_change_requests(status: str | None = "pending", _: str = Depends(require_admin)):
    """status: pending (default) | approved | rejected | '' for all.
    Open requests are always listed in full; decided ones only the newest 200 (`total` has the
    real number, so the panel can say "newest 200 of N")."""
    from services import change_request_service as cr
    rows = await cr.list_requests(status or None)
    pending = await cr.pending_count()
    total = pending if status == "pending" else await cr.count_requests(status or None)
    return {"count": len(rows), "requests": rows, "pending": pending, "total": total,
            "history_limit": cr.HISTORY_LIMIT}


async def _email_change_decision(background_tasks: BackgroundTasks | None, result: dict) -> None:
    if not result.get("email"):
        return
    await _queue_email(
        background_tasks,
        email_service.send_change_request_decision,
        first_name=result["first_name"],
        last_name=result["last_name"],
        email=result["email"],
        domain=result["domain"],
        request_type=result["request_type"],
        approved=result["status"] == "approved",
        outcome=result.get("outcome"),
        admin_note=result.get("admin_note"),
        student_id=result.get("student_id"),
        batch_id=result.get("batch_id"),
    )


@router.post("/change-requests/{request_id}/approve", summary="Approve a change request and apply it")
async def approve_change_request(
    request_id: int, req: ReviewSubmissionRequest = ReviewSubmissionRequest(),
    background_tasks: BackgroundTasks = None,
    _: str = Depends(require_admin),
):
    """Re-checks the rules, applies the change (dates, track, withdrawal…) and emails the student."""
    from services import change_request_service as cr
    try:
        result = await cr.approve(request_id, req.admin_note)
    except cr.ChangeRequestError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    await _email_change_decision(background_tasks, result)
    return result


@router.post("/change-requests/{request_id}/reject", summary="Reject a change request")
async def reject_change_request(
    request_id: int, req: ReviewSubmissionRequest = ReviewSubmissionRequest(),
    background_tasks: BackgroundTasks = None,
    _: str = Depends(require_admin),
):
    """Marks it rejected (the student can't ask for the same thing again) and emails the student."""
    from services import change_request_service as cr
    try:
        result = await cr.reject(request_id, req.admin_note)
    except cr.ChangeRequestError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    await _email_change_decision(background_tasks, result)
    return result


# ──────────────────────────────────────────────
# Urgent Request Review Queue
# ──────────────────────────────────────────────

@router.get("/urgent-requests", summary="List urgent processing requests")
async def list_urgent_requests(status: str | None = None, _: str = Depends(require_admin)):
    """List urgent requests, optionally filtered by status (pending | fulfilled | rejected).
    Pending ones are always listed in full; decided ones only the newest 200 (`total` has the
    real number, so the panel can say "newest 200 of N")."""
    requests = await urgent_request_service.list_requests(status=status)
    total = len(requests) if status == "pending" else await urgent_request_service.count_requests(status)
    return {"count": len(requests), "requests": requests, "total": total,
            "history_limit": urgent_request_service.HISTORY_LIMIT}


@router.post("/urgent-requests/{request_id}/fulfill", summary="Fulfill an urgent request")
async def fulfill_urgent_request(
    request_id: int, req: ReviewSubmissionRequest = ReviewSubmissionRequest(),
    background_tasks: BackgroundTasks = None,
    _: str = Depends(require_admin),
):
    """Mark an urgent request as fulfilled and email the student."""
    try:
        result = await urgent_request_service.fulfill_request(request_id, req.admin_note)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    if result.get("email"):
        await _queue_email(
            background_tasks,
            email_service.send_urgent_request_fulfilled,
            first_name=result["first_name"],
            last_name=result["last_name"],
            email=result["email"],
            domain=result["domain"],
            request_type=result["request_type"],
            student_id=result.get("student_id"),
            batch_id=result.get("batch_id"),
        )
    return result


@router.post("/urgent-requests/{request_id}/reject", summary="Reject an urgent request")
async def reject_urgent_request(
    request_id: int, req: ReviewSubmissionRequest = ReviewSubmissionRequest(),
    _: str = Depends(require_admin),
):
    """Reject an urgent request."""
    try:
        return await urgent_request_service.reject_request(request_id, req.admin_note)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ──────────────────────────────────────────────
# Announcements
# ──────────────────────────────────────────────

@router.get("/announcements", summary="List available announcements")
async def list_announcements(_: str = Depends(require_admin)):
    """List announcement templates admins can send from the panel."""
    return {
        "announcements": [
            {"key": key, "label": ann["label"]} for key, ann in ANNOUNCEMENTS.items()
        ]
    }


@router.get("/announcements/{key}/preview", summary="Preview recipients for an announcement")
async def preview_announcement(key: str, status: str = "enrolled", _: str = Depends(require_admin)):
    """Preview who would receive this announcement before sending it."""
    if key not in ANNOUNCEMENTS:
        raise HTTPException(status_code=404, detail=f"Unknown announcement '{key}'")

    rows = await db.fetch_all(
        "SELECT id, first_name, last_name, email, domain FROM students WHERE status = ? ORDER BY first_name",
        (status,),
    )
    return {"count": len(rows), "students": rows}


@router.post("/announcements/{key}/send", summary="Send an announcement email")
async def send_announcement(
    key: str, req: SendAnnouncementRequest,
    background_tasks: BackgroundTasks,
    _: str = Depends(require_admin),
):
    """
    Send an announcement email to students.
    - If `student_ids` is provided, only those students are emailed.
    - Otherwise, all students matching `status` (default 'enrolled') are emailed.
    Emails are dispatched in the background so the API responds immediately.
    """
    if key not in ANNOUNCEMENTS:
        raise HTTPException(status_code=404, detail=f"Unknown announcement '{key}'")
    ann = ANNOUNCEMENTS[key]

    if req.student_ids:
        placeholders = ",".join("?" for _id in req.student_ids)
        rows = await db.fetch_all(
            f"SELECT id, first_name, last_name, email, domain FROM students WHERE id IN ({placeholders})",
            tuple(req.student_ids),
        )
    else:
        rows = await db.fetch_all(
            "SELECT id, first_name, last_name, email, domain FROM students WHERE status = ?",
            (req.status,),
        )

    if not rows:
        return {"status": "no_targets", "message": "No matching students found.", "sent_to": []}

    # Stored in the durable outbox before responding, so a restart mid-blast can't drop recipients.
    send_fn = getattr(email_service, ann["fn"])
    for r in rows:
        await _queue_email(
            background_tasks,
            send_fn,
            first_name=r["first_name"],
            last_name=r["last_name"],
            email=r["email"],
            domain=r.get("domain") or "web-dev",
        )

    sent_to = [
        {"student_id": r["id"], "name": f"{r['first_name']} {r['last_name']}", "email": r["email"]}
        for r in rows
    ]
    return {
        "status": "dispatched",
        "message": f"Announcement is being sent to {len(rows)} student(s) in the background.",
        "sent_to": sent_to,
    }


# ──────────────────────────────────────────────
# Email
# ──────────────────────────────────────────────

class TestEmailRequest(BaseModel):
    to_email: str = Field(..., description="Email address to send the test to")


@router.post("/email/test", summary="Send a test email to verify SMTP configuration")
async def send_test_email(req: TestEmailRequest, _: str = Depends(require_admin)):
    """
    Send a test email to verify that the Brevo SMTP relay is correctly configured.
    Check config.py / .env for EMAIL_ENABLED, SMTP_USER, SMTP_PASSWORD, etc.
    """
    from config import settings
    if not settings.email_enabled:
        return {
            "status": "skipped",
            "message": "Email is disabled. Set EMAIL_ENABLED=True in .env to enable.",
        }
    success = await email_service.send_test_email(req.to_email)
    if success:
        return {"status": "sent", "to": req.to_email, "message": "Test email sent successfully!"}
    return {"status": "failed", "message": "Email send failed — check SMTP credentials in .env"}


@router.get("/email/quota", summary="Emails sent today per Brevo account")
async def get_email_quota(_: str = Depends(require_admin)):
    from config import settings
    from services.email_service import get_quota_usage
    # local_counts=False: Brevo's own credit counter (refreshed at most once a minute) is the
    # truth; our per-account count only fills in for an account whose API key doesn't work.
    return {"accounts": await get_quota_usage(local_counts=False),
            "from_email": settings.smtp_from_email, "email_enabled": settings.email_enabled}


EMAIL_LOGS_PAGE_SIZE = 50
EMAIL_LOGS_MAX_PAGE_SIZE = 200

# The total under the Send Log is a COUNT(*) over every matching row: unfiltered (or "sent") that
# is the whole email_logs table, ~15,000 Turso rows, and it ran on every page flip. It's only a
# display number, so it's kept for a few minutes per filter. Prev/Next don't depend on it: a page
# fetches one extra row to know whether there is a next page.
EMAIL_LOG_COUNT_TTL_SECONDS = 300
_EMAIL_LOG_COUNT_MAX_KEYS = 200
_email_log_counts: dict[tuple, tuple[float, int]] = {}


async def _email_log_total(where: str, params: tuple) -> int:
    import time
    key = (where, params)
    hit = _email_log_counts.get(key)
    if hit and time.monotonic() - hit[0] < EMAIL_LOG_COUNT_TTL_SECONDS:
        return hit[1]
    row = await db.fetch_one(f"SELECT COUNT(*) AS total FROM email_logs el {where}", params)
    total = int(row["total"]) if row and row["total"] is not None else 0
    if len(_email_log_counts) >= _EMAIL_LOG_COUNT_MAX_KEYS:
        _email_log_counts.clear()
    _email_log_counts[key] = (time.monotonic(), total)
    return total

# The list never carries bodies: 20 rows with bodies were ~394 KB (10 Dec). A body is fetched
# only when an admin opens that email (GET /email/logs/{id}).
_EMAIL_LIST_COLUMNS = """el.id, el.recipient_email, el.recipient_name, el.email_type, el.subject, el.status,
       el.error_message, el.sent_at, el.delivered_at, el.opened_at, el.opened_count, el.clicked_at,
       el.clicked_count, el.bounced_at, el.bounce_type, el.spam_reported_at, el.unsubscribed_at,
       el.next_attempt_at, COALESCE(el.auto_resends, 0) AS auto_resends, el.smtp_account,
       CASE WHEN el.body IS NULL OR el.body = '' THEN 0 ELSE 1 END AS has_body,
       -- Half the rows (application, shortlist, offer, task approved) were logged without a
       -- student_id. Resolve them by address (idx_students_email_lower) so every name opens
       -- that person's journey. Newest internship first.
       COALESCE(el.student_id, (SELECT s2.id FROM students s2
                                WHERE lower(s2.email) = lower(el.recipient_email)
                                ORDER BY s2.id DESC LIMIT 1)) AS sid"""


async def _email_rows(where: str, params: tuple, order_limit: str, limit_params: tuple) -> list[dict]:
    rows = await db.fetch_all(
        f"""WITH page AS (SELECT {_EMAIL_LIST_COLUMNS} FROM email_logs el {where} {order_limit})
            SELECT page.*, page.sid AS student_id,
                   TRIM(COALESCE(s.first_name, '') || ' ' || COALESCE(s.last_name, '')) AS student_name
            FROM page LEFT JOIN students s ON s.id = page.sid""",
        (*params, *limit_params),
    )
    for r in rows:
        r.pop("sid", None)
        if not r.get("student_name"):
            r["student_name"] = None
    return rows


@router.get("/email/logs", summary="Get email send history")
async def get_email_logs(
    _:           str = Depends(require_admin),
    email_type:  str | None = None,   # filter by type
    recipient:   str | None = None,   # a full address, or the start of one
    status:      str | None = None,   # sent | failed | queued | pending
    page:        int | None = None,   # 1-based page number (takes precedence over offset)
    limit:       int = EMAIL_LOGS_PAGE_SIZE,
    offset:      int = 0,
):
    """
    Newest first, paginated. Every filter is served by an index, so a page reads about as
    many rows as it shows: (status, sent_at), (email_type, sent_at), lower(recipient_email).
    The recipient filter matches a whole address or its beginning ("priya" finds
    priya.s@gmail.com). A substring match ("%gmail%") can't use an index and read all
    ~15,000 rows on every keystroke.
    """
    limit = max(1, min(limit, EMAIL_LOGS_MAX_PAGE_SIZE))
    if page is not None:
        offset = (max(1, page) - 1) * limit
    offset = max(0, offset)

    conditions: list[str] = []
    params: list = []
    if email_type:
        conditions.append("el.email_type = ?")
        params.append(email_type)
    if recipient and recipient.strip():
        needle = recipient.strip().lower()
        if "@" in needle:
            conditions.append("lower(el.recipient_email) = ?")
            params.append(needle)
        else:
            conditions.append("lower(el.recipient_email) >= ? AND lower(el.recipient_email) < ?")
            params.extend([needle, needle + "\uffff"])
    if status:
        conditions.append("el.status = ?")
        params.append(status)
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    rows = await _email_rows(where, tuple(params), "ORDER BY el.sent_at DESC, el.id DESC LIMIT ? OFFSET ?",
                             (limit + 1, offset))
    has_more = len(rows) > limit
    rows = rows[:limit]
    # A cached total can be a few minutes behind; never let it contradict what this page shows.
    total = max(await _email_log_total(where, tuple(params)), offset + len(rows) + (1 if has_more else 0))

    return {
        "logs": rows,
        "count": len(rows),
        "has_more": has_more,
        "total": total,
        "limit": limit,
        "offset": offset,
        "page": offset // limit + 1,
        "total_pages": max(1, -(-total // limit)),
    }


@router.get("/email/logs/{log_id}", summary="One email, with its full body")
async def get_email_log(log_id: int, _: str = Depends(require_admin)):
    row = await db.fetch_one(
        "SELECT id, recipient_email, subject, status, sent_at, error_message, body FROM email_logs WHERE id = ?",
        (log_id,),
    )
    if not row:
        raise HTTPException(status_code=404, detail="Email not found")
    return row


@router.post("/email/logs/{log_id}/resend", summary="Resend a failed email")
async def resend_email_log(log_id: int, _: str = Depends(require_admin)):
    """Re-send a failed email with its stored subject and body. Updates the same log row."""
    from services.email_service import resend_failed_email
    _email_log_counts.clear()
    try:
        return await resend_failed_email(log_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


# ── Failed emails, sorted by what to do about them ─────────────────────────────
# Reads only failed + queued rows (idx_email_logs_status): ~40 rows on 10 Dec, not 15,000.
FAILED_EMAILS_LIMIT = 300
_FAILED_NO_ACTION_TYPES = ("otp_login", "test", "quota_alert")
_FAILED_NO_ACTION_ERRORS = ("recipient_refused",)


def _failed_group(r: dict) -> tuple[str, str]:
    """(group, why) for one failed/queued email."""
    err = (r.get("error_message") or "")
    if r["status"] == "queued" or r.get("next_attempt_at"):
        return "retrying", "Will be sent again automatically"
    if r.get("delivered_at") or r.get("later_sent"):
        return "resolved", ("It was resent and delivered" if r.get("delivered_at")
                            else "A newer email of the same kind reached them")
    if r["email_type"] in _FAILED_NO_ACTION_TYPES:
        return "no_action", "Login codes expire in minutes; they can ask for a new one"
    if err.startswith(_FAILED_NO_ACTION_ERRORS) or (r.get("bounce_type") or "") in ("hard", "invalid"):
        return "no_action", "The address doesn't accept mail; resending can't help"
    if not r.get("has_body"):
        return "no_action", "No copy of this email was stored, so it can't be resent"
    return "needs_action", "Not delivered. Resend it"


async def _failed_emails() -> list[dict]:
    rows = await _email_rows(
        "WHERE el.status IN ('failed', 'queued')", (), "ORDER BY el.sent_at DESC, el.id DESC LIMIT ?",
        (FAILED_EMAILS_LIMIT,),
    )
    if rows:
        # Was the same kind of email later delivered to them (e.g. resent by hand as a new row)?
        # One lookup per row on idx_email_logs_recipient_lower: a few rows each.
        ids = [r["id"] for r in rows]
        marks = ",".join("?" * len(ids))
        later = await db.fetch_all(
            f"""SELECT el.id FROM email_logs el WHERE el.id IN ({marks}) AND EXISTS (
                    SELECT 1 FROM email_logs l2
                    WHERE lower(l2.recipient_email) = lower(el.recipient_email) AND l2.status = 'sent'
                      AND l2.email_type = el.email_type AND l2.id > el.id)""",
            tuple(ids),
        )
        later_ids = {r["id"] for r in later}
        for r in rows:
            r["later_sent"] = r["id"] in later_ids
            r["group"], r["why"] = _failed_group(r)
    return rows


@router.get("/email/failed", summary="Failed emails, grouped by what to do about them")
async def get_failed_emails(_: str = Depends(require_admin)):
    """
    needs_action  not delivered, can be resent        retrying   the system will send it again
    no_action     expired login codes, dead addresses  resolved   resent and delivered later
    """
    rows = await _failed_emails()
    groups = {g: [] for g in ("needs_action", "retrying", "no_action", "resolved")}
    for r in rows:
        groups[r["group"]].append(r)
    return {"counts": {g: len(v) for g, v in groups.items()}, "groups": groups,
            "capped": len(rows) >= FAILED_EMAILS_LIMIT}


@router.post("/email/failed/resend", summary="Resend every failed email that needs action")
async def resend_failed_emails(_: str = Depends(require_admin)):
    from services.email_service import resend_failed_email
    _email_log_counts.clear()
    todo = [r for r in await _failed_emails() if r["group"] == "needs_action"]
    sent, failed, errors = 0, 0, []
    for r in todo:
        try:
            res = await resend_failed_email(r["id"])
        except (ValueError, RuntimeError) as exc:
            failed += 1
            errors.append({"id": r["id"], "error": str(exc)})
            continue
        if res["status"] == "sent":
            sent += 1
        else:
            failed += 1
            errors.append({"id": r["id"], "error": res.get("error")})
            if (res.get("error") or "").startswith("quota_exhausted"):
                break  # every account is out for today: the rest would fail the same way
    return {"attempted": sent + failed, "sent": sent, "failed": failed, "errors": errors[:20],
            "left": len(todo) - sent - failed}


# All-time totals scan every email_logs row (15,246 Turso rows on 10 Dec). The numbers move
# slowly, so they are recomputed at most every 10 minutes.
EMAIL_STATS_TTL_SECONDS = 600
_email_stats_cache: dict = {}


@router.get("/email/stats", summary="Aggregate email deliverability & engagement stats")
async def get_email_stats(_: str = Depends(require_admin)):
    """
    Aggregate counts across all logged emails: sent/failed, delivered, opened, clicked,
    bounced and marked-as-spam (from Brevo webhook events). Cached for 10 minutes.
    """
    import time
    hit = _email_stats_cache.get("v")
    if hit and time.monotonic() - hit[0] < EMAIL_STATS_TTL_SECONDS:
        return hit[1]
    row = await db.fetch_one(
        """SELECT
             COUNT(*)                                   AS total,
             SUM(CASE WHEN status = 'sent'   THEN 1 ELSE 0 END) AS sent,
             SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed,
             SUM(CASE WHEN delivered_at      IS NOT NULL THEN 1 ELSE 0 END) AS delivered,
             SUM(CASE WHEN opened_at         IS NOT NULL THEN 1 ELSE 0 END) AS opened,
             SUM(CASE WHEN clicked_at        IS NOT NULL THEN 1 ELSE 0 END) AS clicked,
             SUM(CASE WHEN bounced_at        IS NOT NULL THEN 1 ELSE 0 END) AS bounced,
             SUM(CASE WHEN spam_reported_at  IS NOT NULL THEN 1 ELSE 0 END) AS spam_reported,
             SUM(CASE WHEN unsubscribed_at   IS NOT NULL THEN 1 ELSE 0 END) AS unsubscribed
           FROM email_logs"""
    )
    result = row or {}
    _email_stats_cache["v"] = (time.monotonic(), result)
    return result


# ──────────────────────────────────────────────
# Task Reminders
# ──────────────────────────────────────────────

@router.get("/reminders/preview", summary="Preview inactive students who would receive reminders")
async def preview_inactive_students(_: str = Depends(require_admin)):
    """Returns a list of enrolled students who are behind on tasks and eligible for a reminder email."""
    from services.reminder_service import get_inactive_students
    students = await get_inactive_students()
    return {"count": len(students), "students": students}


class SendRemindersRequest(BaseModel):
    student_ids: list[int] | None = Field(None, description="Optional: send only to these student IDs")


@router.post("/reminders/send", summary="Send task reminder emails to inactive students")
async def send_task_reminders(
    req: SendRemindersRequest,
    background_tasks: BackgroundTasks,
    _: str = Depends(require_admin),
):
    """Trigger task reminder emails. If student_ids provided, only those students get emailed."""
    from services.reminder_service import get_inactive_students, send_reminders

    inactive = await get_inactive_students()

    if req.student_ids:
        target_ids = set(req.student_ids)
        inactive = [s for s in inactive if int(s["student_id"]) in target_ids]

    if not inactive:
        return {"status": "no_targets", "message": "No eligible inactive students found.", "count": 0}

    async def _dispatch():
        result = await send_reminders(inactive)
        logger.info("Admin-triggered task reminders: %s", result)

    background_tasks.add_task(_dispatch)

    return {
        "status": "dispatched",
        "message": f"Sending {len(inactive)} reminder(s) in background.",
        "count": len(inactive),
        "students": [
            {"student_id": s["student_id"], "name": f"{s['first_name']} {s['last_name']}", "email": s["email"]}
            for s in inactive
        ],
    }


# ──────────────────────────────────────────────
# Analytics — definitions live in services/analytics_service.py
# ──────────────────────────────────────────────

# SQL fragment: a payment that counts as real money (not flagged test, not a seeded pay_test/pay_mock row)
REAL_PAYMENT_SQL = (
    "COALESCE(is_test, 0) = 0 "
    "AND COALESCE(razorpay_payment_id, '') NOT LIKE 'pay_test%' "
    "AND COALESCE(razorpay_payment_id, '') NOT LIKE 'pay_mock%'"
)
# Start of today's IST calendar day, as a UTC timestamp comparable with created_at.
IST_TODAY_START_UTC_SQL = "datetime(date('now', '+330 minutes'), '-330 minutes')"
TOTAL_WEEKS = analytics_service.TOTAL_WEEKS
ELIGIBLE_WEEKS = analytics_service.ELIGIBLE_WEEKS
ANALYTICS_TTL_SECONDS = 60
# The raw rows are cached (not the filtered result): every filter combination is then computed
# from the same snapshot, so tabs and drill-downs can never disagree within a refresh.
_analytics_cache: dict = {"at": 0.0, "data": None}


def _pct(part: int, whole: int) -> float:
    return round(part * 100 / whole, 1) if whole else 0.0


_dataset_lock = asyncio.Lock()


async def _dataset(fresh: bool = False) -> tuple[dict, list[dict]]:
    """~17,000 Turso rows to build, so one build serves every caller inside the TTL. Requests
    that arrive together (Overview + Analytics, or Recovery's two calls) wait for one build
    instead of each starting their own."""
    def hit():
        cached = _analytics_cache["data"]
        if not fresh and cached is not None and time.monotonic() - _analytics_cache["at"] < ANALYTICS_TTL_SECONDS:
            return cached
        return None
    if (cached := hit()) is not None:
        return cached
    async with _dataset_lock:
        if (cached := hit()) is not None:  # built by the request we waited for
            return cached
        started = time.monotonic()
        raw = await analytics_service.load_raw(db)
        # ~430 ms of pure CPU (2,320 students, 11 Dec): in a worker thread, so other requests
        # keep being answered while it runs instead of the whole server freezing.
        data = (raw, await asyncio.to_thread(analytics_service.build_students, raw))
        _analytics_cache["at"] = started
        _analytics_cache["data"] = data
        return data


def _invalidate_analytics() -> None:
    _analytics_cache.update(at=0.0, data=None)


def _filters(date_from, date_to, domain, source, campaign, include_test, country=None) -> dict:
    return {"date_from": date_from or None, "date_to": date_to or None, "domain": domain or None,
            "source": source or None, "campaign": campaign or None, "include_test": include_test,
            "country": country or None}


@router.get("/analytics", summary="Aggregated platform analytics for the admin dashboard")
async def get_analytics(
    fresh: bool = False,
    date_from: str | None = Query(None, alias="from", description="Applied on/after (IST date, YYYY-MM-DD)"),
    date_to: str | None = Query(None, alias="to", description="Applied on/before (IST date, YYYY-MM-DD)"),
    domain: str | None = None,
    source: str | None = None,
    campaign: str | None = None,
    include_test: bool = False,
    country: str | None = Query(None, description="ISO 3166-1 alpha-2, e.g. IN"),
    inactive_days: int = 7,
    _: str = Depends(require_admin),
):
    """
    Every figure is computed by services/analytics_service.py from one per-student rollup
    (see DEFINITIONS in the response). The date range is a COHORT filter: students who applied in
    the range (IST). Test accounts and test payments are excluded unless include_test=true.
    """
    raw, students = await _dataset(fresh)
    return analytics_service.compute(
        raw, students, _filters(date_from, date_to, domain, source, campaign, include_test, country),
        inactive_days=max(1, min(inactive_days, 90)))


@router.get("/analytics/students", summary="Drill-down: students behind a metric")
async def analytics_students(
    stage: str,
    date_from: str | None = Query(None, alias="from"),
    date_to: str | None = Query(None, alias="to"),
    domain: str | None = None,
    source: str | None = None,
    campaign: str | None = None,
    include_test: bool = False,
    country: str | None = None,
    q: str | None = None,
    page: int = 1,
    limit: int = 25,
    _: str = Depends(require_admin),
):
    """The exact students counted by a funnel stage / payment state, using the same filters and rollup."""
    _, students = await _dataset()
    try:
        return analytics_service.drilldown(
            students, _filters(date_from, date_to, domain, source, campaign, include_test, country), stage, page, limit, q)
    except KeyError:
        raise HTTPException(status_code=400, detail=f"Unknown stage '{stage}'")


@router.get("/analytics/website", summary="Website traffic, sources and AI crawler traffic from DataFast")
async def analytics_website(
    fresh: bool = False,
    date_from: str | None = Query(None, alias="from", description="IST date, YYYY-MM-DD"),
    date_to: str | None = Query(None, alias="to", description="IST date, YYYY-MM-DD"),
    _: str = Depends(require_admin),
):
    """Every DataFast report for the range in one response (see services/datafast_service.py).
    No range = all time. Returns {"configured": false} until DATAFAST_API_KEY is set."""
    try:
        start = date.fromisoformat(date_from).isoformat() if date_from else None
        end = date.fromisoformat(date_to).isoformat() if date_to else None
    except ValueError:
        raise HTTPException(status_code=400, detail="from/to must be YYYY-MM-DD dates")
    if bool(start) != bool(end):
        start = start or end
        end = end or start
    if start and end and start > end:
        raise HTTPException(status_code=400, detail="'from' must be on or before 'to'")
    return await datafast_service.website_report(start, end, fresh=fresh)


@router.get("/analytics/sources", summary="Where applicants and visitors come from (Traffic sources tab)")
async def analytics_sources(
    fresh: bool = False,
    date_from: str | None = Query(None, alias="from", description="Applied on/after (IST date, YYYY-MM-DD)"),
    date_to: str | None = Query(None, alias="to", description="Applied on/before (IST date, YYYY-MM-DD)"),
    domain: str | None = None,
    source: str | None = None,
    campaign: str | None = None,
    include_test: bool = False,
    country: str | None = None,
    _: str = Depends(require_admin),
):
    """Applicants by first-touch channel and source, with landing pages, referrers, campaigns,
    trend and the people list (services/traffic_sources_service.py). Website visitors per source
    come from DataFast when it is configured; a DataFast failure never blocks the applicant data."""
    try:
        start = date.fromisoformat(date_from).isoformat() if date_from else None
        end = date.fromisoformat(date_to).isoformat() if date_to else None
    except ValueError:
        raise HTTPException(status_code=400, detail="from/to must be YYYY-MM-DD dates")
    if start and end and start > end:
        raise HTTPException(status_code=400, detail="'from' must be on or before 'to'")
    _, students = await _dataset(fresh)
    web = None
    if datafast_service.is_configured():
        # Missing end = through today (IST); missing start = all time, matching the applicant filter.
        today_ist = (datetime.utcnow() + analytics_service.IST_OFFSET).date().isoformat()
        ws, we = (start, end or today_ist) if start else (None, None)
        try:
            web = await datafast_service.website_report(ws, we, fresh=fresh)
        except Exception as exc:  # visitors are a bonus; applicant data must still load
            logger.warning("DataFast report for sources tab failed: %s", exc)
            web = {"configured": True, "sections": {"referrers": {"ok": False, "error": "Could not load DataFast"}}}
    return traffic_sources_service.report(
        students, _filters(start, end, domain, source, campaign, include_test, country), web)


@router.get("/analytics/sources/people", summary="Applicants behind a traffic source, with their source trail")
async def analytics_sources_people(
    date_from: str | None = Query(None, alias="from"),
    date_to: str | None = Query(None, alias="to"),
    domain: str | None = None,
    source: str | None = None,
    campaign: str | None = None,
    include_test: bool = False,
    country: str | None = None,
    channel: str | None = Query(None, description="Clean channel, e.g. Search"),
    source_name: str | None = Query(None, description="Clean source, e.g. Google"),
    landing: str | None = Query(None, description="Landing path, e.g. /internships/python"),
    q: str | None = None,
    page: int = 1,
    limit: int = 50,
    sort: str = Query("newest", pattern="^(newest|oldest)$", description="By application date"),
    _: str = Depends(require_admin),
):
    _, students = await _dataset()
    return traffic_sources_service.people(
        students, _filters(date_from, date_to, domain, source, campaign, include_test, country),
        channel=channel, source=source_name, landing=landing, q=q, page=page, limit=limit, sort=sort)


@router.get("/analytics/data-quality", summary="Inconsistent records and metric validation warnings")
async def analytics_data_quality(_: str = Depends(require_admin)):
    _, students = await _dataset()
    return await analytics_service.data_quality(db, students)


@router.get("/students/{student_id}/profile", summary="Everything about one student, in one place")
async def student_profile(student_id: int, _: str = Depends(require_admin)):
    """Profile, journey stages and next step, weekly tasks, payments, certificates, email health,
    requests, name changes, other tracks and a merged timeline. Flags use the analytics rollup."""
    from services.student_profile_service import student_profile as build_profile
    data = await build_profile(db, student_id)
    if not data:
        raise HTTPException(status_code=404, detail="Student not found")
    return data


@router.get("/students/{student_id}/journey", summary="One student's full timeline")
async def student_journey(student_id: int, _: str = Depends(require_admin)):
    data = await analytics_service.journey(db, student_id)
    if not data:
        raise HTTPException(status_code=404, detail="Student not found")
    return data


class TestFlagRequest(BaseModel):
    is_test: bool


@router.patch("/students/{student_id}/test-flag", summary="Mark a student account as test (or real)")
async def set_student_test_flag(student_id: int, req: TestFlagRequest, _: str = Depends(require_admin)):
    """Flags only; nothing is deleted. Flagged students drop out of every analytics figure by default."""
    if not await db.fetch_one("SELECT id FROM students WHERE id = ?", (student_id,)):
        raise HTTPException(status_code=404, detail="Student not found")
    await db.execute("UPDATE students SET is_test = ? WHERE id = ?", (1 if req.is_test else 0, student_id))
    _invalidate_analytics()
    from services import multiple_tries_service
    if req.is_test:
        multiple_tries_service.forget(student_id)  # test accounts are never matched
    else:
        multiple_tries_service.invalidate(student_id)  # rare: rebuild once so it's matched again
    return {"student_id": student_id, "is_test": req.is_test}


@router.patch("/payments/{payment_id}/test-flag", summary="Mark a payment as a test transaction (or real)")
async def set_payment_test_flag(payment_id: int, req: TestFlagRequest, _: str = Depends(require_admin)):
    if not await db.fetch_one("SELECT id FROM payments WHERE id = ?", (payment_id,)):
        raise HTTPException(status_code=404, detail="Payment not found")
    await db.execute("UPDATE payments SET is_test = ? WHERE id = ?", (1 if req.is_test else 0, payment_id))
    _invalidate_analytics()
    return {"payment_id": payment_id, "is_test": req.is_test}


@router.get("/payments", summary="Payment lifecycle list (orders, transactions, failures)")
async def list_payments(
    status: str | None = None,     # created | pending | paid | failed | abandoned | test
    q: str | None = None,
    page: int = 1,
    limit: int = 25,
    _: str = Depends(require_admin),
):
    """Order-level view. 'abandoned' is derived (see DEFINITIONS); 'test' lists flagged test transactions.
    Filters, search and paging run in SQL: this used to load every payment ever made (and its
    student) on each page flip, filter and search, then slice 15 of them in Python."""
    limit = max(1, min(limit, 100))
    page = max(1, page)
    conditions: list[str] = []
    params: list = []
    if status == "test":
        conditions.append("COALESCE(p.is_test, 0) != 0")
    elif status:
        conditions.append(f"({_PAYMENT_LIFECYCLE_SQL}) = ? AND COALESCE(p.is_test, 0) = 0")
        params.append(status)
    needs_student = bool(q and q.strip())
    if needs_student:
        conditions.append(f"LOWER({_PAYMENT_SEARCH_TEXT_SQL}) LIKE ? ESCAPE '\\'")
        params.append(f"%{_like_escape(q.strip().lower())}%")
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    count_join = "LEFT JOIN students s ON s.id = p.student_id" if needs_student else ""

    rows, count_rows = await db.fetch_batch([(
        f"""SELECT p.id, p.student_id, p.razorpay_order_id, p.razorpay_payment_id, p.amount, p.status,
                   COALESCE(p.currency, 'INR') AS currency, COALESCE(p.amount_inr, p.amount) AS amount_inr,
                   COALESCE(p.is_test, 0) AS is_test, p.created_at, p.initiated_at, p.completed_at, p.updated_at,
                   p.failure_code, p.failure_reason, p.discount_code, p.confirmed_via,
                   s.first_name || ' ' || s.last_name AS student_name, s.email, s.domain,
                   {_PAYMENT_LIFECYCLE_SQL} AS lifecycle
            FROM payments p LEFT JOIN students s ON s.id = p.student_id
            {where}
            ORDER BY p.id DESC LIMIT ? OFFSET ?""",
        (*params, limit, (page - 1) * limit),
    ), (f"SELECT COUNT(*) AS n FROM payments p {count_join} {where}", tuple(params))])
    for r in rows:
        r["legacy"] = not r["initiated_at"]
        r["paid_at"] = (r["completed_at"] or r["updated_at"]) if r["status"] == "paid" else None
    total = int((count_rows[0] if count_rows else {}).get("n") or 0)
    return {"payments": rows, "total": total, "page": page,
            "limit": limit, "total_pages": max(1, -(-total // limit))}


# When a checkout started: initiated_at, or created_at on legacy rows (NULL/'' initiated_at).
_PAYMENT_STARTED_SQL = "datetime(COALESCE(NULLIF(p.initiated_at, ''), p.created_at))"
# Same rule as analytics_service (DEFINITIONS): an unpaid order past its age limit is 'abandoned'.
_PAYMENT_LIFECYCLE_SQL = f"""CASE
    WHEN p.status = 'pending' AND {_PAYMENT_STARTED_SQL}
         < datetime('now', '-{int(analytics_service.PENDING_ABANDON_HOURS)} hours') THEN 'abandoned'
    WHEN p.status = 'created' AND {_PAYMENT_STARTED_SQL}
         < datetime('now', '-{int(analytics_service.FIRST_STEP_ABANDON_MIN)} minutes') THEN 'abandoned'
    ELSE p.status END"""
# The text the payments search box matches: name, email, order id and payment id.
_PAYMENT_SEARCH_TEXT_SQL = ("COALESCE(s.first_name || ' ' || s.last_name, '') || ' ' || COALESCE(s.email, '')"
                            " || ' ' || COALESCE(p.razorpay_order_id, '') || ' ' || COALESCE(p.razorpay_payment_id, '')")


def _like_escape(text: str) -> str:
    """So a % or _ typed in a search box matches itself instead of acting as a wildcard."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
