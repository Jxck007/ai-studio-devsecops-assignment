# Load test, before (baseline)

Measured on Dec 29, 2026 (UTC) with `./loadtest/run.sh before 2m`: k6 0.55, 50 constant VUs for 2 minutes,
each VU is a separate fictional user creating a job, reading its status, then sleeping 1 s.
Environment: Docker Compose on one 4 vCPU / 15 GB Linux VM, 1 API process (uvicorn), 2 RQ workers,
simulated generation 30-90 s, 5% simulated failure rate.

| Metric | Result |
|---|---|
| HTTP requests | 11,518 (95.2 req/s) |
| HTTP failures | 0.00% |
| POST /api/generate latency | p50 16.7 ms, p95 74.0 ms, p99 234.6 ms, max 458.2 ms |
| Jobs accepted | 5,759 in 2 minutes |
| Jobs completed during the test | about 5 (2 workers, 30-90 s each) |
| Queue length at the end (Prometheus `queue_length`) | 5,556 |

## What broke first

The API itself never failed: every request got a fast 202. What broke was **admission control**.
The API accepted jobs about 1,000x faster than the 2 workers could process them, so the queue
grew without bound. At roughly 2 jobs per minute, the backlog left by this 2-minute test would
take about 46 hours to drain, and every one of those users had credits reserved and was waiting.
A dashboard that only watched HTTP error rate and latency would show this system as healthy.
The `QueueBacklogHigh` alert (queue > 100 or oldest job > 15 min, for 5 min) is what catches it.

The raw k6 output is in `k6-output.txt`.
