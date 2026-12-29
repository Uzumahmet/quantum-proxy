# -*- coding: utf-8 -*-
"""JSON kalıcı veri depolama ve eski domains.json/ayarlar için otomatik Quantum Proxy geçişi."""

import tempfile
from core.secrets_win import protect, reveal
import datetime
import json
from pathlib import Path

from core.adblock_listeleri import ADBLOCK_CATEGORIES, SAFE_ESSENTIAL_DOMAINS, all_builtin_domains, normalize_domain

DEFAULT_SETTINGS = {
    "http_port": 3128,
    "socks_port": 1080,
    "ipv4_only": False,
    "allow_new_devices": True,
    "adblock_enabled": True,
    "adblock_local_pc": True,
    "auth_enabled": False,
    "auth_user": "",
    "auth_pass": "",
    "global_speed_limit_mbps": 0.0,
    "per_device_limits": {},
    "per_device_quotas": {},
    "per_device_schedules": {},
    "dns_cache_enabled": True,
    "dns_cache_ttl": 60,
    "vpn_exe_path": r"C:\Program Files\OpenVPN\bin\openvpn.exe",
    "vpn_config_file": "",
    "vpn_username": "",
    "vpn_killswitch": True,
    "vpn_speed_test": False,
    "vpn_auto_switch": False,
    "vpn_auto_reconnect": True,
    "vpn_locked_server": "",
    "speedtest_light": False,
    "proxy_requires_portal": True,
    "auto_start_on_launch": False,
    "tray_notifications": True,
    "ui_theme": "dark",
}


def default_adblock_config() -> dict:
    """Varsayılan Reklam Engelleyici yapılandırması (yalnızca Reklamlar kategorisi açık)."""
    return {
        "enabled": True,
        "categories": {k: bool(meta["default_enabled"]) for k, meta in ADBLOCK_CATEGORIES.items()},
        "imported_domains": [],
        "exempt_devices": [],
        "stats": {
            "today_date": datetime.date.today().isoformat(),
            "today_count": 0,
            "total_count": 0,
        },
        "migrated_v2": False,
        "migration_report": {},
    }


class Storage:
    """Quantum Proxy yapılandırma, reklam engelleyici, cihaz adları ve listelerini yerel JSON'da saklar."""

    def __init__(self, base_dir: Path):
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.blocked_path = self.base_dir / "blocked.json"
        self.blocked_meta_path = self.base_dir / "blocked_meta.json"
        self.approved_path = self.base_dir / "approved.json"
        self.domains_path = self.base_dir / "domains.json"
        self.custom_domains_path = self.base_dir / "custom_domains.json"
        self.whitelist_path = self.base_dir / "whitelist.json"
        self.adblock_path = self.base_dir / "adblock.json"
        self.devices_path = self.base_dir / "devices.json"
        self.device_cache_path = self.base_dir / "device_cache.json"
        self.settings_path = self.base_dir / "settings.json"
        self.usage_path = self.base_dir / "usage.json"
        self.migration_report: dict = {}
        self._migrate_if_needed()

    @staticmethod
    def _read_json(path: Path, default):
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return default

    @staticmethod
    def _write_json(path: Path, data):
        try:
            path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def _migrate_if_needed(self):
        """Eski domains.json kurallarını kategorilere akıllıca dağıtır; kullanıcı kurallarını korur."""
        cfg = self._read_json(self.adblock_path, None)
        if isinstance(cfg, dict) and cfg.get("migrated_v2"):
            self.migration_report = cfg.get("migration_report", {})
            return

        adblock_cfg = default_adblock_config()
        builtin_map = all_builtin_domains()
        distributed = {k: 0 for k in ADBLOCK_CATEGORIES}
        dropped_fp: list[str] = []
        custom_kept: list[dict] = []

        if self.domains_path.exists():
            raw = self._read_json(self.domains_path, [])
            if isinstance(raw, list):
                for item in raw:
                    if not isinstance(item, str):
                        continue
                    dom = normalize_domain(item)
                    if not dom:
                        continue
                    if dom in SAFE_ESSENTIAL_DOMAINS:
                        dropped_fp.append(dom)
                    elif dom in builtin_map:
                        distributed[builtin_map[dom]] += 1
                    else:
                        custom_kept.append({"domain": dom, "include_subdomains": True})

        report = {
            "source_existed": self.domains_path.exists(),
            "distributed": distributed,
            "dropped_false_positives": dropped_fp,
            "custom_preserved": [c["domain"] for c in custom_kept],
        }
        adblock_cfg["migrated_v2"] = True
        adblock_cfg["migration_report"] = report
        self.migration_report = report
        self._write_json(self.adblock_path, adblock_cfg)

        if not self.custom_domains_path.exists():
            self._write_json(self.custom_domains_path, custom_kept)
        if not self.whitelist_path.exists():
            self._write_json(self.whitelist_path, [])

        # İlk geçişte settings.json'da adblock_enabled senkron kalsın
        settings = self.load_settings()
        if not settings.get("adblock_enabled", True):
            settings["adblock_enabled"] = True
            self.save_settings(settings)

    def load_blocked(self) -> set[str]:
        return set(self._read_json(self.blocked_path, []))

    def save_blocked(self, ips: set[str]):
        self._write_json(self.blocked_path, sorted(ips))

    def load_blocked_meta(self) -> dict[str, dict]:
        data = self._read_json(self.blocked_meta_path, {})
        return data if isinstance(data, dict) else {}

    def save_blocked_meta(self, meta: dict[str, dict]):
        self._write_json(self.blocked_meta_path, meta)

    def load_approved(self) -> set[str]:
        return set(self._read_json(self.approved_path, []))

    def save_approved(self, ips: set[str]):
        self._write_json(self.approved_path, sorted(ips))

    def load_adblock(self) -> dict:
        base = default_adblock_config()
        loaded = self._read_json(self.adblock_path, {})
        if isinstance(loaded, dict):
            base["enabled"] = bool(loaded.get("enabled", True))
            if isinstance(loaded.get("categories"), dict):
                for k in base["categories"]:
                    if k in loaded["categories"]:
                        base["categories"][k] = bool(loaded["categories"][k])
            if isinstance(loaded.get("imported_domains"), list):
                base["imported_domains"] = sorted({
                    normalize_domain(d) for d in loaded["imported_domains"] if isinstance(d, str) and normalize_domain(d)
                })
            if isinstance(loaded.get("exempt_devices"), list):
                base["exempt_devices"] = sorted({str(x).strip() for x in loaded["exempt_devices"] if str(x).strip()})
            if isinstance(loaded.get("stats"), dict):
                base["stats"].update(loaded["stats"])
            base["migrated_v2"] = bool(loaded.get("migrated_v2", True))
            base["migration_report"] = loaded.get("migration_report", {})
        return base

    def save_adblock(self, data: dict):
        self._write_json(self.adblock_path, data)

    def load_custom_domains(self) -> list[dict]:
        raw = self._read_json(self.custom_domains_path, [])
        result: list[dict] = []
        seen: set[str] = set()
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    dom = normalize_domain(str(item.get("domain", "")))
                    if dom and dom not in seen:
                        seen.add(dom)
                        result.append({"domain": dom, "include_subdomains": bool(item.get("include_subdomains", True))})
                elif isinstance(item, str):
                    dom = normalize_domain(item)
                    if dom and dom not in seen:
                        seen.add(dom)
                        result.append({"domain": dom, "include_subdomains": True})
        return sorted(result, key=lambda x: x["domain"])

    def save_custom_domains(self, rules: list[dict]):
        self._write_json(self.custom_domains_path, sorted(rules, key=lambda x: x["domain"]))

    def load_whitelist(self) -> set[str]:
        raw = self._read_json(self.whitelist_path, [])
        if not isinstance(raw, list):
            return set()
        return {normalize_domain(d) for d in raw if isinstance(d, str) and normalize_domain(d)}

    def save_whitelist(self, domains: set[str]):
        self._write_json(self.whitelist_path, sorted(domains))

    def load_device_names(self) -> dict[str, str]:
        data = self._read_json(self.devices_path, {})
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}

    def save_device_names(self, names: dict[str, str]):
        self._write_json(self.devices_path, names)

    def load_device_cache(self) -> dict[str, dict]:
        """Önceden bulunan cihaz adlarını ve marka tahminlerini (MAC/IP) yükler."""
        data = self._read_json(self.device_cache_path, {})
        if not isinstance(data, dict):
            return {}
        return {str(k): v for k, v in data.items() if isinstance(v, dict)}

    def save_device_cache(self, cache: dict[str, dict]):
        """Bulunan cihaz adlarını ve marka tahminlerini kalıcı olarak kaydeder (alan adı saklamaz)."""
        self._write_json(self.device_cache_path, cache)

    def load_settings(self) -> dict:
        merged = dict(DEFAULT_SETTINGS)
        loaded = self._read_json(self.settings_path, {})
        if isinstance(loaded, dict):
            merged.update(loaded)
            if "auth_pass" in loaded:
                self.save_settings(merged)
            elif loaded.get("auth_dpapi"):
                merged["auth_pass"] = reveal(loaded["auth_dpapi"])
        return merged

    def save_settings(self, data: dict):
        data = dict(data)
        if "auth_pass" in data:
            data["auth_dpapi"] = protect(data.pop("auth_pass"))
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=self.base_dir, delete=False) as out:
            tmp = Path(out.name)
            json.dump(data, out, ensure_ascii=False, indent=2)
        try:
            tmp.replace(self.settings_path)
        finally:
            tmp.unlink(missing_ok=True)

    def load_usage(self) -> dict:
        data = self._read_json(self.usage_path, {})
        return data if isinstance(data, dict) else {}

    def save_usage(self, data: dict):
        self._write_json(self.usage_path, data)
