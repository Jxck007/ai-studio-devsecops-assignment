#!/usr/bin/env bash
# Roll a component back to a known-good image tag (default: the last successful deploy).
# Usage: scripts/rollback.sh frontend|app [tag]
set -euo pipefail
cd "$(dirname "$0")/.."
component=${1:?frontend|app}
tag=${2:-$(cat .deploy-state/"$component" 2>/dev/null || echo latest)}
# Restore the runtime config of the last good release (a bad API_BASE is config, not code).
if [ -f ".deploy-state/$component.env" ]; then set -a; . ".deploy-state/$component.env"; set +a; fi
if [ "$component" = frontend ]; then var=FRONTEND_TAG; services="frontend"; else var=APP_TAG; services="api worker reconciler"; fi
echo "{\"service\":\"deploy\",\"msg\":\"rollback\",\"component\":\"$component\",\"tag\":\"$tag\"}"
env "$var=$tag" docker compose up -d --no-build $services
./scripts/smoke-test.sh
