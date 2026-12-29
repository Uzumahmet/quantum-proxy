import socket
import tempfile
import unittest
from pathlib import Path
from core.engine import ProxyEngine
from core.udp_relay import header, unpack
from tests.test_engine import _free_port


class TestUDP(unittest.TestCase):
    def test_parser(self):
        self.assertEqual(unpack(header("1.1.1.1",53)+b"x"), ("1.1.1.1",53,b"x"))
        self.assertEqual(unpack(b"\0\0\0\3\3abc\0\x35x"),("abc",53,b"x"))
        for bad in (b"",b"\0\0\0\1",b"\0\0\1\1"+bytes(8),b"\0\0\0\3\7abc\0\x35"):
            self.assertIsNone(unpack(bad))

    def test_association(self):
        import os
        with tempfile.TemporaryDirectory() as folder:
            eng = ProxyEngine(data_dir=Path(folder))
            ip = "127.0.0.1"
            port = _free_port(ip)
            ok,msg = eng.start(ip,_free_port(ip),port,allowed_subnet="127.0.0.0/8")
            self.assertTrue(ok,msg)
            try:
                with socket.create_connection((ip,port),timeout=4) as tcp, socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as udp:
                    tcp.sendall(b"\5\1\0")
                    self.assertEqual(tcp.recv(2),b"\5\0")
                    tcp.sendall(b"\5\3"+bytes([0,1])+bytes(6))
                    reply = tcp.recv(10)
                    self.assertEqual(reply[:4],b"\5\0\0\1")
                    relay = (socket.inet_ntoa(reply[4:8]),int.from_bytes(reply[8:10],"big"))
                    udp.settimeout(.3)
                    udp.sendto(header("127.0.0.1",53)+b"x",relay)
                    with self.assertRaises(socket.timeout):
                        udp.recv(2048)
                    if os.getenv("QP_ONLINE_TESTS") == "1":
                        udp.settimeout(6)
                        packet = bytes.fromhex("a50a01000001000000000000076578616d706c6503636f6d0000010001")
                        udp.sendto(header("1.1.1.1",53)+packet,relay)
                        host, remote_port, response = unpack(udp.recv(2048))
                        self.assertEqual((host,remote_port,response[:2]),("1.1.1.1",53,packet[:2]))
                        self.assertTrue(response[2] & 128)
            finally:
                eng.stop()
