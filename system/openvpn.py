# -*- coding: utf-8 -*-
"""OpenVPN istemci yöneticisi: tek seferlik yönetici başlatma, rastgele boş management portu, icacls auth.txt."""

import ctypes
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from core.stats import format_bytes
from system.leakcheck import detect_active_vpn
from system.shell import run_hidden
from system.vpn_perm import (
    ensure_helper_running,
    get_permanent_permission_status,
    helper_start_openvpn,
    helper_stop_openvpn,
)

DEFAULT_OPENVPN_EXE = r"C:\Program Files\OpenVPN\bin\openvpn.exe"
MGMT_HOST = "127.0.0.1"
CONNECT_TIMEOUT_SEC = 18.0

_DRV_CACHE_TS = 0.0
_DRV_CACHE_VAL: tuple[bool, str] = (False, "")


def detect_openvpn_driver(force: bool = False) -> tuple[bool, str]:
    """Windows'ta OpenVPN sanal ağ sürücüsünün (DCO, TAP-Windows veya Wintun) kurulu olup olmadığını yoklar."""
    global _DRV_CACHE_TS, _DRV_CACHE_VAL
    now = time.monotonic()
    if not force and (now - _DRV_CACHE_TS) < 15.0:
        return _DRV_CACHE_VAL
    found = (False, "")
    try:
        import winreg

        checks = (
            ("ovpn-dco", "OpenVPN DCO"),
            ("ovpn-dco-v2", "OpenVPN DCO"),
            ("tap0901", "TAP-Windows"),
            ("Wintun", "Wintun"),
        )
        for svc, label in checks:
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Services\{svc}"):
                    found = (True, label)
                    break
            except OSError:
                continue
    except Exception:
        pass
    _DRV_CACHE_VAL = found
    _DRV_CACHE_TS = now
    return found


def detect_default_openvpn_exe(base_dir: Path) -> str:
    """Önce taşınabilir/kurulu openvpn_bin\\openvpn.exe'yi, yoksa Program Files yolunu döner."""
    candidates = [Path(base_dir) / "openvpn_bin" / "openvpn.exe"]
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "openvpn_bin" / "openvpn.exe")
    for p in candidates:
        if p.is_file():
            return str(p.resolve())
    return DEFAULT_OPENVPN_EXE


def is_admin() -> bool:
    """Mevcut Windows sürecinin yönetici (elevated) yetkisiyle çalışıp çalışmadığını döner."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(entry_script: Path) -> tuple[bool, str]:
    """Uygulamayı ShellExecuteW 'runas' ile bir kez yönetici olarak yeniden başlatır."""
    if getattr(sys, "frozen", False) or entry_script.suffix.lower() == ".exe":
        launcher_exe = entry_script.resolve()
        params = "--elevated-vpn"
    else:
        exe = Path(sys.executable)
        pythonw = exe.with_name("pythonw.exe")
        launcher_exe = pythonw if pythonw.is_file() else exe
        params = f'"{entry_script}" --elevated-vpn'
    shell32 = ctypes.windll.shell32
    shell32.ShellExecuteW.restype = ctypes.c_void_p
    rc = int(shell32.ShellExecuteW(None, "runas", str(launcher_exe), params, str(entry_script.parent), 1) or 0)
    if rc <= 32:
        if rc in (5, 1223):
            return False, "Yönetici izni (UAC) reddedildi. OpenVPN için yönetici yetkisi gereklidir."
        return False, f"Yönetici olarak yeniden başlatılamadı (Windows kodu: {rc})."
    return True, "Yönetici izniyle yeniden başlatılıyor..."


def pick_free_local_port() -> int:
    """Management arayüzü için 127.0.0.1 üzerinde rastgele boş TCP portu seçer."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((MGMT_HOST, 0))
        return int(s.getsockname()[1])


def _current_win_user() -> str:
    user = os.environ.get("USERNAME", "").strip()
    domain = os.environ.get("USERDOMAIN", "").strip()
    if user and domain:
        return f"{domain}\\{user}"
    return user or os.getlogin()


def write_auth_file(auth_path: Path, username: str, password: str) -> tuple[bool, str]:
    """Kullanıcı adı ve şifreyi iki satır halinde vpn\\auth.txt'ye yazar, icacls ile mevcut kullanıcıya kilitler."""
    try:
        expected = f"{username.strip()}\n{password}\n"
        if auth_path.is_file():
            try:
                if auth_path.read_text(encoding="utf-8", errors="ignore") == expected:
                    return True, "OK"
            except OSError:
                pass
        auth_path.parent.mkdir(parents=True, exist_ok=True)
        auth_path.write_text(expected, encoding="utf-8")
        principal = _current_win_user()
        run_hidden(["icacls", str(auth_path), "/inheritance:r", "/grant:r", f"{principal}:(R,W)"], timeout=5.0)
        return True, "OK"
    except Exception:
        return False, "vpn\\auth.txt dosyası yazılamadı veya erişim izinleri ayarlanamadı."


def read_saved_auth(auth_path: Path) -> tuple[str, str]:
    """Kayıtlı vpn\\auth.txt dosyasından (kullanıcı, şifre) okur; asla loglanmaz."""
    if not auth_path.exists():
        return "", ""
    try:
        lines = auth_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        return (lines[0].strip() if len(lines) >= 1 else ""), (lines[1] if len(lines) >= 2 else "")
    except Exception:
        return "", ""


def is_any_openvpn_running() -> bool:
    """Sistemde çalışan herhangi bir openvpn.exe süreci olup olmadığını denetler."""
    out = run_hidden(["tasklist", "/FI", "IMAGENAME eq openvpn.exe", "/NH"], timeout=3.0)
    return "openvpn.exe" in out.lower()


def kill_all_openvpn(allow_uac: bool = False, base_dir: Path | None = None) -> tuple[bool, str]:
    """Arka planda kalmış tüm openvpn.exe süreçlerini sonlandırır ve DNS önbelleğini temizler."""
    if not is_any_openvpn_running():
        return True, "Açık OpenVPN süreci bulunamadı."
    # Kalıcı yönetici yardımcısı açıksa UAC sormadan temizle
    if base_dir is not None:
        h_ok, _ = helper_stop_openvpn(base_dir)
        if h_ok:
            time.sleep(0.2)
            if not is_any_openvpn_running():
                return True, "Açık tüm VPN bağlantıları kapatıldı."
    run_hidden(["taskkill", "/F", "/T", "/IM", "openvpn.exe"], timeout=5.0)
    time.sleep(0.25)
    if is_any_openvpn_running() and allow_uac:
        try:
            shell32 = ctypes.windll.shell32
            shell32.ShellExecuteW.restype = ctypes.c_void_p
            rc = int(shell32.ShellExecuteW(None, "runas", "taskkill.exe", "/F /T /IM openvpn.exe", None, 0) or 0)
            if rc > 32:
                time.sleep(0.7)
        except Exception:
            pass
    run_hidden(["ipconfig", "/flushdns"], timeout=4.0)
    if is_any_openvpn_running():
        return False, "Bazı OpenVPN süreçleri yönetici yetkisi gerektiği için kapatılamadı."
    return True, "Açık tüm VPN bağlantıları kapatıldı."


class OpenVPNManager:
    """OpenVPN sürecini rastgele boş 127.0.0.1 management portu üzerinden yönetir."""

    def __init__(
        self,
        base_dir: Path,
        mgmt_host: str = MGMT_HOST,
        mgmt_port: int | None = None,
        connect_timeout: float = CONNECT_TIMEOUT_SEC,
        on_state_change=None,
        on_session_end=None,
    ):
        self.base_dir = Path(base_dir)
        self.vpn_dir = self.base_dir / "vpn"
        self.vpn_dir.mkdir(parents=True, exist_ok=True)
        self.auth_path = self.vpn_dir / "auth.txt"

        self.mgmt_host = mgmt_host
        self._fixed_mgmt_port = mgmt_port  # Testler için sabit port, üretimde None (rastgele boş port)
        self.mgmt_port = int(mgmt_port) if mgmt_port else 0
        self.connect_timeout = float(connect_timeout)
        self._on_state_change = on_state_change
        self._on_session_end = on_session_end

        self._lock = threading.Lock()
        self._sock: socket.socket | None = None
        self._proc: subprocess.Popen | None = None
        self._launched_via_helper: bool = False
        self._stop_evt = threading.Event()
        self._connected_evt = threading.Event()
        self._failed_evt = threading.Event()
        self._exited_evt = threading.Event()
        self._thread: threading.Thread | None = None

        self.state: str = "Kesildi"
        self.detail: str = ""
        self.server_ip: str = ""
        self.local_ip: str = ""
        self.connected_since: float | None = None
        self.rx_bytes: int = 0
        self.tx_bytes: int = 0
        self.last_error: str = ""
        self.last_auth_failed: bool = False
        self.adapter_ok: bool = False
        self.adapter_name: str = ""
        self.active_server: dict | None = None
        self.selection_reason: str = ""
        self._session_recorded = True
        self._auto_record = True
        self._user_stopping = False
        self._assign_ip_ts: float | None = None

    def build_launch_cmd(self, exe_path: Path, ovpn_path: Path, port: int) -> list[str]:
        """İstenen OpenVPN komut listesini üretir."""
        return [
            str(exe_path),
            "--config", str(ovpn_path),
            "--auth-user-pass", str(self.auth_path),
            "--management", self.mgmt_host, str(port),
            "--management-hold",
            "--connect-retry", "1",
            "--verb", "3",
        ]

    def _emit_change(self):
        if self._on_state_change:
            try:
                self._on_state_change()
            except Exception:
                pass

    def enable_session_recording(self):
        """Akıllı Bağlan seçimi kesinleştikten sonra oturum bitiş kaydını etkinleştirir."""
        with self._lock:
            self._auto_record = True

    def is_configuring(self) -> bool:
        """OpenVPN sunucu onayını alıp Windows IP/DNS/rota kurulumuna geçtiyse True döner."""
        with self._lock:
            return self.state == "Bağlanıyor" and self.detail in ("GET_CONFIG", "ASSIGN_IP", "ADD_ROUTES")

    def _record_session_end(self, end_reason: str):
        with self._lock:
            if not self._auto_record or self._session_recorded or not self.active_server:
                return
            self._session_recorded = True
            srv = dict(self.active_server)
            dur = max(0.0, time.time() - self.connected_since) if self.connected_since else 0.0
            was_ok = self.connected_since is not None
        if self._on_session_end:
            try:
                self._on_session_end(srv, was_ok, dur, end_reason)
            except Exception:
                pass

    def connect_server(
        self,
        exe_path_str: str,
        server: dict,
        username: str,
        password: str,
        timeout_sec: float | None = None,
        reason: str = "",
        launcher=None,
        auto_record: bool = True,
    ) -> tuple[bool, str]:
        """Belirtilen sunucuya OpenVPN sürecini başlatır; arayüzü dondurmaz."""
        exe_path = Path((exe_path_str or DEFAULT_OPENVPN_EXE).strip())
        if not exe_path.is_file() or exe_path.suffix.lower() != ".exe":
            msg = "OpenVPN (openvpn.exe) bulunamadı. Lütfen geçerli dosya yolunu seçin."
            self._set_error(msg)
            return False, msg

        ovpn_path = Path(server.get("path", ""))
        if not ovpn_path.is_file():
            msg = "Seçilen .ovpn yapılandırma dosyası bulunamadı."
            self._set_error(msg)
            return False, msg

        user = (username or "").strip()
        pwd = password if password else ""
        if not pwd and user:
            saved_u, saved_p = read_saved_auth(self.auth_path)
            if saved_u == user and saved_p:
                pwd = saved_p
        if not user or not pwd:
            msg = "OpenVPN kullanıcı adı ve şifresini girin."
            self._set_error(msg)
            return False, msg

        ok_auth, auth_err = write_auth_file(self.auth_path, user, pwd)
        if not ok_auth:
            self._set_error(auth_err)
            return False, auth_err

        # Önceki oturum açıksa temiz kes
        if self.state != "Kesildi" or self._proc is not None:
            self.disconnect(wait=True, end_reason="değiştirildi")

        port = int(self._fixed_mgmt_port) if self._fixed_mgmt_port else pick_free_local_port()
        self.mgmt_port = port
        cmd = self.build_launch_cmd(exe_path, ovpn_path, port)
        connect_limit = float(timeout_sec) if timeout_sec else self.connect_timeout

        proc = None
        launched_via_helper = False
        if launcher is not None:
            rc = int(launcher(exe_path, cmd, ovpn_path.parent))
            if rc <= 32:
                msg = "Yönetici izni (UAC) reddedildi." if rc in (5, 1223) else f"OpenVPN başlatılamadı (kod: {rc})."
                self._set_error(msg)
                return False, msg
        else:
            # Uygulama yönetici değilse kalıcı VPN yardımcısı üzerinden UAC'siz başlat
            used_helper = False
            if not is_admin():
                h_ready, _ = ensure_helper_running(self.base_dir)
                if h_ready:
                    h_ok, h_msg, _ = helper_start_openvpn(self.base_dir, exe_path, ovpn_path, self.auth_path, port)
                    if not h_ok:
                        self._set_error(h_msg)
                        return False, h_msg
                    used_helper = True
                    launched_via_helper = True
            if not used_helper:
                try:
                    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
                    proc = subprocess.Popen(
                        cmd,
                        cwd=str(ovpn_path.parent),
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=flags,
                    )
                except OSError as exc:
                    msg = f"OpenVPN başlatılamadı: {exc}"
                    self._set_error(msg)
                    return False, msg

        with self._lock:
            self._proc = proc
            self._launched_via_helper = launched_via_helper
            self.state = "Bağlanıyor"
            self.detail = "Başlatılıyor"
            self.server_ip = server.get("remote_host", "")
            self.local_ip = ""
            self.connected_since = None
            self.rx_bytes = 0
            self.tx_bytes = 0
            self.last_error = ""
            self.last_auth_failed = False
            self.active_server = dict(server)
            self.selection_reason = reason or server.get("reason", "")
            self._session_recorded = False
            self._auto_record = bool(auto_record)
            self._user_stopping = False
            self._assign_ip_ts = None

        self._stop_evt.clear()
        self._connected_evt.clear()
        self._failed_evt.clear()
        self._exited_evt.clear()
        self._thread = threading.Thread(target=self._mgmt_loop, args=(connect_limit,), daemon=True)
        self._thread.start()
        self._emit_change()
        return True, f"OpenVPN bağlanıyor ({server.get('country', '')} - {server.get('server_name', '')})..."

    def wait_until_connected(self, timeout_sec: float = 16.0, cancel_evt: threading.Event | None = None) -> bool:
        """Akıllı Bağlan Aşama 3 için bağlanma sonucunu bekler; IP/DNS kurulumu sürerken ek süre tanır."""
        start = time.monotonic()
        hard_deadline = start + timeout_sec + 16.0
        soft_deadline = start + timeout_sec
        while time.monotonic() < hard_deadline:
            if cancel_evt and cancel_evt.is_set():
                return False
            if self._connected_evt.is_set():
                return True
            if self._failed_evt.is_set():
                return False
            if time.monotonic() >= soft_deadline and not self.is_configuring():
                return False
            time.sleep(0.1)
        return self._connected_evt.is_set()

    def disconnect(self, wait: bool = False, end_reason: str = "kullanıcı kesti", force_cleanup: bool = True) -> tuple[bool, str]:
        """Management üzerinden signal SIGTERM gönderir, temiz rota kapanışını bekler ve açık süreç bırakmaz."""
        with self._lock:
            self._user_stopping = True
            via_helper = self._launched_via_helper
            self._launched_via_helper = False
            th = self._thread
        self._record_session_end(end_reason)
        sent = self._send_sigterm()
        if sent and th is not None and th.is_alive():
            # OpenVPN'in SIGTERM sonrası route DELETE + netsh DNS/IP temizliğini tamamlaması için bekle (~0.5-0.9 sn)
            self._exited_evt.wait(timeout=1.6)
        self._stop_evt.set()
        self._close_socket()
        self._terminate_process()
        if force_cleanup and (via_helper or is_any_openvpn_running()):
            grace = time.monotonic() + (1.4 if sent else 0.4)
            while time.monotonic() < grace and is_any_openvpn_running():
                time.sleep(0.15)
            if is_any_openvpn_running():
                kill_all_openvpn(allow_uac=False, base_dir=self.base_dir)
        if wait and th is not None and th.is_alive():
            th.join(timeout=1.5)
        with self._lock:
            self.state = "Kesildi"
            self.detail = ""
            self.local_ip = ""
            self.connected_since = None
            self.rx_bytes = 0
            self.tx_bytes = 0
            self.adapter_ok = False
        self._emit_change()
        return True, "Güvenli bağlantı kesildi." if sent else "VPN durduruldu."

    def _terminate_process(self):
        with self._lock:
            proc = self._proc
            self._proc = None
        if proc is None:
            return
        try:
            proc.wait(timeout=1.5)
        except Exception:
            try:
                proc.terminate()
                proc.wait(timeout=1.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _set_error(self, msg: str):
        with self._lock:
            self.last_error = msg
            if self.state != "Bağlı":
                self.state = "Kesildi"
        self._failed_evt.set()
        self._emit_change()

    def _close_socket(self):
        with self._lock:
            s = self._sock
            self._sock = None
        if s is not None:
            try:
                s.close()
            except Exception:
                pass

    def _send_cmd(self, sock: socket.socket, cmd: str) -> bool:
        try:
            sock.sendall((cmd + "\r\n").encode("ascii"))
            return True
        except OSError:
            return False

    def _send_sigterm(self) -> bool:
        with self._lock:
            s = self._sock
            port = self.mgmt_port
        if s is not None and self._send_cmd(s, "signal SIGTERM"):
            return True
        if port > 0:
            try:
                with socket.create_connection((self.mgmt_host, port), timeout=1.0) as tmp:
                    tmp.settimeout(1.0)
                    return self._send_cmd(tmp, "signal SIGTERM")
            except OSError:
                return False
        return False

    def _connect_mgmt_socket(self, start_ts: float, limit_sec: float) -> socket.socket | None:
        while not self._stop_evt.is_set():
            rem = limit_sec - (time.monotonic() - start_ts)
            if rem <= 0:
                return None
            with self._lock:
                proc = self._proc
            if proc is not None and proc.poll() is not None:
                return None
            try:
                sock = socket.create_connection((self.mgmt_host, self.mgmt_port), timeout=min(0.4, max(0.1, rem)))
                sock.settimeout(0.6)
                return sock
            except OSError:
                self._stop_evt.wait(min(0.06, max(0.03, rem)))
        return None

    def _mgmt_loop(self, limit_sec: float):
        start_ts = time.monotonic()
        sock = self._connect_mgmt_socket(start_ts, limit_sec)
        if sock is None:
            if not self._stop_evt.is_set() and not self._user_stopping:
                self._record_session_end("başarısız")
                self._terminate_process()
                self._set_error(f"Bağlantı zaman aşımı ({int(limit_sec)} sn): OpenVPN yönetim portuna ulaşılamadı.")
            self._exited_evt.set()
            return

        with self._lock:
            self._sock = sock
        self._send_cmd(sock, "state on")
        self._send_cmd(sock, "bytecount 2")
        self._send_cmd(sock, "hold off")
        self._send_cmd(sock, "hold release")
        self._send_cmd(sock, "state")

        buf = ""
        try:
            while not self._stop_evt.is_set():
                with self._lock:
                    connecting = self.state == "Bağlanıyor"
                    detail = self.detail
                    assign_ts = self._assign_ip_ts
                    stopping = self._user_stopping
                if connecting and not stopping:
                    elapsed = time.monotonic() - start_ts
                    # Sunucudan hiç yanıt gelmiyorsa (WAIT/CONNECTING) hızlı ele
                    if detail in ("", "Başlatılıyor", "CONNECTING", "WAIT") and limit_sec >= 12.0 and elapsed > 9.0:
                        self._send_cmd(sock, "signal SIGTERM")
                        self._record_session_end("başarısız")
                        self._set_error("Bağlantı zaman aşımı: sunucudan yanıt alınamadı.")
                        return
                    # IP/DNS/rota kurulumu (ASSIGN_IP / ADD_ROUTES) başladıysa Windows netsh bitene kadar ek süre tanı
                    eff_limit = max(limit_sec, (assign_ts - start_ts) + 18.0) if assign_ts else limit_sec
                    if elapsed > eff_limit:
                        self._send_cmd(sock, "signal SIGTERM")
                        self._record_session_end("başarısız")
                        self._set_error(f"Bağlantı zaman aşımı ({int(eff_limit)} sn): sunucuya bağlanılamadı.")
                        return
                try:
                    chunk = sock.recv(4096)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if not chunk:
                    break
                buf += chunk.decode("utf-8", errors="ignore")
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    if self._process_mgmt_line(line.strip(), sock):
                        return
        finally:
            self._close_socket()
            self._exited_evt.set()
            if not self._stop_evt.is_set() and not self._user_stopping:
                with self._lock:
                    was_connected = self.connected_since is not None
                    self.state = "Kesildi"
                self._record_session_end("koptu" if was_connected else "başarısız")
                self._terminate_process()
                with self._lock:
                    self.connected_since = None
                    if not self.last_error:
                        self.last_error = "OpenVPN bağlantısı koptu."
                self._failed_evt.set()
                self._emit_change()

    def _process_mgmt_line(self, line: str, sock: socket.socket) -> bool:
        if not line:
            return False
        if line.startswith(">HOLD:"):
            self._send_cmd(sock, "hold off")
            self._send_cmd(sock, "hold release")
            return False
        if line.startswith(">BYTECOUNT:"):
            parts = line[11:].split(",")
            if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
                with self._lock:
                    self.rx_bytes = int(parts[0])
                    self.tx_bytes = int(parts[1])
            return False
        if (line.startswith(">PASSWORD:") and "Verification Failed" in line) or "AUTH_FAILED" in line:
            with self._lock:
                self.last_auth_failed = True
            self._send_cmd(sock, "signal SIGTERM")
            self._record_session_end("yetki reddi")
            self._set_error("Kimlik doğrulama hatası: OpenVPN kullanıcı adı veya şifre geçersiz.")
            return True
        if line.startswith(">STATE:"):
            return self._handle_state_fields(line[7:].split(","), sock)
        if "," in line and line.split(",", 1)[0].isdigit():
            return self._handle_state_fields(line.split(","), sock)
        return False

    def _handle_state_fields(self, fields: list[str], sock: socket.socket) -> bool:
        if len(fields) < 2:
            return False
        ts_raw, st = fields[0].strip(), fields[1].strip().upper()
        desc = fields[2].strip() if len(fields) > 2 else ""
        local_ip = fields[3].strip() if len(fields) > 3 else ""
        remote_ip = fields[4].strip() if len(fields) > 4 else ""

        desc_up = desc.upper()
        if "AUTH_FAILED" in desc_up or "AUTH-FAILURE" in desc_up:
            with self._lock:
                self.last_auth_failed = True
            self._send_cmd(sock, "signal SIGTERM")
            self._record_session_end("yetki reddi")
            self._set_error("Kimlik doğrulama hatası: OpenVPN kullanıcı adı veya şifre reddedildi.")
            return True

        changed = False
        with self._lock:
            prev = self.state
            self.detail = st
            if st in ("ASSIGN_IP", "ADD_ROUTES") and self._assign_ip_ts is None:
                self._assign_ip_ts = time.monotonic()
            if st == "CONNECTED":
                self.state = "Bağlı"
                self.server_ip = remote_ip or self.server_ip
                self.local_ip = local_ip or self.local_ip
                if self.connected_since is None:
                    self.connected_since = float(ts_raw) if ts_raw.isdigit() else time.time()
                self.last_error = ""
                self.last_auth_failed = False
            elif st == "EXITING":
                self.state = "Kesildi"
            else:
                self.state = "Bağlanıyor"
                if remote_ip:
                    self.server_ip = remote_ip
            changed = (self.state != prev)

        if st == "CONNECTED":
            self._connected_evt.set()
            threading.Thread(target=self.refresh_adapter_status, daemon=True).start()
        if changed:
            self._emit_change()
        return st == "EXITING"

    def refresh_adapter_status(self) -> tuple[bool, str]:
        ok, name = detect_active_vpn()
        with self._lock:
            prev_ok = self.adapter_ok
            self.adapter_ok = ok
            self.adapter_name = name
        if ok != prev_ok:
            self._emit_change()
        return ok, name

    def is_vpn_secure(self, require_adapter: bool = True) -> bool:
        with self._lock:
            if self.state != "Bağlı":
                return False
            return self.adapter_ok if require_adapter else True

    def get_snapshot(self, exe_path_str: str = DEFAULT_OPENVPN_EXE) -> dict:
        exe_clean = (exe_path_str or DEFAULT_OPENVPN_EXE).strip()
        saved_u, saved_p = read_saved_auth(self.auth_path)
        perm = get_permanent_permission_status(self.base_dir)
        drv_ok, drv_name = detect_openvpn_driver()
        with self._lock:
            uptime = int(max(0.0, time.time() - self.connected_since)) if (self.state == "Bağlı" and self.connected_since) else 0
            srv = dict(self.active_server) if self.active_server else None
            return {
                "state": self.state,
                "detail": self.detail,
                "server_ip": self.server_ip,
                "local_ip": self.local_ip,
                "uptime_sec": uptime,
                "rx_bytes": self.rx_bytes,
                "tx_bytes": self.tx_bytes,
                "rx_fmt": format_bytes(self.rx_bytes),
                "tx_fmt": format_bytes(self.tx_bytes),
                "last_error": self.last_error,
                "adapter_ok": self.adapter_ok,
                "adapter_name": self.adapter_name,
                "active_server_id": srv["id"] if srv else "",
                "active_country": srv["country"] if srv else "",
                "active_server_name": srv["server_name"] if srv else "",
                "selection_reason": self.selection_reason,
                "exe_found": Path(exe_clean).is_file(),
                "driver_ok": drv_ok,
                "driver_name": drv_name,
                "has_saved_auth": bool(saved_u and saved_p),
                "is_admin": bool(perm["ready_without_uac"]),
                "perm": perm,
            }
