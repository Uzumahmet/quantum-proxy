"""Support report with explicit, non-identifying fields only."""
import platform


def report(snapshot):
    net = snapshot["network"]
    checks = snapshot["leaks"]
    return {
        "format": 1,
        "os": platform.system(),
        "release": platform.release(),
        "proxy_running": bool(snapshot["running"]),
        "client_count": len(snapshot["devices"]),
        "adapter_count": len(net["lines"]),
        "routing_suspended": bool(net["vpn"]),
        "local_check_ok": bool(checks.get("checked")),
        "ipv6_route": bool(checks.get("ipv6_exit")) if checks.get("checked") else None,
    }


def public_address(version):
    import http.client
    import ipaddress
    host = "api.ipify.org" if version == 4 else "api6.ipify.org"
    conn = http.client.HTTPSConnection(host, timeout=5)
    try:
        conn.request("GET","/")
        response = conn.getresponse()
        if response.status == 200:
            ip = ipaddress.ip_address(response.read(70).strip().decode("ascii"))
            if ip.version == version and ip.is_global:
                return str(ip)
    except (ValueError, OSError, http.client.HTTPException):
        pass
    finally:
        conn.close()
    return None


def external_checks():
    import socket
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2) as pool:
        v4, v6 = [pool.submit(public_address, v) for v in (4,6)]
        try:
            dns = bool(socket.getaddrinfo("example.com",443,type=socket.SOCK_STREAM))
        except OSError:
            dns = False
        return {"v4":v4.result(),"v6":v6.result(),"dns":dns}


def vpn_history(rows):
    fields = ("ts","success","duration_sec","avg_speed_mbps","ping_ms")
    return [{field:r.get(field) for field in fields} for r in reversed(rows[-10:]) if isinstance(r,dict)]
