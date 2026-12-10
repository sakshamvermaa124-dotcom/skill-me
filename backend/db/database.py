"""
SkillMe — Database Layer
Async LibSQL (Turso) database client.
Replaces aiosqlite with cloud-persistent storage so data survives redeployments.
"""

import asyncio
import contextvars
import logging
import re
import threading
import time
from pathlib import Path
from config import settings

try:
    import libsql_experimental as libsql
except ImportError:
    import sqlite3 as libsql

logger = logging.getLogger("skillme.database")

SCHEMA_PATH = Path(__file__).parent / "schema.sql"

# ── Rows-read accounting ──────────────────────────────────────────
# Turso bills (and on the free plan, blocks the whole account) by rows READ, i.e. rows a
# query looks at, not rows it returns. Turso reports rows_read on every HTTP result, so we
# total it per SQL statement and per API route, in memory, since this process started.
# Read it at GET /api/admin/db-usage. The per-request accumulator is a list stored in a
# ContextVar: asyncio.to_thread copies the context, and mutating the shared list (not
# re-setting the var) is what lets worker threads add to the request's total.
_request_usage: contextvars.ContextVar = contextvars.ContextVar("db_request_usage", default=None)
HEAVY_STATEMENT_ROWS = 20_000  # log a warning when one statement reads more than this


class ReadStats:
    MAX_STATEMENTS = 400  # distinct SQL strings kept; the rest pool into "(other)"

    def __init__(self):
        self._lock = threading.Lock()
        self.reset()

    def reset(self):
        with self._lock:
            self.started = time.time()
            self.total = [0, 0, 0]  # statements, rows_read, rows_written
            self.by_sql: dict[str, list] = {}  # sql -> [calls, rows_read, rows_written, max_rows_read]
            self.by_route: dict[str, list] = {}  # "GET /path" -> [requests, rows_read, rows_written, statements]

    @staticmethod
    def _key(sql: str) -> str:
        return re.sub(r"\s+", " ", sql).strip()[:300]

    def record_statement(self, sql: str, rows_read: int, rows_written: int) -> None:
        acc = _request_usage.get()
        if acc is not None:
            acc[0] += rows_read
            acc[1] += rows_written
            acc[2] += 1
        key = self._key(sql)
        with self._lock:
            self.total[0] += 1
            self.total[1] += rows_read
            self.total[2] += rows_written
            row = self.by_sql.get(key)
            if row is None:
                if len(self.by_sql) >= self.MAX_STATEMENTS:
                    key = "(other)"
                row = self.by_sql.setdefault(key, [0, 0, 0, 0])
            row[0] += 1
            row[1] += rows_read
            row[2] += rows_written
            row[3] = max(row[3], rows_read)
        if rows_read >= HEAVY_STATEMENT_ROWS:
            logger.warning("Heavy query: %d rows read: %s", rows_read, key[:200])

    def record_route(self, route: str, acc: list) -> None:
        if not acc[2]:
            return  # no database work (static files, cache hits)
        with self._lock:
            row = self.by_route.setdefault(route, [0, 0, 0, 0])
            row[0] += 1
            row[1] += acc[0]
            row[2] += acc[1]
            row[3] += acc[2]

    def snapshot(self, top: int = 30) -> dict:
        with self._lock:
            hours = max((time.time() - self.started) / 3600, 1e-9)
            routes_read = sum(r[1] for r in self.by_route.values())
            sql = sorted(self.by_sql.items(), key=lambda kv: kv[1][1], reverse=True)[:top]
            routes = sorted(self.by_route.items(), key=lambda kv: kv[1][1], reverse=True)[:top]
            return {
                "since_epoch": int(self.started),
                "hours": round(hours, 2),
                "statements": self.total[0],
                "rows_read": self.total[1],
                "rows_written": self.total[2],
                "rows_read_per_hour": int(self.total[1] / hours),
                # Reads outside any HTTP request: scheduled jobs (outbox, reminders) and startup.
                "rows_read_background": self.total[1] - routes_read,
                "top_routes": [
                    {"route": k, "requests": v[0], "rows_read": v[1], "rows_written": v[2],
                     "avg_rows_read": v[1] // max(v[0], 1), "statements": v[3]}
                    for k, v in routes],
                "top_queries": [
                    {"sql": k, "calls": v[0], "rows_read": v[1], "rows_written": v[2],
                     "avg_rows_read": v[1] // max(v[0], 1), "max_rows_read": v[3]}
                    for k, v in sql],
            }


read_stats = ReadStats()


class Database:
    """Async LibSQL (Turso) database wrapper with sqlite3 fallback — API-compatible.
    
    Includes automatic reconnect logic to handle Turso stream expiry errors
    (error: 'stream not found') that occur after periods of inactivity.
    """

    def __init__(self, url: str, auth_token: str):
        self._url = url
        self._auth_token = auth_token
        self._conn: libsql.Connection | None = None
        self._http = None  # shared httpx.Client: keep-alive avoids a TLS handshake per query
        self._http_lock = threading.Lock()

    def _make_connection(self) -> libsql.Connection:
        """Create a fresh libsql / sqlite3 connection."""
        if self._auth_token and getattr(libsql, "__name__", "") == "libsql_experimental":
            return libsql.connect(self._url, auth_token=self._auth_token)
        else:
            url = self._url
            if url.startswith("libsql://") or url.startswith("https://"):
                url = "local.db"
            return libsql.connect(url)

    def _reconnect(self):
        """Drop the stale connection and open a fresh one (no schema re-run needed)."""
        try:
            if self._conn:
                self._conn.close()
        except Exception:
            pass
        self._conn = self._make_connection()
        logger.info("Database: reconnected to Turso after stream expiry.")

    def _execute_with_retry(self, fn, *args, **kwargs):
        """Call fn(*args) and retry once on Turso stream-expiry errors."""
        try:
            return fn(*args, **kwargs)
        except Exception as e:
            err = str(e)
            if "stream not found" in err or "Hrana" in err or "stream" in err.lower():
                logger.warning(f"Turso stream error, reconnecting: {err}")
                self._reconnect()
                return fn(*args, **kwargs)
            raise

    def _uses_http(self) -> bool:
        return bool(self._auth_token) and getattr(libsql, "__name__", "") != "libsql_experimental"

    async def connect(self):
        """Initialize the LibSQL connection and create tables from schema."""
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        statements = [s.strip() for s in schema_sql.split(";") if s.strip()]

        if self._uses_http():
            # Without the native driver, _make_connection() points at a local file,
            # so schema/migrations must go over HTTP to actually reach Turso.
            for stmt in statements + self._migrations():
                try:
                    self._run_turso_http(stmt)
                except Exception as e:
                    if "duplicate column" not in str(e).lower():
                        logger.warning(f"Schema statement skipped: {e}")
            logger.info(f"Database schema verified over HTTP: {self._url}")
            return

        conn = self._make_connection()
        try:
            for stmt in statements:
                conn.execute(stmt)
            conn.commit()
            for migration in self._migrations():
                try:
                    conn.execute(migration)
                    conn.commit()
                except Exception:
                    pass  # Column already exists — safe to ignore
            logger.info(f"Database schema verified: {self._url}")
        finally:
            conn.close()

    @staticmethod
    def _migrations() -> list[str]:
        """Idempotent migrations — safe to run on every startup."""
        migrations = [
            "ALTER TABLE students ADD COLUMN domain TEXT",
            # email_logs table — added in v2; safe no-op if schema already ran
            """CREATE TABLE IF NOT EXISTS email_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                recipient_email TEXT NOT NULL,
                recipient_name  TEXT,
                email_type      TEXT NOT NULL,
                subject         TEXT NOT NULL,
                student_id      INTEGER,
                batch_id        INTEGER,
                status          TEXT NOT NULL DEFAULT 'sent',
                error_message   TEXT,
                sent_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            "CREATE INDEX IF NOT EXISTS idx_email_logs_recipient ON email_logs(recipient_email)",
            "CREATE INDEX IF NOT EXISTS idx_email_logs_type ON email_logs(email_type)",
            "CREATE INDEX IF NOT EXISTS idx_email_logs_sent_at ON email_logs(sent_at)",
            "ALTER TABLE email_logs ADD COLUMN body TEXT", # v3 update
            # otp_tokens — student OTP login (v3)
            """CREATE TABLE IF NOT EXISTS otp_tokens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL,
                otp_hash TEXT NOT NULL,
                expires_at TIMESTAMP NOT NULL,
                used INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            "CREATE INDEX IF NOT EXISTS idx_otp_email ON otp_tokens(email)",
            # referral_codes — one per student (v3)
            """CREATE TABLE IF NOT EXISTS referral_codes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL UNIQUE,
                code TEXT NOT NULL UNIQUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            "CREATE INDEX IF NOT EXISTS idx_referral_codes_code ON referral_codes(code)",
            # referral_conversions (v3)
            """CREATE TABLE IF NOT EXISTS referral_conversions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                referrer_student_id INTEGER NOT NULL,
                referred_student_id INTEGER,
                referred_email TEXT NOT NULL,
                status TEXT DEFAULT 'clicked',
                discount_applied INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            "CREATE INDEX IF NOT EXISTS idx_referral_conv_referrer ON referral_conversions(referrer_student_id)",
            # payment_unlocked_at — set on enrollments when an admin fulfills a sub-50% urgent request (v5)
            "ALTER TABLE enrollments ADD COLUMN payment_unlocked_at TIMESTAMP",
            # Email delivery/engagement tracking via Brevo webhook events (v6)
            "ALTER TABLE email_logs ADD COLUMN message_tag TEXT",
            "ALTER TABLE email_logs ADD COLUMN delivered_at TIMESTAMP",
            "ALTER TABLE email_logs ADD COLUMN opened_at TIMESTAMP",
            "ALTER TABLE email_logs ADD COLUMN opened_count INTEGER DEFAULT 0",
            "ALTER TABLE email_logs ADD COLUMN clicked_at TIMESTAMP",
            "ALTER TABLE email_logs ADD COLUMN clicked_count INTEGER DEFAULT 0",
            "ALTER TABLE email_logs ADD COLUMN bounced_at TIMESTAMP",
            "ALTER TABLE email_logs ADD COLUMN bounce_type TEXT",
            "ALTER TABLE email_logs ADD COLUMN spam_reported_at TIMESTAMP",
            "ALTER TABLE email_logs ADD COLUMN unsubscribed_at TIMESTAMP",
            "ALTER TABLE email_logs ADD COLUMN last_event TEXT",
            "ALTER TABLE email_logs ADD COLUMN last_event_at TIMESTAMP",
            "CREATE INDEX IF NOT EXISTS idx_email_logs_tag ON email_logs(message_tag)",
            # Which Brevo account (SMTP login) delivered this email — drives per-account daily quota (v9)
            "ALTER TABLE email_logs ADD COLUMN smtp_account TEXT",
            "CREATE INDEX IF NOT EXISTS idx_email_logs_smtp_account ON email_logs(smtp_account, sent_at)",
            # Durable email outbox (v14): admin lifecycle emails are stored as 'queued' before the
            # request returns and sent by drain_outbox(), so a restart can't lose them.
            "ALTER TABLE email_logs ADD COLUMN attempts INTEGER DEFAULT 0",
            "ALTER TABLE email_logs ADD COLUMN next_attempt_at TIMESTAMP",
            "ALTER TABLE email_logs ADD COLUMN claim_token TEXT",
            "ALTER TABLE email_logs ADD COLUMN claimed_at TIMESTAMP",
            "CREATE INDEX IF NOT EXISTS idx_email_logs_status ON email_logs(status, next_attempt_at)",
            # Auto-generated feedback emailed to the student when they submit a week's task (v7)
            "ALTER TABLE submissions ADD COLUMN feedback TEXT",
            # Indexes for the admin analytics dashboard (v8) — without these, revenue/domain
            # aggregation queries full-scan payments/students as those tables grow.
            "CREATE INDEX IF NOT EXISTS idx_payments_status ON payments(status)",
            "CREATE INDEX IF NOT EXISTS idx_payments_created ON payments(created_at)",
            "CREATE INDEX IF NOT EXISTS idx_students_domain ON students(domain)",
            # Screening quiz score submitted with the application (v9)
            "ALTER TABLE students ADD COLUMN quiz_score INTEGER",
            "ALTER TABLE students ADD COLUMN quiz_total INTEGER",
            # One application per (email, track) (v10). Databases created before v10 also need
            # scripts/migrate_multi_domain.py to drop the old UNIQUE(email) column constraint.
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_students_email_domain ON students(lower(email), domain)",
            # Lets the admin list's "other tracks" lookup (lower(email) = lower(email)) use an index (v11)
            "CREATE INDEX IF NOT EXISTS idx_students_email_lower ON students(lower(email))",
            # How many tries a weekly task took (v12) — admin UX analytics
            "ALTER TABLE submissions ADD COLUMN attempts INTEGER DEFAULT 1",
            # Analytics v2 (v13): attribution, payment lifecycle, test flags — additive only
            "ALTER TABLE students ADD COLUMN is_test INTEGER DEFAULT 0",
            "ALTER TABLE students ADD COLUMN utm_source TEXT",
            "ALTER TABLE students ADD COLUMN utm_medium TEXT",
            "ALTER TABLE students ADD COLUMN utm_campaign TEXT",
            "ALTER TABLE students ADD COLUMN utm_content TEXT",
            "ALTER TABLE students ADD COLUMN referral_code TEXT",
            "ALTER TABLE students ADD COLUMN landing_page TEXT",
            "ALTER TABLE students ADD COLUMN referrer TEXT",
            "ALTER TABLE students ADD COLUMN first_touch_source TEXT",
            "ALTER TABLE students ADD COLUMN first_touch_at TIMESTAMP",
            "ALTER TABLE students ADD COLUMN last_touch_source TEXT",
            "ALTER TABLE students ADD COLUMN last_touch_campaign TEXT",
            "ALTER TABLE students ADD COLUMN last_touch_at TIMESTAMP",
            "ALTER TABLE students ADD COLUMN attribution_captured INTEGER DEFAULT 0",
            "ALTER TABLE payments ADD COLUMN is_test INTEGER DEFAULT 0",
            "ALTER TABLE payments ADD COLUMN initiated_at TIMESTAMP",
            "ALTER TABLE payments ADD COLUMN completed_at TIMESTAMP",
            "ALTER TABLE payments ADD COLUMN failure_code TEXT",
            "ALTER TABLE payments ADD COLUMN failure_reason TEXT",
            "ALTER TABLE payments ADD COLUMN discount_code TEXT",
            "ALTER TABLE payments ADD COLUMN confirmed_via TEXT",
            "ALTER TABLE payments ADD COLUMN last_touch_source TEXT",
            "ALTER TABLE payments ADD COLUMN last_touch_campaign TEXT",
            # No-op where it already exists (it is in schema.sql); insurance for very old tables.
            "ALTER TABLE payments ADD COLUMN currency TEXT DEFAULT 'INR'",
            # INR-equivalent (paise) of the order; equals amount for INR orders. NULL on legacy (all INR) rows.
            "ALTER TABLE payments ADD COLUMN amount_inr INTEGER",
            "ALTER TABLE certificates ADD COLUMN issued_via TEXT",
            "ALTER TABLE certificates ADD COLUMN payment_id INTEGER",
            # Joining date before the student first moved it earlier (doc_dates_service)
            "ALTER TABLE batches ADD COLUMN original_start_date TEXT",
            "ALTER TABLE otp_tokens ADD COLUMN verified_at TIMESTAMP",
            "ALTER TABLE otp_tokens ADD COLUMN attempts INTEGER DEFAULT 0",
            "ALTER TABLE students ADD COLUMN country TEXT",
            "ALTER TABLE students ADD COLUMN country_source TEXT",
            "CREATE INDEX IF NOT EXISTS idx_students_country ON students(country)",
            """CREATE TABLE IF NOT EXISTS payment_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider_event_id TEXT NOT NULL UNIQUE,
                event_type TEXT NOT NULL,
                razorpay_order_id TEXT,
                razorpay_payment_id TEXT,
                payload TEXT,
                received_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )""",
            # Codifies the existing test-id rule only; no other row is touched.
            "UPDATE payments SET is_test = 1 WHERE COALESCE(is_test,0) = 0 AND (COALESCE(razorpay_payment_id,'') LIKE 'pay_test%' OR COALESCE(razorpay_payment_id,'') LIKE 'pay_mock%')",
            # Constraints/indexes. Unique ones are no-ops (ignored) if legacy duplicates exist.
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_payments_rzp_payment ON payments(razorpay_payment_id) WHERE razorpay_payment_id IS NOT NULL",
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_enrollments_one_active ON enrollments(student_id) WHERE status != 'dropped'",
            "CREATE INDEX IF NOT EXISTS idx_payments_student_status ON payments(student_id, status)",
            "CREATE INDEX IF NOT EXISTS idx_submissions_student_status_week ON submissions(student_id, status, week)",
            # Homepage feed + wall of work: newest approved submissions. Without it each call
            # sorted every approved submission (~3,200 Turso rows read per query, 9 Dec).
            "CREATE INDEX IF NOT EXISTS idx_submissions_status_shown ON submissions(status, COALESCE(reviewed_at, submitted_at))",
            "CREATE INDEX IF NOT EXISTS idx_students_is_test ON students(is_test)",
            "CREATE INDEX IF NOT EXISTS idx_otp_email_used ON otp_tokens(email, used)",
            # Activation v14: additive tables only
            """CREATE TABLE IF NOT EXISTS student_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    batch_id INTEGER,
    email TEXT,
    event_type TEXT NOT NULL,
    occurred_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    source TEXT DEFAULT 'live',
    meta TEXT,
    dedupe_key TEXT NOT NULL UNIQUE
)""",
            """CREATE INDEX IF NOT EXISTS idx_student_events_student ON student_events(student_id, event_type)""",
            """CREATE INDEX IF NOT EXISTS idx_student_events_type_time ON student_events(event_type, occurred_at)""",
            """CREATE TABLE IF NOT EXISTS engagement_settings (
    key TEXT PRIMARY KEY,
    value TEXT,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)""",
            """CREATE TABLE IF NOT EXISTS engagement_reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    batch_id INTEGER,
    trigger_key TEXT NOT NULL,
    step INTEGER DEFAULT 1,
    segment TEXT,
    status TEXT NOT NULL DEFAULT 'planned',
    reason TEXT,
    token TEXT UNIQUE,
    email_log_id INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    sent_at TIMESTAMP,
    clicked_at TIMESTAMP,
    dedupe_key TEXT NOT NULL UNIQUE
)""",
            """CREATE INDEX IF NOT EXISTS idx_eng_rem_student ON engagement_reminders(student_id, batch_id)""",
            """CREATE INDEX IF NOT EXISTS idx_eng_rem_status ON engagement_reminders(status, created_at)""",
            """CREATE INDEX IF NOT EXISTS idx_eng_rem_trigger ON engagement_reminders(trigger_key, created_at)""",
            """CREATE TABLE IF NOT EXISTS notification_preferences (
    email TEXT PRIMARY KEY,
    reminders_opt_out INTEGER DEFAULT 0,
    unsubscribed_at TIMESTAMP,
    source TEXT,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)""",
            """CREATE TABLE IF NOT EXISTS support_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    batch_id INTEGER,
    category TEXT,
    message TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    admin_note TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMP
)""",
            """CREATE INDEX IF NOT EXISTS idx_support_status ON support_requests(status, created_at)""",
            # v15: Turso bills every row a query scans. Without these, the admin email directory
            # (5 per-student subqueries) and the per-student reminder/suppression lookups
            # (lower(recipient_email) = ?) full-scan email_logs, and the dashboard's activation
            # state full-scans otp_tokens. The plain email indexes can't serve lower(...) lookups.
            "CREATE INDEX IF NOT EXISTS idx_email_logs_student ON email_logs(student_id, sent_at)",
            "CREATE INDEX IF NOT EXISTS idx_email_logs_recipient_lower ON email_logs(lower(recipient_email), status)",
            "CREATE INDEX IF NOT EXISTS idx_otp_email_lower ON otp_tokens(lower(email), used)",
            # v16: student change requests (services/change_request_service.py). The table itself
            # is in schema.sql; these columns are added to enrollments on existing databases.
            "ALTER TABLE enrollments ADD COLUMN reminders_paused_until TIMESTAMP",
            # v17: failed emails are resent automatically, at most twice (email_service.retry_failed_emails).
            "ALTER TABLE email_logs ADD COLUMN auto_resends INTEGER DEFAULT 0",
            # v18: the admin email log lists newest first within a status or a type. With only
            # (status, next_attempt_at) / (email_type), SQLite read every row of that status or
            # type and sorted it (all ~14,500 'sent' rows, all ~4,300 login codes) to show 20.
            "CREATE INDEX IF NOT EXISTS idx_email_logs_status_sent ON email_logs(status, sent_at)",
            "CREATE INDEX IF NOT EXISTS idx_email_logs_type_sent ON email_logs(email_type, sent_at)",
        ]
        # Schedule failures from before v17 for their resends too (idempotent; see the function).
        from services.email_service import auto_resend_backfill_sql
        migrations.append(auto_resend_backfill_sql())
        return migrations

    async def disconnect(self):
        """Close the shared HTTP client (native/sqlite connections are per-query)."""
        with self._http_lock:
            if self._http is not None:
                self._http.close()
                self._http = None

    @staticmethod
    def _coerce_hrana_value(v):
        """
        Turso's HTTP (Hrana) API wraps every column value as {"type": ..., "value": ...},
        and — matching how request args are encoded above — sends integer values as a
        STRING (e.g. {"type": "integer", "value": "5"}), not a JSON number. Any code doing
        arithmetic on a fetch_one/fetch_all result (COUNT(*), SUM(...), etc.) needs the
        real type back, or it silently gets a str and blows up on first use (e.g. `-x`).
        """
        if not isinstance(v, dict):
            return v
        vtype, value = v.get("type"), v.get("value")
        if value is None:
            return None
        if vtype == "integer":
            try:
                return int(value)
            except (TypeError, ValueError):
                return value
        if vtype == "float":
            try:
                return float(value)
            except (TypeError, ValueError):
                return value
        return value

    def _http_client(self):
        import httpx
        with self._http_lock:
            if self._http is None:
                self._http = httpx.Client(timeout=15.0)
            return self._http

    @staticmethod
    def _format_arg(p) -> dict:
        if isinstance(p, bool):
            return {"type": "integer", "value": str(int(p))}
        if isinstance(p, int):
            return {"type": "integer", "value": str(p)}
        if isinstance(p, float):
            return {"type": "float", "value": p}
        if p is None:
            return {"type": "null"}
        return {"type": "text", "value": str(p)}

    def _run_turso_batch(self, queries: list[tuple[str, tuple]], affected: list | None = None):
        """Run N statements in ONE Turso HTTP pipeline call. Returns [(rows, last_insert_id), ...].
        If `affected` is a list, each statement's changed-row count is appended to it."""
        http_url = self._url.replace("libsql://", "https://")
        if not http_url.startswith("http"):
            http_url = "https://" + http_url
        if not http_url.endswith("/v2/pipeline"):
            http_url = http_url.rstrip("/") + "/v2/pipeline"

        requests = [
            {"type": "execute",
             "stmt": {"sql": q, "args": [self._format_arg(p) for p in params]}}
            for q, params in queries
        ]
        requests.append({"type": "close"})
        headers = {"Authorization": f"Bearer {self._auth_token}", "Content-Type": "application/json"}
        res = self._http_client().post(http_url, headers=headers, json={"requests": requests})
        res.raise_for_status()
        results = res.json().get("results", [])

        out = []
        for i in range(len(queries)):
            if i >= len(results):
                out.append(([], None))
                continue
            r = results[i]
            if r.get("type") == "error" or "response" not in r:
                msg = (r.get("error") or {}).get("message", "unknown error")
                raise RuntimeError(f"Turso query failed: {msg}")
            result = r["response"].get("result", {})
            try:
                read_stats.record_statement(queries[i][0], int(result.get("rows_read") or 0),
                                            int(result.get("rows_written") or 0))
            except Exception:  # accounting must never break a query
                pass
            cols = [c["name"] for c in result.get("cols", [])]
            rows = [
                dict(zip(cols, [self._coerce_hrana_value(v) for v in row]))
                for row in result.get("rows", [])
            ]
            if affected is not None:
                affected.append(int(result.get("affected_row_count") or 0))
            last_id = result.get("last_insert_rowid")
            if last_id is not None and str(last_id).isdigit():
                last_id = int(last_id)
            out.append((rows, last_id))
        return out

    def _run_turso_http(self, query: str, params: tuple = ()):
        """Query Turso Cloud DB via HTTP Pipeline API when libsql_experimental native driver is unavailable."""
        return self._run_turso_batch([(query, params)])[0]

    # ── Query helpers ──────────────────────────────────────────────
    # Every query runs in a worker thread (asyncio.to_thread) so the blocking
    # network/disk call never stalls the event loop — concurrent requests overlap.

    def _run_query(self, fn):
        """Helper to run a function with a fresh connection, retrying once on network errors."""
        try:
            conn = self._make_connection()
            try:
                return fn(conn)
            finally:
                conn.close()
        except Exception as e:
            err = str(e)
            if "stream not found" in err or "Hrana" in err or "stream" in err.lower():
                logger.warning(f"Turso stream error on fresh connection, retrying: {err}")
                conn = self._make_connection()
                try:
                    return fn(conn)
                finally:
                    conn.close()
            raise

    async def execute(self, query: str, params: tuple = ()):
        """Execute a single write query."""
        if self._uses_http():
            await asyncio.to_thread(self._run_turso_http, query, params)
            return
        def _run(conn):
            conn.execute(query, params)
            conn.commit()
        return await asyncio.to_thread(self._run_query, _run)

    async def execute_count(self, query: str, params: tuple = ()) -> int:
        """Execute a single write and return how many rows it changed. For "only if still in
        state X" updates: when two requests race, exactly one of them sees 1."""
        if self._uses_http():
            counts: list[int] = []
            await asyncio.to_thread(self._run_turso_batch, [(query, params)], counts)
            return counts[0] if counts else 0
        def _run(conn):
            cursor = conn.execute(query, params)
            conn.commit()
            return max(0, cursor.rowcount or 0)
        return await asyncio.to_thread(self._run_query, _run)

    async def fetch_one(self, query: str, params: tuple = ()) -> dict | None:
        """Fetch a single row as a dict."""
        if self._uses_http():
            rows, _ = await asyncio.to_thread(self._run_turso_http, query, params)
            return rows[0] if rows else None
        def _run(conn):
            cursor = conn.execute(query, params)
            row = cursor.fetchone()
            if row is None:
                return None
            columns = [description[0] for description in cursor.description]
            return dict(zip(columns, row))
        return await asyncio.to_thread(self._run_query, _run)

    async def fetch_all(self, query: str, params: tuple = ()) -> list[dict]:
        """Fetch all rows as a list of dicts."""
        if self._uses_http():
            rows, _ = await asyncio.to_thread(self._run_turso_http, query, params)
            return rows
        def _run(conn):
            cursor = conn.execute(query, params)
            rows = cursor.fetchall()
            columns = [description[0] for description in cursor.description]
            return [dict(zip(columns, row)) for row in rows]
        return await asyncio.to_thread(self._run_query, _run)

    async def fetch_batch(self, queries: list[tuple[str, tuple]]) -> list[list[dict]]:
        """Run several read queries and return one row-list per query, in order.
        Over Turso HTTP this is a single round trip instead of N."""
        if not queries:
            return []
        if self._uses_http():
            results = await asyncio.to_thread(self._run_turso_batch, queries)
            return [rows for rows, _ in results]
        def _run(conn):
            out = []
            for q, params in queries:
                cursor = conn.execute(q, params)
                rows = cursor.fetchall()
                columns = [d[0] for d in cursor.description]
                out.append([dict(zip(columns, row)) for row in rows])
            return out
        return await asyncio.to_thread(self._run_query, _run)

    async def insert(self, query: str, params: tuple = ()) -> int:
        """Insert a row and return the last inserted ID."""
        if self._uses_http():
            _, last_id = await asyncio.to_thread(self._run_turso_http, query, params)
            return last_id or 0
        def _run(conn):
            cursor = conn.execute(query, params)
            conn.commit()
            return cursor.lastrowid
        return await asyncio.to_thread(self._run_query, _run)


# Global database instance — reads TURSO_DB_URL and TURSO_AUTH_TOKEN from env
db = Database(
    url=settings.turso_db_url,
    auth_token=settings.turso_auth_token,
)
