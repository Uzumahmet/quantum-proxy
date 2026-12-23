# -*- coding: utf-8 -*-
"""Paralel sunucu gecikme ölçümü (ICMP ping + TCP/UDP yedek) ve isteğe bağlı 4 sn indirme hızı testi."""

import concurrent.futures
import re
import socket
import threading
import time
import urllib.request

from system.shell import run_hidden

SPEED_TEST_URL = "https://speed.cloudflare.com/__down?bytes=20000000"
_PING_MS_RE = re.compile(r"(?:time|s[üu]re)\s*[=<]\s*(\d+(?:[.,]\d+)?)\s*ms", re.IGNORECASE)


def _icmp_ping_ms(host: str, timeout_ms: int = 1200) -> float | None:
    """Windows ping.exe ile tek paket ICMP gecikme süresi ölçer."""
    out = run_hidden(["ping", "-n", "1", "-w", str(timeout_ms), host], timeout=(timeout_ms / 1000.0) + 1.0)
    m = _PING_MS_RE.search(out)
    if not m:
        return None
    try:
        val = float(m.group(1).replace(",", "."))
        return max(1.0, val)
    except ValueError:
        return None


def _tcp_probe_ms(host: str, port: int, timeout: float = 1.2) -> float | None:
    """ICMP kapalıysa hedef portta TCP el sıkışma süresini ölçer."""
    t0 = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return round((time.perf_counter() - t0) * 1000.0, 1)
    except OSError:
        return None


def _udp_probe_ms(host: str, port: int, timeout: float = 0.8) -> float | None:
    """UDP OpenVPN portu için hafif soket erişim denemesi (ICMP port unreachable veya yanıt yakalar)."""
    t0 = time.perf_counter()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(timeout)
        sock.connect((host, port))
        # OpenVPN P_CONTROL_HARD_RESET_CLIENT_V2 benzeri zararsız küçük probe yerine boş olmayan 2 bayt
        sock.send(b"\x38\x00")
        try:
            sock.recv(64)
            return round((time.perf_counter() - t0) * 1000.0, 1)
        except ConnectionResetError:
            # Karşı sunucu ICMP yanıtı döndürdü -> erişilebilir gecikme ölçümü
            return round((time.perf_counter() - t0) * 1000.0, 1)
        except socket.timeout:
            return None
    except OSError:
        return None
    finally:
        sock.close()


def measure_latency_ms(host: str, port: int, proto: str = "udp", timeout: float = 0.75) -> float | None:
    """Önce ICMP ping, yanıt yoksa TCP (veya UDP) deneyip ms döner; erişilemezse None döner."""
    if not host:
        return None
    ms = _icmp_ping_ms(host, timeout_ms=int(timeout * 1000))
    if ms is not None:
        return round(ms, 1)
    if proto == "tcp":
        ms = _tcp_probe_ms(host, port, timeout=min(0.6, timeout))
        if ms is not None:
            return ms
    else:
        ms = _tcp_probe_ms(host, 443, timeout=0.55)
        if ms is not None:
            return ms
        ms = _udp_probe_ms(host, port, timeout=0.35)
        if ms is not None:
            return ms
    return None


def measure_all_latencies(
    servers: list[dict],
    max_total_sec: float = 2.0,
    on_progress=None,
    cancel_evt: threading.Event | None = None,
) -> dict[str, float | None]:
    """Tüm sunucuların gecikmesini paralel ölçer; toplam süreyi max_total_sec ile sınırlar."""
    results: dict[str, float | None] = {s["id"]: None for s in servers}
    total = len(servers)
    if total == 0:
        return results

    deadline = time.monotonic() + max_total_sec
    done_cnt = 0
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=min(24, total))
    try:
        fut_map = {
            pool.submit(measure_latency_ms, s["remote_host"], s["remote_port"], s["proto"], 0.7): s
            for s in servers
        }
        pending = set(fut_map.keys())
        while pending and time.monotonic() < deadline:
            if cancel_evt and cancel_evt.is_set():
                break
            rem = max(0.05, min(0.25, deadline - time.monotonic()))
            finished, pending = concurrent.futures.wait(pending, timeout=rem, return_when=concurrent.futures.FIRST_COMPLETED)
            for fut in finished:
                srv = fut_map[fut]
                try:
                    results[srv["id"]] = fut.result(timeout=0)
                except Exception:
                    results[srv["id"]] = None
                done_cnt += 1
                if on_progress:
                    on_progress(done_cnt, total, srv["server_name"])
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return results


def measure_download_speed_mbps(duration_sec: float = 4.0, cancel_evt: threading.Event | None = None) -> float:
    """VPN bağlıyken Cloudflare test dosyasından 4 sn indirme hızı (Mbps) ölçer (uygulamanın tek dış isteği)."""
    req = urllib.request.Request(SPEED_TEST_URL, headers={"User-Agent": "QuantumProxy/3.0"})
    total_bytes = 0
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            while True:
                if cancel_evt and cancel_evt.is_set():
                    break
                elapsed = time.perf_counter() - t0
                if elapsed >= duration_sec:
                    break
                chunk = resp.read(65536)
                if not chunk:
                    break
                total_bytes += len(chunk)
    except Exception:
        pass
    elapsed = max(0.2, time.perf_counter() - t0)
    return round((total_bytes * 8.0) / (elapsed * 1_000_000.0), 2)
