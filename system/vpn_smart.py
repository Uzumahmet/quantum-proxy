# -*- coding: utf-8 -*-
"""Hızlı ve akıllı VPN bağlanma orkestratörü: önbellekli gecikme taraması, hızlı tek adım bağlantı ve isteğe bağlı hız testi."""

import threading
import time
from pathlib import Path

from system.netinfo import hotspot_adaptoru
from system.openvpn import DEFAULT_OPENVPN_EXE, OpenVPNManager
from system.vpn_probe import measure_all_latencies, measure_download_speed_mbps, measure_latency_ms
from system.vpn_store import VPNHistoryStore, scan_openvpn_configs

MAX_CANDIDATE_ATTEMPTS = 6
SPEED_TEST_TOP_K = 2
CONNECT_TRY_TIMEOUT = 16.0
FAST_PING_CACHE_SEC = 300.0
EARLY_EXIT_RATIO = 0.80
EARLY_EXIT_GOOD_MBPS = 25.0


class SmartConnectController:
    """İlk kurulum taraması ve hızlı VPN bağlanma akışını arka planda arayüzü dondurmadan yürütür."""

    def __init__(self, base_dir: Path, vpn: OpenVPNManager, store: VPNHistoryStore, on_hotspot_warn=None):
        self.base_dir = Path(base_dir)
        self.vpn = vpn
        self.store = store
        self._on_hotspot_warn = on_hotspot_warn

        self._lock = threading.Lock()
        self._cancel_evt = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_probe_ts: float = 0.0
        self._last_probe_pings: dict[str, float | None] = {}

        self.busy: bool = False
        self.is_setup: bool = False
        self.title: str = ""
        self.detail: str = ""
        self.progress: int = 0
        self.scanned_done: int = 0
        self.scanned_total: int = 0
        self.last_error: str = ""
        self.hotspot_warning: str = ""
        self.ranked: list[dict] = []
        self.invalid_files: list[dict] = []
        self.refresh_scoreboard()

    def refresh_scoreboard(self) -> tuple[list[dict], list[dict]]:
        """OpenVPN\\ klasörünü tarar ve güncel sunucu puan tablosunu oluşturur."""
        valid, invalid = scan_openvpn_configs(self.base_dir)
        ranked = self.store.rank_servers(valid) if valid else []
        with self._lock:
            self.ranked = ranked
            self.invalid_files = invalid
        return valid, invalid

    def _set_progress(self, title: str, detail: str, pct: int, done: int = 0, total: int = 0):
        with self._lock:
            self.title = title
            self.detail = detail
            self.progress = max(0, min(100, int(pct)))
            self.scanned_done = done
            self.scanned_total = total

    def cancel(self):
        """Bağlanma sürecini iptal eder ve varsa yarıda kalan OpenVPN sürecini temiz keser."""
        self._cancel_evt.set()
        self.vpn.disconnect(wait=False, end_reason="kullanıcı kesti")
        with self._lock:
            self.busy = False
            self.title = ""
            self.detail = ""

    def start(
        self,
        exe_path: str,
        username: str,
        password: str,
        speed_test_enabled: bool = False,
        locked_server_id: str = "",
        launcher=None,
    ) -> tuple[bool, str]:
        """Hızlı VPN bağlanma sürecini arka plan iş parçacığında başlatır."""
        with self._lock:
            if self.busy:
                return False, "Bağlanma işlemi zaten sürüyor."

        exe_p = Path((exe_path or DEFAULT_OPENVPN_EXE).strip())
        if not exe_p.is_file() or exe_p.suffix.lower() != ".exe":
            msg = "OpenVPN (openvpn.exe) bulunamadı. Lütfen geçerli dosya yolunu seçin."
            with self._lock:
                self.last_error = msg
            return False, msg

        valid, _ = self.refresh_scoreboard()
        if not valid:
            msg = (
                "OpenVPN\\ klasöründe geçerli .ovpn dosyası bulunamadı. "
                "OpenVPN\\Hollanda, Romanya, Norveç, Polonya veya İsviçre klasörlerine .ovpn dosyalarınızı ekleyin."
            )
            with self._lock:
                self.last_error = msg
            return False, msg

        self._cancel_evt.clear()
        with self._lock:
            self.busy = True
            self.is_setup = not self.store.is_setup_done()
            self.last_error = ""
            self.hotspot_warning = ""
            self.progress = 8
            self.title = "İlk kurulum yapılıyor" if self.is_setup else "Bağlanılıyor..."
            self.detail = "En hızlı sunucu hazırlanıyor..."

        self._thread = threading.Thread(
            target=self._run_flow,
            args=(str(exe_p), valid, username, password, bool(speed_test_enabled), locked_server_id, launcher),
            daemon=True,
        )
        self._thread.start()
        return True, "Güvenli bağlantı başlatılıyor..."

    def _pick_fast_probe_subset(self, servers: list[dict], per_country: int = 2) -> list[dict]:
        """Önceden sıralanmış sunuculardan ülke başına en iyi 2 adayı (en fazla 10 sunucu) seçer."""
        pre_ranked = self.store.rank_servers(servers)
        srv_by_id = {s["id"]: s for s in servers}
        chosen: list[dict] = []
        counts: dict[str, int] = {}
        for row in pre_ranked:
            c = row["country"]
            if counts.get(c, 0) >= per_country:
                continue
            srv = srv_by_id.get(row["id"])
            if srv:
                chosen.append(srv)
                counts[c] = counts.get(c, 0) + 1
            if len(chosen) >= 10:
                break
        return chosen or servers[:10]

    def _run_flow(
        self,
        exe_path: str,
        servers: list[dict],
        username: str,
        password: str,
        speed_test_enabled: bool,
        locked_server_id: str,
        launcher,
    ):
        try:
            srv_by_id = {s["id"]: s for s in servers}

            # Kilitli sunucu varsa tarama beklemeden anında ona bağlan
            if locked_server_id and locked_server_id in srv_by_id:
                self._connect_locked(exe_path, srv_by_id[locked_server_id], username, password, launcher)
                return

            live_pings: dict[str, float | None] | None = None

            # 0) İlk kurulum (yalnızca bir kez — sonuç doğrudan kullanılır, ikinci kez taranmaz!)
            if not self.store.is_setup_done():
                live_pings = self._run_initial_setup(servers)
                if self._cancel_evt.is_set():
                    return
            else:
                new_srvs = self.store.get_unscanned_servers(servers)
                if new_srvs:
                    self._set_progress("Yeni sunucular kontrol ediliyor", f"{len(new_srvs)} yeni sunucu ekleniyor...", 18)
                    new_pings = measure_all_latencies(new_srvs, max_total_sec=2.0, cancel_evt=self._cancel_evt)
                    self.store.mark_scanned(new_srvs, new_pings, mark_setup_done=True)

            # 1) Hızlı gecikme yoklaması (5 dk içinde tarandıysa anında önbellekten geç, yoksa en iyi 10 adayı ~1.5 sn'de yokla)
            if live_pings is None:
                age = time.monotonic() - self._last_probe_ts
                if self._last_probe_pings and age < FAST_PING_CACHE_SEC:
                    live_pings = dict(self._last_probe_pings)
                else:
                    subset = self._pick_fast_probe_subset(servers, per_country=2)
                    self._set_progress("En hızlı sunucu seçiliyor", f"En iyi {len(subset)} aday kontrol ediliyor...", 22)
                    live_pings = measure_all_latencies(subset, max_total_sec=1.6, cancel_evt=self._cancel_evt)
                    if self._cancel_evt.is_set():
                        return
                    self._last_probe_pings = dict(live_pings)
                    self._last_probe_ts = time.monotonic()

            # 2) Puanla ve sırala
            ranked = self.store.rank_servers(servers, live_pings)
            with self._lock:
                self.ranked = ranked

            # 3) Varsayılan: Hızlı tek-adım bağlantı; isteğe bağlı: Hız testli seçim
            if speed_test_enabled:
                self._stage3_with_speed_test(exe_path, ranked, srv_by_id, username, password, launcher)
            else:
                self._stage3_fast_connect(exe_path, ranked, srv_by_id, username, password, launcher)
        finally:
            with self._lock:
                self.busy = False
                self.is_setup = False

    def _run_initial_setup(self, servers: list[dict]) -> dict[str, float | None]:
        total = len(servers)

        def _on_setup(done, tot, name):
            self._set_progress("İlk kurulum yapılıyor", f"{done}/{tot} sunucu kontrol edildi • {name}", 8 + int((done / max(1, tot)) * 30), done, tot)

        self._set_progress("İlk kurulum yapılıyor", f"0/{total} sunucu kontrol edildi", 8, 0, total)
        pings = measure_all_latencies(servers, max_total_sec=min(5.0, max(2.5, total * 0.12)), on_progress=_on_setup, cancel_evt=self._cancel_evt)
        if not self._cancel_evt.is_set():
            self.store.mark_scanned(servers, pings, mark_setup_done=True)
            self._last_probe_pings = dict(pings)
            self._last_probe_ts = time.monotonic()
        return pings

    def _connect_locked(self, exe_path: str, srv: dict, username: str, password: str, launcher):
        self._set_progress("Bağlanılıyor...", f"{srv['country']} • {srv['server_name']}", 65)
        ok, msg = self.vpn.connect_server(
            exe_path, srv, username, password, timeout_sec=CONNECT_TRY_TIMEOUT, reason="Kilitli sunucu", launcher=launcher
        )
        if not ok or not self.vpn.wait_until_connected(CONNECT_TRY_TIMEOUT, self._cancel_evt):
            err = self.vpn.last_error or msg or "Kilitli sunucuya bağlanılamadı."
            self.vpn.disconnect(wait=True, end_reason="başarısız")
            with self._lock:
                self.last_error = err
            return
        self._verify_hotspot_alive()

    def _stage3_with_speed_test(self, exe_path, ranked, srv_by_id, username, password, launcher):
        tested: list[tuple[dict, float, float | None]] = []
        current_connected_id = ""
        attempts = 0
        consec_auth_fails = 0

        for cand in ranked[:MAX_CANDIDATE_ATTEMPTS]:
            if self._cancel_evt.is_set():
                return
            if len(tested) >= SPEED_TEST_TOP_K:
                break
            srv = srv_by_id.get(cand["id"])
            if not srv:
                continue
            attempts += 1
            pct = 40 + int((len(tested) / SPEED_TEST_TOP_K) * 42)
            self._set_progress(
                f"Sunucu test ediliyor ({len(tested) + 1}/{SPEED_TEST_TOP_K})",
                f"{srv['country']} • {srv['server_name']} bağlanıyor...",
                pct,
            )
            ok, _ = self.vpn.connect_server(
                exe_path, srv, username, password, timeout_sec=CONNECT_TRY_TIMEOUT, reason=cand["reason"], launcher=launcher, auto_record=False
            )
            if not ok or not self.vpn.wait_until_connected(CONNECT_TRY_TIMEOUT, self._cancel_evt):
                auth_fail = bool(self.vpn.last_auth_failed)
                self.vpn.disconnect(wait=True, end_reason="yetki reddi" if auth_fail else "başarısız")
                self.store.record_attempt(
                    srv["id"], srv["country"], srv["server_name"], False, 0.0,
                    "yetki reddi" if auth_fail else "başarısız", None, cand["ping_ms"],
                )
                if auth_fail:
                    consec_auth_fails += 1
                    if consec_auth_fails >= 2:
                        with self._lock:
                            self.last_error = "Kimlik doğrulama hatası: OpenVPN kullanıcı adı veya şifre geçersiz."
                        return
                else:
                    consec_auth_fails = 0
                continue

            consec_auth_fails = 0
            current_connected_id = srv["id"]
            self._set_progress(
                f"Hız ölçülüyor ({len(tested) + 1}/{SPEED_TEST_TOP_K})",
                f"{srv['country']} • {srv['server_name']}...",
                pct + 10,
            )
            speed_mbps = measure_download_speed_mbps(2.5, cancel_evt=self._cancel_evt)
            if self._cancel_evt.is_set():
                self.vpn.disconnect(wait=True, end_reason="kullanıcı kesti")
                return
            ping_ms = measure_latency_ms(srv["remote_host"], srv["remote_port"], srv["proto"], 0.8) or cand["ping_ms"]
            self.store.record_attempt(srv["id"], srv["country"], srv["server_name"], True, 2.5, "değiştirildi", speed_mbps, ping_ms)
            tested.append((srv, speed_mbps, ping_ms))

            best_hist = self.store.get_best_known_speed(srv["id"])
            if speed_mbps >= EARLY_EXIT_GOOD_MBPS or (best_hist > 0 and speed_mbps >= best_hist * EARLY_EXIT_RATIO):
                self._finalize_winner(srv, speed_mbps, ping_ms, already_connected=True, exe_path=exe_path, username=username, password=password, launcher=launcher)
                return

        if not tested:
            with self._lock:
                self.last_error = f"Denenen {attempts} sunucudan hiçbirine bağlanılamadı. Ağınızı veya kimlik bilgilerinizi kontrol edin."
            return

        best_srv, best_spd, best_ping = max(tested, key=lambda x: x[1])
        already = (best_srv["id"] == current_connected_id and self.vpn.state == "Bağlı")
        self._finalize_winner(best_srv, best_spd, best_ping, already, exe_path, username, password, launcher)

    def _stage3_fast_connect(self, exe_path, ranked, srv_by_id, username, password, launcher):
        """Hızlı tek-adım bağlantı: en iyi adaya anında bağlanır, başarısız olursa sıradakine geçer."""
        consec_auth_fails = 0
        last_err = ""
        for idx, cand in enumerate(ranked[:MAX_CANDIDATE_ATTEMPTS], start=1):
            if self._cancel_evt.is_set():
                return
            srv = srv_by_id.get(cand["id"])
            if not srv:
                continue
            self._set_progress(
                "Bağlanılıyor..." if idx == 1 else f"Yedek sunucu deneniyor ({idx}/{min(len(ranked), MAX_CANDIDATE_ATTEMPTS)})",
                f"{srv['country']} • {srv['server_name']}",
                45 + idx * 8,
            )
            ok, msg = self.vpn.connect_server(
                exe_path, srv, username, password, timeout_sec=CONNECT_TRY_TIMEOUT, reason=cand["reason"], launcher=launcher, auto_record=False
            )
            if ok and self.vpn.wait_until_connected(CONNECT_TRY_TIMEOUT, self._cancel_evt):
                self.vpn.enable_session_recording()
                self._verify_hotspot_alive()
                self.refresh_scoreboard()
                return
            auth_fail = bool(self.vpn.last_auth_failed)
            last_err = self.vpn.last_error or msg or last_err
            self.vpn.disconnect(wait=True, end_reason="yetki reddi" if auth_fail else "başarısız")
            self.store.record_attempt(
                srv["id"], srv["country"], srv["server_name"], False, 0.0,
                "yetki reddi" if auth_fail else "başarısız", None, cand["ping_ms"],
            )
            if auth_fail:
                consec_auth_fails += 1
                if consec_auth_fails >= 2:
                    with self._lock:
                        self.last_error = "Kimlik doğrulama hatası: OpenVPN kullanıcı adı veya şifre geçersiz."
                    return
            else:
                consec_auth_fails = 0

        with self._lock:
            self.last_error = last_err or "VPN sunucusuna bağlanılamadı. İnternet bağlantınızı veya hesap bilgilerinizi kontrol edin."

    def _finalize_winner(self, srv, speed_mbps, ping_ms, already_connected, exe_path, username, password, launcher):
        metrics = self.store.compute_server_metrics(srv, ping_ms)
        reason = "Şu an en hızlı ve en kararlı sunucu" if metrics["drops_24h"] == 0 else metrics["drops_text"]
        if already_connected:
            with self.vpn._lock:
                self.vpn.selection_reason = reason
            self.vpn.enable_session_recording()
            self._set_progress("Güvenli bağlantı açık", f"{srv['country']} • {srv['server_name']}", 100)
        else:
            self._set_progress("En iyi sunucuya geçiliyor", f"{srv['country']} • {srv['server_name']}", 90)
            ok, _ = self.vpn.connect_server(exe_path, srv, username, password, timeout_sec=CONNECT_TRY_TIMEOUT, reason=reason, launcher=launcher)
            if not ok or not self.vpn.wait_until_connected(CONNECT_TRY_TIMEOUT, self._cancel_evt):
                with self._lock:
                    self.last_error = "Seçilen sunucuya geçilemedi."
                return
        self._verify_hotspot_alive()
        self.refresh_scoreboard()

    def _verify_hotspot_alive(self):
        """Bağlandıktan sonra Mobil Etkin Nokta adaptörünün hâlâ ayakta olduğunu doğrular."""
        hs = hotspot_adaptoru()
        if hs.get("status") != "açık" or not hs.get("ip"):
            msg = "Hotspot'u kapatıp açın."
            with self._lock:
                self.hotspot_warning = msg
            if self._on_hotspot_warn:
                self._on_hotspot_warn(msg)
        else:
            with self._lock:
                self.hotspot_warning = ""

    def get_snapshot(self) -> dict:
        with self._lock:
            return {
                "busy": self.busy,
                "is_setup": self.is_setup,
                "title": self.title,
                "detail": self.detail,
                "progress": self.progress,
                "scanned_done": self.scanned_done,
                "scanned_total": self.scanned_total,
                "last_error": self.last_error,
                "hotspot_warning": self.hotspot_warning,
                "setup_done": self.store.is_setup_done(),
                "servers": list(self.ranked),
                "invalid_count": len(self.invalid_files),
                "invalid_files": [{"file": f["file_name"], "country": f["country"], "error": f["error"]} for f in self.invalid_files],
                "openvpn_dir": str(self.base_dir / "OpenVPN"),
            }
