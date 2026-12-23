@echo off
title Quantum Proxy - Kurulum
chcp 65001 >nul
cd /d "%~dp0"

echo ==================================================
echo   Quantum Proxy (v3.0) - Otomatik Ortam Kurulumu
echo ==================================================
echo.

where python >nul 2>&1
if %errorlevel% neq 0 (
    echo [HATA] Python 3.12 bulunamadi.
    echo Lutfen https://www.python.org adresinden Python 3.12 kurup "Add Python to PATH" secenegini isaretleyin.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/2] Sanal ortam ^(.venv^) olusturuluyor...
    python -m venv .venv
    if %errorlevel% neq 0 (
        echo [HATA] Sanal ortam olusturulamadi. Python kurulumunuzu kontrol edin.
        pause
        exit /b 1
    )
) else (
    echo [1/2] Mevcut .venv sanal ortami kullaniliyor...
)

echo [2/2] Gerekli kutuphane ^(pywebview^) kuruluyor...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul 2>&1
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo.
    echo [HATA] pywebview kurulumu basarisiz oldu.
    echo Internet baglantinizi veya guvenlik yaziliminizi kontrol edip tekrar deneyin.
    pause
    exit /b 1
)

echo.
echo [TAMAM] Kurulum basariyla tamamlandi!
echo Uygulamayi baslatmak icin "baslat.bat" dosyasina cift tiklayabilirsiniz.
echo.
pause
