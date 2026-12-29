"""HTTP captive portal and DNS restricted to clients of the local hotspot."""
import ipaddress
import json
import socket
import time
import re
import dns.flags
from core import portal_tls
import socketserver
import struct
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

import dns.message
import dns.query
import dns.resolver
import dns.rrset

PROBES = {"connectivitycheck.gstatic.com", "connectivitycheck.android.com",
          "dns.msftncsi.com", "ipv6.msftconnecttest.com", "ipv6.msftncsi.com", "msftconnecttest.com",
          "clients3.google.com", "captive.apple.com", "www.apple.com",
          "www.msftconnecttest.com", "www.msftncsi.com", "connectivitycheck.platform.hicloud.com",
          "connect.rom.miui.com", "www.google.com", "www.gstatic.com",
          "connectivitycheck.googleapis.com", "connectivitycheck.gstatic.cn",
          "www.google.cn", "connectivitycheck.platform.hicloud.com.cn", "connectivitycheck.samsung.com",
          "connectivitycheck.android.net", "connectivitycheck.oppo.com", "connectivitycheck.vivo.com"}
from base64 import b64encode
from pathlib import Path

# Embed the packaged icon so Android can render it before network access is granted.
_LOGO = b64encode((Path(__file__).resolve().parents[1]/"web/assets/logo_64.png").read_bytes()).decode("ascii")
SHELL = """<!doctype html><html lang="tr"><meta charset=utf-8>
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#5066e8">
<title>Quantum Proxy · Erişim Portalı</title>
<style>
*{box-sizing:border-box}
:root{color-scheme:light dark;--bg:#edf2fb;--card:#fff;--text:#182137;--sub:#526180;--line:#d6dfef;--link:#364dc6;--field:#f8faff}
@media(prefers-color-scheme:dark){:root{--bg:#10162a;--card:#1b233a;--text:#f4f7ff;--sub:#bdcae7;--line:#374466;--link:#a6b7ff;--field:#121b30}}
body{margin:0;min-height:100vh;padding:clamp(12px,5vh,56px) 12px;background:radial-gradient(ellipse at top left,#4779f027,transparent 70%),var(--bg);color:var(--text);font:16px/1.5 "Segoe UI",system-ui,sans-serif}
main{margin:auto;max-width:440px;background:var(--card);padding:clamp(18px,6vw,32px);border:1px solid var(--line);border-radius:24px;box-shadow:0 14px 48px #172e6614;overflow-wrap:anywhere}
header{display:flex;align-items:center;gap:14px;padding-bottom:18px;border-bottom:1px solid var(--line)}
header strong{display:block;font-size:20px;letter-spacing:-.5px}h1{font-size:24px;line-height:1.23;letter-spacing:-.5px;margin:20px 0 16px}
p,small{color:var(--sub)}small{display:block;font-size:13px}label{display:block;font-size:14px;font-weight:550}
input:not([type=checkbox]),button{display:block;width:100%;font:inherit;font-size:16px;padding:13px;border-radius:12px;border:1px solid var(--line);margin:6px 0 14px;color:var(--text);background:var(--field)}
input[type=checkbox]{accent-color:#5066e8;width:18px;height:18px;vertical-align:middle}
button{cursor:pointer;font-weight:650;color:white;background:linear-gradient(110deg,#385bd9,#6146cd);border:none;min-height:48px}
:focus-visible{outline:3px solid var(--link);outline-offset:2px}a{color:var(--link);text-underline-offset:3px}
footer{margin-top:22px;border-top:1px solid var(--line);padding-top:16px;font-size:13px}footer,form+p{text-align:center}
@media(max-height:600px){body{padding:8px}main{padding:16px}header{padding-bottom:10px}h1{margin:10px 0}}
</style><main><header><img alt="" width="52" height="52" src="data:image/png;base64,"""+_LOGO+""""><div><strong>Quantum Proxy</strong><small>Erişim Portalı</small></div></header>"""


class Limited(socketserver.ThreadingMixIn):
    daemon_threads = True
    allow_reuse_address = False
    def process_request(self, request, client_address):
        if not self.slots.acquire(False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, *args):
        try:
            super().process_request_thread(*args)
        finally:
            self.slots.release()

    def handle_error(self, *args):
        pass  # Never log client URLs, DNS names or request bodies.


class Web(Limited, HTTPServer):
    pass


class SecureWeb(Web):
    def finish_request(self, request, client_address):
        request.settimeout(5)
        with self.portal.context.wrap_socket(request,server_side=True) as wrapped:
            super().finish_request(wrapped,client_address)


class TCP(Limited, socketserver.TCPServer):
    pass


class UDP(Limited, socketserver.UDPServer):
    pass


class Page(BaseHTTPRequestHandler):
    timeout = 4

    def log_message(self, *args):
        pass

    def reply(self, status, content="", location=None, refresh=False, mime="text/html; charset=utf-8"):
        body = content.encode("utf8")
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'self'; frame-ancestors 'none'")
        self.send_header("Referrer-Policy", "strict-origin")
        if location:
            self.send_header("Location", location)
        if refresh:
            self.send_header("Refresh", "2; url=/")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        p = self.server.portal
        ip = self.client_address[0]
        if not p.local(ip):
            return self.reply(403)
        mac, connected = p.lookup(ip)
        host = self.headers.get("Host", "").lower().split(":")[0].rstrip(".")
        if isinstance(self.server, SecureWeb):
            if host != p.host:
                return self.reply(403)
            if self.path=="/capport":
                result = {"captive":not connected}
                if not connected:
                    result["user-portal-url"]=p.entry
                return self.reply(200,json.dumps(result),mime="application/captive+json")
            if not mac:
                return self.reply(200,SHELL+"<p>Wi-Fi bağlantınız doğrulanıyor…</p></main>",refresh=True)
            p.mark("page")
            return portal_tls.render(self, mac, connected, SHELL)
        if host != p.ip:
            if host not in PROBES:
                return self.reply(403)
            if not connected:
                p.mark("redirect")
                return self.reply(302, location=p.entry)
            if host.endswith("apple.com"):
                return self.reply(200, "<HTML><HEAD><TITLE>Success</TITLE></HEAD><BODY>Success</BODY></HTML>")
            if host.endswith((".msftconnecttest.com",".msftncsi.com")) or host=="msftconnecttest.com":
                if self.path.split("?")[0] == "/redirect":
                    return self.reply(302,location=p.entry)
                return self.reply(200, "Microsoft Connect Test" if "connecttest" in host else "Microsoft NCSI")
            return self.reply(204)
        if p.host:
            p.mark("redirect")
            return self.reply(302,location=p.entry)
        if not mac:
            return self.reply(200,SHELL+"<p>Wi-Fi bağlantınız doğrulanıyor…</p></main>",refresh=True)
        p.mark("page")
        if connected:
            return self.reply(200, SHELL+"<h1>Erişim onaylandı</h1><p>Bu pencereyi kapatabilirsiniz.</p></main>")
        with p.book.lock:
            p.book.expire()
            waiting = p.book.key(mac) in p.book.pending
        if waiting or p.book.allowed(mac):
            title = "Onay bekleniyor" if waiting else "Erişim kontrol ediliyor"
            return self.reply(200, SHELL+f"<h1>{title}</h1><p>Bu ekran otomatik yenilenir.</p><a href='/'>Yenile</a></main>", refresh=True)
        error = "<p>Adı ve kodu kontrol edin. Çok sayıda denemeden sonra bir dakika bekleyin.</p>" if self.path == "/retry" else ""
        return self.reply(200, SHELL+f"""<h1>Oturum aç</h1>{error}
<p>Ağ sahibinden aldığınız misafir bilgilerini kullanın.</p>
<form method="post" action="/join" autocomplete="off">
<input type="hidden" name="nonce" value="{p.book.nonce(mac)}">
<label>Davet adı<input name="name" required maxlength="32"></label>
<label>Tek kullanımlık şifre<input name="code" type="password" inputmode="numeric"
autocomplete="one-time-code" required minlength="8" maxlength="8" pattern="[0-9]{{8}}"></label>
<button>Onay iste</button></form><small>Kişisel hesap şifrenizi girmeyin.
Onaylanırsanız ağ sahibi cihazınızı sonraki bağlantılar için hatırlayabilir.</small></main>""")

    do_HEAD = do_GET

    def do_POST(self):
        p = self.server.portal
        mac, _ = p.lookup(self.client_address[0])
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 4096:
                return self.reply(413)
            body = self.rfile.read(size)
        except ValueError:
            return self.reply(400)
        if isinstance(self.server, SecureWeb):
            return portal_tls.submit(self, mac, body, SHELL)
        if p.host:
            return self.reply(403)
        if (not mac or self.path != "/join" or self.headers.get("Host") != p.url.split("/")[2]
                or self.headers.get("Origin", p.url[:-1]) != p.url[:-1]
                or self.headers.get_content_type() != "application/x-www-form-urlencoded"):
            return self.reply(403)
        try:
            data = parse_qs(body.decode(), max_num_fields=3)
            ok = p.book.request(mac, data["name"][0], data["code"][0], data["nonce"][0])
        except (KeyError, ValueError):
            ok = False
        self.reply(303, location="/" if ok else "/retry")
        if ok:
            p.notify()


class Query(socketserver.BaseRequestHandler):
    def handle(self):
        tcp = isinstance(self.server, TCP)
        if tcp:
            self.request.settimeout(4)
            with self.request.makefile("rb") as stream:
                n = struct.unpack("!H", stream.read(2))[0]
                if n > 4096:
                    return
                data = stream.read(n)
        else:
            data, sock = self.request
        answer = self.server.portal.answer(self.client_address[0], data, tcp)
        if answer:
            if tcp:
                self.request.sendall(struct.pack("!H", len(answer))+answer)
            else:
                sock.sendto(answer, self.client_address)


class Portal:
    def __init__(self, ip, book, lookup, notify):
        self.ip, self.book, self.lookup, self.notify = ip, book, lookup, notify
        self.slots = threading.BoundedSemaphore(36)
        self.dns_slots = threading.BoundedSemaphore(24)
        self.events = []
        self.wait_reason = lambda ip, mac: "Bağlantı kontrol ediliyor"
        self.dns_status = {}
        self.upstream = None
        self.servers = []
        self.host = ''
        self.progress = {"dns":0,"redirect":0,"page":0}
        self.progress_lock = threading.Lock()

    @property
    def entry(self):
        return "https://"+self.host+"/" if self.host else self.url

    def local(self, ip):
        if self.ip=="127.0.0.1":
            return ip=="127.0.0.1"
        return ip==self.ip or (ip.startswith("192.168.137.") and 1<int(ip.split(".")[-1])<255)

    def mark(self, event):
        with self.progress_lock:
            self.progress[event]+=1

    def report(self, message):
        with self.progress_lock:
            self.events = [time.strftime("%H:%M:%S · ")+message, *self.events[:3]]

    def resolve_address(self, item, response, mac):
        # Follow the system resolver even if the VPN changed after portal startup.
        name = item.name.to_text()
        if not re.fullmatch(r"(?:[a-zA-Z0-9_-]{1,63}\.){2,}", name):
            response.set_rcode(dns.rcode.REFUSED)
            return
        family = socket.AF_INET if item.rdtype == dns.rdatatype.A else socket.AF_INET6
        try:
            records = socket.getaddrinfo(name, None, family, socket.SOCK_STREAM)
            addresses = list(dict.fromkeys(record[4][0] for record in records))
            if addresses:
                response.answer.append(dns.rrset.from_text(item.name, 15, "IN", item.rdtype, *addresses))
                self.dns_status[mac] = "DNS yanıt verdi"
        except socket.gaierror as exc:
            if exc.errno in (socket.EAI_NONAME, getattr(socket, "EAI_NODATA", 11004), 11001, 11004):
                # Missing AAAA must not invalidate a usable A record.
                return
            self.dns_status[mac] = "DNS hatası"
            response.set_rcode(dns.rcode.SERVFAIL)

    def answer(self, ip, data, tcp=False):
        if not self.local(ip) or len(data)>4096:
            return
        mac, connected = self.lookup(ip)
        connected = bool(mac and connected)
        q = dns.message.from_wire(data)
        if q.flags & dns.flags.QR or q.opcode() or len(q.question) != 1:
            return
        item = q.question[0]
        r = dns.message.make_response(q,recursion_available=True)
        name = item.name.to_text().lower().rstrip(".")
        if name in PROBES and not connected and item.rdtype==dns.rdatatype.A:
            self.mark("dns")
        if self.host and item.name.to_text().lower().rstrip(".")==self.host:
            if item.rdtype==dns.rdatatype.A:
                r.answer.append(dns.rrset.from_text(item.name,0,"IN","A",self.ip))
            return r.to_wire()
        if connected:
            if getattr(self, "blocked", None) and self.blocked(item.name.to_text().rstrip("."), ip):
                r.set_rcode(dns.rcode.NXDOMAIN)
                return r.to_wire()
            if self.upstream is None and item.rdtype in (dns.rdatatype.A, dns.rdatatype.AAAA):
                self.resolve_address(item, r, mac)
                return r.to_wire(max_size=65535 if tcp else max(512, min(q.payload, 4096)), prefer_truncation=True)
            for upstream in (self.upstream if self.upstream is not None else self.nameservers()):
                try:
                    response = (dns.query.tcp if tcp else dns.query.udp)(q, upstream, timeout=2)
                    return response.to_wire(max_size=65535 if tcp else max(512, min(q.payload, 4096)), prefer_truncation=True)
                except (OSError, dns.exception.DNSException):
                    continue
            r.set_rcode(dns.rcode.SERVFAIL)
        elif name not in PROBES:
            r.set_rcode(dns.rcode.REFUSED)
        elif item.rdtype == dns.rdatatype.A:
            r.answer.append(dns.rrset.from_text(item.name, 0, "IN", "A", self.ip))
        return r.to_wire()

    @staticmethod
    def nameservers(servers=None):
        if servers is None:
            try:
                servers = dns.resolver.Resolver().nameservers
            except dns.exception.DNSException:
                return []
        return [s for s in servers if isinstance(s, str) and not s.startswith("192.168.137.")
                         and not ipaddress.ip_address(s).is_loopback][:3]

    def start(self, web=80, dns_port=53, upstream=None, tls_port=443):
        self.upstream = None if upstream is None else self.nameservers(upstream)
        if self.upstream == []:
            raise ValueError("Hotspot dışında kullanılabilir DNS sunucusu bulunamadı.")
        try:
            listeners = [(Web, web, Page), (TCP, dns_port, Query), (UDP, dns_port, Query)]
            if self.book.accounts.config:
                self.host = self.book.accounts.config["host"]
                self.context = portal_tls.context(self.book.accounts.config)
                listeners.insert(0,(SecureWeb,tls_port,Page))
            self.url = "http://"+self.ip+"/"
            for cls, port, handler in listeners:
                server = cls((self.ip, port), handler)
                server.portal = self
                server.slots = self.dns_slots if handler is Query else self.slots
                if cls is Web:
                    self.url = "http://"+self.ip+("" if web == 80 else ":"+str(server.server_port))+"/"
                threading.Thread(target=server.serve_forever, args=(.1,), daemon=True).start()
                self.servers.append(server)
        except Exception:
            self.close()
            raise

    def close(self):
        for server in self.servers:
            server.shutdown()
            server.server_close()
        self.servers.clear()
