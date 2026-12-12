#!/usr/bin/env bash
set -euo pipefail

echo "=== Orchestrate Autonomous Campaign AI Agent (Zero-Cost) ==="
command -v python3 >/dev/null 2>&1 || { echo "[ERROR] python3 not found"; exit 1; }
command -v node >/dev/null 2>&1 || { echo "[ERROR] node not found"; exit 1; }

if [ ! -f ".env" ] && [ -f ".env.example" ]; then
  cp .env.example .env
fi

if [ ! -d "frontend/node_modules" ]; then
  (cd frontend && npm install)
fi

if [ ! -f "code/ml/models/efficiency_model.joblib" ]; then
  python3 code/ml/training/train_models.py >/dev/null
fi

python3 -m uvicorn main:app --app-dir code/api --host 127.0.0.1 --port 8000 &
BACK_PID=$!
(cd frontend && npm run dev) &
FRONT_PID=$!

trap 'kill $BACK_PID $FRONT_PID 2>/dev/null || true' EXIT

echo "Frontend : http://localhost:5173"
echo "Backend  : http://localhost:8000"
echo "API Docs : http://localhost:8000/docs"
wait

