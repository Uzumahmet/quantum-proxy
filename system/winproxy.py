# -*- coding: utf-8 -*-
"""Windows kullanıcı sistem proxy'si (PAC / AutoConfigURL) yönetimi: UAC gerektirmez, çökme durumunda DIRECT'e düşer."""

import ctypes
import ctypes.wintypes as wt
import json
import sys
import threading
from pathlib import Path

PAC_MARKER = "/qp-local.pac"
_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"

_INTERNET_OPTION_REFRESH = 37
_INTERNET_OPTION_SETTINGS_CHANGED = 39
_INTERNET_OPTION_PER_CONNECTION_OPTION = 75

_INTERNET_PER_CONN_FLAGS = 1
_INTERNET_PER_CONN_PROXY_SERVER = 2
_INTERNET_PER_CONN_PROXY_BYPASS = 3
_INTERNET_PER_CONN_AUTOCONFIG_URL = 4

_PROXY_TYPE_DIRECT = 0x00000001
_PROXY_TYPE_PROXY = 0x00000002
_PROXY_TYPE_AUTO_PROXY_URL = 0x00000004


if sys.platform == "win32":
    import winreg

    class _OPTION_VALUE(ctypes.Union):
        _fields_ = [
            ("dwValue", wt.DWORD),
            ("pszValue", wt.LPWSTR),
            ("ftValue", wt.FILETIME),
        ]

    class _INTERNET_PER_CONNECTION_OPTIONW(ctypes.Structure):
        _fields_ = [
            ("dwOption", wt.DWORD),
            ("Value", _OPTION_VALUE),
        ]

    class _INTERNET_PER_CONNECTION_OPTION_LISTW(ctypes.Structure):
        _fields_ = [
            ("dwSize", wt.DWORD),
            ("pszConnection", wt.LPWSTR),
            ("dwOptionCount", wt.DWORD),
            ("dwOptionError", wt.DWORD),
            ("pOptions", ctypes.POINTER(_INTERNET_PER_CONNECTION_OPTIONW)),
        ]

    _wininet = ctypes.windll.wininet
    _wininet.InternetSetOptionW.argtypes = [wt.HANDLE, wt.DWORD, ctypes.c_void_p, wt.DWORD]
    _wininet.InternetSetOptionW.restype = wt.BOOL
else:
    winreg = None
    _wininet = None


def _read_current_reg() -> dict:
    """Mevcut kullanıcının Windows İnternet Ayarları proxy değerlerini okur."""
    res = {"proxy_enable": 0, "proxy_server": "", "proxy_override": "", "autoconfig_url": ""}
    if winreg is None:
        return res
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REG_PATH) as key:
            for reg_name, dict_key, default in (
                ("ProxyEnable", "proxy_enable", 0),
                ("ProxyServer", "proxy_server", ""),
                ("ProxyOverride", "proxy_override", ""),
                ("AutoConfigURL", "autoconfig_url", ""),
            ):
                try:
                    val, _ = winreg.QueryValueEx(key, reg_name)
                    res[dict_key] = val if val is not None else default
                except OSError:
                    res[dict_key] = default
    except OSError:
        pass
    return res


def _is_our_pac_url(url: str) -> bool:
    u = str(url or "").strip().lower()
    return u.startswith("http://127.0.0.1:") and PAC_MARKER in u


def _apply_wininet_options(flags: int, autoconfig_url: str = "", proxy_server: str = "", proxy_bypass: str = "") -> bool:
    """WinINet API ile sistem proxy ayarlarını atomik uygular ve açık tüm tarayıcılara anında bildirir."""
    if _wininet is None or winreg is None:
        return False
    items: list[tuple[int, int | str]] = [
        (_INTERNET_PER_CONN_FLAGS, int(flags)),
        (_INTERNET_PER_CONN_AUTOCONFIG_URL, str(autoconfig_url or "")),
    ]
    if flags & _PROXY_TYPE_PROXY:
        items.append((_INTERNET_PER_CONN_PROXY_SERVER, str(proxy_server or "")))
        items.append((_INTERNET_PER_CONN_PROXY_BYPASS, str(proxy_bypass or "")))

    arr = (_INTERNET_PER_CONNECTION_OPTIONW * len(items))()
    for idx, (opt_id, val) in enumerate(items):
        arr[idx].dwOption = opt_id
        if isinstance(val, int):
            arr[idx].Value.dwValue = val
        else:
            arr[idx].Value.pszValue = val

    lst = _INTERNET_PER_CONNECTION_OPTION_LISTW()
    lst.dwSize = ctypes.sizeof(lst)
    lst.pszConnection = None
    lst.dwOptionCount = len(items)
    lst.dwOptionError = 0
    lst.pOptions = arr

    ok = bool(_wininet.InternetSetOptionW(None, _INTERNET_OPTION_PER_CONNECTION_OPTION, ctypes.byref(lst), lst.dwSize))
    if not autoconfig_url:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
                try:
                    winreg.DeleteValue(key, "AutoConfigURL")
                except OSError:
                    pass
        except OSError:
            pass
    if ok:
        _wininet.InternetSetOptionW(None, _INTERNET_OPTION_SETTINGS_CHANGED, None, 0)
        _wininet.InternetSetOptionW(None, _INTERNET_OPTION_REFRESH, None, 0)
    return ok


class WindowsSystemProxy:
    """Bu bilgisayarın Windows sistem proxy'sini yerel reklam engelleyici PAC adresine bağlar ve güvenle geri alır."""

    def __init__(self, data_dir: Path):
        self.backup_path = Path(data_dir) / "winproxy_backup.json"
        self._lock = threading.Lock()
        self.active: bool = False
        self.pac_url: str = ""

    def _save_backup_if_needed(self):
        """Önceki kullanıcı proxy ayarını yalnızca kendi PAC'ımız yazılmadan önce bir kez yedekler."""
        if self.backup_path.is_file():
            return
        cur = _read_current_reg()
        if _is_our_pac_url(cur.get("autoconfig_url", "")):
            return
        try:
            self.backup_path.parent.mkdir(parents=True, exist_ok=True)
            self.backup_path.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass

    def _load_backup(self) -> dict | None:
        if not self.backup_path.is_file():
            return None
        try:
            data = json.loads(self.backup_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def _clear_backup(self):
        try:
            self.backup_path.unlink(missing_ok=True)
        except OSError:
            pass

    def enable_pac(self, pac_url: str) -> tuple[bool, str]:
        """Windows kullanıcı sistem proxy'sini verilen yerel PAC betiğine yönlendirir."""
        if sys.platform != "win32":
            return False, "Sistem proxy yönetimi yalnızca Windows'ta desteklenir."
        with self._lock:
            self._save_backup_if_needed()
            ok = _apply_wininet_options(_PROXY_TYPE_DIRECT | _PROXY_TYPE_AUTO_PROXY_URL, autoconfig_url=pac_url)
            if ok:
                self.active = True
                self.pac_url = pac_url
                return True, "Bu bilgisayar için sistem çapında reklam engelleme etkinleştirildi."
            return False, "Windows sistem proxy ayarı uygulanamadı."

    def restore(self) -> tuple[bool, str]:
        """Önceki Windows sistem proxy ayarını (genellikle DIRECT) geri yükler."""
        if sys.platform != "win32":
            self.active = False
            self.pac_url = ""
            return True, "OK"
        with self._lock:
            cur = _read_current_reg()
            backup = self._load_backup()
            should_touch = self.active or _is_our_pac_url(cur.get("autoconfig_url", "")) or (backup is not None)
            self.active = False
            self.pac_url = ""
            if not should_touch:
                return True, "Zaten varsayılan durumda."

            if backup and not _is_our_pac_url(backup.get("autoconfig_url", "")):
                flags = _PROXY_TYPE_DIRECT
                prev_pac = str(backup.get("autoconfig_url", "") or "").strip()
                prev_srv = str(backup.get("proxy_server", "") or "").strip()
                prev_ovr = str(backup.get("proxy_override", "") or "").strip()
                if int(backup.get("proxy_enable", 0) or 0) and prev_srv:
                    flags |= _PROXY_TYPE_PROXY
                if prev_pac:
                    flags |= _PROXY_TYPE_AUTO_PROXY_URL
                ok = _apply_wininet_options(flags, autoconfig_url=prev_pac, proxy_server=prev_srv, proxy_bypass=prev_ovr)
            else:
                ok = _apply_wininet_options(_PROXY_TYPE_DIRECT, autoconfig_url="")

            if ok:
                self._clear_backup()
            return ok, ("Windows sistem proxy ayarı geri yüklendi." if ok else "Sistem proxy ayarı geri yüklenemedi.")

    def cleanup_stale_if_needed(self):
        """Önceki beklenmedik kapanıştan kalmış qp-local.pac kaydı varsa temizler."""
        cur = _read_current_reg()
        if _is_our_pac_url(cur.get("autoconfig_url", "")):
            self.restore()
