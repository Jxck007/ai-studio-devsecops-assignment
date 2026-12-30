"""Compare same-runner A/B results, refusing a pass due to dropped accepted work."""
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
def summarize(label):
    p = root / label
    doc = json.loads((p / "k6-realistic-summary.json").read_text())
    m = doc["metrics"]
    def value(name, key):
        metric = m[name]
        return metric.get("values", metric)[key]
    return {
        "p95_generate_ms": value("generate_latency", "p(95)"),
        "median_generate_ms": value("generate_latency", "med"),
        "http_requests": value("http_reqs", "count"),
        "http_failure_rate": value("http_req_failed", "value") if "value" in m["http_req_failed"].get("values", m["http_req_failed"]) else value("http_req_failed", "rate"),
        "jobs_accepted": value("jobs_accepted", "count"),
        "jobs_succeeded": value("jobs_succeeded", "count"),
        "job_end_to_end_p95_seconds": value("job_end_to_end_seconds", "p(95)"),
        "k6_exit_code": int((p / "k6-exit-code.txt").read_text().strip()),
    }

variant = sys.argv[2] if len(sys.argv) > 2 else "candidate"
assert variant in ("candidate", "repeat")
before, after = summarize("baseline"), summarize(variant)
checks = {
    "baseline_workload_finished": before["k6_exit_code"] in (0, 99),
    "baseline_http_failure_under_1_percent": before["http_failure_rate"] < .01,
    "candidate_threshold_passed": after["k6_exit_code"] == 0,
    "candidate_p95_under_500ms": after["p95_generate_ms"] < 500,
    "candidate_improved_vs_baseline": after["p95_generate_ms"] < before["p95_generate_ms"],
    "candidate_http_failure_under_1_percent": after["http_failure_rate"] < .01,
    "accepted_work_not_reduced_over_10_percent": after["jobs_accepted"] >= before["jobs_accepted"] * .9,
}
report = {"before": before, "after": after, "checks": checks}
print(json.dumps(report, indent=2))
(root / ("comparison.json" if variant == "candidate" else "comparison-repeat.json")).write_text(json.dumps(report, indent=2) + "\n")
sys.exit(0 if all(checks.values()) else 1)
