@echo off
chcp 65001 >nul
set PYTHONUTF8=1
title Secret Santa Bot
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" goto run_setup

echo [1/2] Creating Python virtual environment...
py -3.12 -m venv .venv 2>nul
if errorlevel 1 python -m venv .venv
if not exist ".venv\Scripts\python.exe" (
    echo Error: Python 3.12+ not found. Install Python from python.org.
    pause
    exit /b 1
)

echo [2/2] Installing dependencies...
".venv\Scripts\pip.exe" install -r requirements.txt
if errorlevel 1 (
    echo Error installing dependencies.
    pause
    exit /b 1
)

:run_setup
".venv\Scripts\python.exe" setup.py
if errorlevel 1 (
    pause
    exit /b 1
)

".venv\Scripts\python.exe" main.py
echo.
pause
