# -*- coding: utf-8 -*-
"""SOCKS5 (RFC 1928 + RFC 1929) proxy işleyicisi: CONNECT, IPv4/domain/IPv6 ve hata kodları."""

import asyncio
import socket
import struct


def socks5_reply(rep: int) -> bytes:
    """RFC 1928 uyumlu SOCKS5 yanıt paketi üretir."""
    return struct.pack("!BBBB4sH", 5, rep, 0, 1, b"\x00\x00\x00\x00", 0)


async def _negotiate_auth(engine, c_reader, c_writer, client_ip: str) -> bool:
    """SOCKS5 el sıkışması ve gerekirse RFC 1929 kullanıcı adı/şifre doğrulaması."""
    timeout = engine.connect_timeout
    hdr = await asyncio.wait_for(c_reader.readexactly(2), timeout=timeout)
    if hdr[0] != 5 or hdr[1] == 0:
        return False
    methods = await asyncio.wait_for(c_reader.readexactly(hdr[1]), timeout=timeout)

    if not engine.auth_enabled:
        if 0x00 not in methods:
            c_writer.write(b"\x05\xff")
            await c_writer.drain()
            return False
        c_writer.write(b"\x05\x00")
        await c_writer.drain()
        return True

    if 0x02 not in methods:
        c_writer.write(b"\x05\xff")
        await c_writer.drain()
        return False
    c_writer.write(b"\x05\x02")
    await c_writer.drain()
    return await _verify_rfc1929(engine, c_reader, c_writer, client_ip)


async def _verify_rfc1929(engine, c_reader, c_writer, client_ip: str) -> bool:
    """RFC 1929 kullanıcı adı ve şifre alt-el sıkışmasını doğrular."""
    timeout = engine.connect_timeout
    aver = (await asyncio.wait_for(c_reader.readexactly(1), timeout=timeout))[0]
    if aver != 1:
        return False
    ulen = (await asyncio.wait_for(c_reader.readexactly(1), timeout=timeout))[0]
    uname = (await asyncio.wait_for(c_reader.readexactly(ulen), timeout=timeout)).decode("utf-8", errors="ignore")
    plen = (await asyncio.wait_for(c_reader.readexactly(1), timeout=timeout))[0]
    passwd = (await asyncio.wait_for(c_reader.readexactly(plen), timeout=timeout)).decode("utf-8", errors="ignore")

    if uname != engine.auth_user or passwd != engine.auth_pass:
        c_writer.write(b"\x01\x01")
        await c_writer.drain()
        engine.stats.add_log(client_ip, "SOCKS5", "SOCKS5", "Kimlik Doğrulama Hatası")
        return False
    c_writer.write(b"\x01\x00")
    await c_writer.drain()
    return True


async def _read_target_address(engine, c_reader, c_writer) -> tuple[str | None, int]:
    """SOCKS5 CONNECT isteğindeki IPv4, domain veya IPv6 hedef adresini okur."""
    timeout = engine.connect_timeout
    req = await asyncio.wait_for(c_reader.readexactly(4), timeout=timeout)
    ver, cmd, _, atyp = req[0], req[1], req[2], req[3]
    if ver != 5:
        return None, 0
    if cmd not in (1,3):
        c_writer.write(socks5_reply(0x07))
        await c_writer.drain()
        return None, 0

    if atyp == 0x01:
        host = socket.inet_ntoa(await asyncio.wait_for(c_reader.readexactly(4), timeout=timeout))
    elif atyp == 0x03:
        dlen = (await asyncio.wait_for(c_reader.readexactly(1), timeout=timeout))[0]
        host = (await asyncio.wait_for(c_reader.readexactly(dlen), timeout=timeout)).decode("utf-8", errors="ignore")
    elif atyp == 0x04:
        host = socket.inet_ntop(socket.AF_INET6, await asyncio.wait_for(c_reader.readexactly(16), timeout=timeout))
        if engine.ipv4_only:
            c_writer.write(socks5_reply(0x08))
            await c_writer.drain()
            return None, 0
    else:
        c_writer.write(socks5_reply(0x08))
        await c_writer.drain()
        return None, 0

    port = struct.unpack("!H", await asyncio.wait_for(c_reader.readexactly(2), timeout=timeout))[0]
    if cmd == 3:
        from core.udp_relay import associate
        client = c_writer.get_extra_info("peername")[0]
        if atyp != 1 or host not in ("0.0.0.0", client):
            c_writer.write(socks5_reply(2))
            await c_writer.drain()
        else:
            await associate(engine, c_reader, c_writer, client, port)
        return None, 0
    return host, port


async def _connect_and_relay(engine, c_reader, c_writer, client_ip: str, host: str, port: int):
    """Hedef sunucuya bağlanır, uygun SOCKS5 kodunu döner ve veri aktarımını başlatır."""
    engine.stats.observe_domain(client_ip, host)
    blocked, reason = engine.check_target_block(host, client_ip)
    if blocked:
        c_writer.write(socks5_reply(0x02))
        await c_writer.drain()
        engine.stats.add_log(client_ip, f"{host}:{port}", "SOCKS5", reason)
        return None

    engine.domains.record_connection(client_ip, host)
    engine.stats.add_log(client_ip, f"{host}:{port}", "SOCKS5")
    try:
        t_reader, t_writer = await engine.open_target(host, port, client_ip, c_writer)
    except asyncio.TimeoutError:
        await _fail_reply(engine, c_writer, client_ip, host, port, 0x06, "Zaman Aşımı")
        return None
    except ConnectionRefusedError:
        await _fail_reply(engine, c_writer, client_ip, host, port, 0x05, "Reddedildi")
        return None
    except socket.gaierror:
        await _fail_reply(engine, c_writer, client_ip, host, port, 0x04, "Host Bulunamadı")
        return None
    except OSError:
        await _fail_reply(engine, c_writer, client_ip, host, port, 0x03, "Ağ Hatası")
        return None

    c_writer.write(socks5_reply(0x00))
    await c_writer.drain()
    await engine.bidirectional_pipe(c_reader, c_writer, t_reader, t_writer, client_ip, target_host=host)
    return t_writer


async def _fail_reply(engine, c_writer, client_ip: str, host: str, port: int, code: int, label: str):
    c_writer.write(socks5_reply(code))
    await c_writer.drain()
    engine.stats.add_log(client_ip, f"{host}:{port}", "SOCKS5", label)


async def handle_socks5_client(engine, c_reader: asyncio.StreamReader, c_writer: asyncio.StreamWriter):
    """Gelen SOCKS5 istemci bağlantısını uçtan uca yönetir."""
    peer = c_writer.get_extra_info("peername")
    client_ip = peer[0] if peer else "0.0.0.0"

    allowed, _ = engine.check_client(client_ip)
    if not allowed:
        engine.safe_close_writer(c_writer)
        return

    engine.enable_tcp_nodelay(c_writer)
    engine.stats.register_conn(client_ip, c_writer)
    t_writer = None
    try:
        if await _negotiate_auth(engine, c_reader, c_writer, client_ip):
            host, port = await _read_target_address(engine, c_reader, c_writer)
            if host:
                t_writer = await _connect_and_relay(engine, c_reader, c_writer, client_ip, host, port)
    except (asyncio.IncompleteReadError, asyncio.TimeoutError, ConnectionError, OSError):
        pass
    finally:
        engine.stats.unregister_conn(client_ip, c_writer)
        engine.safe_close_writer(c_writer)
        if t_writer:
            engine.safe_close_writer(t_writer)
