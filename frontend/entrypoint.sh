#!/bin/sh
set -eu
envsubst < /etc/frontend/config.js.template > /usr/share/nginx/html/config.js
exec nginx -g 'daemon off;'
