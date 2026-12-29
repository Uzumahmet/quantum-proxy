# -*- coding: utf-8 -*-
"""Depo veya kurulum paketi sahneleme klasöründe kişisel veri ve gizli anahtar olmadığını doğrular.

Kullanım:
    python tools/gizlilik_tara.py                 # depo kök dizinini tarar
    python tools/gizlilik_tara.py <klasor>        # belirtilen klasörü tarar (ör. kurulum sahnesi)
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Çalışma zamanında oluşan ve kişisel veri içeren dosyalar asla depoya/pakete girmemelidir.
BAD_NAMES = {
    "auth.txt", "helper_token.txt", "helper.json", "settings.json",
    "account.dat", "duckdns.dat", "pending.dat", "unlock.dat", "portal.dat", "portal.new", "guests.json", "devices.json", "device_cache.json", "usage.json", "domain_stats.json",
    "blocked.json", "blocked_meta.json", "approved.json", "blocked_domains.json",
    "domain_groups.json", "custom_domains.json", "whitelist.json", "adblock.json",
    "history.json", "scores.json", "winproxy_backup.json", ".env",
}

BAD_SUFFIXES = {".asc", ".pem", ".key", ".p12", ".pfx", ".crt"}

SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", "dist", "build", "node_modules"}

TEXT_SUFFIXES = {
    ".py", ".js", ".html", ".css", ".json", ".ini", ".cfg", ".toml", ".txt",
    ".md", ".bat", ".cmd", ".ps1", ".cs", ".spec", ".ovpn", ".yml", ".yaml", ".svg",
}

# Genel hassas veri desenleri (kişiye özel değer içermez).
FORBIDDEN_PATTERNS = {
    "yerel kullanıcı yolu": re.compile(r"[A-Za-z]:\\{1,2}Users\\{1,2}(?!Public\b)[^\\/\s\"']+", re.IGNORECASE),
    "özel anahtar / sertifika": re.compile(r"-----BEGIN [A-Z ]*(PRIVATE KEY|CERTIFICATE|OpenVPN Static key)"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    "OpenAI/benzeri API anahtarı": re.compile(r"\bsk-[A-Za-z0-9]{20,}"),
    "Google API anahtarı": re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"),
    "AWS erişim anahtarı": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
}


def _is_skipped(rel: Path) -> bool:
    return any(part in SKIP_DIRS for part in rel.parts)


def main():
    root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT
    if not root.is_dir():
        raise SystemExit(f"HATA: Klasör bulunamadı: {root}")

    self_path = Path(__file__).resolve()
    bad_files: list[str] = []
    bad_ovpn: list[str] = []
    hits: list[str] = []
    ovpn_count = 0

    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        if _is_skipped(rel):
            continue
        top = rel.parts[0].lower() if rel.parts else ""
        # Exact public certifi trust bundle only. Any change requires another review.
        if rel.as_posix() == "_internal/certifi/cacert.pem":
            import hashlib
            if hashlib.sha256(p.read_bytes()).hexdigest() == "bb92c6ac31c92f4f553bffd6bf093db02c858c23e111b0b4df9bafa3fdbe00d1":
                continue
        if "portal_certs" in rel.parts:
            bad_files.append(str(rel))
            continue
        if p.name.lower() in BAD_NAMES or p.suffix.lower() in BAD_SUFFIXES:
            bad_files.append(str(rel))
            continue
        if p.suffix.lower() == ".ovpn":
            if top != "openvpn_default":
                bad_files.append(str(rel))
                continue
            ovpn_count += 1
            txt = p.read_text(encoding="utf-8", errors="ignore")
            if any(ln.strip().startswith(("#", ";")) for ln in txt.splitlines()):
                bad_ovpn.append(str(rel))
            continue
        if p.resolve() == self_path or p.suffix.lower() not in TEXT_SUFFIXES:
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        for label, rx in FORBIDDEN_PATTERNS.items():
            m = rx.search(txt)
            if m:
                line_no = txt.count("\n", 0, m.start()) + 1
                hits.append(f"{rel}:{line_no} ({label})")

    if bad_files:
        raise SystemExit(f"HATA: Kisisel dosya tespit edildi: {bad_files}")
    if bad_ovpn:
        raise SystemExit(f"HATA: Yorum/kisisel veri iceren .ovpn tespit edildi: {bad_ovpn}")
    if hits:
        raise SystemExit("HATA: Hassas veri deseni tespit edildi:\n  " + "\n  ".join(hits))
    print(f"Gizlilik taramasi TEMIZ (0 kisisel dosya, 0 hassas desen, {ovpn_count} temiz .ovpn sunucusu).")


if __name__ == "__main__":
    main()
