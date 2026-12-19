#!/usr/bin/env bash
# Start a throwaway FileVault, drive the web UI in headless Chromium, then clean up.
# Requires: `filevault` on PATH, Node.js, and the `playwright` npm package (set NODE_PATH if it
# is not installed globally).  Usage: tests/e2e/run.sh
set -euo pipefail

PORT="${FILEVAULT_E2E_PORT:-8770}"
WORK="$(mktemp -d)"
SERVER_PID=""
cleanup() { [ -n "$SERVER_PID" ] && kill "$SERVER_PID" 2>/dev/null || true; rm -rf "$WORK"; }
trap cleanup EXIT

export FILEVAULT_SECRET_KEY="e2e-secret-key-e2e-secret-key-0123456789"
export FILEVAULT_MASTER_KEYS="k1:$(openssl rand -base64 32 | tr -d '\n')"
export FILEVAULT_DATABASE_URL="sqlite:///$WORK/db.sqlite"
export FILEVAULT_STORAGE_LOCAL_PATH="$WORK/blobs"
export FILEVAULT_PUBLIC_BASE_URL="http://127.0.0.1:$PORT"
export FILEVAULT_AUTH_RATE_LIMIT_PER_MINUTE=0
export FILEVAULT_LOG_JSON=false

filevault migrate >/dev/null 2>&1
filevault serve --host 127.0.0.1 --port "$PORT" >"$WORK/server.log" 2>&1 &
SERVER_PID=$!
for _ in $(seq 1 40); do curl -fs "http://127.0.0.1:$PORT/healthz" >/dev/null && break || sleep 0.5; done
curl -fs "http://127.0.0.1:$PORT/healthz" >/dev/null || { cat "$WORK/server.log"; exit 1; }

printf 'hello from the browser test\n' >"$WORK/hello.txt"
printf 'second version content' >"$WORK/hello-v2.txt"
FILEVAULT_E2E_URL="http://127.0.0.1:$PORT" node "$(dirname "$0")/ui.cjs" "$WORK" || { echo "--- server log ---"; tail -30 "$WORK/server.log"; exit 1; }
