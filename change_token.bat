@echo off
chcp 65001 >nul
set PYTHONUTF8=1
title Secret Santa Bot Setup
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Please run start_bot.bat first.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" setup.py --force
pause
