# -*- coding: utf-8 -*-
"""Kurulum paketi için OpenVPN\\*.ovpn sunucu dosyalarını kişisel yorum satırlarından arındırarak OpenVPN_default\\'a kopyalar."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from system.vpn_store import parse_ovpn_file, sanitize_ovpn_text


def main():
    if len(sys.argv) < 3:
        raise SystemExit("Kullanım: sanitizasyon_ovpn.py <kaynak_OpenVPN> <hedef_OpenVPN_default>")
    src_root = Path(sys.argv[1]).resolve()
    dst_root = Path(sys.argv[2]).resolve()
    if not src_root.is_dir():
        print("UYARI: OpenVPN kaynak klasörü bulunamadı, atlandı.")
        return

    copied = 0
    countries = 0
    for sub in sorted(src_root.iterdir(), key=lambda p: p.name.lower()):
        if not sub.is_dir():
            continue
        ovpns = sorted(sub.glob("*.ovpn"), key=lambda p: p.name.lower())
        if not ovpns:
            continue
        countries += 1
        out_sub = dst_root / sub.name
        out_sub.mkdir(parents=True, exist_ok=True)
        for src in ovpns:
            raw = src.read_text(encoding="utf-8", errors="ignore")
            clean = sanitize_ovpn_text(raw)
            dst = out_sub / src.name
            dst.write_text(clean, encoding="utf-8")
            parsed = parse_ovpn_file(dst, sub.name)
            if not parsed["valid"]:
                dst.unlink(missing_ok=True)
                continue
            copied += 1

    print(f"Temiz sunucu dosyasi hazirlandi: {copied} .ovpn ({countries} ulke), yorum satirlari arindirildi.")


if __name__ == "__main__":
    main()
