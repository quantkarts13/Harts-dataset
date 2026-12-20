#!/usr/bin/env bash
set -euo pipefail
python3 -m alembic -c backend/alembic.ini upgrade head
python3 -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 &
echo $! > /tmp/harts_backend.pid
(cd frontend && npm run dev) &
echo $! > /tmp/harts_frontend.pid
echo "Harts Dataset Local Runtime started: http://localhost:5173 (API: http://127.0.0.1:8000/docs)"
