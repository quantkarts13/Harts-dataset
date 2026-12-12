@echo off
setlocal
title Orchestrate - Setup & Optional Local Ollama Model Installer

echo ============================================================
echo   Orchestrate Setup Script (Zero-Cost Local Environment)
echo ============================================================
echo.

echo [1/4] Installing Python dependencies...
python -m pip install -r code\requirements.txt
if errorlevel 1 (
    echo [ERROR] Python dependency installation failed.
    pause
    exit /b 1
)

echo [2/4] Installing Frontend dependencies...
pushd frontend
call npm install
if errorlevel 1 (
    popd
    echo [ERROR] Frontend npm install failed.
    pause
    exit /b 1
)
popd

echo [3/4] Training local scikit-learn advisory models...
python code\ml\training\train_models.py

echo [4/4] Checking Ollama installation...
where ollama >nul 2>&1
if errorlevel 1 (
    echo [INFO] Ollama CLI not found.
    echo To enable Mode 1 (Local AI), install free Ollama from: https://ollama.com/
    echo Without Ollama, the app still works completely in Deterministic Fallback mode.
    pause
    exit /b 0
)

echo.
echo Recommended lightweight open-source models for 8-16 GB RAM computers:
echo   1. qwen2.5:3b   (~1.9 GB) - Default recommended (fast, strong JSON/tool calling)
echo   2. llama3.2:3b  (~2.0 GB) - Alternative lightweight model
echo   3. qwen2.5:7b   (~4.7 GB) - Higher reasoning quality (needs 16 GB RAM / 6+ GB VRAM)
echo   4. Skip model download (use Deterministic Fallback)
echo.
set /p CHOICE="Enter choice [1/2/3/4]: "

if "%CHOICE%"=="1" set MODEL=qwen2.5:3b
if "%CHOICE%"=="2" set MODEL=llama3.2:3b
if "%CHOICE%"=="3" set MODEL=qwen2.5:7b

if defined MODEL (
    echo Pulling %MODEL% via Ollama...
    ollama pull %MODEL%
    echo Done. Update OLLAMA_MODEL=%MODEL% in .env if different from qwen2.5:3b.
) else (
    echo Skipped model download.
)

echo.
echo Setup complete! Run start.bat to launch the platform.
pause
endlocal

