# AI content studio: production readiness and security (Assignment 1)

Submission for the **DevOps Engineer Intern** Assignment 1 (EDXSO DevSecOps & Product Security brief),
by Jegadeesh Nandakumar. Everything here runs locally on free, open-source software with synthetic data.

A minimal version of the brief's AI video studio: `POST /api/generate` queues a job and returns its id at once,
workers simulate a 30-90 s generation, credits are reserved on submit, captured only on success and released on
failure. Around it: infrastructure as code, monitoring and alerts, a load test, a security review with fixes,
CI security gates, a postmortem for the Friday incident and runbooks.

## Post-submission performance follow-up — 30 December 2026 (UTC)

**Independent follow-up.** The original assignment was submitted at commit
[`4ffcdad6`](https://github.com/Jxck007/ai-studio-devsecops-assignment/commit/4ffcdad6deebf7aebc56e3f3b05bb3642bfede96).
Its original reports and evidence are preserved; the measurements below are not part of that submission.

**Target:** POST `/api/generate` p95 <500 ms without reducing accepted work or weakening authorization,
credit handling, durability, retries, or rate limits. The final controlled test used one GitHub-hosted
AMD EPYC runner (4 vCPU, 15 GiB RAM) with three fresh Compose stacks: exact submitted baseline,
final candidate, and independent fresh candidate repeat. Each used the unchanged 50 synthetic concurrent users
for four minutes, 20 workers, and 30–90 second simulated renderer with 5% failure and retry behavior.

| Metric | Submitted baseline | Final candidate | Fresh repeat |
|---|---:|---:|---:|
| POST p95 | 1073.457 ms | **405.544 ms** | **358.276 ms** |
| POST median | 12.296 ms | 18.073 ms | 15.992 ms |
| HTTP requests | 2464 | 2463 | 2463 |
| HTTP failure rate | 0% | 0% | 0% |
| Jobs accepted | 114 | 113 | 113 |
| Successful jobs completed within test window | 64 | 63 | 63 |
| End-to-end job p95 (seconds) | 169.493 | 169.844 | 180.242 |

**PASS in both fresh candidate runs:** 62.2% and 66.6% lower direct POST p95; both k6 exits 0,
all seven comparison checks passed in each run, accepted work within the unchanged guard and zero HTTP failures.
End-to-end processing remained dominated by the simulation; it did not improve consistently.

The final measured code prewarms the API PostgreSQL pool, uses one connection per sequential RQ workhorse/reconciler,
preloads job modules before ordinary RQ fork, collapses the idempotency/admission read and atomic debit/job/ledger SQL
round trips, and uses two Uvicorn API processes with a **shared 20-ready / 30-maximum total API DB budget**
(10/15 per process by default). Existing RLS/authentication, accounting, queue, retries, quota and durable commit
remain unchanged; Prometheus counters/histograms aggregate across the API processes, with global queue/database
statistics reported once. No JWT, identity-cache, PgBouncer, separate API containers, new dependencies or cloud
infrastructure were introduced. Set `API_PROCESSES=1` to use a single API process within the same budget.

Earlier experiments remain auditable: initial diagnostic 1.58 s; warm pool 1167.789→1041.417 ms (miss);
preloaded-worker pair 1188.045→325.631 ms and direct pair 1192.072→382.431 ms (passes); subsequent
documentation-only repeat 1290.042→845.861 ms, enhanced timing 1842.638→516.417 ms,
and CTE-only repeats 2393.949→636.213/663.251 ms (all genuine misses). The final two-process implementation
then passed both fresh controlled repeats; do not treat earlier different pairs as one comparison.

Evidence: [dated report and performance KT](docs/post-submission-performance-review.md) ·
[final repeated benchmark](https://github.com/Jxck007/ai-studio-devsecops-assignment/actions/runs/52779597856) ·
[raw comparison 1](evidence/post-submission-review-2026-12-30/pair-7-two-process-repeats/comparison.json) ·
[raw comparison 2](evidence/post-submission-review-2026-12-30/pair-7-two-process-repeats/comparison-repeat.json) ·
[passing application-code CI (six jobs, 18 lifecycle/credit/metric assertions, 10 security checks)](https://github.com/Jxck007/ai-studio-devsecops-assignment/actions/runs/52779597869) ·
[review PR #1](https://github.com/Jxck007/ai-studio-devsecops-assignment/pull/1).

These are local, hardware-specific, repeatable under the tested conditions, not a universal latency guarantee.
No actual renderer/GPU workload, live user traffic, real payments, production HA, real cloud deployment,
database backup/restore or live Cloudflare integration was verified.

![System architecture](docs/diagrams/system-architecture.png)

*Interactive version and editable source: `docs/diagrams/archify/system-architecture.html` and
`system-architecture.architecture.json` (drawn with [Archify](https://github.com/tt-a1i/archify)).*

### How one generation request flows

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant E as Edge (nginx)
    participant A as API
    participant P as Postgres
    participant R as Redis queue
    participant W as Worker
    B->>E: POST /api/generate (token, Idempotency-Key)
    E->>A: forward with X-Request-ID
    A->>P: create job + reserve credits (one transaction, RLS)
    A->>R: enqueue job id
    A-->>B: 202 Accepted + job id
    R->>W: worker picks up the job
    W->>P: status running, heartbeat every 5 s
    alt render succeeds
        W->>P: capture credits, status succeeded
    else fails after 2 retries
        W->>P: release credits once, status failed
    end
    loop every 3 s
        B->>A: GET /api/jobs/{id}
        A-->>B: status (owner only)
    end
```

## Results at a glance

| Area | Result (all measured, see `evidence/`) |
|---|---|
| Incident detection | Reproduced the `localhost:8000/api` deploy: `SyntheticUserJourneyFailing` fired **3 min 14 s** after it (target under 5 min); one-command rollback resolved it |
| Incident prevention | Deploying that config is now blocked by a pre-flight guard, the frontend refuses to start with it, and a bad deploy that passes the guard is rolled back automatically |
| Load test, 50 users | Baseline accepted 5,759 jobs in 2 min and built a **5,556-job queue** (~46 h to drain). With admission control the queue peaked at **146**; with realistic clients 0% errors |
| Security | 15 findings: 14 fixed and retested, 1 partly fixed. Includes IDOR, admin endpoint open to all users, secrets and business rules in the frontend bundle, DB superuser without RLS, no rate limits, vulnerable dependencies, a secret in git history |
| Credits | Idempotent ledger: retries, duplicate deliveries and repeated reconciliation charge or refund exactly once (`tests/test_jobs.py`, 12/12 pass) |

![Security architecture and trust boundaries](docs/diagrams/security-trust-boundaries.png)

## Quick start

Requirements: Docker with Compose v2, `openssl`, `curl`, Python 3.10+.

```bash
./scripts/gen-env.sh > .env       # random secrets; .env is git-ignored
docker compose up -d --build
./scripts/smoke-test.sh           # frontend -> config.js -> apiBase -> API ready
```

App: http://localhost:8080 · Grafana: http://127.0.0.1:3000 (admin, password in `.env`) ·
Prometheus alerts: http://127.0.0.1:9090/alerts · Alertmanager: http://127.0.0.1:9093

```bash
python3 tests/test_jobs.py                          # job lifecycle and credit tests (use SIM_*_SECONDS=3..5)
python3 scripts/security/run_checks.py --label me   # security regression checks
./loadtest/run.sh me 2m generate.js                 # k6, 50 concurrent users
./scripts/deploy.sh frontend                        # guarded deploy with smoke test + auto-rollback
./scripts/rollback.sh frontend                      # back to the last good release
```

## Deliverables

| # | Deliverable | Where |
|---|---|---|
| 1 | Code: app, worker, queue, IaC, CI/CD, security scripts, load tests | `app/`, `docker-compose.yml`, `db/init/`, `edge/`, `monitoring/`, `.github/workflows/ci.yml`, `scripts/`, `loadtest/`, `tests/` |
| 2 | Architecture visuals | `docs/diagrams/system-architecture.png`, `docs/diagrams/security-trust-boundaries.png`; editable Archify sources, interactive HTML and SVG in `docs/diagrams/archify/` |
| 3 | Monitoring evidence | `evidence/after/incident-drill/drill-grafana-dashboard.png`, `drill-prometheus-alerts.png` (alert firing), `alert-receiver-log.txt` |
| 4 | Security evidence | `docs/security/findings-register.md` with `risk-heatmap.png`; before/after: `evidence/before/security-checks.md` vs `evidence/after/security-checks.md`, `evidence/after/infra-checks.md`, scans in `evidence/before` (pip-audit, gitleaks, Trivy) and `evidence/after/scans` |
| 5 | Test reports | `docs/loadtest-report.md`; `docs/security/methodology.md`; `evidence/after/test-jobs.txt` |
| 6 | Incident postmortem | `docs/postmortem.md`; drill: `evidence/after/incident-drill.md` |
| 7 | Runbooks | `docs/runbooks/setup-deploy-rollback.md`, `docs/runbooks/incident-response.md` |

Also: attack surface map (`docs/security/attack-surface.md`), edge/bot controls and their limits
(`docs/security/edge-controls.md`), AI use disclosure (`AI_DISCLOSURE.md`).

## How the brief's tasks map to the code

| Task | Implementation |
|---|---|
| 1. Background job queue | FastAPI + Redis/RQ workers (`app/studio/api.py`, `worker.py`); `GET /api/jobs/{id}`; Idempotency-Key; 2 retries; heartbeat; reconciler for abandoned jobs (`reconcile.py`); ledger with `UNIQUE (job_id, kind)` (`credits.py`) |
| 2. IaC and deployment | Docker Compose with separate networks, secrets from `.env` (`.env.example` has placeholders only), DB roles/RLS in `db/init/`, `scripts/deploy.sh` / `rollback.sh` |
| 3. Monitoring and alerting | Prometheus + Grafana + Alertmanager; request rate, error rate, latency, queue length, job failure rate, worker health, synthetic journey; 6 operational and 3 security alerts; JSON logs with `request_id` from the edge through the API to the worker, plus `job_id` |
| 4. Load test | k6, 50 concurrent users, before/after (`loadtest/`, `docs/loadtest-report.md`) |
| 5. Postmortem | `docs/postmortem.md` with refund reconciliation plan and 8 corrective actions |
| 6. AppSec and IP protection | Attack surface map, bundle inspection, authz/IDOR tests, RLS audit, edge WAF/rate-limit/bot controls, controlled scraping test, findings register |
| 7. DevSecOps | CI: gitleaks (full history), pip-audit, Bandit, Trivy, API_BASE guard, integration + security regression tests; release gates documented in `.github/workflows/ci.yml` |

**Release gates:** a secret in git history, a dependency with a known fixed vulnerability, a CRITICAL image
vulnerability with a fix, a Bandit medium+ issue, a localhost/internal `API_BASE`, or any failing security
regression check **blocks** the release. HIGH image vulnerabilities and Bandit low findings are **warnings**.

## Known limitations

- Single host; no database replicas or backups. Cloudflare is documented as the production edge but not
  configured live (needs a real domain); the nginx edge is the tested stand-in.
- At the submitted commit, the realistic-load POST p95 was 814 ms on one API process; the original report
  proposed API replicas/PgBouncer, which were not implemented. The independent follow-up above instead measured
  405.544 and 358.276 ms in two fresh direct same-runner comparisons using warmed pools, worker preloading,
  combined SQL, and two API processes. The historical
  814 ms result remains in the original report and is not a comparable direct baseline.
- 9 HIGH busybox findings remain in the nginx 1.30 Alpine image (no CRITICAL).
- Generation is simulated with `sleep`.

*All companies, people, users and data in this repository are fictional except where the brief defines them.*
