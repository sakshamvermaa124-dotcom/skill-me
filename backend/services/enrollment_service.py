"""
SkillMe — Enrollment Service
Student lifecycle is simply: applied → shortlisted → enrolled (→ completed / dropped).
There is no admin-facing batch/cohort concept.

Internally, every enrollment still owns a private row in the legacy `batches` table
(one per enrollment, max_students = 1). That row's id is the key that submissions,
progress, payments, certificates and urgent requests hang off — and certificate IDs
are a hash of (student_id, batch_id), so these rows must never be renumbered or
merged, or every issued certificate would stop verifying. Treat `batch_id` as an
opaque enrollment reference; never show it to anyone.
Task content is generated dynamically per student (see services/task_service.py).
"""

import logging
from datetime import datetime, timedelta
from db.database import db

logger = logging.getLogger("skillme.enrollment")

# Picks the single enrollment that represents a student's internship. Non-dropped
# first; then (for legacy students who ended up with several) the one they paid for /
# were certified on / made progress in; newest last-resort tiebreak.
_CURRENT_ENROLLMENT_SQL = """
    SELECT e.id AS enrollment_id, e.batch_id, e.status, e.joined_at,
           e.payment_unlocked_at, b.domain, b.start_date
    FROM enrollments e
    JOIN batches b ON b.id = e.batch_id
    WHERE e.student_id = ? {extra}
    ORDER BY
      CASE WHEN e.status = 'dropped' THEN 1 ELSE 0 END,
      EXISTS (SELECT 1 FROM payments pay WHERE pay.student_id = e.student_id
              AND pay.batch_id = e.batch_id AND pay.status = 'paid') DESC,
      EXISTS (SELECT 1 FROM certificates c WHERE c.student_id = e.student_id
              AND c.batch_id = e.batch_id) DESC,
      (SELECT COUNT(*) FROM progress p WHERE p.student_id = e.student_id
              AND p.batch_id = e.batch_id AND p.issues_completed > 0) DESC,
      e.id DESC
    LIMIT 1
"""


# Every application made with one email, each with the enrollment get_current_enrollment()
# would pick for it (same ORDER BY, applied per application with ROW_NUMBER). One query,
# however many tracks the person has done, instead of 1 + one enrollment lookup per track.
# a.* is selected on purpose: the dashboard then needs no second read for the chosen
# application's own row (Turso bills rows read, not columns).
_APPLICATIONS_SQL = """
    SELECT a.*,
           x.batch_id AS e_batch_id, x.status AS e_status, x.domain AS e_domain,
           x.start_date AS e_start_date, x.payment_unlocked_at AS e_unlocked_at,
           COALESCE(x.paid, 0) AS e_paid, COALESCE(x.weeks_done, 0) AS e_weeks_done
    FROM students a
    LEFT JOIN (
        SELECT y.*, ROW_NUMBER() OVER (
                   PARTITION BY y.student_id
                   ORDER BY y.is_dropped, y.paid DESC, y.has_cert DESC, y.weeks_done DESC, y.enrollment_id DESC
               ) AS rn
        FROM (
            SELECT e.id AS enrollment_id, e.student_id, e.batch_id, e.status, e.payment_unlocked_at,
                   b.domain, b.start_date,
                   CASE WHEN e.status = 'dropped' THEN 1 ELSE 0 END AS is_dropped,
                   EXISTS (SELECT 1 FROM payments p WHERE p.student_id = e.student_id
                           AND p.batch_id = e.batch_id AND p.status = 'paid') AS paid,
                   EXISTS (SELECT 1 FROM certificates c WHERE c.student_id = e.student_id
                           AND c.batch_id = e.batch_id) AS has_cert,
                   (SELECT COUNT(DISTINCT pr.week) FROM progress pr WHERE pr.student_id = e.student_id
                           AND pr.batch_id = e.batch_id AND pr.issues_completed > 0) AS weeks_done
            FROM enrollments e
            JOIN batches b ON b.id = e.batch_id
            WHERE e.student_id IN (SELECT id FROM students WHERE lower(email) = lower(?))
        ) y
    ) x ON x.student_id = a.id AND x.rn = 1
    WHERE lower(a.email) = lower(?)
    ORDER BY a.created_at DESC, a.id DESC
"""

CREDENTIAL_UNLOCK_WEEKS = 3  # mirrors routes/payments.PAYMENT_UNLOCK_TASKS
TOTAL_WEEKS = 4


def application_stage(app: dict) -> str:
    """Where one internship stands, for the dashboard switcher:
    under_review | in_progress | completed | closed."""
    status = app.get("e_status")
    # "rejected" = the application was not accepted (never enrolled).
    if status == "dropped" or (not status and app.get("status") in ("dropped", "rejected")):
        return "closed"
    if not status:
        return "under_review"
    if app.get("e_paid") or status == "completed" or int(app.get("e_weeks_done") or 0) >= TOTAL_WEEKS:
        return "completed"
    return "in_progress"


def credentials_state(app: dict) -> str | None:
    """issued (paid) | ready (can be paid for) | locked | None (not enrolled / closed).
    Says nothing about the documents themselves: those stay behind the payment check."""
    if application_stage(app) in ("under_review", "closed"):
        return "issued" if app.get("e_paid") else None
    if app.get("e_paid"):
        return "issued"
    if int(app.get("e_weeks_done") or 0) >= CREDENTIAL_UNLOCK_WEEKS or app.get("e_unlocked_at"):
        return "ready"
    return "locked"


# The application the dashboard opens by default: an internship in progress, then one that's
# finished (its credentials may still be waiting), then one under review, then a closed one.
# Newest first within each group (applications arrive newest first).
_STAGE_RANK = {"in_progress": 0, "completed": 1, "under_review": 2, "closed": 3}


def pick_default_application(apps: list[dict]) -> dict | None:
    if not apps:
        return None
    return min(enumerate(apps), key=lambda ia: (_STAGE_RANK[application_stage(ia[1])], ia[0]))[1]


def enrollment_from_application(app: dict) -> dict | None:
    """The get_current_enrollment()-shaped dict carried on an applications_for_email() row."""
    if not app.get("e_batch_id"):
        return None
    return {
        "batch_id": app["e_batch_id"], "status": app["e_status"], "domain": app["e_domain"],
        "start_date": app["e_start_date"], "payment_unlocked_at": app["e_unlocked_at"],
    }


class EnrollmentService:
    """Enrolls / drops students and resolves their (single) internship enrollment."""

    async def applications_for_email(self, email: str) -> list[dict]:
        """Every application (students row) made with this email, newest first. Each row also
        carries its current enrollment as e_* columns (None when not enrolled): e_batch_id,
        e_status, e_domain, e_start_date, e_unlocked_at, e_paid (0/1), e_weeks_done."""
        key = (email or "").strip()
        if not key:
            return []
        return await db.fetch_all(_APPLICATIONS_SQL, (key, key))

    async def get_current_enrollment(self, student_id: int, include_dropped: bool = True) -> dict | None:
        """The enrollment that represents this student's internship, or None."""
        extra = "" if include_dropped else "AND e.status != 'dropped'"
        return await db.fetch_one(_CURRENT_ENROLLMENT_SQL.format(extra=extra), (student_id,))

    async def resolve_batch_id(self, student_id: int, batch_id: int | None) -> int | None:
        """
        Validate a client-supplied enrollment reference. Returns `batch_id` if it really
        belongs to this student, otherwise the student's current enrollment reference
        (covers stale bookmarks, `batch_id=0` fallbacks, and tampered URLs). None if the
        student has never been enrolled.
        """
        if batch_id:
            owned = await db.fetch_one(
                "SELECT 1 AS ok FROM enrollments WHERE student_id = ? AND batch_id = ?",
                (student_id, batch_id),
            )
            if owned:
                return batch_id
        current = await self.get_current_enrollment(student_id)
        return current["batch_id"] if current else None

    async def enroll_student(self, student_id: int) -> dict:
        """
        Enroll a student. Re-enrolling a previously dropped student reactivates their
        old enrollment so earlier progress/payments/certificates stay attached.
        """
        student = await db.fetch_one("SELECT * FROM students WHERE id = ?", (student_id,))
        if not student:
            raise ValueError(f"Student #{student_id} not found")

        active = await self.get_current_enrollment(student_id, include_dropped=False)
        if active:
            raise ValueError("Student is already enrolled")

        from services.task_service import task_service
        slug = task_service.normalize_domain_slug(student.get("domain") or "web-dev")

        dropped = await self.get_current_enrollment(student_id)
        if dropped:
            batch_id = dropped["batch_id"]
            enrollment_id = dropped["enrollment_id"]
            await db.execute(
                "UPDATE enrollments SET status = 'enrolled' WHERE id = ?", (enrollment_id,)
            )
            # Restart the 4-week window only if the old one has already run out — and only
            # for a private row (legacy shared batches would shift other students' dates).
            await db.execute(
                """UPDATE batches
                   SET status = 'active',
                       start_date = CASE WHEN start_date IS NULL
                                          OR julianday('now') - julianday(start_date) > 28
                                    THEN date('now') ELSE start_date END,
                       end_date = CASE WHEN start_date IS NULL
                                        OR julianday('now') - julianday(start_date) > 28
                                  THEN date('now', '+28 days') ELSE end_date END,
                       updated_at = CURRENT_TIMESTAMP
                   WHERE id = ?
                     AND (SELECT COUNT(*) FROM enrollments WHERE batch_id = ?) = 1""",
                (batch_id, batch_id),
            )
            slug = dropped["domain"] or slug
            reactivated = True
        else:
            # Private per-enrollment row; batch_number only satisfies the legacy
            # UNIQUE(domain, batch_number) constraint and is never displayed.
            next_row = await db.fetch_one(
                "SELECT COALESCE(MAX(batch_number), 0) + 1 AS next_num FROM batches WHERE domain = ?",
                (slug,),
            )
            start_date = datetime.utcnow().strftime("%Y-%m-%d")
            end_date = (datetime.utcnow() + timedelta(weeks=4)).strftime("%Y-%m-%d")
            batch_id = await db.insert(
                """INSERT INTO batches (domain, batch_number, status, max_students, start_date, end_date)
                   VALUES (?, ?, 'active', 1, ?, ?)""",
                (slug, next_row["next_num"] if next_row else 1, start_date, end_date),
            )
            enrollment_id = await db.insert(
                "INSERT INTO enrollments (student_id, batch_id, status) VALUES (?, ?, 'enrolled')",
                (student_id, batch_id),
            )
            reactivated = False

        await db.execute(
            "UPDATE students SET status = 'enrolled', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (student_id,),
        )

        logger.info(
            f"{'Re-enrolled' if reactivated else 'Enrolled'} student {student['first_name']} "
            f"{student['last_name']} (id={student_id}) in {slug}"
        )
        return {
            "enrollment_id": enrollment_id,
            "student_id": student_id,
            "batch_id": batch_id,
            "domain": slug,
            "reactivated": reactivated,
        }

    async def drop_student(self, student_id: int) -> int:
        """Mark all of a student's active enrollments as dropped. Returns how many."""
        rows = await db.fetch_all(
            "SELECT id FROM enrollments WHERE student_id = ? AND status != 'dropped'",
            (student_id,),
        )
        if rows:
            await db.execute(
                "UPDATE enrollments SET status = 'dropped' WHERE student_id = ? AND status != 'dropped'",
                (student_id,),
            )
        return len(rows)

    async def get_student_progress(self, student_id: int) -> list[dict]:
        """All weekly progress records for a student."""
        return await db.fetch_all(
            """SELECT p.*, b.domain
               FROM progress p
               JOIN batches b ON p.batch_id = b.id
               WHERE p.student_id = ?
               ORDER BY p.week""",
            (student_id,),
        )


# Global service instance
enrollment_service = EnrollmentService()
