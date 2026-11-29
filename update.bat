@echo off
title Magic AI Audio Studio — Updater
cd /d "%~dp0"
set "PY=%~dp0environments\env_backend\Scripts\python.exe"

echo [1/3] Updating backend dependencies...
if exist "%PY%" "%PY%" -m pip install -r requirements-backend.txt --upgrade

echo [2/3] Updating cloned AI repositories...
for /d %%D in ("%~dp0repositories\*") do (
    if exist "%%D\.git" (
        echo   Pulling %%~nxD ...
        git -C "%%D" pull --ff-only
    )
)

echo [3/3] Rebuilding frontend...
if exist "%~dp0frontend\package.json" (
    pushd "%~dp0frontend"
    call npm install
    call npm run build
    popd
)

echo Update complete.
pause
