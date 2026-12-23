@echo off
title Quantum Proxy
chcp 65001 >nul
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" (
    start "Quantum Proxy" ".venv\Scripts\pythonw.exe" "main.py"
    exit /b 0
)

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "main.py"
    if %errorlevel% neq 0 pause
    exit /b 0
)

echo [UYARI] Sanal ortam ^(.venv^) bulunamadi. Once "kurulum.bat" dosyasini calistirin.
pause
exit /b 1
