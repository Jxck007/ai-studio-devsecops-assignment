# Load test report

All numbers below were measured on Dec 29, 2026 (UTC) on this stack. Raw k6 output is in `evidence/`.

**Test environment:** one Linux VM, 4 vCPU, 15 GB RAM, Docker Compose. 1 API process (uvicorn), Postgres 16,
Redis 7, nginx edge. k6 0.55 runs in a container on the same Docker network and calls the edge
(`http://edge`), so results include the edge but not internet latency. Simulated generation: 30-90 s,
5% failure rate with 2 retries. Load: **50 concurrent users** (50 k6 VUs, each a separate fictional account).

## Test 1: "create jobs as fast as possible" (`loadtest/generate.js`, 2 min)
Each user posts a job, reads its status once, sleeps 1 s, repeats.

| | Before (baseline, 2 workers) | After (admission control, 4 workers) |
|---|---|---|
| HTTP requests | 11,518 (95.2/s) | 6,017 (49.7/s) |
| Jobs accepted (202) | 5,759 | 156 |
| Jobs rejected | 0 | 5,705 with 429 + Retry-After (active-jobs limit) |
| HTTP 5xx | 0 | 0 |
| POST /api/generate p95 | 74.0 ms | 46.6 ms |
| Max queue length | **5,556** | **146** |
| Time to drain the queue | about 46 hours | minutes |

**What broke first:** not the API, but admission. The baseline accepted every job instantly (0% errors, fast
p95), so HTTP dashboards looked healthy while 5,556 paid jobs piled up behind 2 workers. **What I changed:**
a limit of 3 active jobs per user, a global queue cap (503 + Retry-After above 500), the `QueueBacklogHigh`
alert, and configurable worker replicas. After the change the queue stays bounded and every accepted job
can finish in reasonable time; extra requests get an honest 429 instead of a silent multi-hour wait.

In the "after" run k6 reports 95% `http_req_failed` because it counts the 429s; those are intended
back-pressure, not errors. 23 of the status reads were also rate-limited by the per-IP edge limit, because
all 50 k6 users share one source IP; see the limitation below.

## Test 2: realistic users (`loadtest/realistic.js`, 4 min)
Each user behaves like the frontend: create a job, poll every 5 s until it finishes, respect Retry-After.
Run with 20 workers to see the next bottleneck.

| | Run A (DB pool 10) | Run B (DB pool 30) |
|---|---|---|
| HTTP requests | 2,469, 0% failed | 2,467, 0% failed |
| Jobs accepted / succeeded in window | 119 / 69 | 117 / 67 |
| Job end-to-end (submit to done) | median 120 s, p95 170 s | median 125 s, p95 184 s |
| POST /api/generate p50 | 18.6 ms | 16.0 ms |
| POST /api/generate p95 | 1.05 s | 814 ms |
| Max queue length | not captured | 30 |

**What broke next:** with workers no longer the limit, the slowest part is the **burst of 50 simultaneous
job submissions at t=0** on a single API process. The median stays at 16-19 ms, but the first wave waits for
database connections and the thread pool. Raising the DB pool from 10 to 30 cut p95 from 1.05 s to 814 ms;
it still misses my 500 ms target, so I'm reporting it as open rather than claiming it fixed.

**Next steps (not done):** run 2-4 API processes (uvicorn workers with Prometheus multiprocess mode, or
API replicas behind the edge), and add PgBouncer in front of Postgres. Job end-to-end time is dominated by
the 30-90 s simulated render plus queueing; capacity rule of thumb: workers = jobs per minute x average
job minutes.

## Limitations
- Single-machine test: k6, the edge and the app share 4 vCPUs, so absolute numbers are pessimistic.
- All 50 users come from one IP. Real users would not hit the per-IP edge limit this way; a load test from one
  NAT'd office would, which is why that limit is generous (50 r/s).
- Generation is a `sleep`, so worker CPU and GPU behaviour are not represented.
