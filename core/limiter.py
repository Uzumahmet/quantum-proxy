# -*- coding: utf-8 -*-
"""Cihaz başına bant genişliği hız sınırlayıcı (async token kovası)."""

import asyncio
import time


class AsyncRateLimiter:
    """Belirli bir Mbps üst sınırına göre veri akışını yumuşak biçimde sınırlar."""

    def __init__(self):
        self._tokens: float = 0.0
        self._last_time: float = time.monotonic()

    async def consume(self, num_bytes: int, limit_mbps: float):
        """Aktarılan bayt sayısını düşer; sınır aşılırsa gerekli süre kadar bekler."""
        if limit_mbps <= 0 or num_bytes <= 0:
            return
        rate_bps = (limit_mbps * 1_000_000.0) / 8.0
        now = time.monotonic()
        elapsed = now - self._last_time
        self._last_time = now
        self._tokens = min(rate_bps, self._tokens + elapsed * rate_bps)
        self._tokens -= num_bytes
        if self._tokens < 0:
            sleep_time = -self._tokens / rate_bps
            if sleep_time > 0.001:
                await asyncio.sleep(min(sleep_time, 1.0))


class LimiterManager:
    """Genel ve cihaz bazlı Mbps hız sınırlarını yönetir."""

    def __init__(self, global_limit: float = 0.0, per_device: dict[str, float] | None = None):
        self.global_limit_mbps: float = max(0.0, float(global_limit))
        self.per_device_limits: dict[str, float] = {
            k: float(v) for k, v in (per_device or {}).items() if float(v) > 0
        }
        self._limiters: dict[str, AsyncRateLimiter] = {}

    def set_global_limit(self, limit_mbps: float):
        self.global_limit_mbps = max(0.0, float(limit_mbps))

    def set_device_limit(self, ip: str, limit_mbps: float):
        if limit_mbps <= 0:
            self.per_device_limits.pop(ip, None)
        else:
            self.per_device_limits[ip] = float(limit_mbps)

    def get_device_limit(self, ip: str) -> float:
        return self.per_device_limits.get(ip, 0.0)

    def get_effective_limit(self, ip: str) -> float:
        if ip in self.per_device_limits:
            return self.per_device_limits[ip]
        return self.global_limit_mbps

    async def throttle(self, ip: str, num_bytes: int):
        """Cihaz için etkin hız sınırı varsa akışı yavaşlatır."""
        if getattr(self,"account_policy",None):
            policy = self.account_policy(ip,num_bytes)
            if policy and policy[1].get("speed"):
                limiter = self._limiters.setdefault("user-"+policy[0],AsyncRateLimiter())
                await limiter.consume(num_bytes,policy[1]["speed"])
        limit = self.get_effective_limit(ip)
        if limit > 0:
            limiter = self._limiters.setdefault(ip, AsyncRateLimiter())
            await limiter.consume(num_bytes, limit)
