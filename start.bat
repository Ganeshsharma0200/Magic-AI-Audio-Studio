@echo off
title Magic AI Audio Studio V1.0
cd /d "%~dp0"

set "PY=%~dp0environments\env_backend\Scripts\python.exe"
if not exist "%PY%" (
    echo [ERROR] Backend virtual environment not found. Please run install.bat first.
    pause
    exit /b 1
)

echo Starting Magic AI Audio Studio on http://127.0.0.1:8000 ...
start "" http://127.0.0.1:8000
"%PY%" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
pause
