@echo off
title Harts Dataset - Local-First Runtime
python -m alembic -c backend\alembic.ini upgrade head
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000 " ^| findstr "LISTENING"') do taskkill /F /PID %%a >nul 2>&1
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":5173 " ^| findstr "LISTENING"') do taskkill /F /PID %%a >nul 2>&1
start "Harts Backend (8000)" cmd /k "python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000"
start "Harts Frontend (5173)" cmd /k "cd /d frontend && npm run dev"
echo Harts Dataset Local Runtime started: http://localhost:5173  (API: http://127.0.0.1:8000/docs)
