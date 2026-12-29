# -*- coding: utf-8 -*-
"""Yeni iyileştirme testleri: DNS önbelleği, /proxy.pac, cihaz kotası, geçici duraklatma/sessiz saat, TTL 65, sparkline ve ZIP yedekleme."""

import datetime
import json
import socket
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

from api import QuantumAPI
from core.backup import export_backup_zip, import_backup_zip
from core.dns_cache import DNSCache
from core.engine import ProxyEngine
from core.quota import BYTES_PER_GB, DeviceControlManager, is_in_time_window
from system.vpn_perm import helper_fix_ttl, helper_set_ttl
from vpn_helper import VPNHelperServer

ROOT_DIR = Path(__file__).resolve().parent.parent


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class TestEnhancements(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        self.enterContext(patch("api.QuantumAPI.sync_local_pc_adblock", return_value=(True, "Test")))

    """Tüm yeni proxy/VPN iyileştirmelerini çalışan sistemi bozmadan doğrular."""

    def test_01_dns_cache_hit_miss_ttl_and_clear(self):
        cache = DNSCache(ttl=60.0, enabled=True)
        self.assertIsNone(cache.get_cached("example.com", socket.AF_INET))
        cache.put("example.com", socket.AF_INET, [(socket.AF_INET, "93.184.216.34")])
        got = cache.get_cached("EXAMPLE.COM.", socket.AF_INET)
        self.assertEqual(got, [(socket.AF_INET, "93.184.216.34")])
        self.assertEqual(cache.get_stats()["hits"], 1)
        self.assertEqual(cache.get_stats()["entries"], 1)

        # Ayrı family ayrı tutulmalı
        self.assertIsNone(cache.get_cached("example.com", socket.AF_INET6))

        # clear() tüm kayıtları silmeli
        cache.clear()
        self.assertIsNone(cache.get_cached("example.com", socket.AF_INET))

        # TTL süresi dolduğunda otomatik düşmeli
        short = DNSCache(ttl=5.0, enabled=True)
        short.ttl = 0.05
        short.put("kisa.test", 0, [(socket.AF_INET, "1.1.1.1")])
        time.sleep(0.08)
        self.assertIsNone(short.get_cached("kisa.test", 0))

    def test_02_pac_endpoint_serves_valid_autoconfig(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = ProxyEngine(data_dir=Path(tmp))
            hp, sp = _free_port(), _free_port()
            ok, msg = eng.start("127.0.0.1", hp, sp, allowed_subnet="127.0.0.0/8")
            self.assertTrue(ok, msg)
            try:
                with socket.create_connection(("127.0.0.1", hp), timeout=3.0) as sock:
                    sock.sendall(
                        f"GET /proxy.pac HTTP/1.1\r\nHost: 127.0.0.1:{hp}\r\nConnection: close\r\n\r\n".encode("ascii")
                    )
                    chunks = []
                    while True:
                        buf = sock.recv(4096)
                        if not buf:
                            break
                        chunks.append(buf)
                raw = b"".join(chunks).decode("utf-8", errors="replace")
                self.assertIn("200 OK", raw)
                self.assertIn("application/x-ns-proxy-autoconfig", raw.lower())
                self.assertIn("FindProxyForURL", raw)
                self.assertIn(f"PROXY 127.0.0.1:{hp}; DIRECT", raw)
                self.assertIn("return 'DIRECT';", raw)
            finally:
                eng.stop()

    def test_03_device_quota_enforcement_and_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = ProxyEngine(data_dir=Path(tmp))
            eng.access.set_allowed_subnet("192.168.137.0/24")
            api = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=eng)
            api.vpn_set_killswitch(False)

            ip = "192.168.137.55"
            eng.stats.ensure_device(ip, "Onaylı")
            r = api.set_device_quota(ip, "1.0", "5.0")
            self.assertTrue(r["ok"])

            # 0.85 GB -> uyarı (%85), henüz izinli
            eng.stats.record_bytes(ip, int(0.85 * BYTES_PER_GB), 0)
            allowed, _ = eng.check_client(ip)
            self.assertTrue(allowed)
            snap = api.snapshot()
            dev = next(d for d in snap["devices"] if d["ip"] == ip)
            self.assertTrue(dev["quota"]["warning"])
            self.assertFalse(dev["quota"]["exceeded"])

            # +0.25 GB (toplam 1.10 GB) -> kota aşıldı, reddedilmeli
            eng.stats.record_bytes(ip, int(0.25 * BYTES_PER_GB), 0)
            allowed2, reason2 = eng.check_client(ip)
            self.assertFalse(allowed2)
            self.assertIn("kota", reason2.lower())

            # settings.json'dan yeniden yüklemede kota korunmalı
            eng2 = ProxyEngine(data_dir=Path(tmp))
            self.assertEqual(eng2.controls.get_quota(ip)["daily_gb"], 1.0)
            self.assertEqual(eng2.controls.get_quota(ip)["monthly_gb"], 5.0)

    def test_04_device_pause_and_quiet_hours_schedule(self):
        ctl = DeviceControlManager()
        ip = "192.168.137.60"
        ctl.pause_device(ip, 15)
        st = ctl.check_pause_state(ip)
        self.assertTrue(st["paused"])
        self.assertGreater(st["remaining_sec"], 800)

        ctl.pause_device(ip, 0)
        self.assertFalse(ctl.check_pause_state(ip)["paused"])

        # Gece yarısını aşan sessiz saat penceresi (23:00 - 07:00)
        ok_bad, _ = ctl.set_schedule(ip, True, "25:99", "07:00")
        self.assertFalse(ok_bad)
        ok_good, _ = ctl.set_schedule(ip, True, "23:00", "07:00")
        self.assertTrue(ok_good)
        self.assertTrue(is_in_time_window("23:00", "07:00", datetime.datetime(2026, 12, 11, 2, 30)))
        self.assertFalse(is_in_time_window("23:00", "07:00", datetime.datetime(2026, 12, 11, 14, 0)))

        st_night = ctl.check_pause_state(ip, now_dt=datetime.datetime(2026, 12, 11, 23, 45))
        self.assertTrue(st_night["paused"])
        self.assertTrue(st_night["by_schedule"])
        st_day = ctl.check_pause_state(ip, now_dt=datetime.datetime(2026, 12, 11, 12, 0))
        self.assertFalse(st_day["paused"])

    def test_05_vpn_helper_fix_ttl_allowlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            srv = VPNHelperServer(base, launcher=lambda *_: 1234)
            srv.start_in_background()
            try:
                ok, msg = helper_fix_ttl(base)
                self.assertTrue(ok, msg)
                self.assertIn("65", msg)

                ok128, msg128 = helper_set_ttl(base, 128)
                self.assertTrue(ok128, msg128)
                self.assertIn("128", msg128)

                # İzinli olmayan TTL değerleri (65 ve 128 dışı) reddedilmeli
                res_invalid = srv._handle_command({"token": srv.token, "cmd": "set_ttl", "value": 99})
                self.assertFalse(res_invalid["ok"])

                # Yanlış jetonla reddedilmeli
                res_bad = srv._handle_command({"token": "yanlis", "cmd": "fix_ttl"})
                self.assertFalse(res_bad["ok"])
            finally:
                srv.stop()

    def test_06_vpn_auto_reconnect_only_when_user_connected(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = ProxyEngine(data_dir=Path(tmp))
            api = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=eng)
            # Kullanıcı hiç VPN açmadıysa otomatik yeniden bağlanmamalı
            self.assertFalse(api._vpn_user_connected)
            self.assertFalse(api._check_vpn_auto_reconnect())

            # Ayar kapatılıp açılabilmeli
            r = api.vpn_set_auto_reconnect(False)
            self.assertTrue(r["ok"])
            self.assertFalse(r["veri"]["vpn"]["auto_reconnect"])
            r2 = api.vpn_set_auto_reconnect(True)
            self.assertTrue(r2["veri"]["vpn"]["auto_reconnect"])

            # Elle kesilince _vpn_user_connected temizlenmeli
            api._vpn_user_connected = True
            api.vpn_disconnect()
            self.assertFalse(api._vpn_user_connected)

    def test_07_speed_history_ring_buffer_excludes_self(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = ProxyEngine(data_dir=Path(tmp))
            eng.stats.ensure_device("192.168.137.70", "Onaylı")
            for _ in range(5):
                eng.stats.record_bytes("192.168.137.70", 125_000, 0)
                eng.stats.record_bytes("127.0.0.1", 999_000, 0)
                eng.stats.sample_speeds()
            hist = eng.stats.get_speed_history()
            self.assertEqual(len(hist), 5)
            self.assertTrue(all(v >= 0.9 for v in hist))

            api = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=eng)
            snap = api.snapshot()
            self.assertGreaterEqual(len(snap["speed_history"]), 5)
            dev = next(d for d in snap["devices"] if d["ip"] == "192.168.137.70")
            self.assertGreaterEqual(len(dev["speed_history"]), 5)

    def test_restore_write_failure_rolls_back(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            original = base / "devices.json"
            original.write_text('{"test":"old"}')
            archive = base / "import.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("devices.json", '{"test":"new"}')
                z.writestr("approved.json", '[]')
            replace = Path.replace

            def fail_second(path, target):
                if target.name == "approved.json":
                    raise OSError("Test")
                return replace(path, target)

            with patch.object(Path, "replace", fail_second):
                self.assertFalse(import_backup_zip(base, archive)[0])
            self.assertEqual(original.read_text(), '{"test":"old"}')
            self.assertFalse((base / "approved.json").exists())

    def test_support_report_privacy(self):
        from core.diagnostics import report
        data = report(dict(network={"lines":{"wifi":"private"},"vpn":False},
                           devices=[{"name":"private"}], leaks={"vpn_name":"private"},
                           running=True, settings={"auth_pass":"private"}))
        self.assertNotIn("private", str(data))
        self.assertIsNone(data["ipv6_route"])

    def test_profile_persistence(self):
        from core.profiles import apply_profile
        with tempfile.TemporaryDirectory() as tmp:
            ip = "192.168.137.55"
            eng = ProxyEngine(data_dir=Path(tmp))
            eng.controls.set_quota(ip, 0, 75)
            apply_profile(eng, ip, "guest")
            eng = ProxyEngine(data_dir=Path(tmp))
            self.assertEqual(eng.limiter.get_device_limit(ip), 10)
            self.assertEqual(eng.controls.get_quota(ip), {"daily_gb":2, "monthly_gb":75})

    def test_failed_diagnostics(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            api = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=ProxyEngine(data_dir=Path(tmp)))
            api._leaks.update(checked=True, last_success=123)
            with patch("api.check_ttl_and_leaks", side_effect=OSError):
                state = api._run_leak_check_sync()
            self.assertFalse(state["checked"])
            self.assertEqual(state["last_success"], 123)

    def test_protected_proxy_password(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            path = base / "settings.json"
            path.write_text(json.dumps({"auth_pass": "dummy_secret", "auth_enabled": True}))
            eng = ProxyEngine(data_dir=base)
            self.assertNotIn("dummy_secret", path.read_text())
            self.assertEqual(ProxyEngine(data_dir=base).auth_pass, "dummy_secret")
            api = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=eng)
            self.assertNotIn("dummy_secret", json.dumps(api.snapshot()))
            archive = base / "out.zip"
            self.assertTrue(export_backup_zip(base, archive)[0])
            with zipfile.ZipFile(archive) as z:
                self.assertNotIn(b"auth_", z.read("settings.json"))
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("settings.json", '{"auth_pass":"legacy","auth_enabled":false}')
            self.assertTrue(import_backup_zip(base, archive)[0])
            self.assertEqual(ProxyEngine(data_dir=base).auth_pass, "dummy_secret")
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("settings.json", '{"http_port": -1}')
            self.assertFalse(import_backup_zip(base, archive)[0])

    def test_08_backup_zip_roundtrip_and_security(self):
        with tempfile.TemporaryDirectory() as src_dir, tempfile.TemporaryDirectory() as dst_dir:
            src = Path(src_dir)
            dst = Path(dst_dir)
            eng1 = ProxyEngine(data_dir=src)
            api1 = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=eng1)

            # Ayarlar, cihaz adı, kota ve gizli auth dosyası oluştur
            api1.rename_device("192.168.137.50", "Mutfak Cihazı")
            api1.set_device_quota("192.168.137.50", "2.5", "20")
            api1.add_whitelist_domain("guvenli.ornek.invalid")
            (src / "vpn").mkdir(exist_ok=True)
            (src / "vpn" / "auth.txt").write_text("gizli_kullanici\ngizli_sifre\n", encoding="utf-8")
            (src / "vpn" / "helper_token.txt").write_text("a" * 64, encoding="utf-8")

            zip_path = src / "yedek.zip"
            res_exp = api1.export_backup(str(zip_path))
            self.assertTrue(res_exp["ok"])
            self.assertTrue(zip_path.is_file())

            # ZIP içinde kesinlikle auth.txt veya helper_token.txt olmamalı
            with zipfile.ZipFile(zip_path, "r") as zf:
                names = zf.namelist()
            self.assertIn("settings.json", names)
            self.assertIn("devices.json", names)
            self.assertIn("whitelist.json", names)
            self.assertFalse(any("auth.txt" in n or "helper_token" in n for n in names))

            # Yeni klasöre geri yükle ve canlı yenilemeyi doğrula
            eng2 = ProxyEngine(data_dir=dst)
            api2 = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=eng2)
            res_imp = api2.import_backup(str(zip_path))
            self.assertTrue(res_imp["ok"], res_imp["mesaj"])
            self.assertEqual(eng2.stats.custom_names.get("192.168.137.50"), "Mutfak Cihazı")
            self.assertEqual(eng2.controls.get_quota("192.168.137.50")["daily_gb"], 2.5)
            self.assertIn("guvenli.ornek.invalid", eng2.access.get_whitelist())

            # Yol geçişi (zip-slip) içeren sahte arşivi reddetmeli
            bad_zip = dst / "bad.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("../kotu.json", "{}")
            ok_bad, _, _ = import_backup_zip(dst, bad_zip)
            self.assertFalse(ok_bad)

            # Bozuk JSON içeren arşivi reddetmeli
            corrupt_zip = dst / "corrupt.zip"
            with zipfile.ZipFile(corrupt_zip, "w") as zf:
                zf.writestr("settings.json", "{bozuk json")
            ok_cor, _, _ = import_backup_zip(dst, corrupt_zip)
            self.assertFalse(ok_cor)

    def test_09_api_new_settings_and_snapshot_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = ProxyEngine(data_dir=Path(tmp))
            api = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=eng)
            api._hotspot = {"name": "HS", "ip": "192.168.137.1", "subnet": "192.168.137.0/24", "status": "açık"}

            r1 = api.set_dns_cache(False)
            self.assertTrue(r1["ok"])
            self.assertFalse(r1["veri"]["settings"]["dns_cache_enabled"])

            r2 = api.set_dns_cache(True, 90)
            self.assertTrue(r2["ok"])
            self.assertTrue(r2["veri"]["settings"]["dns_cache_enabled"])
            self.assertEqual(r2["veri"]["dns_cache"]["ttl"], 90)

            r3 = api.set_auto_start_on_launch(True)
            self.assertTrue(r3["ok"])
            self.assertTrue(r3["veri"]["settings"]["auto_start_on_launch"])

            r4 = api.set_tray_notifications(False)
            self.assertTrue(r4["ok"])
            self.assertFalse(r4["veri"]["settings"]["tray_notifications"])

            snap = api.snapshot()
            self.assertEqual(snap["pac_url"], f"http://192.168.137.1:{eng.http_port}/proxy.pac")
            self.assertIn("dns_cache", snap)
            self.assertIn("speed_history", snap)


if __name__ == "__main__":
    unittest.main(verbosity=2)
