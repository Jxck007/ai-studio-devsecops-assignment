import time

from prometheus_client import REGISTRY, Counter, Histogram
from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily
from rq import Queue, Worker

from .db import tx

HTTP_REQUESTS = Counter(
    "http_requests_total", "HTTP requests handled by the API", ["method", "route", "status"]
)
HTTP_LATENCY = Histogram(
    "http_request_duration_seconds",
    "API response time",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
)
AUTH_FAILURES = Counter("auth_failures_total", "Authentication/authorization failures", ["reason"])
RATE_LIMITED = Counter("rate_limited_total", "Requests rejected by the application rate limiter", ["scope"])
JOBS_CREATED = Counter("jobs_created_total", "Generation jobs accepted")
CREDIT_EVENTS = Counter("credit_events_total", "Credit ledger events written by the API", ["kind"])


class QueueCollector:
    """Read-at-scrape metrics from Redis and Postgres, so they stay correct no matter
    which process (API, worker, reconciler) changed the state."""

    def __init__(self, redis_conn, queue_name: str):
        self.redis = redis_conn
        self.queue_name = queue_name

    def collect(self):
        q = Queue(self.queue_name, connection=self.redis)
        g = GaugeMetricFamily("queue_length", "Jobs waiting in the queue", labels=["queue"])
        g.add_metric([self.queue_name], q.count)
        yield g

        oldest = GaugeMetricFamily("queue_oldest_job_age_seconds", "Age of the oldest queued or running job")
        workers = GaugeMetricFamily("workers_alive", "RQ workers with a live heartbeat", labels=["queue"])
        try:
            workers.add_metric([self.queue_name], len(Worker.all(queue=q)))
        except Exception:
            workers.add_metric([self.queue_name], 0)
        yield workers

        completed = CounterMetricFamily(
            "jobs_completed", "Jobs that reached a final state", labels=["status"]
        )
        by_status = GaugeMetricFamily("jobs_by_status", "Current jobs by status", labels=["status"])
        try:
            with tx() as cur:
                cur.execute("SELECT status, count(*) AS n FROM jobs GROUP BY status")
                counts = {r["status"]: r["n"] for r in cur.fetchall()}
                cur.execute(
                    "SELECT EXTRACT(EPOCH FROM now() - min(created_at)) AS age FROM jobs "
                    "WHERE status IN ('queued', 'running')"
                )
                age = cur.fetchone()["age"] or 0
        except Exception:
            counts, age = {}, 0
        for status in ("queued", "running", "succeeded", "failed"):
            by_status.add_metric([status], counts.get(status, 0))
        for status in ("succeeded", "failed"):
            completed.add_metric([status], counts.get(status, 0))
        oldest.add_metric([], float(age))
        yield by_status
        yield completed
        yield oldest

        up = GaugeMetricFamily("api_scrape_timestamp_seconds", "Time of this scrape")
        up.add_metric([], time.time())
        yield up


def register_queue_collector(redis_conn, queue_name: str) -> None:
    REGISTRY.register(QueueCollector(redis_conn, queue_name))
