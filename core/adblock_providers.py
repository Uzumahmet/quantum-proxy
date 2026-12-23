# -*- coding: utf-8 -*-
"""Otomatik güncellenen reklam engelleyici liste sağlayıcıları (HaGeZi, OISD, AdGuard, StevenBlack, EasyList)."""

import datetime
import gzip
import json
import ssl
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from core.adblock_listeleri import is_protected_essential, parse_blocklist_text

MAX_DOWNLOAD_BYTES = 40 * 1024 * 1024  # 40 MB güvenlik üst sınırı
DEFAULT_INTERVAL_HOURS = 24

BLOCKLIST_PROVIDERS: list[dict] = [
    {
        "id": "hagezi_light",
        "name": "HaGeZi Multi Light",
        "format": "Domains",
        "desc": "Mobil reklamlar, izleyiciler ve telemetri; uygulamaları bozmadan yüksek engelleme.",
        "default_enabled": True,
        "urls": [
            "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/light-onlydomains.txt",
            "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/light-onlydomains.txt",
        ],
    },
    {
        "id": "hagezi_popupads",
        "name": "HaGeZi Pop-Up & Yönlendirme",
        "format": "Domains",
        "desc": "Tıklayınca yeni sekmede açılan pop-under, zorla reklam yönlendirme ve bahis/sahte sayfa alan adlarını engeller.",
        "default_enabled": True,
        "urls": [
            "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/popupads-onlydomains.txt",
            "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/popupads-onlydomains.txt",
        ],
    },
    {
        "id": "hagezi_normal",
        "name": "HaGeZi Multi Normal",
        "format": "Domains",
        "desc": "HaGeZi standart kapsamlı reklam, izleyici ve telemetri listesi.",
        "default_enabled": False,
        "urls": [
            "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/multi-onlydomains.txt",
            "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/multi-onlydomains.txt",
        ],
    },
    {
        "id": "oisd_small",
        "name": "OISD Small",
        "format": "Domains",
        "desc": "Yanlış pozitif oranı en düşük liste; normal uygulama işlevlerini korur.",
        "default_enabled": True,
        "urls": [
            "https://small.oisd.nl/domainswild2",
            "https://small.oisd.nl/",
        ],
    },
    {
        "id": "oisd_big",
        "name": "OISD Big",
        "format": "Domains",
        "desc": "Geniş kapsamlı, düşük yanlış pozitifli reklam ve takipçi listesi.",
        "default_enabled": False,
        "urls": [
            "https://big.oisd.nl/domainswild2",
            "https://big.oisd.nl/",
        ],
    },
    {
        "id": "adguard_dns",
        "name": "AdGuard DNS Filter",
        "format": "Adblock",
        "desc": "Mobil uygulama içi (AdMob, Unity vb.) reklamlar ve izleyiciler için optimize.",
        "default_enabled": True,
        "urls": [
            "https://adguardteam.github.io/AdGuardSDNSFilter/Filters/filter.txt",
            "https://cdn.jsdelivr.net/gh/AdguardTeam/AdGuardSDNSFilter@gh-pages/Filters/filter.txt",
        ],
    },
    {
        "id": "stevenblack",
        "name": "StevenBlack Hosts",
        "format": "Hosts",
        "desc": "Yaygın standart hosts birleştiricisi (reklam ve zararlı yazılım).",
        "default_enabled": False,
        "urls": [
            "https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts",
            "https://cdn.jsdelivr.net/gh/StevenBlack/hosts@master/hosts",
        ],
    },
    {
        "id": "easylist",
        "name": "EasyList",
        "format": "Adblock",
        "desc": "Web ve proxy reklam filtreleme standardı (alan adı odaklı filtreler).",
        "default_enabled": False,
        "urls": [
            "https://easylist.to/easylist/easylist.txt",
            "https://raw.githubusercontent.com/easylist/easylist/gh-pages/easylist.txt",
        ],
    },
]

PROVIDER_BY_ID: dict[str, dict] = {p["id"]: p for p in BLOCKLIST_PROVIDERS}


def _http_fetch_text(url: str, timeout: float = 20.0) -> str:
    """Standart kütüphane ile ham düz metin liste indirir (gzip destekli)."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "QuantumProxy/3.0 (+local-adblock)",
            "Accept": "text/plain, */*;q=0.8",
            "Accept-Encoding": "gzip",
        },
    )
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        chunks = []
        total = 0
        while True:
            part = resp.read(65536)
            if not part:
                break
            total += len(part)
            if total > MAX_DOWNLOAD_BYTES:
                raise ValueError("İndirilen liste güvenlik sınırını (40 MB) aştı.")
            chunks.append(part)
        raw = b"".join(chunks)
        enc = (resp.headers.get("Content-Encoding") or "").lower()
        if "gzip" in enc or raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        return raw.decode("utf-8", errors="ignore")


def _format_ts(ts: float) -> str:
    if not ts or ts <= 0:
        return "Henüz indirilmedi"
    try:
        return datetime.datetime.fromtimestamp(ts).strftime("%d.%m.%Y %H:%M")
    except (OSError, ValueError):
        return "-"


class BlocklistProviderManager:
    """Sağlayıcı listelerini yerel önbellekte tutar, periyodik günceller ve birleştirilmiş seti sunar."""

    def __init__(
        self,
        base_dir: Path,
        on_domains_changed: Callable[[frozenset[str], frozenset[str]], None] | None = None,
        fetcher: Callable[[str], str] | None = None,
    ):
        self.dir = Path(base_dir) / "blocklists"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.meta_path = self.dir / "providers_meta.json"
        self._on_changed = on_domains_changed
        self._fetcher = fetcher or _http_fetch_text
        self._lock = threading.Lock()
        self._updating = False
        self._updating_id = ""
        self._per_provider_domains: dict[str, set[str]] = {}
        self._per_provider_exceptions: dict[str, set[str]] = {}
        self._merged_domains: frozenset[str] = frozenset()
        self._merged_exceptions: frozenset[str] = frozenset()

        self.auto_update: bool = True
        self.interval_hours: int = DEFAULT_INTERVAL_HOURS
        self.providers_state: dict[str, dict] = {}

        self._load_meta()
        self._load_cached_files()
        self._rebuild_merged()

    def _default_provider_state(self, meta: dict) -> dict:
        return {
            "enabled": bool(meta["default_enabled"]),
            "last_updated": 0.0,
            "domain_count": 0,
            "last_error": "",
        }

    def _load_meta(self):
        loaded = {}
        if self.meta_path.exists():
            try:
                loaded = json.loads(self.meta_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                loaded = {}
        if isinstance(loaded, dict):
            self.auto_update = bool(loaded.get("auto_update", True))
            self.interval_hours = max(1, min(168, int(loaded.get("interval_hours", DEFAULT_INTERVAL_HOURS))))
            saved_map = loaded.get("providers", {}) if isinstance(loaded.get("providers"), dict) else {}
        else:
            saved_map = {}

        for p in BLOCKLIST_PROVIDERS:
            pid = p["id"]
            st = self._default_provider_state(p)
            if isinstance(saved_map.get(pid), dict):
                raw = saved_map[pid]
                st["enabled"] = bool(raw.get("enabled", st["enabled"]))
                st["last_updated"] = float(raw.get("last_updated", 0.0) or 0.0)
                st["domain_count"] = int(raw.get("domain_count", 0) or 0)
                st["last_error"] = str(raw.get("last_error", "") or "")
            self.providers_state[pid] = st

    def _save_meta_locked(self):
        payload = {
            "auto_update": self.auto_update,
            "interval_hours": self.interval_hours,
            "providers": self.providers_state,
        }
        tmp = self.meta_path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.meta_path)
        except OSError:
            pass

    def _cache_file(self, pid: str) -> Path:
        return self.dir / f"{pid}.txt"

    def _exc_file(self, pid: str) -> Path:
        return self.dir / f"{pid}.exc.txt"

    def _load_cached_files(self):
        """Diskteki önbellek dosyalarını başlangıçta hızlıca belleğe alır (ağ çağrısı yok)."""
        for p in BLOCKLIST_PROVIDERS:
            pid = p["id"]
            cf = self._cache_file(pid)
            if cf.exists():
                try:
                    lines = cf.read_text(encoding="utf-8", errors="ignore").splitlines()
                    doms = {ln.strip() for ln in lines if ln.strip() and not is_protected_essential(ln.strip())}
                    self._per_provider_domains[pid] = doms
                    self.providers_state[pid]["domain_count"] = len(doms)
                except OSError:
                    self._per_provider_domains[pid] = set()
            ef = self._exc_file(pid)
            if ef.exists():
                try:
                    excs = {ln.strip() for ln in ef.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip()}
                    self._per_provider_exceptions[pid] = excs
                except OSError:
                    self._per_provider_exceptions[pid] = set()

    def _rebuild_merged(self):
        with self._lock:
            merged: set[str] = set()
            merged_exc: set[str] = set()
            for p in BLOCKLIST_PROVIDERS:
                pid = p["id"]
                if not self.providers_state[pid]["enabled"]:
                    continue
                merged.update(self._per_provider_domains.get(pid, ()))
                merged_exc.update(self._per_provider_exceptions.get(pid, ()))
            if merged_exc:
                merged.difference_update(merged_exc)
            self._merged_domains = frozenset(merged)
            self._merged_exceptions = frozenset(merged_exc)
            cb = self._on_changed
            dom_ref, exc_ref = self._merged_domains, self._merged_exceptions
        if cb:
            cb(dom_ref, exc_ref)

    def set_provider_enabled(self, pid: str, enabled: bool) -> tuple[bool, str, bool]:
        """Sağlayıcıyı açıp kapatır; önbelleği boşsa arka plan indirme gerekip gerekmediğini de döner."""
        if pid not in PROVIDER_BY_ID:
            return False, "Bilinmeyen liste sağlayıcısı.", False
        needs_fetch = False
        with self._lock:
            self.providers_state[pid]["enabled"] = bool(enabled)
            if enabled and not self._per_provider_domains.get(pid):
                needs_fetch = True
            self._save_meta_locked()
        self._rebuild_merged()
        name = PROVIDER_BY_ID[pid]["name"]
        msg = f"{name} {'etkinleştirildi' if enabled else 'kapatıldı'}."
        return True, msg, needs_fetch

    def set_auto_update(self, enabled: bool) -> tuple[bool, str]:
        with self._lock:
            self.auto_update = bool(enabled)
            self._save_meta_locked()
        return True, (
            "Otomatik liste güncellemesi açıldı (24 saatte bir)."
            if enabled
            else "Otomatik liste güncellemesi kapatıldı."
        )

    def update_provider(self, pid: str) -> tuple[bool, str, int]:
        """Tek bir sağlayıcının ham listesini indirir, ayrıştırır ve diske önbellekler."""
        meta = PROVIDER_BY_ID.get(pid)
        if not meta:
            return False, "Bilinmeyen sağlayıcı.", 0

        text = ""
        last_exc = ""
        for url in meta["urls"]:
            try:
                text = self._fetcher(url)
                if text and len(text) > 16:
                    break
            except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
                last_exc = str(exc)

        if not text:
            err_msg = f"İndirilemedi ({last_exc or 'bağlantı hatası'})"
            with self._lock:
                self.providers_state[pid]["last_error"] = err_msg[:180]
                self._save_meta_locked()
            return False, f"{meta['name']}: {err_msg}", 0

        blocked, exceptions = parse_blocklist_text(text)
        now = time.time()
        try:
            tmp_c = self._cache_file(pid).with_suffix(".tmp")
            tmp_c.write_text("\n".join(sorted(blocked)), encoding="utf-8")
            tmp_c.replace(self._cache_file(pid))
            ef = self._exc_file(pid)
            if exceptions:
                tmp_e = ef.with_suffix(".tmp")
                tmp_e.write_text("\n".join(sorted(exceptions)), encoding="utf-8")
                tmp_e.replace(ef)
            elif ef.exists():
                ef.unlink()
        except OSError as exc:
            err_msg = f"Önbellek yazılamadı: {exc}"
            with self._lock:
                self.providers_state[pid]["last_error"] = err_msg[:180]
                self._save_meta_locked()
            return False, err_msg, 0

        with self._lock:
            self._per_provider_domains[pid] = blocked
            self._per_provider_exceptions[pid] = exceptions
            self.providers_state[pid]["last_updated"] = now
            self.providers_state[pid]["domain_count"] = len(blocked)
            self.providers_state[pid]["last_error"] = ""
            self._save_meta_locked()

        self._rebuild_merged()
        return True, f"{meta['name']} güncellendi ({len(blocked):,} adres).".replace(",", "."), len(blocked)

    def update_enabled(self, provider_id: str = "", only_due: bool = False) -> tuple[bool, str, dict]:
        """Aktif sağlayıcıları (veya tek bir sağlayıcıyı) günceller."""
        with self._lock:
            if self._updating:
                return False, "Liste güncellemesi zaten sürüyor.", {"busy": True}
            self._updating = True
            self._updating_id = provider_id

        ok_count = 0
        fail_count = 0
        total_domains = 0
        now = time.time()
        max_age = self.interval_hours * 3600

        try:
            targets = [provider_id] if (provider_id and provider_id in PROVIDER_BY_ID) else [
                p["id"] for p in BLOCKLIST_PROVIDERS if self.providers_state[p["id"]]["enabled"]
            ]
            if not targets:
                return False, "Güncellenecek etkin liste sağlayıcısı seçili değil.", {"updated": 0}

            for pid in targets:
                if only_due:
                    st = self.providers_state[pid]
                    if st["domain_count"] > 0 and (now - st["last_updated"]) < max_age:
                        continue
                with self._lock:
                    self._updating_id = pid
                ok, _, cnt = self.update_provider(pid)
                if ok:
                    ok_count += 1
                    total_domains += cnt
                else:
                    fail_count += 1
        finally:
            with self._lock:
                self._updating = False
                self._updating_id = ""

        if ok_count == 0 and fail_count == 0:
            return True, "Tüm aktif listeler zaten güncel.", {"updated": 0, "failed": 0}
        if ok_count > 0 and fail_count == 0:
            uniq = len(self._merged_domains)
            return True, f"{ok_count} liste güncellendi (toplam {uniq:,} benzersiz adres).".replace(",", "."), {
                "updated": ok_count,
                "failed": 0,
                "unique_domains": uniq,
            }
        if ok_count > 0:
            return True, f"{ok_count} liste güncellendi, {fail_count} listede hata oluştu.", {
                "updated": ok_count,
                "failed": fail_count,
                "unique_domains": len(self._merged_domains),
            }
        return False, "Listeler indirilemedi. İnternet bağlantınızı kontrol edip tekrar deneyin.", {
            "updated": 0,
            "failed": fail_count,
        }

    def update_due_async(self, on_done: Callable[[bool, str], None] | None = None) -> bool:
        """Otomatik güncelleme açıksa ve süresi dolmuş aktif liste varsa arka planda günceller."""
        with self._lock:
            if not self.auto_update or self._updating:
                return False
            now = time.time()
            max_age = self.interval_hours * 3600
            due = any(
                st["enabled"] and (st["domain_count"] == 0 or (now - st["last_updated"]) >= max_age)
                for st in self.providers_state.values()
            )
            if not due:
                return False

        def _worker():
            ok, msg, res = self.update_enabled(only_due=True)
            if on_done and (res.get("updated", 0) > 0 or not ok):
                on_done(ok, msg)

        threading.Thread(target=_worker, daemon=True, name="BlocklistAutoUpdate").start()
        return True

    def update_now_async(self, provider_id: str = "", on_done: Callable[[bool, str], None] | None = None) -> tuple[bool, str]:
        """Kullanıcı isteğiyle arka planda anında güncelleme başlatır."""
        with self._lock:
            if self._updating:
                return False, "Liste güncellemesi zaten sürüyor."

        def _worker():
            ok, msg, _ = self.update_enabled(provider_id=provider_id, only_due=False)
            if on_done:
                on_done(ok, msg)

        threading.Thread(target=_worker, daemon=True, name="BlocklistManualUpdate").start()
        return True, "Liste güncellemesi başlatıldı..."

    def get_snapshot(self) -> dict:
        with self._lock:
            items = []
            for p in BLOCKLIST_PROVIDERS:
                pid = p["id"]
                st = self.providers_state[pid]
                items.append({
                    "id": pid,
                    "name": p["name"],
                    "format": p["format"],
                    "desc": p["desc"],
                    "enabled": bool(st["enabled"]),
                    "domain_count": int(st["domain_count"]),
                    "last_updated": float(st["last_updated"]),
                    "last_updated_fmt": _format_ts(st["last_updated"]),
                    "last_error": st["last_error"],
                    "updating": self._updating and (self._updating_id == pid or not self._updating_id),
                })
            return {
                "auto_update": self.auto_update,
                "interval_hours": self.interval_hours,
                "updating": self._updating,
                "updating_id": self._updating_id,
                "total_domains": len(self._merged_domains),
                "items": items,
            }
