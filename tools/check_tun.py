"""Administrator-only live TUN check. Scope the temporary route to a single public test IP."""
import ctypes
import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.routing import Router
from system.app_routes import configuration, check


def exercise(line, names):
    cfg = configuration({"chrome":line}, names)
    cfg["inbounds"][0].update(interface_name="QuantumTest", route_address=["1.0.0.1/32"],
                              address=["172.30.255.1/30"],route_exclude_address=[])
    chrome = "--chrome" in sys.argv
    if chrome:
        cfg["log"]["level"] = "debug"
    if not chrome:
        cfg["route"]["rules"][1]["process_name"] = [Path(sys.executable).name]
    exe = check(cfg)
    ready = threading.Event()
    seen = []
    diagnostics = set()
    with subprocess.Popen([exe,"run","-c","stdin"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        try:
            def consume():
                for msg in proc.stdout:
                    for bit,word in enumerate((b"1.0.0.1",b"chrome.exe",b"direct[default]",b"direct[ethernet]",b"error",b"process")):
                        if word in msg.lower():
                            diagnostics.add(bit)
                    if b"sing-box started" in msg:
                        ready.set()
                    if f"direct[{line}]".encode() in msg:
                        seen.append(msg)
            threading.Thread(target=consume,daemon=True).start()
            proc.stdin.write(json.dumps(cfg).encode())
            proc.stdin.close()
            if not ready.wait(12):
                raise RuntimeError("TUN startup failed")
            if chrome:
                for _ in range(140):
                    if any(b"connection" in m for m in seen):
                        time.sleep(1)
                        return
                    time.sleep(.1)
                sys.exit(64 + sum(1 << n for n in diagnostics))
            with socket.create_connection(("1.0.0.1",443),timeout=5):
                pass
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as udp:
                udp.settimeout(5)
                udp.connect(("1.0.0.1",53))
                udp.send(bytes.fromhex("a50a01000001000000000000076578616d706c6503636f6d0000010001"))
                assert udp.recv(2048)[:2] == bytes.fromhex("a50a")
            time.sleep(.3)
            if not (any(b"packet" in m for m in seen) and any(b"connection" in m and b"packet" not in m for m in seen)):
                raise RuntimeError("TCP/UDP application matching not confirmed")
            print(line,"TCP + UDP ok")
        finally:
            proc.terminate()
            proc.wait(timeout=5)


if __name__ == "__main__":
    if not ctypes.windll.shell32.IsUserAnAdmin():
        sys.exit("Windows administrator token required for virtual adapter test")
    r = Router({})
    r.refresh()
    if "--chrome" in sys.argv:
        exercise("ethernet",r.names)
    else:
        for line in ("wifi","ethernet"):
            exercise(line,r.names)
