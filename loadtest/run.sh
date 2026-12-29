#!/usr/bin/env bash
# Runs the k6 test inside the compose network and stores the summary in evidence/<label>/.
# Usage: ./loadtest/run.sh before|after [duration]
set -euo pipefail
cd "$(dirname "$0")/.."
label=${1:?label}; duration=${2:-2m}; script=${3:-generate.js}
set -a; . ./.env; set +a
mkdir -p "evidence/$label"
docker run --rm --network studio_app \
  -e BASE_URL=http://edge -e DURATION="$duration" -e LOADTEST_TOKEN_SEED="$LOADTEST_TOKEN_SEED" \
  -v "$PWD/loadtest:/scripts:ro" -v "$PWD/evidence/$label:/out" \
  grafana/k6:0.55.0 run --summary-export /out/k6-${script%.js}-summary.json /scripts/"$script" \
  | tee "evidence/$label/k6-${script%.js}.txt"
