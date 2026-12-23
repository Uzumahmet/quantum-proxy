# -*- coding: utf-8 -*-
"""Quantum Proxy Kalıcı VPN Yardımcısı: 127.0.0.1 üzerinde token doğrulamalı, yalnızca OpenVPN başlatan yerel servis."""

import ctypes
import hmac
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

BASE_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from system.shell import run_hidden

MAX_REQ_BYTES = 8192
HELPER_HOST = "127.0.0.1"


def _is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _current_win_user() -> str:
    user = os.environ.get("USERNAME", "").strip()
    domain = os.environ.get("USERDOMAIN", "").strip()
    return f"{domain}\\{user}" if (user and domain) else (user or os.getlogin())


def ensure_token(vpn_dir: Path) -> str:
    """32 baytlık yerel iletişim jetonunu okur veya oluşturup icacls ile mevcut kullanıcıya kilitler."""
    vpn_dir.mkdir(parents=True, exist_ok=True)
    tok_path = vpn_dir / "helper_token.txt"
    if tok_path.is_file():
        tok = tok_path.read_text(encoding="utf-8", errors="ignore").strip()
        if len(tok) >= 32:
            return tok
    tok = secrets.token_hex(32)
    tok_path.write_text(tok, encoding="utf-8")
    try:
        principal = _current_win_user()
        run_hidden(["icacls", str(tok_path), "/inheritance:r", "/grant:r", f"{principal}:(R,W)"], timeout=5.0)
    except Exception:
        pass
    return tok


class VPNHelperServer:
    """Sadece 127.0.0.1 üzerinden doğrulanmış OpenVPN başlatma/durdurma isteklerini işler."""

    def __init__(self, base_dir: Path, token: str | None = None, launcher=None):
        self.base_dir = Path(base_dir).resolve()
        self.vpn_dir = self.base_dir / "vpn"
        self.ovpn_root = (self.base_dir / "OpenVPN").resolve()
        self.auth_expected = (self.vpn_dir / "auth.txt").resolve()
        self.state_path = self.vpn_dir / "helper.json"
        self.token = token or ensure_token(self.vpn_dir)
        self._launcher = launcher
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._srv: socket.socket | None = None
        self._stop = threading.Event()
        self.port: int = 0

    def _validate_start_args(self, req: dict) -> tuple[bool, str, Path | None, Path | None, int]:
        exe_raw = str(req.get("exe_path", "") or "").strip()
        cfg_raw = str(req.get("config_path", "") or "").strip()
        auth_raw = str(req.get("auth_path", "") or "").strip()
        try:
            mgmt_port = int(req.get("mgmt_port", 0))
        except (TypeError, ValueError):
            mgmt_port = 0

        if not (1024 <= mgmt_port <= 65535):
            return False, "Geçersiz management portu.", None, None, 0

        try:
            exe_p = Path(exe_raw).resolve()
            cfg_p = Path(cfg_raw).resolve()
            auth_p = Path(auth_raw).resolve()
        except OSError:
            return False, "Geçersiz dosya yolu.", None, None, 0

        if not exe_p.is_file() or exe_p.name.lower() != "openvpn.exe":
            return False, "Yalnızca geçerli openvpn.exe başlatılabilir.", None, None, 0
        if not cfg_p.is_file() or cfg_p.suffix.lower() != ".ovpn":
            return False, "Geçerli .ovpn dosyası bulunamadı.", None, None, 0
        if not cfg_p.is_relative_to(self.ovpn_root):
            return False, "Yapılandırma dosyası OpenVPN klasörü dışında olamaz.", None, None, 0
        if auth_p != self.auth_expected or not auth_p.is_file():
            return False, "Geçerli vpn\\auth.txt dosyası bulunamadı.", None, None, 0

        return True, "OK", exe_p, cfg_p, mgmt_port

    def _is_any_openvpn_running(self) -> bool:
        out = run_hidden(["tasklist", "/FI", "IMAGENAME eq openvpn.exe", "/NH"], timeout=3.0)
        return "openvpn.exe" in out.lower()

    def _stop_openvpn_locked(self, force_flush: bool = True):
        proc = self._proc
        self._proc = None
        had_proc = False
        if proc is not None:
            had_proc = True
            try:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if self._launcher is None:
            still_running = self._is_any_openvpn_running()
            if still_running:
                run_hidden(["taskkill", "/F", "/T", "/IM", "openvpn.exe"], timeout=5.0)
            if still_running or (had_proc and force_flush):
                run_hidden(["ipconfig", "/flushdns"], timeout=4.0)

    def _handle_command(self, req: dict) -> dict:
        if not isinstance(req, dict):
            return {"ok": False, "msg": "Geçersiz istek."}
        tok = str(req.get("token", "") or "")
        if not hmac.compare_digest(tok, self.token):
            return {"ok": False, "msg": "Yetkisiz yerel istek."}

        cmd = str(req.get("cmd", "") or "").strip().lower()
        if cmd == "ping":
            return {"ok": True, "is_admin": _is_admin(), "pid": os.getpid(), "port": self.port}

        if cmd == "start_openvpn":
            ok, msg, exe_p, cfg_p, mgmt_port = self._validate_start_args(req)
            if not ok or exe_p is None or cfg_p is None:
                return {"ok": False, "msg": msg}
            launch_cmd = [
                str(exe_p),
                "--config", str(cfg_p),
                "--auth-user-pass", str(self.auth_expected),
                "--management", HELPER_HOST, str(mgmt_port),
                "--management-hold",
                "--connect-retry", "1",
                "--verb", "3",
            ]
            with self._lock:
                self._stop_openvpn_locked(force_flush=False)
                if self._launcher is not None:
                    pid = int(self._launcher(exe_p, launch_cmd, cfg_p.parent))
                    return {"ok": True, "pid": pid, "msg": "OpenVPN başlatıldı."}
                try:
                    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
                    proc = subprocess.Popen(
                        launch_cmd,
                        cwd=str(cfg_p.parent),
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=flags,
                    )
                    self._proc = proc
                    return {"ok": True, "pid": proc.pid, "msg": "OpenVPN başlatıldı."}
                except OSError as exc:
                    return {"ok": False, "msg": f"OpenVPN başlatılamadı: {exc}"}

        if cmd == "stop_openvpn":
            with self._lock:
                self._stop_openvpn_locked()
            return {"ok": True, "msg": "Açık VPN bağlantıları kapatıldı."}

        if cmd in ("fix_ttl", "set_ttl"):
            try:
                ttl_val = 65 if cmd == "fix_ttl" else int(req.get("value", 0))
            except (TypeError, ValueError):
                ttl_val = 0
            if ttl_val not in (65, 128):
                return {"ok": False, "msg": "Yalnızca 65 veya 128 (Windows varsayılanı) TTL değerine izin verilir."}
            ok_msg = (
                "IPv4 TTL ve IPv6 Hop Limit Windows varsayılanına (128) döndürüldü."
                if ttl_val == 128
                else "IPv4 TTL ve IPv6 Hop Limit 65 olarak ayarlandı."
            )
            if self._launcher is not None:
                return {"ok": True, "msg": ok_msg}
            if not _is_admin():
                return {"ok": False, "msg": "TTL ayarı için yönetici yetkisi gerekiyor."}
            out4 = run_hidden(["netsh", "int", "ipv4", "set", "global", f"defaultcurhoplimit={ttl_val}"], timeout=6.0)
            out6 = run_hidden(["netsh", "int", "ipv6", "set", "global", f"defaultcurhoplimit={ttl_val}"], timeout=6.0)
            ok4 = ("tamam" in out4.lower()) or ("ok" in out4.lower()) or (out4.strip() == "")
            ok6 = ("tamam" in out6.lower()) or ("ok" in out6.lower()) or (out6.strip() == "")
            if ok4 and ok6:
                return {"ok": True, "msg": ok_msg}
            return {"ok": False, "msg": f"TTL ayarlanamadı: {(out4 + ' ' + out6).strip()[:160]}"}

        if cmd == "shutdown":
            with self._lock:
                self._stop_openvpn_locked()
            self._stop.set()
            return {"ok": True, "msg": "Yardımcı kapatılıyor."}

        return {"ok": False, "msg": f"Bilinmeyen komut: {cmd}"}

    def _serve_client(self, conn: socket.socket):
        try:
            conn.settimeout(4.0)
            buf = bytearray()
            while len(buf) < MAX_REQ_BYTES:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                buf.extend(chunk)
                if b"\n" in chunk:
                    break
            raw = bytes(buf).split(b"\n", 1)[0].decode("utf-8", errors="ignore").strip()
            req = json.loads(raw) if raw else {}
            res = self._handle_command(req)
        except Exception as exc:
            res = {"ok": False, "msg": f"İstek işlenemedi: {exc}"}
        try:
            conn.sendall((json.dumps(res, ensure_ascii=False) + "\n").encode("utf-8"))
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _write_state(self):
        payload = {
            "port": self.port,
            "pid": os.getpid(),
            "is_admin": _is_admin(),
            "started_at": time.time(),
        }
        tmp = self.state_path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.state_path)
        except OSError:
            pass

    def _clear_state(self):
        try:
            if self.state_path.exists():
                cur = json.loads(self.state_path.read_text(encoding="utf-8"))
                if int(cur.get("pid", 0)) == os.getpid():
                    self.state_path.unlink(missing_ok=True)
        except Exception:
            pass

    def start_in_background(self) -> int:
        """Sunucuyu rastgele boş yerel portta başlatır (birim testleri ve arka plan için)."""
        self.vpn_dir.mkdir(parents=True, exist_ok=True)
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((HELPER_HOST, 0))
        srv.listen(8)
        srv.settimeout(0.5)
        self._srv = srv
        self.port = int(srv.getsockname()[1])
        self._write_state()
        threading.Thread(target=self._accept_loop, daemon=True, name="VPNHelperAccept").start()
        return self.port

    def _accept_loop(self):
        assert self._srv is not None
        try:
            while not self._stop.is_set():
                try:
                    conn, addr = self._srv.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                if addr[0] != HELPER_HOST:
                    conn.close()
                    continue
                threading.Thread(target=self._serve_client, args=(conn,), daemon=True).start()
        finally:
            try:
                self._srv.close()
            except OSError:
                pass
            self._clear_state()

    def serve_forever(self):
        self.start_in_background()
        while not self._stop.is_set():
            self._stop.wait(timeout=0.5)

    def stop(self):
        self._stop.set()
        if self._srv:
            try:
                self._srv.close()
            except OSError:
                pass
        with self._lock:
            self._stop_openvpn_locked()
        self._clear_state()


def _existing_helper_alive(base_dir: Path) -> bool:
    """Başka bir sağlıklı yardımcı zaten çalışıyorsa çift süreç başlatmayı önler."""
    from system.vpn_perm import helper_ping

    st = helper_ping(base_dir, timeout=0.8)
    return bool(st.get("running") and st.get("is_admin"))


def run_helper_server(base_dir: Path):
    """Kalıcı VPN yardımcısını belirtilen veri klasörü için çalıştırır (EXE ve script uyumlu)."""
    base = Path(base_dir).resolve()
    if _existing_helper_alive(base):
        return
    server = VPNHelperServer(base)
    server.serve_forever()


def main():
    base = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else BASE_DIR
    run_helper_server(base)


if __name__ == "__main__":
    main()
