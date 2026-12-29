"""Cihaz ayarları için tek seferlik hazır değerler."""
from ipaddress import IPv4Address

PROFILES = {"standard": (0, 0), "guest": (10, 2), "saving": (5, 1), "tv": (25, 10)}


def apply_profile(engine, ip, profile):
    ip = str(IPv4Address(ip))
    if profile not in PROFILES:
        raise ValueError("Bilinmeyen profil")
    speed, daily = PROFILES[profile]
    mac = engine.stats.get_mac(ip)
    old = engine.controls.get_quota(ip, mac)
    previous = engine.limiter.get_device_limit(ip)
    engine.limiter.set_device_limit(ip, speed)
    engine.controls.set_quota(ip, daily, old["monthly_gb"], mac)
    try:
        engine.save_settings()
    except OSError:
        engine.limiter.set_device_limit(ip, previous)
        engine.controls.set_quota(ip, old["daily_gb"], old["monthly_gb"], mac)
        raise
