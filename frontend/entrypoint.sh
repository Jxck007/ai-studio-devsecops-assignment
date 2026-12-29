#!/bin/sh
# Renders the public runtime config and refuses to start a production frontend that points at
# an API the user's browser cannot reach (root cause of the Friday incident: http://localhost:8000/api).
set -eu
: "${API_BASE:?API_BASE must be set}"
APP_ENV="${APP_ENV:-production}"

case "$API_BASE" in
  /*) ;;                       # same-origin path behind the edge, e.g. /api (preferred)
  https://*) ;;                # absolute public HTTPS URL
  *)
    if [ "$APP_ENV" = "production" ] && [ "${ALLOW_UNSAFE_API_BASE:-0}" != "1" ]; then
      echo "{\"level\":\"error\",\"service\":\"frontend\",\"msg\":\"refusing to start: API_BASE must be a same-origin path or https URL in production\",\"api_base\":\"$API_BASE\"}" >&2
      exit 1
    fi ;;
esac
if echo "$API_BASE" | grep -Eiq 'localhost|127\.0\.0\.1|0\.0\.0\.0|://(api|postgres|redis)(:|/)'; then
  if [ "$APP_ENV" = "production" ] && [ "${ALLOW_UNSAFE_API_BASE:-0}" != "1" ]; then
    echo "{\"level\":\"error\",\"service\":\"frontend\",\"msg\":\"refusing to start: API_BASE points to a local or internal host\",\"api_base\":\"$API_BASE\"}" >&2
    exit 1
  fi
fi

envsubst '${API_BASE}' < /etc/frontend/config.js.template > /usr/share/nginx/html/config.js
echo "{\"level\":\"info\",\"service\":\"frontend\",\"msg\":\"config rendered\",\"api_base\":\"$API_BASE\",\"app_env\":\"$APP_ENV\"}"
exec nginx -g 'daemon off;'
