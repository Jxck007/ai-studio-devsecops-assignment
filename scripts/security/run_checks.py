#!/usr/bin/env python3
"""Repeatable security checks against OUR OWN local demo stack only (default http://localhost:8080).
Never point this at systems you do not own or have written permission to test.

Usage:  python3 scripts/security/run_checks.py --label before|after
Writes evidence/<label>/security-checks.{json,md}. Reads tokens from .env (never printed).
"""
import argparse
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_env() -> dict:
    env = {}
    for line in (ROOT / ".env").read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def http(method, url, token=None, body=None, headers=None, timeout=10):
    h = {"User-Agent": "security-check/1.0", **(headers or {})}
    if token:
        h["Authorization"] = f"Bearer {token}"
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode()


def psql(sql: str) -> str:
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "postgres", "-d", "studio", "-tA", "-c", sql],
        cwd=ROOT, capture_output=True, text=True,
    )
    return (out.stdout + out.stderr).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--base", default="http://localhost:8080")
    args = ap.parse_args()
    env = load_env()
    B = args.base
    # Start from a clean limiter state so earlier runs do not affect this one.
    subprocess.run(["docker", "compose", "exec", "-T", "redis", "sh", "-c",
                    "redis-cli --scan --pattern 'rl:*' | xargs -r redis-cli del"],
                   cwd=ROOT, capture_output=True)
    alice, bob, admin = env["ALICE_TOKEN"], env["BOB_TOKEN"], env["ADMIN_TOKEN"]
    results = []

    def record(fid, title, passed, evidence):
        results.append({"id": fid, "check": title, "result": "PASS" if passed else "FAIL", "evidence": evidence})
        print(f"[{'PASS' if passed else 'FAIL'}] {fid} {title}: {evidence}")

    # Alice creates a job that holds "private" prompt text.
    st, _, body = http("POST", f"{B}/api/generate", alice, {"prompt": "PRIVATE: alice launch plan (fictional)"},
                       {"Idempotency-Key": f"sec-{uuid.uuid4()}"})
    alice_job = json.loads(body)["id"] if st in (200, 202) else None

    # F-01 IDOR: Bob reads Alice's job by id
    st, _, body = http("GET", f"{B}/api/jobs/{alice_job}", bob)
    leaked = st == 200 and "PRIVATE" in body
    record("F-01", "Cross-user job access (IDOR) on GET /api/jobs/{id}", not leaked,
           f"bob -> alice's job: HTTP {st}" + (" and response contains alice's prompt" if leaked else ""))

    # F-02 Broken function-level authorization on admin endpoint
    st, _, body = http("GET", f"{B}/api/admin/users", alice)
    n = len(json.loads(body)) if st == 200 else 0
    record("F-02", "Non-admin can call GET /api/admin/users", st in (401, 403),
           f"alice (role=user): HTTP {st}" + (f", {n} user records returned" if st == 200 else ""))
    st_admin, _, _ = http("GET", f"{B}/api/admin/users", admin)
    record("F-02b", "Admin can still call admin endpoint", st_admin == 200, f"admin: HTTP {st_admin}")

    # F-03 Secrets / internal endpoints / proprietary logic in frontend bundle
    bundle = ""
    for path in ("/", "/config.js", "/app.js"):
        _, _, b = http("GET", f"{B}{path}")
        bundle += b
    patterns = {
        "internal hostname": r"http://(api|postgres|redis)(:\d+)?",
        "localhost endpoint": r"localhost:\d+",
        "debug/secret key": r"(dbg-[0-9a-f]+|debugKey|(secret|apiKey|api_key)\s*[:=]|tok_[0-9a-f]{8,})",
        "proprietary prompt / business rule": r"(promptTemplate|Hidden scoring rule)",
    }
    hits = {k: sorted(set(m.group(0) for m in re.finditer(p, bundle))) for k, p in patterns.items()}
    hits = {k: v for k, v in hits.items() if v}
    record("F-03", "Frontend bundle exposes secrets, internal endpoints or business rules", not hits,
           json.dumps(hits) if hits else "no matches in /, /config.js, /app.js")

    # F-04 Database: RLS enabled and app role is least-privilege
    rls = psql("SELECT relname||'='||relrowsecurity FROM pg_class WHERE relname IN ('jobs','credit_ledger','users') ORDER BY 1")
    api_url = subprocess.run(["docker", "compose", "exec", "-T", "api", "printenv", "DATABASE_URL"],
                             cwd=ROOT, capture_output=True, text=True).stdout.strip()
    db_user = re.sub(r"^postgresql://([^:]+):.*$", r"\1", api_url)
    role = psql(f"SELECT rolname||' super='||rolsuper||' bypassrls='||rolbypassrls FROM pg_roles WHERE rolname='{db_user}'")
    rls_on = "jobs=t" in rls and "credit_ledger=t" in rls
    least = "super=false" in role and "bypassrls=false" in role
    record("F-04", "DB: RLS on tenant tables and API uses a non-superuser role", rls_on and least,
           f"RLS: {rls.replace(chr(10), ', ')}; API connects as: {role}")

    # F-04b Cross-tenant read directly in the DB as the API role with bob's tenant context
    if least:
        bob_id = psql("SELECT id FROM users WHERE email='bob@example.test'")
        q = (f"SET ROLE {db_user}; SELECT set_config('app.user_id','{bob_id}',false); "
             f"SELECT count(*) FROM jobs WHERE id='{alice_job}';")
        out = psql(q).splitlines()[-1]
        record("F-04b", "DB-level isolation: API role with bob's context cannot see alice's job", out.strip() == "0",
               f"rows visible: {out.strip()}")

    # F-07 Security headers on the public frontend
    _, hdrs, _ = http("GET", f"{B}/")
    hdrs = {k.lower(): v for k, v in hdrs.items()}
    want = ["content-security-policy", "x-frame-options", "x-content-type-options", "referrer-policy"]
    missing = [h for h in want if h not in hdrs]
    record("F-07", "Security headers on frontend", not missing,
           "missing: " + ", ".join(missing) if missing else "all present")

    # F-08 Server version disclosure
    server = hdrs.get("server", "")
    record("F-08", "Server version not disclosed", not re.search(r"\d", server), f"Server: {server or '(none)'}")

    # F-05 Scraping / high-rate access: 300 requests as fast as possible from one client
    codes = {}
    t0 = time.time()
    for _ in range(300):
        st, _, _ = http("GET", f"{B}/api/jobs/{alice_job}", alice)
        codes[st] = codes.get(st, 0) + 1
    dt = time.time() - t0
    record("F-05", "High-rate automated access is throttled", codes.get(429, 0) > 0,
           f"300 requests in {dt:.1f}s -> status counts {codes}")

    # F-06 Token guessing
    codes = {}
    for i in range(60):
        st, _, _ = http("GET", f"{B}/api/me", f"guess-{i}")
        codes[st] = codes.get(st, 0) + 1
    record("F-06", "Repeated bad tokens are throttled", codes.get(429, 0) > 0, f"60 bad tokens -> {codes}")

    out_dir = ROOT / "evidence" / args.label
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
    (out_dir / "security-checks.json").write_text(json.dumps({"run_at": stamp, "results": results}, indent=2))
    md = [f"# Security checks ({args.label})", "", f"Run at {stamp} against the local demo stack ({B}).", "",
          "| ID | Check | Result | Evidence |", "|---|---|---|---|"]
    md += [f"| {r['id']} | {r['check']} | {r['result']} | {r['evidence'].replace('|', '/')} |" for r in results]
    (out_dir / "security-checks.md").write_text("\n".join(md) + "\n")


if __name__ == "__main__":
    main()
