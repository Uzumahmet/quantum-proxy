# -*- coding: utf-8 -*-
"""Ön yüz gizlilik (sıfır harici URL, sıfır hedef alan adı), PC hariç tutma, CSP, dil ve QuantumAPI testleri."""

import json
import re
import tempfile
import unittest
from pathlib import Path

from api import QuantumAPI
from core.engine import ProxyEngine

ROOT_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT_DIR / "web"

# XML ad alanı URI'si ağ isteği değildir; bunun dışındaki her http(s):// referansı yasaktır
ALLOWED_NS = "http://www.w3.org/2000/svg"
URL_RE = re.compile(r"https?://[^\s'\"`<>)]+", re.IGNORECASE)


class TestWebPrivacyAndAPI(unittest.TestCase):
    """Arayüzün tamamen yerel olduğunu, PC hariç tutmayı, sıfır site geçmişini ve API kontratını doğrular."""

    def test_01_no_external_urls_in_web_assets(self):
        """web/ altındaki hiçbir HTML/CSS/JS/SVG dosyası harici http(s):// adresi içeremez."""
        violations = []
        for path in WEB_DIR.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in (".html", ".css", ".js", ".svg"):
                continue
            text = path.read_text(encoding="utf-8")
            for match in URL_RE.findall(text):
                if match != ALLOWED_NS:
                    violations.append((path.relative_to(ROOT_DIR).as_posix(), match))
        self.assertEqual(violations, [], f"Harici URL bulundu: {violations}")

    def test_02_strict_csp_in_index_html(self):
        """index.html içinde zorunlu Content-Security-Policy meta etiketi bulunmalıdır."""
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn("Content-Security-Policy", html)
        self.assertIn("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'", html)

    def test_03_no_pillow_in_runtime_python(self):
        """tools/ dışındaki hiçbir çalışma anı Python modülü Pillow (PIL) içe aktarmamalıdır."""
        import ast

        bad = []
        for path in ROOT_DIR.rglob("*.py"):
            rel = path.relative_to(ROOT_DIR).as_posix()
            if rel.startswith((".venv/", "tools/", "ui_eski/", "legacy/")):
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import) and any(a.name.split(".")[0] == "PIL" for a in node.names):
                    bad.append(rel)
                elif isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] == "PIL":
                    bad.append(rel)
        self.assertEqual(bad, [], f"Çalışma anında PIL bulundu: {bad}")

    def test_04_api_json_contract_and_validation(self):
        """QuantumAPI eylemleri {ok, mesaj, veri} sözleşmesine uymalı ve geçersiz girdileri reddetmelidir."""
        with tempfile.TemporaryDirectory() as tmp:
            eng = ProxyEngine(data_dir=Path(tmp))
            api = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=eng)

            snap = api.snapshot()
            for key in ("running", "hotspot", "devices", "blocked", "adblock", "usage", "settings", "leaks"):
                self.assertIn(key, snap)
            self.assertNotIn("history", snap)
            self.assertNotIn("recent", snap["adblock"])

            # Geçersiz port reddi
            bad_port = api.save_ports("99999", "1080")
            self.assertFalse(bad_port["ok"])
            self.assertEqual(bad_port["veri"]["field"], "http_port")

            same_port = api.save_ports("3128", "3128")
            self.assertFalse(same_port["ok"])

            # Geçerli port kaydı
            ok_port = api.save_ports("3129", "1081")
            self.assertTrue(ok_port["ok"])
            self.assertEqual(ok_port["veri"]["settings"]["http_port"], 3129)

            # Özel engel, beyaz liste, engelli IP ve hız sınırı
            r_dom = api.add_custom_domain("reklam.test.invalid", True)
            self.assertTrue(r_dom["ok"])
            self.assertEqual(len(r_dom["veri"]["custom_domains"]), 1)

            r_wl = api.add_whitelist_domain("izinli.test.invalid")
            self.assertTrue(r_wl["ok"])
            self.assertIn("izinli.test.invalid", r_wl["veri"]["whitelist"])

            r_blk_bad = api.block_device("gecersiz-ip")
            self.assertFalse(r_blk_bad["ok"])

            r_blk_ok = api.block_device("192.168.137.77")
            self.assertTrue(r_blk_ok["ok"])
            self.assertTrue(any(b["ip"] == "192.168.137.77" for b in r_blk_ok["veri"]["blocked"]))

            r_lim_bad = api.set_device_limit("192.168.137.50", "-5")
            self.assertFalse(r_lim_bad["ok"])
            r_lim_ok = api.set_device_limit("192.168.137.50", "5")
            self.assertTrue(r_lim_ok["ok"])

            r_sug = api.suggest_static_ip(True)
            self.assertTrue(r_sug["ok"])
            self.assertIn("ip", r_sug["veri"])

            # Başlık çubuğu rengi pencere yokken bile hatasız dict dönmelidir
            self.assertIn("ok", api.baslik_rengi("#7A3041"))
            self.assertIn("ok", api.baslik_rengi("#2F6F6C"))

    def test_05_self_pc_never_listed_or_counted(self):
        """Bu bilgisayarın kendi IP'leri (127.0.0.1, hotspot IP vb.) cihazlarda, kullanımda ve engellilerde yer almaz."""
        with tempfile.TemporaryDirectory() as tmp:
            eng = ProxyEngine(data_dir=Path(tmp))
            eng.stats.add_local_ip("192.168.137.1")
            api = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=eng)

            # PC adresleriyle trafik ve kayıt simüle et
            for self_ip in ("127.0.0.1", "192.168.137.1"):
                eng.stats.ensure_device(self_ip, "Onaylı")
                eng.stats.record_bytes(self_ip, 50_000, 12_000)
                self.assertFalse(api.block_device(self_ip)["ok"])

            # Harici hotspot cihazı ekle
            eng.stats.ensure_device("192.168.137.62", "Onaylı")
            eng.stats.record_bytes("192.168.137.62", 800_000, 100_000)
            eng.stats.save_usage()

            snap = api.snapshot()
            dev_ips = [d["ip"] for d in snap["devices"]]
            usage_ips = [u["ip"] for u in snap["usage"]["devices"]]
            self.assertNotIn("127.0.0.1", dev_ips)
            self.assertNotIn("192.168.137.1", dev_ips)
            self.assertEqual(dev_ips, ["192.168.137.62"])
            self.assertEqual(usage_ips, ["192.168.137.62"])
            self.assertEqual(snap["total_bytes"], 900_000)

            disk_usage = json.loads((Path(tmp) / "usage.json").read_text(encoding="utf-8"))
            self.assertNotIn("127.0.0.1", disk_usage)
            self.assertNotIn("192.168.137.1", disk_usage)
            self.assertIn("192.168.137.62", disk_usage)

            # Kullanım temizleme testi
            clr = api.clear_usage()
            self.assertTrue(clr["ok"])
            self.assertEqual(clr["veri"]["usage"]["devices"], [])

    def test_06_zero_visited_domains_stored_or_exposed(self):
        """Ziyaret edilen hedef alan adları bellekte liste olarak, diske veya API snapshot'a yazılmaz."""
        with tempfile.TemporaryDirectory() as tmp:
            eng = ProxyEngine(data_dir=Path(tmp))
            api = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=eng)
            secret_host = "gizli-ziyaret.ornek-site.invalid"

            eng.stats.ensure_device("192.168.137.88", "Onaylı")
            eng.stats.observe_domain("192.168.137.88", "api.miui.com")
            eng.stats.observe_domain("192.168.137.88", secret_host)
            eng.stats.add_log("192.168.137.88", f"{secret_host}:443", "HTTPS", "OK")
            eng.stats.record_bytes("192.168.137.88", 2048, 512)
            eng.access.check_domain_block("doubleclick.net", "192.168.137.88")
            eng.stats.save_usage()

            # Marka tahmini hâlâ çalışmalı ama ham alan adı saklanmamalı
            snap_json = json.dumps(api.snapshot(), ensure_ascii=False)
            self.assertNotIn(secret_host, snap_json)
            self.assertNotIn("api.miui.com", snap_json)
            self.assertIn("Xiaomi", snap_json)

            disk_text = (Path(tmp) / "usage.json").read_text(encoding="utf-8")
            self.assertNotIn(secret_host, disk_text)
            self.assertNotIn("api.miui.com", disk_text)
            self.assertNotIn(secret_host, " ".join(eng.stats.get_logs()))

    def test_07_terminology_no_tablet_or_kural_in_ui(self):
        """Arayüz metinlerinde 'tablet' (ikon/tip anahtarı hariç) ve menü adı dışında 'kural' kelimeleri geçmemelidir."""
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        self.assertNotRegex(html, re.compile(r"tablet", re.IGNORECASE))
        self.assertIn("Erişim Kuralları", html)
        self.assertNotRegex(html.replace("Erişim Kuralları", ""), re.compile(r"kural", re.IGNORECASE))

        for js_path in (WEB_DIR / "js").glob("*.js"):
            txt = js_path.read_text(encoding="utf-8")
            # Teknik ikon/tip anahtarlarını ('i-tablet', 'tablet: "i-tablet"') dışarıda bırak
            cleaned = re.sub(r'tablet\s*:\s*"i-tablet"', "", txt)
            self.assertNotRegex(cleaned, re.compile(r"tablet", re.IGNORECASE), f"'tablet' bulundu: {js_path.name}")
            if js_path.name == "language.js":
                cleaned = cleaned.replace('"Erişim Kuralları":"Access rules"', "")
            self.assertNotRegex(cleaned, re.compile(r"kural", re.IGNORECASE), f"'kural' bulundu: {js_path.name}")

    def test_08_device_name_cache_persists_across_restarts(self):
        """Keşfedilen/tahmin edilen cihaz adı diske kaydedilir ve yeniden açılışta anında yüklenir (alan adı saklanmaz)."""
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Oturum: cihaz bağlanır ve marka/ad keşfedilir
            eng1 = ProxyEngine(data_dir=Path(tmp))
            d1 = eng1.stats.ensure_device("192.168.137.55", "Onaylı")
            d1.mac = "AA:BB:CC:11:22:33"
            eng1.stats.observe_domain("192.168.137.55", "api.miui.com")

            cache_file = Path(tmp) / "device_cache.json"
            self.assertTrue(cache_file.exists())
            cache_txt = cache_file.read_text(encoding="utf-8")
            self.assertIn("Xiaomi", cache_txt)
            self.assertNotIn("api.miui.com", cache_txt)

            # 2. Oturum (yeniden başlatma simülasyonu): cihaz bağlandığı anda anında Xiaomi olarak görünmeli
            eng2 = ProxyEngine(data_dir=Path(tmp))
            d2 = eng2.stats.ensure_device("192.168.137.55", "Onaylı")
            self.assertEqual(d2.brand_name, "Xiaomi")
            self.assertEqual(eng2.stats.get_display_name("192.168.137.55"), "Xiaomi cihaz (tahmini)")

    def test_09_usage_summary_online_offline_and_overall_days(self):
        """get_usage_summary bağlı/çevrimdışı durumunu, pay yüzdesini ve tüm cihazlar günlük serisini üretir."""
        with tempfile.TemporaryDirectory() as tmp:
            eng = ProxyEngine(data_dir=Path(tmp))
            # Geçmişten kalma çevrimdışı cihaz
            eng.stats.usage_stats["192.168.137.84"] = {
                "name": "Salon Cihazı",
                "days": {"2026-12-10": 250_000},
                "total": 250_000,
            }
            # Şu an bağlı cihaz
            dev = eng.stats.ensure_device("192.168.137.50", "Onaylı")
            dev.active_conns = 2
            eng.stats.record_bytes("192.168.137.50", 600_000, 150_000)

            summary = eng.stats.get_usage_summary(span=7)
            self.assertEqual(summary["totals"]["total"], 1_000_000)
            self.assertEqual(len(summary["overall_days"]), 7)
            self.assertEqual(len(summary["devices"]), 2)
            # Bağlı cihaz üstte, çevrimdışı cihaz altta olmalı
            self.assertEqual(summary["devices"][0]["ip"], "192.168.137.50")
            self.assertTrue(summary["devices"][0]["is_online"])
            self.assertEqual(summary["devices"][0]["state"], "online")
            self.assertAlmostEqual(summary["devices"][0]["share_pct"], 75.0, places=1)
            self.assertEqual(summary["devices"][1]["ip"], "192.168.137.84")
            self.assertFalse(summary["devices"][1]["is_online"])
            self.assertEqual(summary["devices"][1]["state"], "offline")
            self.assertAlmostEqual(summary["devices"][1]["share_pct"], 25.0, places=1)

    def test_10_theme_persistence_and_speedtest_api(self):
        """Açık/koyu tema settings.json'da saklanır, DWM kip parametresi ve hız testi API kontratı geçerlidir."""
        with tempfile.TemporaryDirectory() as tmp:
            eng = ProxyEngine(data_dir=Path(tmp))
            api = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=eng)
            self.assertEqual(api.snapshot()["settings"]["ui_theme"], "dark")

            r_light = api.set_ui_theme("light")
            self.assertTrue(r_light["ok"])
            self.assertEqual(r_light["veri"]["settings"]["ui_theme"], "light")
            self.assertIn("ok", api.baslik_rengi("#DDD3F7", "#151C2C", False))

            # Yeniden başlatma simülasyonu: açık tema korunmalı
            eng2 = ProxyEngine(data_dir=Path(tmp))
            self.assertEqual(eng2.ui_theme, "light")

            r_dark = api.set_ui_theme("dark")
            self.assertTrue(r_dark["ok"])
            self.assertEqual(r_dark["veri"]["settings"]["ui_theme"], "dark")

            # Hız testi anlık durum ve geçmiş temizleme kontratı (ağ çağrısı olmadan)
            st_snap = api.speedtest_status()
            self.assertTrue(st_snap["ok"])
            for k in ("running", "phase", "ping_ms", "jitter_ms", "download_mbps", "upload_mbps", "history"):
                self.assertIn(k, st_snap["veri"])
            self.assertFalse(st_snap["veri"]["running"])
            self.assertTrue(api.speedtest_clear_history()["ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
