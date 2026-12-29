# -*- coding: utf-8 -*-
"""Reklam Engelleyici, Beyaz Liste, cihaz muafiyeti, domains.json taşıma ve pasif marka tahmini birim testleri."""

import json
import tempfile
import unittest
from pathlib import Path

from core.adblock_listeleri import parse_blocklist_text, parse_local_domain_file
from core.adblock_providers import BLOCKLIST_PROVIDERS, BlocklistProviderManager
from core.brand_guess import (
    format_estimated_brand,
    guess_brand_from_domains,
    guess_brand_from_mac,
    is_locally_administered_mac,
)
from core.engine import ProxyEngine
from core.storage import Storage


class TestAdblockAndBrand(unittest.TestCase):
    """Quantum Proxy reklam engelleyici, geçiş ve marka tahmini doğrulama takımı."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_01_category_defaults_and_toggling(self):
        """Varsayılanda Reklamlar ve Açılır Pencere/Yönlendirme açık; Takipçiler/Telemetri/Kötü Amaçlı kapalı olmalıdır."""
        engine = ProxyEngine(data_dir=self.base)
        snap = engine.access.get_adblock_snapshot()
        cats = {c["key"]: c["enabled"] for c in snap["categories"]}
        self.assertTrue(snap["enabled"])
        self.assertTrue(cats["reklamlar"])
        self.assertTrue(cats["popunder"])
        self.assertFalse(cats["takipciler"])
        self.assertFalse(cats["telemetri"])
        self.assertFalse(cats["kotu_amacli"])

        # Reklamlar açık -> doubleclick.net engelli
        blk, reason = engine.access.check_domain_block("doubleclick.net", "192.168.137.50")
        self.assertTrue(blk)
        self.assertIn("Reklamlar", reason)

        # Pop-under / Tıklama yönlendirme açık -> effectivegatecpm.com ve popcash.net engelli
        blk_pop, reason_pop = engine.access.check_domain_block("pl123.effectivegatecpm.com", "192.168.137.50")
        self.assertTrue(blk_pop)
        self.assertIn("Açılır Pencere", reason_pop)

        # Takipçiler kapalı -> google-analytics.com serbest
        blk2, _ = engine.access.check_domain_block("google-analytics.com", "192.168.137.50")
        self.assertFalse(blk2)

        # Takipçiler açılınca engellenmeli
        engine.access.set_category_enabled("takipciler", True)
        blk3, reason3 = engine.access.check_domain_block("google-analytics.com", "192.168.137.50")
        self.assertTrue(blk3)
        self.assertIn("Takipçiler", reason3)

        # Ana anahtar kapatılınca reklam kategorileri durmalı
        engine.access.set_adblock_enabled(False)
        blk4, _ = engine.access.check_domain_block("doubleclick.net", "192.168.137.50")
        self.assertFalse(blk4)

    def test_02_subdomain_matching_and_custom_rules(self):
        """Alt alan adı eşleşmesi (x.ads.example.com) ve özel engel alt-alan seçeneği çalışmalıdır."""
        engine = ProxyEngine(data_dir=self.base)
        # Gömülü kural alt alan adı eşleşmesi
        blk, reason = engine.access.check_domain_block("x.y.doubleclick.net", "192.168.137.50")
        self.assertTrue(blk)
        self.assertIn("Reklamlar", reason)

        # Özel engel: alt alan adları dahil
        ok, _ = engine.access.add_custom_domain("ads.ornek.com", include_subdomains=True)
        self.assertTrue(ok)
        blk_sub, r_sub = engine.access.check_domain_block("trk.ads.ornek.com", "192.168.137.50")
        self.assertTrue(blk_sub)
        self.assertEqual(r_sub, "Özel engel")

        # Özel engel: yalnızca tam eşleşme
        engine.access.add_custom_domain("sadece.tam.com", include_subdomains=False)
        self.assertTrue(engine.access.check_domain_block("sadece.tam.com", "192.168.137.50")[0])
        self.assertFalse(engine.access.check_domain_block("alt.sadece.tam.com", "192.168.137.50")[0])

    def test_03_whitelist_precedence(self):
        """Beyaz liste hem reklam engelleyici kategorilerinin hem özel engellerin üstündedir."""
        engine = ProxyEngine(data_dir=self.base)
        self.assertTrue(engine.access.check_domain_block("sub.doubleclick.net", "192.168.137.50")[0])

        ok, _ = engine.access.add_whitelist_domain("doubleclick.net")
        self.assertTrue(ok)
        self.assertFalse(engine.access.check_domain_block("doubleclick.net", "192.168.137.50")[0])
        self.assertFalse(engine.access.check_domain_block("sub.doubleclick.net", "192.168.137.50")[0])

        # Özel engelde olsa bile beyaz liste kazanmalı
        engine.access.add_custom_domain("doubleclick.net", include_subdomains=True)
        self.assertFalse(engine.access.check_domain_block("doubleclick.net", "192.168.137.50")[0])

    def test_04_device_exemption(self):
        """Muaf cihazda reklam engelleyici atlanır, diğer cihazlarda aktif kalır."""
        engine = ProxyEngine(data_dir=self.base)
        engine.access.set_device_exempt("192.168.137.55", True)

        self.assertFalse(engine.access.check_domain_block("doubleclick.net", "192.168.137.55")[0])
        self.assertTrue(engine.access.check_domain_block("doubleclick.net", "192.168.137.60")[0])

        engine.access.set_device_exempt("192.168.137.55", False)
        self.assertTrue(engine.access.check_domain_block("doubleclick.net", "192.168.137.55")[0])

    def test_05_local_hosts_file_import_and_essential_safety(self):
        """Yerel hosts/.txt ayrıştırma çalışmalı; Instagram/WhatsApp/Google temel alan adları korunmalıdır."""
        hosts_file = self.base / "ornek_hosts.txt"
        hosts_file.write_text(
            "# yorum satırı\n"
            "0.0.0.0 banner.testads.invalid\n"
            "127.0.0.1 tracker.deneme.invalid # inline\n"
            "0.0.0.0 graph.instagram.com\n"
            "plain.reklam.invalid\n",
            encoding="utf-8",
        )
        doms = parse_local_domain_file(hosts_file)
        self.assertIn("banner.testads.invalid", doms)
        self.assertIn("tracker.deneme.invalid", doms)
        self.assertIn("plain.reklam.invalid", doms)
        self.assertNotIn("graph.instagram.com", doms)

        engine = ProxyEngine(data_dir=self.base)
        added = engine.access.import_local_rules(doms)
        self.assertEqual(added, 3)
        blk, reason = engine.access.check_domain_block("sub.banner.testads.invalid", "192.168.137.50")
        self.assertTrue(blk)
        self.assertIn("İçe Aktarılan", reason)
        self.assertFalse(engine.access.check_domain_block("graph.instagram.com", "192.168.137.50")[0])

    def test_06_legacy_domains_json_migration(self):
        """Eski domains.json'daki 18 kural akıllıca dağıtılır, graph.instagram.com düşer, kullanıcı kuralı korunur."""
        legacy = [
            "adnxs.com", "ads.yahoo.com", "adservice.google.com", "analytics.tiktok.com",
            "app-measurement.com", "crashlytics.com", "doubleclick.net", "google-analytics.com",
            "googleadservices.com", "googlesyndication.com", "graph.instagram.com",
            "metrics.icloud.com", "outbrain.com", "pagead2.googlesyndication.com",
            "settings-win.data.microsoft.com", "taboola.com", "telemetry.microsoft.com",
            "vortex.data.microsoft.com", "benim-ozel-engelim.example",
        ]
        (self.base / "domains.json").write_text(json.dumps(legacy), encoding="utf-8")

        storage = Storage(self.base)
        rep = storage.migration_report
        self.assertEqual(rep["distributed"]["reklamlar"], 9)
        self.assertEqual(rep["distributed"]["takipciler"], 4)
        self.assertEqual(rep["distributed"]["telemetri"], 4)
        self.assertEqual(rep["dropped_false_positives"], ["graph.instagram.com"])
        self.assertEqual(rep["custom_preserved"], ["benim-ozel-engelim.example"])

        engine = ProxyEngine(data_dir=self.base)
        self.assertFalse(engine.access.check_domain_block("graph.instagram.com", "192.168.137.50")[0])
        self.assertTrue(engine.access.check_domain_block("benim-ozel-engelim.example", "192.168.137.50")[0])

    def test_07_passive_brand_guess_and_random_mac_guard(self):
        """Pasif alan adı tahmini, rastgele MAC koruması ve MAC tabanlı yeniden adlandırma doğrulanır."""
        brand, dtype = guess_brand_from_domains({"api.miui.com", "googleapis.com"})
        self.assertEqual(brand, "Xiaomi")
        self.assertEqual(dtype, "phone")
        self.assertEqual(format_estimated_brand(brand), "Xiaomi cihaz (tahmini)")

        # Sadece googleapis/gstatic -> Android cihaz
        brand_a, _ = guess_brand_from_domains({"www.googleapis.com", "fonts.gstatic.com"})
        self.assertEqual(brand_a, "Android")

        # Rastgele MAC (0x02 biti açık: 02, 06, 0A, DE vb.) -> OUI kullanılmamalı
        self.assertTrue(is_locally_administered_mac("DE-AD-BE-EF-00-01"))
        self.assertEqual(guess_brand_from_mac("DE-AD-BE-EF-00-01"), ("", "unknown"))

        # Gerçek üretici MAC (0x02 biti kapalı) -> OUI eşleşmeli
        self.assertFalse(is_locally_administered_mac("28-E3-1F-11-22-33"))
        self.assertEqual(guess_brand_from_mac("28-E3-1F-11-22-33"), ("Xiaomi", "phone"))

        # MAC anahtarlı kalıcı yeniden adlandırma
        engine = ProxyEngine(data_dir=self.base)
        dev = engine.stats.ensure_device("192.168.137.88", "Onaylı")
        dev.mac = "28-E3-1F-11-22-33"
        engine.stats.observe_domain("192.168.137.88", "api.miui.com")
        snap1 = next(d for d in engine.stats.get_device_snapshots() if d["ip"] == "192.168.137.88")
        self.assertTrue(snap1["is_estimated"])
        self.assertEqual(snap1["estimated_label"], "Xiaomi cihaz (tahmini)")

        engine.rename_device("192.168.137.88", "Salon Tableti")
        saved = engine.storage.load_device_names()
        self.assertEqual(saved.get("28-E3-1F-11-22-33"), "Salon Tableti")
        snap2 = next(d for d in engine.stats.get_device_snapshots() if d["ip"] == "192.168.137.88")
        self.assertFalse(snap2["is_estimated"])
        self.assertEqual(snap2["primary_name"], "Salon Tableti")

    def test_08_mobile_ad_subdomains_and_root_domain_protection(self):
        """Tüm 23 mobil/web reklam alt alan adı engellenmeli; temel ana alan adları asla engellenmemelidir."""
        engine = ProxyEngine(data_dir=self.base)
        ad_endpoints = [
            "googleads.g.doubleclick.net",
            "pagead2.googlesyndication.com",
            "adservice.google.com",
            "tpc.googlesyndication.com",
            "ade.googlesyndication.com",
            "googleadservices.com",
            "unityads.unity3d.com",
            "auction.unityads.unity3d.com",
            "config.unityads.unity3d.com",
            "adserver.unityads.unity3d.com",
            "d.applovin.com",
            "rt.applovin.com",
            "ms.applovin.com",
            "init.supersonicads.com",
            "outcome-ssp.supersonicads.com",
            "logs.ironsrc.mobi",
            "ads.api.vungle.com",
            "events.api.vungle.com",
            "net.rayjump.com",
            "live.chartboost.com",
            "ads.inmobi.com",
            "api-access.pangolin-sdk-toutiao.com",
            "an.facebook.com",
        ]
        for host in ad_endpoints:
            blk, reason = engine.access.check_domain_block(host, "192.168.137.50")
            self.assertTrue(blk, f"Engellenmeliydi: {host}")
            self.assertIn("Reklamlar", reason)

        protected_roots = [
            "googlevideo.com",
            "rr3---sn-4g5ednsd.googlevideo.com",
            "youtube.com",
            "graph.facebook.com",
            "facebook.com",
            "graph.instagram.com",
            "instagram.com",
            "whatsapp.net",
            "unity3d.com",
            "googleapis.com",
            "google.com",
        ]
        for safe in protected_roots:
            blk, _ = engine.access.check_domain_block(safe, "192.168.137.50")
            self.assertFalse(blk, f"Temel ana alan adı yanlışlıkla engellendi: {safe}")

    def test_09_multiformat_parser_hosts_domains_abp_and_path_safety(self):
        """Domains, Wildcard, Hosts ve ABP (||x^ / @@||x^) ayrıştırılmalı; yol/kozmetik ve temel kökler atlanmalıdır."""
        sample = (
            "! Adblock Plus header\n"
            "[Adblock Plus 2.0]\n"
            "# yorum\n"
            "0.0.0.0 ads.hosts-example.invalid\n"
            "127.0.0.1 trk.hosts-example.invalid # inline\n"
            "*.wild.ads-example.invalid\n"
            "plain.ads-example.invalid\n"
            "||abp-ad.example.invalid^\n"
            "||abp-3p.example.invalid^$third-party\n"
            "@@||abp-allowed.example.invalid^\n"
            "||abp-allowed.example.invalid^\n"
            "||youtube.com/ads/*\n"
            "||facebook.com/tr/$image\n"
            "example.com##.banner-ad\n"
            "||googlevideo.com^\n"
            "0.0.0.0 graph.facebook.com\n"
            "0.0.0.0 unity3d.com\n"
        )
        blocked, exc = parse_blocklist_text(sample)
        self.assertIn("ads.hosts-example.invalid", blocked)
        self.assertIn("trk.hosts-example.invalid", blocked)
        self.assertIn("wild.ads-example.invalid", blocked)
        self.assertIn("plain.ads-example.invalid", blocked)
        self.assertIn("abp-ad.example.invalid", blocked)
        self.assertIn("abp-3p.example.invalid", blocked)
        # İstisna kuralı öncelikli olmalı
        self.assertIn("abp-allowed.example.invalid", exc)
        self.assertNotIn("abp-allowed.example.invalid", blocked)
        # Yol tabanlı ABP kuralları ve temel kök alan adları kesinlikle dışarıda kalmalı
        self.assertNotIn("youtube.com", blocked)
        self.assertNotIn("facebook.com", blocked)
        self.assertNotIn("googlevideo.com", blocked)
        self.assertNotIn("graph.facebook.com", blocked)
        self.assertNotIn("unity3d.com", blocked)

    def test_10_blocklist_providers_fetch_cache_reload_and_toggle(self):
        """Sağlayıcılar çekilip önbelleklenmeli, açılışta diskten yüklenmeli ve kapatılınca devreden çıkmalıdır."""
        mock_payloads = {
            "light-onlydomains.txt": "ads.hagezi-test.invalid\ngooglevideo.com\n",
            "popupads-onlydomains.txt": "click-redirect.pop-test.invalid\ngraph.instagram.com\n",
            "domainswild2": "*.oisd-ad.invalid\ngraph.facebook.com\n",
            "filter.txt": "||adguard-mob.invalid^\n@@||safe-exc.invalid^\n||safe-exc.invalid^\n",
            "hosts": "0.0.0.0 sb-malware.invalid\n",
            "easylist.txt": "||easylist-ad.invalid^$third-party\n||youtube.com/get_video_info\n",
        }

        def fake_fetch(url: str) -> str:
            for key, body in mock_payloads.items():
                if key in url:
                    return body
            raise OSError("404")

        engine = ProxyEngine(data_dir=self.base)
        self.assertGreaterEqual(len(BLOCKLIST_PROVIDERS), 8)
        # Test için mock fetcher bağla
        engine.blocklists._fetcher = fake_fetch

        ok, msg, info = engine.blocklists.update_enabled()
        self.assertTrue(ok, msg)
        self.assertEqual(info["updated"], 4)  # Varsayılan 4 sağlayıcı: hagezi_light, hagezi_popupads, oisd_small, adguard_dns

        blk1, reason1 = engine.access.check_domain_block("sub.ads.hagezi-test.invalid", "192.168.137.50")
        self.assertTrue(blk1)
        self.assertIn("Güncel Listeler", reason1)
        self.assertTrue(engine.access.check_domain_block("go.click-redirect.pop-test.invalid", "192.168.137.50")[0])
        self.assertTrue(engine.access.check_domain_block("oisd-ad.invalid", "192.168.137.50")[0])
        self.assertTrue(engine.access.check_domain_block("adguard-mob.invalid", "192.168.137.50")[0])
        self.assertFalse(engine.access.check_domain_block("safe-exc.invalid", "192.168.137.50")[0])
        self.assertFalse(engine.access.check_domain_block("googlevideo.com", "192.168.137.50")[0])
        self.assertFalse(engine.access.check_domain_block("graph.facebook.com", "192.168.137.50")[0])

        # Sağlayıcı kapatılınca ilgili alan adları hemen serbest kalmalı
        engine.blocklists.set_provider_enabled("hagezi_light", False)
        self.assertFalse(engine.access.check_domain_block("sub.ads.hagezi-test.invalid", "192.168.137.50")[0])
        self.assertTrue(engine.access.check_domain_block("oisd-ad.invalid", "192.168.137.50")[0])

        # Yeniden açılışta ağ isteği olmadan disk önbelleğinden yüklenmeli
        engine2 = ProxyEngine(data_dir=self.base)
        self.assertTrue(engine2.access.check_domain_block("oisd-ad.invalid", "192.168.137.50")[0])
        self.assertFalse(engine2.access.check_domain_block("sub.ads.hagezi-test.invalid", "192.168.137.50")[0])

    def test_11_local_pc_adblock_proxy_blocks_ads_and_serves_pac(self):
        """Bu bilgisayar yerel reklam engelleyicisi PAC sunmalı, reklamları 403 ile engellemeli ve PC'yi cihaz saymamalıdır."""
        import socket
        from api import QuantumAPI
        from core.local_adblock import LocalAdblockProxy

        engine = ProxyEngine(data_dir=self.base)
        # VPN Kill Switch açık olsa bile bu bilgisayarın yerel reklam engelleyicisi reklam dışındaki trafiği kesmemelidir
        engine.set_vpn_blocked(True)
        proxy = LocalAdblockProxy(engine, preferred_port=0)
        ok, msg = proxy.start()
        self.assertTrue(ok, msg)
        try:
            self.assertGreater(proxy.port, 0)
            self.assertIn("/qp-local.pac", proxy.pac_url)

            # 1) PAC betiği 200 OK dönmeli ve PROXY 127.0.0.1:<port>; DIRECT içermeli
            with socket.create_connection(("127.0.0.1", proxy.port), timeout=3.0) as s:
                s.sendall(f"GET /qp-local.pac HTTP/1.1\r\nHost: 127.0.0.1:{proxy.port}\r\nConnection: close\r\n\r\n".encode())
                pac_raw = b""
                while chunk := s.recv(4096):
                    pac_raw += chunk
            pac_txt = pac_raw.decode("utf-8", errors="replace")
            self.assertIn("200 OK", pac_txt)
            self.assertIn(f"PROXY 127.0.0.1:{proxy.port}; DIRECT", pac_txt)
            self.assertIn("return 'DIRECT';", pac_txt)

            # 2) Bilinen reklam alt alan adı (CONNECT) 403 Forbidden ile engellenmeli ve sayacı artırmalı
            before = engine.pc_filter.get_adblock_snapshot()["today_count"]
            with socket.create_connection(("127.0.0.1", proxy.port), timeout=3.0) as s:
                s.sendall(b"CONNECT googleads.g.doubleclick.net:443 HTTP/1.1\r\nHost: googleads.g.doubleclick.net:443\r\n\r\n")
                resp = s.recv(1024).decode("utf-8", errors="replace")
            self.assertIn("403 Forbidden", resp)
            after = engine.pc_filter.get_adblock_snapshot()["today_count"]
            self.assertEqual(after, before + 1)

            # 3) Kendi kendine sonsuz döngü (self-loop) engellenmeli
            with socket.create_connection(("127.0.0.1", proxy.port), timeout=3.0) as s:
                s.sendall(f"CONNECT 127.0.0.1:{proxy.port} HTTP/1.1\r\nHost: 127.0.0.1:{proxy.port}\r\n\r\n".encode())
                loop_resp = s.recv(1024).decode("utf-8", errors="replace")
            self.assertIn("403 Forbidden", loop_resp)

            # 4) Bu bilgisayar cihaz listesinde görünmemeli ve API toggle çalışmalı
            api = QuantumAPI(entry_script=Path(__file__).resolve().parent.parent / "main.py", engine=engine)
            self.assertEqual(api.snapshot()["devices"], [])
            r_off = api.set_adblock_local_pc(False)
            self.assertTrue(r_off["ok"])
            self.assertFalse(r_off["veri"]["adblock"]["local_pc_enabled"])
            r_on = api.set_adblock_local_pc(True)
            self.assertTrue(r_on["ok"])
            self.assertTrue(r_on["veri"]["adblock"]["local_pc_enabled"])

            # 5) Açık istemci soketi varken bile stop() 1 saniye içinde tüm bağlantıları kesip durmalıdır (Python 3.12 wait_closed fix)
            import time as _t
            idle_sock = socket.create_connection(("127.0.0.1", proxy.port), timeout=2.0)
            idle_sock.settimeout(1.5)
            _t.sleep(0.08)
            t0 = _t.monotonic()
            proxy.stop()
            self.assertLess(_t.monotonic() - t0, 1.5)
            try:
                self.assertEqual(idle_sock.recv(64), b"")
            except (ConnectionResetError, ConnectionAbortedError, OSError):
                pass
            finally:
                idle_sock.close()
        finally:
            proxy.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)
