# AI content studio: production readiness and security (Assignment 1)

Submission for the **DevOps Engineer Intern** Assignment 1 (EDXSO DevSecOps & Product Security brief),
by Jegadeesh Nandakumar. Everything here runs locally on free, open-source software with synthetic data.

A minimal version of the brief's AI video studio: `POST /api/generate` queues a job and returns its id at once,
workers simulate a 30-90 s generation, credits are reserved on submit, captured only on success and released on
failure. Around it: infrastructure as code, monitoring and alerts, a load test, a security review with fixes,
CI security gates, a postmortem for the Friday incident and runbooks.

## Post-submission performance follow-up — 30 December 2026 (UTC)

**Review branch only.** This section records an independent improvement made after the assignment was submitted.
The submitted baseline remains commit [`4ffcdad6`](https://github.com/Jxck007/ai-studio-devsecops-assignment/commit/4ffcdad6deebf7aebc56e3f3b05bb3642bfede96).
The original assignment reports, findings and evidence below are preserved; these new results are not part of that submission.

The target was **POST `/api/generate` p95 <500 ms**, without reducing accepted work or weakening authorization,
credit handling, retries, or rate limits. A direct comparison on a single GitHub-hosted AMD EPYC runner
(4 vCPU, 15 GiB RAM) used fresh Docker Compose stacks, 50 concurrent synthetic users for four minutes,
20 workers, and the original 30–90 second simulated renderer with 5% failure and retry behavior.

| Metric | Submitted baseline | Performance follow-up |
|---|---:|---:|
| POST p95 | 1192.072 ms | **382.431 ms** |
| POST median | 10.762 ms | 10.758 ms |
| HTTP requests | 2464 | 2471 |
| HTTP failure rate | 0% | 0% |
| Jobs accepted | 114 | 121 |
| Jobs successfully completed within test window | 64 | 71 |
| End-to-end job p95 (seconds) | 198.705 | 165.166 |

**PASS — 67.9% lower POST p95**, all seven performance comparison gates passed, k6 exit 0.
A separate paired test on another runner, comparing warmed pools against warmed pools plus preloaded RQ
workers, measured 1188.045 ms → **325.631 ms**. That is a distinct experiment, not the direct submitted-baseline result.
A later documentation-only [automatic repeat](https://github.com/Jxck007/ai-studio-devsecops-assignment/actions/runs/52770848262)
measured 1290.042 ms → **845.861 ms**, with 0% HTTP failures but a genuine p95 threshold miss. The application
code was identical. Consistent sub-500 ms performance is not yet established; the unsuccessful run is retained.

Changes: prewarm the API's configurable PostgreSQL pool (default 20 ready / 30 maximum);
use a single connection per sequential RQ workhorse/reconciler; preload the job module in the regular
forking worker parent without opening a database connection there. Existing RQ isolation, scheduling, retries,
authorization/RLS, accounting, quotas and workload are unchanged. No JWT, identity-cache, PgBouncer, API replicas,
new dependencies or cloud infrastructure were introduced.

Evidence: [dated report and performance KT](docs/post-submission-performance-review.md) ·
[direct benchmark run](https://github.com/Jxck007/ai-studio-devsecops-assignment/actions/runs/52767667634) ·
[direct raw comparison JSON](evidence/post-submission-review-2026-12-30/pair-3-submitted-vs-final/comparison.json) ·
[passing code CI (six jobs)](https://github.com/Jxck007/ai-studio-devsecops-assignment/actions/runs/52767667432) ·
[draft review PR #1](https://github.com/Jxck007/ai-studio-devsecops-assignment/pull/1).

These are local, hardware-specific measurements of an asynchronous submission endpoint, not actual video rendering,
a production deployment, or a universal latency guarantee. End-to-end job times vary with simulated render durations,
retries and queueing. No live user traffic, real payments, GPU testing, production HA or actual Cloudflare deployment.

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
  382.431 ms on a direct same-runner comparison using warmed pools and worker module preloading. The historical
  814 ms result remains in the original report and is not a comparable direct baseline.
- 9 HIGH busybox findings remain in the nginx 1.30 Alpine image (no CRITICAL).
- Generation is simulated with `sleep`.

*All companies, people, users and data in this repository are fictional except where the brief defines them.*
