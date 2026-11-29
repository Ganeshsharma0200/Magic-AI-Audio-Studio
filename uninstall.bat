@echo off
title Magic AI Audio Studio — Uninstaller
cd /d "%~dp0"
echo WARNING: This will remove virtual environments, cloned repositories, and cached model weights.
echo Your saved voice_library, projects, and outputs folders will be PRESERVED.
set /p CONFIRM="Type YES to continue: "
if /I not "%CONFIRM%"=="YES" (
    echo Uninstall cancelled.
    pause
    exit /b 0
)
if exist "environments" rmdir /s /q "environments"
if exist "repositories" rmdir /s /q "repositories"
if exist "model_cache" rmdir /s /q "model_cache"
if exist "models" rmdir /s /q "models"
echo Cleanup complete. Voice Library, Projects, and Outputs were preserved.
pause
