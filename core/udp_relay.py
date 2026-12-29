"""RFC 1928 IPv4 UDP associations tied to the authenticated TCP connection."""
import asyncio
import ipaddress
import socket
import struct
import time


def unpack(data):
    if len(data) < 7 or data[:3] != bytes(3):
        return None
    if data[3] == 1:
        if len(data) < 10:
            return None
        host, offset = socket.inet_ntoa(data[4:8]), 8
    elif data[3] == 3:
        offset = 5 + data[4]
        if not data[4] or len(data) < offset+2:
            return None
        try:
            host = data[5:offset].decode("ascii")
        except UnicodeError:
            return None
    else:
        return None
    port = int.from_bytes(data[offset:offset+2], "big")
    return (host,port,data[offset+2:]) if port else None


def header(ip, port):
    return bytes([0,0,0,1]) + socket.inet_aton(ip) + struct.pack("!H",port)


def udp_socket(address):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind((address,0))
        sock.setblocking(False)
        return sock
    except Exception:
        sock.close()
        raise


def source(engine, client, host):
    router = engine.router
    if engine._vpn_blocked:
        raise OSError("VPN Kill Switch")
    if router.config["mode"] == "off" or router.vpn or router.virtual or engine.vpn_killswitch:
        return "0.0.0.0"
    mode, _ = router.choice(host,client,"")
    if not router.lines or time.monotonic()-router.updated >= 25:
        raise OSError("Adaptör hazır değil")
    if mode == "auto":
        keys = sorted(router.lines)
        mode = keys[hash((client,host)) % len(keys)]
    if mode not in router.lines:
        raise OSError("Seçilen hat kapalı")
    return router.lines[mode]


async def associate(engine, reader, writer, client, requested_port):
    loop = asyncio.get_running_loop()
    flows = {}
    peer = (client,requested_port) if requested_port else None

    async def account(host, rx, tx):
        engine.stats.record_bytes(client,rx_delta=rx,tx_delta=tx)
        engine.domains.record_bytes(client,host,rx_delta=rx,tx_delta=tx)
        await engine.limiter.throttle(client,rx+tx)

    async def responses(key, upstream, host, prefix):
        try:
            while True:
                data = await asyncio.wait_for(loop.sock_recv(upstream, 65507), 90)
                if source(engine,client,host) != key[2] or not engine.check_client(client)[0]:
                    break
                if engine.check_target_block(host,client)[0]:
                    break
                if len(data) <= 65497:
                    await account(host,len(data),0)
                    await loop.sock_sendto(relay,prefix+data,peer)
        except OSError:
            pass
        finally:
            flows.pop(key,None)
            upstream.close()

    async def pump():
        nonlocal peer
        while True:
            packet, addr = await loop.sock_recvfrom(relay,65507)
            if addr[0] != client or (peer and addr != peer):
                continue
            parsed = unpack(packet)
            if not parsed:
                continue
            host, port, data = parsed
            if not engine.check_client(client)[0]:
                return
            if engine.check_target_block(host,client)[0]:
                continue
            try:
                ips = await asyncio.wait_for(engine.dns_cache.resolve(loop,host,port,socket.AF_INET),5)
                target = next((ip for fam,ip in ips if fam == socket.AF_INET
                               and ipaddress.IPv4Address(ip).is_global
                               and not ipaddress.IPv4Address(ip).is_multicast),None)
                if not target or (target != host and engine.check_target_block(target,client)[0]):
                    continue
                local = source(engine,client,host)
                key = (target,port,local,host)
                if key not in flows:
                    if len(flows) >= 64:
                        continue
                    upstream = udp_socket(local)
                    try:
                        upstream.connect((target,port))
                    except OSError:
                        upstream.close()
                        raise
                    peer = addr
                    task = asyncio.create_task(responses(key,upstream,host,header(target,port)))
                    flows[key] = upstream,task
                    engine.domains.record_connection(client,host)
                await account(host,0,len(data))
                if source(engine,client,host) == local and key in flows and engine.check_client(client)[0]:
                    await loop.sock_sendall(flows[key][0],data)
            except (OSError, UnicodeError, ValueError):
                continue

    with udp_socket(writer.get_extra_info("sockname")[0]) as relay:
        writer.write(bytes([5])+header(*relay.getsockname())[1:])
        await writer.drain()
        workers = [asyncio.create_task(pump()), asyncio.create_task(reader.read(1))]
        try:
            await asyncio.wait(workers,return_when=asyncio.FIRST_COMPLETED)
        finally:
            active = list(flows.values())
            workers.extend(task for _,task in active)
            for task in workers:
                task.cancel()
            await asyncio.gather(*workers,return_exceptions=True)
            for sock,_ in active:
                sock.close()
