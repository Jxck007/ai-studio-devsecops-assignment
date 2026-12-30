# Post-submission performance review, 30 December 2026 UTC

This is an independent follow-up; not a correction to the submitted assignment. Original main at `4ffcdad6deebf7aebc56e3f3b05bb3642bfede96` and all existing evidence remain unchanged.

## Diagnostic run (not the paired comparison)

[Run 52761933133](https://github.com/Jxck007/ai-studio-devsecops-assignment/actions/runs/52761933133), artifact 18246316038: instrumented exact submitted source, GitHub-hosted Ubuntu, 4 vCPU/15 GiB, same published realistic workload: 50 separate fictional users, 4 minutes, 20 workers, DB pool max 30, 30–90s simulated generation, 5% failure with retries. The smoke passed. The test itself completed with exit 99; the workflow also failed because the k6 JSON output directory was not writable by container UID. Raw stdout and diagnostics survived in the artifact. The measured values:

- POST /api/generate p95 **1.58 s**, median 9.17 ms; 2,464 HTTP requests, 0% failed; 114 accepted, 64 completed in window; job E2E p95 165.20 s.
- API pool began with a minimum of 2; one initialization recorded. Wait buckets reached 300–500 ms across both system and tenant transactions; transaction residence reached 300–500 ms for tenant operations. The histogram includes poll/read requests and does not attribute all of POST tail latency to DB.
- Sampled database states showed ~12 API connections, up to 63 idle worker-role connections, and no observed PostgreSQL lock wait. No lock waits sampled is not proof none occurred. Coarse CPU samples showed API up to 32%, PostgreSQL 10.45%, Redis 4.23%, but may miss the simultaneous start burst.

## Minimal candidate

Warm the configurable API pool before HTTP startup (min 20, max 30 by default; clamped to configured max), serialize pool initialization and close it on shutdown. A sequential RQ workhorse/reconciler uses one connection instead of opening multiple idle connections; this reduces simultaneous connection setup and leaves DB capacity for API requests. The actual RQ workload, authorization/RLS, accounting, retries, rate limits and endpoint contracts are unchanged. No JWT refresh, Redis identity cache, PgBouncer, API replica, new dependency or infrastructure.

The paired benchmark runs baseline and candidate sequentially on the same GitHub runner, rebuilding and deleting only disposable synthetic volumes between variants; it uses the unchanged original 50-user realistic workload. Both receive identical temporary profiling instrumentation. Raw k6 output, JSON, environment, CPU/memory, PostgreSQL wait states and API histograms are retained in the new workflow artifact. The comparison fails if candidate p95 is not <500ms, not better than baseline, HTTP failure rate is >=1%, accepted work drops >10% or k6 reports failure. Standard preexisting CI separately checks integration and security.

## Paired experiment 1: submitted baseline vs warmed pools

[Actions run 52763347474](https://github.com/Jxck007/ai-studio-devsecops-assignment/actions/runs/52763347474), artifact 18247500321, UTC 30 Dec. Same runner and workload, fresh stack for both variants.

| Metric | Baseline | Warmed pools |
|---|---:|---:|
| POST p95 | 1167.789 ms | 1041.417 ms |
| POST median | 12.016 ms | 15.019 ms |
| HTTP requests / failure rate | 2462 / 0% | 2465 / 0% |
| Accepted / completed successful | 112 / 62 | 115 / 65 |
| End-to-end p95 | 179.787 s | 190.242 s |
| Aggregate API DB pool wait | 3.117 s | 0.150 s |
| Maximum sampled idle worker-role sessions | 63 | 21 |
| First 50 completed API POSTs, API-internal p95 | 916 ms | 736 ms |

The p95 improved 10.8%, but the 500ms gate failed. The candidate's pool wait observations were all within 50ms, and no PostgreSQL lock waits were sampled, so a bigger pool or PgBouncer is not supported by this evidence. Most subsequent API responses were fast (p95 15–22ms). All 12 lifecycle/credit checks and 10 security regression checks passed on the warm-pool candidate in [CI run 52763347459](https://github.com/Jxck007/ai-studio-devsecops-assignment/actions/runs/52763347459) (artifact 18247215103).

## Paired experiment 2: warmed pools vs preloaded worker

In experiment 1, the first normal RQ workhorses did not enter the generation function until roughly 1.2–1.5 seconds after the first accepted jobs, overlapping the slow API burst. The [official RQ worker performance notes](https://python-rq.org/docs/workers/) explain that standard workers import job libraries after each fork; preloading those modules before the work loop avoids repeated setup. The next candidate retains ordinary fork isolation, retries, scheduling and exactly the same simulated workload; it imports the job module in the idle worker parent, without opening a database connection there. This is not SimpleWorker or a reduced workload.

[Paired run 52765595198](https://github.com/Jxck007/ai-studio-devsecops-assignment/actions/runs/52765595198), artifact 18247986062, 30 Dec UTC. Both variants freshly built on the same hosted runner, original 50-VU × 4-minute workload. The warm-pool commit is the baseline for **this pair**, not the original submission.

| Metric | Warmed pools | Warmed pools + preloaded RQ |
|---|---:|---:|
| POST p95 | 1188.045 ms | **325.631 ms** |
| POST median | 10.425 ms | 10.945 ms |
| HTTP requests / failure rate | 2462 / 0% | 2463 / 0% |
| Accepted / successful completed in window | 112 / 62 | 113 / 63 |
| End-to-end p95 | 174.965 s | 185.211 s |
| First 50 API-internal p95 | 927.805 ms | 291.375 ms |
| Auth dispatch offset p95 | 277.748 ms | 86.172 ms |
| Auth duration p95 | 164.565 ms | 55.925 ms |
| Submit duration p95 | 366.071 ms | 128.476 ms |
| Enqueue duration p95 | 86.236 ms | 22.381 ms |
| Earliest generation start after first accept | ~1.12 s | ~89 ms |
| Maximum sampled individual worker CPU | 19.81% | 2.56% |

**Target achieved in this paired run.** POST p95 reduced 72.6% versus the same-runner warmed baseline; all seven comparison gates passed, k6 candidate exit 0. E2E job latency did not improve (random simulated render/queue times; this is a submission endpoint improvement). No user traffic, live videos or real payments. The candidate logged four simulated failures scheduled for retry and at least one corresponding retry start in the 4-minute window. All six original CI jobs passed on candidate in [run 52765595598](https://github.com/Jxck007/ai-studio-devsecops-assignment/actions/runs/52765595598).

Raw k6 JSON and comparison JSON for the first two paired experiments are copied unchanged into the new `evidence/post-submission-review-2026-12-30/` directory. Full logs, environment and profiling remain in the linked artifacts. Existing submission evidence remains untouched.

## Direct verification repeat

[Direct run 52767667634](https://github.com/Jxck007/ai-studio-devsecops-assignment/actions/runs/52767667634), artifact 18249075635, UTC 30 Dec. This independent repeat compares the exact submitted commit to the final unchanged warmed-pool + preloaded RQ implementation on the same AMD EPYC GitHub-hosted runner (4 vCPU, 15 GiB). Fresh stack for each variant, identical 50-VU × 4-minute workload; same 20 workers, simulation settings and stage instrumentation. The earlier successful 325.631 ms result used a warmed-pool baseline on a different runner, so it must not be substituted for the direct result.

| Metric | Exact submitted baseline | Final improvement |
|---|---:|---:|
| POST /api/generate p95 | 1192.072 ms | **382.431 ms** |
| POST median | 10.762 ms | 10.758 ms |
| HTTP requests / failure rate | 2464 / 0% | 2471 / 0% |
| Accepted / successful completed in window | 114 / 64 | 121 / 71 |
| End-to-end p95 | 198.705 s | 165.166 s |
| First 50 API-internal POST p95 | 1019.710 ms | 316.150 ms |
| Auth dispatch offset p95 | 362.665 ms | 102.458 ms |
| Auth duration p95 | 294.219 ms | 75.158 ms |
| Submit duration p95 | 498.152 ms | 184.969 ms |
| Enqueue duration p95 | 89.953 ms | 30.327 ms |
| Earliest worker generation start after first accept | ~1.201 s | ~140 ms |

**PASS:** 67.9% lower direct POST p95, 382.431 ms <500 ms; k6 exit 99→0 and all seven comparison gates passed. Accepted jobs and completed successes increased, with 0% HTTP failure on both runs. This confirms the target for a second paired run, not a guarantee of production performance. End-to-end latency varied because rendering is simulated and random; do not claim a production renderer speedup.

Direct original k6 summary JSON and comparison JSON are copied unchanged into [pair 3 evidence](../evidence/post-submission-review-2026-12-30/pair-3-submitted-vs-final/). The full run artifact contains logs, CPU and memory sampling, PostgreSQL wait states, timing histograms and hardware metadata. [Code CI run 52767667432](https://github.com/Jxck007/ai-studio-devsecops-assignment/actions/runs/52767667432) passed all six original jobs, including 12 lifecycle/credit checks and 10 security checks. The application code was unchanged by this documentation-only final update.

## Automatic documentation-only repeat — threshold miss

[Run 52770848262](https://github.com/Jxck007/ai-studio-devsecops-assignment/actions/runs/52770848262), artifact 18250695376, repeated the exact submitted commit versus identical final application code after a documentation-only change. Both variants completed and generated valid raw results.

| Metric | Submitted baseline | Unchanged candidate |
|---|---:|---:|
| POST p95 | 1290.042 ms | 845.861 ms |
| POST median | 15.543 ms | 17.635 ms |
| HTTP requests / failure rate | 2469 / 0% | 2467 / 0% |
| Accepted / successful completed | 119 / 69 | 117 / 67 |
| E2E p95 | 171.185 s | 178.844 s |

This was a genuine 34.4% improvement but **missed the 500 ms threshold**, with k6 exit 99. All other comparison conditions passed and [standard CI 52770848290](https://github.com/Jxck007/ai-studio-devsecops-assignment/actions/runs/52770848290) passed all six jobs. The earlier 325.631 and 382.431 ms passes are genuine; this miss proves the target is not consistently reproducible yet. [Raw repeat evidence](../evidence/post-submission-review-2026-12-30/pair-4-docs-only-repeat/comparison.json) is preserved unchanged.

The first 50 API-internal requests had p95 1147.21→776.95ms, preloaded worker start delay ~1.316s→95ms; pool acquisition all ≤50ms in candidate, tenant transaction residence before commit all ≤200ms; auth dispatch and workhorse CPU improved. Candidate submit phase p95 694.06ms versus baseline 544.81ms, enqueue ~95ms. Existing timing excludes commit/pool-return latency. No heavyweight lock waits sampled; worker WALSync and host I/O wait sampled, but no exact causal attribution. Investigate transaction context exit, individual fixed-category SQL timings, WAL counters and request-stage scheduling before choosing another change. No weakening of durability, authorization, quota or accounting, no workload reduction.

## Enhanced timing diagnostic — near miss

[Run 52773885267](https://github.com/Jxck007/ai-studio-devsecops-assignment/actions/runs/52773885267), artifact 18251417262, preserved the original workload and same-runner submitted/candidate comparison, added actual transaction-context exit and fixed-category SQL timing plus WAL counters. POST p95 1842.638→516.417ms, 0% HTTP failures, 114→119 accepted and 64→69 successful; k6 exit99 and the threshold failed. No application code was changed in this measurement. [Raw pair 5 evidence](../evidence/post-submission-review-2026-12-30/pair-5-commit-diagnostic/comparison.json).

The candidate's first-50 request p95 timing: tenant pool wait 0.03ms, transaction body 186.16ms, commit/context exit 30.38ms, pool return 0.07ms, submit phase 224.86ms. Individual SQL p95: balance update 53.25ms, ledger insert 55.92ms, prior-job lookup 32.64ms, insert 31.09ms, active count 23.09ms. These phase percentiles cannot be added. WAL timing was enabled for both variants; synchronous_commit remained on. The measured candidate did not demonstrate a large commit bottleneck in this run, so no durability setting is weakened.

### Focused next candidate: reduce DB round trips

Keep the same RLS transaction and exact per-token authentication/rate limits. Combine the idempotency lookup and active-job count into one read query; the duplicate still returns the original job before admission checks. Replace three separate create/debit/reserve SQL statements with one data-modifying CTE: conditional debit returns the user only when sufficient credits exist, insert returns the new job, and reserve ledger entry references that returned job. If debit fails no job or ledger is inserted; a unique/constraint conflict rolls back the statement and transaction. No new table, privilege, dependency, cache, queue behavior, durability or workload change. Add three integration assertions verifying 402, no job/ledger creation, and unchanged insufficient balance. The existing lifecycle and security tests still run.

The next benchmark runs exact submitted baseline then two fresh candidate runs on one runner; both must pass the original comparison gates. Results pending.

## Knowledge transfer: explain the performance fix

- **What the benchmark tested:** p95 is the 95th percentile of HTTP submit duration, not average latency or generation time. POST should acknowledge the queued job quickly; the worker can take 30–90 seconds or more with queueing/retries. Keep 50 separate virtual users, request behavior, renderer simulation, worker count, per-user limits, accounting, and hardware identical for each A/B pair.
- **What a pool solves:** establishing a database connection costs setup time. Reusing connections avoids doing that for each request. Before the change the API pool lazily created connections with minimum 2, and each sequential forked worker could leave multiple idle sessions. `app/studio/db.py` now guards pool initialization with a lock, limits minimum to configured maximum, and closes the API pool at shutdown. The FastAPI lifespan waits for the configured minimum before accepting HTTP; default API min 20/max 30 in Compose. Workhorses and the reconciler use min 1/max 1 because transactions are sequential. RLS identity remains transaction-local.
- **Do not blindly increase pool size:** PostgreSQL has a finite `max_connections`; budget every API replica's maximum, concurrent workhorses, reconcilers, migrations/monitoring, and administrative headroom. In this demo, 20 concurrent sequential workers plus one reconciler and at most 30 API connections imply about 51 potential app-role sessions (excluding transient startup/admin/other connections). This is a rough budget, not a measured hard global cap; increase replicas only with a connection budget and measurement. The first paired run reduced pool wait from 3.117 s to 0.150 s aggregate and observed idle worker-role sessions from 63 to 21, but p95 remained above target. A larger pool or PgBouncer was therefore not justified by those samples.
- **Why preload RQ:** normal `rq worker` launches a workhorse using fork, then ordinarily imports the job modules inside that child. With 20 nearly simultaneous jobs, repeated import/setup competed with the API burst. The new `app/studio/rq_worker.py` imports `studio.worker` in the idle parent before the normal worker starts listening. Modules can be inherited via fork/copy-on-write; no live database pool or socket is opened in the parent. Each child still obtains its own database session, forks normally, retains RQ scheduler/retries, and runs the same function. Do not replace isolation with SimpleWorker just to win a benchmark.
- **How to diagnose rather than guess:** inspect the p95 and accepted/completed counts, split timing into auth dispatch, auth, submission, enqueue, connection wait and transaction residence; correlate worker starts, CPU and DB wait states by timestamps/request IDs. The first iteration improved connection wait but missed the target; no lock waits were sampled (absence of a sample is not proof of absence). The second iteration addressed the observed burst overlap and per-fork setup, with much lower worker-start latency and API stage timings. Test each change against a fresh baseline and retain failed as well as successful evidence.
- **What would be next in production:** verify against real renderer, actual traffic and target infrastructure with repeated workloads, budget GPU/CPU and database connections, test backups/restore, HA, queue durability and billing race/failure cases, provision TLS and managed secrets, measure SLOs and alerts. The local synthetic test does not verify any of these. No JWT/cache/PgBouncer or API replicas were needed to meet this target. No production deployment or resubmission occurred.

Do not promote this draft or present these measurements as part of the original submitted assignment.
