"""
SkillMe — One student, everything in one place (admin "student profile" sheet).

Every flag here (started, eligible, paid, payment state, completed) comes from
analytics_service.build_students, run on this one student's rows. So the profile can never
disagree with the Analytics page about the same person. Rows are loaded in two round trips
on Turso: the email lookup, then one fetch_batch for everything else.

Timestamps in the DB are naive UTC. They are returned as ISO strings ending in "Z" so the
browser shows them in the admin's own time zone without guessing.
"""

from __future__ import annotations

from datetime import datetime

from services import analytics_service as an

STAGE_LABELS = (
    ("applied", "Applied"),
    ("enrolled", "Enrolled · offer letter sent"),
    ("first_login", "First sign-in"),
    ("first_task", "First task submitted"),
    ("week1", "Week 1 approved"),
    ("week2", "Week 2 approved"),
    ("week3", "Week 3 approved"),
    ("week4", "Week 4 approved · completed"),
    ("eligible", "Certificate unlocked"),
    ("paid", "Paid for certificate"),
    ("certificate", "Certificate issued"),
)

# What the admin (or the student) should do next, keyed by the first stage not reached yet.
NEXT_STEP = {
    "enrolled": "Waiting for you to shortlist or enroll",
    "first_login": "Enrolled, has not signed in yet",
    "first_task": "Signed in, no task submitted yet",
    "week1": "Working on Week 1",
    "week2": "Working on Week 2",
    "week3": "Working on Week 3",
    "week4": "Working on Week 4",
    "eligible": "Working towards the certificate",
    "paid": "Can buy the certificate, not paid yet",
    "certificate": "Paid, certificate not issued yet",
}


# Most lifecycle emails (application, shortlist, offer, task approved, certificate) are logged
# WITHOUT a student_id, so match those by address too. Rows tied to the same person's other
# track keep their own student_id and stay out. Both halves use an index (MULTI-INDEX OR).
EMAIL_MATCH = "student_id = ? OR (student_id IS NULL AND lower(recipient_email) = lower(?))"


def _iso(v) -> str | None:
    t = v if isinstance(v, datetime) else an.parse_ts(v)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def _one_student_sql() -> str:
    """an.STUDENT_SQL for one student. Its enrollment and certificate rollups are GROUP BY
    subqueries, and SQLite builds them for every student before the outer WHERE picks one:
    4,480 of the ~4,600 Turso rows one profile read (10 Dec). Filtering inside each rollup
    gives the same row for that student. Params: (id, id, id)."""
    sql = an.STUDENT_SQL
    for old, new in (
        ("FROM enrollments GROUP BY student_id) e",
         "FROM enrollments WHERE student_id = ? GROUP BY student_id) e"),
        ("FROM certificates ce GROUP BY ce.student_id) c",
         "FROM certificates ce WHERE ce.student_id = ? GROUP BY ce.student_id) c"),
    ):
        if old not in sql:
            raise RuntimeError(f"analytics STUDENT_SQL changed; update _one_student_sql ({old!r})")
        sql = sql.replace(old, new)
    return _sql_where(sql, "WHERE s.id = ?")


def _sql_where(sql: str, where: str) -> str:
    """Insert a WHERE clause before a trailing ORDER BY (or at the end)."""
    head, sep, tail = sql.rpartition("ORDER BY")
    return f"{head} {where} {sep}{tail}" if sep else f"{sql} {where}"


def _week_rows(subs: list[dict]) -> list[dict]:
    """One entry per week 1-4. If a week was submitted more than once, approved wins, then the newest."""
    by_week: dict[int, dict] = {}
    for x in sorted(subs, key=lambda r: r["id"]):
        cur = by_week.get(x["week"])
        if cur is None or cur["status"] != "approved":
            by_week[x["week"]] = x
    out = []
    for w in range(1, an.TOTAL_WEEKS + 1):
        x = by_week.get(w)
        out.append({
            "week": w,
            "status": x["status"] if x else "not_submitted",
            "linkedin_url": x["linkedin_url"] if x else None,
            "attempts": (x.get("attempts") or 1) if x else 0,
            "submitted_at": _iso(x["submitted_at"]) if x else None,
            "reviewed_at": _iso(x["reviewed_at"]) if x else None,
            "admin_note": x.get("admin_note") if x else None,
            "submission_id": x["id"] if x else None,
        })
    return out


def _stages(s: dict, weeks: list[dict]) -> list[dict]:
    reviewed = {w["week"]: w["reviewed_at"] for w in weeks if w["status"] == "approved"}
    at = {
        "applied": _iso(s["applied_ts"]),
        "enrolled": _iso(s["enrolled_ts"]),
        "first_login": _iso(s["first_login_ts"]),
        "first_task": _iso(s["first_submit_ts"]),
        **{f"week{w}": reviewed.get(w) for w in range(1, an.TOTAL_WEEKS + 1)},
        "eligible": _iso(s["eligible_ts"]),
        "paid": _iso(s["paid_ts"]),
        "certificate": _iso(s["cert_ts"]),
    }
    done = {
        "applied": True,
        "enrolled": s["is_enrolled"],
        "first_login": s["is_started"],
        "first_task": s["has_first_task"],
        **{f"week{w}": w in reviewed for w in range(1, an.TOTAL_WEEKS + 1)},
        "eligible": s["is_eligible"] or s["has_paid"],
        "paid": s["has_paid"],
        "certificate": s["has_cert"],
    }
    out = [{"key": k, "label": label, "done": bool(done[k]), "at": at[k], "missing": False}
           for k, label in STAGE_LABELS]
    # A task can't be submitted without an enrollment and a sign-in. If a task exists but old
    # records lack those, mark them "not recorded" instead of "not done".
    if done["first_task"] or any(w in reviewed for w in range(1, an.TOTAL_WEEKS + 1)):
        for st in out:
            if st["key"] in ("enrolled", "first_login", "first_task") and not st["done"]:
                st["missing"] = True
    return out


def _next_step(s: dict, stages: list[dict], weeks: list[dict], now: datetime) -> dict:
    if s["student_status"] == "dropped" or s["is_dropped"]:
        return {"key": "dropped", "label": "Dropped", "tone": "danger", "since": None, "days": None}
    if s["student_status"] == "rejected":
        return {"key": "rejected", "label": "Not accepted", "tone": "danger", "since": None, "days": None}
    by_key = {st["key"]: st for st in stages}
    if s["has_paid"] and s["has_cert"]:
        # The certificate needs 3 of 4 weeks, so a missing Week 4 after paying is not a blocker.
        extra = "" if s["is_completed"] else f" ({s['weeks_approved']} of {an.TOTAL_WEEKS} weeks approved)"
        return {"key": "done", "label": f"Paid and certified{extra}", "tone": "ok",
                "since": by_key["certificate"]["at"], "days": None}
    if s["has_paid"]:
        pending = by_key["certificate"]
    elif s["is_eligible"]:
        pending = by_key["paid"]
    else:
        pending = next((st for st in stages if not st["done"] and not st["missing"]), by_key["certificate"])
    last = max((an.parse_ts(st["at"].rstrip("Z")) for st in stages if st["done"] and st["at"]), default=None)
    if pending["key"].startswith("week"):
        w = weeks[int(pending["key"][4:]) - 1]
        if w["status"] == "pending" and w["submitted_at"]:
            last = an.parse_ts(w["submitted_at"].rstrip("Z"))  # the review clock starts at submission
    days = round((now - last).total_seconds() / 86400, 1) if last else None
    tone = "info"
    if days is not None and days >= 7:
        tone = "danger"
    elif days is not None and days >= 3:
        tone = "warn"
    label = NEXT_STEP.get(pending["key"], pending["label"])
    if pending["key"] == "enrolled" and s["student_status"] == "shortlisted":
        label = "Shortlisted, waiting for you to enroll"
    if pending["key"].startswith("week"):
        w = weeks[int(pending["key"][4:]) - 1]
        if w["status"] == "pending":
            label = f"Week {w['week']} submitted, waiting for your review"
            tone = "warn" if tone == "info" else tone
        elif w["status"] == "rejected":
            label = f"Week {w['week']} rejected, waiting for them to resubmit"
    return {"key": pending["key"], "label": label, "tone": tone, "since": _iso(last), "days": days}


def _flags(s: dict, weeks: list[dict], emails: dict, requests: dict) -> list[dict]:
    """Things worth the admin's attention, most urgent first."""
    out = []
    if s["is_test"]:
        out.append({"tone": "info", "text": "Marked as a test account: left out of every analytics number."})
    for w in weeks:
        if w["status"] == "pending":
            out.append({"tone": "warn", "text": f"Week {w['week']} is waiting for your review."})
        elif w["status"] == "rejected":
            out.append({"tone": "warn", "text": f"Week {w['week']} was rejected. Waiting for the student to resubmit."})
    if s["pay_state"] == "failed":
        out.append({"tone": "danger", "text": f"Last payment failed: {s['failure_reason'] or 'no reason recorded'}."})
    elif s["pay_state"] == "abandoned":
        out.append({"tone": "warn", "text": "Opened checkout but did not pay."})
    elif s["pay_state"] in ("initiated", "pending"):
        out.append({"tone": "info", "text": "A payment is in progress right now."})
    if emails["hard_bounced"]:
        out.append({"tone": "danger", "text": "Their email address hard-bounced. Emails are not reaching them."})
    elif emails["bounced"]:
        out.append({"tone": "warn", "text": f"{emails['bounced']} email(s) bounced."})
    if emails["spam"]:
        out.append({"tone": "danger", "text": "They marked one of our emails as spam."})
    for kind, label in (("change", "student request"), ("urgent", "urgent request"), ("support", "support message")):
        n = sum(1 for r in requests[kind] if r["status"] in ("pending", "processing", "open"))
        if n:
            out.append({"tone": "warn", "text": f"{n} open {label}{'s' if n > 1 else ''}."})
    if s["has_cert"] and not s["has_paid"]:
        out.append({"tone": "info", "text": "Has a certificate without a recorded payment (issued by admin or before payments)."})
    return out


async def student_profile(db, student_id: int, now: datetime | None = None) -> dict | None:
    now = now or datetime.utcnow()
    # Name changes, other tracks and sign-ins are keyed by email, so one small lookup comes first;
    # everything else is a single batch.
    base = await db.fetch_one("SELECT email FROM students WHERE id = ?", (student_id,))
    if not base:
        return None
    email = base["email"] or ""
    (student_rows, subs_raw, pays, logins, full, subs, enrollments, certs, email_counts, email_last,
     changes, urgent, support, name_changes, others) = await db.fetch_batch([
        (_one_student_sql(), (student_id, student_id, student_id)),
        (_sql_where(an.SUBMISSION_SQL, "WHERE student_id = ?"), (student_id,)),
        (_sql_where(an.PAYMENT_SQL, "WHERE student_id = ?"), (student_id,)),
        (an.LOGIN_SQL + " AND lower(email) = lower(?)", (email,)),
        ("SELECT * FROM students WHERE id = ?", (student_id,)),
        ("""SELECT id, week, status, linkedin_url, COALESCE(attempts, 1) AS attempts, admin_note,
                   submitted_at, reviewed_at FROM submissions WHERE student_id = ? ORDER BY id""", (student_id,)),
        ("""SELECT e.id, e.batch_id, e.status, e.joined_at, e.completed_at, e.payment_unlocked_at,
                   e.reminders_paused_until, b.batch_number, b.domain AS batch_domain, b.start_date, b.end_date
            FROM enrollments e LEFT JOIN batches b ON b.id = e.batch_id
            WHERE e.student_id = ? ORDER BY e.id""", (student_id,)),
        ("SELECT cert_id, batch_id, issued_at, COALESCE(issued_via, 'legacy') AS issued_via FROM certificates "
         "WHERE student_id = ? ORDER BY id", (student_id,)),
        (f"""SELECT COUNT(*) AS total,
                   SUM(CASE WHEN status = 'sent' THEN 1 ELSE 0 END) AS sent,
                   SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed,
                   SUM(CASE WHEN status IN ('queued', 'pending') THEN 1 ELSE 0 END) AS queued,
                   SUM(CASE WHEN delivered_at IS NOT NULL THEN 1 ELSE 0 END) AS delivered,
                   SUM(CASE WHEN opened_at IS NOT NULL THEN 1 ELSE 0 END) AS opened,
                   SUM(CASE WHEN clicked_at IS NOT NULL THEN 1 ELSE 0 END) AS clicked,
                   SUM(CASE WHEN bounced_at IS NOT NULL THEN 1 ELSE 0 END) AS bounced,
                   SUM(CASE WHEN bounce_type = 'hard' THEN 1 ELSE 0 END) AS hard_bounced,
                   SUM(CASE WHEN spam_reported_at IS NOT NULL THEN 1 ELSE 0 END) AS spam
            FROM email_logs WHERE {EMAIL_MATCH}""", (student_id, email)),
        (f"""SELECT id, email_type, subject, status, sent_at, delivered_at, opened_at, clicked_at,
                   bounced_at, bounce_type, error_message
            FROM email_logs WHERE {EMAIL_MATCH} ORDER BY sent_at DESC, id DESC LIMIT 10""", (student_id, email)),
        ("""SELECT id, request_type AS type, reason, status, admin_note, outcome, created_at, resolved_at
            FROM change_requests WHERE student_id = ? ORDER BY id DESC""", (student_id,)),
        ("""SELECT id, request_type AS type, note AS reason, status, admin_note, created_at, resolved_at
            FROM urgent_requests WHERE student_id = ? ORDER BY id DESC""", (student_id,)),
        ("""SELECT id, category AS type, message AS reason, status, admin_note, created_at, resolved_at
            FROM support_requests WHERE student_id = ? ORDER BY id DESC""", (student_id,)),
        ("""SELECT change_number, old_first_name || ' ' || old_last_name AS old_name,
                   new_first_name || ' ' || new_last_name AS new_name, changed_at
            FROM name_changes WHERE email = lower(?) ORDER BY change_number""", (email,)),
        ("""SELECT id, domain, status, created_at FROM students
            WHERE lower(email) = lower(?) AND id != ? ORDER BY id""", (email, student_id)),
    ])
    if not student_rows:
        return None
    s = an.build_students({"students": student_rows, "submissions": subs_raw, "payments": pays,
                           "logins": logins}, now)[0]
    row = full[0]
    weeks = _week_rows(subs)
    stages = _stages(s, weeks)

    counts = {k: int(v or 0) for k, v in (email_counts[0] if email_counts else {}).items()}
    emails = {**{k: counts.get(k, 0) for k in ("total", "sent", "failed", "queued", "delivered", "opened",
                                               "clicked", "bounced", "hard_bounced", "spam")},
              "recent": [{**e, **{k: _iso(e[k]) for k in ("sent_at", "delivered_at", "opened_at",
                                                          "clicked_at", "bounced_at")}} for e in email_last]}
    def _req(rows):
        return [{**r, "created_at": _iso(r["created_at"]), "resolved_at": _iso(r["resolved_at"])} for r in rows]
    requests = {"change": _req(changes), "urgent": _req(urgent), "support": _req(support)}

    login_times = sorted(t for t in (an.parse_ts(l["at"]) for l in logins) if t)
    current = enrollments[-1] if enrollments else None
    active = [e for e in enrollments if e["status"] != "dropped"]
    if active:
        current = active[-1]

    # Timeline: the analytics journey events plus requests, name changes and emails.
    timeline = [{"at": _iso(e["at"]), "type": e["type"], "label": e["label"]}
                for e in an.journey_events(row, enrollments, subs, pays, certs, logins)]
    for kind, rows in requests.items():
        for r in rows:
            timeline.append({"at": r["created_at"], "type": "request", "label": f"{kind.title()} request: {r['type']} ({r['status']})"})
    for n in name_changes:
        timeline.append({"at": _iso(n["changed_at"]), "type": "name", "label": f"Name changed: {n['old_name']} → {n['new_name']}"})
    for e in emails["recent"]:
        timeline.append({"at": e["sent_at"], "type": "email", "label": f"Email: {e['email_type']} ({e['status']})"})
    timeline.sort(key=lambda e: e["at"] or "", reverse=True)

    keep = ("id", "first_name", "last_name", "email", "phone", "country", "country_source", "github_username",
            "linkedin_url", "college", "year_of_study", "domain", "motivation", "referral_source", "referred_by",
            "quiz_score", "quiz_total", "is_test", "utm_source", "utm_medium", "utm_campaign", "utm_content",
            "referral_code", "landing_page", "referrer", "first_touch_source", "last_touch_source",
            "last_touch_campaign", "attribution_captured", "status")
    student = {k: row.get(k) for k in keep}
    student.update(created_at=_iso(row.get("created_at")), updated_at=_iso(row.get("updated_at")),
                   domain_label=s["domain_label"], country_label=s["country_label"], source=s["source_key"])

    return {
        "student": student,
        "summary": {
            "weeks_approved": s["weeks_approved"],
            "submissions": s["submissions"],
            "is_enrolled": s["is_enrolled"],
            "is_started": s["is_started"],
            "is_completed": s["is_completed"],
            "is_eligible": s["is_eligible"],
            "has_paid": s["has_paid"],
            "paid_rupees": s["paid_amount"] / 100,
            "pay_state": s["pay_state"],
            "has_cert": s["has_cert"],
            "last_activity_at": _iso(s["last_activity_ts"]),
            "logins": len(login_times),
            "first_login_at": _iso(login_times[0]) if login_times else None,
            "last_login_at": _iso(login_times[-1]) if login_times else None,
        },
        "stages": stages,
        "next_step": _next_step(s, stages, weeks, now),
        "flags": _flags(s, weeks, emails, requests),
        "enrollment": ({**current, **{k: _iso(current[k]) for k in ("joined_at", "completed_at",
                        "payment_unlocked_at", "reminders_paused_until")}} if current else None),
        "enrollments": len(enrollments),
        "weeks": weeks,
        "payments": [{"id": p["id"], "order_id": p["razorpay_order_id"], "payment_id": p["razorpay_payment_id"],
                      "status": p["status"], "charged": an._charged(p), "amount_rupees": (p["amount"] or 0) / 100,
                      "is_test": bool(p["is_test"]), "at": _iso(p["completed_at"] or p["initiated_at"] or p["created_at"]),
                      "failure_reason": p["failure_reason"], "discount_code": p["discount_code"]}
                     for p in reversed(pays)],
        "certificates": [{**c, "issued_at": _iso(c["issued_at"])} for c in certs],
        "emails": emails,
        "requests": requests,
        "name_changes": [{**n, "changed_at": _iso(n["changed_at"])} for n in name_changes],
        "other_applications": [{**o, "created_at": _iso(o["created_at"])} for o in others],
        "timeline": timeline,
    }
