"""Exercise portal sockets on an empty hotspot, without changing firewall policy."""
from pathlib import Path
import sys
import tempfile
from http.client import HTTPConnection

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from system.guest_filter import hotspot, neighbors
from core.guest_portal import Portal, dns
from core.guest_book import GuestBook


if __name__ == "__main__":
    ip, index = hotspot()
    if neighbors(index):
        sys.exit("Hotspot occupied")
    with tempfile.TemporaryDirectory() as folder:
        approved = False
        def lookup(addr):
            return ("020304050607", approved) if addr == ip else (None, False)
        portal = Portal(ip, GuestBook(Path(folder)), lookup, lambda: None)
        try:
            portal.start()
            name = "captive.apple.com"
            for query in [dns.query.udp, dns.query.tcp]:
                r = query(dns.message.make_query(name,"A"), ip, timeout=3)
                assert r.answer[0][0].address == ip
            web = HTTPConnection(ip,timeout=3)
            web.request("GET","/hotspot-detect.html",headers={"Host":name})
            r = web.getresponse()
            assert r.status == 302 and r.getheader("Location") == portal.url
            web.close()
            print("Hotspot local HTTP and TCP/UDP DNS detection OK")
            approved = True
            for query in [dns.query.udp, dns.query.tcp]:
                reply = query(dns.message.make_query("example.com","A"),ip,timeout=9)
                assert reply.answer and reply.answer[0][0].address != ip, reply.rcode()
            print("Local client with simulated permission, upstream DNS OK")
        finally:
            portal.close()
