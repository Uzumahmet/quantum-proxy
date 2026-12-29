# -*- coding: utf-8 -*-
"""Tamamen yerel komutlarla TTL, IPv6 Hop Limit, VPN ve IPv6 çıkış sızıntı kontrolü yapar."""

import re

from system.shell import run_hidden

_TTL_PATTERN = re.compile(
    r"(?:Default Hop Limit|Varsay[ıi]lan Atlama S[ıi]n[ıi]r[ıi]|Hop Limit).*?:\s*(\d+)",
    re.IGNORECASE,
)
_VPN_KEYWORDS = (
    "proton",
    "wireguard",
    "wintun",
    "openvpn",
    "tap-windows",
    "nordlynx",
    "mullvad",
    "tailscale",
    "vpn",
)


def _read_hop_limit(proto: str) -> int | None:
    """netsh üzerinden ipv4 veya ipv6 varsayılan hop limit (TTL) değerini okur."""
    out = run_hidden(["netsh", "int", proto, "show", "global"], timeout=3.0)
    match = _TTL_PATTERN.search(out)
    return int(match.group(1)) if match else None


def _clean_vpn_name(raw: str) -> str:
    """Adaptör adındaki gereksiz önekleri temizler."""
    for prefix in ("Unknown adapter ", "Ethernet adapter ", "Bilinmeyen bağdaştırıcı "):
        if raw.startswith(prefix):
            return raw[len(prefix) :].strip()
    return raw.strip()


def _detect_active_vpn() -> tuple[bool, str]:
    """ipconfig /all çıktısında IPv4 almış aktif bir VPN bağdaştırıcısı arar."""
    ipcfg = run_hidden(["ipconfig", "/all"], timeout=3.0)
    adapter, desc, has_ip = "", "", False

    for raw_line in ipcfg.splitlines():
        line = raw_line.rstrip()
        if not line.startswith(" ") and line.endswith(":"):
            if has_ip and _matches_vpn(adapter, desc):
                return True, _clean_vpn_name(adapter or desc)
            adapter, desc, has_ip = line[:-1].strip(), "", False
        elif "Description" in line or "Açıklama" in line:
            desc = line.split(":", 1)[-1].strip()
        elif "IPv4" in line and ":" in line:
            if re.search(r"\d+\.\d+\.\d+\.\d+", line.split(":", 1)[-1]):
                has_ip = True

    if has_ip and _matches_vpn(adapter, desc):
        return True, _clean_vpn_name(adapter or desc)
    return False, ""


def _matches_vpn(adapter: str, desc: str) -> bool:
    if adapter.lower().endswith(" quantumapps"):
        return False
    combined = f"{adapter} {desc}".lower()
    return any(key in combined for key in _VPN_KEYWORDS)


def detect_active_vpn() -> tuple[bool, str]:
    """ipconfig /all çıktısında IPv4 almış aktif bir VPN (TAP/Wintun/OpenVPN/WireGuard) bağdaştırıcısı arar."""
    return _detect_active_vpn()


def check_ttl_and_leaks() -> dict:
    """Yerel TTL, IPv6 Hop Limit, aktif VPN ve IPv6 çıkış rotası denetimini çalıştırır."""
    v4_ttl = _read_hop_limit("ipv4")
    v6_ttl = _read_hop_limit("ipv6")
    vpn_active, vpn_name = _detect_active_vpn()
    ipv6_exit = "::/0" in run_hidden(["netsh", "int", "ipv6", "show", "route"], timeout=3.0)

    warnings: list[str] = []
    if v4_ttl != 65:
        warnings.append(
            f"IPv4 TTL 65 değil ({v4_ttl}). Düzeltme: netsh int ipv4 set global defaultcurhoplimit=65"
        )
    if v6_ttl != 65:
        warnings.append(
            f"IPv6 Hop Limit 65 değil ({v6_ttl}). Düzeltme: netsh int ipv6 set global defaultcurhoplimit=65"
        )
    if not vpn_active:
        warnings.append("Aktif VPN bağdaştırıcısı algılanmadı.")
    if ipv6_exit:
        warnings.append("IPv6 varsayılan çıkış rotası (::/0) aktif — Sadece IPv4 seçeneği önerilir.")

    return {
        "ipv4_ttl": v4_ttl,
        "ipv6_ttl": v6_ttl,
        "vpn_active": vpn_active,
        "vpn_name": vpn_name,
        "ipv6_exit": ipv6_exit,
        "warnings": warnings,
    }
