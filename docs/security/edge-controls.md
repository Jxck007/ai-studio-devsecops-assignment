# Edge, bot and scraping controls

## What runs in this repository
The edge is nginx (`edge/nginx.conf`), the only service published to the network (port 8080).

| Control | Setting | Purpose |
|---|---|---|
| Per-IP rate limit | 50 r/s, burst 100, on `/api/` | Stops floods from one address without hurting offices that share an IP |
| Per-token rate limit | 5 r/s, burst 10 (2 for `/api/admin/`) | Stops one account from bulk-extracting data |
| App rate limits (Redis) | 5 r/s per user, 20 auth failures per IP per 5 min | Defence in depth if the edge is bypassed or misconfigured |
| Admission control | 3 active jobs per user, global queue cap 500 | Stops one user from exhausting paid compute |
| Bot user-agent filter | blocks empty UA, scrapy, python-requests, Go-http-client, curl, wget on `/api/` | Removes lazy scripts only |
| Internal paths | `/metrics`, `/health/live` return 404 at the edge | Ops data not public |
| Security headers | CSP, X-Frame-Options DENY, nosniff, Referrer-Policy, Permissions-Policy | Browser-side hardening |
| `server_tokens off` | | No version disclosure |

## Production mapping to Cloudflare (free plan)
| Local control | Cloudflare equivalent |
|---|---|
| Per-IP limit | Rate limiting rule on `/api/*` (free plan allows one rule; paid plans allow keying by header/token) |
| Bot UA filter | Bot Fight Mode, plus a WAF custom rule `cf.client.bot` / user-agent expression |
| Abuse on signup / generate | Turnstile on sign-up and on the first generate of a session |
| Managed rules | Cloudflare Free Managed Ruleset (OWASP-style protections) |
| TLS / HSTS | Full (strict) TLS to origin, HSTS enabled, "Always use HTTPS" |
| Origin protection | Origin accepts traffic only from Cloudflare IP ranges (or Cloudflare Tunnel, no public origin IP) |

I did not configure a live Cloudflare zone: that needs a real domain, and the brief allows free tiers only.
The table above is the plan; the nginx edge is the tested stand-in.

## Controlled scraping test (own demo only)
`scripts/security/run_checks.py` (check F-05) sends 300 requests as fast as possible with one valid token
to `GET /api/jobs/{id}`.

| | Result |
|---|---|
| Before (baseline) | 300 of 300 returned 200 in 1.5 s, so bulk extraction was unlimited |
| After | 6 returned 200, 294 returned 429 in 0.3 s; `rate_limited_total` rose and `AbnormalRequestVolume` alerts if it continues for 2 min |

## What these controls cannot stop
- **A patient scraper** that stays under 5 r/s per token and rotates tokens/IPs. Rate limits only raise the cost.
  Mitigations: per-account daily quotas, anomaly detection on access patterns, watermarking generated content.
- **A real browser agent** (Playwright, an AI browser agent) with a real user's login. It looks exactly like the
  user and can read whatever that user can read. The right defence is authorization: the agent can only see
  that user's own data (F-01, F-04 fixes), and nothing secret is ever sent to the browser (F-03 fix).
- **User-agent spoofing.** The UA filter is a weak signal and is documented as such.
- **Distributed attacks** from many IPs. Needs Cloudflare-scale IP reputation and DDoS protection.
- **Insiders or a stolen admin token.** Needs short-lived tokens, MFA on the admin UI and alerting on admin
  activity (`ForbiddenAdminAccess` covers denied attempts; successful admin actions should also be logged).

## Answer to the brief's question
*If an AI browser agent or an unauthorized user interacts with a web application, how would you determine what
they can see, access and extract, and what controls reduce that risk?*

1. **See:** everything shipped to the browser is public. I listed the bundle and runtime config and searched it
   for secrets, internal hosts and business rules (F-03). After the fix, only `apiBase` is public.
2. **Access:** I mapped every route and role (`docs/security/attack-surface.md`) and tested each one with a
   second user's token and a lower role (F-01, F-02), then confirmed the database itself enforces tenant
   isolation even if the API has a bug (F-04 with RLS).
3. **Extract:** I measured how fast one client can pull data (F-05) and how fast it can guess tokens (F-06),
   before and after limits.
4. **Reduce:** authorization in two layers (API + RLS), nothing secret in the client, rate limits at edge and
   app, admission control for paid compute, and alerts that tell a human when someone pushes on those limits.
