# -*- coding: utf-8 -*-
"""Canlı alan adı ve çıplak IP izleyici, ana alan adı gruplama, cihaz/genel/grup engelleme ve 30 günlük yerel kayıt."""

import datetime
import ipaddress
import json
import socket
import threading
import time
from pathlib import Path

from core.adblock_listeleri import normalize_domain

RETENTION_SECONDS = 30 * 86400  # 30 günden eski kayıtlar otomatik silinir
_MULTI_PART_TLDS = frozenset({
    "com.tr", "org.tr", "net.tr", "edu.tr", "gov.tr", "bel.tr", "gen.tr", "web.tr",
    "co.uk", "org.uk", "ac.uk", "gov.uk", "com.au", "com.br", "co.jp", "co.kr",
    "com.cn", "co.in", "com.mx", "com.ar", "co.za", "com.ua", "com.tw", "com.hk",
})


def is_ip_literal(host: str) -> bool:
    """Hedefin alan adı değil doğrudan IPv4/IPv6 adresi olup olmadığını döner."""
    clean = (host or "").strip().strip("[]")
    if not clean:
        return False
    try:
        ipaddress.ip_address(clean)
        return True
    except ValueError:
        return False


def extract_root_domain(host: str) -> tuple[str, bool]:
    """Hedefi (ana_alan_adi_veya_ip, ip_mi) olarak gruplar. Örn: v16m.tiktokcdn.com -> ('tiktokcdn.com', False)."""
    clean = (host or "").strip().lower().rstrip(".").strip("[]")
    if not clean:
        return "", False
    if is_ip_literal(clean):
        return clean, True
    parts = [p for p in clean.split(".") if p]
    if len(parts) <= 2:
        return clean, False
    last2 = ".".join(parts[-2:])
    if last2 in _MULTI_PART_TLDS and len(parts) >= 3:
        return ".".join(parts[-3:]), False
    return last2, False


def _host_matches_pattern(clean_host: str, pattern: str, is_ip: bool, include_subdomains: bool = True) -> bool:
    """Alan adı veya çıplak IP'nin engel desenine (alt alan adları dahil) uyup uymadığını kontrol eder."""
    if not clean_host or not pattern:
        return False
    if is_ip or is_ip_literal(pattern):
        return clean_host == pattern
    if clean_host == pattern:
        return True
    return include_subdomains and clean_host.endswith("." + pattern)


def _fmt_ts(ts: float) -> str:
    if not ts:
        return "-"
    dt = datetime.datetime.fromtimestamp(ts)
    if dt.date() == datetime.date.today():
        return dt.strftime("%H:%M:%S")
    return dt.strftime("%d.%m %H:%M")


class DomainTracker:
    """Tüm HTTP/HTTPS/SOCKS5 hedeflerini yerelde izler; blocked_domains.json ve grup engellerini yönetir."""

    def __init__(self, base_dir: Path, is_self_ip_fn=None):
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.stats_path = self.base_dir / "domain_stats.json"
        self.blocked_path = self.base_dir / "blocked_domains.json"
        self._is_self_ip = is_self_ip_fn or (lambda ip: str(ip).startswith("127."))

        self._lock = threading.Lock()
        # records[(host, client_ip)] -> dict
        self._records: dict[tuple[str, str], dict] = {}
        self._reverse_dns: dict[str, str] = {}
        self._rdns_requested: set[str] = set()
        self._active_writers: dict[tuple[str, str], set] = {}

        self.rules: list[dict] = []   # [{"pattern", "scope" ("all"|ip), "is_ip", "include_subdomains", "created_at"}]
        self.groups: list[dict] = []  # [{"name", "enabled", "domains": []}]
        self.total_blocked_attempts: int = 0

        self._load_stats()
        self._load_blocked()

    def reload_from_storage(self):
        """Yedek geri yükleme sonrasında engelli alan adları ve grupları diskten yeniden yükler."""
        with self._lock:
            self.rules = []
            self.groups = []
        self._load_blocked()

    # -------------------------------------------------------------------------
    # YEREL DEPOLAMA (30 GÜNLÜK TEMİZLİK & blocked_domains.json)
    # -------------------------------------------------------------------------
    def _load_stats(self):
        if not self.stats_path.exists():
            return
        try:
            data = json.loads(self.stats_path.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(data, dict):
            return
        cutoff = time.time() - RETENTION_SECONDS
        self.total_blocked_attempts = int(data.get("total_blocked_attempts", 0))
        if isinstance(data.get("reverse_dns"), dict):
            self._reverse_dns = {str(k): str(v) for k, v in data["reverse_dns"].items()}
        for item in data.get("records", []):
            if not isinstance(item, dict):
                continue
            last_ts = float(item.get("last_seen_ts", 0))
            if last_ts < cutoff:
                continue
            host = str(item.get("host", "")).strip().lower()
            cip = str(item.get("client_ip", "")).strip()
            if not host or not cip or self._is_self_ip(cip):
                continue
            self._records[(host, cip)] = {
                "host": host,
                "root": str(item.get("root") or extract_root_domain(host)[0]),
                "is_ip": bool(item.get("is_ip", is_ip_literal(host))),
                "client_ip": cip,
                "conns": int(item.get("conns", 0)),
                "rx_bytes": int(item.get("rx_bytes", 0)),
                "tx_bytes": int(item.get("tx_bytes", 0)),
                "blocked_attempts": int(item.get("blocked_attempts", 0)),
                "first_seen_ts": float(item.get("first_seen_ts", last_ts)),
                "last_seen_ts": last_ts,
            }

    def save_stats(self):
        cutoff = time.time() - RETENTION_SECONDS
        with self._lock:
            stale = [k for k, v in self._records.items() if v["last_seen_ts"] < cutoff]
            for k in stale:
                self._records.pop(k, None)
            payload = {
                "total_blocked_attempts": self.total_blocked_attempts,
                "reverse_dns": dict(self._reverse_dns),
                "records": list(self._records.values()),
            }
        try:
            self.stats_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def _load_blocked(self):
        if not self.blocked_path.exists():
            return
        try:
            data = json.loads(self.blocked_path.read_text(encoding="utf-8"))
        except Exception:
            return
        if isinstance(data, dict):
            self.rules = [r for r in data.get("rules", []) if isinstance(r, dict) and r.get("pattern")]
            self.groups = [g for g in data.get("groups", []) if isinstance(g, dict) and g.get("name")]

    def _save_blocked_locked(self) -> dict:
        return {"rules": [dict(r) for r in self.rules], "groups": [dict(g, domains=list(g["domains"])) for g in self.groups]}

    def _write_blocked(self, payload: dict):
        try:
            self.blocked_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    # -------------------------------------------------------------------------
    # CANLI TRAFİK VE AKTİF SOKET TAKİBİ
    # -------------------------------------------------------------------------
    def _ensure_rec_locked(self, clean_host: str, client_ip: str) -> dict:
        now = time.time()
        key = (clean_host, client_ip)
        rec = self._records.get(key)
        if rec is None:
            root, is_ip = extract_root_domain(clean_host)
            rec = {
                "host": clean_host,
                "root": root,
                "is_ip": is_ip,
                "client_ip": client_ip,
                "conns": 0,
                "rx_bytes": 0,
                "tx_bytes": 0,
                "blocked_attempts": 0,
                "first_seen_ts": now,
                "last_seen_ts": now,
            }
            self._records[key] = rec
        else:
            rec["last_seen_ts"] = now
        return rec

    def _maybe_resolve_ip_bg(self, ip_host: str):
        with self._lock:
            if ip_host in self._rdns_requested or ip_host in self._reverse_dns:
                return
            self._rdns_requested.add(ip_host)

        def _worker():
            try:
                name, _, _ = socket.gethostbyaddr(ip_host)
                clean = (name or "").strip().rstrip(".")
                if clean and clean != ip_host:
                    with self._lock:
                        self._reverse_dns[ip_host] = clean
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def record_connection(self, client_ip: str, host: str):
        """HTTP CONNECT, düz HTTP veya SOCKS5 bağlantısında hedef alan adını/IP'yi kaydeder."""
        clean = (host or "").strip().lower().rstrip(".").strip("[]")
        if not clean or self._is_self_ip(client_ip):
            return
        is_ip = is_ip_literal(clean)
        with self._lock:
            rec = self._ensure_rec_locked(clean, client_ip)
            rec["conns"] += 1
        if is_ip:
            self._maybe_resolve_ip_bg(clean)

    def record_bytes(self, client_ip: str, host: str, rx_delta: int, tx_delta: int):
        clean = (host or "").strip().lower().rstrip(".").strip("[]")
        if not clean or self._is_self_ip(client_ip):
            return
        with self._lock:
            rec = self._ensure_rec_locked(clean, client_ip)
            rec["rx_bytes"] += rx_delta
            rec["tx_bytes"] += tx_delta

    def record_blocked_attempt(self, client_ip: str, host: str):
        clean = (host or "").strip().lower().rstrip(".").strip("[]")
        if not clean:
            return
        with self._lock:
            self.total_blocked_attempts += 1
            if not self._is_self_ip(client_ip):
                rec = self._ensure_rec_locked(clean, client_ip)
                rec["blocked_attempts"] += 1

    def register_target_writers(self, client_ip: str, host: str, *writers):
        clean = (host or "").strip().lower().rstrip(".").strip("[]")
        if not clean:
            return
        key = (clean, client_ip)
        with self._lock:
            bucket = self._active_writers.setdefault(key, set())
            for w in writers:
                if w is not None:
                    bucket.add(w)

    def unregister_target_writers(self, client_ip: str, host: str, *writers):
        clean = (host or "").strip().lower().rstrip(".").strip("[]")
        if not clean:
            return
        key = (clean, client_ip)
        with self._lock:
            bucket = self._active_writers.get(key)
            if not bucket:
                return
            for w in writers:
                bucket.discard(w)
            if not bucket:
                self._active_writers.pop(key, None)

    def collect_matching_writers(self, pattern: str, scope: str = "all", is_ip: bool = False) -> list:
        """Engellenen alan adı/alt alan adı veya IP'ye açık tüm soketleri kapatılmak üzere toplar."""
        pat = (pattern or "").strip().lower().rstrip(".").strip("[]")
        matched = []
        with self._lock:
            for (h, cip), writers in list(self._active_writers.items()):
                if scope != "all" and cip != scope:
                    continue
                if _host_matches_pattern(h, pat, is_ip, include_subdomains=True):
                    matched.extend(writers)
        return matched

    # -------------------------------------------------------------------------
    # ENGEL DENETİMİ, TEKİL ENGEL VE GRUP ENGELLEME
    # -------------------------------------------------------------------------
    def check_block(self, host: str, client_ip: str = "") -> tuple[bool, str]:
        """blocked_domains.json kuralları (tüm cihazlar veya tek cihaz) ve açık grupları denetler."""
        clean = (host or "").strip().lower().rstrip(".").strip("[]")
        if not clean:
            return False, ""
        with self._lock:
            for rule in self.rules:
                scope = rule.get("scope", "all")
                if scope != "all" and scope != client_ip:
                    continue
                if _host_matches_pattern(clean, rule["pattern"], bool(rule.get("is_ip")), bool(rule.get("include_subdomains", True))):
                    suffix = f" ({scope})" if scope != "all" else ""
                    return True, f"Engelli Alan Adı{suffix}"
            for grp in self.groups:
                if not grp.get("enabled"):
                    continue
                for dom in grp.get("domains", []):
                    if _host_matches_pattern(clean, dom, is_ip_literal(dom), include_subdomains=True):
                        return True, f"Grup Engeli • {grp['name']}"
        return False, ""

    def _clean_target(self, raw: str) -> tuple[str, bool]:
        s = (raw or "").strip().lower().lstrip("*.")
        if is_ip_literal(s):
            return s.strip("[]"), True
        norm = normalize_domain(s)
        return norm, False

    def block_target(self, raw_target: str, scope: str = "all") -> tuple[bool, str, list]:
        """Alan adını (alt alan adlarıyla birlikte) veya çıplak IP'yi tüm cihazlar ya da tek cihaz için engeller."""
        pat, is_ip = self._clean_target(raw_target)
        if not pat:
            return False, "Geçerli bir alan adı veya IP adresi girin.", []
        sc = (scope or "all").strip() or "all"
        now_str = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")

        with self._lock:
            for r in self.rules:
                if r["pattern"] == pat and r["scope"] == sc:
                    return True, f"'{pat}' zaten engelli.", self.collect_matching_writers(pat, sc, is_ip)
            self.rules.append({
                "pattern": pat,
                "scope": sc,
                "is_ip": is_ip,
                "include_subdomains": not is_ip,
                "created_at": now_str,
            })
            payload = self._save_blocked_locked()
        self._write_blocked(payload)
        writers = self.collect_matching_writers(pat, sc, is_ip)
        label = f"*.{pat}" if not is_ip else pat
        scope_txt = "tüm cihazlar için" if sc == "all" else f"{sc} için"
        return True, f"'{label}' {scope_txt} engellendi.", writers

    def unblock_target(self, pattern: str, scope: str = "all") -> tuple[bool, str]:
        pat = (pattern or "").strip().lower().lstrip("*.")
        sc = (scope or "all").strip() or "all"
        with self._lock:
            before = len(self.rules)
            self.rules = [r for r in self.rules if not (r["pattern"] == pat and r["scope"] == sc)]
            payload = self._save_blocked_locked()
        self._write_blocked(payload)
        if len(self.rules) < before:
            return True, f"'{pat}' engeli kaldırıldı."
        return False, "Kayıt bulunamadı."

    def create_group(self, name: str) -> tuple[bool, str]:
        clean = (name or "").strip()
        if not clean:
            return False, "Grup adı boş olamaz."
        with self._lock:
            if any(g["name"].lower() == clean.lower() for g in self.groups):
                return False, f"'{clean}' adlı bir grup zaten var."
            self.groups.append({"name": clean, "enabled": True, "domains": []})
            payload = self._save_blocked_locked()
        self._write_blocked(payload)
        return True, f"'{clean}' grubu oluşturuldu."

    def delete_group(self, name: str) -> tuple[bool, str]:
        with self._lock:
            before = len(self.groups)
            self.groups = [g for g in self.groups if g["name"] != name]
            payload = self._save_blocked_locked()
        self._write_blocked(payload)
        return (True, f"'{name}' grubu silindi.") if len(self.groups) < before else (False, "Grup bulunamadı.")

    def toggle_group(self, name: str, enabled: bool) -> tuple[bool, str, list]:
        writers: list = []
        domains: list[str] = []
        with self._lock:
            grp = next((g for g in self.groups if g["name"] == name), None)
            if not grp:
                return False, "Grup bulunamadı.", []
            grp["enabled"] = bool(enabled)
            domains = list(grp["domains"])
            payload = self._save_blocked_locked()
        self._write_blocked(payload)
        if enabled:
            for d in domains:
                writers.extend(self.collect_matching_writers(d, "all", is_ip_literal(d)))
        msg = f"'{name}' grubu etkinleştirildi." if enabled else f"'{name}' grubu duraklatıldı."
        return True, msg, writers

    def add_domain_to_group(self, group_name: str, raw_target: str) -> tuple[bool, str, list]:
        pat, is_ip = self._clean_target(raw_target)
        if not pat:
            return False, "Geçerli bir alan adı veya IP girin.", []
        is_enabled = False
        with self._lock:
            grp = next((g for g in self.groups if g["name"] == group_name), None)
            if not grp:
                return False, "Grup bulunamadı.", []
            if pat not in grp["domains"]:
                grp["domains"].append(pat)
                grp["domains"].sort()
            is_enabled = bool(grp["enabled"])
            payload = self._save_blocked_locked()
        self._write_blocked(payload)
        writers = self.collect_matching_writers(pat, "all", is_ip) if is_enabled else []
        return True, f"'{pat}' → '{group_name}' grubuna eklendi.", writers

    def remove_domain_from_group(self, group_name: str, pattern: str) -> tuple[bool, str]:
        pat = (pattern or "").strip().lower().lstrip("*.")
        with self._lock:
            grp = next((g for g in self.groups if g["name"] == group_name), None)
            if not grp:
                return False, "Grup bulunamadı."
            grp["domains"] = [d for d in grp["domains"] if d != pat]
            payload = self._save_blocked_locked()
        self._write_blocked(payload)
        return True, f"'{pat}' gruptan çıkarıldı."

    # -------------------------------------------------------------------------
    # CANLI ÖZET (ANA ALAN ADI GRUPLAMA) VE CSV DIŞA AKTARMA
    # -------------------------------------------------------------------------
    def get_snapshot(self, device_name_fn=None) -> dict:
        """Ana alan adına göre gruplanmış canlı listeyi, engelli alan adlarını ve grupları döner."""
        cutoff = time.time() - RETENTION_SECONDS
        name_of = device_name_fn or (lambda ip: ip)

        with self._lock:
            grouped: dict[str, dict] = {}
            all_devices: set[str] = set()
            rdns = dict(self._reverse_dns)
            rules_copy = [dict(r) for r in self.rules]
            groups_copy = [dict(g, domains=list(g["domains"])) for g in self.groups]
            total_blk = self.total_blocked_attempts

            for rec in self._records.values():
                if rec["last_seen_ts"] < cutoff:
                    continue
                root = rec["root"]
                cip = rec["client_ip"]
                all_devices.add(cip)
                g = grouped.get(root)
                if g is None:
                    g = {
                        "root": root,
                        "is_ip": rec["is_ip"],
                        "display": f"{root} (alan adı yok)" if rec["is_ip"] else root,
                        "reverse_dns": rdns.get(root, "") if rec["is_ip"] else "",
                        "devices": set(),
                        "conns": 0,
                        "rx_bytes": 0,
                        "tx_bytes": 0,
                        "blocked_attempts": 0,
                        "first_seen_ts": rec["first_seen_ts"],
                        "last_seen_ts": rec["last_seen_ts"],
                        "subdomains": [],
                    }
                    grouped[root] = g
                g["devices"].add(cip)
                g["conns"] += rec["conns"]
                g["rx_bytes"] += rec["rx_bytes"]
                g["tx_bytes"] += rec["tx_bytes"]
                g["blocked_attempts"] += rec["blocked_attempts"]
                g["first_seen_ts"] = min(g["first_seen_ts"], rec["first_seen_ts"])
                g["last_seen_ts"] = max(g["last_seen_ts"], rec["last_seen_ts"])
                g["subdomains"].append({
                    "host": rec["host"],
                    "client_ip": cip,
                    "device_name": name_of(cip),
                    "conns": rec["conns"],
                    "rx_mb": round(rec["rx_bytes"] / 1_048_576.0, 2),
                    "tx_mb": round(rec["tx_bytes"] / 1_048_576.0, 2),
                    "total_bytes": rec["rx_bytes"] + rec["tx_bytes"],
                    "blocked_attempts": rec["blocked_attempts"],
                    "first_seen": _fmt_ts(rec["first_seen_ts"]),
                    "last_seen": _fmt_ts(rec["last_seen_ts"]),
                })

        live_rows = []
        for g in grouped.values():
            devs = sorted(g["devices"])
            tot = g["rx_bytes"] + g["tx_bytes"]
            g["subdomains"].sort(key=lambda s: (-s["total_bytes"], -s["conns"], s["host"]))
            live_rows.append({
                "root": g["root"],
                "display": g["display"],
                "is_ip": g["is_ip"],
                "reverse_dns": g["reverse_dns"],
                "device_ips": devs,
                "device_count": len(devs),
                "conns": g["conns"],
                "rx_bytes": g["rx_bytes"],
                "tx_bytes": g["tx_bytes"],
                "total_bytes": tot,
                "total_mb": round(tot / 1_048_576.0, 2),
                "blocked_attempts": g["blocked_attempts"],
                "first_seen": _fmt_ts(g["first_seen_ts"]),
                "last_seen": _fmt_ts(g["last_seen_ts"]),
                "last_seen_ts": g["last_seen_ts"],
                "subdomains": g["subdomains"],
            })
        live_rows.sort(key=lambda r: (-r["last_seen_ts"], -r["total_bytes"]))

        return {
            "live": live_rows,
            "devices": [{"ip": ip, "name": name_of(ip)} for ip in sorted(all_devices)],
            "blocked_rules": rules_copy,
            "groups": groups_copy,
            "total_blocked_attempts": total_blk,
        }

    def export_csv_rows(self, device_name_fn=None) -> list[list]:
        name_of = device_name_fn or (lambda ip: ip)
        rows = []
        with self._lock:
            recs = sorted(self._records.values(), key=lambda r: -r["last_seen_ts"])
            rdns = dict(self._reverse_dns)
        for r in recs:
            disp = f"{r['host']} (alan adı yok)" if r["is_ip"] else r["host"]
            rows.append([
                r["root"],
                disp,
                rdns.get(r["host"], "") if r["is_ip"] else "",
                r["client_ip"],
                name_of(r["client_ip"]),
                r["conns"],
                f"{r['rx_bytes'] / 1_048_576.0:.2f}",
                f"{r['tx_bytes'] / 1_048_576.0:.2f}",
                r["blocked_attempts"],
                _fmt_ts(r["first_seen_ts"]),
                _fmt_ts(r["last_seen_ts"]),
            ])
        return rows
