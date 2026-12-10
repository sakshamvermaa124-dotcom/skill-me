"""
SkillMe — Student API Routes
Public endpoints for student applications, status checks, and LinkedIn task submissions.
"""

import asyncio
import logging
import re
import time

from fastapi import APIRouter, HTTPException, BackgroundTasks, Depends
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from db.database import db
from middleware.student_auth import assert_owns, require_student
from services.auth_service import offer_code, offer_ref, offer_ref_valid
from services.email_service import email_service, _domain_label
from services.submission_service import submission_service
from services.urgent_request_service import urgent_request_service
from services.enrollment_service import (
    TOTAL_WEEKS, application_stage, credentials_state, enrollment_from_application,
    enrollment_service, pick_default_application,
)
from services.name_change_service import NameChangeError, change_name, name_status
from services.stipend_service import StipendError, enter_stipend, stipend_status
from services.doc_dates_service import DocDatesError, change_start_date, doc_dates_status
from services import change_request_service as change_requests
from services import credential_reminder_service as cred_funnel
from services.payment_service import phone_pay_region
from services import pricing
from services.countries import infer_country, normalize_iso

logger = logging.getLogger("skillme.students")
router = APIRouter(prefix="/api/students", tags=["students"])


# ──────────────────────────────────────────────
# Request Models
# ──────────────────────────────────────────────

class Attribution(BaseModel):
    """Marketing attribution captured client-side (attribution.js). Everything is optional."""
    utm_source: str | None = Field(None, max_length=100)
    utm_medium: str | None = Field(None, max_length=100)
    utm_campaign: str | None = Field(None, max_length=150)
    utm_content: str | None = Field(None, max_length=150)
    referral_code: str | None = Field(None, max_length=40)
    landing_page: str | None = Field(None, max_length=300)
    referrer: str | None = Field(None, max_length=300)
    first_touch_source: str | None = Field(None, max_length=100)
    first_touch_at: str | None = Field(None, max_length=40)
    last_touch_source: str | None = Field(None, max_length=100)
    last_touch_campaign: str | None = Field(None, max_length=150)
    last_touch_at: str | None = Field(None, max_length=40)


def _clean(v: str | None) -> str | None:
    v = (v or "").strip()
    return v or None


class ApplicationRequest(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)
    email: str = Field(..., min_length=5, max_length=200)
    phone: str | None = Field(None, max_length=20)
    country: str | None = Field(None, max_length=2, description="ISO 3166-1 alpha-2 picked with the phone code")
    linkedin_url: str | None = Field(None, max_length=300)
    college: str | None = Field(None, max_length=200)
    year_of_study: str | None = Field(None, max_length=50)
    domain: str = Field(..., description="Preferred domain")
    motivation: str | None = Field(None, max_length=1000)
    # "Where did you first hear about SkillMe?" is compulsory (blank or whitespace is rejected).
    # Any text is accepted, not only today's options, so older cached forms keep working.
    referral_source: str = Field(..., max_length=100, pattern=r"\S")
    quiz_score: int | None = Field(None, ge=0, le=100)
    quiz_total: int | None = Field(None, ge=1, le=100)
    attribution: Attribution | None = None


class SubmitTaskRequest(BaseModel):
    student_id: int
    batch_id: int | None = None  # internal enrollment reference, validated server-side
    week: int = Field(..., ge=1, le=4)
    linkedin_url: str = Field(..., max_length=500)


class UpdateNameRequest(BaseModel):
    student_id: int
    first_name: str = Field(..., max_length=200)
    last_name: str = Field(..., max_length=200)


class UpdateStartDateRequest(BaseModel):
    student_id: int
    start_date: str = Field(..., max_length=10, description="YYYY-MM-DD")


class StipendEntryRequest(BaseModel):
    # Optional: without it the seat is tied to the student's own certificate (one click)
    cert_id: str | None = Field(None, max_length=40)


class FunnelStepRequest(BaseModel):
    step: str = Field(..., max_length=40)
    student_id: int
    batch_id: int | None = None


class ChangeRequestBody(BaseModel):
    student_id: int
    request_type: str = Field(..., max_length=20, description="start_date | withdraw | switch_track")
    reason: str = Field(..., max_length=600)
    new_start_date: str | None = Field(None, max_length=10, description="YYYY-MM-DD, for start_date only")


class UrgentRequestRequest(BaseModel):
    student_id: int
    batch_id: int | None = None  # internal enrollment reference, validated server-side
    request_type: str = Field("all", description="certificate | lor | portfolio | all")
    note: str | None = Field(None, max_length=500)


# ──────────────────────────────────────────────
# Applications (one student row per email + track)
# ──────────────────────────────────────────────

def _track_of(app: dict) -> str | None:
    """The track an application is for: its enrollment's (it changes on an approved
    AWS -> DevOps switch), else the one applied for."""
    return app.get("e_domain") or app.get("domain")


def _app_summary(app: dict) -> dict:
    """One internship as the dashboard switcher shows it. Says whether credentials are issued,
    never what they are: certificate IDs and links stay behind the per-internship payment check."""
    from services.task_service import task_service
    domain = _track_of(app)
    return {
        "student_id": app["id"],
        "first_name": app["first_name"],
        "domain": domain,
        "domain_slug": task_service.normalize_domain_slug(domain or "") if domain else None,
        "domain_label": _domain_label(domain or ""),
        "status": app["status"],
        "enrollment_status": app["e_status"],
        "created_at": app["created_at"],
        # under_review | in_progress | completed | closed
        "stage": application_stage(app),
        "weeks_done": int(app["e_weeks_done"] or 0),
        "total_weeks": TOTAL_WEEKS,
        # issued | ready | locked | None
        "credentials": credentials_state(app),
        "start_date": app["e_start_date"],
    }


async def _applications_for_email(email: str) -> list[dict]:
    """Every application made with this email, newest first, with its enrollment state.
    One database query however many internships the person has done."""
    return await enrollment_service.applications_for_email(email)


def _pick_primary(apps: list[dict]) -> dict | None:
    """The application the dashboard opens by default (see pick_default_application)."""
    return pick_default_application(apps)


# ──────────────────────────────────────────────
# Ownership
# ──────────────────────────────────────────────

# By email, not by id: see middleware.student_auth.owns_application.
_assert_owns = assert_owns


# ──────────────────────────────────────────────
# Endpoints
# ──────────────────────────────────────────────

@router.post("/apply", summary="Submit an application")
async def apply(req: ApplicationRequest, background_tasks: BackgroundTasks):
    """
    Submit a new student application.
    This is called by the apply.html form. One application per (email, track): the same
    email can apply to several tracks.
    """
    try:
        req.email = req.email.strip()
        # Compare tracks by their normalized slug so 'Data Science' and 'data-science' (or a
        # case variant) can't create a second application for the same person and track.
        # Both the track applied for and the enrollment's track count: after an approved
        # AWS -> DevOps switch, applying for DevOps again would be a duplicate.
        from services.task_service import task_service
        wanted = task_service.normalize_domain_slug(req.domain)
        same_email = await enrollment_service.applications_for_email(req.email)

        def _same_track(r: dict) -> bool:
            return any(
                d == req.domain or (d and task_service.normalize_domain_slug(d) == wanted)
                for d in (r["domain"], r["e_domain"])
            )

        existing = next((r for r in same_email if _same_track(r)), None)
        if existing:
            return {
                "status": "already_applied",
                "message": "You've already applied for this track with this email.",
                "student_id": existing["id"],
                "current_status": existing["status"],
                "stage": application_stage(existing),
            }

        # A returning intern: the name belongs to the person, not the application. Every row
        # with this email carries the same name (name_change_service keeps them in step and
        # caps changes at 2, then locks the name once a certificate exists), so a new
        # application inherits it. Otherwise a second application could print a different
        # name on documents and side-step both the cap and the lock.
        # name_kept is only a yes/no: this endpoint is public, so echoing the stored name back
        # would let anyone look up the name behind any email address.
        name_kept = False
        if same_email:
            first, last = same_email[0]["first_name"], same_email[0]["last_name"]
            name_kept = (first, last) != (req.first_name.strip(), req.last_name.strip())
            req.first_name, req.last_name = first, last

        # The country picked with the phone code; an older cached form that doesn't send one
        # falls back to a guess from the phone number / college, marked as such.
        country = normalize_iso(req.country)
        country_source = "selected" if country else None
        if not country:
            country, country_source = infer_country(req.phone, req.college)

        a = req.attribution
        # attribution_captured separates "applied before tracking existed" (0, unknown) from
        # "tracked, and the visitor really had no campaign/referrer" (1, direct).
        attr_values = (
            _clean(a.utm_source) if a else None, _clean(a.utm_medium) if a else None,
            _clean(a.utm_campaign) if a else None, _clean(a.utm_content) if a else None,
            ((_clean(a.referral_code) or "").upper() or None) if a else None,
            _clean(a.landing_page) if a else None, _clean(a.referrer) if a else None,
            _clean(a.first_touch_source) if a else None, _clean(a.first_touch_at) if a else None,
            _clean(a.last_touch_source) if a else None, _clean(a.last_touch_campaign) if a else None,
            _clean(a.last_touch_at) if a else None, 1 if a else 0,
        )
        try:
            student_id = await db.insert(
                """INSERT INTO students
                   (first_name, last_name, email, phone, country, country_source, linkedin_url,
                    college, year_of_study, domain, motivation, referral_source,
                    quiz_score, quiz_total, status,
                    utm_source, utm_medium, utm_campaign, utm_content, referral_code,
                    landing_page, referrer, first_touch_source, first_touch_at,
                    last_touch_source, last_touch_campaign, last_touch_at, attribution_captured)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'applied',
                           ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    req.first_name,
                    req.last_name,
                    req.email,
                    req.phone,
                    country,
                    country_source,
                    req.linkedin_url,
                    req.college,
                    req.year_of_study,
                    req.domain,
                    req.motivation,
                    req.referral_source.strip(),
                    req.quiz_score,
                    req.quiz_total,
                    *attr_values,
                ),
            )
        except Exception as e:
            # A database not yet migrated (scripts/migrate_multi_domain.py) still has
            # UNIQUE(email), so a second track can't be stored there.
            if "unique" in str(e).lower():
                raise HTTPException(
                    status_code=409,
                    detail="You already have an application with this email. Applying for a second track "
                           "isn't available yet; please write to admin@skill-me-intern.in.",
                )
            raise

        # A referral code that matches a real student links the new application to its referrer.
        code = attr_values[4]
        if code:
            referrer_row = await db.fetch_one("SELECT student_id FROM referral_codes WHERE code = ?", (code,))
            if referrer_row and referrer_row["student_id"] != student_id:
                await db.execute(
                    """INSERT INTO referral_conversions
                       (referrer_student_id, referred_student_id, referred_email, status)
                       VALUES (?, ?, ?, 'applied')""",
                    (referrer_row["student_id"], student_id, req.email),
                )

        # Fire confirmation email in the background (non-blocking)
        background_tasks.add_task(
            email_service.send_application_confirmation,
            first_name=req.first_name,
            last_name=req.last_name,
            email=req.email,
            domain=req.domain,
        )

        return {
            "status": "applied",
            "message": "Application submitted! If you're shortlisted, you'll hear from us within 48 hours.",
            "student_id": student_id,
            # True when the email already had an internship and its stored name replaced the typed one.
            "name_kept": name_kept,
            # How many internships this email now holds (1 = first-time applicant).
            "internship_count": len(same_email) + 1,
        }
    except HTTPException:
        raise
    except Exception:
        logger.exception("Application submit failed for %s", req.email)
        raise HTTPException(status_code=500, detail="Something went wrong on our side. Please try again in a minute.")


@router.get("/status/{email}", summary="Check application status")
async def check_status(email: str):
    """Public status lookup for the apply page: every track applied for with this email."""
    rows = await _applications_for_email(email)
    if not rows:
        raise HTTPException(status_code=404, detail="No application found with this email")
    apps = [_app_summary(a) for a in rows]
    primary = _app_summary(_pick_primary(rows))

    # Public endpoint: only what the apply page's status view needs, nothing personal.
    return {
        "applications": [
            {k: a[k] for k in ("domain", "domain_label", "status", "enrollment_status", "created_at")}
            for a in apps
        ],
        # Single-application shape kept for older pages
        "student": {
            "first_name": primary["first_name"],
            "status": primary["status"],
            "created_at": primary["created_at"],
        },
        "enrollments": (
            [{"domain": primary["domain"], "enrollment_status": primary["enrollment_status"]}]
            if primary["enrollment_status"] else []
        ),
    }


@router.get("/applications", summary="The signed-in student's applications")
async def my_applications(me: dict = Depends(require_student)):
    """Every track this email has applied for, plus the one the dashboard should open."""
    apps = await _applications_for_email(me["email"])
    primary = _pick_primary(apps)
    return {
        "applications": [_app_summary(a) for a in apps],
        "default_student_id": primary["id"] if primary else None,
    }


@router.get("/dashboard", summary="Everything the dashboard needs, in one request")
async def my_dashboard(student_id: int | None = None, me: dict = Depends(require_student)):
    """The signed-in person's internships plus the full progress view of one of them.

    Replaces /applications + /progress/id/{id} + /payments/status/{id}/{batch} (3 requests,
    ~15 sequential database round trips) with one request: one query for every internship
    (which also carries the chosen one's own row and enrollment), then the rest in parallel.

    `student_id` picks the internship (the dashboard's switcher, or an email's ?sid= link). It
    must be one of the person's own, otherwise 403. Without it, the default one opens.
    """
    apps = await _applications_for_email(me["email"])
    if not apps:
        raise HTTPException(status_code=404, detail="Student not found with this email.")
    default = _pick_primary(apps)
    if student_id is None:
        chosen = default
    else:
        chosen = next((a for a in apps if int(a["id"]) == int(student_id)), None)
        if chosen is None:
            raise HTTPException(status_code=403, detail="You can only access your own internship.")
    payload = await _progress_for_student(_student_row(chosen), enrollment_from_application(chosen))
    payload["applications"] = [_app_summary(a) for a in apps]
    payload["default_student_id"] = default["id"]
    return payload


@router.get("/apply-profile", summary="Details to pre-fill a returning intern's next application")
async def apply_profile(me: dict = Depends(require_student)):
    """What the apply form pre-fills for someone who already has a SkillMe internship, plus the
    tracks they already hold (so the quiz can mark them). Their own details only."""
    from services.task_service import task_service
    apps = await _applications_for_email(me["email"])
    if not apps:
        raise HTTPException(status_code=404, detail="Student not found with this email.")
    latest = apps[0]
    tracks = {task_service.normalize_domain_slug(t) for a in apps for t in (a["domain"], a["e_domain"]) if t}
    return {
        "first_name": latest["first_name"],
        "last_name": latest["last_name"],
        "email": latest["email"],
        "phone": latest.get("phone"),
        "country": latest.get("country"),
        "linkedin_url": latest.get("linkedin_url"),
        "college": latest.get("college"),
        "year_of_study": latest.get("year_of_study"),
        "referral_source": latest.get("referral_source"),
        "tracks": sorted(tracks),
    }


@router.get("/progress/{email}", summary="Get student progress")
async def get_progress(email: str, me: dict = Depends(require_student)):
    """The signed-in student's progress for their main application (see /applications)."""
    if email.strip().lower() != (me["email"] or "").lower():
        raise HTTPException(status_code=403, detail="You can only access your own internship.")
    primary = _pick_primary(await _applications_for_email(email))
    if not primary:
        raise HTTPException(status_code=404, detail="Student not found with this email.")
    return await _progress_for_student(_student_row(primary), enrollment_from_application(primary))


def _student_row(app: dict) -> dict:
    """The plain students row inside an applications_for_email() row (drops the e_* columns)."""
    return {k: v for k, v in app.items() if not k.startswith("e_")}


def _pay_region(student: dict) -> str | None:
    """'in' | 'intl' | None. The stored country wins; the phone number is the fallback."""
    country = normalize_iso(student.get("country"))
    if country:
        return "in" if country == "IN" else "intl"
    return phone_pay_region(student.get("phone"))


_LOOKUP = object()  # sentinel: "look the enrollment up", distinct from None ("not enrolled")


async def _none():
    return None


async def _progress_for_student(student: dict, enrollment=_LOOKUP) -> dict:
    # Everything on the dashboard is scoped to ONE internship (one students row and its single
    # current enrollment), so rows from another internship, or an old/dropped enrollment, can
    # never leak in: every query below filters on this student_id AND this batch_id.
    if enrollment is _LOOKUP:
        enrollment = await enrollment_service.get_current_enrollment(student["id"])
    batch_id = enrollment["batch_id"] if enrollment else None

    async def _work_rows():
        if not enrollment:
            return [], [], []
        # One round trip for all three (a single Turso pipeline call).
        return await db.fetch_batch([
            ("""SELECT week, issues_completed, score, ? AS domain, ? AS batch_id, ? AS start_date
                FROM progress
                WHERE student_id = ? AND batch_id = ?
                ORDER BY week""",
             (enrollment["domain"], batch_id, enrollment["start_date"], student["id"], batch_id)),
            ("""SELECT id, week, linkedin_url, status, admin_note, feedback,
                       submitted_at, reviewed_at, ? AS domain
                FROM submissions
                WHERE student_id = ? AND batch_id = ?
                ORDER BY week ASC""",
             (enrollment["domain"], student["id"], batch_id)),
            ("SELECT 1 AS paid FROM payments WHERE student_id = ? AND batch_id = ? AND status = 'paid' LIMIT 1",
             (student["id"], batch_id)),
        ])

    # Independent reads, run side by side instead of one after another.
    (progress, submissions, paid_rows), name_st, stipend_st, dates_st, changes_st = await asyncio.gather(
        _work_rows(),
        name_status(student["email"]),
        stipend_status(student["email"]),
        doc_dates_status(student["id"], batch_id),
        change_requests.status_for_student(student["id"]) if enrollment else _none(),
    )
    if enrollment and not progress and enrollment["status"] != "dropped":
        # No approved work yet — still expose the enrollment so the dashboard can load tasks
        progress = [{
            "week": 1, "issues_completed": 0, "score": 0,
            "domain": enrollment["domain"], "batch_id": batch_id,
            "start_date": enrollment["start_date"],
        }]

    primary_domain = student.get("domain") or (enrollment["domain"] if enrollment else "Web Development")
    payment_unlocked = bool(enrollment and enrollment["payment_unlocked_at"])

    return {
        "student": {
            "id": student["id"],
            "first_name": student["first_name"],
            "last_name": student["last_name"],
            "name": f"{student['first_name']} {student['last_name']}",
            "email": student["email"],
            "domain": primary_domain,
            "college": student.get("college"),
            "offer_ref": offer_ref(student["id"]),
            # Whether / how often the name printed on their documents can still be changed.
            "name_change": name_st,
            # Top-performer stipend: {eligible, entered, entry}. One seat per person.
            "stipend": stipend_st,
            # Joining / completion dates on the documents, and the window the student may
            # move the joining date within. None until a certificate is issued.
            "doc_dates": dates_st,
            # One-chance requests (later start, withdraw, AWS -> DevOps) and their answers.
            "change_requests": changes_st,
            # 'in' | 'intl' | None — picks the default payment options (cards only abroad).
            "pay_region": _pay_region(student),
            # The one certificate price this student sees and pays ({currency, amount, label}).
            # None when we can't tell their country: the dashboard then picks from
            # cert_price_options by the browser's timezone, and create-order does the same.
            "cert_price": (cert_price := pricing.price_for_student(student)),
            "cert_price_options": pricing.price_options() if cert_price is None else None,
        },
        "progress": [dict(p) for p in progress],
        "submissions": [dict(s) for s in submissions],
        "summary": {
            "total_tasks": 4,
            # Count of distinct weeks with any credit (not a raw sum) — this stays correct
            # both for legacy weeks that had multiple merged PRs and for the new one-
            # submission-per-week model, where issues_completed can only ever be 0 or 1.
            "completed_tasks": len({int(p["week"]) for p in progress if int(p["issues_completed"]) > 0}),
            "completion_pct": min(100, round(
                len({int(p["week"]) for p in progress if int(p["issues_completed"]) > 0}) / 4 * 100
            )),
            "payment_unlocked": payment_unlocked,
            # 'paid' | 'unpaid' for THIS internship's credentials. Read in the same request, so
            # the dashboard needs no separate /payments/status call to decide what to show.
            "payment_status": "paid" if paid_rows else "unpaid",
            # None (not enrolled yet) | active | completed | dropped — lets the dashboard
            # tell "under review" apart from "no longer active".
            "enrollment_status": enrollment["status"] if enrollment else None,
            "application_status": student["status"],
        },
    }


@router.get("/progress/id/{student_id}", summary="Get student progress by ID")
async def get_progress_by_id(student_id: int, me: dict = Depends(require_student)):
    """Progress for one of the signed-in student's applications."""
    await _assert_owns(me, student_id)
    student = await db.fetch_one(
        "SELECT * FROM students WHERE id = ?", (student_id,)
    )
    if not student:
        raise HTTPException(status_code=404, detail="Student not found.")

    return await _progress_for_student(student)


@router.get("/offer/{student_id}/{ref}", summary="Verify an offer letter (public, signed reference)")
async def verify_offer(student_id: int, ref: str):
    """What a college HOD sees after scanning the QR on an offer letter / NOC pack.
    Needs the signed `ref` printed on the letter, so ids can't be enumerated."""
    if not offer_ref_valid(student_id, ref):
        raise HTTPException(status_code=404, detail="Offer letter not found.")
    student = await db.fetch_one(
        "SELECT id, first_name, last_name, college, domain, status FROM students WHERE id = ?",
        (student_id,),
    )
    if not student:
        raise HTTPException(status_code=404, detail="Offer letter not found.")
    enrollment = await enrollment_service.get_current_enrollment(student_id)
    if not enrollment:
        raise HTTPException(status_code=404, detail="No offer has been issued for this reference.")
    return {
        "valid": True,
        "offer_code": offer_code(student_id),
        "name": f"{student['first_name']} {student['last_name']}",
        "college": student["college"],
        "domain": enrollment["domain"] or student["domain"],
        "domain_label": _domain_label(enrollment["domain"] or student["domain"] or ""),
        "enrollment_status": enrollment["status"],
        "start_date": enrollment["start_date"],
    }


@router.put("/name", summary="Change the name printed on the student's documents")
async def update_name(req: UpdateNameRequest, me: dict = Depends(require_student)):
    """
    Corrects the name on the offer letter, certificate, LOR, portfolio and every email sent
    from now on (they all read the name at render/send time). Allowed twice per person, and
    only until a certificate is paid for or issued.
    """
    await _assert_owns(me, req.student_id)
    try:
        result = await change_name(req.student_id, req.first_name, req.last_name)
    except NameChangeError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return {k: result[k] for k in ("first_name", "last_name", "name", "previous_name", "name_change")}


@router.put("/start-date", summary="Move the joining date printed on the student's documents earlier")
async def update_start_date(req: UpdateStartDateRequest, me: dict = Depends(require_student)):
    """
    The offer letter shows the joining date; the certificate and LOR show joining date to
    joining date + 1 month. A certificate holder may move the joining date earlier, down to
    one month before the day the certificate was issued (see doc_dates_service).
    """
    await _assert_owns(me, req.student_id)
    enrollment = await enrollment_service.get_current_enrollment(req.student_id)
    if not enrollment:
        raise HTTPException(status_code=404, detail="No internship found.")
    try:
        return await change_start_date(req.student_id, enrollment["batch_id"], req.start_date)
    except DocDatesError as e:
        raise HTTPException(status_code=e.status, detail=e.message)


@router.post("/change-requests", summary="Ask for one change to the internship (reviewed by an admin)")
async def create_change_request(req: ChangeRequestBody, me: dict = Depends(require_student)):
    """
    Files one request for a later start date, withdrawal, or (active Cloud / AWS interns only) a
    switch to DevOps. Each kind can be asked once per internship and one can be under review at a
    time. An admin approves or rejects it; approving applies the change automatically.
    Returns the updated Requests card state.
    """
    await _assert_owns(me, req.student_id)
    try:
        return await change_requests.create_request(
            req.student_id, req.request_type, req.reason, req.new_start_date
        )
    except change_requests.ChangeRequestError as e:
        raise HTTPException(status_code=e.status, detail=e.message)


@router.get("/stipend", summary="The signed-in student's stipend eligibility and seat")
async def get_stipend(me: dict = Depends(require_student)):
    return await stipend_status(me["email"])


@router.post("/stipend/enter", summary="Confirm a stipend seat with the student's own certificate")
async def enter_stipend_round(
    background_tasks: BackgroundTasks, req: StipendEntryRequest | None = None,
    me: dict = Depends(require_student),
):
    """
    Claims the person's one seat in the top-performer stipend round, tied to their own
    certificate (or to `cert_id`, which must also be theirs). Each person can enter once and
    each certificate can claim one seat. Sends an "entry confirmed" email.
    """
    req = req or StipendEntryRequest()
    try:
        result = await enter_stipend(me["email"], req.cert_id)
    except StipendError as e:
        if e.code == "already_entered":
            return JSONResponse(
                status_code=409,
                content={"detail": e.message, "code": e.code, "entry": e.entry},
            )
        raise HTTPException(status_code=e.status, detail=e.message)

    s = result["student"]
    background_tasks.add_task(
        email_service.send_stipend_entry_confirmed,
        first_name=s["first_name"],
        last_name=s["last_name"],
        email=s["email"],
        domain=s["domain"] or "",
        cert_id=result["entry"]["cert_id"],
    )
    return {"entered": True, "entry": result["entry"]}


@router.post("/funnel", status_code=204, summary="Record a credential-funnel step (once per enrollment)")
async def record_funnel_step(req: FunnelStepRequest, me: dict = Depends(require_student)):
    """
    The dashboard reports where a student is on the way to paying and taking a stipend seat
    (saw the offer, opened checkout, pressed pay, opened the seat form, came from an email).
    Each step is stored once per enrollment, so repeats and refreshes never inflate it.
    """
    if req.step not in cred_funnel.FUNNEL_STEPS:
        raise HTTPException(status_code=400, detail="Unknown step.")
    await _assert_owns(me, req.student_id)
    batch_id = await enrollment_service.resolve_batch_id(req.student_id, req.batch_id)
    await cred_funnel.track_step({"id": req.student_id, "email": me["email"]}, req.step, batch_id)
    return Response(status_code=204)


@router.post("/submit-task", summary="Submit a LinkedIn post URL for a week's task")
async def submit_task(
    req: SubmitTaskRequest, background_tasks: BackgroundTasks, me: dict = Depends(require_student)
):
    """
    Student submits a LinkedIn post URL for a given week's task.
    The submission is queued as 'pending' until an admin reviews it, and the student is
    emailed automatic feedback for that task.
    """
    await _assert_owns(me, req.student_id)
    batch_id = await enrollment_service.resolve_batch_id(req.student_id, req.batch_id)
    if not batch_id:
        raise HTTPException(status_code=400, detail="You are not enrolled in an internship yet.")
    try:
        result = await submission_service.submit_linkedin_url(
            student_id=req.student_id,
            batch_id=batch_id,
            week=req.week,
            linkedin_url=req.linkedin_url,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    from services.activation_events import track_submission  # additive, never raises
    await track_submission(req.student_id, batch_id, req.week)

    student = await db.fetch_one(
        """SELECT s.first_name, s.last_name, s.email, COALESCE(b.domain, s.domain) AS domain
           FROM students s LEFT JOIN batches b ON b.id = ?
           WHERE s.id = ?""",
        (batch_id, req.student_id),
    )
    if student:
        background_tasks.add_task(
            email_service.send_submission_feedback,
            first_name=student["first_name"],
            last_name=student["last_name"],
            email=student["email"],
            domain=student["domain"] or "web-dev",
            week=req.week,
            feedback=result["feedback"],
            student_id=req.student_id,
            batch_id=batch_id,
        )
    return result


@router.put("/submit-task", summary="Change the LinkedIn link on a submission still pending review")
async def update_task_link(req: SubmitTaskRequest, me: dict = Depends(require_student)):
    """
    Lets a student fix a wrong link before an admin has approved or rejected the submission.
    Keeps the submission's place in the review queue and doesn't re-send the feedback email.
    """
    await _assert_owns(me, req.student_id)
    batch_id = await enrollment_service.resolve_batch_id(req.student_id, req.batch_id)
    if not batch_id:
        raise HTTPException(status_code=400, detail="You are not enrolled in an internship yet.")
    try:
        return await submission_service.update_pending_url(
            student_id=req.student_id,
            batch_id=batch_id,
            week=req.week,
            linkedin_url=req.linkedin_url,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/urgent-request", summary="Request 24h expedited certificate/LOR/portfolio processing")
async def create_urgent_request(req: UrgentRequestRequest, me: dict = Depends(require_student)):
    """
    Student requests urgent (24h) processing of their certificate, LOR, or portfolio.
    Open to students below the payment threshold (3 of 4 tasks approved), who don't otherwise have direct
    payment access — an admin reviews and, if fulfilled, unlocks payment for them.
    """
    await _assert_owns(me, req.student_id)
    batch_id = await enrollment_service.resolve_batch_id(req.student_id, req.batch_id)
    if not batch_id:
        raise HTTPException(status_code=400, detail="You are not enrolled in an internship yet.")
    try:
        return await urgent_request_service.create_request(
            student_id=req.student_id,
            batch_id=batch_id,
            request_type=req.request_type,
            note=req.note,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/urgent-request/status/{student_id}/{batch_id}", summary="Get latest urgent request status")
async def get_urgent_request_status(student_id: int, batch_id: int, me: dict = Depends(require_student)):
    """Returns the student's most recent urgent request, or null if none exists."""
    await _assert_owns(me, student_id)
    resolved = await enrollment_service.resolve_batch_id(student_id, batch_id)
    if not resolved:
        return {"request": None}
    row = await db.fetch_one(
        """SELECT * FROM urgent_requests
           WHERE student_id = ? AND batch_id = ?
           ORDER BY created_at DESC, id DESC LIMIT 1""",
        (student_id, resolved),
    )
    return {"request": dict(row) if row else None}


# Only links that open an actual LinkedIn post — some approved submissions point at a
# profile or the feed instead, and those must never be shown as "proof of work".
_LINKEDIN_POST_RE = re.compile(
    r"^https?://(?:[a-z]{2,3}\.)?(?:www\.)?linkedin\.com/"
    r"(?:posts/[^/?#\s]+|feed/update/urn:li:(?:activity|share|ugcPost):\d+)",
    re.IGNORECASE,
)


# Public homepage feeds are read by every visitor (the activity feed re-polls every minute),
# and each call scans thousands of rows. Turso bills per row read, so successful answers are
# kept in memory for a few minutes: database reads then stay flat however many people visit.
_PUBLIC_CACHE_TTL = 300  # seconds: the "recently approved" list, so "5m ago" stays honest
_SLOW_CACHE_TTL = 1800   # seconds: the wall, which changes a few times a day
_public_cache: dict = {}


def _cache_get(key, ttl: int = _PUBLIC_CACHE_TTL):
    hit = _public_cache.get(key)
    if hit and time.monotonic() - hit[0] < ttl:
        return hit[1]
    return None


def _cache_put(key, value):
    _public_cache[key] = (time.monotonic(), value)
    return value


_WALL_FIRST_ROWS = 60  # usually enough for 12 posts; Turso reads 2 rows per submission (+ its student)
_WALL_MAX_ROWS = 300


async def _wall_rows(n: int) -> list[dict]:
    return await db.fetch_all(
        """SELECT s.student_id, s.week, s.linkedin_url, s.reviewed_at,
                  st.first_name, st.last_name, st.college, st.domain
           FROM submissions s
           JOIN students st ON st.id = s.student_id
           WHERE s.status = 'approved'
           ORDER BY COALESCE(s.reviewed_at, s.submitted_at) DESC
           LIMIT ?""",
        (n,),
    )


@router.get("/wall", summary="Wall of work: latest approved LinkedIn posts, one per student")
async def get_wall_of_work(limit: int = 12):
    limit = max(1, min(limit, 30))
    cached = _cache_get(("wall", limit), _SLOW_CACHE_TTL)
    if cached is not None:
        return cached
    try:
        # Newest first, so the posts found in the first 60 rows are exactly the ones the full
        # 300 would give. Only read the full 300 (600 Turso rows) when 60 weren't enough.
        rows = await _wall_rows(_WALL_FIRST_ROWS)
        posts = _wall_posts(rows, limit)
        if len(posts) < limit and len(rows) == _WALL_FIRST_ROWS:
            posts = _wall_posts(await _wall_rows(_WALL_MAX_ROWS), limit)
    except Exception as e:
        logger.warning("wall of work failed: %s", e)
        return {"posts": []}
    return _cache_put(("wall", limit), {"posts": posts})


def _wall_posts(rows: list[dict], limit: int) -> list[dict]:
    """The newest real LinkedIn post per student, at most `limit` of them."""
    posts, seen = [], set()
    for r in rows:
        url = (r["linkedin_url"] or "").strip()
        if r["student_id"] in seen or not _LINKEDIN_POST_RE.match(url):
            continue
        seen.add(r["student_id"])
        fname = (r["first_name"] or "").strip().capitalize()
        lname = (r["last_name"] or "").strip()
        posts.append({
            "name": f"{fname} {lname[0].upper()}." if fname and lname else (fname or "SkillMe Intern"),
            "college": (r["college"] or "").strip()[:60],
            "domain": _domain_label((r["domain"] or "web-dev").strip()),
            "week": r["week"],
            "url": url,
        })
        if len(posts) >= limit:
            break
    return posts


# Homepage counts. The page shows two: approved tasks and colleges. Counting them from scratch
# reads every approved submission and every student (~3,600 Turso rows in Dec), so instead:
# - colleges: keep the set of college names and, on each refresh, read only students added
#   since the last one (their id is above the highest id seen). Colleges are never edited.
# - approved: recount only when the newest approval changed (every approval stamps a new
#   reviewed_at, and the feed reads the newest one anyway), at most once per 30 minutes.
# Deleting a student or reversing an approval isn't seen by either shortcut, so both are
# recounted from scratch at least every 6 hours. One Render process, so module state is fine.
_APPROVED_RECOUNT_MIN = 1800  # seconds: as fresh as the old 30-minute cache
_STATS_FULL_RECOUNT = 6 * 3600
_stats_state: dict = {}


def _is_college(value) -> bool:
    # Same test as SQL's `college IS NOT NULL AND TRIM(college) != ''` (TRIM strips spaces only).
    return value is not None and str(value).strip(" ") != ""


async def _public_stats(newest) -> dict:
    """newest = (id, shown_at) of the newest approved submission, or None if there are none."""
    st, now = _stats_state, time.monotonic()
    if not st or now - st["full_at"] >= _STATS_FULL_RECOUNT:
        top = await db.fetch_one("SELECT MAX(id) AS m FROM students")  # before the scan: no gap
        rows = await db.fetch_all(
            "SELECT DISTINCT college FROM students WHERE college IS NOT NULL AND TRIM(college) != ''")
        approved = await db.fetch_one("SELECT count(id) AS count FROM submissions WHERE status = 'approved'")
        st.clear()
        st.update(full_at=now, approved_at=now, newest=newest,
                  max_id=(top["m"] if top else None) or 0,
                  colleges={r["college"] for r in rows},
                  approved=approved["count"] if approved else 0)
    else:
        new = await db.fetch_all("SELECT id, college FROM students WHERE id > ? ORDER BY id", (st["max_id"],))
        st["colleges"].update(r["college"] for r in new if _is_college(r["college"]))
        if new:
            st["max_id"] = max(st["max_id"], new[-1]["id"])
        if newest != st["newest"] and now - st["approved_at"] >= _APPROVED_RECOUNT_MIN:
            approved = await db.fetch_one("SELECT count(id) AS count FROM submissions WHERE status = 'approved'")
            st.update(approved=approved["count"] if approved else 0, approved_at=now, newest=newest)
    return {"total_submissions_approved": st["approved"], "total_colleges": len(st["colleges"])}


@router.get("/public-activity", summary="Get live public proof-of-work activity feed")
async def get_public_activity():
    """
    Real platform metrics and the latest admin-approved submissions (names anonymised,
    no photos). Every number and entry comes from the database — nothing is padded or
    invented, so an empty or small feed is expected early on.
    """
    import datetime

    def _time_ago(ts) -> str:
        try:
            then = datetime.datetime.fromisoformat(str(ts).replace("Z", "").split(".")[0])
        except ValueError:
            return "Recently"
        minutes = int((datetime.datetime.utcnow() - then).total_seconds() // 60)
        if minutes < 1:
            return "Just now"
        if minutes < 60:
            return f"{minutes}m ago"
        if minutes < 60 * 24:
            return f"{minutes // 60}h ago"
        return f"{minutes // (60 * 24)}d ago"

    cached = _cache_get("public-activity")
    if cached is not None:
        return cached
    try:
        activities = []
        recent_subs = await db.fetch_all(
            """SELECT s.id, s.week, s.submitted_at, s.reviewed_at,
                      st.first_name, st.last_name, st.college, st.domain
               FROM submissions s
               JOIN students st ON s.student_id = st.id
               WHERE s.status = 'approved'
               ORDER BY COALESCE(s.reviewed_at, s.submitted_at) DESC LIMIT 12"""
        )
        newest = recent_subs[0] if recent_subs else None
        stats = await _public_stats(
            (newest["id"], newest["reviewed_at"] or newest["submitted_at"]) if newest else None)
        for sub in recent_subs:
            fname = (sub["first_name"] or "").strip()
            lname = (sub["last_name"] or "").strip()
            initials = f"{fname[0].upper() if fname else 'S'}{lname[0].upper() if lname else 'M'}"
            anon_name = f"{fname.capitalize()} {lname[0].upper()}." if (fname and lname) else "Student Contributor"
            college = (sub["college"] or "Engineering College").strip()
            if len(college) > 20 and "(" in college:
                college = college.split("(")[0].strip()

            domain_raw = (sub["domain"] or "web-dev").lower()
            domain_name = _domain_label(domain_raw)
            week = sub["week"] or 1

            activities.append({
                "id": f"db-sub-{sub['id']}",
                "type": "submission_approved",
                "student_initials": initials,
                "student_name": anon_name,
                "college": college[:24],
                "domain": domain_name,
                "domain_slug": domain_raw,
                "badge_text": f"Week {week} Approved",
                "action_text": f"had their Week {week} milestone approved",
                "time_ago": _time_ago(sub["reviewed_at"] or sub["submitted_at"]),
                "icon": "check-circle",
                "verified": True
            })

        return _cache_put("public-activity", {
            "status": "success",
            "stats": stats,
            "activities": activities,
            "timestamp": datetime.datetime.utcnow().isoformat()
        })
    except Exception as e:
        logger.warning("public-activity failed: %s", e)
        return {"status": "unavailable", "stats": None, "activities": []}
