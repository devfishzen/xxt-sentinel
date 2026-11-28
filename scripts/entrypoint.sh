#!/bin/sh
set -eu

umask 077

# Uvicorn's proxy-header trust list. Keep this to the local reverse proxy by
# default; override only if your proxy is on another container/host.
FORWARDED_IPS="${XXT_FORWARDED_IPS:-127.0.0.1}"

exec uvicorn app.main:app \
  --host "${XXT_BIND:-0.0.0.0}" \
  --port "${XXT_PORT:-8080}" \
  --workers 1 \
  --proxy-headers \
  --forwarded-allow-ips "${FORWARDED_IPS}" \
  --no-server-header
