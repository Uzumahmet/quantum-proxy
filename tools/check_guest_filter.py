"""Short local WFP test. Refuse an occupied Wi-Fi Direct hotspot."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from system.guest_filter import Gate,hotspot,neighbors
import ctypes


if __name__ == "__main__":
    if not ctypes.windll.shell32.IsUserAnAdmin():
        sys.exit(4)
    ip,index = hotspot()
    if neighbors(index):
        sys.exit(5)
    try:
        with Gate(index,ip) as gate:
            gate.update({"192.168.137.254"})
            gate.update(set())
            assert not gate.filters
    except OSError as exc:
        sys.exit(int(str(exc).split("0x")[-1],16))
