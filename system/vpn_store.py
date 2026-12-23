# -*- coding: utf-8 -*-
"""OpenVPN klasör tarama, .ovpn doğrulama, geçmiş kaydı (history.json) ve sunucu puanlama (scores.json)."""

import json
import re
import shutil
import sys
import time
from pathlib import Path

DEFAULT_COUNTRIES = ("Hollanda", "Romanya", "Norveç", "Polonya", "İsviçre")
MAX_HISTORY_RECORDS = 5000
MAX_ACCEPTABLE_PING_MS = 900.0
DEFAULT_SPEED_MBPS = 45.0
DEFAULT_STABILITY = 0.72

_REMOTE_RE = re.compile(r"^\s*remote\s+([^\s#;]+)(?:\s+(\d+))?(?:\s+(udp|tcp\S*))?", re.IGNORECASE)
_PROTO_RE = re.compile(r"^\s*proto\s+(udp|tcp\S*)", re.IGNORECASE)
_SERVER_NUM_RE = re.compile(r"(?:^|[-_#])(\d{1,5})(?:\.|$|-|_)")


def friendly_server_name(country: str, raw_name: str) -> str:
    """Teknik .ovpn dosya adını ('nl-free-278.protonvpn.udp') sade sunucu adına ('Hollanda 278') çevirir."""
    clean = re.sub(r"\.protonvpn\.(udp|tcp)$", "", raw_name or "", flags=re.IGNORECASE)
    clean = re.sub(r"\.(udp|tcp|ovpn)$", "", clean, flags=re.IGNORECASE).strip()
    m = _SERVER_NUM_RE.search(clean)
    if m and country:
        return f"{country} {m.group(1)}"
    return clean or country or "Sunucu"


def friendly_latency(ping_ms: float | None) -> str:
    if ping_ms is None:
        return "Bilinmiyor"
    if ping_ms <= 85:
        return "Çok iyi"
    if ping_ms <= 160:
        return "İyi"
    if ping_ms <= 280:
        return "Orta"
    return "Yavaş"


def friendly_quality(score: float, has_history: bool, avg_speed: float | None) -> tuple[str, str]:
    """Teknik hız/puan yerine yıldızlı ve sade kalite etiketi döner."""
    if not has_history:
        return "★★★☆☆", "Orta (yeni)"
    val = float(avg_speed or 0.0) if (avg_speed and avg_speed > 0) else score
    if val >= 90:
        return "★★★★★", "Çok iyi"
    if val >= 45:
        return "★★★★☆", "İyi"
    if val >= 20:
        return "★★★☆☆", "Orta"
    return "★★☆☆☆", "Düşük"


def friendly_drops(drops_24h: int) -> str:
    return "Son 24 saatte hiç kesilmedi" if drops_24h == 0 else f"Son 24 saatte {drops_24h} kez kesildi"


def sanitize_ovpn_text(raw: str) -> str:
    """Bir .ovpn yapılandırmasından kişisel bilgi içerebilecek tüm yorum (# / ;) satırlarını temizler."""
    cleaned: list[str] = []
    prev_blank = False
    for line in (raw or "").splitlines():
        st = line.strip()
        if st.startswith(("#", ";")):
            continue
        if not st:
            if not cleaned or prev_blank:
                continue
            prev_blank = True
            cleaned.append("")
            continue
        prev_blank = False
        cleaned.append(line.rstrip())
    return "\n".join(cleaned) + ("\n" if cleaned else "")


def _find_default_ovpn_bundle(base_dir: Path) -> Path | None:
    """Kurulu/gömülü OpenVPN_default klasörünü bulur (testlerde base_dir/OpenVPN_default desteklenir)."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "OpenVPN_default")
        meipass = getattr(sys, "_MEIPASS", "")
        if meipass:
            candidates.append(Path(meipass) / "OpenVPN_default")
    candidates.append(Path(base_dir) / "OpenVPN_default")
    for cand in candidates:
        if cand.is_dir():
            return cand
    return None


def seed_default_openvpn_configs(base_dir: Path, ovpn_root: Path | None = None) -> int:
    """Gömülü OpenVPN_default\\ sunucularını yalnızca eksik olanlar için kullanıcı klasörüne kopyalar (mevcutları ezmez)."""
    src_root = _find_default_ovpn_bundle(base_dir)
    if src_root is None:
        return 0
    dst_root = ovpn_root or (Path(base_dir) / "OpenVPN")
    dst_root.mkdir(parents=True, exist_ok=True)
    copied = 0
    for country_dir in sorted(src_root.iterdir(), key=lambda p: p.name.lower()):
        if not country_dir.is_dir():
            continue
        target_country = dst_root / country_dir.name
        target_country.mkdir(parents=True, exist_ok=True)
        for ovpn in sorted(country_dir.glob("*.ovpn"), key=lambda p: p.name.lower()):
            if not ovpn.is_file():
                continue
            dst = target_country / ovpn.name
            if not dst.exists():
                try:
                    shutil.copy2(ovpn, dst)
                    copied += 1
                except OSError:
                    pass
    return copied


def ensure_openvpn_dirs(base_dir: Path) -> Path:
    """OpenVPN\\ klasörü yoksa oluşturur, varsayılan ülke klasörlerini ve gömülü sunucuları hazırlar."""
    ovpn_root = Path(base_dir) / "OpenVPN"
    existed = ovpn_root.exists()
    ovpn_root.mkdir(parents=True, exist_ok=True)
    if not existed:
        for country in DEFAULT_COUNTRIES:
            (ovpn_root / country).mkdir(exist_ok=True)
    seed_default_openvpn_configs(base_dir, ovpn_root)
    return ovpn_root


def parse_ovpn_file(path: Path, country: str) -> dict:
    """Bir .ovpn dosyasını doğrular; remote IP/host, port ve protokol bilgilerini çıkarır."""
    server_name = path.stem
    server_id = f"{country}/{path.name}"
    result = {
        "id": server_id,
        "country": country,
        "server_name": friendly_server_name(country, server_name),
        "raw_name": server_name,
        "file_name": path.name,
        "path": str(path),
        "remote_host": "",
        "remote_port": 1194,
        "proto": "udp",
        "valid": False,
        "error": "",
    }
    try:
        raw = path.read_text(encoding="utf-8", errors="ignore")
    except OSError as exc:
        result["error"] = f"Dosya okunamadı: {exc}"
        return result

    if len(raw.strip()) < 10:
        result["error"] = "Boş veya eksik .ovpn dosyası"
        return result

    has_client = False
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", ";")):
            continue
        low = stripped.lower()
        if low == "client" or low.startswith("dev ") or low.startswith("remote "):
            if low == "client" or low.startswith("dev "):
                has_client = True
        m_proto = _PROTO_RE.match(stripped)
        if m_proto:
            result["proto"] = "tcp" if m_proto.group(1).lower().startswith("tcp") else "udp"
        if not result["remote_host"]:
            m_rem = _REMOTE_RE.match(stripped)
            if m_rem:
                result["remote_host"] = m_rem.group(1).strip()
                if m_rem.group(2):
                    port_val = int(m_rem.group(2))
                    if 1 <= port_val <= 65535:
                        result["remote_port"] = port_val
                if m_rem.group(3):
                    result["proto"] = "tcp" if m_rem.group(3).lower().startswith("tcp") else "udp"

    if not result["remote_host"]:
        result["error"] = "Geçerli 'remote' satırı bulunamadı"
        return result
    if not has_client:
        result["error"] = "Geçerli OpenVPN istemci yapılandırması değil"
        return result

    result["valid"] = True
    return result


def scan_openvpn_configs(base_dir: Path) -> tuple[list[dict], list[dict]]:
    """OpenVPN\\<ÜlkeAdı>\\*.ovpn yapısını tarar; (geçerli_sunucular, bozuk_dosyalar) döner."""
    root = ensure_openvpn_dirs(base_dir)
    valid: list[dict] = []
    invalid: list[dict] = []

    for sub in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not sub.is_dir():
            continue
        country = sub.name
        for ovpn in sorted(sub.glob("*.ovpn"), key=lambda p: p.name.lower()):
            if not ovpn.is_file():
                continue
            parsed = parse_ovpn_file(ovpn, country)
            if parsed["valid"]:
                valid.append(parsed)
            else:
                invalid.append(parsed)
    return valid, invalid


class VPNHistoryStore:
    """vpn\\history.json (en fazla 5000 kayıt) ve vpn\\scores.json yönetimini sağlar."""

    def __init__(self, vpn_dir: Path):
        self.vpn_dir = Path(vpn_dir)
        self.vpn_dir.mkdir(parents=True, exist_ok=True)
        self.history_path = self.vpn_dir / "history.json"
        self.scores_path = self.vpn_dir / "scores.json"
        self.history: list[dict] = self._load_json(self.history_path, [])
        if not isinstance(self.history, list):
            self.history = []
        raw_scores = self._load_json(self.scores_path, {})
        self.scores_data: dict = raw_scores if isinstance(raw_scores, dict) else {}
        self.scores_data.setdefault("setup_done", False)
        self.scores_data.setdefault("scanned_ids", [])
        self.scores_data.setdefault("servers", {})

    @staticmethod
    def _load_json(path: Path, default):
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return default

    @staticmethod
    def _save_json(path: Path, data):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def is_setup_done(self) -> bool:
        return bool(self.scores_data.get("setup_done", False))

    def get_unscanned_servers(self, servers: list[dict]) -> list[dict]:
        known = set(self.scores_data.get("scanned_ids", []))
        return [s for s in servers if s["id"] not in known]

    def mark_scanned(self, servers: list[dict], pings: dict[str, float | None], mark_setup_done: bool = True):
        known = set(self.scores_data.get("scanned_ids", []))
        srv_map = self.scores_data.setdefault("servers", {})
        now_ts = time.time()
        for srv in servers:
            sid = srv["id"]
            known.add(sid)
            entry = srv_map.setdefault(sid, {"country": srv["country"], "server_name": srv["server_name"]})
            entry["country"] = srv["country"]
            entry["server_name"] = srv["server_name"]
            entry["remote_host"] = srv["remote_host"]
            entry["remote_port"] = srv["remote_port"]
            entry["last_ping_ms"] = pings.get(sid)
            entry["last_scan_ts"] = now_ts
        self.scores_data["scanned_ids"] = sorted(known)
        if mark_setup_done:
            self.scores_data["setup_done"] = True
        self.save_scores()

    def record_attempt(
        self,
        server_id: str,
        country: str,
        server_name: str,
        success: bool,
        duration_sec: float,
        end_reason: str,
        avg_speed_mbps: float | None = None,
        ping_ms: float | None = None,
    ):
        """Bağlanma denemesini history.json'a yazar (5000 kaydı geçince eskileri siler)."""
        rec = {
            "ts": round(time.time(), 1),
            "server_id": server_id,
            "country": country,
            "server_name": server_name,
            "success": bool(success),
            "duration_sec": round(max(0.0, float(duration_sec)), 1),
            "end_reason": str(end_reason),
            "avg_speed_mbps": round(float(avg_speed_mbps), 2) if avg_speed_mbps is not None else None,
            "ping_ms": round(float(ping_ms), 1) if ping_ms is not None else None,
        }
        self.history.append(rec)
        if len(self.history) > MAX_HISTORY_RECORDS:
            self.history = self.history[-MAX_HISTORY_RECORDS:]
        self._save_json(self.history_path, self.history)

        srv_map = self.scores_data.setdefault("servers", {})
        entry = srv_map.setdefault(server_id, {"country": country, "server_name": server_name})
        if ping_ms is not None:
            entry["last_ping_ms"] = round(float(ping_ms), 1)
        if avg_speed_mbps is not None and avg_speed_mbps > 0:
            prev_best = float(entry.get("best_speed_mbps") or 0.0)
            entry["best_speed_mbps"] = round(max(prev_best, float(avg_speed_mbps)), 2)
        self.save_scores()

    def save_scores(self):
        self._save_json(self.scores_path, self.scores_data)

    def get_best_known_speed(self, server_id: str) -> float:
        """Erken çıkış (%85 eşiği) için sunucunun (yoksa tüm sunucuların) geçmiş en iyi hızını döner."""
        srv_map = self.scores_data.get("servers", {})
        own = float((srv_map.get(server_id) or {}).get("best_speed_mbps") or 0.0)
        if own > 0:
            return own
        speeds = [float(v.get("best_speed_mbps") or 0.0) for v in srv_map.values() if v.get("best_speed_mbps")]
        return max(speeds) if speeds else 0.0

    def compute_server_metrics(self, srv: dict, live_ping_ms: float | None = None) -> dict:
        """Puan = geçmiş hız ortalaması × kararlılık çarpanı ÷ (1 + güncel gecikme_ms / 200)."""
        sid = srv["id"]
        now_ts = time.time()
        day_ago = now_ts - 86400.0
        recs = [r for r in self.history if r.get("server_id") == sid]

        saved = self.scores_data.get("servers", {}).get(sid, {})
        ping = live_ping_ms if live_ping_ms is not None else saved.get("last_ping_ms")

        if not recs:
            avg_speed = DEFAULT_SPEED_MBPS
            stability = DEFAULT_STABILITY
            success_rate = 0.0
            drops_24h = 0
            avg_uptime = 0.0
            has_history = False
        else:
            has_history = True
            total = len(recs)
            ok_cnt = sum(1 for r in recs if r.get("success"))
            success_rate = ok_cnt / total
            drops_24h = sum(1 for r in recs if r.get("ts", 0) >= day_ago and r.get("end_reason") == "koptu")
            uptimes = [float(r.get("duration_sec", 0.0)) for r in recs if r.get("success")]
            avg_uptime = (sum(uptimes) / len(uptimes)) if uptimes else 0.0
            speeds = [float(r["avg_speed_mbps"]) for r in recs if r.get("avg_speed_mbps") and r["avg_speed_mbps"] > 0]
            avg_speed = (sum(speeds[-10:]) / len(speeds[-10:])) if speeds else DEFAULT_SPEED_MBPS

            drop_factor = max(0.25, 1.0 - 0.18 * drops_24h)
            uptime_bonus = min(1.15, 0.85 + (avg_uptime / 3600.0) * 0.15)
            stability = max(0.15, min(1.15, (0.35 + 0.65 * success_rate) * drop_factor * uptime_bonus))

        effective_ping = float(ping) if ping is not None else 600.0
        score = (avg_speed * stability) / (1.0 + (effective_ping / 200.0))
        if ping is None:
            score *= 0.35  # Ping yanıtı vermeyen sunucu elenmez ama sıranın sonuna itilir

        latency_label = friendly_latency(float(ping) if ping is not None else None)
        stars, quality_label = friendly_quality(score, has_history, avg_speed if has_history else None)
        drops_text = friendly_drops(drops_24h)
        if drops_24h == 0 and ping is not None and ping <= 120:
            reason_friendly = "Şu an en hızlı ve en kararlı sunucu"
        elif drops_24h == 0:
            reason_friendly = "Son 24 saatte hiç kesilmedi"
        else:
            reason_friendly = f"{quality_label} • {drops_text}"

        return {
            "id": sid,
            "country": srv["country"],
            "server_name": srv["server_name"],
            "remote_host": srv["remote_host"],
            "remote_port": srv["remote_port"],
            "ping_ms": round(float(ping), 1) if ping is not None else None,
            "latency_label": latency_label,
            "avg_speed_mbps": round(avg_speed, 1) if has_history else None,
            "best_speed_mbps": saved.get("best_speed_mbps"),
            "quality_stars": stars,
            "quality_label": quality_label,
            "stability": round(stability, 2),
            "success_rate": round(success_rate * 100.0, 0) if has_history else None,
            "drops_24h": drops_24h,
            "drops_text": drops_text,
            "attempts": len(recs),
            "score": round(score, 2),
            "reason": reason_friendly,
        }

    def rank_servers(self, servers: list[dict], live_pings: dict[str, float | None] | None = None) -> list[dict]:
        """Sunucuları puanlar, çok yüksek gecikmelileri eler ve her ülkeden en az 1 aday öne alır."""
        pings = live_pings or {}
        scored = [self.compute_server_metrics(s, pings.get(s["id"])) for s in servers]

        # Gecikmesi aşırı yüksek olanları ele (ping=None olanlar elenmez, sona konur)
        kept = [m for m in scored if m["ping_ms"] is None or m["ping_ms"] <= MAX_ACCEPTABLE_PING_MS]
        if not kept:
            kept = scored

        # Ping yanıtı verenleri puana göre, vermeyenleri en sona sırala
        kept.sort(key=lambda m: (m["ping_ms"] is None, -m["score"]))

        # Ülke çeşitliliği: her ülkeden en iyi 1 sunucuyu üst aday havuzuna taşı
        seen_countries: set[str] = set()
        diverse_top: list[dict] = []
        rest: list[dict] = []
        for item in kept:
            if item["country"] not in seen_countries:
                seen_countries.add(item["country"])
                diverse_top.append(item)
            else:
                rest.append(item)

        ordered = diverse_top + rest
        for idx, item in enumerate(ordered, start=1):
            item["rank"] = idx

        # Güncel puanları scores.json'a işle
        srv_map = self.scores_data.setdefault("servers", {})
        for item in ordered:
            e = srv_map.setdefault(item["id"], {})
            e.update({
                "country": item["country"],
                "server_name": item["server_name"],
                "last_ping_ms": item["ping_ms"],
                "score": item["score"],
                "reason": item["reason"],
            })
        self.save_scores()
        return ordered
