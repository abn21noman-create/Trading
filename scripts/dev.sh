#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "==> [1/4] Python ভার্চুয়াল এনভায়রনমেন্ট ও ব্যাকএন্ড প্যাকেজ যাচাই..."
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
.venv/bin/pip install --quiet -r backend/requirements.txt

echo "==> [2/4] ফ্রন্টএন্ড প্যাকেজ যাচাই..."
if [ ! -d "frontend/node_modules" ]; then
  (cd frontend && npm install)
fi

echo "==> [3/4] ব্যাকএন্ড API চালু হচ্ছে (http://0.0.0.0:8000)..."
(cd backend && "$ROOT_DIR/.venv/bin/uvicorn" app.main:app --host 0.0.0.0 --port 8000) &
BACKEND_PID=$!

cleanup() {
  echo ""
  echo "==> সার্ভার বন্ধ করা হচ্ছে..."
  kill "$BACKEND_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

sleep 2
echo "==> [4/4] বাংলা ড্যাশবোর্ড চালু হচ্ছে (http://localhost:5173)..."
(cd frontend && npm run dev)
