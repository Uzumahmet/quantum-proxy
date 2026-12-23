# -*- coding: utf-8 -*-
"""Masaüstüne Quantum Proxy (v3.0 pywebview) kısayolu oluşturur."""

import subprocess
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
ENTRY_SCRIPT = ROOT_DIR / "main.py"
ICON_PATH = ROOT_DIR / "proxy_ikon.ico" if (ROOT_DIR / "proxy_ikon.ico").exists() else (ROOT_DIR / "assets" / "uygulama.ico")
VENV_PYTHONW = ROOT_DIR / ".venv" / "Scripts" / "pythonw.exe"
VENV_PYTHON = ROOT_DIR / ".venv" / "Scripts" / "python.exe"


def create_desktop_shortcut() -> Path:
    target = str(VENV_PYTHONW if VENV_PYTHONW.exists() else VENV_PYTHON)
    lnk_path = Path.home() / "Desktop" / "Quantum Proxy.lnk"
    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$sc = $ws.CreateShortcut('{lnk_path}'); "
        f"$sc.TargetPath = '{target}'; "
        f"$sc.Arguments = '\"{ENTRY_SCRIPT}\"'; "
        f"$sc.WorkingDirectory = '{ROOT_DIR}'; "
        f"$sc.IconLocation = '{ICON_PATH},0'; "
        "$sc.Description = 'Quantum Proxy - Yerel Ağ Proxy Sunucusu'; "
        "$sc.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        check=True,
        capture_output=True,
    )
    return lnk_path


if __name__ == "__main__":
    print("Kısayol oluşturuldu:", create_desktop_shortcut())
