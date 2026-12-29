# Security test methodology

Scope: only the local demo stack in this repository, with synthetic users (`*@example.test`) and fictional
data. No EDXSO, Conversely or third-party system was scanned or tested.

1. **Baseline first.** The first commit (`Baseline: ...`) was tested as-is and its results saved in
   `evidence/before/` so every fix has before/after evidence.
2. **Attack surface.** Listed routes, roles, data stores and network exposure (`attack-surface.md`).
3. **Automated checks.** `scripts/security/run_checks.py` (authz, IDOR, bundle contents, DB roles and RLS,
   scraping, token guessing, headers, version disclosure) and `scripts/security/infra_checks.sh`
   (ports, container users, API_BASE guard). The same script runs in CI, so fixed findings stay fixed.
4. **Supply chain.** gitleaks (full git history), pip-audit, Bandit, and Trivy for images in CI.
5. **Fix, then retest** with the same scripts (`evidence/after/`). Each finding has an owner, severity and
   retest result in `findings-register.md`.

Tools: Python standard library HTTP client, psql, gitleaks 8.21, pip-audit 2.x, Bandit 1.8, Trivy 0.58, k6 0.55.
