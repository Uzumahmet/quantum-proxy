# -*- coding: utf-8 -*-
"""ProxyEngine: yalnızca hotspot IP'sine otomatik bağlanan, IP değişiminde sessizce yeniden bağlanan motor."""

import asyncio
import ipaddress
import socket
import sys
import threading
from pathlib import Path

from core.access import AccessController
from core.adblock_providers import BlocklistProviderManager
from core.dns_cache import DNSCache
from core.domain_tracker import DomainTracker
from core.routing import Router
from core.http_proxy import handle_http_client
from core.limiter import LimiterManager
from core.quota import DeviceControlManager
from core.socks5_proxy import handle_socks5_client
from core.stats import StatsManager
from core.storage import Storage

BUFFER_SIZE = 65536
READER_LIMIT = 131072  # 128 KB: büyük çerez/başlık kullanan video siteleri için LimitOverrunError önler
CONNECT_TIMEOUT = 15.0
IDLE_TIMEOUT = 300.0
HALF_CLOSE_TIMEOUT = 15.0
HAPPY_EYEBALLS_DELAY = 0.25  # IPv6 yavaş/bozuksa 250 ms sonra anında IPv4 ile yarışır


def _infer_subnet(ip_str: str) -> str:
    """Verilen IPv4 için varsayılan /24 alt ağını hesaplar."""
    try:
        return str(ipaddress.IPv4Interface(f"{ip_str}/24").network)
    except ValueError:
        return ""


class ProxyEngine:
    """Yüksek hızlı yerel HTTP/HTTPS ve SOCKS5 proxy motoru (yalnızca hotspot alt ağı)."""

    def __init__(self, data_dir: Path | None = None):
        base_dir = data_dir or Path(__file__).resolve().parent.parent
        self.storage = Storage(base_dir)
        cfg = self.storage.load_settings()

        self.running = False
        self.buffer_size = BUFFER_SIZE
        self.app_profiles = cfg.get("app_routes", {})
        self.router = Router(cfg.get("routing", {}))
        self.connect_timeout = CONNECT_TIMEOUT
        self.idle_timeout = IDLE_TIMEOUT

        self.bind_ip: str = ""
        self.allowed_subnet: str = ""
        self.http_port: int = int(cfg["http_port"])
        self.socks_port: int = int(cfg["socks_port"])
        self.ipv4_only: bool = bool(cfg["ipv4_only"])
        self.auth_enabled: bool = bool(cfg["auth_enabled"])
        self.auth_user: str = str(cfg["auth_user"])
        self.auth_pass: str = str(cfg["auth_pass"])
        candidates = [base_dir / "openvpn_bin" / "openvpn.exe"]
        if getattr(sys, "frozen", False):
            candidates.append(Path(sys.executable).resolve().parent / "openvpn_bin" / "openvpn.exe")
        local_ovpn = next((p.resolve() for p in candidates if p.is_file()), (base_dir / "openvpn_bin" / "openvpn.exe").resolve())
        default_ovpn = str(local_ovpn) if local_ovpn.is_file() else r"C:\Program Files\OpenVPN\bin\openvpn.exe"
        saved_ovpn = str(cfg.get("vpn_exe_path", "")).strip()
        if not saved_ovpn or (not Path(saved_ovpn).is_file() and Path(default_ovpn).is_file()) or (
            local_ovpn.is_file()
            and (
                not Path(saved_ovpn).is_file()
                or saved_ovpn in (r"C:\Program Files\OpenVPN\bin\openvpn.exe", r"openvpn_bin\openvpn.exe")
            )
        ):
            saved_ovpn = default_ovpn
        self.vpn_exe_path: str = saved_ovpn
        self.vpn_config_file: str = str(cfg.get("vpn_config_file", ""))
        self.vpn_username: str = str(cfg.get("vpn_username", ""))
        self.vpn_killswitch: bool = bool(cfg.get("vpn_killswitch", True))
        self.vpn_speed_test: bool = bool(cfg.get("vpn_speed_test", False))
        self.vpn_auto_switch: bool = bool(cfg.get("vpn_auto_switch", False))
        self.vpn_auto_reconnect: bool = bool(cfg.get("vpn_auto_reconnect", True))
        self.vpn_locked_server: str = str(cfg.get("vpn_locked_server", ""))
        self.speedtest_light = bool(cfg.get("speedtest_light", False))
        self.proxy_requires_portal = bool(cfg.get("proxy_requires_portal", True))
        self.auto_start_on_launch: bool = bool(cfg.get("auto_start_on_launch", False))
        self.tray_notifications: bool = bool(cfg.get("tray_notifications", True))
        self.adblock_local_pc: bool = bool(cfg.get("adblock_local_pc", True))
        raw_theme = str(cfg.get("ui_theme", "dark")).strip().lower()
        self.ui_theme: str = "light" if raw_theme == "light" else "dark"
        self._vpn_blocked: bool = False

        self.dns_cache = DNSCache(
            ttl=float(cfg.get("dns_cache_ttl", 60)),
            enabled=bool(cfg.get("dns_cache_enabled", True)),
        )
        self.controls = DeviceControlManager(
            quotas=cfg.get("per_device_quotas", {}),
            schedules=cfg.get("per_device_schedules", {}),
        )
        self.access = AccessController(
            self.storage,
            allow_new=bool(cfg["allow_new_devices"]),
            adblock=bool(cfg["adblock_enabled"]),
        )
        # Seed the PC filter once from the previous shared configuration.
        pc_dir = self.storage.base_dir / "pc_filter"
        first = not (pc_dir / "adblock.json").exists()
        pc_storage = Storage(pc_dir)
        if first:
            initial = self.storage.load_adblock()
            initial.update(enabled=self.adblock_local_pc and self.access.adblock_enabled,
                           stats={}, exempt_devices=[], migrated_v2=True)
            pc_storage.save_adblock(initial)
            pc_storage.save_whitelist(set(self.access.get_whitelist()))
            pc_storage.save_custom_domains(self.access.get_custom_domains())
        self.pc_filter = AccessController(pc_storage)
        self.adblock_local_pc = self.pc_filter.adblock_enabled
        self.blocklists = BlocklistProviderManager(
            base_dir,
            on_domains_changed=self.access.set_provider_domains,
        )
        self.limiter = LimiterManager(
            global_limit=float(cfg["global_speed_limit_mbps"]),
            per_device=cfg.get("per_device_limits", {}),
        )
        self.stats = StatsManager(self.storage)
        self.domains = DomainTracker(base_dir, is_self_ip_fn=self.stats.is_self_ip)

        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._http_server = None
        self._socks_server = None
        self._last_error: str = ""

    def save_settings(self):
        quotas, schedules = self.controls.export_settings()
        self.storage.save_settings({
            "app_routes": self.app_profiles,
            "routing": self.router.config,
            "http_port": self.http_port,
            "socks_port": self.socks_port,
            "ipv4_only": self.ipv4_only,
            "allow_new_devices": self.access.allow_new_devices,
            "adblock_enabled": self.access.adblock_enabled,
            "adblock_local_pc": self.adblock_local_pc,
            "auth_enabled": self.auth_enabled,
            "auth_user": self.auth_user,
            "auth_pass": self.auth_pass,
            "global_speed_limit_mbps": self.limiter.global_limit_mbps,
            "per_device_limits": dict(self.limiter.per_device_limits),
            "per_device_quotas": quotas,
            "per_device_schedules": schedules,
            "dns_cache_enabled": self.dns_cache.enabled,
            "dns_cache_ttl": int(self.dns_cache.ttl),
            "vpn_exe_path": self.vpn_exe_path,
            "vpn_config_file": self.vpn_config_file,
            "vpn_username": self.vpn_username,
            "vpn_killswitch": self.vpn_killswitch,
            "vpn_speed_test": self.vpn_speed_test,
            "vpn_auto_switch": self.vpn_auto_switch,
            "vpn_auto_reconnect": self.vpn_auto_reconnect,
            "vpn_locked_server": self.vpn_locked_server,
            "speedtest_light": self.speedtest_light,
            "proxy_requires_portal": self.proxy_requires_portal,
            "auto_start_on_launch": self.auto_start_on_launch,
            "tray_notifications": self.tray_notifications,
            "ui_theme": self.ui_theme,
        })

    def reload_from_storage(self):
        """Yedekten geri yükleme sonrası ayarları, erişim listelerini ve istatistikleri canlı yeniler."""
        cfg = self.storage.load_settings()
        if not self.running:
            self.http_port = int(cfg["http_port"])
            self.socks_port = int(cfg["socks_port"])
        self.ipv4_only = bool(cfg["ipv4_only"])
        self.auth_enabled = bool(cfg["auth_enabled"])
        self.auth_user = str(cfg["auth_user"])
        self.auth_pass = str(cfg["auth_pass"])
        self.vpn_killswitch = bool(cfg.get("vpn_killswitch", True))
        self.vpn_speed_test = bool(cfg.get("vpn_speed_test", False))
        self.vpn_auto_switch = bool(cfg.get("vpn_auto_switch", False))
        self.vpn_auto_reconnect = bool(cfg.get("vpn_auto_reconnect", True))
        self.vpn_locked_server = str(cfg.get("vpn_locked_server", ""))
        self.speedtest_light = bool(cfg.get("speedtest_light", False))
        self.proxy_requires_portal = bool(cfg.get("proxy_requires_portal", True))
        self.auto_start_on_launch = bool(cfg.get("auto_start_on_launch", False))
        self.tray_notifications = bool(cfg.get("tray_notifications", True))
        self.adblock_local_pc = bool(cfg.get("adblock_local_pc", True))
        self.ui_theme = "light" if str(cfg.get("ui_theme", "dark")).strip().lower() == "light" else "dark"
        self.dns_cache.configure(enabled=bool(cfg.get("dns_cache_enabled", True)), ttl=float(cfg.get("dns_cache_ttl", 60)))
        self.limiter.global_limit_mbps = float(cfg.get("global_speed_limit_mbps", 0.0))
        self.limiter.per_device_limits = {str(k): float(v) for k, v in (cfg.get("per_device_limits") or {}).items()}
        self.controls.load_from_settings(cfg.get("per_device_quotas", {}), cfg.get("per_device_schedules", {}))
        self.access.reload_from_storage(allow_new=bool(cfg["allow_new_devices"]))
        self.pc_filter.reload_from_storage(allow_new=True)
        self.adblock_local_pc = self.pc_filter.adblock_enabled
        self.stats.reload_from_storage()
        self.domains.reload_from_storage()

    def set_vpn_blocked(self, blocked: bool):
        """VPN Kill Switch: True olduğunda yeni bağlantıları reddeder ve tüm aktif bağlantıları anında kapatır."""
        new_val = bool(blocked)
        changed = (new_val != self._vpn_blocked)
        self._vpn_blocked = new_val
        if new_val and self._loop and self._loop.is_running():
            writers = self.stats.clear_all_connections()
            self.close_writers_threadsafe(writers)
            if changed:
                self.stats.add_log(self.bind_ip or "127.0.0.1", "SİSTEM", "GÜVENLİK", "VPN Kill Switch aktif")

    def close_writers_threadsafe(self, writers: list):
        """Verilen açık StreamWriter listesini asyncio döngüsünde güvenli biçimde kapatır."""
        if not writers or not self._loop or not self._loop.is_running():
            return
        for w in writers:
            self._loop.call_soon_threadsafe(self.safe_close_writer, w)

    def check_target_block(self, host: str, client_ip: str) -> tuple[bool, str]:
        """Hedef alan adını/IP'yi Beyaz Liste -> blocked_domains.json & Gruplar -> Reklam Engelleyici sırasıyla denetler."""
        clean = (host or "").strip().lower().rstrip(".").strip("[]")
        if not clean:
            return False, ""
        # 1) Beyaz liste her şeyin üstündedir
        if self.access.is_whitelisted(clean):
            return False, ""
        # 2) blocked_domains.json (genel/cihaz bazlı) ve açık Gruplar (çıplak IP dahil)
        blocked, reason = self.domains.check_block(clean, client_ip)
        if blocked:
            self.domains.record_blocked_attempt(client_ip, clean)
            return True, reason
        # 3) Reklam Engelleyici & özel engeller
        blocked, reason = self.access.check_domain_block(clean, client_ip, self.stats.get_mac(client_ip))
        if blocked:
            self.domains.record_blocked_attempt(client_ip, clean)
            return True, reason
        return False, ""

    def check_client(self, ip: str) -> tuple[bool, str]:
        """Yalnızca hotspot alt ağı (+ 127.0.0.1) istemcilerini kabul eder; VPN Kill Switch, kota ve duraklatmayı denetler."""
        if self._vpn_blocked:
            return False, "VPN Kill Switch"
        if getattr(self, "guest_guard", None) and not self.guest_guard(ip):
            return False, "Misafir onayı bekleniyor"
        if not self.access.is_ip_in_allowed_network(ip):
            return False, "Hotspot alt ağı dışı IP reddedildi"
        status = self.access.evaluate_device_status(ip)
        self.stats.ensure_device(ip, status)
        if status == "Engelli":
            return False, "Engelli IP"
        if status == "Onay bekliyor":
            return False, "Onay bekliyor"
        if not self.stats.is_self_ip(ip):
            mac = self.stats.get_mac(ip)
            p_st = self.controls.check_pause_state(ip, mac)
            if p_st["paused"]:
                return False, p_st["reason"] or "Duraklatıldı"
            daily_b, monthly_b = self.stats.get_device_usage_bytes(ip)
            q_st = self.controls.evaluate_quota(ip, daily_b, monthly_b, mac)
            if q_st["exceeded"]:
                return False, q_st["reason"] or "Kota aşıldı"
        return True, "OK"

    def enforce_device_controls(self) -> list[tuple[str, str]]:
        """Kota aşan veya duraklatma/sessiz saat aralığına giren aktif cihazların bağlantılarını keser."""
        events: list[tuple[str, str]] = []
        for snap in self.stats.get_device_snapshots():
            ip = snap["ip"]
            mac = snap.get("mac", "")
            p_st = self.controls.check_pause_state(ip, mac)
            q_st = self.controls.evaluate_quota(ip, snap["daily_bytes"], snap["monthly_bytes"], mac)
            if p_st["paused"] or q_st["exceeded"]:
                writers = self.stats.get_device_writers(ip)
                if writers:
                    self.close_writers_threadsafe(writers)
                if q_st["exceeded"] and self.controls.mark_quota_notified(ip, mac):
                    events.append((snap["primary_name"], q_st["reason"]))
        return events

    def block_ip(self, ip: str):
        dev_name = self.stats.get_display_name(ip)
        self.access.block_ip(ip, device_name=dev_name)
        writers = self.stats.set_status(ip, "Engelli")
        self.stats.add_log(ip, "SİSTEM", "GÜVENLİK", "IP Engellendi")
        if self._loop and self._loop.is_running():
            for w in writers:
                self._loop.call_soon_threadsafe(self.safe_close_writer, w)

    def unblock_ip(self, ip: str):
        new_status = self.access.unblock_ip(ip)
        self.stats.set_status(ip, new_status)
        self.stats.add_log(ip, "SİSTEM", "GÜVENLİK", "Engel Kaldırıldı")

    def approve_ip(self, ip: str):
        self.access.approve_ip(ip)
        self.stats.set_status(ip, "Onaylı")
        self.stats.add_log(ip, "SİSTEM", "GÜVENLİK", "Cihaz Onaylandı")

    def rename_device(self, ip: str, new_name: str):
        self.stats.rename_device(ip, new_name)

    def start(self, bind_ip: str, http_port: int, socks_port: int, allowed_subnet: str = "") -> tuple[bool, str]:
        """Proxy'yi hotspot IP'si üzerinde başlatır ve istemci erişimini hotspot alt ağıyla sınırlar."""
        if self.running:
            return True, "Zaten çalışıyor"
        self.bind_ip = bind_ip
        self.stats.add_local_ip(bind_ip)
        self.http_port = http_port
        self.socks_port = socks_port
        self.allowed_subnet = allowed_subnet or _infer_subnet(bind_ip)
        self.access.set_allowed_subnet(self.allowed_subnet)
        self._last_error = ""
        self.save_settings()

        ready = threading.Event()
        self._thread = threading.Thread(target=self._run_loop_thread, args=(ready,), daemon=True)
        self._thread.start()
        ready.wait(timeout=5.0)
        if not self.running:
            return False, self._last_error or "Sunucu başlatılamadı"
        self.stats.add_log(bind_ip, f"HTTP:{http_port} / SOCKS5:{socks_port}", "SİSTEM", "Proxy Başlatıldı")
        return True, "Başlatıldı"

    def rebind(self, new_ip: str, new_subnet: str = "") -> tuple[bool, str]:
        """Hotspot IP'si değiştiğinde çalışmayı bozmadan yeni IP'ye sessizce yeniden bağlanır."""
        if not new_ip or new_ip == self.bind_ip:
            return True, "Değişiklik yok"
        if not self.running or not self._loop or not self._loop.is_running():
            self.bind_ip = new_ip
            self.allowed_subnet = new_subnet or _infer_subnet(new_ip)
            self.access.set_allowed_subnet(self.allowed_subnet)
            return True, "Güncellendi"

        fut = asyncio.run_coroutine_threadsafe(self._rebind_async(new_ip, new_subnet), self._loop)
        try:
            return fut.result(timeout=5.0)
        except Exception as exc:
            return False, str(exc)

    async def _rebind_async(self, new_ip: str, new_subnet: str) -> tuple[bool, str]:
        old_http, old_socks = self._http_server, self._socks_server
        try:
            new_http = await asyncio.start_server(
                lambda r, w: handle_http_client(self, r, w),
                host=new_ip, port=self.http_port, backlog=512, limit=READER_LIMIT,
            )
            new_socks = await asyncio.start_server(
                lambda r, w: handle_socks5_client(self, r, w),
                host=new_ip, port=self.socks_port, backlog=512, limit=READER_LIMIT,
            )
        except Exception as exc:
            return False, str(exc)

        self._http_server, self._socks_server = new_http, new_socks
        self.stats.add_local_ip(new_ip)
        self.bind_ip = new_ip
        self.allowed_subnet = new_subnet or _infer_subnet(new_ip)
        self.access.set_allowed_subnet(self.allowed_subnet)

        for srv in (old_http, old_socks):
            if srv is not None:
                srv.close()
                try:
                    await srv.wait_closed()
                except Exception:
                    pass
        self.stats.add_log(new_ip, f"HTTP:{self.http_port} / SOCKS5:{self.socks_port}", "SİSTEM", "Hotspot IP Yenilendi")
        return True, "Yeniden bağlandı"

    def _run_loop_thread(self, ready: threading.Event):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            loop.run_until_complete(self._start_servers())
            self.running = True
            ready.set()
            loop.run_forever()
        except Exception as exc:
            self._last_error = str(exc)
            self.running = False
            ready.set()
        finally:
            try:
                loop.run_until_complete(self._shutdown_servers())
            except Exception:
                pass
            loop.close()
            self._loop = None
            self.running = False

    def stop(self):
        if not self.running and self._loop is None:
            return
        self.running = False
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self.stats.save_usage()
        self.domains.save_stats()
        self.access.save_approved()
        self.access.persist_adblock()
        self.pc_filter.persist_adblock()
        self.stats.add_log(self.bind_ip or "127.0.0.1", "SİSTEM", "SİSTEM", "Proxy Durduruldu")

    async def _start_servers(self):
        self._http_server = await asyncio.start_server(
            lambda r, w: handle_http_client(self, r, w),
            host=self.bind_ip, port=self.http_port, backlog=512, limit=READER_LIMIT,
        )
        self._socks_server = await asyncio.start_server(
            lambda r, w: handle_socks5_client(self, r, w),
            host=self.bind_ip, port=self.socks_port, backlog=512, limit=READER_LIMIT,
        )

    async def _shutdown_servers(self):
        srvs = (self._http_server, self._socks_server)
        self._http_server = self._socks_server = None
        for srv in srvs:
            if srv is not None:
                srv.close()
        for w in self.stats.clear_all_connections():
            self.safe_close_writer(w)
        tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        for srv in srvs:
            if srv is not None:
                try:
                    await asyncio.wait_for(srv.wait_closed(), timeout=1.5)
                except Exception:
                    pass

    async def _connect_cached_addrs(self, addrs: list[tuple[int, str]], port: int):
        """Önbellekteki IP listesine Happy Eyeballs (250 ms kademeli yarış) ile bağlanır."""
        loop = asyncio.get_running_loop()
        pending: set[asyncio.Task] = set()
        last_exc: Exception | None = None
        try:
            for idx, (fam, ip_addr) in enumerate(addrs):
                task = loop.create_task(asyncio.open_connection(ip_addr, port, family=fam))
                pending.add(task)
                wait_t = HAPPY_EYEBALLS_DELAY if idx < len(addrs) - 1 else self.connect_timeout
                done, pending = await asyncio.wait(pending, timeout=wait_t, return_when=asyncio.FIRST_COMPLETED)
                for finished in done:
                    try:
                        reader, writer = finished.result()
                        return reader, writer
                    except Exception as exc:
                        last_exc = exc
            while pending:
                done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                for finished in done:
                    try:
                        reader, writer = finished.result()
                        return reader, writer
                    except Exception as exc:
                        last_exc = exc
            raise last_exc or OSError("Hedefe bağlanılamadı")
        finally:
            for t in pending:
                t.cancel()
            if pending:
                results = await asyncio.gather(*pending, return_exceptions=True)
                for res in results:
                    if isinstance(res, tuple) and len(res) == 2:
                        self.safe_close_writer(res[1])

    async def open_target(self, host: str, port: int, client_ip="", client_writer=None):
        """Hedefe yerel DNS önbelleği + Happy Eyeballs (250 ms) ile bağlanır; bayat IP olursa taze DNS'e düşer."""
        if self.router.config["mode"] != "off":
            async with asyncio.timeout(self.connect_timeout):
                pair = await self.router.connect(self, host, port, client_ip, client_writer)
            if pair:
                self.enable_tcp_nodelay(pair[1])
                return pair
        family = socket.AF_INET if self.ipv4_only else 0
        is_literal_ip = True
        try:
            ipaddress.ip_address(host.strip("[]"))
        except ValueError:
            is_literal_ip = False

        if self.dns_cache.enabled and not is_literal_ip:
            loop = asyncio.get_running_loop()
            try:
                addrs = await asyncio.wait_for(
                    self.dns_cache.resolve(loop, host, port, family=family),
                    timeout=self.connect_timeout,
                )
                if addrs:
                    reader, writer = await asyncio.wait_for(
                        self._connect_cached_addrs(addrs, port),
                        timeout=self.connect_timeout,
                    )
                    self.enable_tcp_nodelay(writer)
                    return reader, writer
            except Exception:
                # Önbellek kaydı bayatlamış olabilir; temizleyip taze bağlantıya düş
                self.dns_cache.invalidate(host)

        kw = {"family": family}
        if not is_literal_ip:
            kw["happy_eyeballs_delay"] = HAPPY_EYEBALLS_DELAY
            if family == 0:
                kw["interleave"] = 1
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port, **kw), timeout=self.connect_timeout
        )
        self.enable_tcp_nodelay(writer)
        return reader, writer

    async def _relay(self, reader, writer, client_ip: str, is_download: bool, target_host: str = ""):
        """Tek yönlü veri aktarımı; EOF gelince karşı yönü kesmeden yalnızca write_eof() gönderir."""
        try:
            while True:
                data = await asyncio.wait_for(reader.read(self.buffer_size), timeout=self.idle_timeout)
                if not data:
                    try:
                        if writer.can_write_eof():
                            writer.write_eof()
                    except (OSError, RuntimeError, NotImplementedError):
                        pass
                    break
                writer.write(data)
                await writer.drain()
                n = len(data)
                rx = n if is_download else 0
                tx = 0 if is_download else n
                self.stats.record_bytes(client_ip, rx_delta=rx, tx_delta=tx)
                if target_host:
                    self.domains.record_bytes(client_ip, target_host, rx_delta=rx, tx_delta=tx)
                await self.limiter.throttle(client_ip, n)
        except (asyncio.TimeoutError, ConnectionError, OSError, asyncio.CancelledError):
            self.safe_close_writer(writer)

    async def bidirectional_pipe(self, c_reader, c_writer, t_reader, t_writer, client_ip: str, target_host: str = ""):
        """Çift yönlü tünel: TCP half-close (FIN) durumunu destekler, alan adı soketlerini kapatma için izler."""
        if target_host:
            self.domains.register_target_writers(client_ip, target_host, c_writer, t_writer)
        try:
            t1 = asyncio.create_task(self._relay(c_reader, t_writer, client_ip, is_download=False, target_host=target_host))
            t2 = asyncio.create_task(self._relay(t_reader, c_writer, client_ip, is_download=True, target_host=target_host))
            _, pending = await asyncio.wait({t1, t2}, return_when=asyncio.FIRST_COMPLETED)
            if pending:
                # Karşı yönün kalan video/yanıt verisini bitirmesi için süzülme süresi tanı
                _, still_pending = await asyncio.wait(pending, timeout=HALF_CLOSE_TIMEOUT)
                for task in still_pending:
                    task.cancel()
                if still_pending:
                    await asyncio.gather(*still_pending, return_exceptions=True)
        finally:
            if target_host:
                self.domains.unregister_target_writers(client_ip, target_host, c_writer, t_writer)
            self.safe_close_writer(c_writer)
            self.safe_close_writer(t_writer)

    @staticmethod
    def safe_close_writer(writer: asyncio.StreamWriter):
        try:
            writer.close()
        except Exception:
            pass

    @staticmethod
    def enable_tcp_nodelay(writer: asyncio.StreamWriter):
        try:
            sock = writer.get_extra_info("socket")
            if sock is not None:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        except Exception:
            pass
