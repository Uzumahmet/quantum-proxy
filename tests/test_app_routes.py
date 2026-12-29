import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch
from api import QuantumAPI
from core.engine import ProxyEngine
from core.routing import Router
from system.app_routes import AppRoutes, configuration, choices


class AppRoutingTests(unittest.TestCase):
    def test_process_groups(self):
        conf = configuration({"chrome":"wifi","steam":"ethernet","discord":"wifi"},
                             {"wifi":"Wi-Fi","ethernet":"Ethernet 2"})
        rules = conf["route"]["rules"][1:]
        mapped = {exe.lower():rule["outbound"] for rule in rules for exe in rule["process_name"]}
        self.assertEqual(mapped["chrome.exe"], "wifi")
        self.assertEqual(mapped["discord.exe"], "wifi")
        self.assertEqual(mapped["steamwebhelper.exe"], "ethernet")
        self.assertEqual(mapped["steam.exe"], "ethernet")
        self.assertEqual(conf["outbounds"][-1]["bind_interface"], "Ethernet 2")
        self.assertTrue(all(set(rule["network"]) == {"tcp","udp"} for rule in rules))
        self.assertEqual(conf["route"]["final"],"default")

    def test_unavailable_and_invalid(self):
        with self.assertRaises(ValueError):
            configuration({"chrome":"ethernet"},{"wifi":"Wi-Fi"})
        for item in ({"other":"ethernet"}, {"steam":"fake"}, None):
            with self.assertRaises(ValueError):
                choices(item)

    def test_renamed_adapter(self):
        r = Router({})
        rows = [{"type":6,"name":"Ethernet 2","ip":"192.0.2.4","id":"4"},
                {"type":71,"name":"Kablosuz","ip":"192.0.2.5","id":"5"}]
        with patch("core.routing.run_hidden",return_value=json.dumps(rows)):
            r.refresh()
        self.assertEqual(r.names, {"wifi":"Kablosuz","ethernet":"Ethernet 2"})

    def test_stop_closes_control(self):
        manager = AppRoutes()
        manager.control, helper = socket.socketpair()
        with helper:
            manager.stop()
            self.assertEqual(helper.recv(1),b"")
        self.assertFalse(manager.snapshot()["active"])

    def test_vpn_blocks_app_routing(self):
        with tempfile.TemporaryDirectory() as folder:
            api = QuantumAPI(entry_script=Path("main.py"),engine=ProxyEngine(data_dir=Path(folder)))
            api.vpn.adapter_ok = True
            with patch.object(api.engine.router,"refresh"),patch.object(api.app_routes,"start") as start:
                self.assertFalse(api.start_app_routes({"steam":"ethernet"})["ok"])
                start.assert_not_called()

    def test_native_session_persistence_and_pac(self):
        base = self.enterContext(tempfile.TemporaryDirectory())
        api = QuantumAPI(entry_script=Path("main.py"),engine=ProxyEngine(data_dir=Path(base)))
        other, control = socket.socketpair()
        self.addCleanup(other.close)
        self.addCleanup(control.close)
        def launch(selected, names):
            api.app_routes.profiles = selected
            api.app_routes.control = control
        with patch.object(api.app_routes, "start", side_effect=launch), patch.object(api.engine.router, "refresh"), patch.object(api,"sync_local_pc_adblock",return_value=(True,"ok")) as sync:
            self.assertTrue(api.start_app_routes({"chrome":"wifi"})["ok"])
            self.assertTrue(api.app_routes.snapshot()["active"])
            self.assertTrue(api.stop_app_routes()["ok"])
            self.assertEqual(sync.call_count,2)
            self.assertEqual(ProxyEngine(data_dir=Path(base)).app_profiles["chrome"],"wifi")

    def test_diagnostics_redaction_and_unavailable(self):
        from core.diagnostics import external_checks, vpn_history
        with patch("core.diagnostics.public_address",return_value=None), patch("socket.getaddrinfo",side_effect=OSError):
            self.assertEqual(external_checks(), {"dns":False,"v4":None,"v6":None})
        records = vpn_history([{"server_name":"private", "success":True}]*12)
        self.assertEqual(len(records),10)
        self.assertNotIn("private",str(records))

    def test_unsigned_installer_refused(self):
        from system.updates import verify_installer
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"dummy.exe"
            path.write_bytes(b"not-an-installer")
            with patch("sys.frozen",True,create=True), patch("system.updates.subprocess.run") as run:
                for code in [1,2,3,4,5,6]:
                    run.return_value.returncode = code
                    self.assertFalse(verify_installer(path)[0])
