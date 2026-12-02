-- STEP 2: the tables. Safe to run again.
-- Account names and password hashes are stored; e-mail addresses are kept only as a keyed fingerprint (HMAC).
-- No IC number, birth date, address, phone number or chat messages are stored. A chat is known by a random
-- reference until the customer verifies an order.

-- one-time codes that prove the person can read the e-mail address on the order
CREATE TABLE IF NOT EXISTS challenges (
    id              text PRIMARY KEY,
    email_hash      text NOT NULL,
    order_id        text,                                -- empty when the details did not match an order
    code_hash       text NOT NULL,
    tries           int NOT NULL DEFAULT 0,
    used            boolean NOT NULL DEFAULT false,
    created_at      timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL
);

CREATE INDEX IF NOT EXISTS challenges_by_email ON challenges (email_hash, created_at);

-- the exact wording a person saw, saved once per version
CREATE TABLE IF NOT EXISTS notices (
    version         text PRIMARY KEY,
    body            text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);

-- proof that the notice was shown at the first chat and a choice was made
CREATE TABLE IF NOT EXISTS acknowledgements (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_ref     text NOT NULL,                       -- random, one per chat
    email_hash      text,                                -- filled in after the order is verified
    order_id        text,
    notice_version  text NOT NULL REFERENCES notices(version),
    language        text NOT NULL CHECK (language IN ('en', 'ms')),
    recorded_at     timestamptz NOT NULL DEFAULT now()
);

-- consent records (Regulations 2013, reg 3: recorded, maintained, and the business must be able to prove it)
CREATE TABLE IF NOT EXISTS consents (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_ref     text NOT NULL,
    email_hash      text,
    order_id        text,
    purpose         text NOT NULL CHECK (purpose = 'ai_chat'),
    notice_version  text NOT NULL REFERENCES notices(version),
    language        text NOT NULL CHECK (language IN ('en', 'ms')),
    given_at        timestamptz NOT NULL DEFAULT now(),
    withdrawn_at    timestamptz
);

CREATE INDEX IF NOT EXISTS consents_by_session ON consents (session_ref, id);
CREATE INDEX IF NOT EXISTS consents_by_email ON consents (email_hash);

-- who did what, and when: for security checks and for investigating a data breach
-- [SLAID-5] wrong passwords are counted here too (event 'login_failed' / 'login_locked')
CREATE TABLE IF NOT EXISTS access_log (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email_hash      text NOT NULL,
    order_id        text,
    event           text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS log_by_email ON access_log (email_hash, created_at);

-- [SLAID-7] password_hash is a scrypt hash: the password itself is never stored
CREATE TABLE IF NOT EXISTS accounts (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email_hash      text NOT NULL UNIQUE,
    customer_name   text NOT NULL,
    password_hash   text NOT NULL,
    role            text NOT NULL DEFAULT 'customer' CHECK (role IN ('customer', 'emp')),
    failed_logins   int NOT NULL DEFAULT 0,
    locked_until    timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now(),
    last_login_at   timestamptz
);

ALTER TABLE accounts ADD COLUMN IF NOT EXISTS customer_name text;
ALTER TABLE accounts ADD COLUMN IF NOT EXISTS role text NOT NULL DEFAULT 'customer'
    CHECK (role IN ('customer', 'emp'));

-- the e-mail address was confirmed with a code (staff accounts are made by an administrator).
-- Accounts that already exist are marked once, when the column is first added; a later run changes nothing.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name = 'accounts' AND column_name = 'email_verified_at') THEN
        ALTER TABLE accounts ADD COLUMN email_verified_at timestamptz;
        UPDATE accounts SET email_verified_at = created_at;
    END IF;
END $$;

-- [SLAID-1] codes that confirm the e-mail address when an account is created
CREATE TABLE IF NOT EXISTS signup_challenges (
    id              text PRIMARY KEY,
    email_hash      text NOT NULL,
    customer_name   text,
    code_hash       text NOT NULL,
    tries           int NOT NULL DEFAULT 0,
    used            boolean NOT NULL DEFAULT false,
    created_at      timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL
);

ALTER TABLE signup_challenges ADD COLUMN IF NOT EXISTS customer_name text;

CREATE INDEX IF NOT EXISTS signup_by_email ON signup_challenges (email_hash, created_at);

-- [BARU] [SLAID-3, 4, 6] forgot-password links: work 30 minutes, once; counted for the 24-hour limit
-- Only a fingerprint of the link is kept, so someone who reads this table cannot use a link.
CREATE TABLE IF NOT EXISTS password_resets (
    token_hash      text PRIMARY KEY,
    email_hash      text NOT NULL,
    used            boolean NOT NULL DEFAULT false,
    created_at      timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL
);

CREATE INDEX IF NOT EXISTS resets_by_email ON password_resets (email_hash, created_at);

-- [BARU] [SLAID-8] signed-in sessions. Log out ends the row, so the back button cannot bring the session back.
CREATE TABLE IF NOT EXISTS login_sessions (
    token_hash      text PRIMARY KEY,
    email_hash      text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    last_seen_at    timestamptz NOT NULL DEFAULT now(),
    ended_at        timestamptz
);

CREATE INDEX IF NOT EXISTS sessions_by_email ON login_sessions (email_hash);

-- staff dashboard counts and pending-approval queue; case contents stay in the in-memory graph
CREATE TABLE IF NOT EXISTS staff_work (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    thread_id       text NOT NULL UNIQUE,
    status          text NOT NULL CHECK (status IN ('processing', 'pending_approval', 'completed', 'failed')),
    decision        text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    completed_at    timestamptz
);

CREATE INDEX IF NOT EXISTS staff_work_by_status_created ON staff_work (status, created_at);
CREATE INDEX IF NOT EXISTS staff_work_by_completed ON staff_work (completed_at);

-- Customer support requests are kept as a durable in-app inbox; no raw e-mail address is copied here.
CREATE TABLE IF NOT EXISTS customer_tickets (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_email_hash text NOT NULL,
    order_id            text,
    subject             text NOT NULL,
    message             text NOT NULL,
    status              text NOT NULL DEFAULT 'pending_approval'
                        CHECK (status IN ('pending_approval', 'answered', 'escalated')),
    staff_reply         text,
    staff_note          text,
    reviewed_by_hash    text,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    reviewed_at         timestamptz
);

CREATE INDEX IF NOT EXISTS customer_tickets_by_status ON customer_tickets (status, created_at);
CREATE INDEX IF NOT EXISTS customer_tickets_by_customer ON customer_tickets (customer_email_hash, created_at);