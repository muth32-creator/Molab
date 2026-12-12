@echo off
setlocal
title Molab - update
cd /d "%~dp0"
rem Everything is inside one block so this file can safely be replaced while it runs.
(
    if not exist ".venv\Scripts\python.exe" (
        echo.
        echo   Molab is not installed yet. Double-click "Install Molab.bat" first.
        echo.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" "molab\molab.py" update %*
    echo.
    pause
    exit /b
)
