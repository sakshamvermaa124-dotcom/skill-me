"""
SkillMe — Submission Service
Handles the LinkedIn-URL task submission flow: students submit a link to
their milestone post, an admin reviews it, and approval increments progress.
"""

import logging
from datetime import datetime
from urllib.parse import urlparse

from db.database import db
from services.feedback_service import build_feedback, feedback_to_text

logger = logging.getLogger("skillme.submission")

SCORE_PER_APPROVAL = 25
TOTAL_WEEKS = 4

# Used when an admin rejects without writing a note (keep in sync with admin.js)
DEFAULT_REJECT_NOTE = "Please update the link, it's broken or unreachable."


def _is_linkedin_url(url: str) -> bool:
    try:
        host = urlparse(url).netloc.lower()
    except Exception:
        return False
    return host.endswith("linkedin.com")


class SubmissionService:
    """Manages LinkedIn-URL task submissions and admin review."""

    async def submit_linkedin_url(
        self, student_id: int, batch_id: int, week: int, linkedin_url: str
    ) -> dict:
        """Submit (or resubmit after rejection) a LinkedIn post URL for a week's task."""
        if not _is_linkedin_url(linkedin_url):
            raise ValueError("Please submit a valid linkedin.com URL.")

        enrollment = await db.fetch_one(
            "SELECT id FROM enrollments WHERE student_id = ? AND batch_id = ? AND status != 'dropped'",
            (student_id, batch_id),
        )
        if not enrollment:
            raise ValueError("You are not currently enrolled, so this task can't be submitted.")

        existing = await db.fetch_one(
            "SELECT id, status FROM submissions WHERE student_id = ? AND batch_id = ? AND week = ?",
            (student_id, batch_id, week),
        )
        if existing:
            if existing["status"] == "approved":
                raise ValueError("This week's task is already approved.")
            if existing["status"] == "pending":
                raise ValueError("You already have a submission pending review for this week.")
            # rejected — allow resubmission
            await db.execute(
                """UPDATE submissions
                   SET linkedin_url = ?, status = 'pending', admin_note = NULL,
                       submitted_at = CURRENT_TIMESTAMP, reviewed_at = NULL,
                       attempts = COALESCE(attempts, 1) + 1
                   WHERE id = ?""",
                (linkedin_url, existing["id"]),
            )
            submission_id = existing["id"]
        else:
            submission_id = await db.insert(
                """INSERT INTO submissions (student_id, batch_id, week, linkedin_url, status)
                   VALUES (?, ?, ?, ?, 'pending')""",
                (student_id, batch_id, week, linkedin_url),
            )

        # Automatic per-task feedback, stored with this submission and emailed by the route
        batch = await db.fetch_one("SELECT domain FROM batches WHERE id = ?", (batch_id,))
        feedback = build_feedback((batch or {}).get("domain") or "web-dev", student_id, week)
        feedback_text = feedback_to_text(week, feedback)
        await db.execute(
            "UPDATE submissions SET feedback = ? WHERE id = ?",
            (feedback_text, submission_id),
        )

        logger.info(f"Student {student_id} submitted week {week} task for batch {batch_id}: {linkedin_url}")
        return {
            "submission_id": submission_id,
            "status": "pending",
            "feedback": feedback,
            "feedback_text": feedback_text,
        }

    async def update_pending_url(
        self, student_id: int, batch_id: int, week: int, linkedin_url: str
    ) -> dict:
        """Swap the link on a submission that is still waiting for review (e.g. the intern pasted
        the wrong post). Once an admin approves or rejects it, the link is frozen."""
        if not _is_linkedin_url(linkedin_url):
            raise ValueError("Please submit a valid linkedin.com URL.")

        existing = await db.fetch_one(
            "SELECT id, status, linkedin_url FROM submissions WHERE student_id = ? AND batch_id = ? AND week = ?",
            (student_id, batch_id, week),
        )
        if not existing:
            raise ValueError("There's no submission for this week yet.")
        if existing["status"] != "pending":
            raise ValueError("This submission has already been reviewed, so its link can't be changed.")
        if existing["linkedin_url"] == linkedin_url:
            raise ValueError("That's the same link you already submitted.")

        # Guard on status in the UPDATE itself so a review landing between the read above and
        # this write is never overwritten. The queue position (submitted_at) is kept.
        await db.execute(
            "UPDATE submissions SET linkedin_url = ? WHERE id = ? AND status = 'pending'",
            (linkedin_url, existing["id"]),
        )
        after = await db.fetch_one(
            "SELECT status, linkedin_url FROM submissions WHERE id = ?", (existing["id"],)
        )
        if not after or after["status"] != "pending" or after["linkedin_url"] != linkedin_url:
            raise ValueError("This submission was just reviewed, so its link can't be changed.")

        logger.info(
            f"Student {student_id} updated week {week} link for batch {batch_id}: "
            f"{existing['linkedin_url']} -> {linkedin_url}"
        )
        return {"submission_id": existing["id"], "status": "pending", "linkedin_url": linkedin_url}

    async def _sync_completion(self, student_id: int, batch_id: int) -> None:
        """Keep enrollments.status/completed_at in line with the approvals: completed exactly when
        all TOTAL_WEEKS distinct weeks are approved (derived from submissions, the source of truth)."""
        row = await db.fetch_one(
            """SELECT COUNT(DISTINCT week) AS weeks, MAX(reviewed_at) AS last_review
               FROM submissions WHERE student_id = ? AND batch_id = ? AND status = 'approved'""",
            (student_id, batch_id),
        )
        weeks = (row or {}).get("weeks") or 0
        if weeks >= TOTAL_WEEKS:
            await db.execute(
                """UPDATE enrollments SET status = 'completed', completed_at = COALESCE(completed_at, ?)
                   WHERE student_id = ? AND batch_id = ? AND status IN ('enrolled', 'active')""",
                (row["last_review"], student_id, batch_id),
            )
        else:
            await db.execute(
                """UPDATE enrollments SET status = 'enrolled', completed_at = NULL
                   WHERE student_id = ? AND batch_id = ? AND status = 'completed'""",
                (student_id, batch_id),
            )

    async def approve_submission(self, submission_id: int, admin_note: str | None = None) -> dict:
        submission = await db.fetch_one("SELECT * FROM submissions WHERE id = ?", (submission_id,))
        if not submission:
            raise ValueError(f"Submission {submission_id} not found")
        if submission["status"] == "approved":
            return {"submission_id": submission_id, "status": "approved", "already": True}

        now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")  # same format as CURRENT_TIMESTAMP columns
        await db.execute(
            "UPDATE submissions SET status = 'approved', admin_note = ?, reviewed_at = ? WHERE id = ?",
            (admin_note, now, submission_id),
        )

        student_id = submission["student_id"]
        batch_id = submission["batch_id"]
        week = submission["week"]

        existing_progress = await db.fetch_one(
            "SELECT id FROM progress WHERE student_id = ? AND batch_id = ? AND week = ?",
            (student_id, batch_id, week),
        )
        if existing_progress:
            await db.execute(
                """UPDATE progress
                   SET issues_completed = issues_completed + 1,
                       score = score + ?,
                       updated_at = CURRENT_TIMESTAMP
                   WHERE id = ?""",
                (SCORE_PER_APPROVAL, existing_progress["id"]),
            )
        else:
            await db.insert(
                """INSERT INTO progress (student_id, batch_id, week, issues_completed, score)
                   VALUES (?, ?, ?, 1, ?)""",
                (student_id, batch_id, week, SCORE_PER_APPROVAL),
            )

        await self._sync_completion(student_id, batch_id)
        logger.info(f"Approved submission {submission_id} (student {student_id}, week {week}): +{SCORE_PER_APPROVAL} score")
        return {"submission_id": submission_id, "status": "approved"}

    async def reject_submission(self, submission_id: int, admin_note: str | None = None) -> dict:
        submission = await db.fetch_one("SELECT * FROM submissions WHERE id = ?", (submission_id,))
        if not submission:
            raise ValueError(f"Submission {submission_id} not found")

        was_approved = submission["status"] == "approved"
        was_rejected = submission["status"] == "rejected"
        admin_note = (admin_note or "").strip() or DEFAULT_REJECT_NOTE

        now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")  # same format as CURRENT_TIMESTAMP columns
        await db.execute(
            "UPDATE submissions SET status = 'rejected', admin_note = ?, reviewed_at = ? WHERE id = ?",
            (admin_note, now, submission_id),
        )

        if was_approved:
            # Reversing a previously-approved submission — undo the credit so
            # progress/completion_pct stays in sync with submissions.status.
            await db.execute(
                """UPDATE progress
                   SET issues_completed = MAX(0, issues_completed - 1),
                       score = MAX(0, score - ?),
                       updated_at = CURRENT_TIMESTAMP
                   WHERE student_id = ? AND batch_id = ? AND week = ?""",
                (SCORE_PER_APPROVAL, submission["student_id"], submission["batch_id"], submission["week"]),
            )

            await self._sync_completion(submission["student_id"], submission["batch_id"])

        logger.info(f"Rejected submission {submission_id}: {admin_note or ''}")
        result = {"submission_id": submission_id, "status": "rejected", "admin_note": admin_note}
        if was_rejected:
            result["already"] = True
        return result

    async def bulk_approve(self, submission_ids: list[int]) -> list[dict]:
        results = []
        for sid in submission_ids:
            try:
                results.append(await self.approve_submission(sid))
            except ValueError as e:
                results.append({"submission_id": sid, "status": "error", "error": str(e)})
        return results

    async def bulk_reject(self, submission_ids: list[int], admin_note: str | None = None) -> list[dict]:
        results = []
        for sid in submission_ids:
            try:
                results.append(await self.reject_submission(sid, admin_note))
            except ValueError as e:
                results.append({"submission_id": sid, "status": "error", "error": str(e)})
        return results

    async def list_submissions(self, status: str | None = None,
                               student_ids: list[int] | None = None,
                               limit: int | None = None) -> list[dict]:
        """Oldest first. `student_ids` limits it to those students (an indexed lookup per student,
        so it reads only their submissions); an empty list returns nothing.
        With `limit`, the newest reviewed (or submitted) first instead, at most `limit` rows:
        idx_submissions_status_shown serves that order for one status."""
        if student_ids is not None and not student_ids:
            return []
        query = """SELECT sub.*, s.first_name, s.last_name, s.email,
                          COALESCE(b.domain, s.domain) AS domain
                   FROM submissions sub
                   JOIN students s ON sub.student_id = s.id
                   LEFT JOIN batches b ON sub.batch_id = b.id"""
        conditions: list[str] = []
        params: list = []
        if status:
            conditions.append("sub.status = ?")
            params.append(status)
        if student_ids is not None:
            conditions.append(f"sub.student_id IN ({','.join('?' * len(student_ids))})")
            params.extend(student_ids)
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        if limit:
            query += " ORDER BY COALESCE(sub.reviewed_at, sub.submitted_at) DESC, sub.id DESC LIMIT ?"
            params.append(int(limit))
        else:
            query += " ORDER BY sub.submitted_at ASC"
        return await db.fetch_all(query, tuple(params))


# Global service instance
submission_service = SubmissionService()
