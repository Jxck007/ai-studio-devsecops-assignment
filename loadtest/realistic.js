// k6: 50 concurrent (fictional) users behaving like the real frontend:
// create a job, poll its status every 5 s until it finishes, and on 429/503 wait Retry-After.
// Run: ./loadtest/run.sh <label> <duration> realistic.js
import http from "k6/http";
import crypto from "k6/crypto";
import { check, sleep } from "k6";
import { Counter, Trend } from "k6/metrics";
import exec from "k6/execution";

const BASE = __ENV.BASE_URL || "http://edge";
const SEED = __ENV.LOADTEST_TOKEN_SEED;

const accepted = new Counter("jobs_accepted");
const throttled = new Counter("jobs_throttled");
const succeeded = new Counter("jobs_succeeded");
const failed = new Counter("jobs_failed");
const endToEnd = new Trend("job_end_to_end_seconds");
const createLatency = new Trend("generate_latency", true);

export const options = {
  scenarios: { users: { executor: "constant-vus", vus: 50, duration: __ENV.DURATION || "4m", gracefulStop: "0s" } },
  thresholds: {
    // 429 with Retry-After is expected back-pressure, so only 5xx count as failures here.
    "http_req_failed{expected:no}": ["rate<0.01"],
    generate_latency: ["p(95)<500"],
  },
  summaryTrendStats: ["avg", "min", "med", "p(90)", "p(95)", "p(99)", "max"],
};

http.setResponseCallback(http.expectedStatuses({ min: 200, max: 299 }, 429, 404));

const tokenFor = (i) => "lt_" + crypto.hmac("sha256", SEED, String(i), "hex").slice(0, 32);

export default function () {
  const vu = exec.vu.idInTest - 1;
  const headers = {
    Authorization: `Bearer ${tokenFor(vu)}`,
    "Content-Type": "application/json",
    "Idempotency-Key": `rl-${vu}-${exec.vu.iterationInScenario}-${Date.now()}`,
  };
  const res = http.post(`${BASE}/api/generate`, JSON.stringify({ prompt: "load test ad (fictional)" }),
    { headers, tags: { name: "POST /api/generate", expected: "no" } });
  createLatency.add(res.timings.duration);
  if (res.status === 429 || res.status === 503) {
    throttled.add(1);
    sleep(Number(res.headers["Retry-After"] || 5));
    return;
  }
  check(res, { "job accepted (202)": (r) => r.status === 202 });
  if (res.status !== 202) { sleep(1); return; }
  const id = res.json("id");
  accepted.add(1);
  const t0 = Date.now();
  for (;;) {
    sleep(5);
    const s = http.get(`${BASE}/api/jobs/${id}`, { headers, tags: { name: "GET /api/jobs/{id}", expected: "no" } });
    if (s.status !== 200) continue;
    const st = s.json("status");
    if (st === "succeeded" || st === "failed") {
      (st === "succeeded" ? succeeded : failed).add(1);
      endToEnd.add((Date.now() - t0) / 1000);
      return;
    }
  }
}
