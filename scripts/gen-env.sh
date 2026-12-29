#!/usr/bin/env bash
# Prints a ready-to-use .env with fresh random secrets. Usage: ./scripts/gen-env.sh > .env
set -euo pipefail
rnd() { openssl rand -hex 24; }
cat <<EOF
POSTGRES_PASSWORD=$(rnd)
APP_DB_PASSWORD=$(rnd)
WORKER_DB_PASSWORD=$(rnd)
GRAFANA_ADMIN_PASSWORD=$(rnd)
ALICE_TOKEN=tok_$(rnd)
BOB_TOKEN=tok_$(rnd)
ADMIN_TOKEN=tok_$(rnd)
PROBE_TOKEN=tok_$(rnd)
LOADTEST_TOKEN_SEED=$(rnd)
APP_ENV=production
API_BASE=/api
SIM_MIN_SECONDS=30
SIM_MAX_SECONDS=90
SIM_FAIL_RATE=0.05
EOF
