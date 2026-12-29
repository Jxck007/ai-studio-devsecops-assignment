#!/bin/bash
# Least-privilege roles and Row Level Security. Runs once, on first database start.
set -euo pipefail
: "${APP_DB_PASSWORD:?}" "${WORKER_DB_PASSWORD:?}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v app_pw="$APP_DB_PASSWORD" -v worker_pw="$WORKER_DB_PASSWORD" <<'SQL'
-- API role: no superuser, no BYPASSRLS, only the DML it needs.
CREATE ROLE app_api LOGIN PASSWORD :'app_pw' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
-- Worker/reconciler role: processes jobs for every tenant, but cannot read tokens or change roles.
CREATE ROLE app_worker LOGIN PASSWORD :'worker_pw' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO app_api, app_worker;

GRANT SELECT, UPDATE (credits_balance) ON users TO app_api;
GRANT SELECT, INSERT ON jobs TO app_api;
GRANT SELECT, INSERT ON credit_ledger TO app_api;
GRANT INSERT ON audit_log TO app_api;

GRANT SELECT (id, credits_balance), UPDATE (credits_balance) ON users TO app_worker;
GRANT SELECT, UPDATE ON jobs TO app_worker;
GRANT SELECT, INSERT ON credit_ledger TO app_worker;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO app_api, app_worker;

ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE credit_ledger ENABLE ROW LEVEL SECURITY;

-- Tenant context is set per transaction by the API with set_config('app.user_id', ..., true).
CREATE FUNCTION app_user_id() RETURNS uuid LANGUAGE sql STABLE AS
  $$ SELECT NULLIF(current_setting('app.user_id', true), '')::uuid $$;
CREATE FUNCTION app_is_admin() RETURNS boolean LANGUAGE sql STABLE AS
  $$ SELECT coalesce(current_setting('app.role', true), '') = 'admin' $$;

CREATE POLICY users_self   ON users FOR SELECT TO app_api USING (id = app_user_id() OR app_is_admin());
CREATE POLICY users_credit ON users FOR UPDATE TO app_api USING (id = app_user_id()) WITH CHECK (id = app_user_id());
CREATE POLICY jobs_owner   ON jobs  FOR ALL    TO app_api USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
CREATE POLICY ledger_owner ON credit_ledger FOR ALL TO app_api USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());

CREATE POLICY users_worker  ON users FOR ALL TO app_worker USING (true) WITH CHECK (true);
CREATE POLICY jobs_worker   ON jobs  FOR ALL TO app_worker USING (true) WITH CHECK (true);
CREATE POLICY ledger_worker ON credit_ledger FOR ALL TO app_worker USING (true) WITH CHECK (true);

-- Token lookup without giving the API role read access to other users' rows or token hashes.
CREATE FUNCTION auth_lookup(token_sha256 text)
RETURNS TABLE (id uuid, email text, role text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS
  $$ SELECT u.id, u.email, u.role FROM users u WHERE u.api_token_sha256 = token_sha256 $$;
REVOKE ALL ON FUNCTION auth_lookup(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth_lookup(text) TO app_api;

-- Aggregate-only job statistics for /metrics (no tenant data leaves this function).
CREATE FUNCTION ops_job_stats()
RETURNS TABLE (status text, n bigint, oldest_active_age double precision)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS
$$
  SELECT s.status, coalesce(c.n, 0),
         (SELECT coalesce(EXTRACT(EPOCH FROM now() - min(created_at)), 0)::double precision
            FROM jobs WHERE jobs.status IN ('queued', 'running'))
  FROM (VALUES ('queued'), ('running'), ('succeeded'), ('failed')) AS s(status)
  LEFT JOIN (SELECT jobs.status, count(*) AS n FROM jobs GROUP BY jobs.status) c ON c.status = s.status
$$;
REVOKE ALL ON FUNCTION ops_job_stats() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION ops_job_stats() TO app_api;

SQL
