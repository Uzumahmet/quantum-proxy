"""Guest identity and admission. Never persist codes or client IPs."""
from core.accounts import Accounts
import hashlib
import json
import re
import secrets
import threading
import time


class GuestBook:
    def __init__(self, directory):
        self.accounts = Accounts(directory)
        self.path = directory / "guests.json"
        self.lock = threading.RLock()
        self.reset()
        try:
            rows = json.loads(self.path.read_text(encoding="utf8"))
            if isinstance(rows, dict):
                self.saved = {key: name for key, name in rows.items()
                              if re.fullmatch("[a-f0-9]{64}", key) and
                              isinstance(name, str) and 0 < len(name) <= 32}
        except (OSError, ValueError):
            pass

    def reset(self):
        with self.lock:
            self.saved = getattr(self, "saved", {})
            self.pending = {}
            self.once = {}
            self.invite = None
            self.secret = secrets.token_bytes(32)
            self.failures = {}

    @staticmethod
    def key(mac):
        if not re.fullmatch("[a-f0-9]{12}", mac):
            raise ValueError("Cihaz bulunamadı.")
        return hashlib.sha256(mac.encode()).hexdigest()

    def nonce(self, mac):
        return hashlib.blake2s(self.key(mac).encode(), key=self.secret).hexdigest()

    def expire(self):
        now = time.monotonic()
        if self.invite and self.invite[2] <= now:
            self.invite = None
        self.pending = {k: v for k, v in self.pending.items() if v[1] > now}

    def create(self, name):
        name = name.strip()
        if not 1 <= len(name) <= 32 or not name.isprintable():
            raise ValueError("1–32 karakterlik bir misafir adı yazın.")
        with self.lock:
            self.invite = (name, f"{secrets.randbelow(100000000):08d}", time.monotonic()+600)
            self.failures.clear()
            return self.invite[1]

    def request(self, mac, name, code, nonce):
        key = self.key(mac)
        with self.lock:
            self.expire()
            now = time.monotonic()
            if nonce != self.nonce(mac) or not self.invite or key in self.pending or self.allowed(mac):
                return False
            count, until = self.failures.get(key, (0, 0))
            if now >= until:
                count, until = 0, now+60
            if count >= 5:
                return False
            if name.strip() != self.invite[0] or not secrets.compare_digest(code.encode(), self.invite[1].encode()):
                self.failures[key] = count+1, until
                return False
            self.pending[key] = (self.invite[0], now+300, secrets.token_hex(12))
            self.invite = None
            return True

    def decide(self, token, action):
        with self.lock:
            self.expire()
            saved = dict(self.saved)
            if action == "forget" and (token in saved or token in self.once):
                saved.pop(token, None)
                key = token
            else:
                key = next((k for k, v in self.pending.items() if v[2] == token), None)
                if not key or action not in ("save", "once", "reject"):
                    raise ValueError("İstek artık geçerli değil.")
                if action == "save":
                    saved[key] = self.pending[key][0]
                elif action == "once":
                    self.once[key] = self.pending[key][0]
            if self.saved != saved:
                tmp = self.path.with_suffix(".json.tmp")
                tmp.write_text(json.dumps(saved), encoding="utf8")
                tmp.replace(self.path)
                self.saved = saved
            self.pending.pop(key, None)
            if action == "forget":
                self.once.pop(key, None)

    def allowed(self, mac):
        with self.lock:
            key = self.key(mac)
            if self.accounts.config:
                return self.accounts.status(key) == "active"
            return key in self.saved or key in self.once

    def snapshot(self, clients):
        with self.lock:
            self.expire()
            ips = {self.key(mac): ip for ip, mac in clients.items()}
            rows = [dict(id=v[2], name=v[0], ip=ips.get(k), kind="pending")
                    for k, v in self.pending.items()]
            for kind, items in (("saved", self.saved), ("once", self.once)):
                rows.extend(dict(id=k, name=name, ip=ips.get(k), kind=kind)
                            for k, name in items.items())
            accounts = self.accounts.snapshot(ips)
            waiting = sum(u["status"]=="pending" for u in accounts)
            return dict(rows=rows, waiting=waiting+len(self.pending), accounts=accounts,
                        config=dict(self.accounts.config),
                        seconds=max(0, int(self.invite[2]-time.monotonic())) if self.invite else 0)
