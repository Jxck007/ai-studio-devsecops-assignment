#!/usr/bin/env bash
# Deploy a new version of one component with a post-deploy smoke test and automatic rollback.
# Usage: scripts/deploy.sh frontend|app [tag]
#   1. pre-flight config guard   2. build image with a version tag   3. remember the running tag
#   4. roll out   5. smoke test the real user journey through the edge   6. roll back on failure
set -euo pipefail
cd "$(dirname "$0")/.."
component=${1:?frontend|app}; tag=${2:-$(git rev-parse --short HEAD)}
caller_api_base=${API_BASE-}            # a value passed on the command line wins over .env
set -a; . ./.env; set +a
[ -n "$caller_api_base" ] && export API_BASE="$caller_api_base"
state=.deploy-state; mkdir -p "$state"

log() { printf '{"ts":"%s","service":"deploy","component":"%s","tag":"%s","msg":"%s"}\n' "$(date -u +%FT%TZ)" "$component" "$tag" "$1"; }

if [ "$component" = frontend ]; then
  ./scripts/check-frontend-config.sh "${API_BASE:-/api}" || { log "pre-flight config guard failed, aborting"; exit 1; }
  var=FRONTEND_TAG; services="frontend"; ctx=frontend; image=studio/frontend
else
  var=APP_TAG; services="api worker reconciler"; ctx=app; image=studio/app
fi

previous=$(cat "$state/$component" 2>/dev/null || echo latest)
log "building $image:$tag (previous: $previous)"
docker build -q -t "$image:$tag" "$ctx" >/dev/null

log "rolling out"
env "$var=$tag" docker compose up -d --no-build $services

log "smoke test"
if ./scripts/smoke-test.sh; then
  echo "$tag" > "$state/$component"
  # Runtime config is part of the release: remember it so a rollback restores it too.
  [ "$component" = frontend ] && echo "API_BASE=${API_BASE:-/api}" > "$state/$component.env"
  log "deploy succeeded"
else
  log "smoke test failed, rolling back to $previous"
  ./scripts/rollback.sh "$component" "$previous"
  exit 1
fi
