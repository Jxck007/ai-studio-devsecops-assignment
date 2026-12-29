# Attack surface map

| Surface | Exposure | Auth | Roles | Data touched | Notes |
|---|---|---|---|---|---|
| `GET /`, `/app.js`, `/config.js` | Public via edge | none | anyone | none | Assume fully readable; only `apiBase` in config |
| `POST /api/generate` | Public via edge | Bearer token | user, admin | jobs, credit_ledger, users.credits_balance | Idempotency-Key, admission control, per-user rate limit |
| `GET /api/jobs/{id}` | Public via edge | Bearer token | owner only | jobs | Ownership + RLS, 404 for others |
| `GET /api/me` | Public via edge | Bearer token | self | users | Own row only (RLS) |
| `GET /api/admin/users` | Public via edge (stricter limit) | Bearer token | admin | users | Denials audited + alerted |
| `GET /api/health/ready` | Public via edge | none | anyone | none | Returns only ok/fail and worker count |
| `GET /metrics`, `/health/live` | Internal only | none | Prometheus | aggregates | Blocked at edge (404) |
| Postgres :5432 | `data` network only | password per role | app_api, app_worker, postgres (admin) | all | Not published to host |
| Redis :6379 | `data` network only | none (private network) | api, workers | job ids, limiter counters | No PII; add ACL/password if network is shared |
| Prometheus, Alertmanager, Grafana | 127.0.0.1 only | Grafana admin password | operators | metrics, alerts | Remote access via VPN/SSH tunnel |
| GitHub repository / Actions | Public repo | GitHub | maintainers | code, CI logs | gitleaks on full history; no secrets in repo |

Third-party integrations in production (not in this demo): video model API, payment provider, email/WhatsApp
notifications, object storage for generated videos (should be private buckets with signed, short-lived URLs).
