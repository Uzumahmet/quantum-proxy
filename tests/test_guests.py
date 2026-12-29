import tempfile
import unittest
from pathlib import Path
from http.client import HTTPConnection
from urllib.parse import urlencode
import re
import socket
from unittest.mock import patch

from core.guest_book import GuestBook
from core.guest_portal import Portal, dns


class Guests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.book = GuestBook(Path(self.temp.name))
        self.mac = "020304050607"
        self.portal = Portal("127.0.0.1", self.book, lambda ip: (self.mac, self.book.allowed(self.mac)), lambda: None)

    def join(self):
        code = self.book.create("Ömer")
        self.assertTrue(self.book.request(self.mac, "Ömer", code, self.book.nonce(self.mac)))
        self.assertFalse(self.book.request("000000000001", "Ömer", code, self.book.nonce("000000000001")))
        return self.book.snapshot({})["rows"][0]["id"]

    def test_remember_and_revoke(self):
        self.book.decide(self.join(), "save")
        restored = GuestBook(self.book.path.parent)
        self.assertTrue(restored.allowed(self.mac))
        self.assertFalse(restored.allowed("001122334455"))
        row = restored.snapshot({"192.168.137.23":self.mac})["rows"][0]
        self.assertEqual(row["ip"], "192.168.137.23")
        self.assertNotIn(self.mac, self.book.path.read_text())
        restored.decide(row["id"], "forget")
        self.assertFalse(GuestBook(self.book.path.parent).allowed(self.mac))

    def test_reject_session_and_expiry(self):
        self.book.decide(self.join(), "reject")
        self.assertFalse(self.book.allowed(self.mac))
        self.book.decide(self.join(), "once")
        self.assertTrue(self.book.allowed(self.mac))
        self.book.reset()
        self.assertFalse(self.book.allowed(self.mac))
        with patch("core.guest_book.time.monotonic", return_value=0):
            token = self.join()
            code = self.book.create("Ömer")
        with patch("core.guest_book.time.monotonic", return_value=601):
            self.assertFalse(self.book.request(self.mac,"Ömer",code,self.book.nonce(self.mac)))
            with self.assertRaises(ValueError):
                self.book.decide(token, "save")

    def test_rate_limit(self):
        code = self.book.create("Ömer")
        for _ in range(5):
            self.assertFalse(self.book.request(self.mac, "Ömer", "bad", self.book.nonce(self.mac)))
        self.assertFalse(self.book.request(self.mac, "Ömer", code, self.book.nonce(self.mac)))

    def test_phone_flow(self):
        p = self.portal
        p.start(0, 0, ["192.0.2.1"])
        self.addCleanup(p.close)
        def visit(host=None, form=None):
            c = HTTPConnection(*p.servers[0].server_address, timeout=3)
            headers = {"Host":host} if host else {}
            if form:
                headers["Content-Type"] = "application/x-www-form-urlencoded"
                c.request("POST","/join",urlencode(form),headers)
            else:
                c.request("GET","/generate_204" if host else "/", headers=headers)
            r = c.getresponse()
            body = r.read().decode()
            c.close()
            return r.status, r.getheader("Location"), body
        probe = "connectivitycheck.gstatic.com"
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
            s.settimeout(2)
            s.sendto(dns.message.make_query(probe,"A").to_wire(), p.servers[2].server_address)
            reply = dns.message.from_wire(s.recv(4096))
            self.assertEqual(reply.answer[0][0].address, p.ip)
            self.assertEqual(reply.answer[0].ttl, 0)
        self.assertEqual(visit(probe)[:2], (302,p.url))
        nonce = re.search('name="nonce" value="(.*?)"', visit()[2])[1]
        code = self.book.create("Ömer")
        form = dict(name="Ömer",code=code,nonce=nonce)
        self.assertEqual(visit(probe, form)[0],403)
        self.assertEqual(visit(form=dict(form,nonce="x"))[1],"/retry")
        self.assertEqual(visit(form=form)[1],"/")
        self.assertIn("Onay bekleniyor",visit()[2])
        self.book.decide(self.book.snapshot({})["rows"][0]["id"],"save")
        self.assertEqual(visit(probe)[0],204)
        self.assertIn("Success",visit("captive.apple.com")[2])
        self.mac = "001122334455"
        self.assertEqual(visit(probe)[0],302)

    def test_desktop_gate_sync(self):
        from core.engine import ProxyEngine
        from core.guests import Guests
        engine = ProxyEngine(Path(self.temp.name))
        g = Guests(engine, lambda _: None)
        ip = "192.168.137.8"
        mac = self.mac
        live = {ip: mac}
        with patch("core.guests.hotspot",return_value=("192.168.137.1",11)), \
             patch("core.guests.neighbors",return_value=live), \
             patch("core.guests.Portal"), patch("core.guests.Session") as session, \
             patch.object(g,"watch"):
            session.return_value.exchange.side_effect = lambda wanted:list(wanted)
            g.command("start","")
            self.addCleanup(g.stop)
            self.assertFalse(g.guard(ip))
            self.assertIn("Misafir", engine.check_client(ip)[1])
            code = g.command("invite","Test")
            self.assertTrue(g.book.request(mac,"Test",code,g.book.nonce(mac)))
            g.command("save",g.snapshot()["rows"][0]["id"])
            self.assertTrue(g.guard(ip))
            live[ip] = "000000000002"
            self.assertFalse(g.guard(ip))
            g.sync()
            self.assertEqual(g.applied,{})
            new_ip = "192.168.137.11"
            live[new_ip] = mac
            g.sync()
            self.assertTrue(g.guard(new_ip))
            engine.set_vpn_blocked(True)
            g.sync()
            self.assertFalse(g.guard(new_ip))
            engine.set_vpn_blocked(False)
            g.sync()
            self.assertTrue(g.guard(new_ip))
            engine.block_ip(new_ip)
            g.sync()
            self.assertFalse(g.guard(new_ip))
            engine.unblock_ip(new_ip)
            g.command("stop","")
            self.assertTrue(g.guard(ip))
            g.command("start","")
            self.assertTrue(g.guard(new_ip))
            g.command("forget",g.snapshot()["rows"][0]["id"])
            self.assertFalse(g.guard(new_ip))
            g.stop()
            self.assertFalse(g.snapshot()["active"])

    def test_service_bind_failure(self):
        from core.engine import ProxyEngine
        from core.guests import Guests
        g = Guests(ProxyEngine(Path(self.temp.name)), lambda _: None)
        with patch("core.guests.hotspot",return_value=("192.168.137.1",11)), \
             patch("core.guests.neighbors",return_value={}), \
             patch("core.guests.Portal") as portal, patch("core.guests.Session") as session:
            portal.return_value.start.side_effect = OSError("busy")
            with self.assertRaises(OSError):
                g.start()
            session.return_value.close.assert_called_once()
            self.assertFalse(g.snapshot()["active"])
            self.assertTrue(g.guard("192.168.137.3"))

    def test_android_early_detection(self):
        p=self.portal
        p.lookup=lambda ip:(None,False)
        p.start(0,0,["192.0.2.1"])
        self.addCleanup(p.close)
        p.host="portal.example.org"
        probe="connectivitycheck.gstatic.com"
        q=dns.message.make_query(probe,"A")
        self.assertIsNone(p.answer("10.0.0.1",q.to_wire()))
        r=dns.message.from_wire(p.answer(p.ip,q.to_wire()))
        self.assertTrue(r.flags & dns.flags.RA)
        self.assertEqual(r.answer[0][0].address,p.ip)
        c=HTTPConnection(*p.servers[0].server_address,timeout=3)
        c.request("GET","/generate_204",headers={"Host":probe})
        response=c.getresponse()
        self.assertEqual(response.status,302)
        self.assertEqual(response.getheader("Location"),"https://portal.example.org/")
        c.close()
        self.assertEqual(p.progress,{"dns":1,"redirect":1,"page":0})
        other=dns.message.make_query("unrelated.example.org","A")
        self.assertEqual(dns.message.from_wire(p.answer(p.ip,other.to_wire())).rcode(),dns.rcode.REFUSED)

    def test_system_dns_switch(self):
        p = self.portal
        p.start(0,0)
        self.addCleanup(p.close)
        q = dns.message.make_query("example.org","A").to_wire()
        with patch("core.guest_portal.socket.getaddrinfo") as resolve:
            self.assertEqual(dns.message.from_wire(p.answer(p.ip,q)).rcode(),dns.rcode.REFUSED)
            resolve.assert_not_called()
            self.book.decide(self.join(),"save")
            for address in ("192.0.2.1","192.0.2.2"):
                resolve.return_value = [(None,None,None,None,(address,0))]
                self.assertEqual(dns.message.from_wire(p.answer(p.ip,q)).answer[0][0].address,address)
            resolve.side_effect=socket.gaierror(socket.EAI_AGAIN,"timeout")
            self.assertEqual(dns.message.from_wire(p.answer(p.ip,q)).rcode(),dns.rcode.SERVFAIL)
            self.assertEqual(p.dns_status[self.mac],"DNS hatası")
            p.blocked=lambda name,ip: True
            self.assertEqual(dns.message.from_wire(p.answer(p.ip,q)).rcode(),dns.rcode.NXDOMAIN)
            self.assertEqual(resolve.call_count,3)

    def test_windows_captive_probe(self):
        p=self.portal
        p.start(0,0)
        self.addCleanup(p.close)
        p.host="portal.example.org"
        for host in ("dns.msftncsi.com","www.msftconnecttest.com","www.msftncsi.com"):
            wire=dns.message.make_query(host,"A").to_wire()
            self.assertEqual(dns.message.from_wire(p.answer(p.ip,wire)).answer[0][0].address,p.ip)
        for path in ("/connecttest.txt","/redirect"):
            c=HTTPConnection(*p.servers[0].server_address,timeout=3)
            c.request("GET",path,headers={"Host":"www.msftconnecttest.com"})
            response=c.getresponse()
            self.assertEqual(response.status,302)
            self.assertEqual(response.getheader("Location"),p.entry)
            c.close()

    def test_windows_client_identity(self):
        from system import guest_filter as gf
        ip = "192.168.137.23"
        client = {ip:"020304050607"}
        with patch.object(gf,"_last_clients",(None,0,{})), patch.object(gf,"tethered_clients",return_value=client), patch.object(gf,"_arp_clients",return_value={}) as arp:
            self.assertEqual(gf.neighbors(11),client)
            arp.return_value={ip:"020304050608"}
            gf._last_clients=(None,0,{})
            self.assertEqual(gf.neighbors(11),{})
