# Security checks (before)

Run at 2026-12-29 19:21:26 UTC against the local demo stack (http://localhost:8080).

| ID | Check | Result | Evidence |
|---|---|---|---|
| F-01 | Cross-user job access (IDOR) on GET /api/jobs/{id} | FAIL | bob -> alice's job: HTTP 200 and response contains alice's prompt |
| F-02 | Non-admin can call GET /api/admin/users | FAIL | alice (role=user): HTTP 200, 54 user records returned |
| F-02b | Admin can still call admin endpoint | PASS | admin: HTTP 200 |
| F-03 | Frontend bundle exposes secrets, internal endpoints or business rules | FAIL | {"internal hostname": ["http://api:8000"], "debug/secret key": ["dbg-7f3a9c21", "debugKey"], "proprietary prompt / business rule": ["Hidden scoring rule", "promptTemplate"]} |
| F-04 | DB: RLS on tenant tables and API uses a non-superuser role | FAIL | RLS: credit_ledger=false, jobs=false, users=false; API connects as: postgres super=true bypassrls=true |
| F-05 | High-rate automated access is throttled | FAIL | 300 requests in 1.5s -> status counts {200: 300} |
| F-06 | Repeated bad tokens are throttled | FAIL | 60 bad tokens -> {401: 60} |
| F-07 | Security headers on frontend | FAIL | missing: content-security-policy, x-frame-options, x-content-type-options, referrer-policy |
| F-08 | Server version not disclosed | FAIL | Server: nginx/1.27.5 |
