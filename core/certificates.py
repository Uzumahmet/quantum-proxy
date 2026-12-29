"""Opt-in DuckDNS DNS-01 enrollment for the local portal. No IP updates."""
import json
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import dns.resolver
import requests
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as fmt
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from core.secrets_win import protect, reveal

DIRECTORY = "https://acme-v02.api.letsencrypt.org/directory"
TERMS = "https://letsencrypt.org/documents/LE-SA-v1.8-July-06-2026.pdf"
DEFAULT_HOST = "quantumproxy.duckdns.org"


class Problem(Exception):
    """Only fixed, safe status text is exposed through the bridge."""


def save(path, obj):
    path.parent.mkdir(exist_ok=True,parents=True)
    tmp = path.with_name(path.name+".tmp")
    tmp.write_text(protect(json.dumps(obj)),encoding="ascii")
    tmp.replace(path)


def load(path):
    return json.loads(reveal(path.read_text(encoding="ascii")))


def txt(host):
    try:
        answers = dns.resolver.resolve("_acme-challenge."+host+".","TXT",lifetime=6,search=False)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return set()
    except Exception:
        raise Problem("DNS sorgusu başarısız. İnternet bağlantısını kontrol edin.") from None
    return {b"".join(item.strings).decode("ascii","replace") for item in answers} - {""}


def update(host, token, value):
    params = dict(domains=host.split(".")[0], token=token, txt=value)
    if not value:
        params["clear"]="true"
    with requests.Session() as session:
        session.trust_env = False
        response = session.get("https://www.duckdns.org/update",params=params,
                               timeout=(6,12),allow_redirects=False)
        if response.status_code!=200 or response.text.strip()!="OK":
            raise Problem("DuckDNS işlemi reddetti. Alan adını ve token’ı kontrol edin.")


def challenge(host, token, value, operation, state, journal):
    if txt(host):
        raise Problem("Mevcut TXT kaydı var. Kayıt korunarak başvuru durduruldu.")
    save(journal,dict(host=host,token=token,value=value))
    try:
        update(host,token,value)
    except Problem:
        journal.unlink(missing_ok=True)
        raise
    try:
        state("DuckDNS doğrulama kaydı bekleniyor…")
        for _ in range(36):
            time.sleep(5)
            if txt(host)=={value}:
                break
        else:
            raise Problem("DNS kaydı zamanında görünmedi. Daha sonra tekrar deneyin.")
        state("Let’s Encrypt alan adını doğruluyor…")
        return operation()
    finally:
        cleanup(journal)


def cleanup(journal):
    row = load(journal)
    current = txt(row["host"])
    if current == {row["value"]}:
        update(row["host"],row["token"],"")
    elif current:
        raise Problem("TXT kaydı değişti. Başka bir kaydı silmemek için temizleme durduruldu.")
    elif time.time()-journal.stat().st_mtime < 300:
        raise Problem("Bekleyen TXT kaydı henüz görünmüyor. Beş dakika sonra temizlemeyi yeniden deneyin.")
    journal.unlink()


def issue(root, host, token, state):
    from acme import client, challenges, errors, messages
    import josepy
    keyfile = root/"account.dat"
    if not keyfile.exists():
        account = rsa.generate_private_key(public_exponent=65537,key_size=2048)
        save(keyfile,account.private_bytes(fmt.Encoding.PEM,fmt.PrivateFormat.PKCS8,fmt.NoEncryption()).decode())
    account = fmt.load_pem_private_key(load(keyfile).encode(),None)
    jwk = josepy.JWKRSA(key=account)
    net = client.ClientNetwork(key=jwk,timeout=20,user_agent="QuantumProxy/4.0.1")
    net.session.trust_env=False
    try:
        directory = client.ClientV2.get_directory(DIRECTORY,net)
        if directory.meta.terms_of_service!=TERMS:
            raise Problem("Let’s Encrypt sözleşmesi değişti. Yeni sürümle güncelleyin.")
        acme = client.ClientV2(directory,net)
        try:
            acme.new_account(messages.NewRegistration.from_data(terms_of_service_agreed=True))
        except errors.ConflictError as exc:
            acme.query_registration(messages.RegistrationResource(uri=exc.location, body=messages.Registration()))
        key = ec.generate_private_key(ec.SECP256R1())
        csr = (x509.CertificateSigningRequestBuilder().subject_name(x509.Name([]))
               .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]),critical=False)
               .sign(key,hashes.SHA256()))
        order = acme.new_order(csr.public_bytes(fmt.Encoding.PEM))
        auth, = order.authorizations
        if auth.body.identifier.value!=host:
            raise Problem("Doğrulanacak alan adı uyuşmuyor.")
        if auth.body.status==messages.STATUS_VALID:
            result = acme.poll_and_finalize(order)
        else:
            body = next(item for item in auth.body.challenges if isinstance(item.chall,challenges.DNS01))
            response, value = body.chall.response_and_validation(jwk)

            def finish():
                acme.answer_challenge(body,response)
                return acme.poll_and_finalize(order)

            result = challenge(host,token,value,finish,state,root/"pending.dat")
        return result.fullchain_pem, key
    finally:
        net.session.close()


def lifetime(path):
    cert = x509.load_pem_x509_certificate(Path(path).read_bytes())
    end = cert.not_valid_after_utc
    return end, end-(end-cert.not_valid_before_utc)/3


class Certificates:
    def __init__(self, guests, notify):
        self.guests = guests
        self.accounts = guests.book.accounts
        self.root = self.accounts.file.parent/"portal_certs"
        self.settings = self.root/"duckdns.dat"
        self.journal = self.root/"pending.dat"
        self.notify = notify
        self.lock = threading.RLock()
        self.busy = False
        self.action = ""
        self.failed = False
        self.next_check = 0
        self.message = ""
        self.options = {}
        try:
            if self.settings.exists():
                self.options = load(self.settings)
        except Exception:
            self.message = "Kayıtlı DuckDNS bilgileri bu Windows hesabında açılamadı."
        if self.journal.exists():
            self.message = "Önce yarım kalan DNS doğrulamasını temizleyin."

    def snapshot(self):
        config = self.accounts.config
        host = self.options.get("host",config.get("host",DEFAULT_HOST))
        active = config.get("host")==host and self.managed()
        end = ""
        valid = False
        if config:
            try:
                cert = x509.load_pem_x509_certificate(Path(config["cert"]).read_bytes())
                end = cert.not_valid_after_utc.astimezone().strftime("%d.%m.%Y %H:%M")
                valid = cert.not_valid_before_utc <= datetime.now(timezone.utc) < cert.not_valid_after_utc
            except (ValueError,OSError):
                end = "Okunamadı"
        return dict(host=host, busy=self.busy, message=self.message, expires=end,
                    valid=valid, failed=self.failed, action=self.action,
                    saved=bool(self.options), auto=bool(active and self.options.get("auto")),
                    terms=TERMS, pending=self.journal.exists())

    def managed(self):
        path = self.accounts.config.get("cert")
        return bool(path and Path(path).parent.parent==self.root)

    def tick(self):
        if self.busy or time.monotonic()<self.next_check:
            return
        self.next_check = time.monotonic()+21600
        if not self.options.get("auto") or not self.managed() or self.journal.exists():
            return
        try:
            config = self.accounts.config
            if config["host"]!=self.options["host"] or self.options["terms"]!=TERMS:
                return
            if datetime.now(timezone.utc)>=lifetime(config["cert"])[1]:
                self.start("renew",{})
        except (KeyError,ValueError,OSError,Problem):
            self.message = "Sertifika yenileme ayarlarını kontrol edin."

    def start(self,action,data):
        with self.lock:
            if self.busy:
                raise Problem("Bir sertifika işlemi sürüyor.")
            if action=="forget":
                if self.journal.exists():
                    raise Problem("Önce bekleyen TXT kaydını temizleyin.")
                self.settings.unlink(missing_ok=True)
                self.options = {}
                self.failed = False
                self.message = "Token silindi. Mevcut sertifika süresi bitene kadar kullanılabilir."
                return
            if action=="cleanup":
                if not self.journal.exists():
                    raise Problem("Bekleyen DNS işlemi yok.")
                opts = {}
            elif action=="issue":
                host = str(data.get("host","")).strip().lower()
                token = str(data.get("token","")).strip()
                if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.duckdns\.org",host):
                    raise Problem("Geçerli bir DuckDNS alt alan adı girin.")
                if not re.fullmatch("[a-zA-Z0-9-]{20,128}",token):
                    raise Problem("DuckDNS token’ını kontrol edin.")
                owner = str(data.get("owner","")).strip()
                contact = str(data.get("contact","")).strip()
                if not owner or not self.accounts.email(contact):
                    raise Problem("Ağ sorumlusu ve iletişim e-postası gerekli.")
                if data.get("terms")!=TERMS:
                    raise Problem("Başvuru için Let’s Encrypt sözleşmesini inceleyip onaylayın.")
                if self.managed() and self.accounts.config.get("host")==host:
                    try:
                        if datetime.now(timezone.utc) < lifetime(self.accounts.config["cert"])[1]:
                            raise Problem("Mevcut sertifika henüz yenileme döneminde değil.")
                    except (OSError,ValueError):
                        pass
                opts = dict(host=host,token=token,owner=owner,contact=contact,
                            auto=bool(data.get("auto")),terms=TERMS)
            elif action=="renew" and self.options and self.options.get("terms")==TERMS:
                opts = self.options.copy()
            else:
                raise Problem("Önce başvuru ayarlarını tamamlayın.")
            if action!="cleanup":
                if self.journal.exists() or self.accounts.error:
                    raise Problem("Portal verilerini ve bekleyen TXT kaydını kontrol edin.")
                if self.guests.ready and self.accounts.config.get("host")!=opts["host"]:
                    raise Problem("Alan adı değişikliği için önce portalı durdurun.")
            self.action = action
            self.failed = False
            self.message = "İşlem başlıyor…"
            self.busy = True
            threading.Thread(target=self.run,args=(action,opts),daemon=True).start()

    def state(self,message):
        self.message=message

    def run(self,action,opts):
        try:
            if action=="cleanup":
                cleanup(self.journal)
                self.message="Doğrulama kaydı temizlendi."
                return
            self.state("Let’s Encrypt bağlantısı kuruluyor…")
            chain,key = issue(self.root,opts["host"],opts["token"],self.state)
            self.state("Sertifika denetleniyor ve portala yükleniyor…")
            self.install(opts,chain,key)
            self.message = "Sertifika etkinleştirildi."
        except Problem as exc:
            self.failed = True
            self.message = str(exc)
        except Exception:
            self.failed = True
            # HTTP exceptions can contain the complete DuckDNS token URL.
            self.message = "Sertifika alınamadı. Ağ, DNS ve Let’s Encrypt başvuru sınırlarını kontrol edin."
        finally:
            self.next_check = time.monotonic()+21600
            self.busy = False
            self.notify(self.message)

    def install(self,opts,chain,key):
        from core.portal_tls import context
        folder = self.root/secrets.token_hex(10)
        folder.mkdir(parents=True)
        password = secrets.token_urlsafe(36)
        cert, private = folder/"chain.pem", folder/"portal.key"
        cert.write_text(chain,encoding="ascii")
        private.write_bytes(key.private_bytes(fmt.Encoding.PEM,fmt.PrivateFormat.PKCS8,
                                             fmt.BestAvailableEncryption(password.encode())))
        save(folder/"unlock.dat",password)
        config = dict(host=opts["host"],owner=opts["owner"],contact=opts["contact"],
                      cert=str(cert),key=str(private))
        ctx = context(config)
        with self.guests.lock:
            if self.guests.ready and self.accounts.config.get("host")!=opts["host"]:
                raise Problem("Portal ayarları değişti. Portalı durdurup tekrar deneyin.")
            self.accounts.setup(config)
            if self.guests.ready:
                self.guests.portal.context = ctx
            if opts["auto"]:
                save(self.settings,opts)
                self.options = opts
            else:
                self.settings.unlink(missing_ok=True)
                self.options = {}
