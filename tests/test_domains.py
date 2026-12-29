# -*- coding: utf-8 -*-
"""Alan Adları izleme, gruplama, cihaz/genel/grup engelleme, soket kapatma, 30 günlük temizlik ve CSV testleri."""

import json
import socket
import struct
import tempfile
import threading
import time
import unittest
from pathlib import Path

from api import QuantumAPI
from core.domain_tracker import DomainTracker, RETENTION_SECONDS, extract_root_domain
from core.engine import ProxyEngine

ROOT_DIR = Path(__file__).resolve().parent.parent


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TestDomainMonitoringAndBlocking(unittest.TestCase):
    """Canlı alan adı ve çıplak IP izleme, engelleme (blocked_domains.json), grup engeli ve CSV dışa aktarımını doğrular."""

    def test_01_root_grouping_and_bare_ip_display(self):
        """Alt alan adları ana alan adına gruplanmalı, IP hedefleri '(alan adı yok)' olarak ayrılmalıdır."""
        self.assertEqual(extract_root_domain("v16m.tiktokcdn.com"), ("tiktokcdn.com", False))
        self.assertEqual(extract_root_domain("api.tiktokv.com"), ("tiktokv.com", False))
        self.assertEqual(extract_root_domain("sub.example.com.tr"), ("example.com.tr", False))
        self.assertEqual(extract_root_domain("93.184.216.34"), ("93.184.216.34", True))

        with tempfile.TemporaryDirectory() as tmp:
            tr = DomainTracker(Path(tmp), is_self_ip_fn=lambda ip: ip == "192.168.137.1")
            tr.record_connection("192.168.137.50", "v16m.tiktokcdn.com")
            tr.record_bytes("192.168.137.50", "v16m.tiktokcdn.com", 1_048_576, 102_400)
            tr.record_connection("192.168.137.60", "p16.tiktokcdn.com")
            tr.record_connection("192.168.137.50", "8.8.8.8")

            snap = tr.get_snapshot()
            roots = {r["root"]: r for r in snap["live"]}
            self.assertIn("tiktokcdn.com", roots)
            self.assertEqual(roots["tiktokcdn.com"]["device_count"], 2)
            self.assertEqual(roots["tiktokcdn.com"]["conns"], 2)
            self.assertEqual(len(roots["tiktokcdn.com"]["subdomains"]), 2)

            self.assertIn("8.8.8.8", roots)
            self.assertTrue(roots["8.8.8.8"]["is_ip"])
            self.assertIn("alan adı yok", roots["8.8.8.8"]["display"])

    def test_02_blocked_domains_persistence_and_per_device_scope(self):
        """Engelleme alt alan adlarını kapsamalı, tek cihaz/tüm cihaz ayrımını korumalı ve blocked_domains.json'dan yüklenmelidir."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            tr1 = DomainTracker(base)
            ok, _, _ = tr1.block_target("tiktokv.com", scope="192.168.137.50")
            self.assertTrue(ok)
            ok2, _, _ = tr1.block_target("8.8.4.4", scope="all")
            self.assertTrue(ok2)

            self.assertTrue((base / "blocked_domains.json").exists())

            # Yeniden yükleme
            tr2 = DomainTracker(base)
            self.assertTrue(tr2.check_block("api.tiktokv.com", "192.168.137.50")[0])
            self.assertFalse(tr2.check_block("api.tiktokv.com", "192.168.137.60")[0])  # Diğer cihaz serbest!
            self.assertTrue(tr2.check_block("8.8.4.4", "192.168.137.60")[0])

            # Engeli kaldır
            rem, _ = tr2.unblock_target("tiktokv.com", "192.168.137.50")
            self.assertTrue(rem)
            self.assertFalse(tr2.check_block("api.tiktokv.com", "192.168.137.50")[0])

    def test_03_groups_create_toggle_and_no_presets(self):
        """Başlangıçta hazır grup olmamalı; kullanıcı grup oluşturup tek tıkla aç/kapa yapabilmelidir."""
        with tempfile.TemporaryDirectory() as tmp:
            eng = ProxyEngine(data_dir=Path(tmp))
            api = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=eng)
            self.assertEqual(api.snapshot()["domain_monitor"]["groups"], [])

            self.assertTrue(api.dom_group_create("TikTok")["ok"])
            self.assertTrue(api.dom_group_add_domain("TikTok", "tiktokv.com")["ok"])
            self.assertTrue(api.dom_group_add_domain("TikTok", "tiktokcdn.com")["ok"])
            self.assertTrue(eng.check_target_block("v16m.tiktokcdn.com", "192.168.137.50")[0])

            # Tek tıkla kapat -> erişim açılır
            self.assertTrue(api.dom_group_toggle("TikTok", False)["ok"])
            self.assertFalse(eng.check_target_block("v16m.tiktokcdn.com", "192.168.137.50")[0])

            # Tek tıkla aç -> tekrar engellenir
            self.assertTrue(api.dom_group_toggle("TikTok", True)["ok"])
            self.assertTrue(eng.check_target_block("api.tiktokv.com", "192.168.137.50")[0])

    def test_04_live_proxy_http_socks5_block_and_close_active(self):
        """Canlı HTTP 403 / SOCKS5 reddi ve engellenen alan adının açık bağlantısının kapatılması doğrulanır."""
        # Test sunucusu (açık tüneli bekler)
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(4)
        tgt_port = srv.getsockname()[1]

        conns_to_close = []

        def _echo_srv():
            try:
                while True:
                    c, _ = srv.accept()
                    conns_to_close.append(c)
                    threading.Thread(target=lambda conn: conn.recv(4096), args=(c,), daemon=True).start()
            except OSError:
                pass

        threading.Thread(target=_echo_srv, daemon=True).start()

        with tempfile.TemporaryDirectory() as tmp:
            eng = ProxyEngine(data_dir=Path(tmp))
            eng.vpn_killswitch = False
            api = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=eng)
            api._sync_vpn_killswitch()
            eng.domains._is_self_ip = lambda _ip: False

            orig_open = eng.open_target

            async def _fake_open(host, port, client_ip, client_writer):
                self.assertEqual(client_ip, "127.0.0.1")
                self.assertEqual(client_writer.get_extra_info("peername")[0], client_ip)
                if host.endswith("ornek-hedef.invalid"):
                    return await orig_open("127.0.0.1", tgt_port)
                return await orig_open(host, port)

            eng.open_target = _fake_open

            hp, sp = _free_port(), _free_port()
            ok, msg = eng.start("127.0.0.1", hp, sp, allowed_subnet="127.0.0.0/8")
            self.assertTrue(ok, msg)
            try:
                # 1) SOCKS5 bare IP bağlantısı -> "(alan adı yok)" olarak kaydedilmeli
                with socket.create_connection(("127.0.0.1", sp), timeout=3) as s5:
                    s5.sendall(b"\x05\x01\x00")
                    self.assertEqual(s5.recv(2), b"\x05\x00")
                    ip_bytes = socket.inet_aton("127.0.0.1")
                    s5.sendall(b"\x05\x01\x00\x01" + ip_bytes + struct.pack("!H", tgt_port))
                    rep = s5.recv(10)
                    self.assertEqual(rep[:2], b"\x05\x00")

                # 2) HTTP CONNECT açık tünel kur -> sonra ana alan adını engelle -> açık bağlantı kapanmalı!
                c_sock = socket.create_connection(("127.0.0.1", hp), timeout=3)
                c_sock.settimeout(2.5)
                c_sock.sendall(b"CONNECT v16m.ornek-hedef.invalid:443 HTTP/1.1\r\nHost: v16m.ornek-hedef.invalid:443\r\n\r\n")
                self.assertIn(b"200 Connection Established", c_sock.recv(1024))
                time.sleep(0.1)

                res_blk = api.dom_block("ornek-hedef.invalid", "all")
                self.assertTrue(res_blk["ok"], res_blk)

                # Açık tünel kapanmış olmalı
                try:
                    self.assertEqual(c_sock.recv(1024), b"")
                except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                    pass
                finally:
                    c_sock.close()

                # 3) Alt alan adı da (*.ornek-hedef.invalid) HTTP 403 Forbidden dönmeli ve sayaç artmalı
                with socket.create_connection(("127.0.0.1", hp), timeout=3) as s_new:
                    s_new.sendall(b"CONNECT api.ornek-hedef.invalid:443 HTTP/1.1\r\nHost: api.ornek-hedef.invalid:443\r\n\r\n")
                    resp = s_new.recv(1024)
                    self.assertIn(b"403 Forbidden", resp)

                mon = api.snapshot()["domain_monitor"]
                self.assertGreaterEqual(mon["total_blocked_attempts"], 1)
                self.assertTrue(any(r["is_ip"] and "alan adı yok" in r["display"] for r in mon["live"]))
            finally:
                eng.stop()
                srv.close()
                for c in conns_to_close:
                    try:
                        c.close()
                    except OSError:
                        pass

    def test_05_30_day_retention_and_csv_rows(self):
        """30 günden eski kayıtlar otomatik silinmeli, CSV satırları eksiksiz üretilmelidir."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            now = time.time()
            stale = {
                "total_blocked_attempts": 2,
                "records": [
                    {"host": "eski.example.com", "client_ip": "192.168.137.50", "conns": 3, "rx_bytes": 100, "tx_bytes": 50, "first_seen_ts": now - RETENTION_SECONDS - 100, "last_seen_ts": now - RETENTION_SECONDS - 50},
                    {"host": "yeni.example.com", "client_ip": "192.168.137.50", "conns": 5, "rx_bytes": 2097152, "tx_bytes": 1048576, "first_seen_ts": now - 60, "last_seen_ts": now},
                ],
            }
            (base / "domain_stats.json").write_text(json.dumps(stale), encoding="utf-8")

            tr = DomainTracker(base)
            snap = tr.get_snapshot()
            roots = [r["root"] for r in snap["live"]]
            hosts = [s["host"] for r in snap["live"] for s in r["subdomains"]]
            self.assertNotIn("eski.example.com", hosts)
            self.assertIn("example.com", roots)
            self.assertIn("yeni.example.com", hosts)

            csv_rows = tr.export_csv_rows()
            self.assertEqual(len(csv_rows), 1)
            self.assertEqual(csv_rows[0][0], "example.com")
            self.assertEqual(csv_rows[0][1], "yeni.example.com")
            self.assertEqual(csv_rows[0][6], "2.00")


if __name__ == "__main__":
    unittest.main(verbosity=2)
