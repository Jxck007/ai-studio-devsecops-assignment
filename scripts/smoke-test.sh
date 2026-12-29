#!/usr/bin/env bash
# Post-deploy smoke test of the real user path: frontend -> config.js -> apiBase -> API ready.
set -euo pipefail
base=${BASE_URL:-http://localhost:8080}
for i in $(seq 1 20); do
  cfg=$(curl -fsS -A smoke-test/1.0 "$base/config.js" 2>/dev/null || true)
  api=$(printf '%s' "$cfg" | sed -n 's/.*apiBase: *"\([^"]*\)".*/\1/p')
  case "$api" in /*) url="$base$api/health/ready";; *) url="$api/health/ready";; esac
  if [ -n "$api" ] && curl -fsS -A smoke-test/1.0 --max-time 5 "$url" | grep -q '"status":"ok"'; then
    echo "smoke test passed (apiBase=$api)"; exit 0
  fi
  sleep 3
done
echo "smoke test FAILED (apiBase=${api:-unset})"; exit 1
