# -*- coding: utf-8 -*-
"""HTTP/HTTPS (CONNECT) proxy işleyicisi: 407 kimlik doğrulama, 502 hata, 403 engel ve durum sayfası."""

import asyncio
import base64
from urllib.parse import urlsplit


def check_http_auth(engine, headers_text: str) -> bool:
    """Proxy-Authorization: Basic başlığını doğrular."""
    if not engine.auth_enabled:
        return True
    for line in headers_text.split("\r\n"):
        if line.lower().startswith("proxy-authorization:"):
            val = line.split(":", 1)[1].strip()
            if val.lower().startswith("basic "):
                try:
                    decoded = base64.b64decode(val[6:].strip()).decode("utf-8", errors="ignore")
                    user, _, pwd = decoded.partition(":")
                    return user == engine.auth_user and pwd == engine.auth_pass
                except Exception:
                    return False
    return False


def is_self_status_request(engine, target_uri: str, local_ip: str) -> tuple[bool, bool]:
    """İsteğin proxy durum sayfasına (ör. http://192.168.137.1:3128) olup olmadığını kontrol eder."""
    if target_uri.startswith("/"):
        return True, False
    parsed = urlsplit(target_uri)
    host = (parsed.hostname or "").lower()
    port = parsed.port or 80
    self_hosts = {local_ip.lower(), engine.bind_ip.lower(), "127.0.0.1", "localhost"}
    if port == engine.http_port and host in self_hosts:
        return True, True
    return False, False


def build_pac_response(local_ip: str, http_port: int) -> bytes:
    """Cihazların otomatik proxy yapılandırması için yerel /proxy.pac dosyasını üretir."""
    host = local_ip or "192.168.137.1"
    body = (
        "function FindProxyForURL(url, host) {\n"
        "  if (isPlainHostName(host) ||\n"
        "      shExpMatch(host, '*.local') ||\n"
        "      isInNet(host, '127.0.0.0', '255.0.0.0') ||\n"
        "      isInNet(host, '10.0.0.0', '255.0.0.0') ||\n"
        "      isInNet(host, '172.16.0.0', '255.240.0.0') ||\n"
        "      isInNet(host, '192.168.0.0', '255.255.0.0')) {\n"
        "    return 'DIRECT';\n"
        "  }\n"
        f"  return 'PROXY {host}:{http_port}; DIRECT';\n"
        "}\n"
    ).encode("utf-8")
    headers = (
        "HTTP/1.1 200 OK\r\n"
        "Content-Type: application/x-ns-proxy-autoconfig; charset=utf-8\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Cache-Control: no-store\r\n"
        "Connection: close\r\n\r\n"
    ).encode("latin-1")
    return headers + body


def build_status_html(engine, client_ip: str, status: str, via_proxy: bool) -> bytes:
    """Tabletten http://<IP>:<port> açıldığında gösterilecek durum sayfasını üretir."""
    snap = next((d for d in engine.stats.get_device_snapshots() if d["ip"] == client_ip), None)
    hostname = snap["hostname"] if snap else "-"
    rx_mb = (snap["rx_bytes"] / 1_048_576) if snap else 0.0
    tx_mb = (snap["tx_bytes"] / 1_048_576) if snap else 0.0
    daily_mb = (snap["daily_bytes"] / 1_048_576) if snap else 0.0
    monthly_mb = (snap["monthly_bytes"] / 1_048_576) if snap else 0.0
    limit = engine.limiter.get_effective_limit(client_ip)

    if status == "Onaylı":
        accent, badge_bg, symbol, title = "#35BADB", "#10283A", "OK", "Cihazınız Bağlı!"
        subtitle = (
            "Trafiğiniz Quantum Proxy üzerinden aktarılıyor."
            if via_proxy
            else "Quantum Proxy aktif ve cihazınız onaylı."
        )
    else:
        accent, badge_bg, symbol, title = "#F5B041", "#352814", "...", "Onay Bekleniyor"
        subtitle = "Yeni cihaz izni kapalı. Bilgisayardaki Quantum Proxy ekranından 'İzin Ver' düğmesine tıklayın."

    limit_txt = f"{limit:.1f} Mbps" if limit > 0 else "Sınırsız"
    adblock_txt = "Açık" if engine.access.adblock_enabled else "Kapalı"
    ipv4_txt = "Sadece IPv4" if engine.ipv4_only else "IPv4 + IPv6"
    mode_txt = "Proxy Üzerinden Bağlı" if via_proxy else "Doğrudan Erişim"

    body = _render_status_template(
        title, subtitle, accent, badge_bg, symbol, client_ip, hostname,
        mode_txt, engine.http_port, engine.socks_port, rx_mb, tx_mb,
        daily_mb, monthly_mb, limit_txt, adblock_txt, ipv4_txt,
    ).encode("utf-8")
    headers = (
        "HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
        f"Content-Length: {len(body)}\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n"
    ).encode("latin-1")
    return headers + body


def _render_status_template(
    title, subtitle, accent, badge_bg, symbol, ip, hostname, mode_txt,
    http_p, socks_p, rx_mb, tx_mb, daily_mb, monthly_mb, limit_txt, adblock_txt, ipv4_txt,
) -> str:
    return (
        f"<!DOCTYPE html><html lang='tr'><head><meta charset='utf-8'>"
        f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{title} - Quantum Proxy</title><style>"
        f"body{{margin:0;font-family:'Segoe UI',system-ui,sans-serif;background:linear-gradient(180deg,#12294B 0%,#0E1424 45%,#0A1019 100%);color:#EDF2FA;"
        f"display:flex;align-items:center;justify-content:center;min-height:100vh;padding:16px;box-sizing:border-box}}"
        f".card{{background:rgba(20,27,51,0.82);border:1px solid rgba(120,150,255,0.18);border-radius:16px;max-width:440px;width:100%;"
        f"padding:28px 24px;text-align:center;box-shadow:0 20px 40px rgba(0,0,0,0.45)}}"
        f".badge{{display:inline-flex;align-items:center;justify-content:center;width:60px;height:60px;"
        f"border-radius:50%;background:{badge_bg};color:{accent};font-size:20px;font-weight:700;"
        f"border:2px solid {accent};margin-bottom:14px}}"
        f"h1{{margin:0 0 8px;font-size:24px;color:{accent}}}p{{margin:0 0 20px;font-size:14px;color:#B2BED8}}"
        f".grid{{display:grid;grid-template-columns:1fr 1fr;gap:10px;text-align:left}}"
        f".item{{background:rgba(14,20,36,0.75);border:1px solid rgba(120,150,255,0.12);border-radius:12px;padding:10px 12px}}"
        f".lbl{{font-size:11px;color:#93A4C6;text-transform:uppercase}}.val{{font-size:14px;font-weight:600;margin-top:4px}}"
        f"button{{margin-top:18px;background:linear-gradient(90deg,#35BADB,#7B5BE0);color:#FFFFFF;border:none;border-radius:10px;"
        f"padding:10px 24px;font-weight:600;font-size:14px;cursor:pointer}}"
        f".foot{{margin-top:14px;font-size:12px;color:#8E9EC0}}</style></head><body><div class='card'>"
        f"<div class='badge'>{symbol}</div><h1>{title}</h1><p>{subtitle}</p><div class='grid'>"
        f"<div class='item'><div class='lbl'>Cihaz IP</div><div class='val'>{ip}</div></div>"
        f"<div class='item'><div class='lbl'>Cihaz Adı</div><div class='val'>{hostname}</div></div>"
        f"<div class='item'><div class='lbl'>Bağlantı</div><div class='val'>{mode_txt}</div></div>"
        f"<div class='item'><div class='lbl'>Portlar</div><div class='val'>HTTP:{http_p} / S5:{socks_p}</div></div>"
        f"<div class='item'><div class='lbl'>İndirilen / Yüklenen</div><div class='val'>{rx_mb:.2f} / {tx_mb:.2f} MB</div></div>"
        f"<div class='item'><div class='lbl'>Günlük / Aylık</div><div class='val'>{daily_mb:.2f} / {monthly_mb:.2f} MB</div></div>"
        f"<div class='item'><div class='lbl'>Hız Sınırı</div><div class='val'>{limit_txt}</div></div>"
        f"<div class='item'><div class='lbl'>Reklam Engelleyici</div><div class='val'>{adblock_txt} ({ipv4_txt})</div></div>"
        f"</div><button onclick='location.reload()'>Durumu Yenile</button>"
        f"<div class='foot'>Quantum Proxy • Yalnızca Yerel Ağ</div></div></body></html>"
    )


def _parse_connect_target(target_uri: str) -> tuple[str, int]:
    """CONNECT host:port (IPv4/domain/[IPv6]:port) adresini ayrıştırır."""
    if target_uri.startswith("["):
        end = target_uri.find("]")
        host = target_uri[1:end]
        port = int(target_uri[end + 2 :]) if end + 2 < len(target_uri) else 443
        return host, port
    if ":" in target_uri:
        host, p_str = target_uri.rsplit(":", 1)
        return host, int(p_str)
    return target_uri, 443


def _parse_plain_http_target(target_uri: str, header_lines: list[str]) -> tuple[str | None, int, str]:
    """Düz HTTP isteğinden hedef host, port ve göreli yol bilgisini çıkarır."""
    parsed = urlsplit(target_uri)
    host, port = parsed.hostname, parsed.port or 80
    if not host:
        for hline in header_lines:
            if hline.lower().startswith("host:"):
                hval = hline.split(":", 1)[1].strip()
                if ":" in hval and not hval.startswith("["):
                    host, p_str = hval.rsplit(":", 1)
                    port = int(p_str)
                else:
                    host = hval.strip("[]")
                break
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    return host, port, path


async def _handle_connect(engine, c_reader, c_writer, client_ip: str, target_uri: str):
    """HTTPS CONNECT tünelini kurar ve 64 KB tamponlarla çift yönlü aktarır."""
    host, port = _parse_connect_target(target_uri)
    engine.stats.observe_domain(client_ip, host)
    blocked, reason = engine.check_target_block(host, client_ip)
    if blocked:
        c_writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 13\r\nConnection: close\r\n\r\nEngellendi.\r\n")
        await c_writer.drain()
        engine.stats.add_log(client_ip, f"{host}:{port}", "HTTPS", reason)
        return None

    engine.domains.record_connection(client_ip, host)
    engine.stats.add_log(client_ip, f"{host}:{port}", "HTTPS")
    try:
        t_reader, t_writer = await engine.open_target(host, port, client_ip, c_writer)
    except Exception:
        c_writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 15\r\nConnection: close\r\n\r\n502 Bad Gateway")
        await c_writer.drain()
        engine.stats.add_log(client_ip, f"{host}:{port}", "HTTPS", "502 Hata")
        return None

    c_writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
    await c_writer.drain()
    await engine.bidirectional_pipe(c_reader, c_writer, t_reader, t_writer, client_ip, target_host=host)
    return t_writer


async def _handle_plain_http(engine, c_reader, c_writer, client_ip: str, method: str, target_uri: str, version: str, lines: list[str]):
    """Düz HTTP isteklerini proxy başlıklarından arındırıp hedefe iletir."""
    host, port, path = _parse_plain_http_target(target_uri, lines[1:])
    if not host:
        c_writer.write(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n")
        await c_writer.drain()
        return None

    engine.stats.observe_domain(client_ip, host)
    blocked, reason = engine.check_target_block(host, client_ip)
    if blocked:
        c_writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 13\r\nConnection: close\r\n\r\nEngellendi.\r\n")
        await c_writer.drain()
        engine.stats.add_log(client_ip, f"{host}:{port}", "HTTP", reason)
        return None

    engine.domains.record_connection(client_ip, host)
    kept = [
        h for h in lines[1:]
        if h and not h.lower().startswith(("proxy-connection:", "proxy-authorization:", "connection:", "keep-alive:"))
    ]
    kept.append("Connection: close")
    raw_req = (f"{method} {path} {version}\r\n" + "\r\n".join(kept) + "\r\n\r\n").encode("latin-1", errors="replace")

    engine.stats.add_log(client_ip, f"{host}:{port}", "HTTP")
    try:
        t_reader, t_writer = await engine.open_target(host, port, client_ip, c_writer)
    except Exception:
        c_writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 15\r\nConnection: close\r\n\r\n502 Bad Gateway")
        await c_writer.drain()
        engine.stats.add_log(client_ip, f"{host}:{port}", "HTTP", "502 Hata")
        return None

    t_writer.write(raw_req)
    await t_writer.drain()
    engine.stats.record_bytes(client_ip, rx_delta=0, tx_delta=len(raw_req))
    engine.domains.record_bytes(client_ip, host, rx_delta=0, tx_delta=len(raw_req))
    await engine.bidirectional_pipe(c_reader, c_writer, t_reader, t_writer, client_ip, target_host=host)
    return t_writer


async def handle_http_client(engine, c_reader: asyncio.StreamReader, c_writer: asyncio.StreamWriter):
    """Gelen HTTP/HTTPS istemci bağlantısını doğrular ve ilgili işleyiciye yönlendirir."""
    peer = c_writer.get_extra_info("peername")
    client_ip = peer[0] if peer else "0.0.0.0"
    sockname = c_writer.get_extra_info("sockname")
    local_ip = sockname[0] if sockname else engine.bind_ip

    if not engine.access.is_ip_in_allowed_network(client_ip):
        engine.safe_close_writer(c_writer)
        return

    allowed, reason = engine.check_client(client_ip)
    if not allowed and reason in ("Engelli IP", "VPN Kill Switch"):
        engine.safe_close_writer(c_writer)
        return

    engine.enable_tcp_nodelay(c_writer)
    engine.stats.register_conn(client_ip, c_writer)
    t_writer = None
    try:
        t_writer = await _dispatch_http(engine, c_reader, c_writer, client_ip, local_ip, allowed, reason)
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, ConnectionError, OSError):
        pass
    finally:
        engine.stats.unregister_conn(client_ip, c_writer)
        engine.safe_close_writer(c_writer)
        if t_writer:
            engine.safe_close_writer(t_writer)


async def _dispatch_http(engine, c_reader, c_writer, client_ip: str, local_ip: str, allowed: bool, deny_reason: str = ""):
    """HTTP başlığını okur; PAC dosyası, durum sayfası, 407 auth, CONNECT veya düz HTTP akışını yürütür."""
    raw_head = await asyncio.wait_for(c_reader.readuntil(b"\r\n\r\n"), timeout=engine.connect_timeout)
    head_str = raw_head.decode("latin-1", errors="replace")
    lines = head_str.split("\r\n")
    parts = lines[0].split(" ") if lines else []
    if len(parts) < 3:
        return None
    method, target_uri, version = parts[0].upper(), parts[1], parts[2]

    is_status, via_proxy = is_self_status_request(engine, target_uri, local_ip)
    if method in ("GET", "HEAD") and is_status:
        req_path = (urlsplit(target_uri).path or "/").lower()
        if req_path == "/proxy.pac":
            resp = build_pac_response(local_ip, engine.http_port)
            if method == "HEAD":
                resp = resp.split(b"\r\n\r\n", 1)[0] + b"\r\n\r\n"
            c_writer.write(resp)
            await c_writer.drain()
            return None
        status_label = "Onaylı" if allowed else (deny_reason or "Onay bekliyor")
        resp = build_status_html(engine, client_ip, status_label, via_proxy)
        if method == "HEAD":
            resp = resp.split(b"\r\n\r\n", 1)[0] + b"\r\n\r\n"
        c_writer.write(resp)
        await c_writer.drain()
        engine.stats.add_log(client_ip, f"http://{local_ip}:{engine.http_port}/", "DURUM", status_label)
        return None

    if not allowed:
        if deny_reason and deny_reason != "Onay bekliyor":
            body = f"{deny_reason}\r\n".encode("utf-8")
            hdr = f"HTTP/1.1 403 Forbidden\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode("latin-1")
            c_writer.write(hdr + body)
            await c_writer.drain()
        return None

    if not check_http_auth(engine, head_str):
        c_writer.write(
            b'HTTP/1.1 407 Proxy Authentication Required\r\n'
            b'Proxy-Authenticate: Basic realm="Quantum Proxy"\r\n'
            b'Content-Length: 0\r\nConnection: close\r\n\r\n'
        )
        await c_writer.drain()
        engine.stats.add_log(client_ip, target_uri, "HTTP", "407 Yetkisiz")
        return None

    if method == "CONNECT":
        return await _handle_connect(engine, c_reader, c_writer, client_ip, target_uri)
    return await _handle_plain_http(engine, c_reader, c_writer, client_ip, method, target_uri, version, lines)
