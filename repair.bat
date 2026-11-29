@echo off
title Magic AI Audio Studio — Repair Tool
cd /d "%~dp0"
echo Running Magic AI Audio Studio Repair...
set "PY=%~dp0environments\env_backend\Scripts\python.exe"
if not exist "%PY%" (
    echo Rebuilding backend virtual environment...
    python -m venv "%~dp0environments\env_backend"
)
"%PY%" -m pip install --force-reinstall -r requirements-backend.txt
"%PY%" "%~dp0verify_installation.py"
echo Repair finished.
pause
