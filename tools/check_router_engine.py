"""Exercise the real routing engine without installing a TUN or changing OS routing."""
import json
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import threading
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from system.app_routes import binary, check, configuration
from core.routing import Router
from core.udp_relay import header, unpack


def verify(key,names):
    config = configuration({"chrome":key,"steam":key,"discord":key},names)
    check(config)
    with socket.socket() as temp:
        temp.bind(("127.0.0.1",0))
        endpoint = temp.getsockname()
    config["inbounds"] = [{"type":"socks","listen":endpoint[0],"listen_port":endpoint[1]}]
    config["route"]["rules"][1]["process_name"] = [Path(sys.executable).name]
    ready = threading.Event()
    events = []

    def drain():
        for line in proc.stdout:
            if b"sing-box started" in line:
                ready.set()
            if f"direct[{key}]".encode() in line:
                events.append(True)

    with subprocess.Popen([binary(),"run","-c","stdin"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        try:
            proc.stdin.write(json.dumps(config).encode())
            proc.stdin.close()
            threading.Thread(target=drain,daemon=True).start()
            assert ready.wait(8), "engine startup"
            with socket.create_connection(endpoint,timeout=8) as tcp:
                tcp.sendall(b"\5\1\0")
                assert tcp.recv(2)==b"\5\0"
                ip = socket.gethostbyname("example.com")
                tcp.sendall(b"\5\1"+header(ip,443)[2:])
                assert tcp.recv(10)[:2]==b"\5\0"
                with ssl.create_default_context().wrap_socket(tcp,server_hostname="example.com") as tls:
                    tls.sendall(b"HEAD / HTTP/1.1\r\nHost: example.com\r\nConnection: close\r\n\r\n")
                    assert tls.recv(100).startswith(b"HTTP/")
            print(key, "TCP",bool(events))
            assert events, "TCP process matching"
            events.clear()
            with socket.create_connection(endpoint,timeout=8) as tcp, socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as udp:
                tcp.sendall(b"\5\1\0")
                assert tcp.recv(2)==b"\5\0"
                tcp.sendall(b"\5\3"+bytes([0,1])+bytes(6))
                reply = tcp.recv(10)
                assert reply[:2]==b"\5\0"
                relay = ("127.0.0.1",int.from_bytes(reply[8:10],"big"))
                udp.settimeout(7)
                packet = bytes.fromhex("a50a01000001000000000000076578616d706c6503636f6d0000010001")
                udp.sendto(header("1.1.1.1",53)+packet,relay)
                assert unpack(udp.recv(2048))[2][:2]==packet[:2]
            print(key,"UDP",bool(events))
            assert events, "UDP process matching"
        finally:
            proc.terminate()
            proc.wait(timeout=5)


if __name__ == "__main__":
    r = Router({})
    r.refresh()
    for key in ("wifi","ethernet"):
        verify(key,r.names)
