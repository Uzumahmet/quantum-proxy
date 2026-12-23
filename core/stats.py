# -*- coding: utf-8 -*-
"""Cihaz istatistikleri, pasif marka/OUI tahmini, MAC tabanlı yeniden adlandırma ve trafik geçmişi."""

import datetime
import json
import threading
import time
from collections import deque
from dataclasses import dataclass, field

from core.brand_guess import (
    format_estimated_brand,
    guess_brand_from_host,
    guess_brand_from_mac,
    normalize_mac,
)
from core.storage import Storage
from system.netinfo import get_arp_mac_map, resolve_device_name

MAX_LOG_LINES = 500
MAX_HISTORY_ITEMS = 2000


def format_bytes(num_bytes: float) -> str:
    """Bayt değerini okunaklı birimlere (B, KB, MB, GB) dönüştürür."""
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(val) < 1024.0:
            return f"{val:.2f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{val:.2f} PB"


@dataclass
class DeviceStats:
    """Her bağlı cihaz (IP) için canlı bağlantı, trafik, MAC ve pasif marka bilgisi."""

    ip: str
    mac: str = ""
    resolved_name: str = ""
    brand_name: str = ""
    device_type: str = "unknown"
    active_conns: int = 0
    rx_bytes: int = 0
    tx_bytes: int = 0
    _prev_rx: int = 0
    _prev_tx: int = 0
    speed_mbps: float = 0.0
    last_seen: str = ""
    last_seen_ts: float = 0.0
    status: str = "Onaylı"
    daily_bytes: int = 0
    monthly_bytes: int = 0
    brand_counts: dict = field(default_factory=dict)  # yalnızca marka sayaçları, alan adı saklanmaz
    speed_history: deque = field(default_factory=lambda: deque(maxlen=60))
    writers: set = field(default_factory=set)


class StatsManager:
    """Cihaz listesi, MAC/IP adlandırması, pasif marka tahmini, hızlar ve geçmişi yönetir."""

    def __init__(self, storage: Storage):
        self.storage = storage
        self.lock = threading.Lock()
        self.usage_stats: dict[str, dict] = storage.load_usage()
        self.custom_names: dict[str, str] = storage.load_device_names()
        self.device_cache: dict[str, dict] = storage.load_device_cache()
        self.devices: dict[str, DeviceStats] = {}
        self._hostname_requested: set[str] = set()
        self.logs: deque[str] = deque(maxlen=MAX_LOG_LINES)
        self.history: deque[tuple[str, str, str, str, str]] = deque(maxlen=MAX_HISTORY_ITEMS)
        self.total_rx_bytes: int = 0
        self.total_tx_bytes: int = 0
        self._prev_total_rx: int = 0
        self._prev_total_tx: int = 0
        self.total_rx_mbps: float = 0.0
        self.total_tx_mbps: float = 0.0
        self.total_speed_history: deque[float] = deque(maxlen=60)
        self.local_ips: set[str] = {"127.0.0.1"}
        self._migrate_usage()

    def reload_from_storage(self):
        """Yedek geri yükleme sonrasında diskteki kullanım ve cihaz adlarını belleğe yeniler."""
        with self.lock:
            self.usage_stats = self.storage.load_usage()
            self.custom_names = self.storage.load_device_names()
            self.device_cache = self.storage.load_device_cache()
            self._migrate_usage()
            today = datetime.date.today().isoformat()
            month = today[:7]
            for ip, dev in self.devices.items():
                u = self.usage_stats.get(ip, {})
                dev.daily_bytes = u.get("daily", {}).get("bytes", 0) if u.get("daily", {}).get("date") == today else 0
                dev.monthly_bytes = u.get("monthly", {}).get("bytes", 0) if u.get("monthly", {}).get("month") == month else 0
                self._apply_cache_locked(dev)

    # ---- Bu bilgisayarın kendi adresleri (cihaz sayılmaz) ----
    def set_local_ips(self, ips):
        self.local_ips = {str(i) for i in ips} | {"127.0.0.1"}

    def add_local_ip(self, ip: str):
        if ip:
            self.local_ips = self.local_ips | {str(ip)}

    def is_self_ip(self, ip: str) -> bool:
        return ip.startswith("127.") or ip in self.local_ips

    def _migrate_usage(self):
        """Eski usage.json kayıtlarına günlük toplam alanı ekler, kendi adres kayıtlarını atar."""
        for ip in [k for k in self.usage_stats if str(k).startswith("127.")]:
            self.usage_stats.pop(ip, None)
        for u in self.usage_stats.values():
            if not isinstance(u, dict) or "days" in u:
                continue
            days = {}
            d = u.get("daily")
            if d and d.get("date"):
                days[d["date"]] = int(d.get("bytes", 0))
            m = u.get("monthly") or {}
            u["days"] = days
            u["total"] = max(int(m.get("bytes", 0)), sum(days.values()))

    def add_log(self, client_ip: str, target: str, proto: str = "HTTP", status: str = "OK"):
        now_str = datetime.datetime.now().strftime("%H:%M:%S")
        # Hedef (site/alan adı) bilerek saklanmaz: bellekte de diskte de tutulmaz.
        line = f"[{now_str}] [{proto}] {client_ip}"
        if status != "OK":
            line += f"  ({status})"
        with self.lock:
            self.logs.append(line)
            self.history.append((now_str, proto, client_ip, "", status))

    def _lookup_custom_name_locked(self, ip: str, mac: str = "") -> str:
        if mac and self.custom_names.get(mac):
            return self.custom_names[mac].strip()
        if self.custom_names.get(ip):
            return self.custom_names[ip].strip()
        return ""

    def _compute_display_locked(self, dev: DeviceStats) -> tuple[str, str, str, bool]:
        """Döner: (hostname_tam, birincil_ad, tahmini_alt_metin, tahmini_mi)."""
        custom = self._lookup_custom_name_locked(dev.ip, dev.mac)
        if custom:
            return custom, custom, "", False
        if dev.resolved_name and dev.resolved_name != "Bilinmeyen cihaz":
            return dev.resolved_name, dev.resolved_name, "", False
        if dev.brand_name:
            est = format_estimated_brand(dev.brand_name)
            return est, dev.brand_name, est, True
        return "Bilinmeyen cihaz", "Bilinmeyen cihaz", "", False

    def _apply_cache_locked(self, dev: DeviceStats):
        """Önceden kaydedilmiş cihaz adını/markasını MAC veya IP üzerinden anında yükler."""
        entry = (self.device_cache.get(dev.mac) if dev.mac else None) or self.device_cache.get(dev.ip)
        if not isinstance(entry, dict):
            return
        if not dev.mac and entry.get("mac"):
            dev.mac = str(entry["mac"])
        if not dev.resolved_name and entry.get("resolved_name"):
            dev.resolved_name = str(entry["resolved_name"])
        if not dev.brand_name and entry.get("brand_name"):
            dev.brand_name = str(entry["brand_name"])
        if dev.device_type == "unknown" and entry.get("device_type") and entry["device_type"] != "unknown":
            dev.device_type = str(entry["device_type"])

    def _update_cache_locked(self, dev: DeviceStats) -> dict | None:
        """Bulunan cihaz adını/markasını önbelleğe işler; değişiklik varsa diske yazılacak kopyayı döner."""
        if self.is_self_ip(dev.ip):
            return None
        if not dev.resolved_name and not dev.brand_name:
            return None
        entry = {
            "mac": dev.mac,
            "resolved_name": dev.resolved_name,
            "brand_name": dev.brand_name,
            "device_type": dev.device_type,
        }
        keys = [dev.ip] + ([dev.mac] if dev.mac else [])
        changed = any(self.device_cache.get(k) != entry for k in keys)
        if not changed:
            return None
        for k in keys:
            self.device_cache[k] = dict(entry)
        return {k: dict(v) for k, v in self.device_cache.items()}

    def ensure_device(self, ip: str, status: str) -> DeviceStats:
        """Cihazı oluşturur veya son görülme/durum bilgisini günceller."""
        now_str = datetime.datetime.now().strftime("%H:%M:%S")
        now_mono = time.monotonic()
        today = datetime.date.today().isoformat()
        month = today[:7]

        with self.lock:
            dev = self.devices.get(ip)
            if dev is None:
                u = self.usage_stats.get(ip, {})
                d_bytes = u.get("daily", {}).get("bytes", 0) if u.get("daily", {}).get("date") == today else 0
                m_bytes = u.get("monthly", {}).get("bytes", 0) if u.get("monthly", {}).get("month") == month else 0
                dev = DeviceStats(
                    ip=ip, last_seen=now_str, last_seen_ts=now_mono, status=status,
                    daily_bytes=d_bytes, monthly_bytes=m_bytes,
                    device_type="pc" if ip == "127.0.0.1" else "unknown",
                )
                self._apply_cache_locked(dev)
                self.devices[ip] = dev
            else:
                dev.last_seen = now_str
                dev.last_seen_ts = now_mono
                dev.status = status
            need_resolve = ip not in self._hostname_requested
            if need_resolve:
                self._hostname_requested.add(ip)

        if need_resolve:
            threading.Thread(target=self._resolve_bg, args=(ip,), daemon=True).start()
        return dev

    def _resolve_bg(self, ip: str):
        mac = normalize_mac(get_arp_mac_map().get(ip, "")) if ip != "127.0.0.1" else ""
        resolved = resolve_device_name(ip)
        oui_brand, oui_type = guess_brand_from_mac(mac) if mac else ("", "unknown")

        cache_snap = None
        with self.lock:
            dev = self.devices.get(ip)
            if not dev:
                return
            if mac:
                dev.mac = mac
                self._apply_cache_locked(dev)
                # Önceden IP anahtarıyla kaydedilmiş özel ad varsa MAC anahtarına taşı
                if ip in self.custom_names and mac not in self.custom_names:
                    self.custom_names[mac] = self.custom_names.pop(ip)
                    snap = dict(self.custom_names)
                else:
                    snap = None
            else:
                snap = None
            if resolved and resolved != "Bilinmeyen cihaz":
                dev.resolved_name = resolved
            if not dev.brand_name and oui_brand:
                dev.brand_name = oui_brand
            if dev.device_type == "unknown" and oui_type != "unknown":
                dev.device_type = oui_type
            cache_snap = self._update_cache_locked(dev)
        if snap is not None:
            self.storage.save_device_names(snap)
        if cache_snap is not None:
            self.storage.save_device_cache(cache_snap)

    def observe_domain(self, ip: str, host: str):
        """Hedefi yalnızca marka anahtar sözcüğüne çevirip sayaç artırır; alan adı hiçbir yerde saklanmaz."""
        brand, dtype = guess_brand_from_host(host)
        if not brand:
            return
        cache_snap = None
        with self.lock:
            dev = self.devices.get(ip)
            if not dev:
                return
            dev.brand_counts[brand] = dev.brand_counts.get(brand, 0) + 1
            specific = {b: c for b, c in dev.brand_counts.items() if b != "Android"}
            best = max(specific, key=specific.get) if specific else "Android"
            dev.brand_name = best
            if best == brand and dtype != "unknown":
                dev.device_type = dtype
            cache_snap = self._update_cache_locked(dev)
        if cache_snap is not None:
            self.storage.save_device_cache(cache_snap)

    def get_mac(self, ip: str) -> str:
        with self.lock:
            dev = self.devices.get(ip)
            return dev.mac if dev else ""

    def get_display_name(self, ip: str) -> str:
        with self.lock:
            dev = self.devices.get(ip)
            if not dev:
                return self.custom_names.get(ip) or "Bilinmeyen cihaz"
            return self._compute_display_locked(dev)[0]

    def rename_device(self, ip: str, new_name: str):
        """Kullanıcının cihaza verdiği adı MAC (varsa) yoksa IP anahtarıyla devices.json'a kaydeder."""
        clean = new_name.strip()
        with self.lock:
            dev = self.devices.get(ip)
            mac = dev.mac if dev else ""
            key = mac or ip
            if clean:
                self.custom_names[key] = clean
                if mac and ip in self.custom_names:
                    self.custom_names.pop(ip, None)
            else:
                self.custom_names.pop(key, None)
                self.custom_names.pop(ip, None)
            snapshot = dict(self.custom_names)
        self.storage.save_device_names(snapshot)

    def set_status(self, ip: str, status: str) -> list:
        with self.lock:
            dev = self.devices.get(ip)
            if not dev:
                return []
            dev.status = status
            return list(dev.writers)

    def register_conn(self, ip: str, writer):
        with self.lock:
            dev = self.devices.get(ip)
            if dev:
                dev.active_conns += 1
                dev.last_seen_ts = time.monotonic()
                dev.writers.add(writer)

    def unregister_conn(self, ip: str, writer):
        with self.lock:
            dev = self.devices.get(ip)
            if dev:
                dev.writers.discard(writer)
                dev.active_conns = max(0, dev.active_conns - 1)

    def clear_all_connections(self) -> list:
        with self.lock:
            writers = [w for d in self.devices.values() for w in list(d.writers)]
            for dev in self.devices.values():
                dev.active_conns = 0
                dev.writers.clear()
            return writers

    def record_bytes(self, ip: str, rx_delta: int, tx_delta: int):
        today = datetime.date.today().isoformat()
        month = today[:7]
        total_delta = rx_delta + tx_delta
        if self.is_self_ip(ip):
            return  # bu bilgisayar cihaz sayılmaz: toplam ve kullanıma yazılmaz
        now_str = datetime.datetime.now().strftime("%H:%M:%S")
        now_mono = time.monotonic()
        with self.lock:
            self.total_rx_bytes += rx_delta
            self.total_tx_bytes += tx_delta
            dev = self.devices.get(ip)
            if dev:
                dev.rx_bytes += rx_delta
                dev.tx_bytes += tx_delta
                dev.last_seen = now_str
                dev.last_seen_ts = now_mono
            u = self.usage_stats.setdefault(ip, {})
            d = u.get("daily")
            if not d or d.get("date") != today:
                d = {"date": today, "bytes": 0}
                u["daily"] = d
            d["bytes"] += total_delta
            m = u.get("monthly")
            if not m or m.get("month") != month:
                m = {"month": month, "bytes": 0}
                u["monthly"] = m
            m["bytes"] += total_delta
            days = u.setdefault("days", {})
            days[today] = days.get(today, 0) + total_delta
            u["total"] = u.get("total", 0) + total_delta
            if len(days) > 400:
                for old in sorted(days)[:len(days) - 400]:
                    days.pop(old, None)
            if dev:
                dev.daily_bytes = d["bytes"]
                dev.monthly_bytes = m["bytes"]

    def sample_speeds(self) -> tuple[float, float, int, int]:
        with self.lock:
            drx = self.total_rx_bytes - self._prev_total_rx
            dtx = self.total_tx_bytes - self._prev_total_tx
            self._prev_total_rx = self.total_rx_bytes
            self._prev_total_tx = self.total_tx_bytes
            self.total_rx_mbps = (drx * 8.0) / 1_000_000.0
            self.total_tx_mbps = (dtx * 8.0) / 1_000_000.0
            self.total_speed_history.append(round(self.total_rx_mbps + self.total_tx_mbps, 2))
            for dev in self.devices.values():
                delta = (dev.rx_bytes - dev._prev_rx) + (dev.tx_bytes - dev._prev_tx)
                dev._prev_rx = dev.rx_bytes
                dev._prev_tx = dev.tx_bytes
                dev.speed_mbps = (delta * 8.0) / 1_000_000.0
                if not self.is_self_ip(dev.ip):
                    dev.speed_history.append(round(dev.speed_mbps, 2))
            return self.total_rx_mbps, self.total_tx_mbps, self.total_rx_bytes, self.total_tx_bytes

    def get_speed_history(self) -> list[float]:
        """Son 60 saniyenin toplam anlık hız geçmişini (Mbps) döner."""
        with self.lock:
            return list(self.total_speed_history)

    def get_device_usage_bytes(self, ip: str) -> tuple[int, int]:
        """Belirtilen IP'nin bugünkü ve bu ayki toplam baytını döner."""
        today = datetime.date.today().isoformat()
        month = today[:7]
        with self.lock:
            dev = self.devices.get(ip)
            if dev is not None:
                return int(dev.daily_bytes), int(dev.monthly_bytes)
            u = self.usage_stats.get(ip, {})
            d = int(u.get("daily", {}).get("bytes", 0)) if u.get("daily", {}).get("date") == today else 0
            m = int(u.get("monthly", {}).get("bytes", 0)) if u.get("monthly", {}).get("month") == month else 0
            return d, m

    def get_device_writers(self, ip: str) -> list:
        """Belirtilen IP'nin açık bağlantı yazıcılarını kopya olarak döner."""
        with self.lock:
            dev = self.devices.get(ip)
            return list(dev.writers) if dev else []

    def get_device_snapshots(self, include_self: bool = False) -> list[dict]:
        with self.lock:
            out = []
            for d in self.devices.values():
                if not include_self and self.is_self_ip(d.ip):
                    continue
                full_name, primary, est_sub, is_est = self._compute_display_locked(d)
                out.append({
                    "ip": d.ip,
                    "mac": d.mac,
                    "hostname": full_name,
                    "primary_name": primary,
                    "estimated_label": est_sub,
                    "is_estimated": is_est,
                    "device_type": d.device_type,
                    "status": d.status,
                    "active_conns": d.active_conns,
                    "rx_bytes": d.rx_bytes,
                    "tx_bytes": d.tx_bytes,
                    "speed_mbps": d.speed_mbps,
                    "speed_history": list(d.speed_history),
                    "daily_bytes": d.daily_bytes,
                    "monthly_bytes": d.monthly_bytes,
                    "last_seen": d.last_seen,
                })
            return out

    def get_logs(self) -> list[str]:
        with self.lock:
            return list(self.logs)

    def clear_logs(self):
        with self.lock:
            self.logs.clear()
            self.history.clear()

    def get_history(self) -> list[tuple[str, str, str, str, str]]:
        with self.lock:
            return list(self.history)

    def get_usage_summary(self, span: int = 30) -> dict:
        """Cihaz bazında Bugün / Bu hafta / Bu ay / Toplam kullanım, bağlantı durumu ve son `span` gün."""
        today = datetime.date.today()
        now_mono = time.monotonic()
        keys = [(today - datetime.timedelta(days=i)).isoformat() for i in range(span - 1, -1, -1)]
        week_keys = set(keys[-7:])
        month_prefix = today.isoformat()[:7]
        totals = {"today": 0, "week": 0, "month": 0, "total": 0}
        overall_day_map = {k: 0 for k in keys}
        rows = []
        with self.lock:
            for ip, u in self.usage_stats.items():
                if not isinstance(u, dict) or self.is_self_ip(ip):
                    continue
                days = u.get("days", {})
                dev = self.devices.get(ip)
                cached = self.device_cache.get(ip) or {}
                if dev:
                    name = self._compute_display_locked(dev)[1]
                    u["name"] = name
                    device_type = dev.device_type or cached.get("device_type") or "unknown"
                    active_conns = int(dev.active_conns)
                    last_seen = dev.last_seen
                    if dev.status == "Engelli":
                        conn_state = "blocked"
                    elif dev.active_conns > 0 or (dev.last_seen_ts > 0 and (now_mono - dev.last_seen_ts) < 300):
                        conn_state = "online"
                    else:
                        conn_state = "offline"
                else:
                    cached_name = cached.get("resolved_name") or cached.get("brand_name") or ""
                    name = self.custom_names.get(ip) or u.get("name") or cached_name or "Bilinmeyen cihaz"
                    device_type = cached.get("device_type") or "unknown"
                    active_conns = 0
                    last_seen = ""
                    conn_state = "offline"
                for k in keys:
                    overall_day_map[k] += int(days.get(k, 0))
                row = {
                    "ip": ip, "name": name,
                    "device_type": device_type,
                    "state": conn_state,
                    "is_online": conn_state == "online",
                    "active_conns": active_conns,
                    "last_seen": last_seen,
                    "today": days.get(today.isoformat(), 0),
                    "week": sum(days.get(k, 0) for k in week_keys),
                    "month": sum(v for k, v in days.items() if k.startswith(month_prefix)),
                    "total": u.get("total", sum(days.values())),
                    "days": [{"date": k, "bytes": days.get(k, 0)} for k in keys],
                }
                for key in totals:
                    totals[key] += row[key]
                rows.append(row)
        grand = totals["total"]
        for r in rows:
            r["share_pct"] = round((r["total"] * 100.0) / grand, 1) if grand > 0 else 0.0
        rows.sort(key=lambda r: (0 if r["is_online"] else 1, -r["total"]))
        overall_days = [{"date": k, "bytes": overall_day_map[k]} for k in keys]
        return {"totals": totals, "overall_days": overall_days, "devices": rows}

    def clear_usage(self):
        with self.lock:
            self.usage_stats = {}
            for dev in self.devices.values():
                dev.daily_bytes = 0
                dev.monthly_bytes = 0
            self.logs.clear()
            self.history.clear()
        self.storage.save_usage({})

    def save_usage(self):
        with self.lock:
            snapshot = json.loads(json.dumps({k: v for k, v in self.usage_stats.items() if not self.is_self_ip(k)}))
        self.storage.save_usage(snapshot)
