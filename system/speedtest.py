# -*- coding: utf-8 -*-
"""İnternet hız testi motoru (yalnızca standart kütüphane): Ping, Jitter, çok akışlı İndirme ve Yükleme ölçümü."""

import datetime
import http.client
import json
import socket
import ssl
import statistics
import threading
import time
from pathlib import Path

_CF_HOST = "speed.cloudflare.com"
_FALLBACK_HOST = "proof.ovh.net"
_FALLBACK_PATH = "/files/10Mb.dat"
_CHUNK_SIZE = 65536
_UPLOAD_CHUNK = b"\x5a" * _CHUNK_SIZE
_MAX_HISTORY = 20

# Yaygın Cloudflare veri merkezi kodları için okunaklı şehir adları
_COLO_NAMES = {
    "IST": "İstanbul",
    "ANK": "Ankara",
    "ADB": "İzmir",
    "AMS": "Amsterdam",
    "FRA": "Frankfurt",
    "LHR": "Londra",
    "CDG": "Paris",
    "ZRH": "Zürih",
    "VIE": "Viyana",
    "WAW": "Varşova",
    "OTP": "Bükreş",
    "SOF": "Sofya",
    "OSL": "Oslo",
    "ARN": "Stockholm",
    "CPH": "Kopenhag",
    "BRU": "Brüksel",
    "MXP": "Milano",
    "MAD": "Madrid",
    "PRG": "Prag",
    "BUD": "Budapeşte",
    "ATH": "Atina",
}


def _quality_label(dl_mbps: float, ping_ms: float) -> str:
    if dl_mbps >= 80.0 and (ping_ms <= 0 or ping_ms <= 60.0):
        return "Çok İyi"
    if dl_mbps >= 30.0 and (ping_ms <= 0 or ping_ms <= 100.0):
        return "İyi"
    if dl_mbps >= 10.0:
        return "Orta"
    return "Yavaş"


def _make_ssl_ctx() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    return ctx


class SpeedTestRunner:
    """Kullanıcı tetiklediğinde arka planda gecikme, indirme ve yükleme hızını ölçer ve geçmişi saklar."""

    def __init__(self, base_dir: Path):
        self.base_dir = Path(base_dir)
        self.history_path = self.base_dir / "speedtest_history.json"
        self._lock = threading.Lock()
        self._cancel_evt = threading.Event()
        self._thread: threading.Thread | None = None
        self._history: list[dict] = self._load_history()
        self._state: dict = self._idle_state()

    def _idle_state(self) -> dict:
        last = self._history[0] if self._history else None
        return {
            "running": False,
            "phase": "idle",        # idle | ping | download | upload | done | cancelled | error
            "phase_label": "Ölçüme hazır",
            "progress": 0,
            "live_mbps": 0.0,
            "ping_ms": last["ping_ms"] if last else 0.0,
            "jitter_ms": last["jitter_ms"] if last else 0.0,
            "download_mbps": last["download_mbps"] if last else 0.0,
            "upload_mbps": last["upload_mbps"] if last else 0.0,
            "server_loc": last.get("server_loc", "") if last else "",
            "route_label": last.get("route_label", "") if last else "",
            "quality": last.get("quality", "") if last else "",
            "dl_samples": [],
            "ul_samples": [],
            "error": "",
            "has_result": bool(last),
        }

    def _load_history(self) -> list[dict]:
        if not self.history_path.is_file():
            return []
        try:
            raw = json.loads(self.history_path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                return [item for item in raw if isinstance(item, dict)][:_MAX_HISTORY]
        except Exception:
            pass
        return []

    def _save_history(self):
        try:
            self.base_dir.mkdir(parents=True, exist_ok=True)
            self.history_path.write_text(
                json.dumps(self._history[:_MAX_HISTORY], indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            pass

    def get_snapshot(self, light=False) -> dict:
        with self._lock:
            snap = dict(self._state)
            snap["dl_samples"] = list(self._state.get("dl_samples", []))
            snap["ul_samples"] = list(self._state.get("ul_samples", []))
            if not light or not snap.get("running"):
                snap["history"] = [dict(h) for h in self._history]
            return snap

    def clear_history(self):
        with self._lock:
            self._history = []
            if not self._state["running"]:
                self._state = self._idle_state()
        self._save_history()

    def cancel(self):
        self._cancel_evt.set()

    def start(self, via_vpn: bool = False, route_label: str = "Doğrudan bağlantı", light=False) -> tuple[bool, str]:
        with self._lock:
            if self._state["running"]:
                return False, "Hız testi zaten çalışıyor."
            self._cancel_evt.clear()
            self._state = {
                "running": True,
                "phase": "ping",
                "phase_label": "Sunucuya bağlanılıyor ve gecikme ölçülüyor...",
                "progress": 4,
                "live_mbps": 0.0,
                "ping_ms": 0.0,
                "jitter_ms": 0.0,
                "download_mbps": 0.0,
                "upload_mbps": 0.0,
                "server_loc": "",
                "light": light,
                "route_label": route_label or ("VPN üzerinden" if via_vpn else "Doğrudan bağlantı"),
                "quality": "",
                "dl_samples": [],
                "ul_samples": [],
                "error": "",
                "has_result": False,
            }
        self._thread = threading.Thread(
            target=self._run_worker,
            args=(bool(via_vpn), route_label, bool(light)),
            daemon=True,
        )
        self._thread.start()
        return True, "Hız testi başlatıldı."

    def _update(self, **kwargs):
        with self._lock:
            self._state.update(kwargs)

    def _measure_ping(self) -> tuple[float, float, str]:
        """Cloudflare uç noktasına kalıcı TLS bağlantısı açıp 6 hafif istek ile Ping + Jitter ölçer."""
        ctx = _make_ssl_ctx()
        conn = http.client.HTTPSConnection(_CF_HOST, 443, timeout=7, context=ctx)
        loc = "Cloudflare"
        rtts: list[float] = []
        try:
            # 1) TLS ısınma + veri merkezi kodu
            conn.request("GET", "/cdn-cgi/trace", headers={"User-Agent": "QuantumProxy/3.0", "Connection": "keep-alive"})
            resp = conn.getresponse()
            body = resp.read(2048).decode("utf-8", errors="ignore")
            for line in body.splitlines():
                if line.startswith("colo="):
                    code = line.split("=", 1)[1].strip().upper()
                    city = _COLO_NAMES.get(code, code)
                    loc = f"Cloudflare ({city})" if city else "Cloudflare"
                    break
            self._update(server_loc=loc, progress=10)

            # 2) 6 adet saf RTT ölçümü
            for idx in range(6):
                if self._cancel_evt.is_set():
                    return 0.0, 0.0, loc
                t0 = time.perf_counter()
                conn.request("GET", "/__down?bytes=0", headers={"User-Agent": "QuantumProxy/3.0", "Connection": "keep-alive"})
                r = conn.getresponse()
                r.read()
                dt_ms = (time.perf_counter() - t0) * 1000.0
                rtts.append(dt_ms)
                cur_ping = round(statistics.median(rtts), 1)
                self._update(ping_ms=cur_ping, progress=10 + int((idx + 1) * 10 / 6))
        finally:
            try:
                conn.close()
            except Exception:
                pass

        if not rtts:
            return 0.0, 0.0, loc
        trimmed = rtts[1:] if len(rtts) >= 4 else rtts
        ping_ms = round(statistics.median(trimmed), 1)
        diffs = [abs(trimmed[i] - trimmed[i - 1]) for i in range(1, len(trimmed))]
        jitter_ms = round(statistics.mean(diffs), 1) if diffs else 0.0
        return ping_ms, jitter_ms, loc

    def _measure_download(self, duration_sec: float = 5.8, streams: int = 3) -> float:
        """Çok akışlı HTTPS indirme ile anlık ve ortalama indirme hızını (Mbps) ölçer."""
        total_bytes = 0
        bytes_lock = threading.Lock()
        ctx = _make_ssl_ctx()
        deadline = time.monotonic() + duration_sec
        stop_local = threading.Event()
        errors: list[str] = []

        def _worker(use_fallback: bool = False):
            nonlocal total_bytes
            host = _FALLBACK_HOST if use_fallback else _CF_HOST
            path = _FALLBACK_PATH if use_fallback else "/__down?bytes=25000000"
            while not self._cancel_evt.is_set() and not stop_local.is_set() and time.monotonic() < deadline:
                conn = http.client.HTTPSConnection(host, 443, timeout=7, context=ctx)
                try:
                    conn.request("GET", path, headers={"User-Agent": "QuantumProxy/3.0", "Cache-Control": "no-cache"})
                    resp = conn.getresponse()
                    if resp.status >= 400:
                        errors.append(f"HTTP {resp.status}")
                        break
                    while not self._cancel_evt.is_set() and not stop_local.is_set() and time.monotonic() < deadline:
                        chunk = resp.read(_CHUNK_SIZE)
                        if not chunk:
                            break
                        with bytes_lock:
                            total_bytes += len(chunk)
                except Exception as exc:
                    errors.append(str(exc))
                    break
                finally:
                    try:
                        conn.close()
                    except Exception:
                        pass

        threads = [threading.Thread(target=_worker, args=(False,), daemon=True) for _ in range(streams)]
        t_start = time.monotonic()
        for th in threads:
            th.start()

        history_pts: list[tuple[float, int]] = [(t_start, 0)]
        warmup_done = False
        warmup_t = t_start
        warmup_b = 0
        samples: list[float] = []

        while time.monotonic() < deadline and not self._cancel_evt.is_set():
            time.sleep(0.20)
            now = time.monotonic()
            with bytes_lock:
                cur_b = total_bytes
            history_pts.append((now, cur_b))
            if not warmup_done and (now - t_start) >= 0.65 and cur_b > 0:
                warmup_done = True
                warmup_t = now
                warmup_b = cur_b

            # Son ~0.8 sn penceresiyle pürüzsüz anlık hız
            ref_t, ref_b = history_pts[0]
            for pt_t, pt_b in reversed(history_pts):
                if now - pt_t >= 0.75:
                    ref_t, ref_b = pt_t, pt_b
                    break
            dt = max(0.05, now - ref_t)
            inst_mbps = round(((cur_b - ref_b) * 8.0) / dt / 1_000_000.0, 2)
            samples.append(inst_mbps)
            frac = min(1.0, (now - t_start) / duration_sec)
            self._update(
                live_mbps=inst_mbps,
                download_mbps=inst_mbps,
                dl_samples=samples[-32:],
                progress=20 + int(frac * 40),
            )
            if all(not th.is_alive() for th in threads):
                break

        stop_local.set()
        for th in threads:
            th.join(timeout=1.5)

        t_end = time.monotonic()
        with bytes_lock:
            end_b = total_bytes

        # Cloudflare hiç veri vermediyse yedek sunucuyu dene
        if end_b == 0 and not self._cancel_evt.is_set():
            stop_local.clear()
            deadline = time.monotonic() + 4.0
            fb_start = time.monotonic()
            fb_th = threading.Thread(target=_worker, args=(True,), daemon=True)
            fb_th.start()
            while time.monotonic() < deadline and fb_th.is_alive() and not self._cancel_evt.is_set():
                time.sleep(0.25)
                with bytes_lock:
                    cur_b = total_bytes
                dt = max(0.05, time.monotonic() - fb_start)
                inst = round((cur_b * 8.0) / dt / 1_000_000.0, 2)
                self._update(live_mbps=inst, download_mbps=inst)
            stop_local.set()
            fb_th.join(timeout=1.5)
            with bytes_lock:
                end_b = total_bytes
            dt_fb = max(0.1, time.monotonic() - fb_start)
            return round((end_b * 8.0) / dt_fb / 1_000_000.0, 2) if end_b > 0 else 0.0

        if warmup_done and (t_end - warmup_t) >= 0.8 and end_b > warmup_b:
            final_mbps = ((end_b - warmup_b) * 8.0) / (t_end - warmup_t) / 1_000_000.0
        else:
            final_mbps = (end_b * 8.0) / max(0.1, t_end - t_start) / 1_000_000.0
        return round(max(0.0, final_mbps), 2)

    def _measure_upload(self, duration_sec: float = 4.8, streams: int = 2) -> float:
        """Çok akışlı HTTPS POST ile anlık ve ortalama yükleme hızını (Mbps) ölçer."""
        total_bytes = 0
        bytes_lock = threading.Lock()
        ctx = _make_ssl_ctx()
        deadline = time.monotonic() + duration_sec
        stop_local = threading.Event()
        post_size = 2_097_152  # Her istekte 2 MB (32 x 64 KB)

        def _worker():
            nonlocal total_bytes
            while not self._cancel_evt.is_set() and not stop_local.is_set() and time.monotonic() < deadline:
                conn = http.client.HTTPSConnection(_CF_HOST, 443, timeout=7, context=ctx)
                try:
                    conn.putrequest("POST", "/__up")
                    conn.putheader("User-Agent", "QuantumProxy/3.0")
                    conn.putheader("Content-Type", "application/octet-stream")
                    conn.putheader("Content-Length", str(post_size))
                    conn.endheaders()
                    sent = 0
                    while sent < post_size and not self._cancel_evt.is_set() and not stop_local.is_set() and time.monotonic() < deadline:
                        to_send = _UPLOAD_CHUNK if (post_size - sent) >= _CHUNK_SIZE else _UPLOAD_CHUNK[: post_size - sent]
                        conn.send(to_send)
                        sent += len(to_send)
                        with bytes_lock:
                            total_bytes += len(to_send)
                    if sent == post_size and not self._cancel_evt.is_set() and not stop_local.is_set():
                        try:
                            resp = conn.getresponse()
                            resp.read(256)
                        except Exception:
                            pass
                except Exception:
                    break
                finally:
                    try:
                        conn.close()
                    except Exception:
                        pass

        threads = [threading.Thread(target=_worker, daemon=True) for _ in range(streams)]
        t_start = time.monotonic()
        for th in threads:
            th.start()

        history_pts: list[tuple[float, int]] = [(t_start, 0)]
        warmup_done = False
        warmup_t = t_start
        warmup_b = 0
        samples: list[float] = []

        while time.monotonic() < deadline and not self._cancel_evt.is_set():
            time.sleep(0.20)
            now = time.monotonic()
            with bytes_lock:
                cur_b = total_bytes
            history_pts.append((now, cur_b))
            if not warmup_done and (now - t_start) >= 0.55 and cur_b > 0:
                warmup_done = True
                warmup_t = now
                warmup_b = cur_b

            ref_t, ref_b = history_pts[0]
            for pt_t, pt_b in reversed(history_pts):
                if now - pt_t >= 0.75:
                    ref_t, ref_b = pt_t, pt_b
                    break
            dt = max(0.05, now - ref_t)
            inst_mbps = round(((cur_b - ref_b) * 8.0) / dt / 1_000_000.0, 2)
            samples.append(inst_mbps)
            frac = min(1.0, (now - t_start) / duration_sec)
            self._update(
                live_mbps=inst_mbps,
                upload_mbps=inst_mbps,
                ul_samples=samples[-32:],
                progress=60 + int(frac * 38),
            )
            if all(not th.is_alive() for th in threads):
                break

        stop_local.set()
        for th in threads:
            th.join(timeout=1.5)

        t_end = time.monotonic()
        with bytes_lock:
            end_b = total_bytes
        if end_b <= 0:
            return 0.0
        if warmup_done and (t_end - warmup_t) >= 0.6 and end_b > warmup_b:
            final_mbps = ((end_b - warmup_b) * 8.0) / (t_end - warmup_t) / 1_000_000.0
        else:
            final_mbps = (end_b * 8.0) / max(0.1, t_end - t_start) / 1_000_000.0
        return round(max(0.0, final_mbps), 2)

    def _run_worker(self, via_vpn: bool, route_label: str, light=False):
        try:
            # 1) Ping & Jitter
            ping_ms, jitter_ms, server_loc = self._measure_ping()
            if self._cancel_evt.is_set():
                self._update(running=False, phase="cancelled", phase_label="Hız testi iptal edildi", live_mbps=0.0)
                return
            self._update(
                phase="download",
                phase_label="İndirme hızı ölçülüyor...",
                ping_ms=ping_ms,
                jitter_ms=jitter_ms,
                server_loc=server_loc,
                progress=20,
            )

            # 2) Download
            dl_mbps = self._measure_download(streams=1) if light else self._measure_download()
            if self._cancel_evt.is_set():
                self._update(running=False, phase="cancelled", phase_label="Hız testi iptal edildi", live_mbps=0.0)
                return
            if dl_mbps <= 0.0:
                self._update(
                    running=False,
                    phase="error",
                    phase_label="Ölçüm tamamlanamadı",
                    error="Hız testi sunucusuna ulaşılamadı. İnternet veya VPN bağlantınızı kontrol edin.",
                    live_mbps=0.0,
                )
                return

            self._update(
                phase="upload",
                phase_label="Yükleme hızı ölçülüyor...",
                download_mbps=dl_mbps,
                live_mbps=0.0,
                progress=60,
            )

            # 3) Upload
            ul_mbps = self._measure_upload(streams=1) if light else self._measure_upload()
            if self._cancel_evt.is_set():
                self._update(running=False, phase="cancelled", phase_label="Hız testi iptal edildi", live_mbps=0.0)
                return

            quality = _quality_label(dl_mbps, ping_ms)
            now_dt = datetime.datetime.now()
            rec = {
                "ts": int(now_dt.timestamp()),
                "time_label": now_dt.strftime("%d.%m %H:%M"),
                "ping_ms": ping_ms,
                "jitter_ms": jitter_ms,
                "download_mbps": dl_mbps,
                "upload_mbps": ul_mbps,
                "via_vpn": bool(via_vpn),
                "light": light,
                "route_label": route_label or ("VPN üzerinden" if via_vpn else "Doğrudan bağlantı"),
                "server_loc": server_loc,
                "quality": quality,
            }
            with self._lock:
                self._history.insert(0, rec)
                self._history = self._history[:_MAX_HISTORY]
                self._state.update({
                    "running": False,
                    "phase": "done",
                    "phase_label": f"Ölçüm tamamlandı • {quality}",
                    "progress": 100,
                    "live_mbps": dl_mbps,
                    "ping_ms": ping_ms,
                    "jitter_ms": jitter_ms,
                    "download_mbps": dl_mbps,
                    "upload_mbps": ul_mbps,
                    "server_loc": server_loc,
                    "quality": quality,
                    "error": "",
                    "has_result": True,
                })
            self._save_history()
        except (socket.timeout, OSError, http.client.HTTPException) as exc:
            self._update(
                running=False,
                phase="error",
                phase_label="Bağlantı hatası",
                error=f"Hız testi sunucusuna bağlanılamadı: {exc}",
                live_mbps=0.0,
            )
        except Exception as exc:
            self._update(
                running=False,
                phase="error",
                phase_label="Ölçüm hatası",
                error=f"Beklenmeyen hata: {exc}",
                live_mbps=0.0,
            )
