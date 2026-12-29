# Incident drill: reproducing the Friday incident (Dec 29, 2026, UTC)

Goal: check that the new monitoring detects the page-1 incident within five minutes, and that the
deploy pipeline now prevents it.

## Drill 1: the bad deploy reaches production (old pipeline, guard bypassed on purpose)
| Time (UTC) | Event |
|---|---|
| 19:43:23 | Frontend redeployed with `API_BASE=http://localhost:8000/api` and `ALLOW_UNSAFE_API_BASE=1` (simulates the old manual deploy with no checks) |
| 19:44:34 | Synthetic probe failing at step `api`; alert `SyntheticUserJourneyFailing` goes **pending** |
| 19:46:37 | Alert **firing**: **3 min 14 s** after the deploy (target: under 5 min). Alertmanager delivered it to the webhook at 19:46:44 |
| 19:52:03 | `./scripts/rollback.sh frontend` restores the last good release; smoke test passes |
| 19:52:43 | Alert resolved in Prometheus; "resolved" notification delivered at 19:52:44 |

Screenshots: `incident-drill/drill-grafana-dashboard.png` (synthetic journey red, 1 firing alert, journey by
step dropping to 0 at the `api` step), `incident-drill/drill-prometheus-alerts.png` (alert FIRING with labels),
`incident-drill/drill-alertmanager.png`. Raw alert notifications: `incident-drill/alert-receiver-log.txt`.

Compared with the real incident: detection went from 2 h 35 min (customer complaint) to 3 min 14 s, and
mitigation from 40 min of manual work to one command.

## Drill 2: the same mistake with the new pipeline
`incident-drill/deploy-guard.txt`:
- `API_BASE=http://localhost:8000/api ./scripts/deploy.sh frontend` is **blocked by the pre-flight guard**
  (exit 1). The frontend container itself also refuses to start with that value (`infra-checks.md`).
- A different bad value that passes the guard (`/wrong-path`) **fails the post-deploy smoke test and is rolled
  back automatically**, including its runtime config; `config.js` is back to `/api`.

Two bugs in my own deploy script were found by this drill and fixed: the script let `.env` override a value
passed on the command line, and the first rollback version restored the old image but kept the bad runtime
config. Both are fixed in `scripts/deploy.sh` and `scripts/rollback.sh`.
