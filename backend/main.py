"""
SkillMe — FastAPI Backend
Main application entry point.

Run with:
    uvicorn main:app --reload --port 8000
"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from config import settings
from db.database import db, read_stats, _request_usage
from middleware.auth import require_admin
from fastapi import Depends
from services.scheduler_service import scheduler_service
from routes.admin import router as admin_router
from routes.students import router as students_router
from routes.certificates import router as certificates_router
from routes.payments import router as payments_router
from routes.auth import router as auth_router
from routes.portfolio import router as portfolio_router
from routes.tasks import router as tasks_router
from routes.webhooks import router as webhooks_router

# Rate limiter
limiter = Limiter(key_func=get_remote_address)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)-20s | %(levelname)-7s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("skillme")

# Frontend root — one level up from backend/
FRONTEND_DIR = Path(__file__).parent.parent

# ──────────────────────────────────────────────
# App Lifecycle
# ──────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown events."""
    # Startup
    logger.info("Starting SkillMe backend...")
    await db.connect()
    logger.info(f"Database connected: {settings.turso_db_url}")

    # Start the task scheduler
    scheduler_service.start()

    # Stall alarm: logs a WARNING whenever something blocks the server for 250 ms or more.
    from services import loop_monitor
    monitor_task = loop_monitor.start()

    # Daily task inactivity reminders — 10:00 AM IST
    from apscheduler.triggers.cron import CronTrigger

    async def daily_task_reminders():
        from services.reminder_service import send_reminders
        result = await send_reminders()
        logger.info("Daily task reminders: %s", result)

    scheduler_service._scheduler.add_job(
        daily_task_reminders,
        trigger=CronTrigger(hour=10, minute=0, timezone="Asia/Kolkata"),
        id="daily_task_reminders",
        replace_existing=True,
        misfire_grace_time=3600,
    )

    # Credential follow-up — 11:00 AM IST: "your credentials are waiting" to students who are
    # eligible but haven't paid, once every two weeks until they pay.
    async def daily_credential_reminders():
        from services.credential_reminder_service import send_credential_reminders
        try:
            result = await send_credential_reminders()
            logger.info("Daily credential reminders: %s", result)
        except Exception as exc:  # noqa: BLE001
            logger.error("credential reminders failed: %s", exc)

    scheduler_service._scheduler.add_job(
        daily_credential_reminders,
        trigger=CronTrigger(hour=11, minute=0, timezone="Asia/Kolkata"),
        id="daily_credential_reminders",
        replace_existing=True,
        misfire_grace_time=3600,
    )

    # Engagement engine — hourly 09:00-20:00 IST. A no-op unless an admin switched it on,
    # and it can only send real email when ENGAGEMENT_LIVE_ALLOWED is set on the server.
    async def engagement_tick():
        from services.engagement_service import run_tick
        try:
            await run_tick()
        except Exception as exc:  # noqa: BLE001
            logger.error("engagement tick failed: %s", exc)

    scheduler_service._scheduler.add_job(
        engagement_tick,
        trigger=CronTrigger(hour="9-20", minute=15, timezone="Asia/Kolkata"),
        id="engagement_tick",
        replace_existing=True,
        misfire_grace_time=1800,
    )

    # Email outbox — every minute, and right away at startup: sends anything still queued
    # (e.g. a bulk enroll's offer letters interrupted by a restart) plus due retries.
    from datetime import datetime as _dt, timezone as _tz
    from apscheduler.triggers.interval import IntervalTrigger
    from services.email_service import drain_outbox

    scheduler_service._scheduler.add_job(
        drain_outbox,
        trigger=IntervalTrigger(minutes=1),
        id="email_outbox_drain",
        replace_existing=True,
        next_run_time=_dt.now(_tz.utc),  # aware, so the scheduler's IST timezone can't shift it
        max_instances=1,
        coalesce=True,
        misfire_grace_time=120,
    )

    # Failed emails — every 5 minutes: resend each failure automatically, at most twice
    # (15 min after it failed, then 60 min later). See email_service.retry_failed_emails.
    from services.email_service import retry_failed_emails

    scheduler_service._scheduler.add_job(
        retry_failed_emails,
        trigger=IntervalTrigger(minutes=5),
        id="failed_email_auto_resend",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
    )

    yield

    # Shutdown
    logger.info("Shutting down SkillMe backend...")
    await loop_monitor.stop(monitor_task)
    scheduler_service.shutdown()
    await db.disconnect()
    logger.info("Cleanup complete.")


# ──────────────────────────────────────────────
# App Setup
# ──────────────────────────────────────────────

app = FastAPI(
    title="SkillMe API",
    description="Backend API for SkillMe — India's open-source internship platform. Manages student applications, enrollment, and progress tracking.",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# Admin read cache (middleware/admin_cache.py). Registered BEFORE CORSMiddleware so it sits
# inside it (Starlette makes the last-added middleware the outermost): cached answers still
# pass through CORS on the way out and get its headers.
from middleware.admin_cache import admin_cache_middleware
app.middleware("http")(admin_cache_middleware)

# CORS — allow frontend requests
# In production: set ALLOWED_ORIGINS=https://your-app.vercel.app in Render env vars
_cors_origins = [o.strip() for o in settings.allowed_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Cache-Control middleware to prevent deployment stale caching
@app.middleware("http")
async def add_cache_control_header(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.endswith((".html", ".js", ".css")) or path in ["/admin", "/dashboard", "/apply", "/quiz", "/certificate", "/lor", "/offer"]:
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response

# Turso rows-read accounting per route (see db/database.py: ReadStats)
@app.middleware("http")
async def db_usage_middleware(request: Request, call_next):
    acc = [0, 0, 0]  # rows_read, rows_written, statements
    token = _request_usage.set(acc)
    try:
        return await call_next(request)
    finally:
        _request_usage.reset(token)
        route = request.scope.get("route")
        read_stats.record_route(f"{request.method} {getattr(route, 'path', None) or '(unmatched)'}", acc)


@app.get("/api/admin/db-usage", include_in_schema=False)
async def db_usage(reset: bool = False, top: int = 30, _: str = Depends(require_admin)):
    """Rows read/written per route and per SQL statement since this process started (Turso bills reads)."""
    snap = read_stats.snapshot(max(1, min(top, 200)))
    if reset:
        read_stats.reset()
    return snap


# Rate limiting
app.state.limiter = limiter


@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    # slowapi's default body is {"error": ...}; the frontend shows `detail`, so add it
    # (otherwise a rate-limited student sees a misleading "check your email" message).
    base = _rate_limit_exceeded_handler(request, exc)
    response = JSONResponse(
        status_code=429,
        content={"detail": "Too many requests. Please wait a minute and try again.", "error": f"Rate limit exceeded: {exc.detail}"},
    )
    for key in ("Retry-After", "X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset"):
        if key in base.headers:
            response.headers[key] = base.headers[key]
    return response

@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    logger.error(f"Unhandled exception on {request.method} {request.url.path}: {exc}", exc_info=True)
    # Generic message only: exception text can contain SQL, file paths or config values.
    # This handler runs outside CORSMiddleware, so echo the origin ourselves (allowed origins only),
    # otherwise the browser hides the response and the frontend shows a network error instead.
    headers = {}
    origin = request.headers.get("origin")
    if origin and ("*" in _cors_origins or origin in _cors_origins):
        headers = {"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Credentials": "true", "Vary": "Origin"}
    return JSONResponse(
        status_code=500,
        content={"detail": "Something went wrong on our side. Please try again in a moment."},
        headers=headers,
    )

# Mount routers
app.include_router(admin_router)
app.include_router(students_router)
app.include_router(certificates_router)
app.include_router(payments_router)
app.include_router(auth_router)
app.include_router(portfolio_router)
app.include_router(tasks_router)
app.include_router(webhooks_router)

# Student activation & retention layer (additive; every feature is gated by admin settings)
from routes.activation import router as activation_router, public_router as activation_public_router
from routes.admin_activation import router as admin_activation_router
app.include_router(activation_router)
app.include_router(activation_public_router)
app.include_router(admin_activation_router)


# ──────────────────────────────────────────────
# Clean & Legacy URL Page Routes
# ──────────────────────────────────────────────

_PAGES = {
    "index":       "index.html",
    "admin":       "admin.html",
    "dashboard":   "dashboard.html",
    "apply":       "apply.html",
    "certificate": "certificate.html",
    "verify":      "verify.html",
    "lor":         "lor.html",
    "offer":       "offer.html",
    "contact":     "contact.html",
    "quiz":        "quiz.html",
    "privacy":     "privacy.html",
    "terms":       "terms.html",
    "refunds":     "refunds.html",
}

for _slug, _filename in _PAGES.items():
    _filepath = FRONTEND_DIR / _filename
    if _filepath.exists():
        def _make_handler(fp):
            async def _handler():
                return FileResponse(fp)
            _handler.__name__ = f"serve_{fp.stem}"
            return _handler
        # Serve both /slug and /slug.html
        app.get(f"/{_slug}", tags=["pages"], include_in_schema=False)(_make_handler(_filepath))
        app.get(f"/{_filename}", tags=["pages"], include_in_schema=False)(_make_handler(_filepath))

@app.get("/internships", tags=["pages"], include_in_schema=False)
@app.get("/internships/{slug}", tags=["pages"], include_in_schema=False)
async def serve_internship_page(slug: str = "index"):
    """Clean URLs for the generated track pages (Vercel does this with cleanUrls in production)."""
    name = slug[:-5] if slug.endswith(".html") else slug
    page = FRONTEND_DIR / "internships" / f"{name}.html"
    if not name.replace("-", "").isalnum() or not page.is_file():
        raise HTTPException(status_code=404, detail="Not found")
    return FileResponse(page)


@app.get("/p/{username}", tags=["pages"], include_in_schema=False)
async def serve_portfolio(username: str):
    return FileResponse(FRONTEND_DIR / "portfolio.html")

@app.get("/", tags=["pages"], include_in_schema=False)
async def root_page():
    """Serve index.html at root."""
    index_file = FRONTEND_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return {"service": "SkillMe API", "status": "running"}


# HEAD too: uptime monitors (UptimeRobot free) probe with HEAD, which otherwise falls through
# to the static mount below and 404s.
@app.api_route("/health", methods=["GET", "HEAD"], tags=["health"])
@app.api_route("/api/health", methods=["GET", "HEAD"], tags=["health"])
async def health():
    """Detailed health check."""
    db_ok = False
    try:
        await db.execute("SELECT 1")
        db_ok = True
    except Exception as exc:
        logger.warning("Health check: database unreachable: %s", exc)

    return {
        "status": "healthy" if db_ok else "degraded",
        "database": "connected" if db_ok else "disconnected",
    }


class _FrontendStaticFiles(StaticFiles):
    """Serves only public web assets. Never dotfiles (.env, .git), server code or other repo folders."""

    _BLOCKED_DIRS = {"backend", "archive", "tools", "brag-output", "node_modules", "SkillMe-Intern-Tasks"}
    _ALLOWED_EXT = {
        ".html", ".css", ".js", ".mjs", ".map", ".json", ".txt", ".xml", ".webmanifest",
        ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".avif", ".ico",
        ".woff", ".woff2", ".ttf", ".otf", ".mp4", ".webm", ".mp3", ".pdf",
    }

    async def get_response(self, path: str, scope):
        parts = [p for p in path.replace("\\", "/").split("/") if p]
        last = parts[-1] if parts else ""
        if (
            any(p.startswith(".") for p in parts)
            or (parts and parts[0] in self._BLOCKED_DIRS)
            or ("." in last and Path(last).suffix.lower() not in self._ALLOWED_EXT)
        ):
            raise HTTPException(status_code=404, detail="Not Found")
        return await super().get_response(path, scope)


# Serve the frontend's static assets — only when the frontend is actually next to the backend
# (local dev). In the production container FRONTEND_DIR is "/", and mounting it exposed the
# whole filesystem, server source included. Production serves the frontend from Vercel.
if (FRONTEND_DIR / "index.html").is_file():
    app.mount("/", _FrontendStaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
