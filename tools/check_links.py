"""Explicit live IPv4 checks. No OS settings or proxy configuration are changed."""
import concurrent.futures
import secrets
import socket
import ssl
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.routing import Router


def probe(src, protocol):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM if protocol == "TCP" else socket.SOCK_DGRAM) as s:
        s.settimeout(5)
        s.bind((src, 0))
        if protocol == "TCP":
            s.connect(("example.com", 443))
            with ssl.create_default_context().wrap_socket(s, server_hostname="example.com") as tls:
                tls.sendall(b"HEAD / HTTP/1.1\r\nHost: example.com\r\nConnection: close\r\n\r\n")
                return tls.recv(100).startswith(b"HTTP/")
        token = secrets.token_bytes(2)
        s.connect(("1.1.1.1", 53))
        s.send(token + bytes.fromhex("01000001000000000000076578616d706c6503636f6d0000010001"))
        data = s.recv(2048)
        return len(data) > 12 and data[:2] == token and data[2] & 128 and data[3] & 15 == 0 and data[6:8] != bytes(2)


if __name__ == "__main__":
    r = Router({})
    r.refresh()
    print(r.status, r.names)
    success = len(r.lines) == 2
    with concurrent.futures.ThreadPoolExecutor() as pool:
        tasks = {(key, proto):pool.submit(probe, src, proto)
                 for key,src in r.lines.items() for proto in ("TCP","UDP")}
        for key, future in tasks.items():
            try:
                ok = bool(future.result())
                print(key, ok)
                success &= ok
            except OSError as exc:
                print(key, type(exc).__name__, exc.errno)
                success = False
    sys.exit(0 if success else 1)
