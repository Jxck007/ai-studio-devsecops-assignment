# AI use disclosure

The brief allows AI tools if their use is disclosed. This is how I used them.

| Tool | Used for | What I checked |
|---|---|---|
| Claude (Anthropic), working as an agent in a cloud Linux sandbox | Drafting most of the application code, Docker Compose stack, monitoring config, CI workflow, test scripts and documentation; running the stack, the k6 load tests, the security checks, the scanners and the incident drill; writing the diagram sources | I directed the scope and design choices, and reviewed the code, the findings and the reports before submitting |
| [Archify](https://github.com/tt-a1i/archify) 3.5 (open-source diagram tool, not AI itself) | Rendering the two architecture diagrams from the JSON sources in `docs/diagrams/archify/`, validating them and exporting SVG/PNG | Every box and arrow was checked against `docker-compose.yml` and the code |

How the results were produced:
- Every number in this repository (load-test results, security-check results, scan results, alert timing)
  comes from actually running the scripts in this repository against the local stack. The raw outputs are in
  `evidence/before` and `evidence/after`, so they can be re-run and checked.
- Nothing was tested against EDXSO, Conversely or any third-party system. All users and data are synthetic
  (`*@example.test`) and the incident is the fictional one from the brief.
- Where something is not finished or did not meet a target, the docs say so (for example the p95 latency of
  the first burst of 50 job submissions in `docs/loadtest-report.md`, and the remaining HIGH findings in the
  frontend image in `docs/security/findings-register.md`).
