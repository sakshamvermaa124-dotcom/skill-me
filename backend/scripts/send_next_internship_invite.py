"""
Invite paid alumni (a paid, issued certificate) to start a second internship on the same account.

Who: every non-test person with a paid payment and a certificate for the same internship, who
holds only that one internship, isn't suppressed (unsubscribed, spam report, hard bounce) and has
never been sent this invite. One email per person.

The emails are not sent from this machine. With --queue they are stored in email_logs as
'queued', and production's outbox (drain_outbox, every minute) sends them through its own Brevo
accounts and quota checks. SMTP is switched off inside this script, so nothing can go out from here.

Run from backend/ with the production database and URLs in the environment:
    python scripts/send_next_internship_invite.py --skip-id 3          # dry run + HTML previews
    python scripts/send_next_internship_invite.py --to me@example.com  # queue one copy to yourself
    python scripts/send_next_internship_invite.py --queue              # queue the real emails
"""
import argparse
import asyncio
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import settings
from db.database import db
from services.email_service import email_service, queue_emails, track_slug
from services.engagement_service import suppression_reason

LIVE_BACKEND = "https://skill-me-yi2p.onrender.com"
LIVE_FRONTEND = "https://skill-me-intern.in"


def nice(name: str | None) -> str:
    """'JONNY' / 'bunty' -> 'Jonny' / 'Bunty'. Mixed case is left as the person typed it."""
    n = (name or "").strip()
    return n.title() if n and (n.isupper() or n.islower()) else n


async def candidates(skip_ids: set[int]) -> tuple[list[dict], list[str]]:
    rows = await db.fetch_all(
        """SELECT s.id AS student_id, s.email, s.first_name, s.last_name, s.domain, c.batch_id
           FROM payments p
           JOIN certificates c ON c.student_id = p.student_id AND c.batch_id = p.batch_id
           JOIN students s ON s.id = p.student_id
           WHERE p.status = 'paid' AND COALESCE(p.is_test, 0) = 0 AND COALESCE(s.is_test, 0) = 0
           GROUP BY s.id, c.batch_id
           ORDER BY s.id"""
    )
    invited = {r["e"] for r in await db.fetch_all(
        "SELECT DISTINCT lower(recipient_email) AS e FROM email_logs WHERE email_type = 'next_internship_invite'")}
    out, skipped, seen = [], [], set()
    for r in rows:
        em = (r["email"] or "").strip().lower()
        sid = int(r["student_id"])
        if not em or em in seen:
            continue
        seen.add(em)
        if sid in skip_ids:
            skipped.append(f"{sid} {em}: skipped by --skip-id")
            continue
        if em in invited:
            skipped.append(f"{sid} {em}: already invited")
            continue
        reason = await suppression_reason(em)
        if reason:
            skipped.append(f"{sid} {em}: {reason}")
            continue
        held_rows = await db.fetch_all("SELECT domain FROM students WHERE lower(email) = ?", (em,))
        if len(held_rows) > 1:
            skipped.append(f"{sid} {em}: already has {len(held_rows)} internships")
            continue
        out.append({
            "student_id": sid, "batch_id": int(r["batch_id"]), "email": em,
            "first_name": nice(r["first_name"]), "last_name": nice(r["last_name"]),
            "domain": r["domain"] or "web-dev",
            "held": {s for s in (track_slug(h["domain"]) for h in held_rows) if s},
        })
    return out, skipped


def check(subject: str, html: str, r: dict) -> list[str]:
    """Problems that must never reach an inbox."""
    problems = []
    if not r["first_name"]:
        problems.append("no first name")
    if not track_slug(r["domain"]):
        problems.append(f"unknown track {r['domain']!r}")
    for bad in ("{{", "}}", "{%", "None", "undefined", "localhost", "127.0.0.1"):
        if bad in subject or bad in html:
            problems.append(f"contains {bad!r}")
    if f"{LIVE_BACKEND}/api/engagement/unsubscribe?" not in html:
        problems.append("no live unsubscribe link")
    if f"{LIVE_FRONTEND}/dashboard.html?sid={r['student_id']}&amp;from=next_email" not in html:
        problems.append("dashboard button doesn't open this internship")
    if len(re.findall(r"/quiz\?domain=", html)) != 3:
        problems.append("expected 3 track suggestions")
    return problems


async def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--queue", action="store_true", help="queue the real emails (default: dry run)")
    ap.add_argument("--to", help="queue one copy (the first recipient's email) to this address instead")
    ap.add_argument("--skip-id", type=int, action="append", default=[], help="student id to leave out (repeatable)")
    ap.add_argument("--preview-dir", default=str(Path.home() / "dbmeasure" / "invite-preview"))
    args = ap.parse_args()

    if settings.backend_url.rstrip("/") != LIVE_BACKEND or settings.frontend_url.rstrip("/") != LIVE_FRONTEND:
        sys.exit(f"Refusing: links would point at {settings.backend_url} / {settings.frontend_url}. "
                 f"Set BACKEND_URL={LIVE_BACKEND} FRONTEND_URL={LIVE_FRONTEND}.")
    if (args.queue or args.to) and not settings.turso_auth_token:
        sys.exit("Refusing to queue: TURSO_DB_URL / TURSO_AUTH_TOKEN aren't the production database.")
    # Never send from this machine: production's outbox does the sending.
    settings.smtp_user = settings.smtp_password = settings.smtp_extra_accounts = ""

    rows, skipped = await candidates(set(args.skip_id))
    print(f"{len(rows)} to invite, {len(skipped)} left out")
    for s in skipped:
        print("  left out:", s)

    preview = Path(args.preview_dir)
    preview.mkdir(parents=True, exist_ok=True)
    bad = 0
    for r in rows:
        subject, html = email_service.next_internship_invite(
            r["first_name"], r["domain"], r["email"], r["held"], r["student_id"])
        problems = check(subject, html, r)
        bad += bool(problems)
        (preview / f"{r['student_id']}.html").write_text(html, encoding="utf-8")
        picks = re.findall(r"/quiz\?domain=([a-z0-9+-]+)", html)
        print(f"  {r['student_id']:>5}  {r['first_name']} {r['last_name']} <{r['email']}>  "
              f"{r['domain']} -> {', '.join(picks)}{'  PROBLEMS: ' + '; '.join(problems) if problems else ''}")
    print(f"\nSubject example: {email_service.next_internship_invite(rows[0]['first_name'], rows[0]['domain'], rows[0]['email'])[0]}"
          if rows else "")
    print(f"HTML previews in {preview}")
    if bad:
        sys.exit(f"{bad} email(s) have problems: nothing queued.")

    if args.to:
        r = rows[0]
        with queue_emails():
            ok = await email_service.send_next_internship_invite(
                r["first_name"], r["last_name"], args.to.strip().lower(), r["domain"], r["held"])
        print(f"Copy for {r['first_name']} queued to {args.to}: {ok}")
    elif args.queue:
        queued = 0
        with queue_emails():
            for r in rows:
                queued += bool(await email_service.send_next_internship_invite(
                    r["first_name"], r["last_name"], r["email"], r["domain"], r["held"],
                    student_id=r["student_id"], batch_id=r["batch_id"]))
        print(f"Queued {queued} of {len(rows)}. Production's outbox sends them within a minute or two.")
    else:
        print("Dry run: nothing queued.")
    await db.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
