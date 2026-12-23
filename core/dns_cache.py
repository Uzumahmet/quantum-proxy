# -*- coding: utf-8 -*-
"""Yerel bellek içi DNS önbelleği: kısa TTL ile tekrarlı sistem DNS sorgularını hızlandırır."""

import ipaddress
import socket
import threading
import time


class DNSCache:
    """İş parçacığı güvenli, TTL tabanlı yerel DNS önbelleği (VPN geçişinde temizlenebilir)."""

    def __init__(self, ttl: float = 60.0, max_entries: int = 2048, enabled: bool = True):
        self.ttl = max(5.0, float(ttl))
        self.max_entries = max(64, int(max_entries))
        self.enabled = bool(enabled)
        self._lock = threading.Lock()
        self._entries: dict[tuple[str, int], tuple[float, list[tuple[int, str]]]] = {}
        self.hits: int = 0
        self.misses: int = 0

    def configure(self, enabled: bool | None = None, ttl: float | None = None):
        """Önbellek açık/kapalı durumunu veya TTL süresini günceller."""
        with self._lock:
            if enabled is not None:
                self.enabled = bool(enabled)
                if not self.enabled:
                    self._entries.clear()
            if ttl is not None:
                self.ttl = max(5.0, min(600.0, float(ttl)))

    def clear(self):
        """Tüm önbelleği temizler (ör. VPN bağlandığında veya kesildiğinde)."""
        with self._lock:
            self._entries.clear()

    def invalidate(self, host: str):
        """Tek bir alan adının IPv4/IPv6/genel kayıtlarını önbellekten düşürür."""
        clean = (host or "").strip().lower().rstrip(".")
        with self._lock:
            for fam in (0, socket.AF_INET, socket.AF_INET6):
                self._entries.pop((clean, fam), None)

    def get_cached(self, host: str, family: int) -> list[tuple[int, str]] | None:
        """Geçerli önbellek kaydı varsa adres listesini döner, yoksa None."""
        if not self.enabled:
            return None
        key = ((host or "").strip().lower().rstrip("."), int(family))
        now = time.monotonic()
        with self._lock:
            item = self._entries.get(key)
            if item is None:
                return None
            exp, addrs = item
            if now >= exp:
                self._entries.pop(key, None)
                return None
            self.hits += 1
            return list(addrs)

    def put(self, host: str, family: int, addrs: list[tuple[int, str]]):
        """Çözümlenmiş adres listesini TTL süresiyle önbelleğe yazar."""
        if not self.enabled or not addrs:
            return
        key = ((host or "").strip().lower().rstrip("."), int(family))
        now = time.monotonic()
        with self._lock:
            if len(self._entries) >= self.max_entries:
                expired = [k for k, (exp, _) in self._entries.items() if now >= exp]
                for k in expired:
                    self._entries.pop(k, None)
                if len(self._entries) >= self.max_entries:
                    oldest_key = min(self._entries.items(), key=lambda kv: kv[1][0])[0]
                    self._entries.pop(oldest_key, None)
            self._entries[key] = (now + self.ttl, list(addrs))

    async def resolve(self, loop, host: str, port: int, family: int = 0) -> list[tuple[int, str]]:
        """Alan adını önbellekten veya sistem çözümleyicisinden (getaddrinfo) çözer."""
        clean = (host or "").strip().strip("[]")
        try:
            ip_obj = ipaddress.ip_address(clean)
            fam = socket.AF_INET6 if isinstance(ip_obj, ipaddress.IPv6Address) else socket.AF_INET
            return [(fam, str(ip_obj))]
        except ValueError:
            pass

        cached = self.get_cached(clean, family)
        if cached:
            return cached

        with self._lock:
            self.misses += 1

        infos = await loop.getaddrinfo(clean, port, family=family, type=socket.SOCK_STREAM)
        seen: set[tuple[int, str]] = set()
        ordered: list[tuple[int, str]] = []
        for fam, _, _, _, sockaddr in infos:
            ip_s = str(sockaddr[0])
            pair = (int(fam), ip_s)
            if pair not in seen:
                seen.add(pair)
                ordered.append(pair)

        # Dual-stack ortamında IPv4 ve IPv6 adreslerini dönüşümlü sırala (Happy Eyeballs için)
        if family == 0 and len(ordered) > 1:
            v4 = [p for p in ordered if p[0] == socket.AF_INET]
            v6 = [p for p in ordered if p[0] == socket.AF_INET6]
            interleaved: list[tuple[int, str]] = []
            for idx in range(max(len(v4), len(v6))):
                if idx < len(v4):
                    interleaved.append(v4[idx])
                if idx < len(v6):
                    interleaved.append(v6[idx])
            ordered = interleaved

        if ordered:
            self.put(clean, family, ordered)
        return ordered

    def get_stats(self) -> dict:
        now = time.monotonic()
        with self._lock:
            active = sum(1 for exp, _ in self._entries.values() if now < exp)
            return {
                "enabled": self.enabled,
                "ttl": int(self.ttl),
                "entries": active,
                "hits": self.hits,
                "misses": self.misses,
            }
