# -*- coding: utf-8 -*-
"""Windows konsol komutlarını pencere açmadan ve doğru OEM kod sayfasıyla çalıştırır."""

import ctypes
import subprocess


def get_oem_encoding() -> str:
    """Windows OEM kod sayfasını (ör. Türkçe için cp857) döndürür."""
    try:
        cp = ctypes.windll.kernel32.GetOEMCP()
        if cp:
            return f"cp{cp}"
    except Exception:
        pass
    return "utf-8"


def _decode_console_bytes(data: bytes, oem_encoding: str) -> str:
    """Önce geçerli UTF-8 (netsh vb.), değilse Windows OEM kod sayfası (ipconfig/arp) ile çözer."""
    if not data:
        return ""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode(oem_encoding, errors="replace")


def run_hidden(cmd: list[str], timeout: float = 4.0) -> str:
    """Komut satırı penceresi açmadan yerel komut çalıştırır ve doğru kodlamayla çözer."""
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    oem = get_oem_encoding()
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            startupinfo=si,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        out = _decode_console_bytes(res.stdout or b"", oem)
        err = _decode_console_bytes(res.stderr or b"", oem)
        return f"{out}\n{err}"
    except Exception:
        return ""
