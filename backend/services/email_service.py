"""
SkillMe — Email Service (Brevo SMTP relay)
Sends branded HTML emails for key student lifecycle events.

All public methods are async and never raise — email failures are logged
but never propagate to crash the calling API endpoint.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import smtplib
import ssl
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from config import settings

logger = logging.getLogger(__name__)

# ── Template engine ─────────────────────────────────────────────────────────
_TEMPLATE_DIR = Path(__file__).parent.parent / "templates" / "emails"

_jinja_env = Environment(
    loader=FileSystemLoader(str(_TEMPLATE_DIR)),
    autoescape=select_autoescape(["html"]),
)


def dashboard_link(student_id: int | None = None, src: str | None = None, anchor: str | None = None) -> str:
    """Dashboard URL that opens one specific internship.

    One person can hold several internships under one email (one students row each). `sid`
    tells the dashboard which one the email is about; it opens it only if it belongs to the
    signed-in person, so the link can never show anyone else's internship."""
    params = []
    if student_id:
        params.append(f"sid={int(student_id)}")
    if src:
        params.append(f"from={src}")
    url = f"{settings.frontend_url}/dashboard.html" + (f"?{'&'.join(params)}" if params else "")
    return url + (f"#{anchor}" if anchor else "")


def _render(template_name: str, **ctx) -> str:
    """Render a Jinja2 HTML email template with the given context.
    Pass student_id=... and the default dashboard button opens that internship."""
    ctx.setdefault("frontend_url", settings.frontend_url)
    ctx.setdefault("dashboard_url", dashboard_link(ctx.get("student_id")))
    tpl = _jinja_env.get_template(template_name)
    return tpl.render(**ctx)


# ── SMTP sender (sync, called inside asyncio.to_thread) ─────────────────────

def _accounts() -> list[tuple[str, str]]:
    """All configured Brevo SMTP accounts as (login, smtp_key), primary first."""
    accounts: list[tuple[str, str]] = []
    if settings.smtp_user and settings.smtp_password:
        accounts.append((settings.smtp_user, settings.smtp_password))
    raw = (settings.smtp_extra_accounts or "").strip()
    if raw:
        try:
            for item in json.loads(raw):
                user, pwd = item.get("user"), item.get("password")
                if user and pwd and all(user != a[0] for a in accounts):
                    accounts.append((user, pwd))
        except Exception as exc:
            logger.error("SMTP_EXTRA_ACCOUNTS is not valid JSON, ignoring it: %s", exc)
    return accounts


# Brevo accepts over-quota mail over SMTP and then silently never delivers it, so we must never
# hand mail to an account that is out of quota. Two sources, best first:
#   1. Brevo's own remaining-credits counter (v3 /account), for every account whose REST API key
#      is configured. This is the truth: it includes sends we don't log (other apps, local runs).
#   2. Our email_logs count since 00:00 UTC, when Brevo's free-plan daily cap resets. A rolling 24h
#      count was tried and leaked: as yesterday's sends aged out it reported free slots while Brevo
#      still said 0, and ~70 mails went to an exhausted account and were dropped.

_REFUSAL_TTL = timedelta(hours=24)
_CREDITS_TTL = timedelta(seconds=60)          # re-ask Brevo at most once a minute per key
_CREDITS_STALE_AFTER = timedelta(minutes=10)  # keep using a last-known value through API blips
_BREVO_ACCOUNT_URL = "https://api.brevo.com/v3/account"


def _quota_day_start_utc() -> str:
    """Start of Brevo's current quota day (00:00 UTC) as a 'YYYY-MM-DD HH:MM:SS' string (matches sent_at)."""
    now = datetime.now(timezone.utc)
    return now.replace(hour=0, minute=0, second=0, microsecond=0).strftime("%Y-%m-%d %H:%M:%S")


def _api_keys() -> list[str]:
    """Brevo REST API keys (one per Brevo account; order doesn't matter — each is matched to its SMTP login)."""
    keys = [settings.brevo_api_key] + (settings.brevo_extra_api_keys or "").split(",")
    seen: list[str] = []
    for k in keys:
        k = (k or "").strip()
        if k and k not in seen:
            seen.append(k)
    return seen


# SMTP login -> (credits left, when fetched). Decremented locally on each send between refreshes.
_credits: dict[str, tuple[int, datetime]] = {}
# API key -> when it was last fetched (so a key whose account has no sendLimit plan isn't re-fetched every send)
_key_fetched_at: dict[str, datetime] = {}
_credits_lock = asyncio.Lock()


async def _fetch_credits(client, key: str) -> None:
    resp = await client.get(_BREVO_ACCOUNT_URL, headers={"api-key": key, "accept": "application/json"})
    resp.raise_for_status()
    data = resp.json()
    login = (((data.get("relay") or {}).get("data") or {}).get("userName") or "").strip()
    credits = next((p.get("credits") for p in data.get("plan") or []
                    if p.get("creditsType") == "sendLimit" and p.get("credits") is not None), None)
    if login and credits is not None:
        _credits[login] = (int(credits), datetime.now(timezone.utc))


async def _refresh_credits() -> None:
    """Refresh Brevo's remaining credits for every configured API key whose cached value is older than a minute."""
    keys = _api_keys()
    if not keys:
        return
    async with _credits_lock:
        now = datetime.now(timezone.utc)
        due = [k for k in keys if now - _key_fetched_at.get(k, datetime.min.replace(tzinfo=timezone.utc)) >= _CREDITS_TTL]
        if not due:
            return
        import httpx
        async with httpx.AsyncClient(timeout=5.0) as client:
            results = await asyncio.gather(*(_fetch_credits(client, k) for k in due), return_exceptions=True)
        for k, res in zip(due, results):
            _key_fetched_at[k] = now
            if isinstance(res, Exception):
                logger.warning("Brevo credits lookup failed for key ...%s: %s", k[-6:], res)


def _credits_left(login: str) -> int | None:
    """Brevo's remaining sends for this account, or None if unknown (no API key, or API unreachable for 10+ min)."""
    entry = _credits.get(login)
    if entry is None or datetime.now(timezone.utc) - entry[1] > _CREDITS_STALE_AFTER:
        return None
    return entry[0]


def _adjust_credits(login: str, delta: int) -> None:
    entry = _credits.get(login)
    if entry is not None:
        _credits[login] = (entry[0] + delta, entry[1])


async def get_quota_usage(local_counts: bool = True) -> list[dict]:
    """Per-account quota state (for account selection and the admin view).

    local_counts=False (the per-send callers) skips our own email_logs count for accounts whose
    Brevo credit counter is known: Brevo's number decides exhaustion anyway, and the count ran
    before every send (51 calls in 20 min on 9 Dec). used_today is then None for that account."""
    from db.database import db
    await _refresh_credits()
    since = _quota_day_start_utc()
    usage = []
    for i, (user, _) in enumerate(_accounts()):
        credits = _credits_left(user)
        if not local_counts and credits is not None:
            usage.append({
                "account": user,
                "used_today": None,
                "limit": settings.smtp_daily_limit,
                "daily_credits": settings.brevo_daily_credits,
                "brevo_credits_left": credits,
                "credits_left": credits,
                "credits_source": "brevo",
                "exhausted": credits <= 0,
            })
            continue
        # Rows with no smtp_account were sent before multi-account support existed, when the
        # primary was the only account — count them against it. Two counts, not one with
        # "smtp_account = ? OR smtp_account IS NULL": the OR made SQLite use the status index
        # and read every sent email (14,160 Turso rows per call on 9 Dec, and this runs before
        # every send). Each count below is a range on idx_email_logs_smtp_account
        # (smtp_account, sent_at), so it reads only today's rows.
        try:
            row = await db.fetch_one(
                "SELECT COUNT(*) AS n FROM email_logs WHERE smtp_account = ? AND status = 'sent' AND sent_at >= ?",
                (user, since),
            )
            used = int((row or {}).get("n", 0) or 0)
            if i == 0:
                legacy = await db.fetch_one(
                    "SELECT COUNT(*) AS n FROM email_logs WHERE smtp_account IS NULL AND status = 'sent' AND sent_at >= ?",
                    (since,),
                )
                used += int((legacy or {}).get("n", 0) or 0)
        except Exception as exc:
            logger.warning("Quota lookup failed for %s: %s", user, exc)
            used = 0
        # Brevo's counter wins when we have it; our own count is only the fallback.
        exhausted = credits <= 0 if credits is not None else used >= settings.smtp_daily_limit
        usage.append({
            "account": user,
            "used_today": used,
            "limit": settings.smtp_daily_limit,
            "daily_credits": settings.brevo_daily_credits,
            "brevo_credits_left": credits,
            # Best estimate of credits left: Brevo's number, else our own count against the daily cap
            "credits_left": credits if credits is not None else max(0, settings.brevo_daily_credits - used),
            "credits_source": "brevo" if credits is not None else "estimate",
            "exhausted": exhausted,
        })
    return usage


# ── Low-quota alert ──────────────────────────────────────────────────────────
# Once per account per quota day (00:00 UTC), email the owner when an account has used 90%+ of
# its daily credits. Triggered in the background after successful sends.

_alerted: set[tuple[str, str]] = set()  # (login, quota day) already alerted in this process
_alert_running = False
_background: set[asyncio.Task] = set()


def _schedule_quota_alert_check() -> None:
    if not settings.quota_alert_email or _alert_running:
        return
    try:
        task = asyncio.get_running_loop().create_task(_maybe_send_quota_alerts())
    except RuntimeError:
        return
    _background.add(task)
    task.add_done_callback(_background.discard)


async def _maybe_send_quota_alerts() -> None:
    global _alert_running
    to = (settings.quota_alert_email or "").strip()
    if not to or _alert_running:
        return
    _alert_running = True
    try:
        from db.database import db
        day = _quota_day_start_utc()
        cap = settings.brevo_daily_credits
        usage = await get_quota_usage(local_counts=False)
        for u in usage:
            login = u["account"]
            if (login, day) in _alerted or cap - u["credits_left"] < settings.quota_alert_threshold * cap:
                continue
            _alerted.add((login, day))
            # Survive restarts: skip if an alert for this account already went out this quota day
            try:
                prior = await db.fetch_one(
                    "SELECT id FROM email_logs WHERE email_type = 'quota_alert' AND +status = 'sent' "  # +: use the type index, not status (all sent mail)
                    "AND subject LIKE ? AND sent_at >= ? LIMIT 1",
                    (f"%{login}%", day),
                )
                if prior:
                    continue
            except Exception as exc:
                logger.warning("Quota alert dedup check failed: %s", exc)
            used_pct = round((cap - u["credits_left"]) / cap * 100)
            rows = "".join(
                f"<tr><td style='padding:4px 12px 4px 0;font-family:monospace'>{a['account']}</td>"
                f"<td style='padding:4px 12px 4px 0'><b>{a['credits_left']}</b> / {cap} left</td>"
                f"<td style='padding:4px 0;color:#666'>{'from Brevo' if a['credits_source'] == 'brevo' else 'estimated'}"
                f"{' — OUT' if a['exhausted'] else ''}</td></tr>"
                for a in usage
            )
            html = (
                f"<p>Brevo account <b>{login}</b> has used <b>{used_pct}%</b> of today's {cap} emails "
                f"(<b>{u['credits_left']}</b> left).</p>"
                f"<p>All accounts right now:</p><table>{rows}</table>"
                f"<p>Quota resets at 05:30 IST (00:00 UTC). When an account runs out, sending moves to the "
                f"next account; if every account is out, emails are logged as failed until the reset.</p>"
            )
            await _send_and_log(to, "", f"⚠️ Brevo {login}: {used_pct}% of daily emails used",
                                html, email_type="quota_alert")
    except Exception as exc:
        logger.warning("Quota alert check failed: %s", exc)
    finally:
        _alert_running = False


# Accounts Brevo refused over SMTP (bad key, or a quota refusal if Brevo ever sends one),
# keyed by login -> time of refusal. They're tried last for the next 24h.
_refused_today: dict[str, datetime] = {}


def _is_refused_today(login: str) -> bool:
    at = _refused_today.get(login)
    return at is not None and datetime.now(timezone.utc) - at < _REFUSAL_TTL


async def _ordered_accounts() -> list[tuple[str, str]]:
    """
    Accounts that still have quota, in config order (accounts Brevo recently refused go last).
    Exhausted accounts are left out entirely: mail sent through them is accepted and then dropped,
    so failing the send (logged as 'failed', visible, retryable) is strictly better.
    """
    accounts = _accounts()
    if not accounts:
        return []
    exhausted = {u["account"] for u in await get_quota_usage(local_counts=False) if u["exhausted"]}
    usable = [a for a in accounts if a[0] not in exhausted]
    return ([a for a in usable if not _is_refused_today(a[0])]
            + [a for a in usable if _is_refused_today(a[0])])


def _send_sync(to_email: str, to_name: str, subject: str, html_body: str, tag: str | None = None,
               account: tuple[str, str] | None = None) -> None:
    """
    Low-level SMTP send via Brevo relay with strict timeouts and port fallback.
    Runs synchronously — always call via asyncio.to_thread().

    `tag` is echoed back by Brevo on every webhook event (delivered/opened/clicked/
    bounced/...) for this message, which is how we match events back to email_logs rows.
    `account` is the (login, smtp_key) to send with; defaults to the primary account.
    """
    smtp_user, smtp_password = account or (settings.smtp_user, settings.smtp_password)
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"{settings.smtp_from_name} <{settings.smtp_from_email}>"
    msg["To"] = f"{to_name} <{to_email}>" if to_name else to_email
    msg["Reply-To"] = settings.smtp_from_email
    if tag:
        msg["X-Mailin-Tag"] = tag

    msg.attach(MIMEText(html_body, "html", "utf-8"))

    ctx = ssl.create_default_context()
    
    # Try configured port first, then fallback to Brevo's alternative ports (2525, 465) if firewall blocks
    ports_to_try = [settings.smtp_port]
    for p in [587, 2525, 465]:
        if p not in ports_to_try:
            ports_to_try.append(p)

    last_err = None
    for port in ports_to_try:
        try:
            if port == 465:
                with smtplib.SMTP_SSL(settings.smtp_host, port, context=ctx, timeout=10) as server:
                    server.login(smtp_user, smtp_password)
                    server.sendmail(settings.smtp_from_email, [to_email], msg.as_string())
            else:
                with smtplib.SMTP(settings.smtp_host, port, timeout=10) as server:
                    server.ehlo()
                    server.starttls(context=ctx)
                    server.login(smtp_user, smtp_password)
                    server.sendmail(settings.smtp_from_email, [to_email], msg.as_string())
            logger.info("Email sent to %s via port %s (account %s) | subject: %s", to_email, port, smtp_user, subject)
            return
        except smtplib.SMTPResponseException as e:
            if isinstance(e, smtplib.SMTPConnectError):
                logger.warning("SMTP connect failed on port %s: %s", port, e)
                last_err = e
                continue
            # Auth failure / quota exceeded / rejected message: another port won't help
            logger.warning("SMTP rejected by account %s: %s", smtp_user, e)
            raise
        except Exception as e:
            logger.warning("SMTP connect failed on port %s: %s", port, e)
            last_err = e

    if last_err:
        raise last_err



def _err_text(exc: Exception) -> str:
    """Short, human-readable form of an SMTP/network exception for email_logs.error_message."""
    if isinstance(exc, smtplib.SMTPResponseException):
        msg = exc.smtp_error.decode("utf-8", "replace") if isinstance(exc.smtp_error, bytes) else str(exc.smtp_error)
        return f"{exc.smtp_code} {msg}".strip()
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        parts = []
        for code, msg in exc.recipients.values():
            parts.append(f"{code} {msg.decode('utf-8', 'replace') if isinstance(msg, bytes) else msg}")
        return "; ".join(parts) or str(exc)
    return f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__


async def _send_ex(to_email: str, to_name: str, subject: str, html_body: str,
                   tag: str | None = None) -> tuple[bool, str | None]:
    """
    Async wrapper around _send_sync with multi-account failover.
    Returns (success, login of the account that sent it). Never raises.
    """
    ok, account, _ = await _send_detailed(to_email, to_name, subject, html_body, tag)
    return ok, account


async def _send_detailed(to_email: str, to_name: str, subject: str, html_body: str,
                         tag: str | None = None) -> tuple[bool, str | None, str | None]:
    """
    Same as _send_ex, plus a failure reason for email_logs.error_message (None on success).
    Reasons start with a short code: quota_exhausted, recipient_refused, smtp_error or
    not_configured. Never raises.
    """
    if not settings.email_enabled:
        logger.info("[Email disabled] Would send '%s' to %s", subject, to_email)
        return True, None, None
    if not _accounts():
        logger.warning("SMTP credentials not configured — skipping email to %s", to_email)
        return False, None, "not_configured: SMTP credentials are not set"
    attempted = False
    errors: list[str] = []
    for account in await _ordered_accounts():
        login = account[0]
        # Re-check and reserve a credit with no await in between, so concurrent sends can't all
        # spend the same last credit.
        left = _credits_left(login)
        if left is not None and left <= 0:
            continue
        attempted = True
        _adjust_credits(login, -1)
        try:
            await asyncio.to_thread(_send_sync, to_email, to_name, subject, html_body, tag, account)
            _schedule_quota_alert_check()
            return True, login, None
        except smtplib.SMTPRecipientsRefused as exc:
            _adjust_credits(login, +1)
            # This recipient is the problem, not the account — another account won't help
            logger.error("Recipient %s refused via account %s: %s", to_email, login, exc)
            return False, None, f"recipient_refused: {_err_text(exc)}"[:1000]
        except smtplib.SMTPResponseException as exc:
            _adjust_credits(login, +1)
            if not isinstance(exc, smtplib.SMTPConnectError):
                # Brevo refused this account (quota hit / bad key) — deprioritise it until the daily reset
                _refused_today[login] = datetime.now(timezone.utc)
            logger.error("Failed to send email to %s via account %s: %s", to_email, login, exc)
            errors.append(f"{login}: {_err_text(exc)}")
        except Exception as exc:
            _adjust_credits(login, +1)
            logger.error("Failed to send email to %s via account %s: %s", to_email, login, exc)
            errors.append(f"{login}: {_err_text(exc)}")
    if not attempted:
        logger.error("Not sending email to %s: every Brevo account is out of today's quota "
                     "(resets 00:00 UTC). Logged as failed so it can be resent.", to_email)
        return False, None, "quota_exhausted: every Brevo account is out of today's quota (resets 05:30 IST)"
    return False, None, ("smtp_error: " + " | ".join(errors))[:1000]


async def _send(to_email: str, to_name: str, subject: str, html_body: str, tag: str | None = None) -> bool:
    """Returns True on success, False on failure (never raises)."""
    ok, _ = await _send_ex(to_email, to_name, subject, html_body, tag)
    return ok


async def _send_and_log(
    to_email: str,
    to_name: str,
    subject: str,
    html_body: str,
    email_type: str = "other",
    student_id: int | None = None,
    batch_id:   int | None = None,
) -> bool:
    """
    Sends an email and records it in email_logs regardless of success/failure.
    Deduplicates non-OTP emails (welcome, certificate_ready, task_assigned) to prevent duplicate emails.
    """
    # Deduplication guard for single-event emails
    if email_type in ("certificate_ready", "welcome", "task_assigned", "dates_update", "next_internship_invite"):
        try:
            from db.database import db
            # lower(recipient_email) + status is idx_email_logs_recipient_lower: reads this person's
            # rows only. Written as `recipient_email = ? AND status = 'sent'`, SQLite chose the
            # status index and walked every sent email (~1,100-14,000 rows per check, 10 Dec).
            query = """SELECT id FROM email_logs
                       WHERE lower(recipient_email) = lower(?) AND status = 'sent' AND email_type = ?"""
            params = [to_email, email_type]
            if student_id is not None:
                query += " AND student_id = ?"
                params.append(student_id)
            if batch_id is not None:
                query += " AND batch_id = ?"
                params.append(batch_id)
            query += " LIMIT 1"

            existing = await db.fetch_one(query, tuple(params))
            if existing:
                logger.info("Skipping duplicate %s email to %s (already sent).", email_type, to_email)
                return True
        except Exception as dedup_exc:
            logger.warning("Email deduplication check warning: %s", dedup_exc)

    from db.database import db

    # Outbox mode (see queue_emails): store the email as 'queued' and return — drain_outbox()
    # sends it. If the row can't be stored, fall through and send right now instead.
    if _queue_only.get():
        try:
            log_id = await db.insert(
                """INSERT INTO email_logs
                   (recipient_email, recipient_name, email_type, subject, student_id, batch_id,
                    status, body, attempts)
                   VALUES (?, ?, ?, ?, ?, ?, 'queued', ?, 0)""",
                (to_email, to_name, email_type, subject, student_id, batch_id, html_body),
            )
            if log_id:
                return True
        except Exception as exc:
            logger.error("Could not queue %s email to %s, sending it now instead: %s", email_type, to_email, exc)

    # Insert a pending row first so we have an id to tag the outgoing message with —
    # Brevo echoes this tag back on every delivery/open/click/bounce webhook event.
    log_id = None
    try:
        log_id = await db.insert(
            """INSERT INTO email_logs
               (recipient_email, recipient_name, email_type, subject, student_id, batch_id, status, body)
               VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)""",
            (to_email, to_name, email_type, subject, student_id, batch_id, html_body),
        )
    except Exception as log_exc:
        logger.warning("Failed to pre-log email to DB: %s", log_exc)

    tag = f"log{log_id}" if log_id else None
    success, account, error = await _send_detailed(to_email, to_name, subject, html_body, tag)

    try:
        if log_id:
            # A failure is scheduled for an automatic resend (see retry_failed_emails)
            resend_at = None if success else _first_auto_resend_at(email_type, error)
            final = ("UPDATE email_logs SET status = ?, message_tag = ?, smtp_account = ?, error_message = ?, "
                     "next_attempt_at = ? WHERE id = ?",
                     ("sent" if success else "failed", tag, account, error, resend_at, log_id))
            try:
                await db.execute(*final)
            except Exception as first_exc:
                # One blip here used to leave the row 'pending' forever although the email went
                # out (25 rows on 10 Dec, 20 of them delivered). Retry once; if that fails too,
                # _recover_stale_outbox settles the row from Brevo's webhook data.
                logger.warning("Email log %s: final update failed, retrying: %s", log_id, first_exc)
                await asyncio.sleep(1)
                await db.execute(*final)
        else:
            # Pre-log insert failed — fall back to a single post-send insert (no tracking tag)
            await db.insert(
                """INSERT INTO email_logs
                   (recipient_email, recipient_name, email_type, subject, student_id, batch_id, status, body,
                    smtp_account, error_message, next_attempt_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (to_email, to_name, email_type, subject, student_id, batch_id,
                 "sent" if success else "failed", html_body, account, error,
                 None if success else _first_auto_resend_at(email_type, error)),
            )
    except Exception as log_exc:
        logger.warning("Failed to log email to DB: %s", log_exc)
    return success


# ── Durable outbox ───────────────────────────────────────────────────────────
# Lifecycle emails sent from admin actions (shortlist, offer letter, task approved/rejected) can
# come in hundreds at once from bulk actions. Sending them as in-memory background tasks would
# silently lose whatever hadn't gone out yet if the server restarted (deploy, crash). Instead,
# inside `with queue_emails():` each email is stored in email_logs as 'queued' before the request
# returns, and drain_outbox() sends them — triggered after the request, at startup and every minute.
#   • transient SMTP errors are retried with backoff, then marked 'failed' (resendable);
#   • when every Brevo account is out of quota the email waits for the 00:00 UTC reset;
#   • a refused recipient is marked 'failed' straight away (retrying can't help).
# Each row is claimed with a unique token before sending, so two server instances running side by
# side during a deploy can never both send the same email.

_queue_only: ContextVar[bool] = ContextVar("email_queue_only", default=False)

OUTBOX_RETRY_MINUTES = (1, 5, 15, 60, 180)        # wait after failed attempt 1, 2, 3, ...
OUTBOX_MAX_ATTEMPTS = len(OUTBOX_RETRY_MINUTES) + 1
OUTBOX_STALE_MINUTES = 10                          # a 'pending' claim older than this was interrupted
_OUTBOX_BATCH = 25
_drain_lock = asyncio.Lock()


@contextmanager
def queue_emails():
    """Within this block, email_service sends are stored as 'queued' instead of sent inline.
    Call drain_outbox() afterwards (e.g. as a background task) to send them."""
    token = _queue_only.set(True)
    try:
        yield
    finally:
        _queue_only.reset(token)


def _utc_str(dt: datetime) -> str:
    """'YYYY-MM-DD HH:MM:SS' in UTC — same format as SQLite CURRENT_TIMESTAMP."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


INTERRUPTED_ERROR = ("interrupted: the server stopped while sending this email, and Brevo never "
                     "reported it delivered. It may not have gone out")


async def _recover_stale_outbox(db) -> int:
    """Rows stuck in 'pending' for 10+ minutes: the sender died mid-send, or its final update failed.
      • a Brevo webhook already reported the email (delivered, opened, ...): it went out -> 'sent'
      • an outbox row (claimed): back to 'queued', the outbox sends it again
      • an inline row (welcome, reminder, OTP, ...): 'failed' with a clear reason and no automatic
        resend, because it may have gone out. It shows under Failed emails for an admin to decide.
    Reads only 'pending' rows (idx_email_logs_status), so it costs ~nothing once they're settled."""
    cutoff = _utc_str(datetime.now(timezone.utc) - timedelta(minutes=OUTBOX_STALE_MINUTES))
    stale_claimed = "status = 'pending' AND claim_token IS NOT NULL AND claimed_at < ?"
    stale_inline = "status = 'pending' AND claim_token IS NULL AND sent_at < ?"
    stale = await db.fetch_one(
        f"SELECT COUNT(*) AS n FROM email_logs WHERE ({stale_claimed}) OR ({stale_inline})", (cutoff, cutoff))
    n = int((stale or {}).get("n") or 0)
    if n:
        reported = "(last_event IS NOT NULL OR delivered_at IS NOT NULL)"
        await db.execute(
            f"UPDATE email_logs SET status = 'sent', claim_token = NULL, error_message = NULL "
            f"WHERE (({stale_claimed}) OR ({stale_inline})) AND {reported}", (cutoff, cutoff))
        await db.execute(
            f"UPDATE email_logs SET status = 'queued', claim_token = NULL, next_attempt_at = NULL "
            f"WHERE {stale_claimed}", (cutoff,))
        await db.execute(
            f"UPDATE email_logs SET status = 'failed', error_message = ?, next_attempt_at = NULL "
            f"WHERE {stale_inline}", (INTERRUPTED_ERROR, cutoff))
        logger.warning("Outbox: settled %d email(s) interrupted mid-send", n)
    return n


async def _send_outbox_row(db, log_id: int) -> str:
    """Claim and send one queued email. Returns sent | retry | deferred | failed | not_claimed."""
    import uuid
    token = uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    await db.execute(
        "UPDATE email_logs SET status = 'pending', claim_token = ?, claimed_at = ?, "
        "attempts = COALESCE(attempts, 0) + 1 WHERE id = ? AND status = 'queued'",
        (token, _utc_str(now), log_id),
    )
    row = await db.fetch_one(
        "SELECT recipient_email, recipient_name, subject, body, attempts, claim_token "
        "FROM email_logs WHERE id = ?", (log_id,))
    if not row or row.get("claim_token") != token:
        return "not_claimed"  # another sender took it

    tag = f"log{log_id}"
    try:
        success, account, error = await _send_detailed(
            row["recipient_email"], row["recipient_name"] or "", row["subject"], row["body"] or "", tag)
    except Exception as exc:  # _send_detailed shouldn't raise; never leave the row stuck if it does
        success, account, error = False, None, f"smtp_error: {_err_text(exc)}"

    if success:
        await db.execute(
            "UPDATE email_logs SET status = 'sent', smtp_account = ?, message_tag = ?, error_message = NULL, "
            "sent_at = CURRENT_TIMESTAMP, next_attempt_at = NULL, claim_token = NULL WHERE id = ?",
            (account, tag, log_id),
        )
        return "sent"

    error = error or "smtp_error: unknown"
    attempts = int(row.get("attempts") or 1)
    if error.startswith("quota_exhausted"):
        # Not the email's fault — wait for Brevo's daily reset and don't count it as an attempt.
        reset = (now + timedelta(days=1)).replace(hour=0, minute=10, second=0, microsecond=0)
        await db.execute(
            "UPDATE email_logs SET status = 'queued', error_message = ?, next_attempt_at = ?, "
            "attempts = MAX(0, attempts - 1), claim_token = NULL WHERE id = ?",
            (error, _utc_str(reset), log_id),
        )
        return "deferred"
    if error.startswith("smtp_error") and attempts < OUTBOX_MAX_ATTEMPTS:
        wait = OUTBOX_RETRY_MINUTES[min(attempts, len(OUTBOX_RETRY_MINUTES)) - 1]
        await db.execute(
            "UPDATE email_logs SET status = 'queued', error_message = ?, next_attempt_at = ?, "
            "claim_token = NULL WHERE id = ?",
            (error, _utc_str(now + timedelta(minutes=wait)), log_id),
        )
        return "retry"
    await db.execute(
        "UPDATE email_logs SET status = 'failed', error_message = ?, next_attempt_at = NULL, "
        "claim_token = NULL WHERE id = ?", (error, log_id),
    )
    logger.error("Outbox: giving up on email %s to %s after %d attempt(s): %s",
                 log_id, row["recipient_email"], attempts, error)
    return "failed"


async def drain_outbox() -> dict:
    """Send every queued email that is due. Safe to call often: one drain runs at a time per
    process, and rows are claimed atomically across processes."""
    if _drain_lock.locked():
        return {"skipped": "a drain is already running"}
    from db.database import db
    counts = {"sent": 0, "retry": 0, "deferred": 0, "failed": 0, "not_claimed": 0, "recovered": 0}
    async with _drain_lock:
        try:
            counts["recovered"] = await _recover_stale_outbox(db)
            for _ in range(2000):  # hard stop; the next tick continues
                rows = await db.fetch_all(
                    "SELECT id FROM email_logs WHERE status = 'queued' "
                    "AND (next_attempt_at IS NULL OR next_attempt_at <= ?) ORDER BY id LIMIT ?",
                    (_utc_str(datetime.now(timezone.utc)), _OUTBOX_BATCH),
                )
                if not rows:
                    break
                progressed = False
                for r in rows:
                    outcome = await _send_outbox_row(db, r["id"])
                    counts[outcome] += 1
                    progressed = progressed or outcome != "not_claimed"
                if not progressed:
                    break  # everything left is being sent by another instance
        except Exception as exc:  # never crash the caller; the next tick picks up where this stopped
            logger.error("Outbox drain stopped early: %s", exc, exc_info=True)
    if any(counts[k] for k in ("sent", "retry", "deferred", "failed", "recovered")):
        logger.info("Outbox drain: %s", counts)
    return counts


_resending: set[int] = set()  # email_logs ids with a resend in flight (blocks double-clicks)


async def resend_failed_email(log_id: int) -> dict:
    """
    Re-send a failed email_logs row with its stored subject and body, updating that same row
    (status, error_message, smtp_account, sent_at) so counts and funnels don't double up.
    Returns {"status": "sent" | "failed", "error": reason or None}.
    Raises ValueError (missing row, not failed, no stored body) or RuntimeError (already resending).
    """
    from db.database import db
    if log_id in _resending:
        raise RuntimeError("A resend for this email is already in progress")
    _resending.add(log_id)
    try:
        row = await db.fetch_one(
            "SELECT id, recipient_email, recipient_name, subject, body, status FROM email_logs WHERE id = ?",
            (log_id,),
        )
        if not row:
            raise ValueError("Email log not found")
        if row["status"] != "failed":
            raise ValueError(f"Only failed emails can be resent (this one is '{row['status']}')")
        if not row.get("body"):
            raise ValueError("This email has no stored body, so it can't be resent")
        tag = f"log{log_id}"
        success, account, error = await _send_detailed(
            row["recipient_email"], row["recipient_name"] or "", row["subject"], row["body"], tag)
        if success:
            await db.execute(
                "UPDATE email_logs SET status = 'sent', error_message = NULL, smtp_account = ?, "
                "message_tag = ?, sent_at = CURRENT_TIMESTAMP WHERE id = ?",
                (account, tag, log_id),
            )
        else:
            await db.execute("UPDATE email_logs SET error_message = ? WHERE id = ?", (error, log_id))
        return {"status": "sent" if success else "failed", "error": error}
    finally:
        _resending.discard(log_id)


# ── Automatic resend of failed emails ────────────────────────────────────────
# Emails sent inline (_send_and_log: welcome, certificate, payment, reminders, ...) used to be
# marked 'failed' once and then left alone until an admin clicked Resend. Now each failure is
# resent automatically, at most AUTO_RESEND_MAX times, with a wait before each try:
#   • next_attempt_at holds when the next automatic resend is due; NULL means "no more tries",
#     so the scan only reads rows that are actually due (idx_email_logs_status).
#   • auto_resends counts the tries used. It goes up when a row is claimed, before the send,
#     so a crash mid-send can never lead to more than AUTO_RESEND_MAX resends.
#   • quota_exhausted doesn't use up a try: the row waits for Brevo's daily reset instead.
#   • a refused recipient, missing SMTP config and OTP codes (expired by then) are never resent.
#   • if a later email of the same type already reached this person, the old one isn't resent.
# Outbox emails that used up their own retries end with next_attempt_at NULL, so they aren't
# resent again here.

AUTO_RESEND_DELAYS_MINUTES = (15, 60)   # wait before automatic resend 1, 2
AUTO_RESEND_MAX = len(AUTO_RESEND_DELAYS_MINUTES)
AUTO_RESEND_BACKFILL_DAYS = 7           # at deploy, failures this recent get scheduled too
_NO_AUTO_RESEND_TYPES = ("otp_login", "test")
_NO_AUTO_RESEND_ERRORS = ("recipient_refused", "not_configured")
_AUTO_RESEND_BATCH = 25
_auto_resend_lock = asyncio.Lock()


def _next_quota_reset(now: datetime) -> datetime:
    """10 minutes after Brevo's daily quota reset (00:00 UTC)."""
    return (now + timedelta(days=1)).replace(hour=0, minute=10, second=0, microsecond=0)


def _first_auto_resend_at(email_type: str, error: str | None) -> str | None:
    """When a freshly failed email should get its first automatic resend, or None for never."""
    if email_type in _NO_AUTO_RESEND_TYPES or (error or "").startswith(_NO_AUTO_RESEND_ERRORS):
        return None
    now = datetime.now(timezone.utc)
    if (error or "").startswith("quota_exhausted"):
        return _utc_str(_next_quota_reset(now))
    return _utc_str(now + timedelta(minutes=AUTO_RESEND_DELAYS_MINUTES[0]))


def auto_resend_backfill_sql() -> str:
    """One-off catch-up, run with the startup migrations: failures logged before automatic resend
    existed get scheduled once. Idempotent: rows it schedules get next_attempt_at, and rows that
    finish their resends have auto_resends > 0, so neither matches again on the next startup."""
    types = ", ".join(f"'{t}'" for t in _NO_AUTO_RESEND_TYPES)
    errors = " AND ".join(f"error_message NOT LIKE '{e}%'" for e in _NO_AUTO_RESEND_ERRORS)
    return (
        "UPDATE email_logs SET next_attempt_at = CURRENT_TIMESTAMP "
        "WHERE status = 'failed' AND next_attempt_at IS NULL "
        "AND COALESCE(auto_resends, 0) = 0 AND COALESCE(attempts, 0) = 0 "
        f"AND body IS NOT NULL AND email_type NOT IN ({types}) "
        f"AND (error_message IS NULL OR ({errors})) "
        f"AND sent_at >= datetime('now', '-{AUTO_RESEND_BACKFILL_DAYS} days')"
    )


async def _auto_resend_row(db, log_id: int) -> str:
    """Claim and resend one due failed email. Returns sent | retry | deferred | gave_up |
    superseded | not_claimed."""
    import uuid
    if log_id in _resending:
        return "not_claimed"  # an admin is resending it by hand right now
    token = uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    now_s = _utc_str(now)
    # Claiming moves next_attempt_at forward (or to NULL on the last try), so a second server
    # instance's claim no longer matches. The status stays 'failed' throughout.
    # (With two tries, the only "next" wait is DELAYS[1] == DELAYS[-1].)
    await db.execute(
        "UPDATE email_logs SET claim_token = ?, claimed_at = ?, "
        "auto_resends = COALESCE(auto_resends, 0) + 1, "
        "next_attempt_at = CASE WHEN COALESCE(auto_resends, 0) + 1 < ? THEN ? ELSE NULL END "
        "WHERE id = ? AND status = 'failed' AND next_attempt_at IS NOT NULL AND next_attempt_at <= ? "
        "AND COALESCE(auto_resends, 0) < ?",
        (token, now_s, AUTO_RESEND_MAX,
         _utc_str(now + timedelta(minutes=AUTO_RESEND_DELAYS_MINUTES[-1])),
         log_id, now_s, AUTO_RESEND_MAX),
    )
    row = await db.fetch_one(
        "SELECT id, recipient_email, recipient_name, email_type, student_id, subject, body, "
        "auto_resends, next_attempt_at, claim_token FROM email_logs WHERE id = ?", (log_id,))
    if not row or row.get("claim_token") != token:
        return "not_claimed"

    if not row.get("body"):
        await db.execute("UPDATE email_logs SET next_attempt_at = NULL, claim_token = NULL WHERE id = ?",
                         (log_id,))
        return "gave_up"

    # Don't resend if the same email (type and subject) already reached this person later, e.g. an
    # admin re-triggered it. Subject too, so week 3's "task approved" doesn't cancel week 2's.
    later = await db.fetch_one(
        "SELECT id FROM email_logs WHERE lower(recipient_email) = lower(?) AND status = 'sent' "
        "AND email_type = ? AND subject = ? AND id > ? LIMIT 1",
        (row["recipient_email"], row["email_type"], row["subject"], log_id))
    if later:
        await db.execute("UPDATE email_logs SET next_attempt_at = NULL, claim_token = NULL WHERE id = ?",
                         (log_id,))
        return "superseded"

    _resending.add(log_id)
    try:
        tag = f"log{log_id}"
        try:
            success, account, error = await _send_detailed(
                row["recipient_email"], row["recipient_name"] or "", row["subject"], row["body"], tag)
        except Exception as exc:  # _send_detailed shouldn't raise; never leave the claim dangling
            success, account, error = False, None, f"smtp_error: {_err_text(exc)}"
    finally:
        _resending.discard(log_id)

    if success:
        await db.execute(
            "UPDATE email_logs SET status = 'sent', smtp_account = ?, message_tag = ?, error_message = NULL, "
            "sent_at = CURRENT_TIMESTAMP, next_attempt_at = NULL, claim_token = NULL WHERE id = ?",
            (account, tag, log_id),
        )
        logger.info("Auto-resend %d/%d of email %s to %s succeeded",
                    row["auto_resends"], AUTO_RESEND_MAX, log_id, row["recipient_email"])
        return "sent"

    error = error or "smtp_error: unknown"
    if error.startswith("quota_exhausted"):
        # Not the email's fault: give the try back and wait for the daily reset.
        await db.execute(
            "UPDATE email_logs SET error_message = ?, next_attempt_at = ?, "
            "auto_resends = MAX(0, auto_resends - 1), claim_token = NULL WHERE id = ?",
            (error, _utc_str(_next_quota_reset(now)), log_id),
        )
        return "deferred"
    if error.startswith(_NO_AUTO_RESEND_ERRORS) or row.get("next_attempt_at") is None:
        await db.execute(
            "UPDATE email_logs SET error_message = ?, next_attempt_at = NULL, claim_token = NULL WHERE id = ?",
            (error, log_id))
        logger.error("Auto-resend: giving up on email %s to %s after %d resend(s): %s",
                     log_id, row["recipient_email"], row["auto_resends"], error)
        return "gave_up"
    await db.execute("UPDATE email_logs SET error_message = ?, claim_token = NULL WHERE id = ?",
                     (error, log_id))
    return "retry"


async def retry_failed_emails() -> dict:
    """Resend every failed email whose automatic resend is due. Runs every few minutes."""
    if _auto_resend_lock.locked():
        return {"skipped": "already running"}
    from db.database import db
    counts = {"sent": 0, "retry": 0, "deferred": 0, "gave_up": 0, "superseded": 0, "not_claimed": 0}
    async with _auto_resend_lock:
        try:
            rows = await db.fetch_all(
                "SELECT id FROM email_logs WHERE status = 'failed' "
                "AND next_attempt_at IS NOT NULL AND next_attempt_at <= ? ORDER BY next_attempt_at LIMIT ?",
                (_utc_str(datetime.now(timezone.utc)), _AUTO_RESEND_BATCH),
            )
            for r in rows:
                counts[await _auto_resend_row(db, r["id"])] += 1
        except Exception as exc:  # never crash the scheduler; the next tick continues
            logger.error("Automatic email resend stopped early: %s", exc, exc_info=True)
    if any(v for k, v in counts.items() if k != "not_claimed"):
        logger.info("Automatic email resend: %s", counts)
    return counts

# ── Activation / engagement emails (additive; never used by transactional flows) ──

_ACTIVATION_TEMPLATES = {
    "onboarding_no_login": "activation_onboarding.html",
    "login_no_first_task": "activation_first_task.html",
    "milestone_stall": "activation_milestone.html",
    "inactivity": "activation_inactive.html",
    "internship_completed": "activation_completed.html",
}


def _activation_subject(kind: str, step: int, ctx: dict) -> str:
    ft, ms, dl = ctx.get("ft") or {}, ctx.get("ms") or {}, ctx.get("domain_label", "")
    if kind == "onboarding_no_login":
        return ["Your SkillMe internship is ready: here is how to log in",
                "Your first SkillMe task is waiting",
                "Your SkillMe internship window is running"][min(step, 3) - 1]
    if kind == "login_no_first_task":
        t = ft.get("title", "your first task")
        return f"Start your first {dl} task: {t}" if step <= 1 else f"Your first task takes {str(ft.get('time_label', 'a couple of hours')).lower()}"
    if kind == "milestone_stall":
        return f"Week {ms.get('last_approved')} approved. Week {ms.get('next_week')} is next"
    if kind == "inactivity":
        return f"Pick up where you left off: Week {ms.get('next_week')}"
    return "You completed your SkillMe internship"


def render_activation_email(kind: str, step: int = 1, **ctx) -> tuple[str, str]:
    """Pure render (no sending, no logging). Returns (subject, html)."""
    ctx["step"] = step
    html = _render(_ACTIVATION_TEMPLATES[kind], **ctx)
    return _activation_subject(kind, step, ctx), html


# ── Domain label helper ───────────────────────────────────────────────────────

def _domain_label(domain: str) -> str:
    """Convert domain slug/value to human-readable label."""
    mapping = {
        # Original domains
        "web-dev": "Full Stack Engineer",
        "Web Development": "Full Stack Engineer",
        "Full Stack Engineer": "Full Stack Engineer",
        "python": "Python",
        "Python": "Python",
        "ml": "Machine Learning",
        "Machine Learning": "Machine Learning",
        "devops": "DevOps / Cloud",
        "DevOps / CI-CD": "DevOps / CI-CD",
        "mobile": "Mobile Development",
        "flutter": "App Developer",
        "Flutter / Mobile": "App Developer",
        "App Developer": "App Developer",
        "ui-ux": "UI/UX Design",
        "uiux": "UI/UX Design",
        "UI/UX Design": "UI/UX Design",
        # New domains — slug and display value mappings
        "react": "Frontend Engineer",
        "React / Next.js": "Frontend Engineer",
        "Frontend Engineer": "Frontend Engineer",
        "node": "Backend Engineer",
        "nodejs": "Backend Engineer",
        "Node.js / Express": "Backend Engineer",
        "Backend Engineer": "Backend Engineer",
        "java": "Java / Spring Boot",
        "Java / Spring Boot": "Java / Spring Boot",
        "datascience": "Data Science",
        "data-science": "Data Science",
        "Data Science": "Data Science",
        "cpp": "C/C++ / DSA",
        "C/C++ / DSA": "C/C++ / DSA",
        "cyber": "Cybersecurity",
        "cybersecurity": "Cybersecurity",
        "Cybersecurity": "Cybersecurity",
        "cloud": "Cloud / AWS",
        "Cloud / AWS": "Cloud / AWS",
        "dsa": "DSA / Competitive Programming",
        "DSA / Competitive": "DSA / Competitive Programming",
        "blockchain": "Blockchain / Web3",
        "Blockchain / Web3": "Blockchain / Web3",
        "android": "Android / Kotlin",
        "Android / Kotlin": "Android / Kotlin",
        "sql": "SQL / Databases",
        "SQL / Databases": "SQL / Databases",
        "genai": "Generative AI",
        "Generative AI": "Generative AI",
        # Newly added domains
        "ai-engineer": "AI Engineer",
        "AI Engineer": "AI Engineer",
        "fde": "Forward Deployed Engineer",
        "Forward Deployed Engineer": "Forward Deployed Engineer",
        "sde": "SDE / SWE",
        "swe": "SDE / SWE",
        "SDE": "SDE / SWE",
        "SWE": "SDE / SWE",
        "ai-pm": "AI Product Management",
        "AI Product Management": "AI Product Management",
        "qa": "Software Quality",
        "Software Quality": "Software Quality",
    }
    return mapping.get(domain, domain.replace("-", " ").title())


# ── Next-track suggestions (kept in step with dashboard-internships.js: TRACKS / NEXT / POPULAR) ──
# Labels are the ones the quiz shows, because every suggestion links straight into the quiz.
TRACK_LABELS = {
    "web-dev": "Full Stack Engineer", "python": "Python Engineering", "ml": "Machine Learning",
    "devops": "DevOps / CI-CD", "ui-ux": "UI/UX Design", "react": "Frontend Engineer",
    "nodejs": "Backend Engineer", "java": "Java / Spring Boot", "data-science": "Data Science",
    "flutter": "App Developer", "cpp": "C++ / Algorithms", "cloud": "Cloud / AWS",
    "cybersecurity": "Cybersecurity", "genai": "Generative AI", "sql": "SQL / Databases",
    "ai-engineer": "AI Engineer", "fde": "Forward Deployed Engineer", "sde": "SDE / SWE",
    "ai-pm": "AI Product Management", "qa": "Software Quality",
}
NEXT_TRACKS = {
    "web-dev": ["react", "nodejs", "devops"], "python": ["data-science", "ml", "genai"],
    "ml": ["genai", "ai-engineer", "data-science"], "data-science": ["ml", "sql", "genai"],
    "react": ["nodejs", "web-dev", "ui-ux"], "nodejs": ["react", "devops", "sql"],
    "java": ["sde", "sql", "devops"], "devops": ["cloud", "cybersecurity", "sde"],
    "cloud": ["devops", "cybersecurity", "ai-engineer"], "cybersecurity": ["devops", "cloud", "python"],
    "ui-ux": ["react", "ai-pm", "web-dev"], "flutter": ["react", "nodejs", "ui-ux"],
    "cpp": ["sde", "python", "java"], "genai": ["ai-engineer", "ml", "fde"],
    "sql": ["data-science", "python", "nodejs"], "ai-engineer": ["genai", "fde", "ml"],
    "fde": ["ai-engineer", "genai", "sde"], "sde": ["cpp", "java", "devops"],
    "ai-pm": ["genai", "ui-ux", "ai-engineer"], "qa": ["sde", "devops", "python"],
}
POPULAR_TRACKS = ["genai", "ai-engineer", "sde", "data-science", "react", "devops", "python"]


def track_slug(domain: str | None) -> str | None:
    """A stored domain ('web-dev', 'Flutter / Mobile', 'Data Science', ...) as a quiz slug."""
    raw = (domain or "").strip().lower()
    if raw in TRACK_LABELS:
        return raw
    dashed = re.sub(r"[^a-z0-9+]+", "-", raw).strip("-")
    if dashed in TRACK_LABELS:
        return dashed
    label = _domain_label(domain or "").lower()
    for slug, name in TRACK_LABELS.items():
        if name.lower() in (raw, label) or _domain_label(slug).lower() in (raw, label):
            return slug
    return None


def next_track_picks(done: str | None, held: set[str] | None = None, n: int = 3) -> list[str]:
    """Up to n tracks to suggest after `done`, skipping any the person already holds."""
    held = set(held or ()) | ({done} if done else set())
    picks: list[str] = []
    for s in NEXT_TRACKS.get(done or "", []) + POPULAR_TRACKS:
        if len(picks) < n and s not in held and s not in picks:
            picks.append(s)
    return picks


def quiz_link(slug: str | None = None, campaign: str = "next_internship") -> str:
    """Quiz link for a returning intern (?next=1 keeps them out of the status page)."""
    q = (f"domain={slug}&" if slug else "") + f"next=1&utm_source=skillme&utm_medium=email&utm_campaign={campaign}"
    return f"{settings.frontend_url}/quiz?{q}"



# ── Public API ────────────────────────────────────────────────────────────────

class EmailService:
    """High-level email sending service for SkillMe lifecycle events."""

    # 1. Application received
    async def send_application_confirmation(
        self,
        first_name: str,
        last_name: str,
        email: str,
        domain: str,
    ) -> bool:
        html = _render(
            "application_received.html",
            first_name=first_name,
            last_name=last_name,
            email=email,
            domain_label=_domain_label(domain),
        )
        return await _send_and_log(
            email,
            f"{first_name} {last_name}",
            "✅ We received your SkillMe application!",
            html,
            email_type="application_confirmation",
        )

    # 2. Shortlisted
    async def send_shortlist_notification(
        self,
        first_name: str,
        last_name: str,
        email: str,
        domain: str,
    ) -> bool:
        html = _render(
            "shortlisted.html",
            first_name=first_name,
            last_name=last_name,
            domain_label=_domain_label(domain),
        )
        return await _send_and_log(
            email,
            f"{first_name} {last_name}",
            "🎉 You've been shortlisted for SkillMe!",
            html,
            email_type="shortlisted",
        )

    # 2b. Application not accepted
    async def send_application_rejected(
        self,
        first_name: str,
        last_name: str,
        email: str,
        domain: str,
        student_id: int | None = None,
    ) -> bool:
        html = _render(
            "application_not_accepted.html",
            first_name=first_name,
            last_name=last_name,
            domain_label=_domain_label(domain),
        )
        return await _send_and_log(
            email,
            f"{first_name} {last_name}",
            "An update on your SkillMe application",
            html,
            email_type="application_rejected",
            student_id=student_id,
        )

    # 3. Offer letter / enrollment
    async def send_offer_letter(
        self,
        first_name: str,
        last_name: str,
        email: str,
        domain: str,
        joining_date: str | None = None,
        repo_url: str | None = None,
        github_username: str | None = None,
        student_id: int | None = None,
    ) -> bool:
        if not joining_date:
            joining_date = datetime.utcnow().strftime("%d %B %Y")
        # Signed reference so the letter's QR / links can be verified by a college.
        from services.auth_service import offer_ref
        offer_query = f"&student_id={student_id}&ref={offer_ref(student_id)}" if student_id else ""
        # Build a filtered issues URL that shows ONLY this student's issues
        issues_url = None
        if repo_url and github_username:
            issues_url = f"{repo_url}/issues?assignee={github_username}"
        html = _render(
            "offer_letter.html",
            first_name=first_name,
            last_name=last_name,
            domain_label=_domain_label(domain),
            joining_date=joining_date,
            repo_url=repo_url or "",
            issues_url=issues_url or "",
            github_username=github_username or "",
            dashboard_url=dashboard_link(student_id),
            offer_query=offer_query,
        )
        return await _send_and_log(
            email,
            f"{first_name} {last_name}",
            f"🚀 Your SkillMe Offer Letter — {_domain_label(domain)} Program",
            html,
            email_type="offer_letter",
            student_id=student_id,
        )

    # 5. Certificate ready
    async def send_certificate_ready(
        self,
        first_name: str,
        last_name: str,
        email: str,
        domain: str,
        cert_id: str,
        issued_date: str | None = None,
        student_id: int | None = None,
        batch_id: int | None = None,
    ) -> bool:
        """student_id/batch_id scope the "already sent" check to this one internship. Without
        them it falls back to (email, type), so a person's second certificate email would be
        skipped as a duplicate of their first."""
        if not issued_date:
            issued_date = datetime.utcnow().strftime("%d %B %Y")
        _base = "https://skill-me-intern.in"
        certificate_url = f"{_base}/certificate.html?cert_id={cert_id}"
        verify_url = f"{_base}/verify.html?cert_id={cert_id}"
        lor_url = f"{_base}/lor.html?cert_id={cert_id}"
        html = _render(
            "certificate_ready.html",
            first_name=first_name,
            last_name=last_name,
            domain_label=_domain_label(domain),
            cert_id=cert_id,
            issued_date=issued_date,
            certificate_url=certificate_url,
            verify_url=verify_url,
            lor_url=lor_url,
            student_id=student_id,
        )
        return await _send_and_log(
            email,
            f"{first_name} {last_name}",
            f"🏆 Your Certificate & Letter of Recommendation are Ready — {cert_id}",
            html,
            email_type="certificate_ready",
            student_id=student_id,
            batch_id=batch_id,
        )

    # One-off: the internship period on a certificate was corrected to exactly one month
    # (scripts/send_dates_update_emails.py). `dates` is doc_dates_service.doc_dates_status().
    async def send_dates_update(
        self,
        first_name: str,
        last_name: str,
        email: str,
        domain: str,
        cert_id: str,
        dates: dict,
        student_id: int | None = None,
        batch_id: int | None = None,
    ) -> bool:
        from services.doc_dates_service import fmt_long, parse_day
        start, end = parse_day(dates["start_date"]), parse_day(dates["end_date"])
        lo, hi = parse_day(dates.get("min_start")), parse_day(dates.get("max_start"))
        html = _render(
            "dates_update.html",
            first_name=first_name,
            last_name=last_name,
            domain_label=_domain_label(domain),
            cert_id=cert_id,
            start_long=fmt_long(start),
            end_long=fmt_long(end),
            min_long=fmt_long(lo) if lo else "",
            max_long=fmt_long(hi) if hi else "",
            can_edit=bool(dates.get("can_edit")),
            ends_in_future=end > datetime.utcnow().date(),
            dashboard_url=dashboard_link(student_id, src="dates_email", anchor="dates"),
            certificate_url=f"{settings.frontend_url}/certificate.html?cert_id={cert_id}",
        )
        return await _send_and_log(
            email,
            f"{first_name} {last_name}",
            "We've corrected the dates on your SkillMe certificate",
            html,
            email_type="dates_update",
            student_id=student_id,
            batch_id=batch_id,
        )

    # Stipend seat confirmed (student submitted their certificate ID on the dashboard)
    async def send_stipend_entry_confirmed(
        self,
        first_name: str,
        last_name: str,
        email: str,
        domain: str,
        cert_id: str,
    ) -> bool:
        html = _render(
            "stipend_entry_confirmed.html",
            first_name=first_name,
            last_name=last_name,
            domain_label=_domain_label(domain),
            cert_id=cert_id,
            entered_date=datetime.utcnow().strftime("%d %B %Y"),
        )
        return await _send_and_log(
            email,
            f"{first_name} {last_name}",
            "Your seat in the $100 top-performer stipend is confirmed",
            html,
            email_type="stipend_entry_confirmed",
        )

    # Follow-ups that stop by themselves once the student acts (credential_reminder_service).
    # No deadlines: they remind, they never pressure.
    async def send_credentials_waiting(
        self,
        first_name: str,
        last_name: str,
        email: str,
        domain: str,
        step: int,
        student_id: int | None = None,
        batch_id: int | None = None,
    ) -> bool:
        from services.engagement_service import unsubscribe_url
        # Sent every two weeks until they pay: alternate the follow-up subject so it never repeats twice in a row
        if step <= 1:
            subject = f"{first_name}, your credentials are ready to issue"
        elif step % 2 == 0:
            subject = f"Your {_domain_label(domain)} certificate is still waiting, {first_name}"
        else:
            subject = f"{first_name}, your SkillMe credentials are one step away"
        html = _render(
            "credentials_waiting.html",
            first_name=first_name,
            last_name=last_name,
            domain_label=_domain_label(domain),
            step=step,
            cta_url=dashboard_link(student_id, src="cred_email", anchor="checkout"),
            unsubscribe_url=unsubscribe_url(email),
        )
        return await _send_and_log(
            email,
            f"{first_name} {last_name}",
            subject,
            html,
            email_type="credentials_waiting",
            student_id=student_id,
            batch_id=batch_id,
        )

    # Alumni: start a second internship on the same account (scripts/send_next_internship_invite.py)
    @staticmethod
    def next_internship_invite(
        first_name: str,
        domain: str,
        email: str,
        held: set[str] | None = None,
        student_id: int | None = None,
    ) -> tuple[str, str]:
        """(subject, html) for the alumni invite. Rendered separately so the script can check it."""
        from services.engagement_service import unsubscribe_url
        done = track_slug(domain)
        picks = [{"slug": s, "label": TRACK_LABELS[s], "url": quiz_link(s)}
                 for s in next_track_picks(done, held)]
        html = _render(
            "next_internship_invite.html",
            first_name=first_name,
            domain_label=_domain_label(domain),
            picks=picks,
            browse_url=quiz_link(),
            dashboard_url=dashboard_link(student_id, src="next_email"),
            unsubscribe_url=unsubscribe_url(email),
        )
        return f"{first_name}, your second internship is open", html

    async def send_next_internship_invite(
        self,
        first_name: str,
        last_name: str,
        email: str,
        domain: str,
        held: set[str] | None = None,
        student_id: int | None = None,
        batch_id: int | None = None,
    ) -> bool:
        subject, html = self.next_internship_invite(first_name, domain, email, held, student_id)
        return await _send_and_log(
            email,
            f"{first_name} {last_name}",
            subject,
            html,
            email_type="next_internship_invite",
            student_id=student_id,
            batch_id=batch_id,
        )

    # Announcement: GitHub PR -> LinkedIn submission flow change
    async def send_submission_flow_update(
        self,
        first_name: str,
        last_name: str,
        email: str,
        domain: str,
    ) -> bool:
        html = _render(
            "submission_flow_update.html",
            first_name=first_name,
            last_name=last_name,
            domain_label=_domain_label(domain),
        )
        return await _send_and_log(
            email,
            f"{first_name} {last_name}",
            "📢 Important Update: How You Submit Your Weekly Tasks Has Changed",
            html,
            email_type="submission_flow_update",
        )

    # 4. Weekly task approved
    async def send_task_approved(
        self,
        first_name: str,
        last_name: str,
        email: str,
        domain: str,
        week: int,
        score: int,
        admin_note: str | None = None,
        student_id: int | None = None,
        batch_id: int | None = None,
    ) -> bool:
        html = _render(
            "task_approved.html",
            student_id=student_id,
            first_name=first_name,
            last_name=last_name,
            domain_label=_domain_label(domain),
            week=week,
            score=score,
            admin_note=admin_note,
        )
        return await _send_and_log(
            email,
            f"{first_name} {last_name}",
            f"🎉 Week {week} Task Approved!",
            html,
            email_type="task_approved",
            student_id=student_id,
            batch_id=batch_id,
        )

    # Weekly task rejected — student can fix and resubmit
    async def send_task_rejected(
        self,
        first_name: str,
        last_name: str,
        email: str,
        domain: str,
        week: int,
        admin_note: str | None = None,
        student_id: int | None = None,
        batch_id: int | None = None,
    ) -> bool:
        html = _render(
            "task_rejected.html",
            student_id=student_id,
            first_name=first_name,
            last_name=last_name,
            domain_label=_domain_label(domain),
            week=week,
            admin_note=admin_note,
        )
        return await _send_and_log(
            email,
            f"{first_name} {last_name}",
            f"Week {week} Task Needs Changes — Please Resubmit",
            html,
            email_type="task_rejected",
            student_id=student_id,
            batch_id=batch_id,
        )

    # Weekly task submitted — automatic per-task feedback (see feedback_service)
    async def send_submission_feedback(
        self,
        first_name: str,
        last_name: str,
        email: str,
        domain: str,
        week: int,
        feedback: dict,
        student_id: int | None = None,
        batch_id: int | None = None,
    ) -> bool:
        html = _render(
            "submission_feedback.html",
            student_id=student_id,
            first_name=first_name,
            last_name=last_name,
            domain_label=_domain_label(domain),
            week=week,
            **feedback,
        )
        return await _send_and_log(
            email,
            f"{first_name} {last_name}",
            f"Week {week} submission received — {_domain_label(domain)}",
            html,
            email_type="submission_feedback",
            student_id=student_id,
            batch_id=batch_id,
        )

    # Urgent request fulfilled
    async def send_urgent_request_fulfilled(
        self,
        first_name: str,
        last_name: str,
        email: str,
        domain: str,
        request_type: str,
        student_id: int | None = None,
        batch_id: int | None = None,
    ) -> bool:
        html = _render(
            "urgent_request_fulfilled.html",
            student_id=student_id,
            first_name=first_name,
            last_name=last_name,
            domain_label=_domain_label(domain),
            request_type=request_type,
        )
        return await _send_and_log(
            email,
            f"{first_name} {last_name}",
            "🚀 Your Urgent Request Has Been Fulfilled",
            html,
            email_type="urgent_request_fulfilled",
            student_id=student_id,
            batch_id=batch_id,
        )

    # Student change request answered (approved or rejected) — the only email in that flow
    async def send_change_request_decision(
        self,
        first_name: str,
        last_name: str,
        email: str,
        domain: str,
        request_type: str,
        approved: bool,
        outcome: str | None = None,
        admin_note: str | None = None,
        student_id: int | None = None,
        batch_id: int | None = None,
    ) -> bool:
        from services.change_request_service import LABELS
        label = LABELS.get(request_type, "a change to your internship")
        html = _render(
            "change_request_decision.html",
            student_id=student_id,
            first_name=first_name,
            last_name=last_name,
            domain_label=_domain_label(domain),
            request_label=label,
            approved=approved,
            outcome=outcome,
            admin_note=admin_note,
        )
        subject = f"{label}: {'approved' if approved else 'not approved'} — SkillMe"
        return await _send_and_log(
            email,
            f"{first_name} {last_name}",
            subject,
            html,
            email_type="change_request_approved" if approved else "change_request_rejected",
            student_id=student_id,
            batch_id=batch_id,
        )

    # Task inactivity reminder
    async def send_task_reminder(
        self,
        first_name: str,
        last_name: str,
        email: str,
        domain: str,
        week_due: int,
        days_inactive: int,
        completed_tasks: int,
        student_id: int | None = None,
        batch_id: int | None = None,
    ) -> bool:
        html = _render(
            "task_reminder.html",
            student_id=student_id,
            first_name=first_name,
            last_name=last_name,
            domain_label=_domain_label(domain),
            week_due=week_due,
            days_inactive=days_inactive,
            completed_tasks=completed_tasks,
        )
        return await _send_and_log(
            email,
            f"{first_name} {last_name}",
            f"⏰ You're falling behind — Week {week_due} task is overdue",
            html,
            email_type="task_reminder",
            student_id=student_id,
            batch_id=batch_id,
        )

    # Test utility
    async def send_activation(self, kind: str, step: int, to_email: str, to_name: str,
                              student_id: int, batch_id: int | None, **ctx) -> bool:
        """Send one activation/engagement email. Logged as email_type 'activation_<kind>'."""
        subject, html = render_activation_email(kind, step, **ctx)
        return await _send_and_log(to_email, to_name, subject, html,
                                   email_type=f"activation_{kind}", student_id=student_id, batch_id=batch_id)

    async def send_test_email(self, to_email: str) -> bool:
        """Send a test email to verify SMTP configuration."""
        html = _render(
            "application_received.html",
            first_name="Test",
            last_name="User",
            email=to_email,
            domain_label="Web Development",
        )
        return await _send_and_log(
            to_email,
            "Test User",
            "🧪 SkillMe Email Test — SMTP Working!",
            html,
            email_type="test",
        )


# Singleton instance
email_service = EmailService()
