#!/usr/bin/env bash
# Infrastructure checks: exposed ports, container users, frontend API_BASE guard.
# Usage: scripts/security/infra_checks.sh <label>   -> evidence/<label>/infra-checks.md
set -uo pipefail
cd "$(dirname "$0")/../.."
label=${1:?label}; out=evidence/$label/infra-checks.md; mkdir -p "evidence/$label"
{
echo "# Infrastructure checks ($label)"; echo; echo "Run at $(date -u '+%Y-%m-%d %H:%M:%S UTC')."; echo
echo "## Published ports (host side)"; echo '```'
docker compose ps --format '{{.Service}}\t{{.Ports}}' | grep -E '0\.0\.0\.0|127\.0\.0\.1|::' | sort -u
echo '```'; echo
echo "## Container user (uid) for app services"; echo '```'
for s in api worker reconciler; do printf '%s: uid=' "$s"; docker compose exec -T "$s" id -u | head -1; done
echo '```'; echo
echo "## Frontend start-up guard"; echo '```'
for v in "/api" "http://localhost:8000/api" "http://api:8000/api"; do
  docker run --rm -e API_BASE="$v" -e APP_ENV=production --entrypoint sh studio/frontend:latest \
    -c 'timeout 3 /entrypoint.sh >/tmp/o 2>&1; rc=$?; cat /tmp/o | head -1; echo "exit=$rc"' 2>&1 | tr '\n' ' '
  echo " <- API_BASE=$v"
done
echo '```'
echo; echo "exit=0 or exit=124: nginx started and was stopped by the 3 s test timeout. exit=1: the guard refused to start."
} > "$out"
cat "$out"
