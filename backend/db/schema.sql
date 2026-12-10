-- SkillMe Database Schema
-- SQLite with strict typing

-- Students who have applied / are enrolled
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    email TEXT NOT NULL,                  -- one row per (email, domain): a student can apply to several tracks
    phone TEXT,
    country TEXT,                         -- ISO 3166-1 alpha-2, e.g. 'IN'
    country_source TEXT,                  -- selected (picked on the apply form) | phone | college (backfilled guess)
    github_username TEXT,
    linkedin_url TEXT,
    college TEXT,
    year_of_study TEXT,
    domain TEXT,                          -- e.g. 'web-dev', 'python', 'ml'
    motivation TEXT,
    referral_source TEXT,
    referred_by TEXT,
    quiz_score INTEGER,                   -- screening quiz result sent with the application
    quiz_total INTEGER,
    is_test INTEGER DEFAULT 0,            -- 1 = internal/test account, excluded from analytics by default
    utm_source TEXT, utm_medium TEXT, utm_campaign TEXT, utm_content TEXT,
    referral_code TEXT,                   -- raw referral code the applicant arrived with
    landing_page TEXT, referrer TEXT,
    first_touch_source TEXT, first_touch_at TIMESTAMP,
    last_touch_source TEXT, last_touch_campaign TEXT, last_touch_at TIMESTAMP,
    attribution_captured INTEGER DEFAULT 0,  -- 0 = applied before tracking existed (unknown), 1 = tracked
    status TEXT NOT NULL DEFAULT 'applied',  -- applied | shortlisted | enrolled | completed | dropped
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Batches — INTERNAL ONLY. There is no batch/cohort concept in the product any more:
-- every enrollment gets its own private row here (max_students = 1) and `batch_id`
-- elsewhere is just an opaque enrollment reference. Certificate IDs are a hash of
-- (student_id, batch_id), so never renumber, merge or reuse these rows.
CREATE TABLE IF NOT EXISTS batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain TEXT NOT NULL,              -- web-dev, python, react, etc.
    batch_number INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'provisioning',  -- provisioning | active | completed | archived
    max_students INTEGER DEFAULT 30,
    start_date TEXT,                   -- joining date printed on the offer letter (certificate runs to +1 month)
    end_date TEXT,
    original_start_date TEXT,          -- start_date before the student first moved it earlier (NULL = never moved)
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(domain, batch_number)
);

-- Enrollment — one per student internship (re-enrolling after a drop reactivates the same row)
CREATE TABLE IF NOT EXISTS enrollments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    batch_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'enrolled',  -- enrolled | active | completed | dropped
    joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP,
    payment_unlocked_at TIMESTAMP,        -- set when an admin fulfills an urgent request below 50% completion
    reminders_paused_until TIMESTAMP,     -- no task/engagement reminders before this (approved later start)
    FOREIGN KEY (student_id) REFERENCES students(id),
    FOREIGN KEY (batch_id) REFERENCES batches(id),
    UNIQUE(student_id, batch_id)
);

-- Submissions — a student's LinkedIn post submitted for a given week's task, pending admin review
CREATE TABLE IF NOT EXISTS submissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    batch_id INTEGER NOT NULL,
    week INTEGER NOT NULL,              -- 1, 2, 3, or 4
    linkedin_url TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',  -- pending | approved | rejected
    admin_note TEXT,
    feedback TEXT,                      -- auto-generated per-task feedback sent on submission
    attempts INTEGER DEFAULT 1,         -- 1 + number of resubmissions after a rejection
    submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    reviewed_at TIMESTAMP,
    FOREIGN KEY (student_id) REFERENCES students(id),
    FOREIGN KEY (batch_id) REFERENCES batches(id),
    UNIQUE(student_id, batch_id, week)
);

-- Progress — weekly aggregated progress per student per batch
CREATE TABLE IF NOT EXISTS progress (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    batch_id INTEGER NOT NULL,
    week INTEGER NOT NULL,              -- 1, 2, 3, or 4
    issues_completed INTEGER DEFAULT 0, -- tasks approved this week (0 or 1)
    score INTEGER DEFAULT 0,            -- Calculated score for this week
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (student_id) REFERENCES students(id),
    FOREIGN KEY (batch_id) REFERENCES batches(id),
    UNIQUE(student_id, batch_id, week)
);

-- Index for common queries
CREATE INDEX IF NOT EXISTS idx_students_email ON students(email);
CREATE UNIQUE INDEX IF NOT EXISTS ux_students_email_domain ON students(lower(email), domain);
CREATE INDEX IF NOT EXISTS idx_students_github ON students(github_username);
-- Admin student list: newest-first pages, optionally filtered by status
CREATE INDEX IF NOT EXISTS idx_students_created ON students(created_at);
CREATE INDEX IF NOT EXISTS idx_students_status_created ON students(status, created_at);
CREATE INDEX IF NOT EXISTS idx_enrollments_student ON enrollments(student_id);
CREATE INDEX IF NOT EXISTS idx_enrollments_batch ON enrollments(batch_id);
CREATE INDEX IF NOT EXISTS idx_submissions_student ON submissions(student_id);
CREATE INDEX IF NOT EXISTS idx_submissions_batch ON submissions(batch_id);
CREATE INDEX IF NOT EXISTS idx_submissions_status ON submissions(status);

-- Certificates — issued on internship completion
CREATE TABLE IF NOT EXISTS certificates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    batch_id INTEGER NOT NULL,
    cert_id TEXT NOT NULL UNIQUE,           -- e.g. SM-A1B2-C3D4-E5F6
    issued_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    issued_via TEXT,                        -- payment | admin | download, NULL = legacy (path unknown)
    payment_id INTEGER,                     -- payments.id that triggered issuance, if any
    FOREIGN KEY (student_id) REFERENCES students(id),
    FOREIGN KEY (batch_id) REFERENCES batches(id),
    UNIQUE(student_id, batch_id)
);
CREATE INDEX IF NOT EXISTS idx_certs_student ON certificates(student_id);

-- Payments — Razorpay orders for certificate downloads
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    batch_id INTEGER NOT NULL,
    razorpay_order_id TEXT UNIQUE,         -- rzp order id from Razorpay
    razorpay_payment_id TEXT,              -- filled on successful payment
    amount INTEGER NOT NULL,               -- in the currency's minor unit: paise (12900 = ₹129) or cents (400 = US$4)
    currency TEXT DEFAULT 'INR',           -- INR | USD
    amount_inr INTEGER,                    -- INR-equivalent in paise, for revenue (NULL on legacy rows = amount)
    status TEXT DEFAULT 'pending',         -- created | pending | paid | failed (abandoned is derived, never stored)
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    is_test INTEGER DEFAULT 0,             -- 1 = test transaction, never counted as revenue
    initiated_at TIMESTAMP,                -- checkout opened (NULL on legacy rows: use created_at)
    completed_at TIMESTAMP,                -- when payment was confirmed (NULL on legacy rows: use updated_at)
    failure_code TEXT, failure_reason TEXT,
    discount_code TEXT,
    confirmed_via TEXT,                    -- verify | webhook
    last_touch_source TEXT, last_touch_campaign TEXT,
    FOREIGN KEY (student_id) REFERENCES students(id),
    FOREIGN KEY (batch_id) REFERENCES batches(id)
);
CREATE INDEX IF NOT EXISTS idx_payments_student ON payments(student_id);

-- Email Logs — every email attempted, sent or failed
CREATE TABLE IF NOT EXISTS email_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recipient_email TEXT NOT NULL,
    recipient_name  TEXT,
    email_type      TEXT NOT NULL,  -- application_confirmation | shortlisted | offer_letter | certificate_ready | test
    subject         TEXT NOT NULL,
    student_id      INTEGER,        -- NULL for non-student emails (e.g. test)
    batch_id        INTEGER,        -- NULL when not batch-related
    status          TEXT NOT NULL DEFAULT 'sent',  -- queued | pending (sending) | sent | failed
    error_message   TEXT,           -- populated on failure
    sent_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    body            TEXT,           -- rendered HTML, kept so the email can be resent
    smtp_account    TEXT,           -- Brevo login that sent it
    attempts        INTEGER DEFAULT 0,  -- outbox: send attempts so far
    next_attempt_at TIMESTAMP,      -- outbox retry / automatic resend: not before this (UTC), NULL = no more tries
    claim_token     TEXT,           -- outbox: which sender owns this row while it is 'pending'
    claimed_at      TIMESTAMP,      -- outbox: when that sender took it
    auto_resends    INTEGER DEFAULT 0,  -- automatic resends used after a failure (max 2)
    message_tag     TEXT,           -- unique tag sent to Brevo, used to match webhook events back to this row
    delivered_at    TIMESTAMP,
    opened_at       TIMESTAMP,
    opened_count    INTEGER DEFAULT 0,
    clicked_at      TIMESTAMP,
    clicked_count   INTEGER DEFAULT 0,
    bounced_at      TIMESTAMP,
    bounce_type     TEXT,           -- soft | hard | blocked
    spam_reported_at TIMESTAMP,
    unsubscribed_at TIMESTAMP,
    last_event      TEXT,           -- most recent Brevo webhook event name
    last_event_at   TIMESTAMP,
    FOREIGN KEY (student_id) REFERENCES students(id),
    FOREIGN KEY (batch_id)   REFERENCES batches(id)
);
CREATE INDEX IF NOT EXISTS idx_email_logs_recipient ON email_logs(recipient_email);
CREATE INDEX IF NOT EXISTS idx_email_logs_type      ON email_logs(email_type);
CREATE INDEX IF NOT EXISTS idx_email_logs_sent_at   ON email_logs(sent_at);
-- idx_email_logs_tag is created via the migrations list in db/database.py instead of here —
-- this file's statements run unguarded before migrations, so referencing message_tag here would
-- crash startup on any database that pre-dates this column (ALTER TABLE migrations run after).

-- OTP Tokens — for student magic OTP login
CREATE TABLE IF NOT EXISTS otp_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email       TEXT NOT NULL,
    otp_hash    TEXT NOT NULL,          -- HMAC-SHA256 of email + 6-digit OTP, keyed with the server secret
    expires_at  TIMESTAMP NOT NULL,
    used        INTEGER DEFAULT 0,      -- 0 = unused, 1 = consumed (login), 2 = superseded by a newer code
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    verified_at TIMESTAMP,                  -- when the code was entered correctly (NULL on legacy rows)
    attempts    INTEGER DEFAULT 0       -- verify attempts (code locked at settings.otp_max_attempts)
);
CREATE INDEX IF NOT EXISTS idx_otp_email ON otp_tokens(email);

-- Referral Codes — one per student
CREATE TABLE IF NOT EXISTS referral_codes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id  INTEGER NOT NULL UNIQUE,
    code        TEXT NOT NULL UNIQUE,   -- e.g. SKM-A1B2C3
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (student_id) REFERENCES students(id)
);
CREATE INDEX IF NOT EXISTS idx_referral_codes_code ON referral_codes(code);

-- Referral Conversions — tracks referral → application → enrollment pipeline
CREATE TABLE IF NOT EXISTS referral_conversions (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    referrer_student_id INTEGER NOT NULL,
    referred_student_id INTEGER,        -- NULL until they apply
    referred_email      TEXT NOT NULL,
    status              TEXT DEFAULT 'clicked',  -- clicked | applied | enrolled
    discount_applied    INTEGER DEFAULT 0,  -- paise discount given to referrer
    created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (referrer_student_id) REFERENCES students(id),
    FOREIGN KEY (referred_student_id) REFERENCES students(id)
);
CREATE INDEX IF NOT EXISTS idx_referral_conv_referrer ON referral_conversions(referrer_student_id);

-- Urgent Requests — student-initiated 24h expedited certificate/LOR/portfolio processing
CREATE TABLE IF NOT EXISTS urgent_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    batch_id INTEGER NOT NULL,
    request_type TEXT NOT NULL DEFAULT 'all',   -- certificate | lor | portfolio | all
    note TEXT,
    status TEXT NOT NULL DEFAULT 'pending',     -- pending | fulfilled | rejected
    admin_note TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMP,
    FOREIGN KEY (student_id) REFERENCES students(id),
    FOREIGN KEY (batch_id) REFERENCES batches(id)
);
CREATE INDEX IF NOT EXISTS idx_urgent_requests_student ON urgent_requests(student_id);
CREATE INDEX IF NOT EXISTS idx_urgent_requests_status ON urgent_requests(status);

-- Payment provider events — one row per Razorpay webhook event id, so replays are no-ops
CREATE TABLE IF NOT EXISTS payment_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider_event_id TEXT NOT NULL UNIQUE,
    event_type TEXT NOT NULL,
    razorpay_order_id TEXT,
    razorpay_payment_id TEXT,
    payload TEXT,
    received_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);


-- Activation and retention layer (additive, never altered by existing workflows)
CREATE TABLE IF NOT EXISTS student_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    batch_id INTEGER,
    email TEXT,
    event_type TEXT NOT NULL,
    occurred_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    source TEXT DEFAULT 'live',
    meta TEXT,
    dedupe_key TEXT NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS idx_student_events_student ON student_events(student_id, event_type);
CREATE INDEX IF NOT EXISTS idx_student_events_type_time ON student_events(event_type, occurred_at);

CREATE TABLE IF NOT EXISTS engagement_settings (
    key TEXT PRIMARY KEY,
    value TEXT,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS engagement_reminders (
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
);
CREATE INDEX IF NOT EXISTS idx_eng_rem_student ON engagement_reminders(student_id, batch_id);
CREATE INDEX IF NOT EXISTS idx_eng_rem_status ON engagement_reminders(status, created_at);
CREATE INDEX IF NOT EXISTS idx_eng_rem_trigger ON engagement_reminders(trigger_key, created_at);

CREATE TABLE IF NOT EXISTS notification_preferences (
    email TEXT PRIMARY KEY,
    reminders_opt_out INTEGER DEFAULT 0,
    unsubscribed_at TIMESTAMP,
    source TEXT,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS support_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    batch_id INTEGER,
    category TEXT,
    message TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    admin_note TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_support_status ON support_requests(status, created_at);

-- Name corrections a student made to the name printed on their documents.
-- The limit (2 per person) is per email, so it holds across every track they applied to.
-- The unique (email, change_number) pair stops two simultaneous requests both
-- taking the "last" change.
CREATE TABLE IF NOT EXISTS name_changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL,                 -- lowercased
    student_id INTEGER NOT NULL,         -- application the change was made from
    change_number INTEGER NOT NULL,      -- 1, 2, ...
    old_first_name TEXT NOT NULL,
    old_last_name TEXT NOT NULL,
    new_first_name TEXT NOT NULL,
    new_last_name TEXT NOT NULL,
    changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_name_changes_email_number ON name_changes(email, change_number);
CREATE INDEX IF NOT EXISTS idx_name_changes_changed_at ON name_changes(changed_at);

-- Top-performer stipend entries. A student confirms their seat by submitting the ID of a
-- certificate issued to them. One seat per person (email), across every track they applied to,
-- and a certificate can claim only one seat.
CREATE TABLE IF NOT EXISTS stipend_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,          -- lowercased
    student_id INTEGER NOT NULL,         -- application the certificate belongs to
    batch_id INTEGER NOT NULL,
    cert_id TEXT NOT NULL UNIQUE,
    entered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_stipend_entries_entered_at ON stipend_entries(entered_at);

-- Change requests an intern files from the dashboard (later start, withdraw, switch
-- Cloud / AWS -> DevOps). An admin approves or rejects, and approving applies the change itself
-- (services/change_request_service.py). One request per type per internship, whatever the outcome.
CREATE TABLE IF NOT EXISTS change_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL,
    batch_id INTEGER NOT NULL,
    request_type TEXT NOT NULL,          -- start_date | withdraw | switch_track
    payload TEXT,                        -- JSON: {"new_start_date": "YYYY-MM-DD"} | {"to_track": "devops"}
    reason TEXT,                         -- the intern's own words
    status TEXT NOT NULL DEFAULT 'pending',  -- pending | processing (being applied) | approved | rejected
    admin_note TEXT,                     -- shown to the intern
    outcome TEXT,                        -- what approving changed, shown to the intern
    resolve_token TEXT,                  -- which admin call owns the request while it is 'processing'
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMP,
    FOREIGN KEY (student_id) REFERENCES students(id),
    FOREIGN KEY (batch_id) REFERENCES batches(id),
    UNIQUE(batch_id, request_type)
);
CREATE INDEX IF NOT EXISTS idx_change_requests_status ON change_requests(status, created_at);
CREATE INDEX IF NOT EXISTS idx_change_requests_student ON change_requests(student_id)
