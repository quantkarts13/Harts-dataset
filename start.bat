@echo off
setlocal enabledelayedexpansion
title H^&R Agent Orchestrator - B2B SaaS Platform

echo ============================================================
echo   H^&R Agent Orchestrator (B2B SaaS Platform)
echo ============================================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not installed or not in PATH.
    pause
    exit /b 1
)

where node >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Node.js is not installed or not in PATH.
    pause
    exit /b 1
)

python -c "import fastapi, uvicorn, sqlalchemy, alembic, jwt, bcrypt, reportlab" >nul 2>&1
if errorlevel 1 (
    echo [INFO] Installing SaaS backend dependencies...
    python -m pip install -r backend\requirements.txt
)

if not exist "frontend\node_modules" (
    echo [INFO] Installing frontend dependencies...
    pushd frontend
    call npm install
    popd
)

echo [INFO] Applying Alembic database migrations...
python -m alembic -c backend\alembic.ini upgrade head

echo [INFO] Freeing ports 8000 and 5173 if already in use...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8000 " ^| findstr "LISTENING"') do taskkill /F /PID %%a >nul 2>&1
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":5173 " ^| findstr "LISTENING"') do taskkill /F /PID %%a >nul 2>&1

echo.
echo Starting H^&R Agent Orchestrator Backend on http://localhost:8000 ...
start "H&R SaaS Backend (8000)" cmd /k "python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000"

echo Starting H^&R Agent Orchestrator Frontend on http://localhost:5173 ...
start "H&R SaaS Frontend (5173)" cmd /k "cd /d frontend && npm run dev"

echo.
echo ============================================================
echo   Application URLs:
echo   - SaaS Landing ^& App : http://localhost:5173
echo   - Backend API        : http://localhost:8000
echo   - OpenAPI Docs       : http://localhost:8000/docs
echo ============================================================
endlocal
