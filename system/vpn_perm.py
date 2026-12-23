# -*- coding: utf-8 -*-
"""Kalıcı VPN yetkisi (1 kez kurulum): Windows Görev Zamanlayıcı + 127.0.0.1 yerel yardımcı istemcisi."""

import base64
import ctypes
import json
import os
import socket
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from system.shell import run_hidden

TASK_NAME = "QuantumProxy_VPN_Helper"
HELPER_HOST = "127.0.0.1"

_TASK_CACHE_TS = 0.0
_TASK_CACHE_VAL = False
_PING_CACHE_TS = 0.0
_PING_CACHE_VAL: dict = {"running": False, "is_admin": False, "pid": 0, "port": 0}


def _is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _pythonw_exe() -> Path:
    exe = Path(sys.executable)
    pw = exe.with_name("pythonw.exe")
    return pw if pw.is_file() else exe


def _invalidate_caches():
    global _TASK_CACHE_TS, _PING_CACHE_TS
    _TASK_CACHE_TS = 0.0
    _PING_CACHE_TS = 0.0


def _read_helper_conn(base_dir: Path) -> tuple[int, str]:
    vpn_dir = Path(base_dir) / "vpn"
    state_p = vpn_dir / "helper.json"
    tok_p = vpn_dir / "helper_token.txt"
    if not state_p.is_file() or not tok_p.is_file():
        return 0, ""
    try:
        data = json.loads(state_p.read_text(encoding="utf-8"))
        port = int(data.get("port", 0))
        token = tok_p.read_text(encoding="utf-8", errors="ignore").strip()
        return (port if 1024 <= port <= 65535 else 0), token
    except Exception:
        return 0, ""


def _helper_call(base_dir: Path, payload: dict, timeout: float = 2.0) -> dict | None:
    port, token = _read_helper_conn(base_dir)
    if not port or not token:
        return None
    body = dict(payload)
    body["token"] = token
    try:
        with socket.create_connection((HELPER_HOST, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall((json.dumps(body, ensure_ascii=False) + "\n").encode("utf-8"))
            buf = bytearray()
            while len(buf) < 16384:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                buf.extend(chunk)
                if b"\n" in chunk:
                    break
            raw = bytes(buf).split(b"\n", 1)[0].decode("utf-8", errors="ignore").strip()
            return json.loads(raw) if raw else None
    except Exception:
        return None


def helper_ping(base_dir: Path, timeout: float = 0.8) -> dict:
    """Yerel VPN yardımcısının canlı ve yönetici yetkili olup olmadığını yoklar."""
    res = _helper_call(base_dir, {"cmd": "ping"}, timeout=timeout)
    if isinstance(res, dict) and res.get("ok"):
        return {
            "running": True,
            "is_admin": bool(res.get("is_admin", False)),
            "pid": int(res.get("pid", 0)),
            "port": int(res.get("port", 0)),
        }
    return {"running": False, "is_admin": False, "pid": 0, "port": 0}


def helper_start_openvpn(
    base_dir: Path,
    exe_path: Path,
    config_path: Path,
    auth_path: Path,
    mgmt_port: int,
) -> tuple[bool, str, int]:
    """OpenVPN'i UAC sormadan yerel yönetici yardımcısı üzerinden başlatır."""
    res = _helper_call(
        base_dir,
        {
            "cmd": "start_openvpn",
            "exe_path": str(exe_path),
            "config_path": str(config_path),
            "auth_path": str(auth_path),
            "mgmt_port": int(mgmt_port),
        },
        timeout=5.0,
    )
    if not isinstance(res, dict):
        return False, "Kalıcı VPN yardımcısına ulaşılamadı.", 0
    return bool(res.get("ok")), str(res.get("msg", "")), int(res.get("pid", 0))


def helper_stop_openvpn(base_dir: Path) -> tuple[bool, str]:
    """Açık tüm OpenVPN süreçlerini yerel yönetici yardımcısı üzerinden kapatır."""
    res = _helper_call(base_dir, {"cmd": "stop_openvpn"}, timeout=5.0)
    if not isinstance(res, dict):
        return False, "Kalıcı VPN yardımcısına ulaşılamadı."
    return bool(res.get("ok")), str(res.get("msg", "Açık VPN bağlantıları kapatıldı."))


def helper_set_ttl(base_dir: Path, value: int) -> tuple[bool, str]:
    """Kalıcı yönetici yardımcısı üzerinden IPv4 TTL ve IPv6 Hop Limit değerlerini 65 veya 128 yapar."""
    if value not in (65, 128):
        return False, "Yalnızca 65 veya 128 TTL değeri desteklenir."
    payload = {"cmd": "fix_ttl"} if value == 65 else {"cmd": "set_ttl", "value": 128}
    res = _helper_call(base_dir, payload, timeout=8.0)
    if not isinstance(res, dict):
        return False, "Kalıcı VPN yardımcısına ulaşılamadı."
    return bool(res.get("ok")), str(res.get("msg", "TTL güncellendi."))


def helper_fix_ttl(base_dir: Path) -> tuple[bool, str]:
    """Kalıcı yönetici yardımcısı üzerinden IPv4 TTL ve IPv6 Hop Limit değerlerini 65 yapar."""
    return helper_set_ttl(base_dir, 65)


def set_ttl_system(base_dir: Path, value: int) -> tuple[bool, str]:
    """IPv4 TTL ve IPv6 Hop Limit'i 65 veya 128 (orijinal) yapar: önce kalıcı yardımcı, yoksa yönetici/UAC kullanır."""
    if value not in (65, 128):
        return False, "Yalnızca 65 veya 128 (Windows varsayılanı) TTL değeri desteklenir."
    ok_msg = (
        "IPv4 TTL ve IPv6 Hop Limit Windows varsayılanına (128) döndürüldü."
        if value == 128
        else "IPv4 TTL ve IPv6 Hop Limit 65 olarak ayarlandı."
    )
    if _is_admin():
        out4 = run_hidden(["netsh", "int", "ipv4", "set", "global", f"defaultcurhoplimit={value}"], timeout=6.0)
        out6 = run_hidden(["netsh", "int", "ipv6", "set", "global", f"defaultcurhoplimit={value}"], timeout=6.0)
        ok4 = ("tamam" in out4.lower()) or ("ok" in out4.lower()) or (out4.strip() == "")
        ok6 = ("tamam" in out6.lower()) or ("ok" in out6.lower()) or (out6.strip() == "")
        if ok4 and ok6:
            return True, ok_msg
        return False, f"TTL güncellenemedi: {(out4 + ' ' + out6).strip()[:160]}"

    ok_h, _ = ensure_helper_running(base_dir, wake_timeout=2.5)
    if ok_h:
        h_ok, h_msg = helper_set_ttl(base_dir, value)
        if h_ok or ("bilinmeyen komut" not in h_msg.lower()):
            return h_ok, h_msg

    cmd = f"/c netsh int ipv4 set global defaultcurhoplimit={value} & netsh int ipv6 set global defaultcurhoplimit={value}"
    try:
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", cmd, None, 0)
        if rc > 32:
            time.sleep(1.0)
            return True, ok_msg
        return False, "Yönetici izni reddedildi; TTL değiştirilemedi."
    except Exception as exc:
        return False, f"TTL ayarı başlatılamadı: {exc}"


def fix_ttl_65_system(base_dir: Path) -> tuple[bool, str]:
    """IPv4 TTL ve IPv6 Hop Limit'i 65 yapar."""
    return set_ttl_system(base_dir, 65)


def reset_ttl_default_system(base_dir: Path) -> tuple[bool, str]:
    """IPv4 TTL ve IPv6 Hop Limit'i Windows orijinal varsayılanına (128) döndürür."""
    return set_ttl_system(base_dir, 128)


def helper_shutdown(base_dir: Path) -> bool:
    """Kalıcı VPN yardımcısını temizce sonlandırır (kaldırma sırasında)."""
    res = _helper_call(base_dir, {"cmd": "shutdown"}, timeout=3.0)
    _invalidate_caches()
    return bool(isinstance(res, dict) and res.get("ok"))


def is_task_installed(force: bool = False) -> bool:
    """Windows Görev Zamanlayıcı'da QuantumProxy_VPN_Helper görevinin kurulu olup olmadığını döner."""
    global _TASK_CACHE_TS, _TASK_CACHE_VAL
    now = time.monotonic()
    if not force and (now - _TASK_CACHE_TS) < 8.0:
        return _TASK_CACHE_VAL
    out = run_hidden(["schtasks", "/Query", "/TN", TASK_NAME], timeout=3.0)
    ok = TASK_NAME.lower() in out.lower()
    _TASK_CACHE_VAL = ok
    _TASK_CACHE_TS = now
    return ok


def get_permanent_permission_status(base_dir: Path, force: bool = False) -> dict:
    """Arayüz için kalıcı yetki ve yardımcı servis durumunu önbellekli olarak döner."""
    global _PING_CACHE_TS, _PING_CACHE_VAL
    now = time.monotonic()
    if force or (now - _PING_CACHE_TS) >= 2.5:
        _PING_CACHE_VAL = helper_ping(base_dir, timeout=0.5)
        _PING_CACHE_TS = now
    proc_admin = _is_admin()
    installed = is_task_installed(force=force)
    st = _PING_CACHE_VAL
    ready = proc_admin or (st["running"] and st["is_admin"])
    return {
        "installed": installed,
        "helper_running": bool(st["running"]),
        "helper_admin": bool(st["is_admin"]),
        "process_admin": proc_admin,
        "ready_without_uac": ready,
    }


def ensure_helper_running(base_dir: Path, wake_timeout: float = 3.5) -> tuple[bool, str]:
    """Kalıcı VPN yardımcısı çalışıyorsa veya görev kuruluysa UAC sormadan hazır hale getirir."""
    st = helper_ping(base_dir, timeout=0.7)
    if st["running"] and st["is_admin"]:
        return True, "Kalıcı VPN yardımcısı hazır."

    if is_task_installed(force=True):
        run_hidden(["schtasks", "/Run", "/TN", TASK_NAME], timeout=4.0)
        deadline = time.monotonic() + wake_timeout
        while time.monotonic() < deadline:
            time.sleep(0.2)
            st = helper_ping(base_dir, timeout=0.6)
            if st["running"] and st["is_admin"]:
                _invalidate_caches()
                return True, "Kalıcı VPN yardımcısı başlatıldı."

    return False, "Kalıcı VPN yardımcısı çalışmıyor."


def _ps_encoded(script: str) -> str:
    return base64.b64encode(script.encode("utf-16le")).decode("ascii")


def _ps_quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _do_install_elevated(base_dir: Path) -> tuple[bool, str]:
    """Yönetici yetkisiyle Görev Zamanlayıcı kaydını oluşturur ve VPN yardımcısını hemen başlatır."""
    from vpn_helper import ensure_token

    base = Path(base_dir).resolve()
    vpn_dir = base / "vpn"
    ensure_token(vpn_dir)

    if getattr(sys, "frozen", False):
        exe_target = Path(sys.executable).resolve()
        arg_line = f'--vpn-helper "{base}"'
    else:
        helper_script = (base / "vpn_helper.py").resolve()
        if not helper_script.is_file():
            return False, "vpn_helper.py bulunamadı."
        exe_target = _pythonw_exe().resolve()
        arg_line = f'"{helper_script}" "{base}"'

    ps_script = f"""
$ErrorActionPreference = 'Stop'
$taskName = {_ps_quote(TASK_NAME)}
$curUser = "$env:USERDOMAIN\\$env:USERNAME"
$exePath = {_ps_quote(str(exe_target))}
$argLine = {_ps_quote(arg_line)}
$workDir = {_ps_quote(str(base))}

$action = New-ScheduledTaskAction -Execute $exePath -Argument $argLine -WorkingDirectory $workDir
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $curUser
$principal = New-ScheduledTaskPrincipal -UserId $curUser -LogonType Interactive -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries `
  -ExecutionTimeLimit ([TimeSpan]::Zero) `
  -MultipleInstances IgnoreNew `
  -RestartCount 3 `
  -RestartInterval (New-TimeSpan -Minutes 1)

Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 250
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null

# Mevcut kullanıcının gerektiğinde görevi UAC'siz uyandırabilmesi için görev dosyasına okuma/çalıştırma izni
$taskFile = Join-Path $env:SystemRoot ("System32\\Tasks\\" + $taskName)
if (Test-Path $taskFile) {{
  & icacls $taskFile /grant "${{curUser}}:(RX)" | Out-Null
}}

Start-ScheduledTask -TaskName $taskName
"""
    out = run_hidden(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", _ps_encoded(ps_script)],
        timeout=15.0,
    )
    _invalidate_caches()
    if not is_task_installed(force=True):
        return False, f"Görev Zamanlayıcı kaydı oluşturulamadı: {out.strip()[:180]}"

    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        st = helper_ping(base, timeout=0.6)
        if st["running"] and st["is_admin"]:
            _invalidate_caches()
            return True, "Kalıcı VPN yetkisi kuruldu. Artık yeniden başlatsanız bile izin istenmeyecek."
        time.sleep(0.2)

    return True, "Kalıcı VPN görevi kuruldu (yardımcı başlatılıyor)."


def _do_uninstall_elevated(base_dir: Path) -> tuple[bool, str]:
    """Yönetici yetkisiyle Görev Zamanlayıcı kaydını kaldırır ve yardımcı dosyalarını temizler."""
    base = Path(base_dir).resolve()
    helper_shutdown(base)
    ps_script = f"""
$ErrorActionPreference = 'SilentlyContinue'
Stop-ScheduledTask -TaskName {_ps_quote(TASK_NAME)}
Unregister-ScheduledTask -TaskName {_ps_quote(TASK_NAME)} -Confirm:$false
"""
    run_hidden(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", _ps_encoded(ps_script)],
        timeout=12.0,
    )
    vpn_dir = base / "vpn"
    for fname in ("helper.json", "helper_token.txt", "helper_setup_result.json"):
        try:
            (vpn_dir / fname).unlink(missing_ok=True)
        except OSError:
            pass
    _invalidate_caches()
    if is_task_installed(force=True):
        return False, "Görev Zamanlayıcı kaydı kaldırılamadı."
    return True, "Kalıcı VPN yetkisi kaldırıldı."


def _run_elevated_action(base_dir: Path, flag: str, wait_sec: float = 15.0) -> tuple[bool, str]:
    base = Path(base_dir).resolve()
    vpn_dir = base / "vpn"
    vpn_dir.mkdir(parents=True, exist_ok=True)
    result_path = vpn_dir / "helper_setup_result.json"
    result_path.unlink(missing_ok=True)

    if getattr(sys, "frozen", False):
        py_exe = Path(sys.executable).resolve()
        sub_flag = "--vpn-perm-install" if flag == "--install" else "--vpn-perm-uninstall"
        params = f'{sub_flag} "{base}"'
    else:
        py_exe = _pythonw_exe()
        script = Path(__file__).resolve()
        params = f'"{script}" {flag} "{base}"'

    shell32 = ctypes.windll.shell32
    shell32.ShellExecuteW.restype = ctypes.c_void_p
    rc = int(shell32.ShellExecuteW(None, "runas", str(py_exe), params, str(base), 0) or 0)
    if rc <= 32:
        if rc in (5, 1223):
            return False, "Yönetici izni (UAC) reddedildi. Kalıcı VPN yetkisi kurulamadı."
        return False, f"Yönetici kurulumu başlatılamadı (Windows kodu: {rc})."

    deadline = time.monotonic() + wait_sec
    while time.monotonic() < deadline:
        if result_path.is_file():
            try:
                data = json.loads(result_path.read_text(encoding="utf-8"))
                result_path.unlink(missing_ok=True)
                _invalidate_caches()
                return bool(data.get("ok")), str(data.get("msg", ""))
            except Exception:
                pass
        if flag == "--install":
            st = helper_ping(base, timeout=0.5)
            if st["running"] and st["is_admin"] and is_task_installed(force=True):
                _invalidate_caches()
                return True, "Kalıcı VPN yetkisi kuruldu. Artık yeniden başlatsanız bile izin istenmeyecek."
        time.sleep(0.2)

    _invalidate_caches()
    return False, "Kurulum zaman aşımına uğradı. Lütfen tekrar deneyin."


def install_permanent_helper(base_dir: Path) -> tuple[bool, str]:
    """Kalıcı VPN yetkisini tek seferlik UAC ile kurar (uygulama penceresini kapatmaz)."""
    from vpn_helper import ensure_token

    base = Path(base_dir).resolve()
    ensure_token(base / "vpn")
    if _is_admin():
        return _do_install_elevated(base)
    return _run_elevated_action(base, "--install")


def uninstall_permanent_helper(base_dir: Path) -> tuple[bool, str]:
    """Kalıcı VPN yetkisini kaldırır."""
    base = Path(base_dir).resolve()
    helper_shutdown(base)
    if _is_admin():
        return _do_uninstall_elevated(base)
    return _run_elevated_action(base, "--uninstall")


def run_cli_action(flag: str, base_dir: Path):
    """Yönetici izniyle çağrılan --install / --uninstall kurulumunu uygular ve sonucu yazar."""
    base = Path(base_dir).resolve()
    vpn_dir = base / "vpn"
    vpn_dir.mkdir(parents=True, exist_ok=True)
    result_path = vpn_dir / "helper_setup_result.json"

    if flag == "--install":
        ok, msg = _do_install_elevated(base)
    elif flag == "--uninstall":
        ok, msg = _do_uninstall_elevated(base)
    else:
        ok, msg = False, f"Geçersiz işlem: {flag}"

    try:
        result_path.write_text(
            json.dumps({"ok": ok, "msg": msg, "ts": time.time()}, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError:
        pass


def _cli_main():
    if len(sys.argv) < 3:
        return
    run_cli_action(sys.argv[1].strip().lower(), Path(sys.argv[2]))


if __name__ == "__main__":
    _cli_main()
