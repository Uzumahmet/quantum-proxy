@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "SELF=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "iex (((Get-Content -LiteralPath $env:SELF -Raw -Encoding UTF8) -split '#PS#')[-1])"
pause
exit /b
#PS#
$root = (Get-Location).ProviderPath.TrimEnd('\')
$tmp = Join-Path $env:TEMP ('proxyzip_' + [guid]::NewGuid().ToString('N'))
$zip = Join-Path $root 'proxy_kucuk.zip'
$uzanti = '.bat','.cmd','.ps1','.py','.js','.ts','.go','.json','.yaml','.yml','.toml','.ini','.conf','.cfg','.xml','.txt','.md'
$atla = '\\(node_modules|\.git|venv|\.venv|__pycache__|dist|build|logs?)\\'

$dosyalar = Get-ChildItem -LiteralPath $root -Recurse -File | Where-Object {
    ($uzanti -contains $_.Extension) -and
    ($_.Length -lt 500KB) -and
    ($_.FullName.Substring($root.Length) -notmatch $atla)
}

if (-not $dosyalar) { Write-Host 'Eklenecek dosya bulunamadi.'; return }

foreach ($d in $dosyalar) {
    $goreli = $d.FullName.Substring($root.Length + 1)
    $hedef = Join-Path $tmp $goreli
    New-Item -ItemType Directory -Force -Path (Split-Path $hedef) | Out-Null
    Copy-Item -LiteralPath $d.FullName -Destination $hedef
    Write-Host $goreli
}

Compress-Archive -Path (Join-Path $tmp '*') -DestinationPath $zip -Force
Remove-Item -LiteralPath $tmp -Recurse -Force
Write-Host ''
Write-Host "Hazir: $zip"
