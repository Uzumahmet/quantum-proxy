"""Desktop lifecycle of the optional Windows hotspot portal."""
import threading
import psutil

from core.guest_book import GuestBook
from core.guest_portal import Portal
from system.guest_filter import hotspot, neighbors
from system.guest_session import Session


class Guests:
    def __init__(self, engine, notify):
        self.engine = engine
        self.notify = notify
        self.book = GuestBook(engine.storage.base_dir)
        self.lock = threading.RLock()
        self.ready = False
        self.gate = self.portal = None
        self.applied = {}
        self.clients = {}
        self.error = self.book.accounts.error
        self.index = None
        self.engine.guest_guard = self.guard
        self.engine.limiter.account_policy = self.policy
        self.engine.router.account_policy = self.policy

    def policy(self, ip, count=0):
        mac = self.applied.get(ip)
        if mac and self.book.accounts.config:
            return self.book.accounts.policy(self.book.key(mac),count)

    def lookup(self, ip):
        mac = neighbors(self.index).get(ip) if self.index else None
        return mac, bool(mac and self.applied.get(ip) == mac and self.book.allowed(mac))

    def guard(self, ip):
        if not self.index or not ip.startswith("192.168.137."):
            return True
        try:
            self.policy(ip)
        except ConnectionError:
            return False
        return self.lookup(ip)[1]

    def wait_reason(self, ip, mac):
        if self.engine._vpn_blocked:
            return "VPN Kill Switch bağlantıyı bekliyor"
        if ip in self.engine.access.get_blocked_ips():
            return "Cihaz engellendi"
        if self.engine.controls.check_pause_state(ip,mac)["paused"]:
            return "Erişim duraklatıldı"
        return "Windows ağ izni bekleniyor"

    def sync(self, first=False):
        self.book.accounts.flush()
        clients = neighbors(self.index)
        blocked = set(self.engine.access.get_blocked_ips())
        wanted = {ip: mac for ip, mac in clients.items()
                  if self.book.allowed(mac) and ip not in blocked and not self.engine._vpn_blocked
                  and not self.engine.controls.check_pause_state(ip,mac)["paused"]}
        accepted = self.gate.exchange(wanted)
        previous = self.applied
        self.applied = {ip: wanted[ip] for ip in accepted}
        self.clients = clients
        for ip in (set(clients) if first else set(previous)):
            if ip not in self.applied:
                self.engine.close_writers_threadsafe(self.engine.stats.get_device_writers(ip))

    def watch(self, stop):
        while not stop.wait(.7):
            with self.lock:
                if stop.is_set():
                    return
                try:
                    if not any(a.address == self.portal.ip for rows in psutil.net_if_addrs().values() for a in rows):
                        raise ConnectionError()
                    self.sync()
                except Exception:
                    self.stop()
                    self.error = "Erişim Portalı durdu. Windows paylaşımı açık kalabilir. Etkin noktayı kontrol edin."
                    self.notify(self.error)
                    return

    def start(self):
        with self.lock:
            if self.gate:
                return
            if self.book.accounts.error:
                raise ValueError(self.book.accounts.error)
            self.error = ""
            ip, idx = hotspot()
            try:
                self.event = threading.Event()
                self.gate = Session(idx)
                self.index = idx
                self.sync(True)
                self.portal = Portal(ip, self.book, self.lookup,
                                     lambda: self.notify("Erişim Portalı’nda yeni bir onay isteği var."))
                self.portal.blocked = lambda name, ip: self.engine.check_target_block(name, ip)[0]
                self.portal.wait_reason = self.wait_reason
                self.portal.start()
                self.ready = True
                threading.Thread(target=self.watch, args=(self.event,), daemon=True).start()
            except Exception:
                self.stop()
                raise

    def stop(self):
        with self.lock:
            if self.gate:
                self.ready = False
                self.event.set()
                if self.engine.proxy_requires_portal and self.engine.running:
                    self.engine.stop()
                try:
                    if self.portal:
                        self.portal.close()
                    self.gate.close()
                except Exception:
                    self.error = "Windows misafir filtrelerinin kaldırıldığını doğrulayamadım."
                self.portal = self.gate = self.index = None
                self.applied = {}
                self.clients = {}
                self.book.reset()
                try:
                    self.book.accounts.flush(True)
                except OSError:
                    self.error = "Son kullanım verileri kaydedilemedi."

    def command(self, action, value):
        with self.lock:
            if action == "setup":
                value["host"] = value["host"].strip().lower()
                if self.gate:
                    raise ValueError("Ayarları değiştirmeden önce portalı durdurun.")
                from core.portal_tls import context
                context(value)
                self.book.accounts.setup(value)
            elif action.startswith("user-"):
                result = self.book.accounts.manage(action[5:],value["id"],value.get("value"))
                if self.gate:
                    self.sync()
                    if action=="user-policy":
                        for ip, mac in self.applied.items():
                            if self.book.key(mac) in self.book.accounts.users[value["id"]]["devices"]:
                                self.engine.close_writers_threadsafe(self.engine.stats.get_device_writers(ip))
                return result
            elif action == "start":
                self.start()
            elif action == "stop":
                self.stop()
            elif action == "invite" and self.ready and not self.book.accounts.config:
                return self.book.create(value)
            elif action == "forget" or (self.portal and action in ("save","once","reject")):
                self.book.decide(value, action)
                if self.gate:
                    self.sync()
            else:
                raise ValueError("Önce Erişim Portalı’nı başlatın.")

    def snapshot(self):
        result = self.book.snapshot(self.clients)
        portal, applied = self.portal, self.applied
        result["events"] = portal.events if self.ready and portal else []
        for user in result["accounts"]:
            for device in user["devices"]:
                ip = device["ip"]
                mac = self.clients.get(ip)
                if not mac or self.book.key(mac) != device["id"] or user["status"] != "active":
                    continue
                if not self.book.allowed(mac):
                    device["access"] = "Erişim saati dışında"
                elif applied.get(ip) == mac:
                    device["access"] = "Ağ izni verildi"
                    if portal and mac in portal.dns_status:
                        device["access"] += " · "+portal.dns_status[mac]
                else:
                    device["access"] = self.wait_reason(ip, mac)
        for row in result["rows"]:
            row["active"] = row["ip"] in applied and row["kind"] != "pending"
        return dict(result, active=self.ready, detected=len(self.clients),
                    progress=dict(portal.progress) if self.ready and portal else {},
                    entry=portal.entry if self.ready and portal else "",
                    url=getattr(portal,"url",""), error=self.error)
