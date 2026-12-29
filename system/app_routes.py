"""Windows application routing via a user-started, session-scoped sing-box TUN."""
import ctypes
import hashlib
import json
from pathlib import Path
import secrets
import re
import socket
import subprocess
import sys
import threading
import time

from core.routing import Router

VERSION = "1.14.12"
HASH = "a6537f3611a5b3859569d4669cc25668d6989d90b2345782e8b94754a7fd168c"
GROUPS = {
    "chrome": ["chrome.exe"],
    "discord": ["Discord.exe", "DiscordPTB.exe", "DiscordCanary.exe"],
    "steam": ["steam.exe", "steamwebhelper.exe", "steamservice.exe"],
}
TUN = "QuantumApps"


def binary():
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    folder = root / "route-engine" if getattr(sys, "frozen", False) else (
        root / "build" / "route-engine" / f"sing-box-{VERSION}-windows-amd64")
    exe = folder / "sing-box.exe"
    if not exe.is_file():
        raise ValueError("Yönlendirme motoru eksik. tools/fetch_engine.py ile hazırlayın.")
    with exe.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != HASH:
            raise ValueError("Yönlendirme motorunun bütünlüğü doğrulanamadı.")
    return exe


def executable(value):
    if (not isinstance(value,str) or not re.fullmatch(r"[\w ().+&\-]{1,140}\.exe",value,re.I)
            or value[0] in ". " or value.lower() in {"sing-box.exe","quantumproxy.exe"}):
        raise ValueError("Geçerli bir Windows uygulaması seçin.")
    return value.lower()


def choices(values):
    if not isinstance(values, dict) or len(values)>64:
        raise ValueError("En fazla 64 uygulama seçebilirsiniz.")
    selected={}
    for name,mode in values.items():
        key=name if name in GROUPS else executable(name)
        if mode not in ("default","wifi","ethernet") or key in selected:
            raise ValueError("Geçersiz veya yinelenen seçim.")
        if mode!="default":
            selected[key]=mode
    return selected


def expand_profiles(values):
    selected=choices(values)
    result={}
    for k,v in selected.items():
        for name in GROUPS.get(k,[k]):
            result[executable(name)]=v
    return choices(result)


def send_profiles(conn,selected):
    payload=json.dumps(choices(selected),ensure_ascii=False).encode("utf8")
    conn.sendall(len(payload).to_bytes(4,"big")+payload)


def read_profiles(conn):
    def read_exact(size):
        buf=bytearray()
        while len(buf)<size:
            block=conn.recv(size-len(buf))
            if not block:
                raise ConnectionError("Eksik yönlendirme verisi.")
            buf.extend(block)
        return buf
    length=int.from_bytes(read_exact(4),"big")
    if not 2<=length<=65536:
        raise ValueError("Geçersiz yönlendirme boyutu.")
    return expand_profiles(json.loads(read_exact(length)))


def configuration(values, names):
    selected = expand_profiles(values)
    rules = [{"ip_is_private": True, "action": "route", "outbound": "default"}]
    outbounds = [{"type":"direct", "tag":"default"}]
    for key in ("wifi", "ethernet"):
        apps = [exe for exe, line in selected.items() if line == key]
        if not apps:
            continue
        if not names.get(key):
            raise ValueError("Seçilen fiziksel bağlantı hazır değil: " + key)
        outbounds.append({"type":"direct", "tag":key, "bind_interface":names[key]})
        rules.append({"process_name": apps, "network":["tcp","udp"], "action":"route", "outbound":key})
    if len(outbounds) == 1:
        raise ValueError("En az bir uygulama için Wi-Fi veya Ethernet seçin.")
    return {
        "log":{"level":"info", "timestamp":False},
        "inbounds":[{"type":"tun", "tag":"apps", "interface_name":TUN,
                     "address":["172.30.255.1/30", "fdde:8f35:7530::1/126"],
                     "auto_route":True, "stack":"mixed", "mtu":1500,
                     "dns_mode":"disabled",
                     "route_exclude_address":["10.0.0.0/8","172.16.0.0/12","192.168.0.0/16",
                                              "169.254.0.0/16","224.0.0.0/4","fc00::/7","fe80::/10","ff00::/8"]}],
        "outbounds":outbounds,
        "route":{"auto_detect_interface":True, "find_process":True, "rules":rules, "final":"default"},
    }


def check(config):
    exe = binary()
    try:
        result = subprocess.run([exe, "check", "-c", "stdin"], input=json.dumps(config).encode(),
                                capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=12)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Yönlendirme motoru yanıt vermiyor.") from exc
    if result.returncode:
        raise ValueError("Yönlendirme yapılandırması geçersiz.")
    return exe


def helper(args):
    """Only accept validated process basenames and predefined network types."""
    port, secret = args
    with socket.create_connection(("127.0.0.1", int(port)), timeout=5) as control:
        control.sendall(bytes.fromhex(secret))
        selected = read_profiles(control)
        router = Router({})
        router.refresh()
        config = configuration(selected, router.names)
        exe = check(config)
        with subprocess.Popen([exe, "run", "-c", "stdin"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              cwd=exe.parent, creationflags=subprocess.CREATE_NO_WINDOW) as proc:
            try:
                proc.stdin.write(json.dumps(config).encode())
                proc.stdin.close()
                ready = threading.Event()
                started = threading.Event()

                def drain():
                    for line in proc.stdout:
                        if b"sing-box started" in line:
                            ready.set()
                        if started.is_set():
                            marker = b"W" if b"direct[wifi]" in line else b"E" if b"direct[ethernet]" in line else None
                            if marker and b"outbound" in line:
                                try:
                                    control.sendall(marker)
                                except OSError:
                                    return

                threading.Thread(target=drain, daemon=True).start()
                deadline = time.monotonic()+18
                while not ready.wait(.15):
                    if proc.poll() is not None or time.monotonic() > deadline:
                        return
                control.sendall(b"1")
                started.set()
                control.settimeout(.5)
                while proc.poll() is None:
                    try:
                        control.recv(1)
                        break
                    except socket.timeout:
                        pass
            finally:
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(timeout=6)


class AppRoutes:
    def __init__(self, on_exit=None):
        self.on_exit = on_exit
        self.control = None
        self.lock = threading.RLock()
        self.status = "Kapalı"
        self.profiles = choices({})
        self.counts = dict(wifi=0, ethernet=0)

    def snapshot(self):
        return {"counts":dict(self.counts), "active": self.control is not None, "status":self.status, "profiles":self.profiles}

    def start(self, selected, names):
        with self.lock:
            if self.control:
                raise ValueError("Önce çalışan yönlendirmeyi durdurun.")
            selected = choices(selected)
            check(configuration(selected, names))
            secret = secrets.token_bytes(32)
            with socket.socket() as listener:
                listener.bind(("127.0.0.1",0))
                listener.listen(1)
                listener.settimeout(45)
                args = [] if getattr(sys, "frozen", False) else [str(Path(__file__).resolve().parents[1]/"main.py")]
                args.extend(["--app-routes",str(listener.getsockname()[1]),secret.hex()])
                launch = ctypes.windll.shell32.ShellExecuteW
                launch.restype = ctypes.c_void_p
                if (launch(None, "runas", sys.executable, subprocess.list2cmdline(args), None, 0) or 0) <= 32:
                    raise ValueError("Windows yönetici izni verilmedi.")
                conn, _ = listener.accept()
                try:
                    conn.settimeout(30)
                    supplied = bytearray()
                    while len(supplied) < len(secret):
                        chunk = conn.recv(len(secret)-len(supplied))
                        if not chunk:
                            break
                        supplied.extend(chunk)
                    if not secrets.compare_digest(supplied, secret):
                        raise ValueError("Yardımcı doğrulanamadı.")
                    send_profiles(conn,selected)
                    if conn.recv(1) != b"1":
                        raise ValueError("Sanal adaptör başlatılamadı.")
                except Exception:
                    conn.close()
                    raise
            self.counts = dict(wifi=0, ethernet=0)
            conn.settimeout(None)
            self.control, self.profiles, self.status = conn, selected, "TCP ve UDP etkin"
            threading.Thread(target=self._watch, args=(conn,), daemon=True).start()

    def _watch(self, conn):
        try:
            while chunk := conn.recv(1024):
                if self.control is not conn:
                    return
                self.counts["wifi"] += chunk.count(b"W")
                self.counts["ethernet"] += chunk.count(b"E")
        except OSError:
            pass
        with self.lock:
            if self.control is conn:
                self.stop("Yönlendirme motoru durdu.")
                if self.on_exit:
                    self.on_exit()

    def stop(self, reason="Kapalı"):
        with self.lock:
            conn, self.control = self.control, None
            if conn:
                self.status = reason
                try:
                    conn.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                conn.close()
