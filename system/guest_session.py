"""Short-lived, elevated Windows gate. No paths or shell commands supplied by clients."""
import ctypes
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys

from system.guest_filter import Gate, hotspot, neighbors


def send(sock, value):
    sock.sendall(json.dumps(value).encode()+b"\n")


def read(stream):
    line = stream.readline(16384)
    if not line.endswith(b"\n"):
        raise ConnectionError("Misafir hizmeti bağlantısı kesildi.")
    return json.loads(line)


def firewall(*args):
    subprocess.run([str(Path(os.environ["SystemRoot"])/"System32"/"netsh.exe"),"advfirewall","firewall",*args], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=8, creationflags=subprocess.CREATE_NO_WINDOW)


def helper(args):
    port, token, expected = args
    with socket.create_connection(("127.0.0.1", int(port)), timeout=12) as sock, sock.makefile("rb") as stream:
        send(sock, token)
        if read(stream) != "start":
            return
        ip, index = hotspot()
        if index != int(expected):
            return
        name = "name=Quantum Guest "+secrets.token_hex(10)
        with Gate(index, ip) as gate:
            try:
                for protocol, ports in (("TCP", "53,80,443"), ("UDP", "53")):
                    firewall("add", "rule", name, "dir=in", "action=allow",
                             "protocol="+protocol, "localport="+ports, "localip="+ip,
                             "remoteip=192.168.137.0/24", "program="+sys.executable)
                send(sock, "ready")
                while True:
                    requested = read(stream)
                    if requested is None:
                        break
                    if not isinstance(requested, dict):
                        return
                    current = neighbors(index)
                    gate.update({addr for addr, mac in current.items() if requested.get(addr) == mac})
                    send(sock, list(gate.filters))
            finally:
                firewall("delete", "rule", name)
        send(sock, "closed")


class Session:
    def __init__(self, index):
        token = secrets.token_hex(32)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1",0))
            listener.listen(1)
            listener.settimeout(45)
            cmd = [] if getattr(sys, "frozen", False) else [str(Path(__file__).resolve().parents[1]/"main.py")]
            cmd.extend(["--guest-gate", str(listener.getsockname()[1]), token, str(index)])
            launch = ctypes.windll.shell32.ShellExecuteW
            launch.restype = ctypes.c_void_p
            if (launch(None, "runas", sys.executable, subprocess.list2cmdline(cmd), None, 0) or 0) <= 32:
                raise ValueError("Windows yönetici izni verilmedi.")
            self.sock, _ = listener.accept()
        self.sock.settimeout(30)
        self.stream = self.sock.makefile("rb")
        try:
            if read(self.stream) != token or self.exchange("start") != "ready":
                raise ValueError("Windows misafir filtresi başlatılamadı.")
            self.sock.settimeout(10)
        except Exception:
            self.stream.close()
            self.sock.close()
            raise

    def exchange(self, value):
        send(self.sock, value)
        return read(self.stream)

    def close(self):
        try:
            if self.exchange(None) != "closed":
                raise ConnectionError("Windows filtreleri kontrol edilemedi.")
        finally:
            self.stream.close()
            self.sock.close()
