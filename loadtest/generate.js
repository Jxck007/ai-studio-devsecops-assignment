// k6 load test: 50 concurrent (fictional) users each creating generation jobs.
// Run: ./loadtest/run.sh <label>
import http from "k6/http";
import crypto from "k6/crypto";
import { check, sleep } from "k6";
import { Counter, Trend } from "k6/metrics";
import exec from "k6/execution";

const BASE = __ENV.BASE_URL || "http://edge";
const SEED = __ENV.LOADTEST_TOKEN_SEED;
const DURATION = __ENV.DURATION || "2m";

const accepted = new Counter("jobs_accepted");
const rejected = new Counter("jobs_rejected");
const createLatency = new Trend("generate_latency", true);

export const options = {
  scenarios: {
    creators: { executor: "constant-vus", vus: 50, duration: DURATION },
  },
  thresholds: {
    http_req_failed: ["rate<0.01"],
    generate_latency: ["p(95)<500"],
  },
  summaryTrendStats: ["avg", "min", "med", "p(90)", "p(95)", "p(99)", "max"],
};

function tokenFor(i) {
  return "lt_" + crypto.hmac("sha256", SEED, String(i), "hex").slice(0, 32);
}

export default function () {
  const vu = exec.vu.idInTest - 1; // 0..49, one fictional user per VU
  const headers = {
    Authorization: `Bearer ${tokenFor(vu)}`,
    "Content-Type": "application/json",
    "Idempotency-Key": `lt-${vu}-${exec.vu.iterationInScenario}-${Date.now()}`,
  };
  const res = http.post(`${BASE}/api/generate`, JSON.stringify({ prompt: "load test ad (fictional)" }), {
    headers,
    tags: { name: "POST /api/generate" },
  });
  createLatency.add(res.timings.duration);
  if (res.status === 202) accepted.add(1); else rejected.add(1);
  check(res, { "job accepted (202)": (r) => r.status === 202 });

  if (res.status === 202) {
    const id = res.json("id");
    const s = http.get(`${BASE}/api/jobs/${id}`, { headers, tags: { name: "GET /api/jobs/{id}" } });
    check(s, { "status readable": (r) => r.status === 200 });
  }
  sleep(1);
}
