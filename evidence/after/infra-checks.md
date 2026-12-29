# Infrastructure checks (after)

Run at 2026-12-29 19:38:32 UTC.

## Published ports (host side)
```
alertmanager	127.0.0.1:9093->9093/tcp
edge	0.0.0.0:8080->80/tcp
grafana	127.0.0.1:3000->3000/tcp
prometheus	127.0.0.1:9090->9090/tcp
```

## Container user (uid) for app services
```
api: uid=10001
worker: uid=10001
reconciler: uid=10001
```

## Frontend start-up guard
```
{"level":"info","service":"frontend","msg":"config rendered","api_base":"/api","app_env":"production"} exit=0  <- API_BASE=/api
{"level":"error","service":"frontend","msg":"refusing to start: API_BASE must be a same-origin path or https URL in production","api_base":"http://localhost:8000/api"} exit=1  <- API_BASE=http://localhost:8000/api
{"level":"error","service":"frontend","msg":"refusing to start: API_BASE must be a same-origin path or https URL in production","api_base":"http://api:8000/api"} exit=1  <- API_BASE=http://api:8000/api
```

exit=0 or exit=124: nginx started and was stopped by the 3 s test timeout. exit=1: the guard refused to start.
