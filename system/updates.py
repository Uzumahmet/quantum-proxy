"""Local Authenticode check. Never executes the selected file."""
import os
from pathlib import Path
import subprocess
import sys

_VERIFY = """
$ErrorActionPreference='Stop'
$current = Get-AuthenticodeSignature -LiteralPath $env:QP_CURRENT
$next = Get-AuthenticodeSignature -LiteralPath $env:QP_NEXT
if ($current.Status -ne 'Valid') {exit 2}
if ($next.Status -ne 'Valid') {exit 3}
if ($current.SignerCertificate.Thumbprint -ne $next.SignerCertificate.Thumbprint) {exit 4}
$info = [Diagnostics.FileVersionInfo]::GetVersionInfo($env:QP_NEXT)
if ($info.ProductName -ne 'Quantum Proxy') {exit 5}
if ([version]$info.FileVersion -le [version]'4.2.0.0') {exit 6}
exit 0
"""


def verify_installer(candidate):
    if not candidate.is_file() or candidate.suffix.lower() != ".exe":
        return False, "Bir kurulum dosyası seçin."
    if not getattr(sys, "frozen", False):
        return False, "Yayıncı doğrulaması için imzalı bir kurulu sürüm gerekir."
    env = dict(os.environ, QP_CURRENT=sys.executable, QP_NEXT=str(candidate.resolve()))
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        result = subprocess.run([shell,"-NoProfile","-NonInteractive","-Command",_VERIFY], env=env,
                                capture_output=True, timeout=25, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError,subprocess.TimeoutExpired):
        return False, "İmza doğrulanamadı."
    messages = {
        0: "Yayıncı, imza ve yeni sürüm doğrulandı. Dosya çalıştırılmadı.",
        2: "Mevcut uygulama imzasız veya güvenilmiyor. Güncelleme reddedildi.",
        3: "Paketin geçerli bir imzası yok.",
        4: "Yayıncı sertifikası farklı.",
        5: "Ürün adı farklı.",
        6: "Paket mevcut sürümden yeni değil.",
    }
    return result.returncode == 0, messages.get(result.returncode,"İmza doğrulanamadı.")
