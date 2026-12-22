#!/usr/bin/env bash
set -euo pipefail
case "${DATABASE_URL:-}" in
  postgres://*) export DATABASE_URL="postgresql://${DATABASE_URL#postgres://}" ;;
  postgresql://*|postgresql+psycopg2://*) ;;
  *) echo "A dedicated PostgreSQL DATABASE_URL is required" >&2; exit 1 ;;
esac
export MCP_PUBLIC_ORIGIN="${MCP_PUBLIC_ORIGIN:-${RENDER_EXTERNAL_URL:-}}"
if [[ -n "${DATABASE_URL_UNPOOLED:-}" ]]; then
  case "$DATABASE_URL_UNPOOLED" in
    postgres://*) SEED_DB_URL="postgresql://${DATABASE_URL_UNPOOLED#postgres://}" ;;
    *) SEED_DB_URL="$DATABASE_URL_UNPOOLED" ;;
  esac
  DATABASE_URL="$SEED_DB_URL" python -m backend.seed
  unset SEED_DB_URL DATABASE_URL_UNPOOLED
else
  python -m backend.seed
fi
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8231 --no-access-log &
api=$!
trap 'kill "$api" 2>/dev/null || true; wait || true' EXIT
trap 'exit 0' TERM INT
# Keep the public port closed until the private API can serve the catalogue.
python - "$api" <<'PY'
import json
import os
import sys
import time
from urllib.request import urlopen

for _ in range(120):
    os.kill(int(sys.argv[1]), 0)
    try:
        with urlopen("http://127.0.0.1:8231/health", timeout=2) as response:
            if json.load(response).get("status") == "ok":
                break
    except (OSError, ValueError):
        pass
    time.sleep(0.5)
else:
    sys.exit("API failed readiness check")
PY
env -i PATH="$PATH" HOME="$HOME" HOSTNAME=0.0.0.0 PORT="${PORT:-10000}" \
  NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 node ui/server.js &
ui=$!
trap 'kill "$api" "$ui" 2>/dev/null || true; wait || true' EXIT
wait -n "$api" "$ui"
exit 1
