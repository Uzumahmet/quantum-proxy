# -*- coding: utf-8 -*-
"""Hotspot alt ağı erişim denetimi, engelli/onaylı cihazlar, kategorili Reklam Engelleyici ve Beyaz Liste."""

import datetime
import ipaddress
import threading
from collections import deque

from core.adblock_listeleri import ADBLOCK_CATEGORIES, is_protected_essential, normalize_domain
from core.storage import Storage

LOOPBACK_NET = ipaddress.ip_network("127.0.0.0/8")
MAX_RECENT_BLOCKED = 80


def is_allowed_client_ip(ip_str: str, allowed_subnet: ipaddress.IPv4Network | None = None) -> bool:
    """Yalnızca hotspot alt ağına (ör. 192.168.137.0/24) ve yerel test için 127.0.0.0/8'e izin verir."""
    try:
        ip_obj = ipaddress.ip_address(ip_str)
        if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped:
            ip_obj = ip_obj.ipv4_mapped
        if not isinstance(ip_obj, ipaddress.IPv4Address):
            return False
        if ip_obj in LOOPBACK_NET:
            return True
        if allowed_subnet is not None:
            return ip_obj in allowed_subnet
        return False
    except ValueError:
        return False


def _domain_matches_set(clean_host: str, domain_set: set[str]) -> bool:
    """Tam eşleşme veya alt alan adı eşleşmesini (x.ads.example.com -> ads.example.com) denetler."""
    if clean_host in domain_set:
        return True
    parts = clean_host.split(".")
    for idx in range(1, len(parts) - 1):
        if ".".join(parts[idx:]) in domain_set:
            return True
    return False


class AccessController:
    """Hotspot alt ağı IP erişimi, cihaz onayı, Reklam Engelleyici, özel engel ve beyaz liste yönetimi."""

    def __init__(self, storage: Storage, allow_new: bool = True, adblock: bool = True):
        self.storage = storage
        self.lock = threading.Lock()
        self.allow_new_devices = allow_new
        self.allowed_subnet: ipaddress.IPv4Network | None = None

        self.blocked_ips: set[str] = storage.load_blocked()
        self.blocked_meta: dict[str, dict] = storage.load_blocked_meta()
        self.approved_ips: set[str] = storage.load_approved()

        ab = storage.load_adblock()
        self.adblock_enabled: bool = bool(ab.get("enabled", adblock))
        self.categories: dict[str, bool] = dict(ab["categories"])
        self._category_sets: dict[str, set[str]] = {
            k: {d.lower() for d in meta["domains"]} for k, meta in ADBLOCK_CATEGORIES.items()
        }
        self.imported_domains: set[str] = set(ab.get("imported_domains", []))
        self._provider_domains: frozenset[str] = frozenset()
        self._provider_exceptions: frozenset[str] = frozenset()
        self.exempt_devices: set[str] = set(ab.get("exempt_devices", []))

        stats = ab.get("stats", {})
        today = datetime.date.today().isoformat()
        self._stats_date: str = str(stats.get("today_date", today))
        self.today_blocked_count: int = int(stats.get("today_count", 0)) if self._stats_date == today else 0
        self.total_blocked_count: int = int(stats.get("total_count", 0))
        self._stats_date = today
        self._migration_report: dict = ab.get("migration_report", {})

        self.custom_rules: dict[str, bool] = {
            r["domain"]: bool(r.get("include_subdomains", True)) for r in storage.load_custom_domains()
        }
        self.whitelist: set[str] = storage.load_whitelist()
        self.recent_blocked: deque[tuple[str, str, str, str]] = deque(maxlen=MAX_RECENT_BLOCKED)
        self._hit_flush_counter = 0

    def _save_adblock_locked(self) -> dict:
        return {
            "enabled": self.adblock_enabled,
            "categories": dict(self.categories),
            "imported_domains": sorted(self.imported_domains),
            "exempt_devices": sorted(self.exempt_devices),
            "stats": {
                "today_date": self._stats_date,
                "today_count": self.today_blocked_count,
                "total_count": self.total_blocked_count,
            },
            "migrated_v2": True,
            "migration_report": self._migration_report,
        }

    def persist_adblock(self):
        with self.lock:
            payload = self._save_adblock_locked()
        self.storage.save_adblock(payload)

    def reload_from_storage(self, allow_new: bool | None = None):
        """Yedekten geri yükleme sonrasında engelli, onaylı, reklam engelleyici ve beyaz listeleri yeniler."""
        ab = self.storage.load_adblock()
        custom = self.storage.load_custom_domains()
        wl = self.storage.load_whitelist()
        blk = self.storage.load_blocked()
        blk_meta = self.storage.load_blocked_meta()
        app = self.storage.load_approved()
        with self.lock:
            if allow_new is not None:
                self.allow_new_devices = bool(allow_new)
            self.blocked_ips = blk
            self.blocked_meta = blk_meta
            self.approved_ips = app
            self.adblock_enabled = bool(ab.get("enabled", True))
            self.categories = dict(ab["categories"])
            self.imported_domains = set(ab.get("imported_domains", []))
            self.exempt_devices = set(ab.get("exempt_devices", []))
            self.custom_rules = {r["domain"]: bool(r.get("include_subdomains", True)) for r in custom}
            self.whitelist = wl

    def set_allowed_subnet(self, subnet_str: str | None):
        """İzin verilen hotspot alt ağını günceller (ör. '192.168.137.0/24')."""
        net = None
        if subnet_str:
            try:
                net = ipaddress.IPv4Network(subnet_str, strict=False)
            except ValueError:
                net = None
        with self.lock:
            self.allowed_subnet = net

    def is_ip_in_allowed_network(self, ip: str) -> bool:
        with self.lock:
            subnet = self.allowed_subnet
        return is_allowed_client_ip(ip, subnet)

    def evaluate_device_status(self, ip: str) -> str:
        """Cihazın erişim durumunu döner: Engelli / Onaylı / Onay bekliyor."""
        with self.lock:
            if ip in self.blocked_ips:
                return "Engelli"
            if self.allow_new_devices or ip in self.approved_ips:
                self.approved_ips.add(ip)
                return "Onaylı"
            return "Onay bekliyor"

    def block_ip(self, ip: str, device_name: str = ""):
        now_str = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
        with self.lock:
            self.blocked_ips.add(ip)
            self.blocked_meta[ip] = {"date": now_str, "name": device_name or "Bilinmeyen cihaz"}
            ips_snap = set(self.blocked_ips)
            meta_snap = dict(self.blocked_meta)
        self.storage.save_blocked(ips_snap)
        self.storage.save_blocked_meta(meta_snap)

    def unblock_ip(self, ip: str) -> str:
        with self.lock:
            self.blocked_ips.discard(ip)
            self.blocked_meta.pop(ip, None)
            ips_snap = set(self.blocked_ips)
            meta_snap = dict(self.blocked_meta)
            status = "Onaylı" if (self.allow_new_devices or ip in self.approved_ips) else "Onay bekliyor"
        self.storage.save_blocked(ips_snap)
        self.storage.save_blocked_meta(meta_snap)
        return status

    def approve_ip(self, ip: str):
        with self.lock:
            self.approved_ips.add(ip)
            self.blocked_ips.discard(ip)
            self.blocked_meta.pop(ip, None)
            approved_copy = set(self.approved_ips)
            blocked_copy = set(self.blocked_ips)
            meta_copy = dict(self.blocked_meta)
        self.storage.save_approved(approved_copy)
        self.storage.save_blocked(blocked_copy)
        self.storage.save_blocked_meta(meta_copy)

    def save_approved(self):
        with self.lock:
            snapshot = set(self.approved_ips)
        self.storage.save_approved(snapshot)

    def get_blocked_ips(self) -> list[str]:
        with self.lock:
            return sorted(self.blocked_ips)

    def get_blocked_entries(self) -> list[dict]:
        """Engelli IP'leri ad ve engel tarihiyle birlikte döner."""
        with self.lock:
            return [
                {
                    "ip": ip,
                    "name": self.blocked_meta.get(ip, {}).get("name", "Bilinmeyen cihaz"),
                    "date": self.blocked_meta.get(ip, {}).get("date", "-"),
                }
                for ip in sorted(self.blocked_ips)
            ]

    # -------------------------------------------------------------------------
    # REKLAM ENGELLEYİCİ, ÖZEL ENGELLER VE BEYAZ LİSTE
    # -------------------------------------------------------------------------
    def set_adblock_enabled(self, enabled: bool):
        with self.lock:
            self.adblock_enabled = bool(enabled)
            payload = self._save_adblock_locked()
        self.storage.save_adblock(payload)

    def set_category_enabled(self, cat_key: str, enabled: bool):
        with self.lock:
            if cat_key in self.categories:
                self.categories[cat_key] = bool(enabled)
            payload = self._save_adblock_locked()
        self.storage.save_adblock(payload)

    def import_local_rules(self, domains: list[str]) -> int:
        """Yerel dosyadan okunan alan adlarını içe aktarılan kurallara ekler."""
        cleaned = {normalize_domain(d) for d in domains if normalize_domain(d)}
        with self.lock:
            before = len(self.imported_domains)
            self.imported_domains.update(cleaned)
            added = len(self.imported_domains) - before
            payload = self._save_adblock_locked()
        self.storage.save_adblock(payload)
        return added

    def clear_imported_rules(self):
        with self.lock:
            self.imported_domains.clear()
            payload = self._save_adblock_locked()
        self.storage.save_adblock(payload)

    def set_provider_domains(self, domains: frozenset[str], exceptions: frozenset[str] = frozenset()):
        """Sağlayıcılardan indirilen birleştirilmiş alan adı listesini atomik olarak günceller."""
        with self.lock:
            self._provider_domains = frozenset(domains)
            self._provider_exceptions = frozenset(exceptions)

    def is_device_exempt(self, ip: str, mac: str = "") -> bool:
        with self.lock:
            return (ip in self.exempt_devices) or (bool(mac) and mac in self.exempt_devices)

    def set_device_exempt(self, ip: str, exempt: bool, mac: str = ""):
        key = mac or ip
        with self.lock:
            if exempt:
                self.exempt_devices.add(key)
                if mac:
                    self.exempt_devices.discard(ip)
            else:
                self.exempt_devices.discard(ip)
                if mac:
                    self.exempt_devices.discard(mac)
            payload = self._save_adblock_locked()
        self.storage.save_adblock(payload)

    def clear_exempt_devices(self) -> int:
        """Tüm cihaz bazlı reklam engelleyici muafiyetlerini kaldırır."""
        with self.lock:
            cnt = len(self.exempt_devices)
            self.exempt_devices.clear()
            payload = self._save_adblock_locked()
        self.storage.save_adblock(payload)
        return cnt

    def add_custom_domain(self, domain: str, include_subdomains: bool = True) -> tuple[bool, str]:
        clean = normalize_domain(domain)
        if not clean:
            return False, "Geçerli bir alan adı girin (ör. ornek.com)."
        with self.lock:
            self.custom_rules[clean] = bool(include_subdomains)
            snap = [{"domain": d, "include_subdomains": s} for d, s in self.custom_rules.items()]
        self.storage.save_custom_domains(snap)
        return True, clean

    def remove_custom_domain(self, domain: str):
        clean = normalize_domain(domain) or domain.strip().lower()
        with self.lock:
            self.custom_rules.pop(clean, None)
            snap = [{"domain": d, "include_subdomains": s} for d, s in self.custom_rules.items()]
        self.storage.save_custom_domains(snap)

    def get_custom_domains(self) -> list[dict]:
        with self.lock:
            return [
                {"domain": d, "include_subdomains": s}
                for d, s in sorted(self.custom_rules.items())
            ]

    def add_whitelist_domain(self, domain: str) -> tuple[bool, str]:
        clean = normalize_domain(domain)
        if not clean:
            return False, "Geçerli bir alan adı girin (ör. ornek.com)."
        with self.lock:
            self.whitelist.add(clean)
            snap = set(self.whitelist)
        self.storage.save_whitelist(snap)
        return True, clean

    def remove_whitelist_domain(self, domain: str):
        clean = normalize_domain(domain) or domain.strip().lower()
        with self.lock:
            self.whitelist.discard(clean)
            snap = set(self.whitelist)
        self.storage.save_whitelist(snap)

    def is_whitelisted(self, host: str) -> bool:
        clean = (host or "").strip().lower().rstrip(".")
        if not clean:
            return False
        with self.lock:
            return bool(self.whitelist and _domain_matches_set(clean, self.whitelist))

    def get_whitelist(self) -> list[str]:
        with self.lock:
            return sorted(self.whitelist)

    def _record_block_hit_locked(self, clean_host: str, reason: str, client_ip: str):
        today = datetime.date.today().isoformat()
        if self._stats_date != today:
            self._stats_date = today
            self.today_blocked_count = 0
        self.today_blocked_count += 1
        self.total_blocked_count += 1
        now_t = datetime.datetime.now().strftime("%H:%M:%S")
        self.recent_blocked.appendleft((now_t, "", reason, client_ip))  # alan adı saklanmaz
        self._hit_flush_counter += 1

    def check_domain_block(self, host: str, client_ip: str = "", client_mac: str = "") -> tuple[bool, str]:
        """Beyaz liste önceliği, cihaz muafiyeti, özel engeller ve reklam engelleyiciyi değerlendirir."""
        if not host:
            return False, ""
        clean = host.strip().lower().rstrip(".")
        if not clean or "." not in clean:
            return False, ""

        should_flush = False
        reason = ""
        with self.lock:
            # 1. Beyaz liste her zaman önceliklidir
            if self.whitelist and _domain_matches_set(clean, self.whitelist):
                return False, ""

            # 2. Kullanıcının özel engelleri (alt alan adı seçeneğine saygılı)
            if clean in self.custom_rules:
                reason = "Özel engel"
            else:
                parts = clean.split(".")
                for idx in range(1, len(parts) - 1):
                    parent = ".".join(parts[idx:])
                    if self.custom_rules.get(parent) is True:
                        reason = "Özel engel"
                        break

            # 3. Reklam Engelleyici (ana anahtar açık, cihaz muaf değil ve temel ana alan adı değilse)
            if not reason and self.adblock_enabled and not is_protected_essential(clean):
                is_exempt = (client_ip in self.exempt_devices) or (bool(client_mac) and client_mac in self.exempt_devices)
                if not is_exempt:
                    for cat_key, is_on in self.categories.items():
                        if is_on and _domain_matches_set(clean, self._category_sets[cat_key]):
                            cat_label = ADBLOCK_CATEGORIES[cat_key]["label"]
                            reason = f"Reklam Engelleyici • {cat_label}"
                            break
                    if not reason and self.imported_domains and _domain_matches_set(clean, self.imported_domains):
                        reason = "Reklam Engelleyici • İçe Aktarılan"
                    if not reason and self._provider_domains:
                        if not (self._provider_exceptions and _domain_matches_set(clean, self._provider_exceptions)):
                            if _domain_matches_set(clean, self._provider_domains):
                                reason = "Reklam Engelleyici • Güncel Listeler"

            if reason:
                self._record_block_hit_locked(clean, reason, client_ip)
                should_flush = (self._hit_flush_counter % 5 == 0)
                payload = self._save_adblock_locked() if should_flush else None
            else:
                payload = None

        if should_flush and payload is not None:
            self.storage.save_adblock(payload)
        return (bool(reason), reason)

    def is_domain_blocked(self, host: str, client_ip: str = "", client_mac: str = "") -> bool:
        """Geriye dönük uyumlu kısa kontrol sarmalayıcısı."""
        blocked, _ = self.check_domain_block(host, client_ip, client_mac)
        return blocked

    def get_adblock_snapshot(self) -> dict:
        """Reklam Engelleyici sayfası için anlık durum, kategori sayıları ve son engelleri döner."""
        with self.lock:
            today = datetime.date.today().isoformat()
            if self._stats_date != today:
                self._stats_date = today
                self.today_blocked_count = 0
            cats = []
            for key, meta in ADBLOCK_CATEGORIES.items():
                cats.append({
                    "key": key,
                    "label": meta["label"],
                    "desc": meta["desc"],
                    "warning": meta["warning"],
                    "enabled": bool(self.categories.get(key, False)),
                    "count": len(self._category_sets[key]),
                })
            return {
                "enabled": self.adblock_enabled,
                "categories": cats,
                "imported_count": len(self.imported_domains),
                "provider_domains_count": len(self._provider_domains),
                "exempt_count": len(self.exempt_devices),
                "today_count": self.today_blocked_count,
                "total_count": self.total_blocked_count,
                "recent": list(self.recent_blocked),
            }
