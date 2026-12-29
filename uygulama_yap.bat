@echo off
setlocal enabledelayedexpansion
title Quantum Proxy - Windows Uygulamasi Olusturucu
chcp 65001 >nul
cd /d "%~dp0"

set "NO_PAUSE=0"
if /I "%~1"=="--no-pause" set "NO_PAUSE=1"

echo ========================================================
echo   Quantum Proxy - Bagimsiz Windows Uygulamasi (.exe)
echo ========================================================
echo.

REM 1) Sanal ortam kontrolu
if not exist ".venv\Scripts\python.exe" (
    echo [1/5] Sanal ortam ^(.venv^) bulunamadi, olusturuluyor...
    where python >nul 2>&1
    if errorlevel 1 (
        echo [HATA] Python 3.12 bulunamadi. Once Python 3.12 kurun.
        goto :fail
    )
    python -m venv .venv
    if errorlevel 1 (
        echo [HATA] Sanal ortam olusturulamadi.
        goto :fail
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul 2>&1
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [HATA] Gerekli kutuphaneler ^(pywebview^) kurulamadi.
        goto :fail
    )
) else (
    echo [1/5] Mevcut .venv sanal ortami hazir.
)

REM 2) PyInstaller kontrolu (yalnizca derleme araci, uygulama icinde Python gerekmez)
".venv\Scripts\python.exe" -c "import segno, winrt.windows.networking.networkoperators, acme.client, dns.resolver, cryptography.x509, psutil, webview" >nul 2>&1
if errorlevel 1 (
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail
)
".venv\Scripts\python.exe" -c "import PyInstaller" >nul 2>&1
if errorlevel 1 (
    echo [2/5] PyInstaller kuruluyor ^(yalnizca ilk seferde gerekir^)...
    ".venv\Scripts\python.exe" -m pip install pyinstaller
    if errorlevel 1 (
        echo [HATA] PyInstaller kurulamadi. Internet baglantinizi kontrol edin.
        goto :fail
    )
) else (
    echo [2/5] PyInstaller zaten kurulu.
)

REM 3) Acik QuantumProxy.exe varsa kapat ki dosya kilidi olmasin
tasklist /FI "IMAGENAME eq QuantumProxy.exe" 2>nul | find /I "QuantumProxy.exe" >nul
if not errorlevel 1 (
    echo [BILGI] Acik QuantumProxy.exe kapatiliyor...
    taskkill /F /IM QuantumProxy.exe >nul 2>&1
    timeout /t 1 /nobreak >nul
)

set "OUT_DIR=%~dp0dist\QuantumProxy"
set "BAK_DIR=%~dp0build\_user_data_keep"

REM Varsa mevcut dist\QuantumProxy icindeki kullanici verilerini derleme oncesi koru
if exist "%BAK_DIR%" rmdir /S /Q "%BAK_DIR%" >nul 2>&1
if exist "%OUT_DIR%" (
    mkdir "%BAK_DIR%" >nul 2>&1
    for %%F in (settings.json devices.json device_cache.json blocked.json blocked_meta.json approved.json custom_domains.json whitelist.json adblock.json blocked_domains.json domain_groups.json usage.json domain_stats.json) do (
        if exist "%OUT_DIR%\%%F" copy /Y "%OUT_DIR%\%%F" "%BAK_DIR%\%%F" >nul
    )
    if exist "%OUT_DIR%\vpn" (
        robocopy "%OUT_DIR%\vpn" "%BAK_DIR%\vpn" /E /NFL /NDL /NJH /NJS /NC /NS /NP >nul
    )
)

echo [3/5] QuantumProxy.exe derleniyor ^(biraz surebilir^)...
if not exist "build\route-engine\sing-box-1.14.12-windows-amd64\sing-box.exe" (
    ".venv\Scripts\python.exe" tools\fetch_engine.py || goto :fail
)
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean "QuantumProxy.spec"
if errorlevel 1 (
    echo [HATA] PyInstaller derlemesi basarisiz oldu.
    goto :fail
)

if not exist "%OUT_DIR%\QuantumProxy.exe" (
    echo [HATA] Derleme bitti ancak QuantumProxy.exe bulunamadi.
    goto :fail
)

REM Korunan kullanici verilerini geri koy
if exist "%BAK_DIR%" (
    for %%F in (settings.json devices.json device_cache.json blocked.json blocked_meta.json approved.json custom_domains.json whitelist.json adblock.json blocked_domains.json domain_groups.json usage.json domain_stats.json) do (
        if exist "%BAK_DIR%\%%F" copy /Y "%BAK_DIR%\%%F" "%OUT_DIR%\%%F" >nul
    )
    if exist "%BAK_DIR%\vpn" (
        robocopy "%BAK_DIR%\vpn" "%OUT_DIR%\vpn" /E /NFL /NDL /NJH /NJS /NC /NS /NP >nul
    )
    rmdir /S /Q "%BAK_DIR%" >nul 2>&1
)

REM 4) Tasinabilir OpenVPN, sunucu listeleri ve mevcut ayar/verileri uygulama klasorune aktar
echo [4/5] OpenVPN, reklam listeleri ve ayarlar uygulama klasorune kopyalaniyor...

if exist "proxy_ikon.ico" copy /Y "proxy_ikon.ico" "%OUT_DIR%\proxy_ikon.ico" >nul
if exist "proxy_logo.png" copy /Y "proxy_logo.png" "%OUT_DIR%\proxy_logo.png" >nul

if exist "OpenVPN" (
    robocopy "OpenVPN" "%OUT_DIR%\OpenVPN" /E /NFL /NDL /NJH /NJS /NC /NS /NP >nul
)
if exist "openvpn_bin" (
    robocopy "openvpn_bin" "%OUT_DIR%\openvpn_bin" /E /NFL /NDL /NJH /NJS /NC /NS /NP >nul
)
if exist "blocklists" (
    robocopy "blocklists" "%OUT_DIR%\blocklists" /E /NFL /NDL /NJH /NJS /NC /NS /NP >nul
)

REM Mevcut kullanici ayarlarini ve cihaz/kullanim verilerini yalnizca hedefte yoksa kopyala (uzerine ezme)
for %%F in (settings.json devices.json device_cache.json blocked.json blocked_meta.json approved.json custom_domains.json whitelist.json adblock.json blocked_domains.json domain_groups.json usage.json) do (
    if exist "%%F" (
        if not exist "%OUT_DIR%\%%F" copy /Y "%%F" "%OUT_DIR%\%%F" >nul
    )
)
if exist "vpn\auth.txt" (
    if not exist "%OUT_DIR%\vpn" mkdir "%OUT_DIR%\vpn" >nul 2>&1
    if not exist "%OUT_DIR%\vpn\auth.txt" copy /Y "vpn\auth.txt" "%OUT_DIR%\vpn\auth.txt" >nul
)

REM 5) Masaustune Quantum Proxy kisayolu olustur ve gecici build klasorunu temizle
echo [5/5] Masaustune Quantum Proxy kisayolu olusturuluyor...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ws = New-Object -ComObject WScript.Shell; $desk = [Environment]::GetFolderPath('Desktop'); $sc = $ws.CreateShortcut((Join-Path $desk 'Quantum Proxy.lnk')); $sc.TargetPath = '%OUT_DIR%\QuantumProxy.exe'; $sc.WorkingDirectory = '%OUT_DIR%'; if (Test-Path '%OUT_DIR%\proxy_ikon.ico') { $sc.IconLocation = '%OUT_DIR%\proxy_ikon.ico,0' }; $sc.Description = 'Quantum Proxy - Yerel Hotspot Proxy ve VPN'; $sc.Save()" >nul 2>&1

if exist "%~dp0build" rmdir /S /Q "%~dp0build" >nul 2>&1

echo.
echo ========================================================
echo   [TAMAM] Uygulama basariyla olusturuldu!
echo ========================================================
echo   Uygulama klasoru : %OUT_DIR%
echo   Calistirilacak   : %OUT_DIR%\QuantumProxy.exe
echo   Masaustu kisayol : Quantum Proxy
echo.
echo   Not: dist\QuantumProxy klasorunu istediginiz yere tasiyabilirsiniz.
echo   Python olmadan dogrudan QuantumProxy.exe ile calisir.
echo ========================================================
echo.
if "%NO_PAUSE%"=="0" pause
exit /b 0

:fail
echo.
echo [BASARISIZ] Uygulama olusturma islemi tamamlanamadi.
if "%NO_PAUSE%"=="0" pause
exit /b 1
