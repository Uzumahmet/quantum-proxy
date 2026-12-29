import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, MagicMock

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as fmt
from cryptography.hazmat.primitives.asymmetric import ec
from core import certificates as cert
from core.engine import ProxyEngine
from core.guests import Guests
from core.portal_tls import context


class CertificateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.notices = []
        self.guests = Guests(ProxyEngine(self.root),self.notices.append)
        self.manager = cert.Certificates(self.guests,self.notices.append)
        self.opts = dict(host="example-test.duckdns.org",token="simulated-test-only-not-real",owner="Owner",
                         contact="owner@example.org",auto=True,terms=cert.TERMS)

    def make_chain(self):
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME,self.opts["host"])])
        now = datetime.now(timezone.utc)
        certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                       .public_key(key.public_key()).serial_number(x509.random_serial_number())
                       .not_valid_before(now-timedelta(days=70)).not_valid_after(now+timedelta(days=20))
                       .add_extension(x509.SubjectAlternativeName([x509.DNSName(self.opts["host"])]),False)
                       .sign(key,hashes.SHA256()))
        return certificate.public_bytes(fmt.Encoding.PEM).decode(),key

    def test_private_material_and_renewal(self):
        m = self.manager
        m.install(self.opts,*self.make_chain())
        config = m.accounts.config
        self.assertIn("ENCRYPTED PRIVATE KEY",Path(config["key"]).read_text())
        self.assertNotIn(self.opts["token"],m.settings.read_text())
        self.assertNotIn(self.opts["token"],repr(m.snapshot()))
        self.assertNotIn(self.opts["token"],repr(self.guests.snapshot()))
        self.assertTrue(m.snapshot()["valid"])
        self.assertTrue(context(config))
        second = cert.Certificates(self.guests,self.notices.append)
        with patch.object(second,"start") as start:
            second.tick()
            second.tick()
            start.assert_called_once_with("renew",{})
        second.start("forget",{})
        self.assertFalse(second.settings.exists())
        self.assertFalse(second.snapshot()["auto"])
        self.assertTrue(context(config))

    def test_no_plaintext_errors_or_unapproved_order(self):
        m=self.manager
        with self.assertRaises(cert.Problem):
            m.start("issue",dict(self.opts,terms=""))
        with self.assertRaises(cert.Problem):
            m.start("issue",dict(self.opts,host="not.duckdns.org.other.org"))
        with patch("core.certificates.issue",side_effect=OSError(self.opts["token"])):
            m.run("issue",self.opts)
        self.assertTrue(m.snapshot()["failed"])
        self.assertFalse(m.snapshot()["busy"])
        self.assertNotIn(self.opts["token"],repr(self.notices))
        self.assertFalse(m.settings.exists())

    def test_txt_guard(self):
        m=self.manager
        with patch("core.certificates.txt",return_value={"preserve"}), patch("core.certificates.update") as write:
            with self.assertRaises(cert.Problem):
                cert.challenge(self.opts["host"],self.opts["token"],"new",lambda:None,m.state,m.journal)
            write.assert_not_called()
        with patch("core.certificates.txt",side_effect=[set(),{"new"},{"new"}]), patch("core.certificates.update") as write, patch("core.certificates.time.sleep"):
            with self.assertRaises(ValueError):
                cert.challenge(self.opts["host"],self.opts["token"],"new",lambda:int("failed"),m.state,m.journal)
            self.assertEqual([call.args[-1] for call in write.call_args_list],["new",""])
            self.assertFalse(m.journal.exists())

    def test_no_ip_update(self):
        with patch("core.certificates.requests.Session") as session:
            get = session.return_value.__enter__.return_value.get
            get.return_value.status_code=200
            get.return_value.text="OK"
            cert.update(self.opts["host"],self.opts["token"],"sample")
            self.assertEqual(set(get.call_args.kwargs["params"]),{"domains","token","txt"})
            self.assertFalse(get.call_args.kwargs["allow_redirects"])

    def test_acme_protocol(self):
        from acme import client, messages, challenges, errors
        host=self.opts["host"]
        challenge=challenges.DNS01(token=b"abcdefghij0123456789")
        body=SimpleNamespace(chall=challenge)
        auth=SimpleNamespace(body=SimpleNamespace(identifier=SimpleNamespace(value=host),
                    status=messages.STATUS_PENDING,challenges=[body]))
        order=SimpleNamespace(authorizations=[auth])
        with patch.object(client,"ClientV2") as cls, patch("core.certificates.challenge") as dns:
            cls.get_directory.return_value.meta.terms_of_service=cert.TERMS
            server=cls.return_value
            server.new_account.side_effect=errors.ConflictError("test")
            server.new_order.return_value=order
            server.poll_and_finalize.return_value.fullchain_pem="test-chain"
            dns.side_effect=lambda h,t,v,f,s,j:f()
            chain,key=cert.issue(self.manager.root,host,self.opts["token"],self.manager.state)
            self.assertEqual(chain,"test-chain")
            self.assertIsNotNone(server.query_registration.call_args.args[0].body)
            server.answer_challenge.assert_called_once()
            csr=x509.load_pem_x509_csr(server.new_order.call_args.args[0])
            self.assertEqual(csr.public_key().public_numbers(),key.public_key().public_numbers())
            self.assertTrue(csr.is_signature_valid)
            self.assertEqual(csr.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName),[host])
