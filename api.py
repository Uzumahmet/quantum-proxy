# -*- coding: utf-8 -*-
"""Quantum Proxy pywebview JS-Python köprüsü: anlık snapshot, arka plan hotspot/sızıntı izleyici ve JSON eylemler."""

import csv
import datetime
import ipaddress
import os
import shutil
import threading
import time
from pathlib import Path

from core.adblock_listeleri import parse_local_domain_file
from core.backup import export_backup_zip, import_backup_zip
from core.engine import ProxyEngine
from core.guests import Guests
from core.live_traffic import LiveTraffic
from core.certificates import Certificates, Problem, TERMS
from core.network_api import NetworkAPI, _resp
from system.app_routes import AppRoutes, choices
from core.local_adblock import LocalAdblockProxy
from core.stats import format_bytes
from system.leakcheck import check_ttl_and_leaks
from chrome import set_caption_color
from system.netinfo import get_local_ips, hotspot_adaptoru, run_diagnostics, suggest_static_client_ip
from system.openvpn import OpenVPNManager, is_admin, kill_all_openvpn, read_saved_auth, relaunch_as_admin, write_auth_file
from system.speedtest import SpeedTestRunner
from system.vpn_perm import (
    ensure_helper_running,
    fix_ttl_65_system,
    get_permanent_permission_status,
    install_permanent_helper,
    reset_ttl_default_system,
    uninstall_permanent_helper,
)
from system.vpn_smart import SmartConnectController
from system.vpn_store import VPNHistoryStore
from system.winint import add_windows_firewall_rules, is_startup_enabled, set_startup_enabled
from system.winproxy import WindowsSystemProxy

TTL_FIX_CMD = "netsh int ipv4 set global defaultcurhoplimit=65 ; netsh int ipv6 set global defaultcurhoplimit=65"


class QuantumAPI(NetworkAPI):
    """Ön yüzün pywebview.api üzerinden çağırdığı tüm iş parçacığı güvenli metotları sunar."""

    def __init__(self, entry_script: Path, engine: ProxyEngine | None = None, data_dir: Path | None = None):
        self.entry_script = Path(entry_script)
        self.engine = engine or ProxyEngine(data_dir=data_dir or self.entry_script.parent)
        self._traffic = LiveTraffic()
        self._guests = Guests(self.engine, self._guest_notice)
        self._certs = Certificates(self._guests, self._guest_notice)
        self._window = None
        self._frameless = False
        self._on_tray_cb = None
        self._on_close_cb = None
        self._on_notify_cb = None

        self._lock = threading.Lock()
        self._stop_evt = threading.Event()
        self._ready = False
        self._init_error = ""
        self._uptime_start: float | None = None
        self._waiting_for_hotspot = False
        self._hotspot: dict = {"name": "", "ip": "", "subnet": "", "status": "kapalı"}
        self._leaks: dict = {
            "ipv4_ttl": None, "ipv6_ttl": None, "vpn_active": False,
            "vpn_name": "", "ipv6_exit": False, "has_warning": False,
            "fix_cmd": "", "checked": False,
        }
        self._notices: list[dict] = []
        self._recent_notices = []
        self._next_static_octet = 50
        self._last_speed = (0.0, 0.0, 0, 0)
        self._last_sample_ts = 0.0
        self._bg_thread: threading.Thread | None = None
        self._legacy_files: list[Path] = self._find_legacy_history()
        self._low_speed_ticks = 0
        self._low_speed_prompt = False
        self._vpn_user_connected = False
        self._vpn_reconnect_at = 0.0
        self._vpn_reconnect_tries = 0
        self._last_vpn_state = "Kesildi"
        self._notified_pending_ips: set[str] = set()
        self._auto_start_done = False
        base_dir = Path(self.engine.storage.base_dir)
        self._route_lock = threading.Lock()
        self._system_proxy_managed = False
        self.app_routes = AppRoutes(self._restore_after_routes)
        from system.app_routes import expand_profiles
        try:
            self.app_routes.profiles = expand_profiles(self.engine.storage.load_settings().get("app_routes", {}))
        except ValueError:
            self.app_routes.profiles = {}
        self.engine.app_profiles = self.app_routes.profiles
        self.local_adblock = LocalAdblockProxy(self.engine)
        self.win_proxy = WindowsSystemProxy(base_dir)
        self.speedtest = SpeedTestRunner(base_dir)
        self.vpn_store = VPNHistoryStore(base_dir / "vpn")
        self.vpn = OpenVPNManager(
            base_dir=base_dir,
            on_state_change=self._sync_vpn_killswitch,
            on_session_end=self._on_vpn_session_end,
        )
        self.smart_vpn = SmartConnectController(
            base_dir=base_dir,
            vpn=self.vpn,
            store=self.vpn_store,
            on_hotspot_warn=lambda msg: self._push_notice(msg, "warning"),
        )
        self._sync_vpn_killswitch()

    def attach_window(self, window, frameless: bool, on_tray=None, on_close=None, on_notify=None):
        """pywebview pencere referansını ve sistem tepsisi geri çağrılarını bağlar."""
        self._window = window
        self._frameless = frameless
        self._on_tray_cb = on_tray
        self._on_close_cb = on_close
        self._on_notify_cb = on_notify

    def _notify_desktop(self, title: str, message: str, kind: str = "info"):
        """Açıksa Windows sistem tepsisi üzerinden masaüstü bildirimi gösterir."""
        if not self.engine.tray_notifications or not self._on_notify_cb:
            return
        try:
            self._on_notify_cb(title, message, kind)
        except Exception:
            pass

    def sync_local_pc_adblock(self) -> tuple[bool, str]:
        """Bu bilgisayar (yerel PC) reklam engelleme sunucusunu ve Windows PAC ayarını durumla eşler."""
        if not self._system_proxy_managed:
            return True, "Hazır"
        want_active = bool(self.engine.adblock_local_pc and not self.app_routes.control)
        if want_active:
            ok_srv, msg_srv = self.local_adblock.start()
            if not ok_srv:
                return False, msg_srv
            if not self.win_proxy.active or self.win_proxy.pac_url != self.local_adblock.pac_url:
                ok_win, msg_win = self.win_proxy.enable_pac(self.local_adblock.pac_url)
                if not ok_win:
                    self.local_adblock.stop()
                    return False, msg_win
                return True, msg_win
            return True, "Bu bilgisayar için reklam engelleme aktif."
        restored, msg = self.win_proxy.restore()
        if not restored:
            return False, msg
        self.local_adblock.stop()
        return True, "Bu bilgisayar için yerel reklam engelleme kapatıldı."

    def start_background(self):
        """İlk hotspot/sızıntı hazırlığını, yerel PC reklam korumasını ve 3 sn'lik hotspot izleyicisini başlatır."""
        self._system_proxy_managed = True
        try:
            if not (self.engine.adblock_local_pc):
                self.win_proxy.cleanup_stale_if_needed()
            else:
                self.sync_local_pc_adblock()
        except Exception:
            pass
        if self._bg_thread and self._bg_thread.is_alive():
            return
        self._stop_evt.clear()
        self._bg_thread = threading.Thread(target=self._background_loop, daemon=True)
        self._bg_thread.start()

    def _guest_notice(self, message):
        self._push_notice(message)
        self._notify_desktop("Quantum Proxy", message)

    def certificate_action(self, action, data):
        try:
            if action=="terms":
                os.startfile(TERMS)
            else:
                self._certs.start(action,data)
            return _resp(True,"",self._certs.snapshot())
        except Problem as exc:
            return _resp(False,str(exc))
        except Exception:
            return _resp(False,"Sertifika işlemi başlatılamadı.")

    def portal_qr(self):
        import segno
        entry = self._guests.snapshot().get("entry")
        return segno.make(entry, micro=False).png_data_uri(scale=5, border=4) if entry else ""

    def guest_action(self, action, value=""):
        if action=="setup" and self._certs.busy:
            return _resp(False,"Önce sertifika işleminin tamamlanmasını bekleyin.")
        try:
            code = self._guests.command(action, value)
            if action == "start" and self.engine.proxy_requires_portal and self.engine.auto_start_on_launch:
                result = self.start_proxy()
                if not result["ok"]:
                    self._guest_notice("Portal açık. Manuel proxy başlatılamadı. "+result["mesaj"])
            return _resp(True, "", dict(code=code, state=self._guests.snapshot()))
        except (ValueError, OSError, RuntimeError) as exc:
            return _resp(False, str(exc) or "Misafir Ağı başlatılamadı. Hotspot ve 53/80 portlarını kontrol edin.")

    def shutdown(self):
        """Windows sistem proxy'sini geri alır; Akıllı Bağlan'ı, OpenVPN'i ve proxy motorunu temiz durdurur."""
        self._stop_evt.set()
        self._guests.stop()
        self.app_routes.stop()
        try:
            self.speedtest.cancel()
        except Exception:
            pass
        try:
            self.win_proxy.restore()
            self.local_adblock.stop()
        except Exception:
            pass
        try:
            self.smart_vpn.cancel()
            self.vpn.disconnect(wait=True, end_reason="kullanıcı kesti", force_cleanup=bool(self.vpn._launched_via_helper))
        except Exception:
            pass
        self.engine.domains.save_stats()
        self.engine.stop()

    def _on_vpn_session_end(self, srv: dict, was_ok: bool, dur_sec: float, end_reason: str):
        """Bitmiş VPN oturumunu history.json'a yazar ve puan tablosunu yeniler."""
        self.vpn_store.record_attempt(
            srv.get("id", ""),
            srv.get("country", ""),
            srv.get("server_name", ""),
            was_ok,
            dur_sec,
            end_reason,
            None,
            None,
        )
        self.smart_vpn.refresh_scoreboard()

    def _sync_vpn_killswitch(self):
        """'VPN koparsa proxy'yi durdur' açıksa VPN bağlı ve adaptör aktif değilken proxy trafiğini keser."""
        cur_state = self.vpn.state
        if self.app_routes.control and (self.vpn.adapter_ok or cur_state != "Kesildi"):
            self.app_routes.stop("VPN algılandı, uygulama yönlendirmesi durduruldu.")
            self._restore_after_routes()
        if cur_state != self._last_vpn_state:
            self._last_vpn_state = cur_state
            self.engine.dns_cache.clear()
        self.engine.router.suspend(bool(self.vpn.adapter_ok or cur_state != "Kesildi" or self.engine.vpn_killswitch))
        if self.engine.vpn_killswitch:
            self.engine.set_vpn_blocked(not self.vpn.is_vpn_secure(require_adapter=True))
        else:
            self.engine.set_vpn_blocked(False)

    def _push_notice(self, mesaj: str, kind: str = "info"):
        with self._lock:
            self._notices.append({"mesaj": mesaj, "kind": kind})
            self._recent_notices = [(time.strftime("%H:%M"), mesaj)] + self._recent_notices[:19]

    def _background_loop(self):
        # 1. İlk hotspot taraması
        try:
            hs = hotspot_adaptoru()
        except Exception as exc:
            hs = {"name": "", "ip": "", "subnet": "", "status": "kapalı"}
            with self._lock:
                self._init_error = f"Ağ bilgisi okunamadı: {exc}"
        self._refresh_local_ips()
        with self._lock:
            self._hotspot = hs
            self._ready = True

        # 2. İlk sızıntı ve VPN adaptör kontrolü (splash'i engellemeden arka planda)
        self._run_leak_check_sync()
        self.vpn.refresh_adapter_status()
        self._sync_vpn_killswitch()

        # 3. Açılışta otomatik başlatma açıksa ve hotspot hazırsa proxy'yi hemen aç
        if self.engine.auto_start_on_launch and not self._auto_start_done:
            self._auto_start_done = True
            if hs.get("status") == "açık" and hs.get("ip") and not self.engine.running:
                res_auto = self.start_proxy()
                if res_auto["ok"]:
                    self._push_notice("Açılışta Quantum Proxy otomatik başlatıldı.", "success")

        tick = 0
        while not self._stop_evt.wait(3.0):
            tick += 1
            self._certs.tick()
            if (self.app_routes.control or self.engine.router.config["mode"] != "off") and tick % 3 == 1:
                threading.Thread(target=self.engine.router.refresh, daemon=True).start()
            try:
                if self.app_routes.control and self.engine.router.virtual:
                    self.app_routes.stop("Sanal rota değişti, yönlendirme durduruldu.")
                    self._restore_after_routes()
                self.vpn.refresh_adapter_status()
                self._sync_vpn_killswitch()
                self._check_vpn_auto_reconnect()
            except Exception:
                pass
            try:
                self._check_device_controls_and_pending()
            except Exception:
                pass
            try:
                hs = hotspot_adaptoru()
            except Exception:
                continue

            should_rebind = False
            should_autostart = False
            with self._lock:
                self._hotspot = hs
                if self.engine.running and hs["status"] == "açık" and hs["ip"] and hs["ip"] != self.engine.bind_ip:
                    should_rebind = True
                if self._waiting_for_hotspot and hs["status"] == "açık" and hs["ip"]:
                    should_autostart = True

            if should_rebind:
                ok, _ = self.engine.rebind(hs["ip"], hs["subnet"])
                if ok:
                    self._push_notice(f"Hotspot IP değişti ({hs['ip']}) — otomatik yeniden bağlandı.", "info")

            if should_autostart:
                res = self.start_proxy()
                if res["ok"]:
                    self._push_notice(f"Mobil erişim noktası algılandı, Quantum Proxy başlatıldı ({hs['ip']}).", "success")

            if tick % 5 == 0:
                self._refresh_local_ips()
            if tick % 10 == 0 and self.engine.running:
                self.engine.stats.save_usage()
                self.engine.domains.save_stats()
            if tick == 2 or (tick > 0 and tick % 600 == 0):
                self.engine.blocklists.update_due_async(
                    on_done=lambda ok, msg: self._push_notice(msg, "success" if ok else "warning")
                )
            self._check_passive_vpn_speed()

    def _check_passive_vpn_speed(self):
        """Bağlıyken proxy'den geçen hızı pasif izler; uzun süre çok düşükse uyarır veya otomatik değiştirir."""
        if self.vpn.state != "Bağlı" or self.smart_vpn.busy or self.engine.vpn_locked_server:
            self._low_speed_ticks = 0
            return
        devs = self.engine.stats.get_device_snapshots()
        active_conns = sum(d["active_conns"] for d in devs)
        rx_m, tx_m, _, _ = self._last_speed
        total_mbps = rx_m + tx_m
        if active_conns > 0 and 0.01 < total_mbps < 0.8:
            self._low_speed_ticks += 1
        else:
            self._low_speed_ticks = 0

        if self._low_speed_ticks >= 15:  # ~45 sn kesintisiz çok düşük hız
            self._low_speed_ticks = 0
            if self.engine.vpn_auto_switch:
                self._push_notice("VPN hızı uzun süredir düşük, daha iyi sunucu otomatik deneniyor...", "warning")
                self._notify_desktop("Quantum Proxy • VPN", "Hız uzun süredir düşük, daha iyi sunucu deneniyor...", "warning")
                self.vpn_smart_connect(self.engine.vpn_exe_path, self.engine.vpn_username, "")
            else:
                self._notify_desktop("Quantum Proxy • VPN", "VPN hızı uzun süredir düşük. Daha iyi sunucu deneyebilirsiniz.", "warning")
                with self._lock:
                    self._low_speed_prompt = True

    def _check_vpn_auto_reconnect(self) -> bool:
        """Kullanıcı VPN'i açtıysa ve bağlantı beklenmedik şekilde koptuysa otomatik yeniden bağlanır."""
        if not self.engine.vpn_auto_reconnect or not self._vpn_user_connected or self.smart_vpn.busy:
            return False
        if self.vpn.state == "Bağlı":
            self._vpn_reconnect_tries = 0
            return False
        if self.vpn.state not in ("Kesildi", "Hata"):
            return False
        now = time.monotonic()
        if now < self._vpn_reconnect_at or self._vpn_reconnect_tries >= 5:
            return False
        perm = get_permanent_permission_status(Path(self.engine.storage.base_dir))
        if not perm.get("ready_without_uac"):
            return False
        self._vpn_reconnect_tries += 1
        self._vpn_reconnect_at = now + 12.0
        self._push_notice(
            f"VPN bağlantısı koptu — otomatik yeniden bağlanılıyor ({self._vpn_reconnect_tries}/5)...",
            "warning",
        )
        self._notify_desktop(
            "Quantum Proxy • VPN Koptu",
            "Güvenli bağlantı kesildi, en iyi sunucuya otomatik yeniden bağlanılıyor.",
            "warning",
        )
        res = self.vpn_smart_connect(self.engine.vpn_exe_path, self.engine.vpn_username, "", require_admin=False)
        return bool(res.get("ok"))

    def _check_device_controls_and_pending(self):
        """Kota aşımı, geçici duraklatma ve onay bekleyen yeni cihazları denetler."""
        quota_events = self.engine.enforce_device_controls()
        for dev_name, reason in quota_events:
            msg = f"{dev_name}: {reason}."
            self._push_notice(msg, "warning")
            self._notify_desktop("Quantum Proxy • Veri Kotası", msg, "warning")

        for dev in self.engine.stats.get_device_snapshots():
            ip = dev["ip"]
            if dev["status"] == "Onay bekliyor":
                if ip not in self._notified_pending_ips:
                    self._notified_pending_ips.add(ip)
                    msg = f"Yeni cihaz onay bekliyor: {dev['primary_name']} ({ip})"
                    self._push_notice(msg)
                    self._notify_desktop("Quantum Proxy • Yeni Cihaz", msg, "info")
            else:
                self._notified_pending_ips.discard(ip)

    def _refresh_local_ips(self):
        """Bu bilgisayarın tüm yerel adreslerini istatistiklere bildirir (cihaz sayılmaz)."""
        try:
            self.engine.stats.set_local_ips(get_local_ips())
        except Exception:
            pass

    def _find_legacy_history(self) -> list[Path]:
        """Önceki sürümlerden kalmış site/hedef geçmişi dosyalarını arar (usage.json hariç)."""
        base = Path(self.engine.storage.base_dir)
        if (base / "legacy_history_prompt.json").exists():
            return []
        found: list[Path] = []
        for pattern in ("history*.json", "gecmis*.json", "baglanti_gecmisi*", "connections*.json", "*gecmis*.csv", "*history*.csv"):
            for f in base.glob(pattern):
                if f.is_file() and f not in found:
                    found.append(f)
        return found

    def legacy_history_answer(self, delete: bool) -> dict:
        base = Path(self.engine.storage.base_dir)
        removed = 0
        if delete:
            for f in self._legacy_files:
                try:
                    f.unlink()
                    removed += 1
                except OSError:
                    pass
        self._legacy_files = []
        try:
            (base / "legacy_history_prompt.json").write_text('{"answered": true}', encoding="utf-8")
        except OSError:
            pass
        return _resp(True, f"Eski site geçmişi silindi ({removed} dosya)." if delete else "Eski site geçmişi bırakıldı.")

    def baslik_rengi(self, hex_color: str, text_hex: str = "", dark_mode=None) -> dict:
        """JS'in geçiş sırasında gönderdiği güncel üst rengi ve tema kipini pencere başlık çubuğuna uygular."""
        dm = None if dark_mode is None else bool(dark_mode)
        ok = set_caption_color(self._window, str(hex_color or ""), str(text_hex or ""), dm) if self._window else False
        return _resp(ok)

    def _run_leak_check_sync(self) -> dict:
        try:
            raw = check_ttl_and_leaks()
            if raw["ipv4_ttl"] is None or raw["ipv6_ttl"] is None:
                raise ValueError("TTL okunamadı")
            has_warn = (raw["ipv4_ttl"] != 65) or (raw["ipv6_ttl"] != 65) or bool(raw["ipv6_exit"])
            data = {
                "ipv4_ttl": raw["ipv4_ttl"],
                "ipv6_ttl": raw["ipv6_ttl"],
                "vpn_active": bool(raw["vpn_active"]),
                "vpn_name": str(raw["vpn_name"] or ""),
                "ipv6_exit": bool(raw["ipv6_exit"]),
                "has_warning": has_warn,
                "fix_cmd": TTL_FIX_CMD if (raw["ipv4_ttl"] != 65 or raw["ipv6_ttl"] != 65) else "",
                "checked": True, "last_success": time.time(),
            }
        except Exception:
            data = dict(self._leaks, checked=False, failed=True, has_warning=True, fix_cmd="")
        with self._lock:
            self._leaks = data
        return data

    # -------------------------------------------------------------------------
    # ANA ANLIK GÖRÜNTÜ (JS HER 1 SN ÇAĞIRIR)
    # -------------------------------------------------------------------------
    def snapshot(self) -> dict:
        """Arayüzün tek çağrıda ihtiyaç duyduğu tüm canlı durum verisini döner."""
        now = time.monotonic()
        if now - self._last_sample_ts >= 0.85:
            self._last_speed = self.engine.stats.sample_speeds()
            self._last_sample_ts = now
        rx_mbps, tx_mbps, total_rx, total_tx = self._last_speed

        with self._lock:
            hs = dict(self._hotspot)
            leaks = dict(self._leaks)
            ready = self._ready
            init_err = self._init_error
            waiting = self._waiting_for_hotspot
            uptime_start = self._uptime_start
            notices = list(self._notices)
            self._notices.clear()

        uptime_sec = int(time.time() - uptime_start) if (self.engine.running and uptime_start) else 0

        # Cihazlar
        raw_devs = self.engine.stats.get_device_snapshots()
        devices = []
        for d in sorted(
            raw_devs,
            key=lambda x: (x["status"] == "Engelli", x["status"] != "Onay bekliyor", -x["active_conns"], x["ip"]),
        ):
            ip = d["ip"]
            mac = d.get("mac", "")
            tot = d["rx_bytes"] + d["tx_bytes"]
            q_eval = self.engine.controls.evaluate_quota(ip, d["daily_bytes"], d["monthly_bytes"], mac)
            p_eval = self.engine.controls.check_pause_state(ip, mac)
            s_eval = self.engine.controls.get_schedule(ip, mac)
            devices.append({
                "ip": ip,
                "mac": mac,
                "hostname": d["hostname"],
                "primary_name": d["primary_name"],
                "estimated_label": d["estimated_label"],
                "is_estimated": d["is_estimated"],
                "device_type": d["device_type"],
                "status": d["status"],
                "active_conns": d["active_conns"],
                "speed_mbps": round(d["speed_mbps"], 2),
                "speed_history": d.get("speed_history", []),
                "total_bytes": tot,
                "total_bytes_fmt": format_bytes(tot),
                "daily_fmt": format_bytes(d["daily_bytes"]),
                "monthly_fmt": format_bytes(d["monthly_bytes"]),
                "last_seen": d["last_seen"] or "-",
                "speed_limit_mbps": self.engine.limiter.get_device_limit(ip),
                "adblock_exempt": self.engine.access.is_device_exempt(ip, mac),
                "quota": q_eval,
                "pause": p_eval,
                "schedule": s_eval,
            })

        ab = self.engine.access.get_adblock_snapshot()
        vpn_snap = self.vpn.get_snapshot(self.engine.vpn_exe_path)
        smart_snap = self.smart_vpn.get_snapshot()
        vpn_snap.update({
            "exe_path": self.engine.vpn_exe_path,
            "username": self.engine.vpn_username,
            "killswitch": self.engine.vpn_killswitch,
            "speed_test": self.engine.vpn_speed_test,
            "auto_switch": self.engine.vpn_auto_switch,
            "auto_reconnect": self.engine.vpn_auto_reconnect,
            "locked_server": self.engine.vpn_locked_server,
            "proxy_blocked": self.engine._vpn_blocked,
            "low_speed_prompt": self._low_speed_prompt,
            "setup_complete": bool(vpn_snap["exe_found"] and vpn_snap["has_saved_auth"] and len(smart_snap.get("servers", [])) > 0),
            "smart": smart_snap,
            "last_error": smart_snap["last_error"] or vpn_snap["last_error"],
        })
        pac_url = f"http://{hs['ip']}:{self.engine.http_port}/proxy.pac" if (hs.get("status") == "açık" and hs.get("ip")) else ""
        return {
            "recent_notices": self._recent_notices,
            "certificate": self._certs.snapshot(),
            "guest": self._guests.snapshot(),
            "traffic": self._traffic.sample(self.engine.router.names),
            "pc_filter": dict(self.engine.pc_filter.get_adblock_snapshot(),
                              allow=self.engine.pc_filter.get_whitelist(),
                              deny=[v["domain"] for v in self.engine.pc_filter.get_custom_domains()]),
            "network": dict(self.engine.router.snapshot(), native=self.app_routes.snapshot()),
            "ready": ready,
            "init_error": init_err,
            "frameless": self._frameless,
            "running": self.engine.running,
            "waiting_for_hotspot": waiting,
            "uptime_sec": uptime_sec,
            "speed_rx_mbps": round(rx_mbps, 2),
            "speed_tx_mbps": round(tx_mbps, 2),
            "speed_total_mbps": round(rx_mbps + tx_mbps, 2),
            "speed_history": self.engine.stats.get_speed_history(),
            "total_bytes": total_rx + total_tx,
            "total_bytes_fmt": format_bytes(total_rx + total_tx),
            "hotspot": hs,
            "pac_url": pac_url,
            "dns_cache": self.engine.dns_cache.get_stats(),
            "devices": devices,
            "blocked": [e for e in self.engine.access.get_blocked_entries() if not self.engine.stats.is_self_ip(e["ip"])],
            "custom_domains": self.engine.access.get_custom_domains(),
            "whitelist": self.engine.access.get_whitelist(),
            "domain_monitor": self.engine.domains.get_snapshot(device_name_fn=self.engine.stats.get_display_name),
            "adblock": {
                "enabled": ab["enabled"],
                "local_pc_enabled": bool(self.engine.adblock_local_pc),
                "local_pc_active": bool(self.local_adblock.running and self.win_proxy.active),
                "local_pc_port": int(self.local_adblock.port or 0),
                "categories": ab["categories"],
                "imported_count": ab["imported_count"],
                "provider_domains_count": ab["provider_domains_count"],
                "exempt_count": ab["exempt_count"],
                "today_count": ab["today_count"],
                "total_count": ab["total_count"],
                "providers": self.engine.blocklists.get_snapshot(),
            },
            "usage": self.engine.stats.get_usage_summary(30),
            "legacy_history_prompt": bool(self._legacy_files),
            "vpn": vpn_snap,
            "speedtest": self.speedtest.get_snapshot(),
            "settings": {
                "http_port": self.engine.http_port,
                "socks_port": self.engine.socks_port,
                "ipv4_only": self.engine.ipv4_only,
                "dns_cache_enabled": self.engine.dns_cache.enabled,
                "dns_cache_ttl": int(self.engine.dns_cache.ttl),
                "allow_new_devices": self.engine.access.allow_new_devices,
                "auth_enabled": self.engine.auth_enabled,
                "auth_user": self.engine.auth_user,
                "has_saved_password": bool(self.engine.auth_pass),
                "global_speed_limit_mbps": self.engine.limiter.global_limit_mbps,
                "startup_enabled": is_startup_enabled(),
                "speedtest_light": self.engine.speedtest_light,
                "proxy_requires_portal": self.engine.proxy_requires_portal,
                "auto_start_on_launch": self.engine.auto_start_on_launch,
                "tray_notifications": self.engine.tray_notifications,
                "ui_theme": self.engine.ui_theme,
            },
            "leaks": leaks,
            "notices": notices,
        }

    # -------------------------------------------------------------------------
    # PROXY BAŞLAT / DURDUR / HOTSPOT
    # -------------------------------------------------------------------------
    def set_proxy_requires_portal(self, enabled):
        with self._guests.lock:
            if self.engine.running or self._waiting_for_hotspot:
                return _resp(False, "Önce manuel proxy’yi durdurun.", self.snapshot())
            self.engine.proxy_requires_portal = bool(enabled)
            self.engine.save_settings()
        return _resp(True, "Proxy erişim tercihi kaydedildi.", self.snapshot())

    def start_proxy(self) -> dict:
        with self._guests.lock:
            if self.engine.proxy_requires_portal and not self._guests.ready:
                return _resp(False, "Önce Erişim Portalı’nı başlatın.")
            return self._start_proxy_locked()

    def _start_proxy_locked(self):
        if self.engine.running:
            return _resp(True, "Quantum Proxy zaten çalışıyor.", self.snapshot())
        hs = hotspot_adaptoru()
        with self._lock:
            self._hotspot = hs
        if hs["status"] != "açık" or not hs["ip"]:
            return _resp(False, "Mobil erişim noktası kapalı.", {"need_hotspot": True})

        ok, msg = self.engine.start(hs["ip"], self.engine.http_port, self.engine.socks_port, allowed_subnet=hs["subnet"])
        if not ok:
            return _resp(False, f"Başlatılamadı: {msg}")
        with self._lock:
            self._waiting_for_hotspot = False
            self._uptime_start = time.time()
        return _resp(True, f"Quantum Proxy başlatıldı ({hs['ip']}:{self.engine.http_port}).", self.snapshot())

    def stop_proxy(self) -> dict:
        with self._lock:
            self._waiting_for_hotspot = False
            self._uptime_start = None
        self.engine.stop()
        return _resp(True, "Quantum Proxy durduruldu.", self.snapshot())

    def start_all(self) -> dict:
        """Tek tıkla Hazır Et: Proxy'yi başlatır ve VPN kapalıysa en iyi sunucuya bağlar."""
        if not self.engine.running:
            pr = self.start_proxy()
            if not pr["ok"]:
                return pr
        if self.vpn.state == "Bağlı" or self.smart_vpn.busy:
            return _resp(True, "Proxy ve VPN zaten hazır.", self.snapshot())
        vr = self.vpn_smart_connect(self.engine.vpn_exe_path, self.engine.vpn_username, "")
        if not vr["ok"]:
            return _resp(True, f"Proxy başlatıldı. VPN bağlanamadı: {vr['mesaj']}", self.snapshot())
        return _resp(True, "Proxy başlatıldı ve VPN bağlantısı kuruluyor...", self.snapshot())

    def open_hotspot_settings(self) -> dict:
        try:
            os.startfile("ms-settings:network-mobilehotspot")
            return _resp(True, "Windows Mobil Etkin Nokta ayarları açıldı.")
        except Exception as exc:
            return _resp(False, f"Ayar açılamadı: {exc}")

    def open_hotspot_and_wait(self) -> dict:
        with self._lock:
            self._waiting_for_hotspot = True
        res = self.open_hotspot_settings()
        if not res["ok"]:
            return res
        return _resp(True, "Hotspot açıldığında Quantum Proxy otomatik başlayacak.", self.snapshot())

    def cancel_hotspot_wait(self) -> dict:
        with self._lock:
            self._waiting_for_hotspot = False
        return _resp(True, "Hotspot beklemesi iptal edildi.", self.snapshot())

    # -------------------------------------------------------------------------
    # CİHAZ İŞLEMLERİ
    # -------------------------------------------------------------------------
    def approve_device(self, ip: str) -> dict:
        self.engine.approve_ip(str(ip).strip())
        return _resp(True, "Cihaza erişim izni verildi.", self.snapshot())

    def block_device(self, ip: str) -> dict:
        clean = str(ip).strip()
        try:
            ipaddress.IPv4Address(clean)
        except ValueError:
            return _resp(False, "Geçerli bir IPv4 adresi girin (ör. 192.168.137.50).")
        if self.engine.stats.is_self_ip(clean):
            return _resp(False, "Bu bilgisayarın kendi adresi engellenemez.")
        self.engine.block_ip(clean)
        return _resp(True, f"{clean} engellendi.", self.snapshot())

    def unblock_device(self, ip: str) -> dict:
        clean = str(ip).strip()
        self.engine.unblock_ip(clean)
        return _resp(True, f"{clean} engeli kaldırıldı.", self.snapshot())

    def apply_device_profile(self, ip: str, profile: str) -> dict:
        from core.profiles import apply_profile
        try:
            apply_profile(self.engine, ip, profile)
        except (OSError, ValueError) as exc:
            return _resp(False, str(exc))
        self.engine.enforce_device_controls()
        return _resp(True, "Cihaz profili uygulandı.", self.snapshot())

    def set_device_limit(self, ip: str, mbps) -> dict:
        clean = str(ip).strip()
        try:
            val = 0.0 if (mbps is None or str(mbps).strip() == "") else float(str(mbps).replace(",", "."))
            if val < 0 or val > 10000:
                raise ValueError()
        except ValueError:
            return _resp(False, "0 ile 10000 arasında geçerli bir Mbps değeri girin.")
        self.engine.limiter.set_device_limit(clean, val)
        self.engine.save_settings()
        msg = f"Hız sınırı {val:g} Mbps olarak uygulandı." if val > 0 else "Cihaz hız sınırı kaldırıldı."
        return _resp(True, msg, self.snapshot())

    def rename_device(self, ip: str, new_name: str) -> dict:
        clean_ip = str(ip).strip()
        clean_name = str(new_name or "").strip()
        self.engine.rename_device(clean_ip, clean_name)
        msg = "Cihaz adı kaydedildi." if clean_name else "Özel cihaz adı sıfırlandı."
        return _resp(True, msg, self.snapshot())

    def set_device_adblock_exempt(self, ip: str, exempt: bool) -> dict:
        clean = str(ip).strip()
        mac = self.engine.stats.get_mac(clean)
        self.engine.access.set_device_exempt(clean, bool(exempt), mac)
        msg = "Bu cihaz için reklam engelleyici kapatıldı." if exempt else "Bu cihaz için reklam engelleyici açıldı."
        return _resp(True, msg, self.snapshot())

    def set_device_quota(self, ip: str, daily_gb, monthly_gb) -> dict:
        """Cihaz başına günlük ve aylık veri kotasını (GB; 0 = sınırsız) kaydeder."""
        clean = str(ip).strip()
        try:
            dg = 0.0 if (daily_gb is None or str(daily_gb).strip() == "") else float(str(daily_gb).replace(",", "."))
            mg = 0.0 if (monthly_gb is None or str(monthly_gb).strip() == "") else float(str(monthly_gb).replace(",", "."))
            if dg < 0 or mg < 0 or dg > 10000 or mg > 100000:
                raise ValueError()
        except ValueError:
            return _resp(False, "Geçerli bir GB kota değeri girin (0 = sınırsız).")
        mac = self.engine.stats.get_mac(clean)
        self.engine.controls.set_quota(clean, dg, mg, mac)
        self.engine.save_settings()
        self.engine.enforce_device_controls()
        if dg <= 0 and mg <= 0:
            msg = "Cihaz veri kotası kaldırıldı."
        else:
            parts = []
            if dg > 0:
                parts.append(f"Günlük {dg:g} GB")
            if mg > 0:
                parts.append(f"Aylık {mg:g} GB")
            msg = f"Kota uygulandı: {' • '.join(parts)}."
        return _resp(True, msg, self.snapshot())

    def pause_device(self, ip: str, minutes) -> dict:
        """Cihazı belirtilen dakika boyunca geçici olarak duraklatır (0 = devam et)."""
        clean = str(ip).strip()
        try:
            mins = float(minutes or 0)
            if mins < 0 or mins > 1440:
                raise ValueError()
        except ValueError:
            return _resp(False, "0 ile 1440 dakika arasında geçerli bir süre girin.")
        mac = self.engine.stats.get_mac(clean)
        self.engine.controls.pause_device(clean, mins, mac)
        if mins > 0:
            writers = self.engine.stats.get_device_writers(clean)
            if writers:
                self.engine.close_writers_threadsafe(writers)
            msg = f"Cihaz {int(mins)} dakika boyunca duraklatıldı."
        else:
            msg = "Cihaz duraklatması kaldırıldı."
        return _resp(True, msg, self.snapshot())

    def set_device_schedule(self, ip: str, enabled: bool, start_hhmm: str, end_hhmm: str) -> dict:
        """Cihaz için sessiz saat (otomatik duraklatma) zamanlamasını ayarlar."""
        clean = str(ip).strip()
        mac = self.engine.stats.get_mac(clean)
        ok, msg = self.engine.controls.set_schedule(clean, bool(enabled), str(start_hhmm or ""), str(end_hhmm or ""), mac)
        if not ok:
            return _resp(False, msg)
        self.engine.save_settings()
        self.engine.enforce_device_controls()
        return _resp(True, msg, self.snapshot())

    # -------------------------------------------------------------------------
    # REKLAM ENGELLEYİCİ, ÖZEL ENGELLER VE BEYAZ LİSTE
    # -------------------------------------------------------------------------
    def set_adblock_enabled(self, enabled: bool) -> dict:
        self.engine.access.set_adblock_enabled(bool(enabled))
        self.engine.save_settings()
        return _resp(True, "Bağlı cihazların koruması güncellendi.", self.snapshot())

    def set_adblock_local_pc(self, enabled: bool) -> dict:
        self.engine.adblock_local_pc = bool(enabled)
        self.engine.pc_filter.set_adblock_enabled(bool(enabled))
        self.engine.save_settings()
        ok, msg = self.sync_local_pc_adblock()
        return _resp(ok, msg, self.snapshot())

    def pc_rule(self, action, value, enabled=True):
        pc = self.engine.pc_filter
        if action == "category":
            pc.set_category_enabled(str(value), bool(enabled))
        elif action in ("allow","deny"):
            if enabled:
                ok, result = (pc.add_whitelist_domain if action == "allow" else pc.add_custom_domain)(value)
                if not ok:
                    return _resp(False, result)
                (pc.remove_custom_domain if action == "allow" else pc.remove_whitelist_domain)(result)
            else:
                (pc.remove_whitelist_domain if action == "allow" else pc.remove_custom_domain)(value)
        else:
            return _resp(False, "Geçersiz işlem.")
        return _resp(True, "", self.snapshot())

    def set_adblock_category(self, key: str, enabled: bool) -> dict:
        self.engine.access.set_category_enabled(str(key), bool(enabled))
        label_map = {
            "reklamlar": "Reklamlar",
            "popunder": "Açılır Pencere / Tıklama Yönlendirme",
            "takipciler": "Takipçiler / Analitik",
            "telemetri": "Telemetri",
            "kotu_amacli": "Kötü Amaçlı / Oltalama",
        }
        lbl = label_map.get(str(key), str(key))
        return _resp(True, f"{lbl} kategorisi {'açıldı' if enabled else 'kapatıldı'}.", self.snapshot())

    def import_adblock_file(self) -> dict:
        if not self._window:
            return _resp(False, "Dosya penceresi açılamadı.")
        import webview

        dlg_open = webview.FileDialog.OPEN if hasattr(webview, "FileDialog") else webview.OPEN_DIALOG
        files = self._window.create_file_dialog(
            dlg_open,
            allow_multiple=False,
            file_types=("Metin / Hosts Dosyası (*.txt;*.hosts)", "Tüm Dosyalar (*.*)"),
        )
        if not files:
            return _resp(False, "İçe aktarma iptal edildi.", {"cancelled": True})
        path = Path(files[0])
        try:
            doms = parse_local_domain_file(path)
            added = self.engine.access.import_local_rules(doms)
        except Exception as exc:
            return _resp(False, f"Dosya okunamadı: {exc}")
        if not doms:
            return _resp(False, "Dosyada geçerli alan adı bulunamadı.")
        return _resp(True, f"{added} yeni adres içe aktarıldı (toplam okunan: {len(doms)}).", self.snapshot())

    def clear_imported_adblock(self) -> dict:
        self.engine.access.clear_imported_rules()
        return _resp(True, "İçe aktarılan liste temizlendi.", self.snapshot())

    def clear_adblock_exemptions(self) -> dict:
        cnt = self.engine.access.clear_exempt_devices()
        msg = f"{cnt} cihazın reklam engelleyici muafiyeti kaldırıldı." if cnt else "Muaf cihaz yok."
        return _resp(True, msg, self.snapshot())

    def set_blocklist_provider(self, provider_id: str, enabled: bool) -> dict:
        ok, msg, needs_fetch = self.engine.blocklists.set_provider_enabled(str(provider_id or ""), bool(enabled))
        if not ok:
            return _resp(False, msg)
        if needs_fetch:
            self.engine.blocklists.update_now_async(
                str(provider_id),
                on_done=lambda uok, umsg: self._push_notice(umsg, "success" if uok else "error"),
            )
            msg = f"{msg} Liste arka planda indiriliyor..."
        return _resp(True, msg, self.snapshot())

    def set_blocklist_auto_update(self, enabled: bool) -> dict:
        ok, msg = self.engine.blocklists.set_auto_update(bool(enabled))
        if ok and enabled:
            self.engine.blocklists.update_due_async(
                on_done=lambda uok, umsg: self._push_notice(umsg, "success" if uok else "warning")
            )
        return _resp(ok, msg, self.snapshot())

    def update_blocklists_now(self, provider_id: str = "") -> dict:
        ok, msg = self.engine.blocklists.update_now_async(
            str(provider_id or ""),
            on_done=lambda uok, umsg: self._push_notice(umsg, "success" if uok else "error"),
        )
        return _resp(ok, msg, self.snapshot())

    def add_custom_domain(self, domain: str, include_subdomains: bool = True) -> dict:
        ok, res = self.engine.access.add_custom_domain(str(domain or ""), bool(include_subdomains))
        if not ok:
            return _resp(False, res)
        return _resp(True, f"'{res}' özel engellere eklendi.", self.snapshot())

    def remove_custom_domain(self, domain: str) -> dict:
        clean = str(domain or "").strip().lower()
        self.engine.access.remove_custom_domain(clean)
        return _resp(True, f"'{clean}' özel engellerden kaldırıldı.", self.snapshot())

    def add_whitelist_domain(self, domain: str) -> dict:
        ok, res = self.engine.access.add_whitelist_domain(str(domain or ""))
        if not ok:
            return _resp(False, res)
        return _resp(True, f"'{res}' izin listesine eklendi.", self.snapshot())

    def remove_whitelist_domain(self, domain: str) -> dict:
        clean = str(domain or "").strip().lower()
        self.engine.access.remove_whitelist_domain(clean)
        return _resp(True, f"'{clean}' izin listesinden kaldırıldı.", self.snapshot())

    # -------------------------------------------------------------------------
    # GEÇMİŞ VE CSV DIŞA AKTARMA
    # -------------------------------------------------------------------------
    def clear_usage(self) -> dict:
        self.engine.stats.clear_usage()
        return _resp(True, "Kullanım geçmişi temizlendi.", self.snapshot())

    def export_usage_csv(self) -> dict:
        summary = self.engine.stats.get_usage_summary(30)
        if not summary["devices"]:
            return _resp(False, "Dışa aktarılacak kullanım verisi yok.")
        if not self._window:
            return _resp(False, "Kaydetme penceresi açılamadı.")
        import webview

        dlg_save = webview.FileDialog.SAVE if hasattr(webview, "FileDialog") else webview.SAVE_DIALOG
        target = self._window.create_file_dialog(
            dlg_save,
            save_filename=f"quantum_proxy_kullanim_{datetime.date.today().isoformat()}.csv",
            file_types=("CSV Dosyası (*.csv)",),
        )
        if not target:
            return _resp(False, "Dışa aktarma iptal edildi.", {"cancelled": True})
        path = Path(target[0] if isinstance(target, (list, tuple)) else target)
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as fp:
                writer = csv.writer(fp)
                writer.writerow(["Cihaz", "Bugün", "Bu hafta", "Bu ay", "Toplam"])
                for r in summary["devices"]:
                    writer.writerow([r["name"], format_bytes(r["today"]), format_bytes(r["week"]), format_bytes(r["month"]), format_bytes(r["total"])])
                t = summary["totals"]
                writer.writerow(["Tüm cihazlar", format_bytes(t["today"]), format_bytes(t["week"]), format_bytes(t["month"]), format_bytes(t["total"])])
            return _resp(True, "Kullanım tablosu CSV olarak kaydedildi.")
        except Exception as exc:
            return _resp(False, f"CSV kaydedilemedi: {exc}")

    # -------------------------------------------------------------------------
    # AYARLAR, SIZINTI, TANILAMA VE WINDOWS ENTEGRASYONU
    # -------------------------------------------------------------------------
    def save_ports(self, http_port, socks_port) -> dict:
        if self.engine.running:
            return _resp(False, "Port değiştirmek için önce proxy'yi durdurun.")
        try:
            hp = int(str(http_port).strip())
            if not (1 <= hp <= 65535):
                raise ValueError()
        except ValueError:
            return _resp(False, "HTTP portu 1 - 65535 arasında olmalıdır.", {"field": "http_port"})
        try:
            sp = int(str(socks_port).strip())
            if not (1 <= sp <= 65535):
                raise ValueError()
        except ValueError:
            return _resp(False, "SOCKS5 portu 1 - 65535 arasında olmalıdır.", {"field": "socks_port"})
        if hp == sp:
            return _resp(False, "HTTP ve SOCKS5 portları aynı olamaz.", {"field": "socks_port"})
        self.engine.http_port, self.engine.socks_port = hp, sp
        self.engine.save_settings()
        return _resp(True, f"Port ayarları kaydedildi (HTTP: {hp}, SOCKS5: {sp}).", self.snapshot())

    def set_allow_new_devices(self, enabled: bool) -> dict:
        self.engine.access.allow_new_devices = bool(enabled)
        self.engine.save_settings()
        msg = "Yeni cihazlar otomatik onaylanacak." if enabled else "Yeni cihazlar için manuel onay istenecek."
        return _resp(True, msg, self.snapshot())

    def set_ipv4_only(self, enabled: bool) -> dict:
        self.engine.ipv4_only = bool(enabled)
        self.engine.save_settings()
        msg = "Sadece IPv4 çıkışı etkinleştirildi." if enabled else "IPv4 + IPv6 çıkışı etkinleştirildi."
        return _resp(True, msg, self.snapshot())

    def set_global_speed_limit(self, mbps) -> dict:
        try:
            val = 0.0 if (mbps is None or str(mbps).strip() == "") else float(str(mbps).replace(",", "."))
            if val < 0 or val > 10000:
                raise ValueError()
        except ValueError:
            return _resp(False, "0 - 10000 arası geçerli bir Mbps değeri girin.")
        self.engine.limiter.set_global_limit(val)
        self.engine.save_settings()
        msg = f"Genel hız sınırı {val:g} Mbps olarak uygulandı." if val > 0 else "Genel hız sınırı kaldırıldı."
        return _resp(True, msg, self.snapshot())

    def save_auth(self, enabled: bool, user: str, password: str) -> dict:
        u, p = str(user or "").strip(), str(password or "").strip()
        if not p and u == self.engine.auth_user:
            p = self.engine.auth_pass
        if enabled and (not u or not p):
            return _resp(False, "Doğrulama etkinken kullanıcı adı ve şifre boş bırakılamaz.")
        old = self.engine.auth_enabled, self.engine.auth_user, self.engine.auth_pass
        self.engine.auth_enabled, self.engine.auth_user, self.engine.auth_pass = bool(enabled), u, p
        try:
            self.engine.save_settings()
        except OSError:
            self.engine.auth_enabled, self.engine.auth_user, self.engine.auth_pass = old
            return _resp(False, "Parola güvenli olarak kaydedilemedi.")
        msg = "Kimlik doğrulama etkinleştirildi." if enabled else "Kimlik doğrulama ayarları kaydedildi."
        return _resp(True, msg, self.snapshot())

    def recheck_leaks(self) -> dict:
        data = self._run_leak_check_sync()
        return _resp(data["checked"], "Yerel kontrol güncellendi." if data["checked"] else "Yerel kontrol tamamlanamadı.", {"leaks": data, "snapshot": self.snapshot()})

    def fix_ttl_65(self) -> dict:
        """Tek tıkla IPv4 TTL ve IPv6 Hop Limit değerlerini 65 yapar ve sonucu yeniden kontrol eder."""
        ok, msg = fix_ttl_65_system(Path(self.engine.storage.base_dir))
        data = self._run_leak_check_sync()
        return _resp(ok, msg, {"leaks": data, "snapshot": self.snapshot()})

    def reset_ttl_default(self) -> dict:
        """IPv4 TTL ve IPv6 Hop Limit değerlerini Windows orijinal varsayılanına (128) döndürür."""
        ok, msg = reset_ttl_default_system(Path(self.engine.storage.base_dir))
        data = self._run_leak_check_sync()
        return _resp(ok, msg, {"leaks": data, "snapshot": self.snapshot()})

    def set_dns_cache(self, enabled: bool, ttl=None) -> dict:
        """Yerel DNS önbelleğini açar/kapatır veya TTL süresini (sn) günceller."""
        ttl_val = None
        if ttl is not None and str(ttl).strip() != "":
            try:
                ttl_val = int(float(str(ttl).replace(",", ".")))
                if not (5 <= ttl_val <= 600):
                    raise ValueError()
            except ValueError:
                return _resp(False, "DNS önbellek süresi 5 ile 600 saniye arasında olmalıdır.")
        self.engine.dns_cache.configure(enabled=bool(enabled), ttl=ttl_val)
        self.engine.save_settings()
        msg = f"Yerel DNS önbelleği açıldı ({int(self.engine.dns_cache.ttl)} sn)." if self.engine.dns_cache.enabled else "Yerel DNS önbelleği kapatıldı."
        return _resp(True, msg, self.snapshot())

    def clear_dns_cache(self) -> dict:
        self.engine.dns_cache.clear()
        return _resp(True, "Yerel DNS önbelleği temizlendi.", self.snapshot())

    def set_auto_start_on_launch(self, enabled: bool) -> dict:
        self.engine.auto_start_on_launch = bool(enabled)
        self.engine.save_settings()
        msg = "Otomatik başlatma etkinleştirildi." if enabled else "Açılışta otomatik başlatma kapatıldı."
        return _resp(True, msg, self.snapshot())

    def set_tray_notifications(self, enabled: bool) -> dict:
        self.engine.tray_notifications = bool(enabled)
        self.engine.save_settings()
        msg = "Windows masaüstü bildirimleri açıldı." if enabled else "Masaüstü bildirimleri kapatıldı."
        return _resp(True, msg, self.snapshot())

    def set_ui_theme(self, theme: str) -> dict:
        """Arayüz temasını 'dark' veya 'light' olarak kaydeder."""
        val = "light" if str(theme or "").strip().lower() == "light" else "dark"
        self.engine.ui_theme = val
        self.engine.save_settings()
        msg = "Açık tema etkinleştirildi." if val == "light" else "Koyu tema etkinleştirildi."
        return _resp(True, msg, self.snapshot())

    # -------------------------------------------------------------------------
    # İNTERNET HIZ TESTİ (Yalnızca kullanıcı başlatınca çalışır)
    # -------------------------------------------------------------------------
    def set_speedtest_light(self, enabled):
        self.engine.speedtest_light = bool(enabled)
        self.engine.save_settings()
        return _resp(True, "Bir sonraki ölçüm için kaydedildi.", self.snapshot())

    def speedtest_start(self) -> dict:
        """İnternet hız testini (Ping, Jitter, İndirme, Yükleme) arka planda başlatır."""
        via_vpn = self.vpn.state == "Bağlı"
        route_label = "Doğrudan bağlantı"
        if via_vpn:
            srv = getattr(self.vpn, "active_server", None)
            country = str(srv.get("country", "")).strip() if isinstance(srv, dict) else ""
            route_label = f"VPN ({country})" if country else "VPN üzerinden"
        ok, msg = self.speedtest.start(via_vpn=via_vpn, route_label=route_label, light=self.engine.speedtest_light)
        return _resp(ok, msg, self.speedtest.get_snapshot())

    def speedtest_cancel(self) -> dict:
        """Çalışan hız testini durdurur."""
        self.speedtest.cancel()
        return _resp(True, "Hız testi iptal ediliyor...", self.speedtest.get_snapshot())

    def speedtest_status(self) -> dict:
        """Hız testinin anlık durumunu ve canlı örneklerini döner."""
        return _resp(True, "", self.speedtest.get_snapshot(light=True))

    def speedtest_clear_history(self) -> dict:
        """Kayıtlı hız testi geçmişini temizler."""
        self.speedtest.clear_history()
        return _resp(True, "Hız testi geçmişi temizlendi.", self.speedtest.get_snapshot())

    def export_backup(self, dest_path: str = "") -> dict:
        """Tüm ayarları, cihaz adlarını, engelleri ve kullanımı tek ZIP yedeğine aktarır."""
        out_path: Path | None = Path(dest_path) if dest_path else None
        if out_path is None:
            if not self._window:
                return _resp(False, "Kaydetme penceresi hazır değil.")
            import webview

            stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
            dlg_save = webview.FileDialog.SAVE if hasattr(webview, "FileDialog") else webview.SAVE_DIALOG
            sel = self._window.create_file_dialog(
                dlg_save,
                save_filename=f"quantum_proxy_yedek_{stamp}.zip",
                file_types=("Quantum Proxy Yedeği (*.zip)", "Tüm dosyalar (*.*)"),
            )
            if not sel:
                return _resp(True, "Yedekleme iptal edildi.", {"cancelled": True})
            out_path = Path(sel[0] if isinstance(sel, (list, tuple)) else sel)

        self.engine.save_settings()
        self.engine.stats.save_usage()
        self.engine.domains.save_stats()
        ok, msg, count = export_backup_zip(Path(self.engine.storage.base_dir), out_path)
        return _resp(ok, msg, {"path": str(out_path), "count": count})

    def import_backup(self, src_path: str = "") -> dict:
        """ZIP yedek paketini doğrular, geri yükler ve ayarları canlı yeniler."""
        in_path: Path | None = Path(src_path) if src_path else None
        if in_path is None:
            if not self._window:
                return _resp(False, "Dosya penceresi hazır değil.")
            import webview

            dlg_open = webview.FileDialog.OPEN if hasattr(webview, "FileDialog") else webview.OPEN_DIALOG
            sel = self._window.create_file_dialog(
                dlg_open,
                allow_multiple=False,
                file_types=("Quantum Proxy Yedeği (*.zip)", "Tüm dosyalar (*.*)"),
            )
            if not sel:
                return _resp(True, "Geri yükleme iptal edildi.", {"cancelled": True})
            in_path = Path(sel[0] if isinstance(sel, (list, tuple)) else sel)

        def confirm(names):
            return self._window.create_confirmation_dialog(
                "Yedek önizlemesi", "Yerel proxy kimliği korunacak. Değişecek dosyalar:\n" + "\n".join(names))
        ok, msg, files = import_backup_zip(Path(self.engine.storage.base_dir), in_path,
                                           confirm if self._window else None)
        if not ok:
            return _resp(False, msg)
        self.engine.reload_from_storage()
        self._sync_vpn_killswitch()
        self.sync_local_pc_adblock()
        return _resp(True, msg, {"files": files, "snapshot": self.snapshot()})

    def add_firewall_rules(self) -> dict:
        ok = add_windows_firewall_rules(self.engine.http_port, self.engine.socks_port)
        if ok:
            return _resp(True, f"Güvenlik duvarı izni istendi (TCP {self.engine.http_port} & {self.engine.socks_port}).")
        return _resp(False, "Güvenlik duvarı izni eklenemedi veya iptal edildi.")

    def set_startup(self, enabled: bool) -> dict:
        ok = set_startup_enabled(bool(enabled), self.entry_script)
        if not ok:
            return _resp(False, "Windows başlangıç kaydı güncellenemedi.")
        msg = "Windows açılışında otomatik başlatma açıldı." if enabled else "Otomatik başlatma kapatıldı."
        return _resp(True, msg, self.snapshot())

    def minimize_to_tray(self) -> dict:
        if self._on_tray_cb:
            ok = self._on_tray_cb()
            if ok is False:
                return _resp(False, "Sistem tepsisi simgesi oluşturulamadı, pencere açık bırakıldı.")
            return _resp(True, "Sistem tepsisine küçültüldü (sağ alttaki simgeden geri açabilirsiniz).")
        return _resp(False, "Sistem tepsisi hazır değil.")

    def suggest_static_ip(self, reset: bool = False) -> dict:
        with self._lock:
            hs = dict(self._hotspot)
            if reset:
                self._next_static_octet = 50
            start = self._next_static_octet
        busy = {d["ip"] for d in self.engine.stats.get_device_snapshots()}
        if hs.get("ip"):
            busy.add(hs["ip"])
        ip, nxt = suggest_static_client_ip(hs.get("subnet") or "192.168.137.0/24", busy, start_host=start)
        with self._lock:
            self._next_static_octet = nxt
        return _resp(True, "", {"ip": ip, "gateway": hs.get("ip") or "192.168.137.1", "prefix": 24, "mask": "255.255.255.0"})

    def run_diagnostics(self) -> dict:
        hs = hotspot_adaptoru()
        with self._lock:
            self._hotspot = hs
        res = run_diagnostics(self.engine, hs)
        steps = [{"ok": bool(ok), "text": str(msg)} for ok, msg in res["steps"]]
        return _resp(True, "Bağlantı tanılaması tamamlandı.", {"steps": steps, "next_step": res["next_step"]})

    # -------------------------------------------------------------------------
    # OPENVPN AKILLI BAĞLAN, YÖNETİCİ İZNİ, KİLL SWITCH VE PUAN TABLOSU
    # -------------------------------------------------------------------------
    def _exit_for_relaunch(self):
        self.shutdown()
        if self._window:
            try:
                self._window.destroy()
            except Exception:
                pass

    def _ensure_vpn_privilege(self) -> tuple[bool, dict | None]:
        """Yönetici veya kalıcı VPN yardımcısı hazırsa UAC sormadan geçer; değilse pencereyi kapatmadan 1 kez kurar."""
        if is_admin():
            return True, None
        base_dir = Path(self.engine.storage.base_dir)
        ready, _ = ensure_helper_running(base_dir)
        if ready:
            return True, None
        ok, msg = install_permanent_helper(base_dir)
        if not ok:
            self.vpn._set_error(msg)
            return False, _resp(False, msg, self.snapshot())
        self._push_notice("Kalıcı VPN yetkisi kuruldu — artık yeniden başlatsanız bile izin istenmeyecek.", "success")
        return True, None

    def vpn_install_permanent(self) -> dict:
        """Kalıcı VPN yetkisini (Windows Görev Zamanlayıcı + yerel yardımcı) tek seferlik UAC ile kurar."""
        ok, msg = install_permanent_helper(Path(self.engine.storage.base_dir))
        if not ok:
            self.vpn._set_error(msg)
        return _resp(ok, msg, self.snapshot())

    def vpn_uninstall_permanent(self) -> dict:
        """Kalıcı VPN yetkisini ve arka plan görevini temiz şekilde kaldırır."""
        ok, msg = uninstall_permanent_helper(Path(self.engine.storage.base_dir))
        return _resp(ok, msg, self.snapshot())

    def vpn_save_settings(self, exe_path: str, username: str, password: str) -> dict:
        """OpenVPN yol/kullanıcı ayarlarını kaydeder; şifre varsa icacls ile kilitli vpn\\auth.txt'ye yazar."""
        self.engine.vpn_exe_path = (exe_path or "").strip() or r"C:\Program Files\OpenVPN\bin\openvpn.exe"
        self.engine.vpn_username = (username or "").strip()
        self.engine.save_settings()

        if self.engine.vpn_username and password:
            ok, err = write_auth_file(self.vpn.auth_path, self.engine.vpn_username, str(password))
            if not ok:
                return _resp(False, err, self.snapshot())
            return _resp(True, "OpenVPN ayarları ve kimlik bilgileri (vpn\\auth.txt) kaydedildi.", self.snapshot())
        return _resp(True, "OpenVPN ayarları kaydedildi.", self.snapshot())

    def vpn_get_saved_password(self) -> dict:
        """Kayıtlı vpn\\auth.txt şifresini yalnızca ayar/kurulum penceresi açıldığında okur (snapshot/log'a yazılmaz)."""
        saved_u, saved_p = read_saved_auth(self.vpn.auth_path)
        return _resp(True, "", {"username": saved_u, "password": saved_p, "has_saved_auth": bool(saved_u and saved_p)})

    def vpn_pick_exe(self) -> dict:
        if not self._window:
            return _resp(False, "Dosya seçici pencereye bağlı değil.")
        import webview

        sel = self._window.create_file_dialog(
            webview.OPEN_DIALOG, allow_multiple=False, file_types=("OpenVPN (*.exe)", "Tüm dosyalar (*.*)")
        )
        if not sel:
            return _resp(True, "İptal edildi.", {"cancelled": True})
        self.engine.vpn_exe_path = str(sel[0])
        self.engine.save_settings()
        return _resp(True, "openvpn.exe yolu güncellendi.", self.snapshot())

    def vpn_open_folder(self) -> dict:
        try:
            folder = Path(self.engine.storage.base_dir) / "OpenVPN"
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(str(folder))
            return _resp(True, "OpenVPN\\ klasörü açıldı.")
        except Exception as exc:
            return _resp(False, f"Klasör açılamadı: {exc}")

    def vpn_open_download_page(self) -> dict:
        """Kullanıcının açık isteğiyle resmi OpenVPN Community Windows indirme sayfasını tarayıcıda açar."""
        try:
            os.startfile("https://openvpn.net/community-downloads/")
            return _resp(True, "OpenVPN resmi indirme sayfası tarayıcıda açıldı.")
        except Exception as exc:
            return _resp(False, f"Tarayıcı açılamadı: {exc}")

    def vpn_rescan(self) -> dict:
        valid, invalid = self.smart_vpn.refresh_scoreboard()
        msg = f"{len(valid)} geçerli .ovpn bulundu" + (f", {len(invalid)} bozuk dosya atlandı." if invalid else ".")
        return _resp(True, msg, self.snapshot())

    def vpn_set_killswitch(self, enabled: bool) -> dict:
        self.engine.vpn_killswitch = bool(enabled)
        self.engine.save_settings()
        self._sync_vpn_killswitch()
        msg = "VPN koparsa proxy trafiği durdurulacak." if enabled else "VPN Kill Switch kapatıldı."
        return _resp(True, msg, self.snapshot())

    def vpn_set_speed_test(self, enabled: bool) -> dict:
        self.engine.vpn_speed_test = bool(enabled)
        self.engine.save_settings()
        msg = "Akıllı Bağlan hız testi açıldı." if enabled else "Hız testi kapatıldı (yalnızca gecikme ve geçmiş kullanılır)."
        return _resp(True, msg, self.snapshot())

    def vpn_set_auto_switch(self, enabled: bool) -> dict:
        self.engine.vpn_auto_switch = bool(enabled)
        self.engine.save_settings()
        msg = "Düşük hızda otomatik sunucu değiştirme açıldı." if enabled else "Otomatik sunucu değiştirme kapatıldı."
        return _resp(True, msg, self.snapshot())

    def vpn_set_auto_reconnect(self, enabled: bool) -> dict:
        self.engine.vpn_auto_reconnect = bool(enabled)
        self.engine.save_settings()
        msg = "VPN koptuğunda otomatik yeniden bağlanma açıldı." if enabled else "VPN otomatik yeniden bağlanma kapatıldı."
        return _resp(True, msg, self.snapshot())

    def vpn_set_lock(self, locked: bool, server_id: str = "") -> dict:
        target = (server_id or self.vpn.get_snapshot(self.engine.vpn_exe_path)["active_server_id"]).strip()
        self.engine.vpn_locked_server = target if (locked and target) else ""
        self.engine.save_settings()
        msg = f"Sunucu kilitlendi ({self.engine.vpn_locked_server})." if self.engine.vpn_locked_server else "Sunucu kilidi kaldırıldı."
        return _resp(True, msg, self.snapshot())

    def vpn_dismiss_low_speed(self) -> dict:
        with self._lock:
            self._low_speed_prompt = False
        return _resp(True, "", self.snapshot())

    def _prepare_vpn_credentials(self, exe_path: str, username: str, password: str) -> tuple[bool, str, str, str, str]:
        exe = (exe_path or "").strip() or self.engine.vpn_exe_path
        usr = (username or "").strip() or self.engine.vpn_username
        pwd = str(password or "")
        self.engine.vpn_exe_path = exe
        self.engine.vpn_username = usr
        self.engine.save_settings()

        if not Path(exe).is_file() or Path(exe).suffix.lower() != ".exe":
            msg = "OpenVPN (openvpn.exe) bulunamadı. Lütfen geçerli dosya yolunu seçin."
            self.vpn._set_error(msg)
            return False, msg, exe, usr, pwd

        if not pwd and usr:
            su, sp = read_saved_auth(self.vpn.auth_path)
            if su == usr and sp:
                pwd = sp
        if not usr or not pwd:
            msg = "OpenVPN kullanıcı adı ve şifresini girin."
            self.vpn._set_error(msg)
            return False, msg, exe, usr, pwd

        ok_a, err_a = write_auth_file(self.vpn.auth_path, usr, pwd)
        if not ok_a:
            self.vpn._set_error(err_a)
            return False, err_a, exe, usr, pwd
        return True, "", exe, usr, pwd

    def vpn_smart_connect(self, exe_path: str = "", username: str = "", password: str = "", require_admin: bool = True) -> dict:
        if self.app_routes.control:
            return _resp(False, "Önce İnternet Yönetimi ekranından uygulama yönlendirmesini durdurun.")
        """İlk kurulum taraması ve 4 aşamalı Akıllı Bağlan akışını başlatır."""
        with self._lock:
            self._low_speed_prompt = False
        ok, err, exe, usr, pwd = self._prepare_vpn_credentials(exe_path, username, password)
        if not ok:
            return _resp(False, err, self.snapshot())

        valid, _ = self.smart_vpn.refresh_scoreboard()
        if not valid:
            msg = "OpenVPN\\ klasöründe geçerli .ovpn dosyası yok. Ülke klasörlerine .ovpn dosyalarınızı ekleyin."
            self.vpn._set_error(msg)
            return _resp(False, msg, self.snapshot())

        if require_admin:
            elevated, resp = self._ensure_vpn_privilege()
            if not elevated:
                return resp

        ok_s, msg_s = self.smart_vpn.start(
            exe_path=exe,
            username=usr,
            password=pwd,
            speed_test_enabled=self.engine.vpn_speed_test,
            locked_server_id=self.engine.vpn_locked_server,
        )
        if ok_s:
            self._vpn_user_connected = True
        return _resp(ok_s, msg_s, self.snapshot())

    def vpn_connect_server(self, server_id: str, exe_path: str = "", username: str = "", password: str = "", require_admin: bool = True) -> dict:
        if self.app_routes.control:
            return _resp(False, "Önce İnternet Yönetimi ekranından uygulama yönlendirmesini durdurun.")
        """Puan tablosundan seçilen belirli bir sunucuya bağlanır."""
        ok, err, exe, usr, pwd = self._prepare_vpn_credentials(exe_path, username, password)
        if not ok:
            return _resp(False, err, self.snapshot())

        valid, _ = self.smart_vpn.refresh_scoreboard()
        srv = next((s for s in valid if s["id"] == server_id), None)
        if not srv:
            return _resp(False, "Seçilen sunucu dosyası bulunamadı.", self.snapshot())

        if require_admin:
            elevated, resp = self._ensure_vpn_privilege()
            if not elevated:
                return resp

        ok_c, msg_c = self.vpn.connect_server(exe, srv, usr, pwd, reason="Kullanıcı seçimi")
        if ok_c:
            self._vpn_user_connected = True
            self._vpn_reconnect_tries = 0
        self._sync_vpn_killswitch()
        return _resp(ok_c, msg_c, self.snapshot())

    def vpn_connect_country(self, country: str, exe_path: str = "", username: str = "", password: str = "", require_admin: bool = True) -> dict:
        """Haritadan seçilen ülkenin en yüksek puanlı sunucusuna doğrudan bağlanır."""
        servers = self.smart_vpn.get_snapshot()["servers"]
        target = next((s for s in servers if s["country"] == country), None)
        if not target:
            return _resp(False, f"{country} klasöründe geçerli .ovpn sunucusu bulunamadı.")
        return self.vpn_connect_server(target["id"], exe_path, username, password, require_admin=require_admin)

    def vpn_cancel_smart(self) -> dict:
        self._vpn_user_connected = False
        self.smart_vpn.cancel()
        self._sync_vpn_killswitch()
        return _resp(True, "Akıllı Bağlan iptal edildi ve VPN temiz kesildi.", self.snapshot())

    def vpn_disconnect(self) -> dict:
        self._vpn_user_connected = False
        self.smart_vpn.cancel()
        ok, msg = self.vpn.disconnect(wait=False, end_reason="kullanıcı kesti", force_cleanup=True)
        self._sync_vpn_killswitch()
        return _resp(ok, msg, self.snapshot())

    def vpn_kill_all(self) -> dict:
        """Acil temizleme: tüm açık openvpn.exe süreçlerini sonlandırır ve ağı yeniler."""
        self._vpn_user_connected = False
        self.smart_vpn.cancel()
        self.vpn.disconnect(wait=True, end_reason="kullanıcı kesti", force_cleanup=False)
        ok, msg = kill_all_openvpn(allow_uac=True, base_dir=Path(self.engine.storage.base_dir))
        self.vpn.refresh_adapter_status()
        self._sync_vpn_killswitch()
        return _resp(ok, msg, self.snapshot())

    # -------------------------------------------------------------------------
    # ALAN ADLARINI CANLI İZLEME, ENGELLEME (blocked_domains.json), GRUPLAR VE CSV
    # -------------------------------------------------------------------------
    def dom_block(self, target: str, scope: str = "all") -> dict:
        """Alan adını (alt alan adları dahil) veya çıplak IP'yi tüm cihazlar ya da tek cihaz için engeller."""
        ok, msg, writers = self.engine.domains.block_target(target, scope or "all")
        if ok and writers:
            self.engine.close_writers_threadsafe(writers)
        return _resp(ok, msg, self.snapshot())

    def dom_unblock(self, pattern: str, scope: str = "all") -> dict:
        ok, msg = self.engine.domains.unblock_target(pattern, scope or "all")
        return _resp(ok, msg, self.snapshot())

    def dom_group_create(self, name: str) -> dict:
        ok, msg = self.engine.domains.create_group(name)
        return _resp(ok, msg, self.snapshot())

    def dom_group_delete(self, name: str) -> dict:
        ok, msg = self.engine.domains.delete_group(name)
        return _resp(ok, msg, self.snapshot())

    def dom_group_toggle(self, name: str, enabled: bool) -> dict:
        ok, msg, writers = self.engine.domains.toggle_group(name, bool(enabled))
        if ok and writers:
            self.engine.close_writers_threadsafe(writers)
        return _resp(ok, msg, self.snapshot())

    def dom_group_add_domain(self, group_name: str, target: str) -> dict:
        ok, msg, writers = self.engine.domains.add_domain_to_group(group_name, target)
        if ok and writers:
            self.engine.close_writers_threadsafe(writers)
        return _resp(ok, msg, self.snapshot())

    def dom_group_remove_domain(self, group_name: str, pattern: str) -> dict:
        ok, msg = self.engine.domains.remove_domain_from_group(group_name, pattern)
        return _resp(ok, msg, self.snapshot())

    def dom_export_csv(self) -> dict:
        """Yerel alan adı kayıtlarını CSV dosyasına dışa aktarır."""
        rows = self.engine.domains.export_csv_rows(device_name_fn=self.engine.stats.get_display_name)
        if not rows:
            return _resp(False, "Dışa aktarılacak alan adı kaydı yok.")
        if not self._window:
            return _resp(False, "Kaydetme penceresi hazır değil.")
        import webview

        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
        target = self._window.create_file_dialog(
            webview.SAVE_DIALOG,
            save_filename=f"quantum_proxy_alan_adlari_{stamp}.csv",
            file_types=("CSV Dosyası (*.csv)", "Tüm dosyalar (*.*)"),
        )
        if not target:
            return _resp(True, "İptal edildi.", {"cancelled": True})
        out_path = Path(target[0] if isinstance(target, (list, tuple)) else target)
        try:
            with out_path.open("w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f, delimiter=";")
                writer.writerow([
                    "Ana Alan Adı", "Alt Alan Adı / IP", "Ters DNS", "Cihaz IP", "Cihaz Adı",
                    "Bağlantı", "İndirilen MB", "Yüklenen MB", "Engellenen Deneme", "İlk Görülme", "Son Görülme",
                ])
                writer.writerows(rows)
            return _resp(True, f"Alan adı kayıtları CSV'ye aktarıldı ({len(rows)} satır).")
        except Exception as exc:
            return _resp(False, f"CSV yazılamadı: {exc}")

    # -------------------------------------------------------------------------
    # PENCERE KONTROLLERİ (ÖZEL BAŞLIK ÇUBUĞU KULLANILIRSA)
    # -------------------------------------------------------------------------
    def win_minimize(self) -> dict:
        if self._window:
            try:
                self._window.minimize()
            except Exception:
                pass
        return _resp(True)

    def win_toggle_maximize(self) -> dict:
        if self._window:
            try:
                self._window.toggle_fullscreen() if False else None
                # pywebview WinForms penceresi maximize/restore
                if getattr(self, "_is_max", False):
                    self._window.restore()
                    self._is_max = False
                else:
                    self._window.maximize()
                    self._is_max = True
            except Exception:
                pass
        return _resp(True, "", {"maximized": getattr(self, "_is_max", False)})

    def win_close(self) -> dict:
        if self._on_close_cb:
            self._on_close_cb()
        elif self._window:
            try:
                self._window.destroy()
            except Exception:
                pass
        return _resp(True)
