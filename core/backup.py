# -*- coding: utf-8 -*-
"""Quantum Proxy ayar ve veri yedekleme/geri yükleme (salt standart kütüphane ZIP paketi)."""

import datetime
import json
import zipfile
from pathlib import Path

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


def import_backup_zip(base_dir: Path, in_zip: Path) -> tuple[bool, str, list[str]]:
    """Yedek ZIP paketini doğrular (yol geçişi ve JSON kontrolü) ve güvenli biçimde geri yükler."""
    base = Path(base_dir)
    src = Path(in_zip)
    if not src.is_file():
        return False, "Seçilen yedek dosyası bulunamadı.", []

    allowed = set(BACKUP_FILES)
    staged: dict[str, bytes] = {}
    try:
        with zipfile.ZipFile(src, "r") as zf:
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
                    json.loads(raw.decode("utf-8"))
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
    restored: list[str] = []
    for name, raw in staged.items():
        target = base / name
        tmp = target.with_suffix(".restore.tmp")
        tmp.write_bytes(raw)
        tmp.replace(target)
        restored.append(name)

    return True, f"Yedek geri yüklendi ({len(restored)} dosya).", sorted(restored)
