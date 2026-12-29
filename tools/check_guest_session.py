"""Run an opt-in, short Windows integration check on an empty hotspot."""
from pathlib import Path
import sys
import tempfile
import subprocess

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from system.guest_filter import hotspot, neighbors
from core.engine import ProxyEngine
from core.guests import Guests


def rules():
    return subprocess.check_output(["netsh.exe","advfirewall","firewall","show","rule","name=all"]).count(b"Quantum Guest ")


if __name__ == "__main__":
    ip, index = hotspot()
    if neighbors(index):
        sys.exit("Hotspot occupied")
    count = rules()
    with tempfile.TemporaryDirectory() as folder:
        service = Guests(ProxyEngine(Path(folder)), print)
        try:
            service.start()
            assert service.snapshot()["active"]
            assert rules() == count+2
            assert service.command("invite","Test").isdigit()
            assert not service.guard("192.168.137.55")
            assert service.guard("127.0.0.1")
            print("Session, web, UDP/TCP DNS, firewall, guest guard OK")
        finally:
            service.stop()
            assert not service.error, service.error
            assert rules() == count
            print("Cleanup OK")
