"""Measure local bridge cost with synthetic devices in a temporary data directory."""
import json
from pathlib import Path
import sys
import tempfile
import time
import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from api import QuantumAPI
from core.engine import ProxyEngine


def run():
    with tempfile.TemporaryDirectory() as folder:
        api = QuantumAPI(ROOT/"main.py", engine=ProxyEngine(data_dir=Path(folder)))
        process = psutil.Process()
        for count in (0,100):
            for index in range(count):
                ip = f"192.0.2.{index+1}"
                api.engine.stats.ensure_device(ip, "Onaylı")
                api.engine.stats.record_bytes(ip,rx_delta=4096,tx_delta=512)
            api.snapshot()
            start,cpu = time.perf_counter(),time.process_time()
            for _ in range(30):
                payload = json.dumps(api.snapshot(),ensure_ascii=False).encode()
            print(count, "clients", len(payload), "bytes",
                  round((time.perf_counter()-start)*1000/30,2),"ms/call",
                  round((time.process_time()-cpu)*1000/30,2),"CPU ms/call",
                  round(process.memory_info().rss/1048576,1),"MiB RSS")


if __name__ == "__main__":
    run()
