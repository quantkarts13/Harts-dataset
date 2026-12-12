@echo off
setlocal enabledelayedexpansion
title Orchestrate - Zero-Cost Autonomous Campaign AI Agent

echo ============================================================
echo   Orchestrate Autonomous Campaign AI Agent (Zero-Cost)
echo ============================================================
echo.

REM 1. Check Python
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not installed or not in PATH.
    echo Install Python 3.10+ from https://www.python.org/downloads/
    pause
    exit /b 1
)
for /f "tokens=*" %%i in ('python --version') do set PY_VER=%%i
echo [OK] %PY_VER%

REM 2. Check Node.js
where node >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Node.js is not installed or not in PATH.
    echo Install Node.js LTS from https://nodejs.org/
    pause
    exit /b 1
)
for /f "tokens=*" %%i in ('node --version') do set NODE_VER=%%i
echo [OK] Node.js %NODE_VER%

REM 3. Check Python backend dependencies
python -c "import fastapi, uvicorn, pydantic, sklearn, pandas, numpy, joblib, PIL" >nul 2>&1
if errorlevel 1 (
    echo [WARN] Some Python dependencies are missing. Installing from code\requirements.txt...
    python -m pip install -r code\requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install Python dependencies.
        pause
        exit /b 1
    )
)
echo [OK] Python dependencies ready.

REM 4. Check Frontend node_modules
if not exist "frontend\node_modules" (
    echo [WARN] Frontend dependencies not installed. Running npm install...
    pushd frontend
    call npm install
    if errorlevel 1 (
        popd
        echo [ERROR] npm install failed.
        pause
        exit /b 1
    )
    popd
)
echo [OK] Frontend dependencies ready.

REM 5. Load .env if present
if not exist ".env" if exist ".env.example" (
    copy /Y .env.example .env >nul
    echo [INFO] Created .env from .env.example
)

REM 6. Check ML model artifacts
if not exist "code\ml\models\efficiency_model.joblib" (
    echo [INFO] Training local ML advisory models...
    python code\ml\training\train_models.py >nul
)

REM 7. Check Ollama availability and model configuration (non-blocking)
set OLLAMA_STATUS=Not detected (Mode 2 Deterministic Fallback will be used)
where ollama >nul 2>&1
if not errorlevel 1 (
    powershell -NoProfile -Command "try { $r = Invoke-RestMethod -Uri 'http://localhost:11434/api/tags' -TimeoutSec 2; if ($r.models.Count -gt 0) { exit 0 } else { exit 2 } } catch { exit 1 }"
    if !errorlevel! equ 0 (
        set OLLAMA_STATUS=Running with local models (Mode 1 Local AI ready)
    ) else if !errorlevel! equ 2 (
        set OLLAMA_STATUS=Running but no models pulled yet (run setup.bat to pull a model; using Deterministic Fallback)
    ) else (
        set OLLAMA_STATUS=Installed but server not running (start Ollama app for Mode 1; using Deterministic Fallback)
    )
)
echo [INFO] Ollama: !OLLAMA_STATUS!

echo.
echo Starting FastAPI Backend on http://localhost:8000 ...
start "Orchestrate Backend (8000)" cmd /k "python -m uvicorn main:app --app-dir code/api --host 127.0.0.1 --port 8000"

echo Starting React + Vite Frontend on http://localhost:5173 ...
start "Orchestrate Frontend (5173)" cmd /k "cd /d frontend && npm run dev"

echo.
echo ============================================================
echo   Application URLs:
echo   - Frontend Dashboard : http://localhost:5173
echo   - Backend API        : http://localhost:8000
echo   - Interactive Docs   : http://localhost:8000/docs
echo ============================================================
echo Close the spawned Backend/Frontend windows to stop servers.
endlocal
