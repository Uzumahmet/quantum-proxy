"""Opt-in IPv4 TCP routing. Never change Windows route tables."""
import asyncio
import ipaddress
import itertools
import json
import re
import socket
import threading
import time
import weakref
from collections import Counter

from system.shell import run_hidden

SCAN = """
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new()
$routes = Get-NetRoute -AddressFamily IPv4 | Where-Object InterfaceAlias -ne 'QuantumApps'
$physical = @(Get-NetAdapter -Physical | Where-Object Status -eq Up)
$defaults = @($routes | Where-Object DestinationPrefix -eq '0.0.0.0/0')
if ($routes.DestinationPrefix -contains '0.0.0.0/1' -or
    $routes.DestinationPrefix -contains '128.0.0.0/1' -or
    @($defaults | Where-Object {$_.ifIndex -notin $physical.ifIndex}).Count) { 'vpn'; exit }
$rows = @(foreach ($a in $physical) {
 if ($a.ifIndex -notin $defaults.ifIndex) { continue }
 $addr = Get-NetIPAddress -InterfaceIndex $a.ifIndex -AddressFamily IPv4 |
   Where-Object { $_.AddressState -eq 'Preferred' -and !$_.SkipAsSource } | Select-Object -First 1
 if ($addr) { [pscustomobject]@{name=$a.Name; type=[int]$a.InterfaceType; index=[int]$a.ifIndex; ip=$addr.IPAddress; id=$a.InterfaceGuid.ToString()} }
})
ConvertTo-Json -InputObject $rows -Compress
"""


def local_app(peer, endpoint):
    try:
        import psutil
    except ImportError:
        raise OSError("Uygulama eşleştirmesi için psutil gerekli")
    try:
        for c in psutil.net_connections(kind="tcp4"):
            if c.laddr == peer and c.raddr == endpoint and c.pid:
                return psutil.Process(c.pid).name().lower()
    except (psutil.Error, OSError):
        pass
    return ""


def validate(config):
    if not isinstance(config, dict):
        raise ValueError("Geçersiz profil")
    mode = config.get("mode", "off")
    if mode not in ("off", "auto", "wifi", "ethernet"):
        raise ValueError("Geçersiz mod")
    result = {"mode": mode}
    for kind in ("apps", "devices", "domains"):
        entries = config.get(kind, {})
        if not isinstance(entries, dict) or len(entries) > 200:
            raise ValueError("Liste geçersiz veya çok uzun")
        result[kind] = {}
        for key, line in entries.items():
            key = str(key).strip().lower().rstrip(".")
            if not key or line not in ("wifi", "ethernet", "auto"):
                raise ValueError("Hat veya hedef geçersiz")
            if kind == "devices":
                ipaddress.IPv4Address(key)
            if kind == "apps" and not re.fullmatch(r"[\w .()-]+\.exe", key):
                raise ValueError("Uygulama adını .exe ile yazın")
            if kind == "domains" and not re.fullmatch(r"[a-z0-9.-]+", key):
                raise ValueError("Yalnızca alan adı girin")
            result[kind][key] = line
    return result


class Router:
    def __init__(self, config):
        self.config = validate(config)
        self.names = {}
        self.lines = {}
        self.updated = 0
        self.status = "Henüz taranmadı"
        self.vpn = False
        self.virtual = False
        self.scan_lock = threading.Lock()
        self.latency = {}
        self.failed_at = {}
        self.load = Counter()
        self.counts = Counter()
        self.last = ""
        self.turn = itertools.count()
        self.lock = threading.Lock()
        self.writers = weakref.WeakKeyDictionary()

    def suspend(self, active, close=False):
        with self.lock:
            self.vpn = active
            if active or close:
                for writer, loop in list(self.writers.items()):
                    if not loop.is_closed():
                        loop.call_soon_threadsafe(writer.close)

    def refresh(self):
        with self.scan_lock:
            self._refresh()

    def _refresh(self):
        raw = run_hidden(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SCAN], timeout=8).strip()
        lines, names = {}, {}
        try:
            seen = set()
            for row in json.loads(raw.lstrip("\ufeff")):
                name = row["name"]
                key = {71: "wifi", 6: "ethernet"}.get(row["type"])
                ip = ipaddress.IPv4Address(row["ip"])
                if key and row["id"] not in seen and not ip.is_link_local and not ip.is_loopback:
                    seen.add(row["id"])
                    if key in lines:
                        raise ValueError("Aynı türde birden fazla bağlantı")
                    names[key] = name
                    lines[key] = str(ip)
            status = "Varsayılan rota bulundu" if lines else "Uygun çıkış bulunamadı"
        except (ValueError, KeyError, TypeError):
            lines = {}
            status = "VPN veya sanal rota algılandı" if raw == "vpn" else "Adaptörler okunamadı"
        self.names = names if lines else {}
        self.lines, self.updated, self.status = lines, time.monotonic(), status
        self.virtual = raw == "vpn"
        if self.virtual:
            self.suspend(self.vpn, close=True)

    def snapshot(self):
        return dict(config=self.config, names=self.names, lines=self.lines, status=self.status,
                    counts=dict(self.counts), latency=dict(self.latency), last=self.last, vpn=self.vpn or self.virtual)

    def choice(self, host, client, app):
        cfg = self.config
        if app in cfg["apps"]:
            return cfg["apps"][app], "Uygulama"
        parts = host.lower().rstrip(".").split(".")
        for i in range(len(parts)):
            suffix = ".".join(parts[i:])
            if suffix in cfg["domains"]:
                return cfg["domains"][suffix], "Alan adı"
        policy = self.account_policy(client) if getattr(self,"account_policy",None) else None
        if policy and policy[1].get("route","default") != "default":
            return policy[1]["route"], "Hesap"
        if client in cfg["devices"]:
            return cfg["devices"][client], "Cihaz"
        return cfg["mode"], "Genel"

    async def connect(self, engine, host, port, client, writer):
        if self.config["mode"] == "off" or self.vpn or self.virtual or engine.vpn_killswitch or engine._vpn_blocked:
            return None
        loop = asyncio.get_running_loop()
        app = ""
        if client == "127.0.0.1" and writer and self.config["apps"]:
            app = await asyncio.to_thread(local_app, writer.get_extra_info("peername"), writer.get_extra_info("sockname"))
        mode, reason = self.choice(host, client, app)
        lines = self.lines if time.monotonic() - self.updated < 25 else {}
        keys = list(lines) if mode == "auto" else [mode]
        if not keys or keys[0] not in lines:
            raise OSError("Seçilen çıkış kullanılamıyor")
        if len(keys) > 1 and next(self.turn) % 2:
            keys.reverse()
        if mode == "auto":
            now = time.monotonic()

            def score(k):
                penalty = 10000 if now - self.failed_at.get(k, -100) < 10 else 0
                return penalty + self.load[k] * 100 + self.latency.get(k, 0) // 50

            if sum(self.counts.values()) % 12 != 11:
                keys.sort(key=score)
        addresses = await engine.dns_cache.resolve(loop, host, port, socket.AF_INET)
        if not addresses or any(f != socket.AF_INET or not ipaddress.ip_address(ip).is_global for f, ip in addresses):
            raise OSError("Hat seçimi yalnızca genel IPv4 hedefleri içindir")
        for _, target in addresses[:3]:
            for key in keys:
                if self.vpn or self.virtual or engine.vpn_killswitch or engine._vpn_blocked:
                    raise OSError("VPN durumu değişti")
                start = time.monotonic()
                self.load[key] += 1
                try:
                    reader, remote = await asyncio.wait_for(
                        asyncio.open_connection(target, port, family=socket.AF_INET,
                                                local_addr=(lines[key], 0)), 3)
                except OSError:
                    self.failed_at[key] = time.monotonic()
                    continue
                finally:
                    self.load[key] -= 1
                elapsed = (time.monotonic()-start)*1000
                self.latency[key] = round(0.75*self.latency.get(key,elapsed)+0.25*elapsed)
                self.failed_at.pop(key,None)
                with self.lock:
                    if self.vpn or self.virtual or engine.vpn_killswitch or engine._vpn_blocked:
                        remote.close()
                        raise OSError("VPN durumu değişti")
                    self.writers[remote] = loop
                self.last = reason + " · " + ("Wi-Fi" if key == "wifi" else "Ethernet")
                self.counts[key] += 1
                return reader, remote
        engine.dns_cache.invalidate(host)
        raise OSError("Hat bağlantısı kurulamadı")
