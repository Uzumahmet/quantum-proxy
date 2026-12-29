# -*- coding: utf-8 -*-
"""Bu bilgisayar (127.0.0.1) için bağımsız reklam engelleyici HTTP/HTTPS proxy ve yerel PAC sunucusu."""

import asyncio
import threading
import time
from urllib.parse import urlsplit

from core.http_proxy import _parse_connect_target, _parse_plain_http_target

DEFAULT_LOCAL_ADBLOCK_PORT = 3129
LOCAL_HOST = "127.0.0.1"
READER_LIMIT = 131072
HALF_CLOSE_TIMEOUT = 15.0


def build_local_pac_body(port: int) -> bytes:
    """Yerel ağ ve loopback adreslerini doğrudan (DIRECT) geçirip dış trafiği yerel reklam engelleyiciye yönlendiren PAC betiği."""
    return (
        "function FindProxyForURL(url, host) {\n"
        "  var h = (host || '').toLowerCase();\n"
        "  if (isPlainHostName(h) ||\n"
        "      h === 'localhost' ||\n"
        "      h === '127.0.0.1' ||\n"
        "      h === '::1' ||\n"
        "      shExpMatch(h, '127.*') ||\n"
        "      shExpMatch(h, '10.*') ||\n"
        "      shExpMatch(h, '192.168.*') ||\n"
        "      shExpMatch(h, '169.254.*') ||\n"
        "      shExpMatch(h, '172.1[6-9].*') ||\n"
        "      shExpMatch(h, '172.2[0-9].*') ||\n"
        "      shExpMatch(h, '172.3[0-1].*') ||\n"
        "      shExpMatch(h, '*.local')) {\n"
        "    return 'DIRECT';\n"
        "  }\n"
        f"  return 'PROXY {LOCAL_HOST}:{int(port)}; DIRECT';\n"
        "}\n"
    ).encode("utf-8")


def build_local_pac_response(port: int) -> bytes:
    body = build_local_pac_body(port)
    headers = (
        "HTTP/1.1 200 OK\r\n"
        "Content-Type: application/x-ns-proxy-autoconfig; charset=utf-8\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Cache-Control: no-store, no-cache, must-revalidate\r\n"
        "Pragma: no-cache\r\n"
        "Connection: close\r\n\r\n"
    ).encode("latin-1")
    return headers + body


class LocalAdblockProxy:
    """Hotspot kapalı olsa bile yalnızca 127.0.0.1 üzerinde bu PC'nin reklam/takipçi trafiğini filtreleyen hızlı sunucu."""

    def __init__(self, engine, preferred_port: int = DEFAULT_LOCAL_ADBLOCK_PORT):
        self.engine = engine
        self.preferred_port = int(preferred_port)
        self.running: bool = False
        self.port: int = 0
        self.pac_url: str = ""
        self._last_error: str = ""
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._server = None
        self._active_writers: set[asyncio.StreamWriter] = set()
        self._lock = threading.Lock()

    def start(self) -> tuple[bool, str]:
        with self._lock:
            if self.running and self.port > 0:
                return True, f"Yerel koruma zaten aktif ({LOCAL_HOST}:{self.port})."
            self._last_error = ""
            ready = threading.Event()
            self._thread = threading.Thread(
                target=self._run_loop, args=(ready,), daemon=True, name="LocalAdblockProxy"
            )
            self._thread.start()
        ready.wait(timeout=5.0)
        if not self.running:
            return False, self._last_error or "Yerel reklam engelleyici portu açılamadı."
        return True, f"Yerel koruma hazır ({LOCAL_HOST}:{self.port})."

    def stop(self):
        with self._lock:
            loop = self._loop
            th = self._thread
            self.running = False
            self.port = 0
            self.pac_url = ""
        if loop and loop.is_running():
            loop.call_soon_threadsafe(loop.stop)
        if th and th.is_alive():
            th.join(timeout=2.5)

    def _run_loop(self, ready: threading.Event):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            loop.run_until_complete(self._start_server())
            self.running = True
            ready.set()
            loop.run_forever()
        except Exception as exc:
            self._last_error = str(exc)
            self.running = False
            ready.set()
        finally:
            try:
                loop.run_until_complete(self._shutdown_server())
            except Exception:
                pass
            loop.close()
            self._loop = None
            self.running = False

    async def _start_server(self):
        # Tercih edilen port (3129) meşgulse veya ana proxy portuyla çakışıyorsa işletim sisteminden boş port al
        avoid = {int(self.engine.http_port), int(self.engine.socks_port)}
        try_port = self.preferred_port if self.preferred_port not in avoid else 0
        try:
            srv = await asyncio.start_server(
                self._handle_client, host=LOCAL_HOST, port=try_port, backlog=512, limit=READER_LIMIT
            )
        except OSError:
            srv = await asyncio.start_server(
                self._handle_client, host=LOCAL_HOST, port=0, backlog=512, limit=READER_LIMIT
            )
        self._server = srv
        sock = srv.sockets[0]
        self.port = int(sock.getsockname()[1])
        self.pac_url = f"http://{LOCAL_HOST}:{self.port}/qp-local.pac?v={int(time.time())}"

    async def _shutdown_server(self):
        srv = self._server
        self._server = None
        if srv is not None:
            srv.close()
        # Python 3.12'de wait_closed() açık istemci soketlerini bekler; önce tüm aktif bağlantıları ve görevleri kapat
        for w in list(self._active_writers):
            self.engine.safe_close_writer(w)
        self._active_writers.clear()
        tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if srv is not None:
            try:
                await asyncio.wait_for(srv.wait_closed(), timeout=1.5)
            except Exception:
                pass

    def _is_self_loop(self, host: str, port: int) -> bool:
        h = (host or "").strip().lower().strip("[]")
        return port == self.port and h in (LOCAL_HOST, "localhost", "::1", "0.0.0.0")

    async def _pipe_one_way(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        buf_size = self.engine.buffer_size
        idle_t = self.engine.idle_timeout
        try:
            while True:
                data = await asyncio.wait_for(reader.read(buf_size), timeout=idle_t)
                if not data:
                    try:
                        if writer.can_write_eof():
                            writer.write_eof()
                    except (OSError, RuntimeError, NotImplementedError):
                        pass
                    break
                writer.write(data)
                await writer.drain()
        except (asyncio.TimeoutError, ConnectionError, OSError, asyncio.CancelledError):
            self.engine.safe_close_writer(writer)

    async def _pipe_pair(self, c_reader, c_writer, t_reader, t_writer):
        try:
            t1 = asyncio.create_task(self._pipe_one_way(c_reader, t_writer))
            t2 = asyncio.create_task(self._pipe_one_way(t_reader, c_writer))
            _, pending = await asyncio.wait({t1, t2}, return_when=asyncio.FIRST_COMPLETED)
            if pending:
                _, still = await asyncio.wait(pending, timeout=HALF_CLOSE_TIMEOUT)
                for task in still:
                    task.cancel()
                if still:
                    await asyncio.gather(*still, return_exceptions=True)
        finally:
            self.engine.safe_close_writer(c_writer)
            self.engine.safe_close_writer(t_writer)

    async def _handle_client(self, c_reader: asyncio.StreamReader, c_writer: asyncio.StreamWriter):
        peer = c_writer.get_extra_info("peername")
        client_ip = peer[0] if peer else ""
        if not client_ip.startswith("127."):
            self.engine.safe_close_writer(c_writer)
            return

        self.engine.enable_tcp_nodelay(c_writer)
        self._active_writers.add(c_writer)
        t_writer = None
        try:
            raw_head = await asyncio.wait_for(c_reader.readuntil(b"\r\n\r\n"), timeout=self.engine.connect_timeout)
            head_str = raw_head.decode("latin-1", errors="replace")
            lines = head_str.split("\r\n")
            parts = lines[0].split(" ") if lines else []
            if len(parts) < 3:
                return
            method, target_uri, version = parts[0].upper(), parts[1], parts[2]

            # Yerel PAC dosyası isteği (/qp-local.pac)
            if method in ("GET", "HEAD") and (
                target_uri.startswith("/")
                or (urlsplit(target_uri).hostname in (LOCAL_HOST, "localhost") and (urlsplit(target_uri).port or 80) == self.port)
            ):
                req_path = (urlsplit(target_uri).path or "/").lower()
                if req_path in ("/qp-local.pac", "/proxy.pac"):
                    resp = build_local_pac_response(self.port)
                    if method == "HEAD":
                        resp = resp.split(b"\r\n\r\n", 1)[0] + b"\r\n\r\n"
                    c_writer.write(resp)
                    await c_writer.drain()
                    return
                c_writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nOK")
                await c_writer.drain()
                return

            if method == "CONNECT":
                t_writer = await self._handle_connect(c_reader, c_writer, target_uri)
            else:
                t_writer = await self._handle_plain_http(c_reader, c_writer, method, target_uri, version, lines)
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, ConnectionError, OSError):
            pass
        finally:
            self._active_writers.discard(c_writer)
            self.engine.safe_close_writer(c_writer)
            if t_writer is not None:
                self._active_writers.discard(t_writer)
                self.engine.safe_close_writer(t_writer)

    async def _handle_connect(self, c_reader, c_writer, target_uri: str):
        host, port = _parse_connect_target(target_uri)
        if not host or self._is_self_loop(host, port):
            c_writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            await c_writer.drain()
            return None

        blocked, _ = self.engine.pc_filter.check_domain_block(host, LOCAL_HOST)
        if blocked:
            c_writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 13\r\nConnection: close\r\n\r\nEngellendi.\r\n")
            await c_writer.drain()
            return None

        try:
            t_reader, t_writer = await self.engine.open_target(host, port, "127.0.0.1", c_writer)
        except Exception:
            c_writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 15\r\nConnection: close\r\n\r\n502 Bad Gateway")
            await c_writer.drain()
            return None

        self._active_writers.add(t_writer)
        c_writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        await c_writer.drain()
        await self._pipe_pair(c_reader, c_writer, t_reader, t_writer)
        return t_writer

    async def _handle_plain_http(self, c_reader, c_writer, method: str, target_uri: str, version: str, lines: list[str]):
        host, port, path = _parse_plain_http_target(target_uri, lines[1:])
        if not host or self._is_self_loop(host, port):
            c_writer.write(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            await c_writer.drain()
            return None

        blocked, _ = self.engine.pc_filter.check_domain_block(host, LOCAL_HOST)
        if blocked:
            c_writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 13\r\nConnection: close\r\n\r\nEngellendi.\r\n")
            await c_writer.drain()
            return None

        kept = [
            h for h in lines[1:]
            if h and not h.lower().startswith(("proxy-connection:", "proxy-authorization:", "connection:", "keep-alive:"))
        ]
        kept.append("Connection: close")
        raw_req = (f"{method} {path} {version}\r\n" + "\r\n".join(kept) + "\r\n\r\n").encode("latin-1", errors="replace")

        try:
            t_reader, t_writer = await self.engine.open_target(host, port, "127.0.0.1", c_writer)
        except Exception:
            c_writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 15\r\nConnection: close\r\n\r\n502 Bad Gateway")
            await c_writer.drain()
            return None

        self._active_writers.add(t_writer)
        t_writer.write(raw_req)
        await t_writer.drain()
        await self._pipe_pair(c_reader, c_writer, t_reader, t_writer)
        return t_writer
