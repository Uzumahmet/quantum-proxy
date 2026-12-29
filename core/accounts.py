"""Local portal directory. All data belongs to the current Windows user."""
import copy
import hashlib
import json
import re
import secrets
import threading
import time
from core.secrets_win import protect, reveal

VERSION = "4.0-1"


class Accounts:
    def __init__(self, directory):
        self.file = directory / "portal.dat"
        self.lock = threading.RLock()
        self.failures = {}
        self.dirty = False
        self.last_write = 0
        self.config = {}
        self.users = {}
        self.error = ""
        if self.file.exists():
            try:
                data = json.loads(reveal(self.file.read_text(encoding="ascii")))
                self.users, self.config = data["users"], data["config"]
            except Exception:
                self.error = "Portal verileri açılamadı. Dosyayı oluşturan Windows hesabını ve portal.dat yedeğini kontrol edin."

    def commit(self, users, config):
        if self.error:
            raise ValueError(self.error)
        encoded = protect(json.dumps(dict(users=users,config=config)))
        tmp = self.file.with_suffix(".new")
        tmp.write_text(encoded,encoding="ascii")
        tmp.replace(self.file)
        self.users, self.config = users, config
        self.dirty = False
        self.last_write = time.monotonic()

    def setup(self, settings):
        config = {k:str(settings.get(k,"")).strip() for k in ("host","owner","contact","cert","key")}
        config["host"] = config["host"].lower()
        if not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",config["host"]):
            raise ValueError("Sertifikaya ait alan adını girin.")
        if not all(config.values()) or not self.email(config["contact"]):
            raise ValueError("Ağ sorumlusu, iletişim e-postası ve sertifika dosyaları gerekli.")
        with self.lock:
            self.commit(self.users, config)

    @staticmethod
    def email(value):
        return len(value)<=254 and re.fullmatch(r"[^@\s<>]+@[^@\s<>.]+(?:\.[^@\s<>.]+)+",value)

    @staticmethod
    def digest(password,salt):
        return hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=2**17,r=8,p=1,maxmem=192*1024**2).hex()

    def attempt(self,device):
        now = time.monotonic()
        self.failures = {k:v for k,v in self.failures.items() if v[1]>now}
        count, until = self.failures.get(device,(0,now+60))
        if count>=5 or sum(v[0] for v in self.failures.values())>=25:
            raise ValueError("Bir dakika sonra tekrar deneyin.")
        self.failures[device] = (count+1,until)

    def submit(self, device, data):
        name = data.get("name","").strip()
        pwd = data.get("password","")
        mail = data.get("email","").strip().casefold()
        if not 12<=len(pwd)<=128 or len(pwd.encode())>512:
            raise ValueError("Şifre 12–128 karakter içermeli.")
        with self.lock:
            self.attempt(device)
            users = copy.deepcopy(self.users)
            login = name.casefold()
            user = next((u for u in users.values() if login in (u["email"],u["name"].casefold())),None)
            if data.get("mode")=="register":
                if not re.fullmatch(r"[\w.-]{3,32}",name) or not self.email(mail):
                    raise ValueError("Kullanıcı adını ve e-postayı kontrol edin.")
                if data.get("accept")!=VERSION or pwd!=data.get("repeat"):
                    raise ValueError("Şifre tekrarı ve sözleşme onayı gerekli.")
                if any(device in u["devices"] for u in users.values()):
                    raise ValueError("Bu cihaz bir hesaba bağlı. Yeni hesap için yöneticiden cihazı ayırmasını isteyin.")
                if user or any(u["email"]==mail for u in users.values()):
                    raise ValueError("Kullanıcı adı veya e-posta kullanımda. Farklı bilgilerle kaydolun ya da oturum açın.")
                salt = secrets.token_hex(16)
                users[secrets.token_hex(12)] = dict(name=name,email=mail,salt=salt,digest=self.digest(pwd,salt),
                    status="pending",devices={device:int(time.time())},limit=2,terms=VERSION,accepted=int(time.time()))
                result = "pending"
            else:
                digest = self.digest(pwd,user["salt"] if user else "00"*16)
                if not user or not secrets.compare_digest(digest,user["digest"]):
                    raise ValueError("Kullanıcı adı, e-posta veya şifre hatalı.")
                if user["status"]!="active":
                    raise ValueError("Hesabınız onay bekliyor veya askıya alındı.")
                if device not in user["devices"] and len(user["devices"])>=user["limit"]:
                    raise ValueError("Cihaz sınırına ulaştınız. Ağ sorumlusuyla iletişime geçin.")
                if any(device in u["devices"] and u is not user for u in users.values()):
                    raise ValueError("Cihaz başka bir hesaba kayıtlı.")
                user["devices"][device] = int(time.time())
                result = "login"
            self.commit(users,self.config)
            self.failures.pop(device,None)
            return result

    def own_devices(self, device, password, target=None):
        """Resolve the owner server-side. Require a fresh password for every change."""
        with self.lock:
            self.attempt(device)
            owner = next(((uid,u) for uid,u in self.users.items() if device in u["devices"]), None)
            if not owner or self.status(device) != "active":
                raise ValueError("Önce onaylı hesabınızla oturum açın.")
            uid, user = owner
            if not 12 <= len(password) <= 128 or not secrets.compare_digest(
                    self.digest(password,user["salt"]),user["digest"]):
                raise ValueError("Portal şifrenizi kontrol edin.")
            if target is not None:
                # Bind the selection to this account and the displayed login time.
                matches = [key for key, stamp in user["devices"].items()
                           if key != device and target == f"{key[:16]}-{stamp}"]
                if len(matches) != 1:
                    raise ValueError("Cihaz listesi değişti. Listeyi yeniden açın.")
                self.manage("revoke",uid,matches[0])
                user = self.users[uid]
            self.failures.pop(device,None)
            return user["limit"], [(key[:16],stamp,key == device) for key,stamp in user["devices"].items()]

    def manage(self, action, uid, value=None):
        with self.lock:
            users = copy.deepcopy(self.users)
            u = users.get(uid)
            if not u:
                raise ValueError("Hesap bulunamadı.")
            if action=="delete":
                del users[uid]
            elif action=="limit":
                limit = int(value)
                if not 1<=limit<=32 or limit<len(u["devices"]):
                    raise ValueError("Sınır 1–32 olmalı. Gerekirse önce cihazı kaldırın.")
                u["limit"]=limit
            elif action in ("active","suspended"):
                u["status"]=action
            elif action=="policy":
                policy = {k:int(value[k]) for k in ("daily","monthly","speed")}
                if any(v<0 or v>10000000 for v in policy.values()):
                    raise ValueError("Sınırlar 0–10000000 arasında olmalı.")
                if value["route"] not in ("default","wifi","ethernet","auto"):
                    raise ValueError("Geçersiz hat.")
                for field in ("start","end"):
                    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",value[field]):
                        raise ValueError("Saatleri kontrol edin.")
                policy.update({k:value[k] for k in ("start","end","route")})
                u["policy"]=policy
            elif action=="logout":
                u["devices"].clear()
            elif action=="revoke":
                u["devices"].pop(value,None)
            elif action=="reset":
                u["salt"]=secrets.token_hex(16)
                value = secrets.token_urlsafe(18)
                u["digest"]=self.digest(value,u["salt"])
                u["devices"].clear()
            else:
                raise ValueError("Geçersiz işlem.")
            self.commit(users,self.config)
            return value if action=="reset" else None

    def flush(self, force=False):
        if self.dirty and (force or time.monotonic()-self.last_write>=30):
            with self.lock:
                self.commit(self.users,self.config)

    @staticmethod
    def permitted(user):
        p = user.get("policy")
        if not p:
            return True
        start,end = p["start"],p["end"]
        now = time.strftime("%H:%M")
        return start<=now<end if start<end else now>=start or now<end

    def policy(self, device, count=0):
        if not device:
            return None
        with self.lock:
            for uid,u in self.users.items():
                if device not in u["devices"] or u["status"]!="active":
                    continue
                p = u.get("policy",{})
                now = time.strftime("%Y-%m-%d")
                for k,stamp in (("daily",now),("monthly",now[:7])):
                    if u.get(k+"_stamp")!=stamp:
                        u[k+"_stamp"],u[k+"_bytes"] = stamp,0
                    maximum = p.get(k,0)*1024**2
                    if maximum and u[k+"_bytes"]>=maximum:
                        raise ConnectionError("Hesap kotası doldu.")
                if count:
                    self.dirty = True
                    u["daily_bytes"]+=count
                    u["monthly_bytes"]+=count
                return uid,p

    def status(self, device):
        for u in self.users.values():
            if device in u["devices"]:
                if u["status"]=="active" and not self.permitted(u):
                    return "scheduled"
                return u["status"]

    def snapshot(self, addresses):
        result = []
        for uid,u in self.users.items():
            devices = [dict(id=k,ip=addresses.get(k),since=v) for k,v in u["devices"].items()]
            result.append(dict(id=uid,devices=devices,policy=u.get("policy",{}),
                               daily=u.get("daily_bytes",0) if u.get("daily_stamp")==time.strftime("%Y-%m-%d") else 0,
                               monthly=u.get("monthly_bytes",0) if u.get("monthly_stamp")==time.strftime("%Y-%m") else 0,**{k:u[k] for k in
                          ("name","email","status","limit","accepted","terms")}))
        return result
