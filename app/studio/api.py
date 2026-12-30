import hashlib
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager

import redis
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from prometheus_client import CONTENT_TYPE_LATEST
from pydantic import BaseModel, Field
from rq import Queue, Retry, Worker

from . import credits, metrics, ratelimit
from .db import close_pool, pool, tx
from .logging_conf import job_id_var, log, request_id_var, setup

logger = setup("api")

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
QUEUE_NAME = "generation"
GENERATION_COST = int(os.getenv("GENERATION_COST", "10"))
JOB_TIMEOUT = int(os.getenv("JOB_TIMEOUT_SECONDS", "300"))
# Admission control (added after the first load test showed an unbounded queue).
MAX_ACTIVE_JOBS_PER_USER = int(os.getenv("MAX_ACTIVE_JOBS_PER_USER", "3"))
MAX_QUEUE_LENGTH = int(os.getenv("MAX_QUEUE_LENGTH", "500"))
# Application rate limits (the edge enforces its own limits first).
USER_RPS = int(os.getenv("USER_RATE_LIMIT_PER_SECOND", "5"))
AUTH_FAIL_LIMIT = int(os.getenv("AUTH_FAILURES_PER_5MIN", "20"))

redis_conn = redis.from_url(REDIS_URL)
queue = Queue(QUEUE_NAME, connection=redis_conn)
metrics.register_queue_collector(redis_conn, QUEUE_NAME)

@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Populate the configured minimum before starting the HTTP listener. This moves the
    # first database connection setup out of the first wave of customer requests.
    try:
        pool().wait(timeout=30)
        yield
    finally:
        close_pool()


app = FastAPI(title="AI content studio (demo)", docs_url=None, redoc_url=None,
              openapi_url=None, lifespan=lifespan)


def route_template(request: Request) -> str:
    route = request.scope.get("route")
    return getattr(route, "path", "unmatched")


@app.middleware("http")
async def observe(request: Request, call_next):
    rid = request.headers.get("x-request-id") or str(uuid.uuid4())
    request_id_var.set(rid)
    job_id_var.set(None)
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
    except Exception:
        log(logger, logging.ERROR, "unhandled error", path=request.url.path)
        response = JSONResponse({"error": "internal error", "request_id": rid}, status_code=500)
    elapsed = time.perf_counter() - start
    route = route_template(request)
    if route != "/metrics":
        metrics.HTTP_REQUESTS.labels(request.method, route, str(status)).inc()
        metrics.HTTP_LATENCY.labels(request.method, route).observe(elapsed)
        log(
            logger,
            logging.INFO,
            "request",
            method=request.method,
            route=route,
            status=status,
            duration_ms=round(elapsed * 1000, 1),
        )
    response.headers["X-Request-ID"] = rid
    return response


# ---------- auth ----------

class Principal(BaseModel):
    id: str
    email: str
    role: str


def client_ip(request: Request) -> str:
    # The edge overwrites X-Real-IP with the connecting address; the API is not reachable directly.
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "unknown")


def too_many(scope: str, retry_after: int) -> HTTPException:
    metrics.RATE_LIMITED.labels(scope).inc()
    log(logger, logging.WARNING, "rate limited", scope=scope)
    return HTTPException(429, "too many requests", headers={"Retry-After": str(max(retry_after, 1))})


def current_user(request: Request, authorization: str | None = Header(default=None)) -> Principal:
    ip = client_ip(request)
    wait = ratelimit.blocked(redis_conn, f"authfail:{ip}", AUTH_FAIL_LIMIT, 300)
    if wait:
        raise too_many("auth_failures", wait)
    if not authorization or not authorization.lower().startswith("bearer "):
        metrics.AUTH_FAILURES.labels("missing_token").inc()
        ratelimit.hit(redis_conn, f"authfail:{ip}", AUTH_FAIL_LIMIT, 300)
        raise HTTPException(401, "missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    digest = hashlib.sha256(token.encode()).hexdigest()
    with tx() as cur:
        cur.execute("SELECT id, email, role FROM auth_lookup(%s)", (digest,))
        row = cur.fetchone()
    if row is None:
        metrics.AUTH_FAILURES.labels("bad_token").inc()
        ratelimit.hit(redis_conn, f"authfail:{ip}", AUTH_FAIL_LIMIT, 300)
        raise HTTPException(401, "invalid token")
    ok, wait = ratelimit.hit(redis_conn, f"user:{row['id']}", USER_RPS, 1)
    if not ok:
        raise too_many("user", wait)
    return Principal(id=str(row["id"]), email=row["email"], role=row["role"])


def require_admin(request: Request, user: Principal = Depends(current_user)) -> Principal:
    if user.role != "admin":
        metrics.AUTH_FAILURES.labels("forbidden_admin").inc()
        with tx(user.id) as cur:
            cur.execute(
                "INSERT INTO audit_log (actor_id, action, target, request_id) VALUES (%s, %s, %s, %s)",
                (user.id, "admin_access_denied", request.url.path, request_id_var.get()),
            )
        log(logger, logging.WARNING, "admin access denied", actor=user.id)
        raise HTTPException(403, "forbidden")
    return user


# ---------- health ----------

@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/api/health/ready")
@app.get("/health/ready")
def ready():
    checks = {}
    try:
        with tx() as cur:
            cur.execute("SELECT 1")
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "fail"
    try:
        redis_conn.ping()
        checks["queue"] = "ok"
    except Exception:
        checks["queue"] = "fail"
    try:
        checks["workers"] = len(Worker.all(queue=queue))
    except Exception:
        checks["workers"] = 0
    ok = checks["database"] == "ok" and checks["queue"] == "ok" and checks["workers"] > 0
    return JSONResponse({"status": "ok" if ok else "degraded", "checks": checks}, status_code=200 if ok else 503)


@app.get("/metrics")
def prom_metrics():
    return PlainTextResponse(metrics.render_metrics(redis_conn, QUEUE_NAME), media_type=CONTENT_TYPE_LATEST)


# ---------- generation ----------

class GenerateIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)


def job_view(row) -> dict:
    return {
        "id": str(row["id"]),
        "status": row["status"],
        "attempts": row["attempts"],
        "cost": row["cost"],
        "result_url": row["result_url"],
        "error": row["error"],
        "created_at": row["created_at"].isoformat(),
        "updated_at": row["updated_at"].isoformat(),
    }


@app.post("/api/generate", status_code=202)
def generate(
    body: GenerateIn,
    user: Principal = Depends(current_user),
    idempotency_key: str | None = Header(default=None),
):
    key = idempotency_key or str(uuid.uuid4())
    if len(key) > 100:
        raise HTTPException(400, "idempotency key too long")
    with tx(user.id) as cur:
        # Read both idempotency and per-tenant admission state in a single DB round trip.
        # The left join retains one row even when the idempotency key is absent.
        cur.execute(
            "SELECT j.*, active.n AS active_job_count FROM ("
            "SELECT count(*) AS n FROM jobs "
            "WHERE user_id = %s AND status IN ('queued', 'running')"
            ") active LEFT JOIN jobs j ON j.user_id = %s AND j.idempotency_key = %s",
            (user.id, user.id, key),
        )
        state = cur.fetchone()
        if state["id"] is not None:
            log(logger, logging.INFO, "idempotent replay", job=str(state["id"]))
            return job_view(state)
        # Admission control: bounded work per user and a global back-pressure limit.
        if state["active_job_count"] >= MAX_ACTIVE_JOBS_PER_USER:
            raise too_many("active_jobs", 30)
        if queue.count >= MAX_QUEUE_LENGTH:
            metrics.RATE_LIMITED.labels("queue_full").inc()
            raise HTTPException(503, "generation queue is full, try again shortly", headers={"Retry-After": "60"})
        try:
            job = credits.create_and_reserve(
                cur, user.id, key, body.prompt, GENERATION_COST, request_id_var.get()
            )
        except credits.InsufficientCredits:
            raise HTTPException(402, "insufficient credits")
    job_id = str(job["id"])
    job_id_var.set(job_id)
    # Enqueue after the transaction commits, so the worker can always see the row.
    queue.enqueue(
        "studio.worker.generate",
        job_id,
        request_id_var.get(),
        job_id=job_id,
        job_timeout=JOB_TIMEOUT,
        retry=Retry(max=2, interval=[10, 30]),
        failure_ttl=86400,
    )
    metrics.JOBS_CREATED.inc()
    metrics.CREDIT_EVENTS.labels("reserve").inc()
    log(logger, logging.INFO, "job accepted", cost=GENERATION_COST)
    return job_view(job)


@app.get("/api/jobs/{job_id}")
def get_job(job_id: uuid.UUID, user: Principal = Depends(current_user)):
    # Ownership is enforced twice: in the query and by Postgres RLS (tx(user.id)).
    # Someone else's job returns 404, not 403, so job ids cannot be enumerated.
    with tx(user.id) as cur:
        cur.execute("SELECT * FROM jobs WHERE id = %s AND user_id = %s", (str(job_id), user.id))
        row = cur.fetchone()
    if row is None:
        raise HTTPException(404, "job not found")
    return job_view(row) | {"prompt": row["prompt"]}


@app.get("/api/me")
def me(user: Principal = Depends(current_user)):
    with tx(user.id) as cur:
        cur.execute("SELECT credits_balance FROM users WHERE id = %s", (user.id,))
        bal = cur.fetchone()["credits_balance"]
    return {"id": user.id, "email": user.email, "role": user.role, "credits": bal}


@app.get("/api/admin/users")
def admin_users(user: Principal = Depends(require_admin)):
    with tx(user.id, role="admin") as cur:
        cur.execute("SELECT id, email, role, credits_balance FROM users ORDER BY created_at")
        rows = cur.fetchall()
    return [{**r, "id": str(r["id"])} for r in rows]
