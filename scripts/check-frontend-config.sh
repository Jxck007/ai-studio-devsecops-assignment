#!/usr/bin/env bash
# CI / pre-deploy guard: the production frontend must call the API through the public edge.
# Usage: scripts/check-frontend-config.sh <API_BASE>   (exit 1 = block the release)
set -euo pipefail
api_base=${1:?API_BASE}
if echo "$api_base" | grep -Eiq 'localhost|127\.0\.0\.1|0\.0\.0\.0|://(api|postgres|redis)(:|/)'; then
  echo "BLOCK: API_BASE '$api_base' points to a local/internal host"; exit 1
fi
case "$api_base" in /*|https://*) echo "OK: API_BASE '$api_base'";; *) echo "BLOCK: API_BASE '$api_base' must be a path or https URL"; exit 1;; esac
