# -*- coding: utf-8 -*-
"""Akıllı Bağlan OpenVPN testleri: sahte exe, boş klasör, bozuk .ovpn, puanlama, management ve Kill Switch."""

import json
import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

from api import QuantumAPI
from core.engine import ProxyEngine
from system.openvpn import OpenVPNManager
from system.shell import run_hidden
from system.vpn_perm import (
    _helper_call,
    helper_ping,
    helper_shutdown,
    helper_start_openvpn,
    helper_stop_openvpn,
)
from vpn_helper import VPNHelperServer
from system.vpn_store import (
    DEFAULT_COUNTRIES,
    MAX_HISTORY_RECORDS,
    VPNHistoryStore,
    ensure_openvpn_dirs,
    friendly_drops,
    friendly_latency,
    friendly_quality,
    friendly_server_name,
    scan_openvpn_configs,
)

ROOT_DIR = Path(__file__).resolve().parent.parent


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


VALID_OVPN = """client
dev tun
proto udp
remote {ip} {port}
resolv-retry infinite
nobind
"""


class TestSmartOpenVPN(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        self.enterContext(patch("system.openvpn.kill_all_openvpn", return_value=(True, "Test")))

    """Gerçek OpenVPN bağlamadan tüm Akıllı Bağlan, hata, puanlama ve Kill Switch akışlarını doğrular."""

    def test_01_empty_openvpn_folder_created_and_guided(self):
        """Boş OpenVPN\\ klasörü otomatik oluşturulmalı ve Akıllı Bağlan anlaşılır Türkçe mesaj dönmelidir."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fake_exe = base / "openvpn.exe"
            fake_exe.write_bytes(b"MZ")
            eng = ProxyEngine(data_dir=base)
            api = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=eng)

            ovpn_root = base / "OpenVPN"
            self.assertTrue(ovpn_root.is_dir())
            for country in DEFAULT_COUNTRIES:
                self.assertTrue((ovpn_root / country).is_dir())

            res = api.vpn_smart_connect(str(fake_exe), "user1", "pass1", require_admin=False)
            self.assertFalse(res["ok"])
            self.assertIn(".ovpn", res["mesaj"].lower())

    def test_02_fake_openvpn_exe_returns_turkish_error(self):
        """Sahte openvpn.exe yolu verildiğinde net Türkçe hata mesajı dönmelidir."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            eng = ProxyEngine(data_dir=base)
            api = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=eng)
            (base / "OpenVPN" / "Hollanda" / "nl-free-01.ovpn").write_text(
                VALID_OVPN.format(ip="185.107.56.1", port=1194), encoding="utf-8"
            )

            res = api.vpn_smart_connect(r"C:\olmayan\sahte_openvpn.exe", "user1", "pass1", require_admin=False)
            self.assertFalse(res["ok"])
            self.assertIn("bulunamadı", res["mesaj"].lower())

    def test_03_corrupt_ovpn_skipped_and_valid_parsed(self):
        """Bozuk .ovpn dosyaları çökmeden atlanmalı, geçerli .ovpn dosyalarından remote IP/port okunmalıdır."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ensure_openvpn_dirs(base)
            (base / "OpenVPN" / "Hollanda" / "bozuk.ovpn").write_text("rastgele bozuk metin\n", encoding="utf-8")
            (base / "OpenVPN" / "Hollanda" / "bos.ovpn").write_text("", encoding="utf-8")
            (base / "OpenVPN" / "Hollanda" / "nl-free-10.ovpn").write_text(
                VALID_OVPN.format(ip="185.107.56.10", port=1194), encoding="utf-8"
            )
            (base / "OpenVPN" / "İsviçre" / "ch-free-02.ovpn").write_text(
                "client\ndev tun\nproto tcp\nremote 193.134.255.2 443\n", encoding="utf-8"
            )

            valid, invalid = scan_openvpn_configs(base)
            self.assertEqual(len(valid), 2)
            self.assertEqual(len(invalid), 2)
            nl = next(s for s in valid if s["country"] == "Hollanda")
            ch = next(s for s in valid if s["country"] == "İsviçre")
            self.assertEqual((nl["remote_host"], nl["remote_port"], nl["proto"]), ("185.107.56.10", 1194, "udp"))
            self.assertEqual((ch["remote_host"], ch["remote_port"], ch["proto"]), ("193.134.255.2", 443, "tcp"))

    def test_04_scoring_diversity_unreachable_tail_and_history_cap(self):
        """Puanlama, ülke çeşitliliği, ping=None sunucunun sona atılması ve 5000 kayıt sınırı doğrulanır."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ensure_openvpn_dirs(base)
            (base / "OpenVPN" / "Hollanda" / "nl-1.ovpn").write_text(VALID_OVPN.format(ip="10.0.0.1", port=1194), encoding="utf-8")
            (base / "OpenVPN" / "Hollanda" / "nl-2.ovpn").write_text(VALID_OVPN.format(ip="10.0.0.2", port=1194), encoding="utf-8")
            (base / "OpenVPN" / "Norveç" / "no-1.ovpn").write_text(VALID_OVPN.format(ip="10.0.0.3", port=1194), encoding="utf-8")
            (base / "OpenVPN" / "Polonya" / "pl-unreachable.ovpn").write_text(VALID_OVPN.format(ip="10.0.0.4", port=1194), encoding="utf-8")

            valid, _ = scan_openvpn_configs(base)
            store = VPNHistoryStore(base / "vpn")
            store.record_attempt("Hollanda/nl-1.ovpn", "Hollanda", "nl-1", True, 1800, "kullanıcı kesti", 160.0, 40.0)
            store.record_attempt("Hollanda/nl-2.ovpn", "Hollanda", "nl-2", True, 1800, "kullanıcı kesti", 140.0, 45.0)
            store.record_attempt("Norveç/no-1.ovpn", "Norveç", "no-1", True, 600, "kullanıcı kesti", 90.0, 60.0)

            pings = {
                "Hollanda/nl-1.ovpn": 40.0,
                "Hollanda/nl-2.ovpn": 45.0,
                "Norveç/no-1.ovpn": 60.0,
                "Polonya/pl-unreachable.ovpn": None,  # Yanıt vermiyor -> elenmez, en sona konur
            }
            ranked = store.rank_servers(valid, pings)
            self.assertEqual(len(ranked), 4)
            self.assertEqual(ranked[0]["id"], "Hollanda/nl-1.ovpn")
            # Ülke çeşitliliği: 2. sırada ikinci Hollanda yerine Norveç gelmeli
            self.assertEqual(ranked[1]["country"], "Norveç")
            # Ping vermeyen sunucu elenmemiş ve listede yer almış olmalı
            self.assertTrue(any(r["id"] == "Polonya/pl-unreachable.ovpn" for r in ranked))

            # 5000 kayıt sınırı testi
            store.history = [{"ts": i, "server_id": "x"} for i in range(MAX_HISTORY_RECORDS + 5)]
            store.record_attempt("Hollanda/nl-1.ovpn", "Hollanda", "nl-1", True, 10, "kullanıcı kesti", 100.0, 40.0)
            self.assertEqual(len(store.history), MAX_HISTORY_RECORDS)

    def test_05_auth_txt_icacls_and_no_password_leak(self):
        """auth.txt iki satır yazılmalı, icacls ile sadece mevcut kullanıcıya izinli olmalı ve şifre sızmamalıdır."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            eng = ProxyEngine(data_dir=base)
            api = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=eng)
            secret = "Ornek_Test_Sifresi_000"

            res = api.vpn_save_settings(r"C:\Program Files\OpenVPN\bin\openvpn.exe", "vpn_user", secret)
            self.assertTrue(res["ok"])

            auth_path = api.vpn.auth_path
            self.assertEqual(auth_path.read_text(encoding="utf-8"), f"vpn_user\n{secret}\n")

            acl_out = run_hidden(["icacls", str(auth_path)], timeout=4.0)
            cur_user = os.environ.get("USERNAME", "")
            self.assertIn(cur_user.lower(), acl_out.lower())
            self.assertNotIn("everyone", acl_out.lower())
            self.assertNotIn("builtin\\users", acl_out.lower())

            snap_str = json.dumps(api.snapshot(), ensure_ascii=False)
            self.assertNotIn(secret, snap_str)
            self.assertNotIn(secret, " ".join(eng.stats.get_logs()))

            # Arayüz talep ettiğinde (göz simgesi / ayar penceresi) kayıtlı şifre okunabilmeli
            pwd_res = api.vpn_get_saved_password()
            self.assertTrue(pwd_res["ok"])
            self.assertEqual(pwd_res["veri"]["password"], secret)
            self.assertEqual(pwd_res["veri"]["username"], "vpn_user")

    def test_06_no_management_connection_never_freezes_ui(self):
        """Management portu kapalıyken connect/snapshot/disconnect arayüzü dondurmadan hızlıca dönmelidir."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fake_exe = base / "openvpn.exe"
            fake_exe.write_bytes(b"MZ")
            ensure_openvpn_dirs(base)
            ovpn = base / "OpenVPN" / "Hollanda" / "nl-test.ovpn"
            ovpn.write_text(VALID_OVPN.format(ip="185.107.56.1", port=1194), encoding="utf-8")
            valid, _ = scan_openvpn_configs(base)

            closed_port = _free_port()
            mgr = OpenVPNManager(base_dir=base, mgmt_port=closed_port, connect_timeout=1.1)

            t0 = time.monotonic()
            ok, _ = mgr.connect_server(str(fake_exe), valid[0], "u", "p", launcher=lambda *_: 42)
            self.assertTrue(ok)
            self.assertLess(time.monotonic() - t0, 0.8)

            t1 = time.monotonic()
            snap = mgr.get_snapshot(str(fake_exe))
            self.assertLess(time.monotonic() - t1, 0.3)
            self.assertIn(snap["state"], ("Bağlanıyor", "Kesildi"))

            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline and mgr.state != "Kesildi":
                time.sleep(0.1)
            snap2 = mgr.get_snapshot(str(fake_exe))
            self.assertEqual(snap2["state"], "Kesildi")
            self.assertIn("zaman aşımı", snap2["last_error"].lower())
            mgr.disconnect(wait=True)

    def test_07_mock_management_hold_connected_bytecount_and_sigterm(self):
        """Sahte 127.0.0.1 management sunucusuyla hold release, CONNECTED, bytecount ve signal SIGTERM doğrulanır."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fake_exe = base / "openvpn.exe"
            fake_exe.write_bytes(b"MZ")
            ensure_openvpn_dirs(base)
            ovpn = base / "OpenVPN" / "Romanya" / "ro-free-01.ovpn"
            ovpn.write_text(VALID_OVPN.format(ip="185.40.10.9", port=1194), encoding="utf-8")
            valid, _ = scan_openvpn_configs(base)

            received_cmds: list[str] = []
            sigterm_evt = threading.Event()
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.bind(("127.0.0.1", 0))
            srv.listen(4)
            port = srv.getsockname()[1]

            def _mock_mgmt():
                try:
                    conn, _ = srv.accept()
                    with conn:
                        conn.settimeout(3.0)
                        conn.sendall(b">HOLD:Waiting for hold release\r\n")
                        buf = ""
                        sent = False
                        while True:
                            try:
                                data = conn.recv(1024)
                            except socket.timeout:
                                break
                            if not data:
                                break
                            buf += data.decode("ascii", errors="ignore")
                            while "\n" in buf:
                                line, buf = buf.split("\n", 1)
                                cmd = line.strip()
                                if cmd:
                                    received_cmds.append(cmd)
                                if cmd == "hold release" and not sent:
                                    sent = True
                                    ts = int(time.time())
                                    conn.sendall(f">STATE:{ts},CONNECTED,SUCCESS,10.8.0.2,185.40.10.9\r\n".encode())
                                    conn.sendall(b">BYTECOUNT:2097152,524288\r\n")
                                elif cmd == "signal SIGTERM":
                                    sigterm_evt.set()
                                    return
                finally:
                    srv.close()

            th = threading.Thread(target=_mock_mgmt, daemon=True)
            th.start()

            mgr = OpenVPNManager(base_dir=base, mgmt_port=port, connect_timeout=5.0)
            cmd_list = mgr.build_launch_cmd(fake_exe, ovpn, port)
            cmd_str = " ".join(cmd_list)
            for flag in ("--config", "--auth-user-pass", f"--management 127.0.0.1 {port}", "--management-hold", "--connect-retry 1", "--verb 3"):
                self.assertIn(flag, cmd_str)

            ok, _ = mgr.connect_server(str(fake_exe), valid[0], "u1", "p1", launcher=lambda *_: 42)
            self.assertTrue(ok)
            self.assertTrue(mgr.wait_until_connected(3.0))
            time.sleep(0.1)

            snap = mgr.get_snapshot(str(fake_exe))
            self.assertEqual(snap["state"], "Bağlı")
            self.assertEqual(snap["server_ip"], "185.40.10.9")
            self.assertEqual(snap["rx_bytes"], 2097152)
            self.assertEqual(snap["tx_bytes"], 524288)
            self.assertIn("hold off", received_cmds)
            self.assertIn("hold release", received_cmds)

            mgr.disconnect(wait=True)
            self.assertTrue(sigterm_evt.wait(timeout=2.0), f"signal SIGTERM alınmadı: {received_cmds}")
            th.join(timeout=2.0)

    def test_07b_auth_failure_state_and_assign_ip_grace(self):
        """OpenVPN 2.7 'EXITING,auth-failure' durumunu tanımalı ve ASSIGN_IP aşamasında erken kesmemelidir."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fake_exe = base / "openvpn.exe"
            fake_exe.write_bytes(b"MZ")
            ensure_openvpn_dirs(base)
            ovpn = base / "OpenVPN" / "Hollanda" / "nl-free-99.ovpn"
            ovpn.write_text(VALID_OVPN.format(ip="185.107.56.99", port=1194), encoding="utf-8")
            valid, _ = scan_openvpn_configs(base)

            # 1) EXITING,auth-failure algılanmalı ve last_auth_failed=True olmalı
            srv1 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv1.bind(("127.0.0.1", 0))
            srv1.listen(2)
            p1 = srv1.getsockname()[1]

            def _mock_auth_fail():
                try:
                    conn, _ = srv1.accept()
                    with conn:
                        conn.settimeout(2.0)
                        conn.recv(512)
                        ts = int(time.time())
                        conn.sendall(f">STATE:{ts},EXITING,auth-failure,,,,,\r\n".encode())
                        time.sleep(0.2)
                finally:
                    srv1.close()

            t1 = threading.Thread(target=_mock_auth_fail, daemon=True)
            t1.start()
            mgr1 = OpenVPNManager(base_dir=base, mgmt_port=p1, connect_timeout=3.0)
            ok, _ = mgr1.connect_server(str(fake_exe), valid[0], "u", "p", launcher=lambda *_: 42)
            self.assertTrue(ok)
            self.assertFalse(mgr1.wait_until_connected(2.5))
            self.assertTrue(mgr1.last_auth_failed)
            self.assertIn("kimlik doğrulama", mgr1.last_error.lower())
            mgr1.disconnect(wait=True)
            t1.join(timeout=2.0)

            # 2) ASSIGN_IP aşamasına geçildiyse kısa connect_timeout dolsa bile ek süre tanınmalı
            srv2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv2.bind(("127.0.0.1", 0))
            srv2.listen(2)
            p2 = srv2.getsockname()[1]

            def _mock_slow_netsh():
                try:
                    conn, _ = srv2.accept()
                    with conn:
                        conn.settimeout(4.0)
                        conn.recv(512)
                        ts = int(time.time())
                        conn.sendall(f">STATE:{ts},ASSIGN_IP,,10.96.0.5,,,,\r\n".encode())
                        time.sleep(1.5)  # connect_timeout=1.0s değerini aşar ama ASSIGN_IP ek süresiyle bağlanmalı
                        conn.sendall(f">STATE:{ts+2},CONNECTED,SUCCESS,10.96.0.5,185.107.56.99\r\n".encode())
                        time.sleep(0.5)
                finally:
                    srv2.close()

            t2 = threading.Thread(target=_mock_slow_netsh, daemon=True)
            t2.start()
            mgr2 = OpenVPNManager(base_dir=base, mgmt_port=p2, connect_timeout=1.0)
            ok2, _ = mgr2.connect_server(str(fake_exe), valid[0], "u", "p", timeout_sec=1.0, launcher=lambda *_: 42)
            self.assertTrue(ok2)
            self.assertTrue(mgr2.wait_until_connected(1.0))
            self.assertEqual(mgr2.state, "Bağlı")
            mgr2.disconnect(wait=True)
            t2.join(timeout=2.0)

    def test_08_killswitch_blocks_new_and_closes_active_connections(self):
        """'VPN koparsa proxy'yi durdur' (varsayılan açık) etkinken VPN kopunca proxy bağlantıları kesilmelidir."""
        with tempfile.TemporaryDirectory() as tmp:
            eng = ProxyEngine(data_dir=Path(tmp))
            api = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=eng)
            self.assertTrue(eng.vpn_killswitch)

            hp, sp = _free_port(), _free_port()
            ok, msg = eng.start("127.0.0.1", hp, sp, allowed_subnet="127.0.0.0/8")
            self.assertTrue(ok, msg)
            try:
                api._sync_vpn_killswitch()
                self.assertTrue(eng._vpn_blocked)
                with socket.create_connection(("127.0.0.1", hp), timeout=2) as s:
                    s.settimeout(2.0)
                    try:
                        s.sendall(b"GET http://example.com/ HTTP/1.1\r\nHost: example.com\r\n\r\n")
                        self.assertEqual(s.recv(1024), b"")
                    except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                        pass

                with api.vpn._lock:
                    api.vpn.state = "Bağlı"
                    api.vpn.adapter_ok = True
                api._sync_vpn_killswitch()
                self.assertFalse(eng._vpn_blocked)

                open_sock = socket.create_connection(("127.0.0.1", hp), timeout=2)
                open_sock.settimeout(2.0)
                time.sleep(0.1)

                with api.vpn._lock:
                    api.vpn.state = "Kesildi"
                api._sync_vpn_killswitch()
                self.assertTrue(eng._vpn_blocked)

                try:
                    self.assertEqual(open_sock.recv(1024), b"")
                except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                    pass
                finally:
                    open_sock.close()
            finally:
                eng.stop()

    def test_09_friendly_labels_and_no_proton_in_ui(self):
        """Teknik terimler yerine sade Türkçe etiketler üretilmeli ve arayüzde 'Proton' geçmemelidir."""
        self.assertEqual(friendly_server_name("Hollanda", "nl-free-278.protonvpn.udp"), "Hollanda 278")
        self.assertEqual(friendly_server_name("Romanya", "ro-free-12"), "Romanya 12")
        self.assertEqual(friendly_latency(76.0), "Çok iyi")
        self.assertEqual(friendly_latency(120.0), "İyi")
        self.assertEqual(friendly_drops(0), "Son 24 saatte hiç kesilmedi")
        stars, lbl = friendly_quality(95.0, True, 120.0)
        self.assertEqual(lbl, "Çok iyi")
        self.assertIn("★", stars)

        web_dir = ROOT_DIR / "web"
        checked = 0
        for ext in ("*.html", "*.js", "*.css"):
            for path in web_dir.rglob(ext):
                checked += 1
                txt = path.read_text(encoding="utf-8", errors="ignore").lower()
                self.assertNotIn("proton", txt, f"Arayüz dosyasında yasaklı kelime bulundu: {path}")
        self.assertGreater(checked, 5)

    def test_10_kill_all_vpn_and_safe_tray_fallback(self):
        """Mevcut VPN'leri kapat eylemi, ülke seçimi ve tepsi fallback güvenli şekilde dönmelidir."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            eng = ProxyEngine(data_dir=base)
            api = QuantumAPI(entry_script=ROOT_DIR / "main.py", engine=eng)

            # Pencere / tepsi bağlı değilken tepsiye küçült güvenli ok=False dönmeli
            tray_res = api.minimize_to_tray()
            self.assertFalse(tray_res["ok"])
            self.assertIn("mesaj", tray_res)

            # Acil kapatma eylemi sözleşmeye uymalı
            from unittest.mock import patch
            with patch("api.kill_all_openvpn", return_value=(True, "Test")):
                kill_res = api.vpn_kill_all()
            self.assertIn("ok", kill_res)
            self.assertIn("mesaj", kill_res)
            self.assertIn("veri", kill_res)

            # Ülke seçimi sahte exe ile anlaşılır hata dönmeli
            ensure_openvpn_dirs(base)
            (base / "OpenVPN" / "Hollanda" / "nl-free-149.ovpn").write_text(
                VALID_OVPN.format(ip="185.107.56.149", port=1194), encoding="utf-8"
            )
            c_res = api.vpn_connect_country("Hollanda", r"C:\olmayan\sahte.exe", "u", "p", require_admin=False)
            self.assertFalse(c_res["ok"])
            self.assertIn("bulunamadı", c_res["mesaj"].lower())

    def test_11_vpn_helper_token_allowlist_and_ipc(self):
        """Kalıcı VPN yardımcısı yalnızca 127.0.0.1 + doğru jeton + geçerli openvpn.exe/.ovpn kabul etmelidir."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ensure_openvpn_dirs(base)
            fake_ovpn_exe = base / "openvpn.exe"
            fake_ovpn_exe.write_bytes(b"MZ")
            fake_other_exe = base / "cmd.exe"
            fake_other_exe.write_bytes(b"MZ")

            valid_cfg = base / "OpenVPN" / "Hollanda" / "nl-free-10.ovpn"
            valid_cfg.write_text(VALID_OVPN.format(ip="185.107.56.10", port=1194), encoding="utf-8")
            outside_cfg = base / "disarida.ovpn"
            outside_cfg.write_text(VALID_OVPN.format(ip="185.107.56.10", port=1194), encoding="utf-8")

            auth_file = base / "vpn" / "auth.txt"
            auth_file.parent.mkdir(parents=True, exist_ok=True)
            auth_file.write_text("user\npass\n", encoding="utf-8")

            launched = []
            def fake_launcher(exe_p, cmd_list, cwd):
                launched.append((exe_p, cmd_list, cwd))
                return 4321

            srv = VPNHelperServer(base, launcher=fake_launcher)
            srv.start_in_background()
            try:
                # 1) Token dosyası icacls ile mevcut kullanıcıya kilitli olmalı
                tok_path = base / "vpn" / "helper_token.txt"
                acl = run_hidden(["icacls", str(tok_path)], timeout=4.0).lower()
                self.assertIn(os.environ.get("USERNAME", "").lower(), acl)
                self.assertNotIn("everyone", acl)

                # 2) Ping çalışmalı
                st = helper_ping(base)
                self.assertTrue(st["running"])

                # 3) Yanlış jeton reddedilmeli
                bad_tok = srv._handle_command({"token": "yanlis", "cmd": "ping"})
                self.assertFalse(bad_tok["ok"])

                # 4) openvpn.exe dışındaki çalıştırılabilir ve OpenVPN\ dışındaki .ovpn reddedilmeli
                ok_bad_exe, _, _ = helper_start_openvpn(base, fake_other_exe, valid_cfg, auth_file, 17505)
                self.assertFalse(ok_bad_exe)
                ok_bad_cfg, _, _ = helper_start_openvpn(base, fake_ovpn_exe, outside_cfg, auth_file, 17505)
                self.assertFalse(ok_bad_cfg)
                self.assertEqual(len(launched), 0)

                # 5) Geçerli istek başarıyla başlatmalı
                ok_go, _, pid = helper_start_openvpn(base, fake_ovpn_exe, valid_cfg, auth_file, 17505)
                self.assertTrue(ok_go)
                self.assertEqual(pid, 4321)
                self.assertEqual(len(launched), 1)
                self.assertIn("--management-hold", launched[0][1])

                # 6) Durdurma ve temiz kapatma
                ok_stop, _ = helper_stop_openvpn(base)
                self.assertTrue(ok_stop)
                self.assertTrue(helper_shutdown(base))
            finally:
                srv.stop()

    def test_12_seed_default_ovpn_preserves_existing_and_strips_comments(self):
        """Gömülü OpenVPN_default sunucuları ilk açılışta kopyalanmalı, kullanıcı dosyalarını ezmemeli ve yorumlar temizlenmelidir."""
        from system.vpn_store import sanitize_ovpn_text

        dirty = "# Username: gizli_hesap_123\n; baska yorum\nclient\ndev tun\nproto udp\nremote 1.2.3.4 1194\n"
        cleaned = sanitize_ovpn_text(dirty)
        self.assertNotIn("gizli_hesap_123", cleaned)
        self.assertNotIn("#", cleaned)
        self.assertIn("remote 1.2.3.4 1194", cleaned)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            def_nl = base / "OpenVPN_default" / "Hollanda"
            def_nl.mkdir(parents=True)
            (def_nl / "nl-free-01.ovpn").write_text(VALID_OVPN.format(ip="185.107.56.1", port=1194), encoding="utf-8")
            (def_nl / "nl-free-02.ovpn").write_text(VALID_OVPN.format(ip="185.107.56.2", port=1194), encoding="utf-8")

            # Kullanıcının önceden düzenlediği dosya korunmalı, eksik olan kopyalanmalı
            usr_nl = base / "OpenVPN" / "Hollanda"
            usr_nl.mkdir(parents=True)
            custom_txt = VALID_OVPN.format(ip="9.9.9.9", port=51820)
            (usr_nl / "nl-free-01.ovpn").write_text(custom_txt, encoding="utf-8")

            valid, invalid = scan_openvpn_configs(base)
            self.assertEqual(len(invalid), 0)
            self.assertEqual(len(valid), 2)
            by_file = {v["file_name"]: v for v in valid}
            # Kullanıcının kendi nl-free-01.ovpn dosyası ezilmemiş olmalı
            self.assertEqual(by_file["nl-free-01.ovpn"]["remote_host"], "9.9.9.9")
            # Eksik nl-free-02.ovpn gömülü klasörden otomatik kopyalanmış olmalı
            self.assertEqual(by_file["nl-free-02.ovpn"]["remote_host"], "185.107.56.2")


if __name__ == "__main__":
    unittest.main(verbosity=2)
