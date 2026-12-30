#!/bin/sh
# Run regular Uvicorn worker processes; this script runs once in the API container.
set -eu
processes=${API_PROCESSES:-2}
budget=${DB_POOL_MAX:-10}
case "$processes:$budget" in
  *[!0-9:]*) echo "API process count and DB budget must be integers" >&2; exit 1 ;;
esac
if [ "$processes" -lt 1 ] || [ "$processes" -gt 8 ] || [ "$budget" -lt "$processes" ]; then
  echo "API_PROCESSES must be 1..8 and DB_POOL_MAX must cover every process" >&2
  exit 1
fi
export API_PROCESSES="$processes"
unset PROMETHEUS_MULTIPROC_DIR
if [ "$processes" -gt 1 ]; then
  # Fixed private directory, initialized before any worker imports metrics.
  # Counters/histograms survive worker restart and reset on container startup.
  umask 077
  mkdir -p /tmp/studio-api-metrics
  rm -f /tmp/studio-api-metrics/*.db
  export PROMETHEUS_MULTIPROC_DIR=/tmp/studio-api-metrics
fi
exec uvicorn studio.api:app --host 0.0.0.0 --port 8000 --workers "$processes"
