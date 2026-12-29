# Postmortem: "Generate Video" failed for 4 hours after a Friday frontend deploy

*Blameless postmortem for the fictional incident in the assignment brief. All people, users and numbers
except those given in the brief are fictional.*

| | |
|---|---|
| Date | Friday (fictional), 10:05 to 14:10 IST |
| Duration of user impact | 4 h 05 min (10:05 deploy to 14:10 rollback) |
| Time to detect | 2 h 35 min (first customer complaint at 12:40) |
| Time to diagnose | 50 min after detection (13:30) |
| Time to mitigate | 40 min after diagnosis (14:10) |
| Severity | SEV-1: core paid feature fully unavailable, customers charged for failed work |
| Status | Resolved; refunds and corrective actions tracked below |

## Summary

A new frontend version was deployed manually on Friday at 10:05. Its build had been made with the
development value of the API address, `http://localhost:8000/api`. In every customer's browser that address
points at the customer's own computer, so every **Generate Video** click failed. Sign-up and login kept
working because they use a different code path, which hid the problem from anyone only watching sign-ups.
Credits were deducted before the generation request was sent, so 312 failed generations still consumed paid
credits. Nothing alerted. The first signal was a customer message on WhatsApp at 12:40. A developer found the
wrong API address at 13:30 and restored the previous version manually at 14:10.

## Impact

- **312** video generations failed between 10:20 and 14:10 (from the brief).
- Credits for all 312 were deducted and had not been refunded when service was restored.
- Every user who tried to generate a video in that window was affected; sign-ups continued normally.
- Support load: at least one complaint by WhatsApp; likely more users silently churned.
- Trust impact: customers were charged for work they never received.

## Root cause

The frontend reads its API address at **build time**. The production build was made on a developer machine
with the local `.env` value `http://localhost:8000/api` and deployed manually. Three gaps let it reach users:

1. **No guard on configuration.** Nothing checked that a production build points at a production API.
2. **Charging before success.** The client-facing flow deducted credits when the user clicked Generate, not
   when a video was delivered. A failure anywhere after the click still cost the user money.
3. **No user-journey monitoring.** Monitoring (where it existed) looked at the API. The API was healthy,
   because broken browsers never reached it. Request volume to `/generate` dropping to zero did not alert.

Contributing factors: manual Friday-morning deploy with no smoke test, no canary, and no one-command rollback;
the frontend and API deploy independently with no contract test between them.

## Detection gap

| What should have fired | When it would have fired | What actually happened |
|---|---|---|
| Synthetic journey that loads the real frontend config and calls the API it points to | about 10:08 (2-3 min after deploy) | did not exist |
| "Users active but zero /generate requests" | about 10:25 | did not exist |
| Post-deploy smoke test that blocks the release | 10:05, before any user saw it | no smoke test |
| Credits deducted without a matching job outcome | about 10:30 | did not exist |

In this repository the first two now exist as Prometheus alerts (`SyntheticUserJourneyFailing`,
`GenerateRequestsStopped`). The synthetic alert was reproduced against this stack: it fired 3 min 14 s after
a deploy with the bad `API_BASE` (see `evidence/after/incident-drill.md`), inside the 5-minute target.

## Timeline (IST)

| Time | Event |
|---|---|
| 10:05 | New frontend version deployed manually. Build contains `apiBase = http://localhost:8000/api`. |
| 10:20 | First failed generation. Sign-ups continue; credits are deducted on each click. |
| 10:20 to 12:40 | No alert. API dashboards look normal because no traffic reaches the API. |
| 12:40 | First customer complaint arrives by WhatsApp. **Detection.** |
| 12:40 to 13:30 | Investigation. API and worker logs show nothing wrong, which slows diagnosis. |
| 13:30 | Developer opens the browser network tab and sees calls to `http://localhost:8000/api`. **Diagnosis.** |
| 14:10 | Previous frontend version restored manually. **Mitigation.** 312 generations failed; no refunds yet. |
| (follow-up) | Refund reconciliation run and customer communication (plan below). |

## What went well

- Once the browser network tab was checked, the cause was found quickly.
- The previous build was still available, so rollback was possible.

## What went poorly

- 2 h 35 min with no detection; the customer found the outage before the team did.
- Credits were taken for work that never started.
- Rollback was manual and took 40 minutes after the cause was known.

## Refund and reconciliation plan

Goal: every affected user gets their credits back exactly once, and is told so.

1. **Identify affected users.** Credits charged between 10:05 and 14:10 IST with no successful generation
   linked to them. With the ledger in this repository that is:

   ```sql
   SELECT l.user_id, count(*) AS failed_jobs, sum(l.amount) AS credits
   FROM credit_ledger l
   JOIN jobs j ON j.id = l.job_id
   WHERE l.kind = 'reserve'
     AND l.created_at BETWEEN '<friday> 10:05+05:30' AND '<friday> 14:10+05:30'
     AND NOT EXISTS (SELECT 1 FROM credit_ledger c WHERE c.job_id = l.job_id AND c.kind IN ('capture', 'release'))
   GROUP BY l.user_id;
   ```

   In the old system (no ledger), the equivalent is: credit deductions in that window minus generations that
   produced a video, cross-checked with frontend error logs and the 312 count from the brief.
2. **Dry run.** Produce the list (user, jobs, credits) and have a second person check totals against 312.
3. **Refund idempotently.** Insert one `release` row per job; the `UNIQUE (job_id, kind)` constraint makes a
   re-run harmless. `python -m studio.reconcile --once` performs exactly this for abandoned jobs.
4. **Verify.** Re-run the query: it must return zero rows. Check that no user received more than they lost.
5. **Communicate.** Email each affected user with the credits returned and an apology; reply to the WhatsApp
   complaint directly. Optionally add a small goodwill credit, approved by the product owner.

## Corrective actions

| # | Action | Owner (fictional role) | Priority | Status in this repo |
|---|---|---|---|---|
| 1 | Validate `API_BASE` at build and start-up; refuse `localhost`/internal hosts in production | Frontend lead | P0 | Done: `frontend/entrypoint.sh`, `scripts/check-frontend-config.sh`, CI job `frontend-config-guard` |
| 2 | Serve the API from the same origin (`/api` behind the edge) so the frontend needs no absolute API URL | Platform | P0 | Done: `API_BASE=/api` default |
| 3 | Synthetic user-journey probe with an alert inside 5 minutes | Platform / SRE | P0 | Done: `monitoring/synthetic`, alert `SyntheticUserJourneyFailing` (fired at 3 min 14 s in the drill) |
| 4 | Reserve credits on submit, capture only on success, release on failure; idempotent ledger | Backend lead | P0 | Done: `app/studio/credits.py`, tests in `tests/test_jobs.py` |
| 5 | Automated deploy with post-deploy smoke test and automatic rollback | Platform | P1 | Done: `scripts/deploy.sh`, `scripts/rollback.sh` |
| 6 | Alert when users are active but `/generate` traffic is zero | SRE | P1 | Done: `GenerateRequestsStopped` |
| 7 | Change freeze rule: no manual production deploys on Friday afternoon without an on-call owner | Engineering manager | P2 | Process (documented in runbook) |
| 8 | Customer-facing status page and WhatsApp/support escalation path into on-call | Support lead | P2 | Not done (out of scope for the demo) |

## Lessons

- Monitor what the user experiences, not only the service you own: a healthy API can sit behind a broken frontend.
- Money movements should follow outcomes. Charge on success, and make refunds idempotent so they can be retried safely.
- Make the safe path the default: a same-origin `/api` path removes the whole class of "wrong API URL" bugs.
