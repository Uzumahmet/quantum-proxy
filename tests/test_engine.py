# -*- coding: utf-8 -*-
"""Arayüzsüz ProxyEngine, hotspot algılama, alt ağ filtresi ve canlı rebind birim testleri."""

import ipaddress
import os
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path

from core.access import is_allowed_client_ip
from core.engine import ProxyEngine
from system.netinfo import hotspot_adaptoru, suggest_static_client_ip


def _free_port(bind_ip: str) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((bind_ip, 0))
        return s.getsockname()[1]


class TestHotspotProxyEngine(unittest.TestCase):
    """Hotspot odaklı çekirdek motor, alt ağ güvenliği ve sessiz yeniden bağlanma testleri."""

    @classmethod
    def setUpClass(cls):
        cls.tmp_dir = tempfile.TemporaryDirectory()
        cls.hs = hotspot_adaptoru()
        cls.bind_ip = cls.hs["ip"] if (cls.hs["status"] == "açık" and cls.hs["ip"]) else "127.0.0.1"
        cls.subnet = cls.hs["subnet"] or "192.168.137.0/24"
        cls.http_port = _free_port(cls.bind_ip)
        cls.socks_port = _free_port(cls.bind_ip)

        cls.engine = ProxyEngine(data_dir=Path(cls.tmp_dir.name))
        ok, msg = cls.engine.start(cls.bind_ip, cls.http_port, cls.socks_port, allowed_subnet=cls.subnet)
        assert ok, f"Engine başlatılamadı: {msg}"

    @classmethod
    def tearDownClass(cls):
        cls.engine.stop()
        cls.tmp_dir.cleanup()

    def setUp(self):
        self.engine.unblock_ip(self.bind_ip)
        self.engine.unblock_ip("127.0.0.1")
        self.engine.access.allow_new_devices = True
        self.engine.access.adblock_enabled = True
        self.engine.auth_enabled = False

    def test_01_hotspot_adapter_detection(self):
        """hotspot_adaptoru() yapısının ad, IP, /24 alt ağ ve durum alanlarını döndürdüğünü doğrular."""
        hs = hotspot_adaptoru()
        for key in ("name", "ip", "subnet", "status"):
            self.assertIn(key, hs)
        self.assertIn(hs["status"], ("açık", "kapalı"))
        if hs["status"] == "açık":
            self.assertTrue(hs["ip"])
            self.assertTrue(hs["subnet"].endswith("/24"))

    @unittest.skipUnless(os.getenv("QP_ONLINE_TESTS") == "1", "Harici bağlantı")
    def test_02_http_and_socks5_curl_on_hotspot_ip(self):
        """(a) Hotspot IP'si üzerinden HTTP (CONNECT) ve SOCKS5 ile https://example.com testini doğrular."""
        r_http = subprocess.run(
            ["curl.exe", "-sS", "-I", "--max-time", "15", "--proxy", f"http://{self.bind_ip}:{self.http_port}", "https://example.com"],
            capture_output=True, text=True,
        )
        self.assertEqual(r_http.returncode, 0, r_http.stderr)
        self.assertIn("200", r_http.stdout)

        r_s5 = subprocess.run(
            ["curl.exe", "-sS", "-I", "--max-time", "15", "--socks5-hostname", f"{self.bind_ip}:{self.socks_port}", "https://example.com"],
            capture_output=True, text=True,
        )
        self.assertEqual(r_s5.returncode, 0, r_s5.stderr)
        self.assertIn("200", r_s5.stdout)

        snaps = self.engine.stats.get_device_snapshots(include_self=True)
        self.assertTrue(any(d["ip"] in (self.bind_ip, "127.0.0.1") for d in snaps))

    def test_03_only_hotspot_subnet_allowed(self):
        """(c) Hotspot alt ağı dışındaki özel ve genel IP'lerin tamamının reddedildiğini doğrular."""
        net = ipaddress.IPv4Network("192.168.137.0/24")
        self.assertTrue(is_allowed_client_ip("192.168.137.50", net))
        self.assertTrue(is_allowed_client_ip("127.0.0.1", net))

        for outsider in ("10.0.0.5", "172.16.1.10", "192.168.1.25", "192.168.138.1", "8.8.8.8"):
            self.assertFalse(is_allowed_client_ip(outsider, net), f"Dış IP kabul edildi: {outsider}")
            allowed, _ = self.engine.check_client(outsider)
            self.assertFalse(allowed)

    def test_04_rebind_on_simulated_hotspot_ip_change(self):
        """(b) Hotspot IP değişimi simüle edildiğinde sessiz yeniden bağlanmayı doğrular."""
        tmp_dir = tempfile.TemporaryDirectory()
        eng = ProxyEngine(data_dir=Path(tmp_dir.name))
        hp, sp = _free_port("127.0.0.1"), _free_port("127.0.0.1")
        try:
            ok, msg = eng.start("127.0.0.1", hp, sp, allowed_subnet="192.168.137.0/24")
            self.assertTrue(ok, msg)

            # Yeni IP'ye (127.0.0.2) ve yeni alt ağa (192.168.150.0/24) canlı geçiş
            ok2, msg2 = eng.rebind("127.0.0.2", "192.168.150.0/24")
            self.assertTrue(ok2, msg2)
            self.assertTrue(eng.running)
            self.assertEqual(eng.bind_ip, "127.0.0.2")
            self.assertTrue(eng.access.is_ip_in_allowed_network("192.168.150.77"))
            self.assertFalse(eng.access.is_ip_in_allowed_network("192.168.137.50"))

            # Yeni IP dinliyor olmalı
            with socket.create_connection(("127.0.0.2", hp), timeout=2):
                pass
        finally:
            eng.stop()
            tmp_dir.cleanup()

    def test_05_device_rename_and_static_ip_suggestion(self):
        """Kullanıcı adlandırması (devices.json) ve çakışmasız statik IP önerisini doğrular."""
        self.engine.stats.ensure_device(self.bind_ip, "Aktif")
        self.engine.rename_device(self.bind_ip, "Oturma Odası Tableti")
        snaps = self.engine.stats.get_device_snapshots(include_self=True)
        me = next((d for d in snaps if d["ip"] == self.bind_ip), None)
        self.assertIsNotNone(me)
        self.assertEqual(me["hostname"], "Oturma Odası Tableti")

        ip1, nxt1 = suggest_static_client_ip("192.168.137.0/24", {"192.168.137.50"}, start_host=50)
        self.assertNotEqual(ip1, "192.168.137.50")
        ip2, _ = suggest_static_client_ip("192.168.137.0/24", {"192.168.137.50", ip1}, start_host=nxt1)
        self.assertNotEqual(ip1, ip2)

    def test_06_blocked_ip_immediately_closed(self):
        """Engelli IP'nin bağlantısının anında kapatıldığını doğrular."""
        self.engine.block_ip(self.bind_ip)
        try:
            try:
                with socket.create_connection((self.bind_ip, self.http_port), timeout=2) as sock:
                    sock.sendall(b"GET http://example.com/ HTTP/1.1\r\nHost: example.com\r\n\r\n")
                    self.assertEqual(sock.recv(1024), b"")
            except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                pass
        finally:
            self.engine.unblock_ip(self.bind_ip)

    def test_07_tcp_half_close_video_streaming(self):
        """İstemci yazma ucunu (FIN) kapatsa bile video/veri akışının kesilmeden tamamlandığını doğrular."""
        import threading
        import time

        payload_chunks = [b"V" * 32768 for _ in range(8)]  # 256 KB
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(4)
        srv_port = srv.getsockname()[1]

        def _serve():
            try:
                conn, _ = srv.accept()
                with conn:
                    conn.settimeout(3.0)
                    # İstemcinin isteğini ve FIN (half-close) sinyalini al
                    req = b""
                    while b"\r\n\r\n" not in req:
                        part = conn.recv(1024)
                        if not part:
                            break
                        req += part
                    # İstemci SHUT_WR yaptıktan sonra parça parça video akışı gönder
                    for chunk in payload_chunks:
                        time.sleep(0.015)
                        conn.sendall(chunk)
            finally:
                srv.close()

        th = threading.Thread(target=_serve, daemon=True)
        th.start()

        with socket.create_connection((self.bind_ip, self.http_port), timeout=5) as sock:
            sock.settimeout(5.0)
            sock.sendall(f"CONNECT 127.0.0.1:{srv_port} HTTP/1.1\r\nHost: 127.0.0.1:{srv_port}\r\n\r\n".encode())
            resp = sock.recv(1024)
            self.assertIn(b"200 Connection Established", resp)
            sock.sendall(b"GET /video.ts HTTP/1.1\r\nHost: local\r\n\r\n")
            sock.shutdown(socket.SHUT_WR)  # TCP half-close!

            received = bytearray()
            while True:
                part = sock.recv(65536)
                if not part:
                    break
                received.extend(part)

        th.join(timeout=3.0)
        self.assertEqual(len(received), 256 * 1024)

    def test_08_expanded_streaming_adblock_domains(self):
        """Genişletilmiş film/dizi reklam ağlarının engellendiğini, temel servislerin korunduğunu doğrular."""
        for ad_host in ("syndication.realsrv.com", "cdn.tsyndicate.com", "a.exoclick.com", "adsterra.com", "popcash.net"):
            blocked, _ = self.engine.access.check_domain_block(ad_host, "192.168.137.50")
            self.assertTrue(blocked, f"Engellenmeliydi: {ad_host}")
        for safe_host in ("youtube.com", "googlevideo.com", "googleapis.com", "graph.instagram.com", "whatsapp.net"):
            blocked, _ = self.engine.access.check_domain_block(safe_host, "192.168.137.50")
            self.assertFalse(blocked, f"Yanlışlıkla engellendi: {safe_host}")


if __name__ == "__main__":
    unittest.main()
