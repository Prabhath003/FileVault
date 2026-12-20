#!/usr/bin/env bash
# Build the browser-only demo, serve it as static files, and drive it in headless Chromium.
# No FileVault server is involved: this is exactly what GitHub Pages serves.
# Requires: Node.js and the `playwright` npm package (set NODE_PATH if not installed globally).
# Usage: tests/e2e/run-demo.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PORT="${FILEVAULT_E2E_DEMO_PORT:-8771}"
WORK="$(mktemp -d)"
SERVER_PID=""
cleanup() { [ -n "$SERVER_PID" ] && kill "$SERVER_PID" 2>/dev/null || true; rm -rf "$WORK"; }
trap cleanup EXIT

python3 "$ROOT/scripts/build_demo.py" "$WORK/site" >/dev/null
# Serve under a sub-path, like https://<user>.github.io/FileVault/ does.
mkdir -p "$WORK/root/FileVault"
cp -r "$WORK/site/demo" "$WORK/root/FileVault/demo"
python3 -m http.server "$PORT" --bind 127.0.0.1 --directory "$WORK/root" >"$WORK/server.log" 2>&1 &
SERVER_PID=$!
for _ in $(seq 1 40); do curl -fs "http://127.0.0.1:$PORT/FileVault/demo/index.html" >/dev/null && break || sleep 0.25; done

printf 'hello from the browser test\n' >"$WORK/hello.txt"
printf 'second version content' >"$WORK/hello-v2.txt"
FILEVAULT_E2E_MODE=demo FILEVAULT_E2E_URL="http://127.0.0.1:$PORT/FileVault/demo/index.html" \
  node "$ROOT/tests/e2e/ui.cjs" "$WORK"
