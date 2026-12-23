# -*- coding: utf-8 -*-
"""Cihaz bazlı günlük/aylık veri kotası (GB), geçici duraklatma ve sessiz saat zamanlaması."""

import datetime
import re
import threading
import time

BYTES_PER_GB = 1024 * 1024 * 1024
_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def parse_hhmm(val: str) -> tuple[int, int] | None:
    """'HH:MM' saat dizesini (saat, dakika) ikilisine çevirir."""
    m = _HHMM_RE.match(str(val or "").strip())
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def is_in_time_window(start_hhmm: str, end_hhmm: str, now_dt: datetime.datetime | None = None) -> bool:
    """Şu anki saatin başlangıç-bitiş aralığında (gece yarısını aşanlar dahil) olup olmadığını döner."""
    s = parse_hhmm(start_hhmm)
    e = parse_hhmm(end_hhmm)
    if not s or not e or s == e:
        return False
    dt = now_dt or datetime.datetime.now()
    cur = dt.hour * 60 + dt.minute
    s_min = s[0] * 60 + s[1]
    e_min = e[0] * 60 + e[1]
    if s_min < e_min:
        return s_min <= cur < e_min
    return cur >= s_min or cur < e_min


class DeviceControlManager:
    """Her cihaz (MAC veya IP) için veri kotası, geçici duraklatma ve zamanlama kurallarını yönetir."""

    def __init__(self, quotas: dict | None = None, schedules: dict | None = None):
        self.lock = threading.Lock()
        self.quotas: dict[str, dict] = {}
        self.schedules: dict[str, dict] = {}
        self.paused_until: dict[str, float] = {}
        self._notified_quota: set[str] = set()
        self.load_from_settings(quotas or {}, schedules or {})

    def load_from_settings(self, quotas: dict, schedules: dict):
        with self.lock:
            self.quotas = {}
            if isinstance(quotas, dict):
                for k, v in quotas.items():
                    if isinstance(v, dict):
                        dg = max(0.0, float(v.get("daily_gb", 0.0) or 0.0))
                        mg = max(0.0, float(v.get("monthly_gb", 0.0) or 0.0))
                        if dg > 0 or mg > 0:
                            self.quotas[str(k)] = {"daily_gb": round(dg, 3), "monthly_gb": round(mg, 3)}
            self.schedules = {}
            if isinstance(schedules, dict):
                for k, v in schedules.items():
                    if isinstance(v, dict):
                        st = str(v.get("start", "23:00"))
                        en = str(v.get("end", "07:00"))
                        if parse_hhmm(st) and parse_hhmm(en):
                            self.schedules[str(k)] = {
                                "enabled": bool(v.get("enabled", False)),
                                "start": st,
                                "end": en,
                            }

    def export_settings(self) -> tuple[dict, dict]:
        with self.lock:
            return (
                {k: dict(v) for k, v in self.quotas.items()},
                {k: dict(v) for k, v in self.schedules.items()},
            )

    def _lookup_locked(self, mapping: dict, ip: str, mac: str = ""):
        if mac and mac in mapping:
            return mapping[mac]
        if ip in mapping:
            return mapping[ip]
        return None

    def set_quota(self, ip: str, daily_gb: float, monthly_gb: float, mac: str = ""):
        dg = max(0.0, round(float(daily_gb or 0.0), 3))
        mg = max(0.0, round(float(monthly_gb or 0.0), 3))
        key = mac or ip
        with self.lock:
            if dg <= 0 and mg <= 0:
                self.quotas.pop(key, None)
                self.quotas.pop(ip, None)
            else:
                self.quotas[key] = {"daily_gb": dg, "monthly_gb": mg}
                if mac:
                    self.quotas.pop(ip, None)
            self._notified_quota.discard(ip)
            if mac:
                self._notified_quota.discard(mac)

    def get_quota(self, ip: str, mac: str = "") -> dict:
        with self.lock:
            q = self._lookup_locked(self.quotas, ip, mac)
            return dict(q) if q else {"daily_gb": 0.0, "monthly_gb": 0.0}

    def evaluate_quota(self, ip: str, daily_bytes: int, monthly_bytes: int, mac: str = "") -> dict:
        q = self.get_quota(ip, mac)
        dg = q["daily_gb"]
        mg = q["monthly_gb"]
        d_pct = round((daily_bytes / (dg * BYTES_PER_GB)) * 100.0, 1) if dg > 0 else 0.0
        m_pct = round((monthly_bytes / (mg * BYTES_PER_GB)) * 100.0, 1) if mg > 0 else 0.0
        exceeded = False
        reason = ""
        if dg > 0 and daily_bytes >= dg * BYTES_PER_GB:
            exceeded = True
            reason = f"Günlük kota ({dg:g} GB) doldu"
        elif mg > 0 and monthly_bytes >= mg * BYTES_PER_GB:
            exceeded = True
            reason = f"Aylık kota ({mg:g} GB) doldu"
        warning = (not exceeded) and (d_pct >= 80.0 or m_pct >= 80.0)
        return {
            "daily_gb": dg,
            "monthly_gb": mg,
            "daily_pct": min(999.0, d_pct),
            "monthly_pct": min(999.0, m_pct),
            "exceeded": exceeded,
            "warning": warning,
            "reason": reason,
        }

    def mark_quota_notified(self, ip: str, mac: str = "") -> bool:
        """Kota aşımı bildirimi daha önce gönderilmediyse True döner ve işaretler."""
        key = mac or ip
        with self.lock:
            if key in self._notified_quota:
                return False
            self._notified_quota.add(key)
            return True

    def pause_device(self, ip: str, minutes: float, mac: str = "") -> int:
        """Cihazı belirtilen dakika boyunca duraklatır (<=0 ise duraklatmayı kaldırır)."""
        mins = float(minutes or 0.0)
        key = mac or ip
        with self.lock:
            if mins <= 0:
                self.paused_until.pop(key, None)
                self.paused_until.pop(ip, None)
                return 0
            until = time.time() + mins * 60.0
            self.paused_until[key] = until
            if mac:
                self.paused_until.pop(ip, None)
            return int(mins * 60)

    def set_schedule(self, ip: str, enabled: bool, start_hhmm: str, end_hhmm: str, mac: str = "") -> tuple[bool, str]:
        if enabled and (not parse_hhmm(start_hhmm) or not parse_hhmm(end_hhmm)):
            return False, "Saat biçimi SS:DD olmalıdır (ör. 23:00 - 07:00)."
        if enabled and start_hhmm.strip() == end_hhmm.strip():
            return False, "Başlangıç ve bitiş saati aynı olamaz."
        key = mac or ip
        with self.lock:
            if not enabled:
                self.schedules.pop(key, None)
                self.schedules.pop(ip, None)
            else:
                self.schedules[key] = {
                    "enabled": True,
                    "start": start_hhmm.strip(),
                    "end": end_hhmm.strip(),
                }
                if mac:
                    self.schedules.pop(ip, None)
        return True, "Zamanlama kaydedildi." if enabled else "Zamanlama kaldırıldı."

    def get_schedule(self, ip: str, mac: str = "") -> dict:
        with self.lock:
            sc = self._lookup_locked(self.schedules, ip, mac)
            return dict(sc) if sc else {"enabled": False, "start": "23:00", "end": "07:00"}

    def check_pause_state(
        self,
        ip: str,
        mac: str = "",
        now_ts: float | None = None,
        now_dt: datetime.datetime | None = None,
    ) -> dict:
        """Geçici duraklatma veya sessiz saat durumunu döner."""
        now = time.time() if now_ts is None else now_ts
        with self.lock:
            until = self._lookup_locked(self.paused_until, ip, mac)
            if until is not None:
                rem = int(until - now)
                if rem > 0:
                    return {"paused": True, "remaining_sec": rem, "reason": "Geçici olarak duraklatıldı", "by_schedule": False}
                self.paused_until.pop(ip, None)
                if mac:
                    self.paused_until.pop(mac, None)
            sc = self._lookup_locked(self.schedules, ip, mac)
        if sc and sc.get("enabled") and is_in_time_window(sc["start"], sc["end"], now_dt=now_dt):
            return {
                "paused": True,
                "remaining_sec": 0,
                "reason": f"Sessiz saat ({sc['start']}–{sc['end']})",
                "by_schedule": True,
            }
        return {"paused": False, "remaining_sec": 0, "reason": "", "by_schedule": False}
