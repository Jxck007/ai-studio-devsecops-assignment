# Security checks (after)

Run at 2026-12-29 19:58:30 UTC against the local demo stack (http://localhost:8080).

| ID | Check | Result | Evidence |
|---|---|---|---|
| F-01 | Cross-user job access (IDOR) on GET /api/jobs/{id} | PASS | bob -> alice's job: HTTP 404 |
| F-02 | Non-admin can call GET /api/admin/users | PASS | alice (role=user): HTTP 403 |
| F-02b | Admin can still call admin endpoint | PASS | admin: HTTP 200 |
| F-03 | Frontend bundle exposes secrets, internal endpoints or business rules | PASS | no matches in /, /config.js, /app.js |
| F-04 | DB: RLS on tenant tables and API uses a non-superuser role | PASS | RLS: credit_ledger=true, jobs=true, users=true; API connects as: app_api super=false bypassrls=false |
| F-04b | DB-level isolation: API role with bob's context cannot see alice's job | PASS | rows visible: 0 |
| F-07 | Security headers on frontend | PASS | all present |
| F-08 | Server version not disclosed | PASS | Server: nginx |
| F-05 | High-rate automated access is throttled | PASS | 300 requests in 0.2s -> status counts {200: 5, 429: 295} |
| F-06 | Repeated bad tokens are throttled | PASS | 60 bad tokens -> {401: 20, 429: 40} |
