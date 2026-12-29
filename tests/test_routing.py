import asyncio
import socket
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch
from types import SimpleNamespace
from core.routing import Router, validate


class Routing(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.r = Router({"mode":"auto"})
        self.r.lines = {"wifi":"192.0.2.1", "ethernet":"192.0.2.2"}
        self.r.updated = time.monotonic()
        cache = Mock()
        cache.resolve = AsyncMock(return_value=[(socket.AF_INET, "1.1.1.1")])
        self.engine = SimpleNamespace(dns_cache=cache, vpn_killswitch=False, _vpn_blocked=False)
        self.open_conn = self.enterContext(patch("asyncio.open_connection", new_callable=AsyncMock))
        self.open_conn.return_value = (Mock(), Mock())

    async def dial(self):
        return await self.r.connect(self.engine, "example.org", 443, "192.168.137.23", None)

    async def test_alternate_and_retry(self):
        await self.dial()
        await self.dial()
        self.assertEqual([c.kwargs["local_addr"][0] for c in self.open_conn.call_args_list], list(self.r.lines.values()))
        self.open_conn.side_effect = [OSError(), (Mock(), Mock())]
        await self.dial()
        self.assertEqual(self.open_conn.call_count, 4)

    async def test_fixed_line_never_falls_back(self):
        self.r.config["devices"]["192.168.137.23"] = "ethernet"
        self.open_conn.side_effect = OSError()
        with self.assertRaises(OSError):
            await self.dial()
        self.assertEqual(self.open_conn.call_count, 1)
        self.assertEqual(self.open_conn.call_args.kwargs["local_addr"][0],"192.0.2.2")

    async def test_vpn_suspends_physical_selection(self):
        _, writer = await self.dial()
        self.r.suspend(True)
        await asyncio.sleep(0)
        writer.close.assert_called_once()
        self.assertIsNone(await self.dial())
        self.assertEqual(self.open_conn.call_count, 1)

    async def test_latency_and_busy(self):
        self.r.latency = {"wifi": 300, "ethernet": 25}
        await self.dial()
        self.assertEqual(self.dial_result(), "192.0.2.2")
        self.r.load["ethernet"] = 1
        await self.dial()
        self.assertEqual(self.dial_result(), "192.0.2.1")

    def dial_result(self):
        return self.open_conn.call_args.kwargs["local_addr"][0]

    def test_priority(self):
        r = Router({"mode":"auto","domains":{"example.org":"wifi"},"apps":{"chrome.exe":"ethernet"}})
        self.assertEqual(r.choice("a.example.org","","chrome.exe")[0],"ethernet")
        self.assertEqual(r.choice("a.example.org","","")[0],"wifi")
        self.assertEqual(r.choice("otherexample.org","","")[0],"auto")
        with self.assertRaises(ValueError):
            validate({"devices":{"bad":"wifi"}})
