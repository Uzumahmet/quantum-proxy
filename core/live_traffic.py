"""Real adapter byte deltas, independent of the manual proxy lifecycle."""
from collections import deque
import re
import threading
import time
import psutil


class LiveTraffic:
    def __init__(self):
        self.lock = threading.Lock()
        self.previous = {}
        self.last = None
        self.history = deque(maxlen=60)
        self.per_line = {}
        self.result = {}

    def sample(self, selected):
        with self.lock:
            now = time.monotonic()
            if self.last is not None and now-self.last < .8:
                return self.result
            try:
                counters = psutil.net_io_counters(pernic=True, nowrap=False)
            except OSError:
                counters = {}
            current, lines = {}, {}
            elapsed = now-self.last if self.last is not None else 0
            for name, row in counters.items():
                kind = next((k for k,v in selected.items() if v == name), None)
                if not kind:
                    if re.fullmatch(r"(Wi-?Fi|WLAN|Ethernet)( \d+)?",name,re.I):
                        kind = "ethernet" if name.lower().startswith("eth") else "wifi"
                    else:
                        continue
                pair = row.bytes_recv, row.bytes_sent
                current[name] = pair
                previous = self.previous.get(name,pair)
                rx, tx = (max(0,v-old)*8/elapsed/1e6 if elapsed else 0 for v,old in zip(pair,previous))
                history = self.per_line.setdefault(name,deque(maxlen=60))
                history.append(rx+tx)
                lines[name] = dict(rx=rx,tx=tx,kind=kind,history=list(history))
            self.previous, self.last = current, now
            rx = sum(l["rx"] for l in lines.values())
            tx = sum(l["tx"] for l in lines.values())
            self.history.append(rx+tx)
            self.result = dict(rx=rx,tx=tx,lines=lines,history=list(self.history))
            return self.result
