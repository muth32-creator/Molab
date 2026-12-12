@echo off
setlocal
title Molab
cd /d "%~dp0"
rem Everything is inside one block so this file can safely be replaced while it runs (updates).
(
    if not exist ".venv\Scripts\python.exe" (
        echo.
        echo   Molab is not installed yet. Double-click "Install Molab.bat" first.
        echo.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" "molab\molab.py" start %*
    if errorlevel 1 pause
    exit /b
)
