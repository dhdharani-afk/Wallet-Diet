#!/usr/bin/env bash
set -e

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "Starting SpendWise Backend (FastAPI on http://127.0.0.1:8008)..."
cd "$ROOT_DIR/backend"
./venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8008 &
BACKEND_PID=$!

cleanup() {
  echo "Stopping SpendWise..."
  kill $BACKEND_PID 2>/dev/null || true
}
trap cleanup EXIT

echo "Starting SpendWise Frontend (Vite on http://localhost:5173)..."
cd "$ROOT_DIR/frontend"
npm run dev
