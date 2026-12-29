-- Schema for the fictional "AI content studio" demo.
-- All users and data created against this schema are synthetic test data.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS users (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email            text UNIQUE NOT NULL,
    api_token_sha256 text UNIQUE NOT NULL,
    role             text NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin', 'probe')),
    credits_balance  integer NOT NULL DEFAULT 0 CHECK (credits_balance >= 0),
    created_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS jobs (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          uuid NOT NULL REFERENCES users(id),
    idempotency_key  text NOT NULL,
    prompt           text NOT NULL,
    status           text NOT NULL DEFAULT 'queued'
                     CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
    cost             integer NOT NULL,
    attempts         integer NOT NULL DEFAULT 0,
    result_url       text,
    error            text,
    request_id       text,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    heartbeat_at     timestamptz,
    UNIQUE (user_id, idempotency_key)
);
CREATE INDEX IF NOT EXISTS jobs_status_idx ON jobs (status, updated_at);

-- Append-only credit ledger. Each job can be reserved, captured and released at most once:
-- the UNIQUE (job_id, kind) constraint is what makes retries safe against double charging.
CREATE TABLE IF NOT EXISTS credit_ledger (
    id          bigserial PRIMARY KEY,
    user_id     uuid NOT NULL REFERENCES users(id),
    job_id      uuid NOT NULL REFERENCES jobs(id),
    kind        text NOT NULL CHECK (kind IN ('reserve', 'capture', 'release')),
    amount      integer NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (job_id, kind)
);

CREATE TABLE IF NOT EXISTS audit_log (
    id          bigserial PRIMARY KEY,
    actor_id    uuid,
    action      text NOT NULL,
    target      text,
    request_id  text,
    created_at  timestamptz NOT NULL DEFAULT now()
);
