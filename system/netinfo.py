# -*- coding: utf-8 -*-
"""Windows Mobil Etkin Nokta adaptörü algılama, cihaz adı çözümleme, statik IP önerisi ve tanılama."""

import ipaddress
import re
import socket

from system.leakcheck import check_ttl_and_leaks
from system.shell import run_hidden

_ADAPTER_PREFIXES = (
    "Wireless LAN adapter ",
    "Ethernet adapter ",
    "Unknown adapter ",
    "Kablosuz LAN bağdaştırıcısı ",
    "Ethernet bağdaştırıcısı ",
    "Bilinmeyen bağdaştırıcı ",
)
_ARP_LINE_RE = re.compile(r"^\s*(\d+\.\d+\.\d+\.\d+)\s+([0-9a-fA-F]{2}(?:-[0-9a-fA-F]{2}){5})\s+(\S+)")


def _clean_adapter_name(raw_header: str) -> str:
    name = raw_header[:-1].strip()
    for prefix in _ADAPTER_PREFIXES:
        if name.startswith(prefix):
            return name[len(prefix) :].strip()
    return name


def _parse_ipconfig_adapters() -> list[dict]:
    """ipconfig /all çıktısından tüm adaptörlerin ad, açıklama, IPv4 ve maske bilgilerini okur."""
    blocks: list[dict] = []
    cur: dict | None = None

    for raw_line in run_hidden(["ipconfig", "/all"], timeout=3.0).splitlines():
        line = raw_line.rstrip()
        if not line:
            continue
        if not line.startswith(" ") and line.endswith(":"):
            if cur:
                blocks.append(cur)
            cur = {"name": _clean_adapter_name(line), "desc": "", "ip": "", "mask": "255.255.255.0"}
            continue
        if cur is None or ":" not in line:
            continue
        key, val = line.split(":", 1)
        val = re.sub(r"\(.*?\)", "", val).strip()
        low_k = key.lower()
        if "description" in low_k or "açıklama" in low_k:
            cur["desc"] = val
        elif "ipv4" in low_k and not cur["ip"]:
            try:
                ip_obj = ipaddress.ip_address(val)
                if isinstance(ip_obj, ipaddress.IPv4Address) and not ip_obj.is_link_local:
                    cur["ip"] = val
            except ValueError:
                pass
        elif "subnet mask" in low_k or "alt ağ maskesi" in low_k:
            cur["mask"] = val
    if cur:
        blocks.append(cur)
    return blocks


def _interface_is_connected(iface_name: str) -> bool:
    """netsh üzerinden adaptörün 'connected' / 'bağlı' durumda olup olmadığını kontrol eder."""
    out = run_hidden(["netsh", "int", "ipv4", "show", "interfaces"], timeout=3.0)
    target = iface_name.lower()
    for line in out.splitlines():
        low = line.lower()
        if target and target in low:
            if "disconnected" in low or "bağlı değil" in low:
                return False
            if "connected" in low or "bağlı" in low:
                return True
    return True


def _build_hotspot_info(adapter: dict) -> dict:
    ip_str = adapter["ip"]
    mask = adapter.get("mask") or "255.255.255.0"
    try:
        net = ipaddress.IPv4Interface(f"{ip_str}/{mask}").network
        subnet = str(net)
    except ValueError:
        subnet = str(ipaddress.IPv4Interface(f"{ip_str}/24").network)
    is_up = _interface_is_connected(adapter["name"])
    return {
        "name": adapter["name"],
        "ip": ip_str,
        "subnet": subnet,
        "status": "açık" if is_up else "kapalı",
    }


def hotspot_adaptoru() -> dict:
    """
    Windows Mobil Etkin Nokta adaptörünü dinamik olarak bulur:
    1) Açıklaması 'Wi-Fi Direct Virtual' içeren veya adı 'Local Area Connection*' / 'Yerel Ağ Bağlantısı*' olup IPv4'ü olan.
    2) Yedek: IPv4 adresi 192.168.137.x olan adaptör.
    Döner: {"name": ..., "ip": ..., "subnet": ".../24", "status": "açık"|"kapalı"}
    """
    blocks = _parse_ipconfig_adapters()
    # 1. Öncelik: Wi-Fi Direct Virtual veya Local Area Connection* / Yerel Ağ Bağlantısı*
    for b in blocks:
        if not b["ip"]:
            continue
        name_low = b["name"].lower()
        desc_low = b["desc"].lower()
        is_direct = "wi-fi direct virtual" in desc_low or "wifi direct virtual" in desc_low
        is_lac = name_low.startswith("local area connection*") or name_low.startswith("yerel ağ bağlantısı*")
        if is_direct or is_lac:
            return _build_hotspot_info(b)

    # 2. Yedek: 192.168.137.x
    for b in blocks:
        if b["ip"].startswith("192.168.137."):
            return _build_hotspot_info(b)

    return {"name": "", "ip": "", "subnet": "", "status": "kapalı"}


def hotspot_durumu() -> str:
    """Mobil etkin nokta durumunu 'açık' veya 'kapalı' olarak döner."""
    return hotspot_adaptoru()["status"]


def get_arp_mac_map() -> dict[str, str]:
    """Yerel arp -a çıktısından {ip: AA-BB-CC-DD-EE-FF} MAC eşlemesini döner (dış istek yok)."""
    mapping: dict[str, str] = {}
    for line in run_hidden(["arp", "-a"], timeout=2.5).splitlines():
        m = _ARP_LINE_RE.match(line)
        if not m:
            continue
        ip_str, mac_str = m.group(1), m.group(2).upper()
        if not ip_str.endswith(".255") and mac_str != "FF-FF-FF-FF-FF-FF":
            mapping[ip_str] = mac_str
    return mapping


def get_arp_ips_in_subnet(subnet_str: str) -> list[str]:
    """arp -a çıktısında verilen hotspot alt ağındaki dinamik istemci IP'lerini döner."""
    if not subnet_str:
        return []
    try:
        net = ipaddress.ip_network(subnet_str, strict=False)
    except ValueError:
        return []

    found: list[str] = []
    seen: set[str] = set()
    for line in run_hidden(["arp", "-a"], timeout=2.5).splitlines():
        m = _ARP_LINE_RE.match(line)
        if not m:
            continue
        ip_str, kind = m.group(1), m.group(3).lower()
        if ip_str in seen or ip_str.endswith(".255") or ip_str.endswith(".1"):
            continue
        if "dynamic" not in kind and "dinamik" not in kind:
            continue
        try:
            if ipaddress.ip_address(ip_str) in net:
                seen.add(ip_str)
                found.append(ip_str)
        except ValueError:
            pass
    return sorted(found)


def suggest_static_client_ip(subnet_str: str, busy_ips: set[str], start_host: int = 50) -> tuple[str, int]:
    """
    Hotspot alt ağında (.50 - .250 arası) ARP ve bağlı cihazlarla çakışmayan boş IP önerir.
    Döner: (onerilen_ip, sonraki_baslangic_okteti)
    """
    try:
        net = ipaddress.IPv4Network(subnet_str or "192.168.137.0/24", strict=False)
    except ValueError:
        net = ipaddress.IPv4Network("192.168.137.0/24")

    prefix = ".".join(str(net.network_address).split(".")[:3])
    used = set(busy_ips) | set(get_arp_ips_in_subnet(str(net)))
    order = list(range(max(50, min(250, start_host)), 251)) + list(range(50, max(50, min(250, start_host))))
    for oct_val in order:
        cand = f"{prefix}.{oct_val}"
        if cand not in used:
            nxt = oct_val + 1 if oct_val < 250 else 50
            return cand, nxt
    return f"{prefix}.50", 51


def resolve_device_name(ip: str) -> str:
    """DHCP/NetBIOS (nbtstat) veya ters DNS/mDNS ile gerçek cihaz adını bulur; bulamazsa 'Bilinmeyen cihaz'."""
    if ip == "127.0.0.1":
        return "Bu bilgisayar (test)"

    try:
        host, _, _ = socket.gethostbyaddr(ip)
        if host and host != ip:
            return host.split(".")[0]
    except Exception:
        pass

    out = run_hidden(["nbtstat", "-A", ip], timeout=2.0)
    for line in out.splitlines():
        if "<00>" in line and ("UNIQUE" in line.upper() or "BENZERS" in line.upper()):
            parts = line.split()
            if parts:
                return parts[0].strip()

    return "Bilinmeyen cihaz"


def check_firewall_rules_exist() -> bool:
    """Windows Güvenlik Duvarı'nda QuantumProxy_HTTP ve QuantumProxy_SOCKS5 kurallarını kontrol eder."""
    out_h = run_hidden(["netsh", "advfirewall", "firewall", "show", "rule", "name=QuantumProxy_HTTP"], timeout=2.5)
    out_s = run_hidden(["netsh", "advfirewall", "firewall", "show", "rule", "name=QuantumProxy_SOCKS5"], timeout=2.5)
    if ("QuantumProxy_HTTP" in out_h) and ("QuantumProxy_SOCKS5" in out_s):
        return True
    old_h = run_hidden(["netsh", "advfirewall", "firewall", "show", "rule", "name=YerelProxy_HTTP"], timeout=2.0)
    old_s = run_hidden(["netsh", "advfirewall", "firewall", "show", "rule", "name=YerelProxy_SOCKS5"], timeout=2.0)
    return ("YerelProxy_HTTP" in old_h) and ("YerelProxy_SOCKS5" in old_s)


def _probe_tcp(ip: str, port: int) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=1.5):
            return True
    except OSError:
        return False


def run_diagnostics(engine, hs: dict) -> dict:
    """5 adımlı yerel bağlantı tanılamasını çalıştırır ve tek önerilen adımı döner."""
    steps: list[tuple[bool, str]] = []
    hs_ok = hs.get("status") == "açık" and bool(hs.get("ip"))
    hs_ip = hs.get("ip", "")

    if hs_ok:
        steps.append((True, f"Mobil etkin nokta açık: {hs['name']} ({hs_ip})"))
    else:
        steps.append((False, "Mobil etkin nokta kapalı veya IP adresi alınamadı."))

    leaks = check_ttl_and_leaks()
    if leaks["vpn_active"]:
        steps.append((True, f"VPN aktif ({leaks['vpn_name']}). VPN açıkken cihazlarda otomatik adres sorunu olabilir, manuel IP ayarını kullan."))
    else:
        steps.append((True, "Aktif VPN bağdaştırıcısı algılanmadı."))

    ports_ok = hs_ok and engine.running and _probe_tcp(hs_ip, engine.http_port) and _probe_tcp(hs_ip, engine.socks_port)
    if ports_ok:
        steps.append((True, f"Proxy portları dinliyor: {hs_ip}:{engine.http_port} (HTTP) ve {engine.socks_port} (SOCKS5)."))
    elif not engine.running:
        steps.append((False, "Proxy şu an durdu konumunda, portlar dinlemiyor."))
    else:
        steps.append((False, f"Proxy portlarına erişilemedi ({hs_ip}:{engine.http_port} / {engine.socks_port})."))

    fw_ok = check_firewall_rules_exist()
    steps.append((fw_ok, "Windows Güvenlik Duvarı izni mevcut." if fw_ok else "Windows Güvenlik Duvarı izni eksik (cihaz bağlantısı engellenebilir)."))

    arp_devs = get_arp_ips_in_subnet(hs.get("subnet", "")) if hs_ok else []
    if arp_devs:
        steps.append((True, f"Hotspot alt ağında {len(arp_devs)} cihaz görünüyor: {', '.join(arp_devs[:4])}."))
    else:
        steps.append((False, "Hotspot alt ağında henüz başka cihaz görünmüyor (cihazı bu hotspot ağına bağla)."))

    # Önerilen tek adım
    if not hs_ok:
        next_step = "Öneri: Windows'ta Ayarlar > Ağ ve internet > Mobil etkin nokta'yı aç."
    elif not engine.running:
        next_step = "Öneri: Üstteki 'Başlat' düğmesine basarak proxy sunucusunu çalıştır."
    elif not fw_ok:
        next_step = "Öneri: Ayarlar > Windows bölümünden 'Güvenlik Duvarı İzni Ekle' düğmesine tıkla."
    elif not arp_devs:
        next_step = "Öneri: Cihazın Wi-Fi ayarından bu bilgisayarın Mobil etkin noktasına bağlan."
    elif leaks["vpn_active"]:
        next_step = "Öneri: Cihaz bağlanamıyorsa VPN açık olduğundan aşağıdaki 'Manuel ağ ayarı' adımlarını uygula."
    else:
        next_step = "Her şey hazır! Cihazın Wi-Fi proxy ayarlarına Ana makine ve 3128 portunu gir."

    return {"steps": steps, "next_step": next_step}



def get_local_ips() -> set[str]:
    """Bu bilgisayarın tüm yerel IPv4 adreslerini (loopback, hotspot, Wi-Fi, VPN...) döner."""
    ips = {"127.0.0.1"}
    try:
        for b in _parse_ipconfig_adapters():
            if b["ip"]:
                ips.add(b["ip"])
    except Exception:
        pass
    try:
        ips.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    return ips
