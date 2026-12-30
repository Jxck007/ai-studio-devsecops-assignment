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

Raw k6 JSON and comparison JSON for both paired experiments are copied unchanged into the new `evidence/post-submission-review-2026-12-30/` directory. Full logs, environment and profiling remain in the linked artifacts. Existing submission evidence remains untouched.

## Direct verification repeat

The review workflow now compares the original submitted commit directly to the final unchanged warm-pool + preloading implementation, using another same-runner pair. This is an independent repeat to check reproducibility; results in that workflow's artifact and PR description. The already successful pair is evidence, not proof of production capacity. Do not promote the review branch or claim benchmark results as part of the original submitted assignment.
