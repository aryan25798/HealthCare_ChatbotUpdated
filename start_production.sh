#!/usr/bin/env sh
set -eu

export DATA_DIR="${DATA_DIR:-/app/data}"
export MCP_SPECIALIST_HOST="${MCP_SPECIALIST_HOST:-127.0.0.1}"
export MCP_SPECIALIST_PORT="${MCP_SPECIALIST_PORT:-8001}"
export MCP_GENERAL_HOST="${MCP_GENERAL_HOST:-127.0.0.1}"
export MCP_GENERAL_PORT="${MCP_GENERAL_PORT:-8002}"
export MCP_SPECIALIST_URL="${MCP_SPECIALIST_URL:-http://127.0.0.1:${MCP_SPECIALIST_PORT}/mcp}"
export MCP_GENERAL_URL="${MCP_GENERAL_URL:-http://127.0.0.1:${MCP_GENERAL_PORT}/mcp}"
export PORT="${PORT:-8000}"

mkdir -p "$DATA_DIR"

echo "[boot] Seeding hospital datasets idempotently into $DATA_DIR..."
python scripts/seed_hospital_data.py --data-dir "$DATA_DIR"

echo "[boot] Starting MCP Server 1 (Specialist SQL) on ${MCP_SPECIALIST_HOST}:${MCP_SPECIALIST_PORT}..."
python -m mcp_servers.specialist_sql_server \
  --host "$MCP_SPECIALIST_HOST" \
  --port "$MCP_SPECIALIST_PORT" \
  --data-dir "$DATA_DIR" &
MCP1_PID=$!

echo "[boot] Starting MCP Server 2 (General Excel) on ${MCP_GENERAL_HOST}:${MCP_GENERAL_PORT}..."
python -m mcp_servers.general_excel_server \
  --host "$MCP_GENERAL_HOST" \
  --port "$MCP_GENERAL_PORT" \
  --data-dir "$DATA_DIR" &
MCP2_PID=$!

cleanup() {
  echo "[shutdown] Stopping MCP & API services..."
  kill "$MCP1_PID" "$MCP2_PID" 2>/dev/null || true
  wait "$MCP1_PID" "$MCP2_PID" 2>/dev/null || true
}
trap cleanup INT TERM EXIT

echo "[boot] Waiting for MCP servers to accept TCP connections..."
python - <<'PY'
import os
import socket
import sys
import time

targets = [
    ("127.0.0.1", int(os.environ.get("MCP_SPECIALIST_PORT", "8001"))),
    ("127.0.0.1", int(os.environ.get("MCP_GENERAL_PORT", "8002"))),
]

deadline = time.time() + 30.0
for host, port in targets:
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=1.0):
                break
        except OSError:
            time.sleep(0.25)
    else:
        print(f"[error] Timed out waiting for {host}:{port}", file=sys.stderr)
        sys.exit(1)

print("[boot] MCP Server 1 & MCP Server 2 are ready.")
PY

echo "[boot] Launching FastAPI gateway + React SPA on 0.0.0.0:${PORT}..."
exec uvicorn backend.main:app --host 0.0.0.0 --port "$PORT"
