"""Synthetic user journey, every PROBE_INTERVAL seconds:
  1. GET the public frontend and its runtime config (/config.js) through the edge,
  2. read apiBase exactly as the browser does,
  3. call {apiBase}/health/ready resolved against the frontend origin, as a browser would.
If the frontend was deployed with apiBase=http://localhost:8000/api (the page-1 incident),
step 3 fails, because from any real user's machine localhost is not our API.
Exports synthetic_journey_success{step} and synthetic_journey_duration_seconds on :9101."""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from prometheus_client import Gauge, start_http_server

ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://edge")
INTERVAL = float(os.getenv("PROBE_INTERVAL", "15"))
TOKEN = os.getenv("PROBE_TOKEN", "")

SUCCESS = Gauge("synthetic_journey_success", "1 if the last synthetic journey passed", ["step"])
DURATION = Gauge("synthetic_journey_duration_seconds", "Duration of the last synthetic journey")
LAST_RUN = Gauge("synthetic_journey_last_run_timestamp_seconds", "When the probe last ran")
STEPS = ("frontend", "config", "api")


def fetch(url: str, headers: dict | None = None, timeout: float = 5.0) -> str:
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "synthetic-probe/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode()


def run_once() -> str | None:
    """Returns the failed step name, or None on success."""
    try:
        fetch(ORIGIN + "/")
    except Exception:
        return "frontend"
    try:
        cfg = fetch(ORIGIN + "/config.js")
        m = re.search(r'apiBase:\s*"([^"]*)"', cfg)
        api_base = m.group(1) if m else ""
        if not api_base:
            return "config"
    except Exception:
        return "config"
    url = urllib.parse.urljoin(ORIGIN + "/", api_base.rstrip("/") + "/health/ready")
    try:
        body = fetch(url, {"User-Agent": "synthetic-probe/1.0", "Authorization": f"Bearer {TOKEN}"})
        if json.loads(body).get("status") != "ok":
            return "api"
    except Exception:
        return "api"
    return None


def main() -> None:
    start_http_server(9101)
    while True:
        t0 = time.time()
        failed = run_once()
        DURATION.set(time.time() - t0)
        LAST_RUN.set(time.time())
        for s in STEPS:
            SUCCESS.labels(s).set(0 if failed == s else 1)
        print(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "service": "synthetic",
                          "result": "fail" if failed else "pass", "failed_step": failed}), flush=True)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
