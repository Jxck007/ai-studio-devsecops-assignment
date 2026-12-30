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

Results pending. Do not promote this draft or claim the p95 goal is reached until the actual receipt confirms it. One paired run is not statistical proof; repeat and validate on intended deployment hardware.
