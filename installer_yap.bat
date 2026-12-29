@echo off
setlocal enabledelayedexpansion
title Quantum Proxy - Temiz Kurulum Paketi (installer.exe) Olusturucu
chcp 65001 >nul
cd /d "%~dp0"

set "NO_PAUSE=0"
if /I "%~1"=="--no-pause" set "NO_PAUSE=1"

echo ============================================================
echo   Quantum Proxy - Evrensel Windows Kurulum Paketi (Setup)
echo   (Sifir kisisel veri - herhangi bir PC'de kurulup calisir)
echo ============================================================
echo.

REM 1) Python sanal ortami ve PyInstaller kontrolu
if not exist ".venv\Scripts\python.exe" (
    echo [1/6] Sanal ortam ^(.venv^) olusturuluyor...
    where python >nul 2>&1
    if errorlevel 1 (
        echo [HATA] Python 3.12 bulunamadi.
        goto :fail
    )
    python -m venv .venv || goto :fail
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul 2>&1
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail
) else (
    echo [1/6] Mevcut .venv sanal ortami hazir.
)

".venv\Scripts\python.exe" -c "import segno, winrt.windows.networking.networkoperators, acme.client, dns.resolver, cryptography.x509, psutil, webview" >nul 2>&1
if errorlevel 1 (
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail
)
".venv\Scripts\python.exe" -c "import PyInstaller" >nul 2>&1
if errorlevel 1 (
    echo [2/6] PyInstaller kuruluyor...
    ".venv\Scripts\python.exe" -m pip install pyinstaller || goto :fail
) else (
    echo [2/6] PyInstaller hazir.
)

REM 2) Inno Setup 6 (ISCC.exe) bul; yoksa winget ile kur
set "ISCC="
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"

if not defined ISCC (
    echo [3/6] Inno Setup 6 bulunamadi, winget ile kuruluyor...
    winget install --id JRSoftware.InnoSetup --exact --silent --accept-package-agreements --accept-source-agreements --scope user
    if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
    if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
    if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
)
if not defined ISCC (
    echo [HATA] Inno Setup 6 ^(ISCC.exe^) bulunamadi. https://jrsoftware.org/isinfo.php adresinden kurabilirsiniz.
    goto :fail
)
echo [3/6] Inno Setup 6 bulundu: "!ISCC!"

REM 3) Temiz sahneleme klasorune sifirdan PyInstaller derlemesi yap (kisisel veri KOPYALANMAZ)
set "STAGE_ROOT=%~dp0build_installer_stage"
set "STAGE_APP=%STAGE_ROOT%\QuantumProxy"
set "WORK_DIR=%~dp0build_installer_work"

if exist "%STAGE_ROOT%" rmdir /S /Q "%STAGE_ROOT%" >nul 2>&1
if exist "%WORK_DIR%" rmdir /S /Q "%WORK_DIR%" >nul 2>&1

echo [4/6] Temiz QuantumProxy.exe derleniyor ^(kisisel veriler disarida tutulur^)...
if not exist "build\route-engine\sing-box-1.14.12-windows-amd64\sing-box.exe" (
    ".venv\Scripts\python.exe" tools\fetch_engine.py || goto :fail
)
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --distpath "%STAGE_ROOT%" --workpath "%WORK_DIR%" "QuantumProxy.spec"
if errorlevel 1 (
    echo [HATA] PyInstaller derlemesi basarisiz oldu.
    goto :fail
)

if not exist "%STAGE_APP%\QuantumProxy.exe" (
    echo [HATA] Derlenen QuantumProxy.exe bulunamadi.
    goto :fail
)

REM Sadece genel, kisisel olmayan uygulama bilesenlerini ekle
if exist "proxy_ikon.ico" copy /Y "proxy_ikon.ico" "%STAGE_APP%\proxy_ikon.ico" >nul
if exist "proxy_logo.png" copy /Y "proxy_logo.png" "%STAGE_APP%\proxy_logo.png" >nul
if exist "openvpn_bin" (
    robocopy "openvpn_bin" "%STAGE_APP%\openvpn_bin" /E /NFL /NDL /NJH /NJS /NC /NS /NP >nul
)
if exist "OpenVPN" (
    echo [4a/6] Sunucu dosyalari ^(.ovpn^) kisisel yorumlardan arindirilarak ekleniyor...
    ".venv\Scripts\python.exe" "tools\sanitizasyon_ovpn.py" "OpenVPN" "%STAGE_APP%\OpenVPN_default"
    if errorlevel 1 (
        echo [HATA] Sunucu dosyalari hazirlanamadi.
        goto :fail
    )
)

REM QuantumProxy.exe yanina dogrudan Uninstall.exe derle (Windows .NET csc.exe ile 5 KB yerel WinExe)
set "CSC_EXE=%SystemRoot%\Microsoft.NET\Framework64\v4.1.00319\csc.exe"
if not exist "!CSC_EXE!" set "CSC_EXE=%SystemRoot%\Microsoft.NET\Framework\v4.1.00319\csc.exe"
if exist "!CSC_EXE!" if exist "installer\uninstall_launcher.cs" (
    echo [4b/6] Uninstall.exe kaldirici baslaticisi derleniyor...
    set "ICON_ARG="
    if exist "proxy_ikon.ico" set "ICON_ARG=/win32icon:proxy_ikon.ico"
    "!CSC_EXE!" /nologo /optimize+ /target:winexe !ICON_ARG! /r:System.Windows.Forms.dll /out:"%STAGE_APP%\Uninstall.exe" "installer\uninstall_launcher.cs"
    if errorlevel 1 (
        echo [UYARI] Uninstall.exe derlenemedi, yalnizca unins000.exe kullanilacak.
    )
)

REM Kurulu mod isaretcisi: ayarlar ve cihaz verileri her PC'de kullanicinin %LOCALAPPDATA%\QuantumProxy klasorunde saklanir
echo installed>"%STAGE_APP%\installed.flag"

REM 4) Gizlilik kapisi: sahneleme klasorunde hicbir kisisel dosya ve .ovpn yorum/kullanici sizintisi bulunmadigini dogrula
echo [5/6] Gizlilik taramasi yapiliyor ^(kisisel veri/sifre/yorum/ayar dosyasi kontrolu^)...
".venv\Scripts\python.exe" "tools\gizlilik_tara.py" "%STAGE_APP%"
if errorlevel 1 (
    echo [HATA] Gizlilik taramasinda kisisel dosya tespit edildi, paketleme durduruldu!
    goto :fail
)

REM 5) Inno Setup ile tek dosya kurulum paketi olustur (Defender anlik kilitlerine karsi 5 deneme)
if not exist "%~dp0release" mkdir "%~dp0release" >nul 2>&1
if exist "%~dp0release\QuantumProxy_4.1.0_Setup.exe" del /F /Q "%~dp0release\QuantumProxy_4.1.0_Setup.exe" >nul 2>&1
echo [6/6] QuantumProxy_4.1.0_Setup.exe kurulum paketi olusturuluyor...
set "ISCC_OK=0"
for %%A in (1 2 3 4 5) do (
    if "!ISCC_OK!"=="0" (
        "!ISCC!" /Q "%~dp0installer\QuantumProxy.iss"
        if not errorlevel 1 (
            set "ISCC_OK=1"
        ) else (
            if not "%%A"=="5" (
                echo [BILGI] Cikis dosyasi anlik kilitlendi, 3 sn sonra yeniden deneniyor ^(deneme %%A/5^)...
                ping -n 4 127.0.0.1 >nul
            )
        )
    )
)
if "!ISCC_OK!"=="0" (
    echo [HATA] Inno Setup kurulum derlemesi basarisiz oldu.
    goto :fail
)

REM Gecici derleme klasorlerini temizle
if exist "%STAGE_ROOT%" rmdir /S /Q "%STAGE_ROOT%" >nul 2>&1
if exist "%WORK_DIR%" rmdir /S /Q "%WORK_DIR%" >nul 2>&1

set "SETUP_EXE=%~dp0release\QuantumProxy_4.1.0_Setup.exe"
if not exist "%SETUP_EXE%" (
    echo [HATA] QuantumProxy_4.1.0_Setup.exe olusturulamadi.
    goto :fail
)

echo.
echo ============================================================
echo   [TAMAM] Temiz Windows kurulum paketi hazir!
echo ============================================================
echo   Kurulum dosyasi : %SETUP_EXE%
echo.
echo   - Hicbir kisisel ayar, VPN sifresi, .ovpn, cihaz veya kullanim gecmisi icermez.
echo   - Herhangi bir Windows 10/11 bilgisayarda Python olmadan kurulur.
echo   - Baslat Menusu, Masaustu kisayolu ve Program Ekle/Kaldir kaydi olusturur.
echo ============================================================
echo.
if "%NO_PAUSE%"=="0" pause
exit /b 0

:fail
if exist "%STAGE_ROOT%" rmdir /S /Q "%STAGE_ROOT%" >nul 2>&1
if exist "%WORK_DIR%" rmdir /S /Q "%WORK_DIR%" >nul 2>&1
echo.
echo [BASARISIZ] Kurulum paketi olusturulamadi.
if "%NO_PAUSE%"=="0" pause
exit /b 1
