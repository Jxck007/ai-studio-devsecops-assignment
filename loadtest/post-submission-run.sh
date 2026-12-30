#!/usr/bin/env bash
# Run from the root of a disposable checkout; both variants execute on one runner.
set -euo pipefail
label=${1:?label}
out=${2:?absolute output path}
profile=${3:?absolute instrumentation path}
mkdir -p "$out"
sampler=""
cpu=""
host=""
cleanup() {
  if [ -n "$sampler" ]; then kill "$sampler" 2>/dev/null || true; wait "$sampler" 2>/dev/null || true; fi
  if [ -n "$cpu" ]; then kill "$cpu" 2>/dev/null || true; wait "$cpu" 2>/dev/null || true; fi
  if [ -n "$host" ]; then kill "$host" 2>/dev/null || true; wait "$host" 2>/dev/null || true; fi
  docker compose logs --no-color edge api worker reconciler > "$out/compose-logs.txt" 2>&1 || true
  docker compose down -v || true  # Disposable synthetic environment ONLY.
}
trap cleanup EXIT

python3 "$profile"
./scripts/gen-env.sh > .env
printf '\nWORKER_REPLICAS=20\nDB_POOL_MAX=30\n' >> .env
{
  date -u
  git rev-parse HEAD
  lscpu
  free -h
  docker version
  docker compose version
} > "$out/environment.txt"
docker compose down -v
docker compose up -d --build
./scripts/smoke-test.sh
docker compose ps > "$out/containers.txt"
# Ephemeral runner only: measure durable WAL flush time without changing commit semantics.
docker compose exec -T postgres psql -U postgres -d studio -c "ALTER SYSTEM SET track_wal_io_timing = on"
docker compose exec -T postgres psql -U postgres -d studio -c "SELECT pg_reload_conf()"
docker compose exec -T postgres psql -U postgres -d studio -At -c "SHOW track_wal_io_timing; SHOW synchronous_commit; SELECT wal_records, wal_bytes, wal_write, wal_sync, wal_write_time, wal_sync_time FROM pg_stat_wal" > "$out/wal-before.txt"
# k6 container uses an unprivileged UID; give only its synthetic output directory write access.
mkdir -p "evidence/$label"
chmod a+w "evidence/$label"
(
  for i in $(seq 1 250); do
    date -u +%FT%TZ
    docker compose exec -T postgres psql -U postgres -d studio -At -c "SELECT usename, state, wait_event_type, wait_event, count(*) FROM pg_stat_activity WHERE datname='studio' GROUP BY 1,2,3,4 ORDER BY 1,2,3,4" || true
    docker compose exec -T postgres psql -U postgres -d studio -At -c "SELECT 'WAL', wal_records, wal_bytes, wal_write, wal_sync, wal_write_time, wal_sync_time FROM pg_stat_wal" || true
    sleep 1
  done
) > "$out/postgres-waits.txt" 2>&1 &
sampler=$!
# Continuous 1s-ish sampling, not exact burst profiling.
docker stats --format '{{.Name}} {{.CPUPerc}} {{.MemUsage}}' > "$out/container-stats.txt" 2>&1 &
cpu=$!
vmstat 1 > "$out/host-cpu.txt" 2>&1 &
host=$!
set +e
./loadtest/run.sh "$label" 4m realistic.js 2>&1 | tee "$out/k6-console.txt"
status=${PIPESTATUS[0]}
set -e
echo "$status" > "$out/k6-exit-code.txt"
cp "evidence/$label/"* "$out/"
docker compose exec -T api python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:8000/metrics', timeout=10).read().decode())" > "$out/api-metrics.txt"
grep '^review_db_' "$out/api-metrics.txt" || true
docker compose exec -T postgres psql -U postgres -d studio -At -c "SHOW track_wal_io_timing; SHOW synchronous_commit; SELECT wal_records, wal_bytes, wal_write, wal_sync, wal_write_time, wal_sync_time FROM pg_stat_wal" > "$out/wal-after.txt"
test -s "$out/k6-realistic-summary.json"
