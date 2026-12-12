@echo off
setlocal
title Molab - installer
cd /d "%~dp0"

echo.
echo   Molab installer
echo   Downloads Python, PyTorch for your GPU and JupyterLab (about 3 GB).
echo   Your notebooks are kept if you run this again later.
echo.

rem --- uv: a small, fast tool that downloads Python and the packages ---
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
where uv >nul 2>nul
if errorlevel 1 (
    echo   Getting uv ...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072; irm https://astral.sh/uv/install.ps1 | iex"
)
where uv >nul 2>nul
if errorlevel 1 (
    echo.
    echo   Could not install uv. Check your internet connection and run this file again.
    echo.
    pause
    exit /b 1
)

rem --- the rest happens in molab\molab.py ---
uv run --no-project --managed-python --python 3.12 "%~dp0molab\molab.py" install %*
set "RESULT=%ERRORLEVEL%"
echo.
pause
exit /b %RESULT%
