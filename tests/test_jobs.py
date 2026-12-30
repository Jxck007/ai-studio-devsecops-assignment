#!/usr/bin/env python3
"""Integration tests for the job queue and credit handling, run against the local compose stack.
Use short simulated jobs (SIM_MIN_SECONDS=3, SIM_MAX_SECONDS=5, SIM_FAIL_RATE=0). Synthetic data only."""
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://localhost:8080"
ENV = dict(l.split("=", 1) for l in (ROOT / ".env").read_text().splitlines() if "=" in l and not l.startswith("#"))
failures = []


def http(method, path, token=None, body=None, headers=None):
    h = {"User-Agent": "integration-test/1.0", **(headers or {})}
    if token:
        h["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    if data:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or "null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or "null")


def sql(q: str) -> str:
    out = subprocess.run(["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "postgres", "-d", "studio",
                          "-tA", "-c", q], cwd=ROOT, capture_output=True, text=True, check=True)
    return out.stdout.strip()


def in_app(code: str) -> str:
    out = subprocess.run(["docker", "compose", "exec", "-T", "reconciler", "python", "-c", code],
                         cwd=ROOT, capture_output=True, text=True)
    return (out.stdout + out.stderr).strip()


def expect(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  ({detail})" if detail else ""))
    if not cond:
        failures.append(name)


def balance(token):
    return http("GET", "/api/me", token)[1]["credits"]


def reset_limits():
    subprocess.run(["docker", "compose", "exec", "-T", "redis", "sh", "-c",
                    "redis-cli --scan --pattern 'rl:*' | xargs -r redis-cli del"], cwd=ROOT, capture_output=True)


def main():
    reset_limits()
    alice, bob = ENV["ALICE_TOKEN"], ENV["BOB_TOKEN"]
    start = balance(alice)

    # 1. Async contract + idempotency: same key twice -> one job, one charge
    key = f"test-{uuid.uuid4()}"
    st1, j1 = http("POST", "/api/generate", alice, {"prompt": "test"}, {"Idempotency-Key": key})
    st2, j2 = http("POST", "/api/generate", alice, {"prompt": "test"}, {"Idempotency-Key": key})
    expect("POST /api/generate returns 202 with a job id", st1 == 202 and "id" in j1, f"HTTP {st1}")
    expect("idempotent retry returns the same job", j1["id"] == j2["id"])
    expect("credits reserved exactly once", balance(alice) == start - j1["cost"], f"{start} -> {balance(alice)}")

    # 2. Job completes; ledger shows one reserve and one capture
    for _ in range(40):
        st, j = http("GET", f"/api/jobs/{j1['id']}", alice)
        if st != 200:
            pass  # 429 is possible here: the test itself exceeds 5 requests/s for this user
        elif j["status"] in ("succeeded", "failed"):
            break
        time.sleep(1)
    expect("job reaches a final state via GET /api/jobs/{id}", j["status"] in ("succeeded", "failed"), j["status"])
    kinds = sql(f"SELECT string_agg(kind, ',' ORDER BY kind) FROM credit_ledger WHERE job_id = '{j1['id']}'")
    expect("ledger: reserve + capture once on success", kinds == "capture,reserve", kinds)

    # 3. Duplicate delivery of a finished job does nothing and charges nothing
    out = in_app(f"from studio.worker import generate; print(generate('{j1['id']}'))")
    expect("duplicate delivery is skipped", out.strip().endswith("skipped"), out[-60:])
    expect("no extra charge after duplicate delivery", balance(alice) == start - j1["cost"])

    # 4. Capture/release are idempotent
    uid = sql("SELECT id FROM users WHERE email='alice@example.test'")
    out = in_app(f"from studio.db import tx; from studio import credits\n"
                 f"with tx() as c: print(credits.capture(c, '{uid}', '{j1['id']}', 10), credits.release(c, '{uid}', '{j1['id']}', 10))")
    expect("second capture and a release after capture are both refused", out.endswith("False False"), out[-40:])

    # 5. Abandoned job is reconciled: marked failed and refunded exactly once, even if reconciled twice
    bob_start = balance(bob)
    bob_id = sql("SELECT id FROM users WHERE email='bob@example.test'")
    stuck = sql(
        "WITH j AS (INSERT INTO jobs (user_id, idempotency_key, prompt, cost, status, heartbeat_at, attempts) "
        f"VALUES ('{bob_id}', 'stuck-{uuid.uuid4()}', 'stuck', 10, 'running', now() - interval '1 hour', 1) RETURNING id) "
        "SELECT id FROM j"
    ).splitlines()[0]
    sql(f"UPDATE users SET credits_balance = credits_balance - 10 WHERE id = '{bob_id}'; "
        f"INSERT INTO credit_ledger (user_id, job_id, kind, amount) VALUES ('{bob_id}', '{stuck}', 'reserve', 10)")
    in_app("from studio.reconcile import reconcile_once; reconcile_once(); reconcile_once()")
    status = sql(f"SELECT status FROM jobs WHERE id = '{stuck}'")
    releases = sql(f"SELECT count(*) FROM credit_ledger WHERE job_id = '{stuck}' AND kind = 'release'")
    expect("abandoned job marked failed", status == "failed", status)
    expect("abandoned job refunded exactly once (2 reconcile passes)", releases == "1", releases)
    expect("bob's balance restored", balance(bob) == bob_start, f"{bob_start} -> {balance(bob)}")

    # 6. Admission control: a 4th concurrent job for one user is rejected with Retry-After
    reset_limits()
    codes = []
    for i in range(4):
        st, _ = http("POST", "/api/generate", bob, {"prompt": f"burst {i}"}, {"Idempotency-Key": f"burst-{uuid.uuid4()}"})
        codes.append(st)
    expect("4th active job for one user -> 429", codes[:3] == [202, 202, 202] and codes[3] == 429, str(codes))

    # 7. An insufficient balance must not leave a job or a reserve ledger event.
    reset_limits()
    alice_id = sql("SELECT id FROM users WHERE email='alice@example.test'")
    alice_balance = balance(alice)
    before_jobs = sql(f"SELECT count(*) FROM jobs WHERE user_id = '{alice_id}'")
    before_ledger = sql(f"SELECT count(*) FROM credit_ledger WHERE user_id = '{alice_id}'")
    sql(f"UPDATE users SET credits_balance = 0 WHERE id = '{alice_id}'")
    try:
        rejected, _ = http("POST", "/api/generate", alice, {"prompt": "insufficient"},
                           {"Idempotency-Key": f"insufficient-{uuid.uuid4()}"})
        expect("insufficient credits return 402", rejected == 402, str(rejected))
        after_jobs = sql(f"SELECT count(*) FROM jobs WHERE user_id = '{alice_id}'")
        after_ledger = sql(f"SELECT count(*) FROM credit_ledger WHERE user_id = '{alice_id}'")
        expect("insufficient credits create no job or ledger event",
               before_jobs == after_jobs and before_ledger == after_ledger)
        expect("insufficient credit balance remains unchanged", balance(alice) == 0)
    finally:
        sql(f"UPDATE users SET credits_balance = {alice_balance} WHERE id = '{alice_id}'")

    # 8. Internal Prometheus scrape retains aggregate HTTP/ledger counters across
    # API processes plus one copy of global queue statistics.
    status_metrics = subprocess.run(
        ["docker", "compose", "exec", "-T", "api", "python", "-c",
         "import urllib.request; print(urllib.request.urlopen('http://localhost:8000/metrics', timeout=10).read().decode())"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout
    def counter(name, *tags):
        matches = [line for line in status_metrics.splitlines()
                   if (line.startswith(name + "{") or line.startswith(name + " "))
                   and all(tag in line for tag in tags)]
        return sum(float(line.rsplit(" ",1)[-1]) for line in matches)
    expect("HTTP 202 counter includes five successful POSTs",
           counter("http_requests_total", 'method="POST"', 'route="/api/generate"', 'status="202"') >= 5)
    expect("HTTP 402 and 429 counters include rejected POSTs",
           counter("http_requests_total", 'method="POST"', 'route="/api/generate"', 'status="402"') >= 1
           and counter("http_requests_total", 'method="POST"', 'route="/api/generate"', 'status="429"') >= 1)
    expect("Global queue and worker gauges are exposed once",
           sum(line.startswith("queue_length{") for line in status_metrics.splitlines()) == 1
           and sum(line.startswith("workers_alive{") for line in status_metrics.splitlines()) == 1)

    print(f"\n{len(failures)} failure(s)")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
