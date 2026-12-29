import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from api import QuantumAPI
from core.engine import ProxyEngine
from system.app_routes import choices, send_profiles, read_profiles


class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.api = self.desktop()

    def desktop(self):
        return QuantumAPI(entry_script=Path("main.py"), engine=ProxyEngine(data_dir=self.base))

    def test_saved_exes(self):
        self.assertTrue(self.api.save_app_profiles({"My Editor.exe":"ethernet"})["ok"])
        self.assertEqual(self.desktop().app_routes.profiles, {"my editor.exe":"ethernet"})
        self.assertTrue(self.api.save_app_profiles({})["ok"])
        self.assertEqual(self.desktop().app_routes.profiles, {})

    def test_transfer(self):
        sender, receiver = socket.socketpair()
        with sender, receiver:
            send_profiles(sender, {"Müzik 2.exe":"wifi", "sample-tool.exe":"ethernet"})
            self.assertEqual(read_profiles(receiver), {"müzik 2.exe":"wifi", "sample-tool.exe":"ethernet"})
        for item in ("../editor.exe", "C:/editor.exe", "editor.bat", "quantumproxy.exe"):
            with self.assertRaises(ValueError):
                choices({item:"wifi"})

    def test_linked_proxy(self):
        api = self.api
        self.assertFalse(api.start_proxy()["ok"])
        g = api._guests
        g.gate = Mock()
        g.event = Mock()
        g.ready = True
        with patch.object(api.engine, "stop") as stop:
            api.engine.running = True
            self.assertFalse(api.set_proxy_requires_portal(False)["ok"])
            g.stop()
            stop.assert_called_once()
            api.engine.running = False
        self.assertTrue(api.set_proxy_requires_portal(False)["ok"])
        self.assertFalse(self.desktop().engine.proxy_requires_portal)

    def test_site_preferences(self):
        for mode in ("allow","deny","allow"):
            result = self.api.pc_rule(mode,"example.org")
            self.assertTrue(result["ok"])
            prefs = result["veri"]["pc_filter"]
            self.assertIn("example.org",prefs[mode])
            self.assertNotIn("example.org",prefs["deny" if mode=="allow" else "allow"])

    def test_qr(self):
        self.assertFalse(self.api.portal_qr())
        with patch.object(self.api._guests,"snapshot",return_value={"entry":"https://portal.example.org/"}):
            self.assertTrue(self.api.portal_qr().startswith("data:image/png;base64,"))

    def test_fast_snapshot(self):
        self.api.speedtest._state["running"] = True
        self.assertNotIn("history", self.api.speedtest_status()["veri"])
        self.api.speedtest._state["running"] = False
        self.assertIn("history", self.api.speedtest_status()["veri"])

    def test_single_stream(self):
        api = self.api
        api.set_speedtest_light(True)
        self.assertTrue(self.desktop().engine.speedtest_light)
        runner = api.speedtest
        with patch.object(runner, "_measure_ping", return_value=(20,1,"Test")), \
             patch.object(runner, "_measure_download", return_value=12) as download, \
             patch.object(runner, "_measure_upload", return_value=6) as upload:
            self.assertTrue(api.speedtest_start()["ok"])
            runner._thread.join(3)
            download.assert_called_once_with(streams=1)
            upload.assert_called_once_with(streams=1)
            self.assertTrue(runner.get_snapshot()["history"][0]["light"])
