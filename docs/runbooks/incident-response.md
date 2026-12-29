# Runbook: incident response

Use for any SEV-1/SEV-2 alert, security alert or customer report of something broken.
Roles for a small team: **Incident lead** (decides), **Ops** (hands on keyboard), **Comms** (customers and
internal updates). One person can hold two roles, never all three for a SEV-1.

## 1. Triage (first 10 minutes)
1. Acknowledge the alert in the channel: "I'm on it, <alert>, <time>".
2. Check the dashboard "AI Studio - Production Overview": synthetic journey, 5xx ratio, queue, workers.
3. Classify: SEV-1 = generation unavailable or money/credits wrong or data exposed; SEV-2 = degraded;
   SEV-3 = one user or cosmetic.
4. Was anything deployed in the last 2 hours? `cat .deploy-state/*`, `git log --since="2 hours ago"`.
   **If yes and the symptoms started after it, roll back first and investigate after.**

## 2. Contain
| Situation | Containment |
|---|---|
| Bad deploy | `./scripts/rollback.sh <component>` |
| Credits being charged for failures | Set `MAX_QUEUE_LENGTH=0` (API returns 503 for new jobs), then fix |
| Abuse / scraping | Tighten the edge limit or block the IP/token (`edge/nginx.conf`, Cloudflare WAF rule) |
| Leaked token | Rotate it: update `users.api_token_sha256` for that user, or re-run `gen-env.sh` for test users |
| Suspected data exposure | Disable the affected endpoint at the edge (`return 404;`), preserve evidence first |

## 3. Preserve evidence (security incidents)
Before restarting or deleting anything:
```bash
mkdir -p incident-$(date -u +%Y%m%dT%H%MZ) && cd $_
docker compose logs --no-color --timestamps > compose-logs.txt
docker compose exec -T postgres pg_dump -U postgres studio > db-dump.sql
docker compose exec -T postgres psql -U postgres -d studio -c "SELECT * FROM audit_log ORDER BY id" > audit_log.txt
curl -s 'http://127.0.0.1:9090/api/v1/alerts' > alerts.json
sha256sum * > SHA256SUMS
```
Store the folder somewhere write-once. Record who did what and when in the incident doc.

## 4. Remediate
Fix the cause in a branch, deploy with `./scripts/deploy.sh` (smoke test + auto-rollback), and add a test or
check that would have caught it (for example a line in `scripts/security/run_checks.py`).

## 5. Recover
- Confirm the synthetic journey is green and the alert resolved (the receiver logs `"status": "resolved"`).
- Refund affected users: `docker compose exec reconciler python -m studio.reconcile --once`, then verify with
  the query in `docs/postmortem.md`.
- Scale workers back down if you scaled up.

## 6. Communicate
- Internal update every 30 minutes for SEV-1: what we know, what we're doing, next update time.
- Customers: acknowledge within 1 hour of detection, plain language, what is affected, whether money is safe.
- After resolution: tell affected users what happened and what they got back (credits).
- Write a blameless postmortem within 5 working days (template: `docs/postmortem.md`).

## Alert-specific steps

### SyntheticUserJourneyFailing
The probe could not get from the frontend to a ready API. Check the step label:
- `frontend` / `config`: edge or frontend down. `docker compose ps`, `docker compose logs edge frontend`.
- `api`: open `http://localhost:8080/config.js`. If `apiBase` is not `/api`, roll back the frontend.
  Otherwise check `curl -s localhost:8080/api/health/ready` (database, queue, workers).

### NoWorkersAlive / QueueBacklogHigh
`docker compose ps worker`, `docker compose logs worker --tail 100`. Scale: `WORKER_REPLICAS=N docker compose up -d worker`.

### JobFailureRateHigh
Group failures by error in worker logs (`"msg": "generation failed permanently"`). Credits for failed jobs
are released automatically; confirm with the reconciler log.

### AuthFailureSpike / AbnormalRequestVolume / ForbiddenAdminAccess
Treat as a possible attack. Find the source in edge logs (`"status":401`, `429`, `403`) and the `audit_log`
table, block at the edge if hostile, rotate any token that may be exposed, and preserve evidence (step 3).
