# -*- coding: utf-8 -*-
"""Quantum Proxy ayar ve veri yedekleme/geri yükleme (salt standart kütüphane ZIP paketi)."""

import datetime
import json
import math
import zipfile
from pathlib import Path
from core.storage import DEFAULT_SETTINGS

PRIVATE = ("app_routes", "routing", "auth_pass", "auth_dpapi", "auth_enabled", "auth_user")


def clean_settings(data):
    for key in PRIVATE:
        data.pop(key, None)
    return data


def validate(name, data):
    arrays = ("blocked.json", "approved.json", "whitelist.json", "custom_domains.json")
    if not isinstance(data, list if name in arrays else dict):
        raise ValueError(name)
    if name in arrays:
        for item in data:
            if name == "custom_domains.json" and isinstance(item, dict):
                item = item.get("domain")
            if not isinstance(item, str):
                raise ValueError(name)
    if name == "devices.json" and any(not isinstance(v, str) for v in data.values()):
        raise ValueError(name)
    if name in ("usage.json", "device_cache.json", "blocked_meta.json"):
        for row in data.values():
            if not isinstance(row, dict):
                raise ValueError(name)
            if name == "usage.json":
                days = row.get("days", {})
                if not isinstance(days, dict) or any(type(x) is not int or x < 0 for x in days.values()):
                    raise ValueError(name)
                if type(row.get("total", 0)) is not int:
                    raise ValueError(name)
                for period in ("daily", "monthly"):
                    if not isinstance(row.get(period, {}), dict):
                        raise ValueError(name)
    if name == "settings.json":
        for key, value in clean_settings(data).items():
            if key in DEFAULT_SETTINGS and type(value) is not type(DEFAULT_SETTINGS[key]):
                if not (isinstance(DEFAULT_SETTINGS[key], float) and type(value) is int):
                    raise ValueError(key)
            if key in ("http_port", "socks_port") and not 1 <= value <= 65535:
                raise ValueError(key)
        limits = list(data.get("per_device_limits", {}).values())
        for quota in data.get("per_device_quotas", {}).values():
            if not isinstance(quota, dict):
                raise ValueError("quota")
            limits.extend([quota.get("daily_gb", 0), quota.get("monthly_gb", 0)])
        limits.append(data.get("global_speed_limit_mbps", 0))
        if any(type(x) not in (float, int) or not math.isfinite(x) or x < 0 for x in limits):
            raise ValueError("limit")


# Yedeklenecek yerel yapılandırma ve istatistik dosyaları (vpn\auth.txt ve helper_token.txt BİLEREK HARİÇTİR)
BACKUP_FILES = (
    "settings.json",
    "devices.json",
    "device_cache.json",
    "blocked.json",
    "blocked_meta.json",
    "approved.json",
    "custom_domains.json",
    "whitelist.json",
    "adblock.json",
    "blocked_domains.json",
    "domain_groups.json",
    "usage.json",
)

MAX_MEMBER_BYTES = 25 * 1024 * 1024  # 25 MB güvenli sınır


def export_backup_zip(base_dir: Path, out_zip: Path) -> tuple[bool, str, int]:
    """Yerel ayarları ve kullanım/cihaz listelerini tek bir ZIP dosyasına kaydeder (şifre/jeton hariç)."""
    base = Path(base_dir)
    out = Path(out_zip)
    written: list[str] = []
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for name in BACKUP_FILES:
                src = base / name
                if src.is_file():
                    if name == "settings.json":
                        settings = clean_settings(json.loads(src.read_text(encoding="utf8")))
                        zf.writestr(name, json.dumps(settings))
                    else:
                        zf.write(src, arcname=name)
                    written.append(name)
            manifest = {
                "app": "Quantum Proxy",
                "format_version": 1,
                "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
                "files": written,
            }
            zf.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        return True, f"Yedek kaydedildi ({len(written)} dosya).", len(written)
    except Exception as exc:
        return False, f"Yedek oluşturulamadı: {exc}", 0


def import_backup_zip(base_dir: Path, in_zip: Path, confirm=None) -> tuple[bool, str, list[str]]:
    """Yedek ZIP paketini doğrular (yol geçişi ve JSON kontrolü) ve güvenli biçimde geri yükler."""
    base = Path(base_dir)
    src = Path(in_zip)
    if not src.is_file():
        return False, "Seçilen yedek dosyası bulunamadı.", []

    allowed = set(BACKUP_FILES)
    staged: dict[str, bytes] = {}
    try:
        with zipfile.ZipFile(src, "r") as zf:
            if len(set(zf.namelist())) != len(zf.namelist()):
                return False, "Yinelenen dosya.", []
            if "manifest.json" in zf.namelist():
                if zf.getinfo("manifest.json").file_size > 65536:
                    raise ValueError("Manifest")
                meta = json.loads(zf.read("manifest.json"))
                if meta.get("app") != "Quantum Proxy" or meta.get("format_version") != 1:
                    return False, "Uyumsuz yedek sürümü.", []
            for info in zf.infolist():
                name = info.filename
                if name == "manifest.json":
                    continue
                # Yol geçişi (zip-slip) ve izin listesi dışı dosyaları reddet
                if "/" in name or "\\" in name or ".." in name or name not in allowed:
                    return False, f"Yedek paketi izin verilmeyen dosya içeriyor: {name}", []
                if info.file_size > MAX_MEMBER_BYTES:
                    return False, f"Dosya boyutu çok büyük: {name}", []
                raw = zf.read(info)
                try:
                    data = json.loads(raw.decode("utf-8"))
                    validate(name, data)
                    if name == "settings.json":
                        current = base / name
                        local = json.loads(current.read_text(encoding="utf8")) if current.exists() else {}
                        data.update({k: local[k] for k in PRIVATE if k in local and k != "auth_pass"})
                        raw = json.dumps(data).encode()
                except Exception:
                    return False, f"Bozuk JSON verisi: {name}", []
                staged[name] = raw
    except zipfile.BadZipFile:
        return False, "Geçerli bir Quantum Proxy yedek (.zip) dosyası değil.", []
    except Exception as exc:
        return False, f"Yedek okunamadı: {exc}", []

    if not staged:
        return False, "Yedek paketinde geri yüklenecek ayar dosyası bulunamadı.", []

    base.mkdir(parents=True, exist_ok=True)
    if confirm and not confirm(sorted(staged)):
        return False, "Geri yükleme iptal edildi.", []
    backup = base / datetime.datetime.now().strftime("onceki-%Y%m%d-%H%M%S-%f.zip")
    ok, msg, _ = export_backup_zip(base, backup)
    if not ok:
        return False, msg, []
    previous = {}
    try:
        for name, raw in staged.items():
            target = base / name
            tmp = target.with_suffix(".restore.tmp")
            before = target.read_bytes() if target.exists() else None
            try:
                tmp.write_bytes(raw)
                tmp.replace(target)
                previous[target] = before
            finally:
                tmp.unlink(missing_ok=True)
    except OSError as exc:
        failed = []
        for target, before in previous.items():
            try:
                if before is None:
                    target.unlink(missing_ok=True)
                else:
                    target.write_bytes(before)
            except OSError:
                failed.append(target.name)
        return False, f"Geri yükleme hatası: {exc}. Geri alınamayanlar: {failed}. Yedek: {backup}", []
    return True, f"Yedek geri yüklendi ({len(staged)} dosya). Önceki veriler: {backup.name}", sorted(staged)
