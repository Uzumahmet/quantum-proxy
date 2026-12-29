import re
import ipaddress
import ssl
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from http.client import HTTPSConnection, HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from core.guest_book import GuestBook
from core.guest_portal import Portal, dns
from core.live_traffic import LiveTraffic
from core.engine import ProxyEngine
from core.portal_tls import context


class Version4(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_counters(self):
        sample = LiveTraffic()
        d = {k:SimpleNamespace(bytes_recv=0,bytes_sent=0) for k in ("Wi-Fi","Ethernet 2","QuantumApps")}
        with patch("core.live_traffic.psutil.net_io_counters",return_value=d), patch("core.live_traffic.time.monotonic",side_effect=[0,1,2]):
            self.assertEqual(sample.sample({})["rx"],0)
            for row in d.values():
                row.bytes_recv = 125000
                row.bytes_sent = 250000
            r = sample.sample({})
            self.assertEqual((r["rx"],r["tx"],r["history"]),(2,4,[0,6]))
            d["Wi-Fi"].bytes_recv = 1
            self.assertEqual(sample.sample({})["rx"],0)

    def test_pc_filter(self):
        e = ProxyEngine(self.root)
        e.pc_filter.add_custom_domain("pc.example.org")
        e.access.add_custom_domain("phone.example.org")
        e.access.set_adblock_enabled(False)
        e.pc_filter.add_whitelist_domain("phone.example.org")
        e = ProxyEngine(self.root)
        self.assertTrue(e.adblock_local_pc)
        self.assertFalse(e.access.adblock_enabled)
        self.assertTrue(e.pc_filter.check_domain_block("pc.example.org")[0])
        self.assertFalse(e.access.check_domain_block("pc.example.org")[0])
        self.assertTrue(e.access.check_domain_block("phone.example.org")[0])
        self.assertFalse(e.pc_filter.check_domain_block("phone.example.org")[0])

    def credentials(self):
        host = "portal.example.org"
        key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME,host)])
        now = datetime.now(timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(days=1))
                .not_valid_after(now+timedelta(days=1))
                .add_extension(x509.SubjectAlternativeName([x509.DNSName(host),x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),False)
                .sign(key,hashes.SHA256()))
        (self.root/"cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        (self.root/"key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        return dict(host=host,owner="Test",contact="test@example.org",
                    cert=str(self.root/"cert.pem"),key=str(self.root/"key.pem"))

    def test_membership(self):
        config = self.credentials()
        with self.assertRaises(ValueError):
            context(dict(config,host="wrong.example.org"))
        mac = "020304050607"
        b = GuestBook(self.root)
        a = b.accounts
        a.setup(config)
        p = Portal("127.0.0.1",b,lambda ip:(mac,b.allowed(mac)),lambda:None)
        p.start(0,0,["192.0.2.1"],tls_port=0)
        self.addCleanup(p.close)
        client = ssl.create_default_context(cafile=config["cert"])
        def visit(path,fields=None):
            c = HTTPSConnection("127.0.0.1",p.servers[0].server_port,context=client,timeout=6)
            headers={"Host":p.host,"Origin":"https://"+p.host,"Content-Type":"application/x-www-form-urlencoded"}
            c.request("POST" if fields else "GET",path,urlencode(fields) if fields else None,headers)
            r = c.getresponse()
            body=r.read().decode()
            c.close()
            return r.status,body
        import json
        status,body=visit("/capport")
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body),{"captive":True,"user-portal-url":"https://"+p.host+"/"})
        for path in ("/", "/register", "/privacy", "/terms"):
            status, html = visit(path)
            self.assertEqual(status, 200)
            self.assertIn("Quantum Proxy", html)
            self.assertIn("data:image/png;base64,", html)
            self.assertIn("prefers-color-scheme:dark", html)
        self.assertIn("KVKK",visit("/privacy")[1])
        self.assertIn("Sürüm",visit("/terms")[1])
        q = dns.message.make_query(p.host,"A")
        self.assertEqual(dns.message.from_wire(p.answer("127.0.0.1",q.to_wire())).answer[0][0].address,p.ip)
        c = HTTPConnection(*p.servers[1].server_address,timeout=3)
        c.request("GET","/")
        r=c.getresponse()
        self.assertEqual(r.getheader("Location"),"https://"+p.host+"/")
        c.close()
        nonce = re.search('name="nonce" value="(.*?)"',visit("/register")[1])[1]
        secret = "Test-account-1234"
        data = dict(nonce=nonce,name="Zeynep",password=secret,repeat=secret,email="z@example.org",mode="register",accept="4.0-1")
        self.assertEqual(visit("/account",dict(data,accept=""))[0],400)
        self.assertEqual(visit("/account",data)[0],303)
        self.assertFalse(b.allowed(mac))
        self.assertIn("onay",visit("/")[1])
        uid = a.snapshot({})[0]["id"]
        a.manage("active",uid)
        self.assertTrue(b.allowed(mac))
        self.assertTrue(GuestBook(self.root).allowed(mac))
        self.assertEqual(json.loads(visit("/capport")[1]),{"captive":False})
        self.assertNotIn(secret,a.file.read_text())
        self.assertNotIn("digest",str(b.snapshot({})))
        mac = "020304050608"
        second=dict(data,nonce=b.nonce(mac))
        self.assertEqual(visit("/account",second)[0],400)
        self.assertIn("kullanımda",p.events[0])
        self.assertEqual(visit("/account",dict(second,name="Second",email="second@example.org"))[0],303)
        self.assertEqual(b.snapshot({})["waiting"],1)
        self.assertFalse(b.allowed(mac))
        second_uid=next(u["id"] for u in a.snapshot({}) if u["status"]=="pending")
        a.manage("active",second_uid)
        self.assertTrue(b.allowed(mac))
        self.assertIn("bağlı",visit("/register")[1])
        a.manage("delete",second_uid)
        login=dict(name=data["email"],password=secret,nonce=b.nonce(mac))
        self.assertEqual(visit("/account",dict(login,password="wrong-password"))[0],400)
        self.assertEqual(visit("/account",login)[0],303)
        self.assertEqual(b.snapshot({})["waiting"],0)
        self.assertIn("Mevcut",p.events[0])
        self.assertNotIn(secret,str(p.events))
        self.assertTrue(b.allowed(mac))
        mac = "020304050609"
        login.update(name="zeynep",nonce=b.nonce(mac))
        self.assertEqual(visit("/account",login)[0],400)
        a.manage("limit",uid,3)
        self.assertEqual(visit("/account",login)[0],303)
        self.assertIn("Cihazlarım",visit("/")[1])
        self.assertIn("Cihazlarım",visit("/devices")[1])
        form=dict(nonce=b.nonce(mac),password=secret)
        self.assertEqual(visit("/devices",dict(form,password="wrong-password"))[0],400)
        status,html=visit("/devices",form)
        self.assertEqual(status,200)
        self.assertIn("3 / 3",html)
        self.assertNotIn(secret,html)
        self.assertEqual(visit("/devices",dict(form,target="unknown"))[0],400)
        target=re.search('name="target" value="(.*?)"',html)[1]
        self.assertIn("2 / 3",visit("/devices",dict(form,target=target))[1])
        self.assertTrue(b.allowed(mac))
        self.assertEqual(visit("/devices",dict(form,target=target))[0],400)
        a.manage("suspended",uid)
        self.assertFalse(b.allowed(mac))
        a.manage("active",uid)
        a.manage("revoke",uid,b.key(mac))
        self.assertFalse(b.allowed(mac))
        new = a.manage("reset",uid)
        self.assertFalse(a.snapshot({})[0]["devices"])
        self.assertEqual(visit("/account",dict(login,password=new))[0],303)
        a.manage("policy",uid,dict(route="wifi",daily=1,monthly=0,speed=2,start="22:00",end="06:00"))
        with patch("core.accounts.time.strftime",return_value="23:00"):
            self.assertTrue(b.allowed(mac))
        with patch("core.accounts.time.strftime",return_value="10:00"):
            self.assertFalse(b.allowed(mac))
        self.assertEqual(a.policy(b.key(mac),1024**2)[1]["route"],"wifi")
        a.flush(True)
        with self.assertRaises(ConnectionError):
            GuestBook(self.root).accounts.policy(b.key(mac))
        a.manage("logout",uid)
        self.assertFalse(b.allowed(mac))
        a.manage("delete",uid)
        self.assertEqual(GuestBook(self.root).accounts.snapshot({}),[])
