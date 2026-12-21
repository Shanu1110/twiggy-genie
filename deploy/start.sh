#!/usr/bin/env bash
set -euo pipefail
case "${DATABASE_URL:-}" in
  postgres://*) export DATABASE_URL="postgresql://${DATABASE_URL#postgres://}" ;;
  postgresql://*|postgresql+psycopg2://*) ;;
  *) echo "A dedicated PostgreSQL DATABASE_URL is required" >&2; exit 1 ;;
esac
export MCP_PUBLIC_ORIGIN="${MCP_PUBLIC_ORIGIN:-${RENDER_EXTERNAL_URL:-}}"
python -m backend.seed
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8231 --no-access-log &
api=$!
env -i PATH="$PATH" HOME="$HOME" HOSTNAME=0.0.0.0 PORT="${PORT:-10000}" \
  NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 node ui/server.js &
ui=$!
trap 'kill "$api" "$ui" 2>/dev/null || true; wait || true' EXIT
trap 'exit 0' TERM INT
wait -n "$api" "$ui"
exit 1
