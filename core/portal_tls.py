"""HTTPS-only accounts; the plaintext discovery endpoint never processes passwords."""
from datetime import datetime, timezone
from html import escape
from pathlib import Path
import ssl
from urllib.parse import parse_qs
from cryptography import x509
from core.accounts import VERSION

FOOT = """<footer><a href="/privacy">KVKK aydınlatma metni</a> ·
<a href="/terms">Kullanıcı sözleşmesi</a></footer></main>"""


def context(config):
    cert = x509.load_pem_x509_certificate(Path(config["cert"]).read_bytes())
    now = datetime.now(timezone.utc)
    if not cert.not_valid_before_utc <= now <= cert.not_valid_after_utc:
        raise ValueError("Sertifika geçerlilik tarihlerini kontrol edin.")
    try:
        names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
    except x509.ExtensionNotFound:
        names = []
    host = config["host"]
    if not any(n.lower() in (host, "*."+host.partition(".")[2]) for n in names):
        raise ValueError("Sertifika adı portal alan adıyla uyuşmuyor.")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    def password():
        from core.certificates import load
        path = Path(config["key"])
        if path.name=="portal.key" and path.parent.parent.name=="portal_certs":
            return load(path.parent/"unlock.dat").encode()
        return b""
    def check_name(sock, name, context):
        if name and name.lower().rstrip(".")!=host:
            return ssl.ALERT_DESCRIPTION_UNRECOGNIZED_NAME
    ctx.sni_callback = check_name
    ctx.load_cert_chain(config["cert"],config["key"],password=password)
    return ctx


def document(config,path):
    owner, contact = escape(config["owner"]),escape(config["contact"])
    if path=="/terms":
        return f"""<h1>Kullanıcı sözleşmesi</h1><p>Sürüm {VERSION} · {owner}</p>
<p>Hizmet kişisel ağ erişimi sağlar. Size ait bilgilerle kayıt olun. Hesabınızı paylaşmayın,
diğer kullanıcıların verilerine veya cihazlarına izinsiz erişmeyin.</p>
<p>Ağ sorumlusu başvuruları değerlendirir, cihaz sınırını belirler ve güvenlik ya da kötüye kullanım
nedeniyle erişimi durdurabilir. Hız ve kesintisiz erişim garanti edilmez.
Hesabın kapatılması ve destek için {contact} adresine ulaşın.</p>"""
    return f"""<h1>KVKK aydınlatma metni</h1><p>Sürüm {VERSION} · Veri sorumlusu {owner} · {contact}</p>
<p>Form üzerinden adınız, e-posta adresiniz, şifrenizin tek yönlü özeti ve
sözleşme onay zamanınız alınır. Ağ bağlantısından cihaz adresinin özeti, yerel IP ve giriş
zamanı elde edilir. Manuel proxy kullanılırsa günlük ve aylık veri miktarı kota denetimi için hesaplanır. Amaç hesabınızı yönetmek, cihaz sayısını sınırlamak ve erişim sağlamaktır.
Hesap işlemleri için öngörülen hukuki sebep 6698 sayılı Kanun madde 5/2-c kapsamında sözleşmenin
kurulması veya ifasıdır.</p>
<p>Ağ sorumlusu başvurunuzu ve cihazlarınızı görür. Hesap kayıtları bu bilgisayarda
hesap silinene kadar tutulur. Portal hesap bilgilerini dış bir hizmete göndermez.
İnternet erişimi sırasında alan adı sorguları DNS sağlayıcısına, bağlantılar internet veya VPN
sağlayıcısına ve hedef hizmetlere iletilebilir. Manuel proxy kullanıldığında ayrıca alan adı
ve kullanım istatistikleri tutulabilir.</p>
<p>Kanun’un 11. maddesi kapsamındaki işlenme durumunu öğrenme, bilgi alma, amacı ve aktarılan
kişileri öğrenme, düzeltme, silme veya yok etme, işlemlerin üçüncü kişilere bildirilmesini isteme,
otomatik değerlendirmeye itiraz ve zararın giderilmesi talepleriniz için {contact} üzerinden başvurabilirsiniz.</p>"""


def render(page,mac,connected,shell):
    p = page.server.portal
    if page.headers.get("Host","").lower()!=p.host or not mac:
        return page.reply(403)
    accounts = p.book.accounts
    path = page.path
    back = '<p><a href="/">Girişe dön</a></p>'
    if path in ("/terms","/privacy"):
        return page.reply(200,shell+document(accounts.config,path)+back+FOOT)
    status = accounts.status(p.book.key(mac))
    if connected:
        return page.reply(200,shell+"<h1>Erişim açık</h1><p>Bu pencereyi kapatabilirsiniz.</p>"+FOOT)
    if status in ("scheduled","suspended"):
        return page.reply(403,shell+"<p>Erişim saati dışında veya hesap askıda.</p>"+FOOT)
    if status in ("pending","active"):
        title = "Yönetici onayı bekleniyor" if status=="pending" else "Bağlantı kontrol ediliyor"
        return page.reply(200,shell+"<h1>"+title+"</h1><p>Bu sayfa kendiliğinden yenilenir.</p>"+FOOT,refresh=True)
    register = path=="/register"
    title = "Kayıt ol" if register else "Oturum aç"
    mode = "register" if register else "login"
    user = "Kullanıcı adı" if register else "Kullanıcı adı veya e-posta"
    email = '<label>E-posta<input type="email" name="email" required maxlength="254"></label>' if register else ""
    extra = f"""<label>Şifre tekrar<input name="repeat" type="password" required autocomplete="new-password"></label>
<label><input style="display:inline;width:auto" type="checkbox" name="accept" value="{VERSION}" required>
<a href="/terms" target="_blank">Kullanıcı sözleşmesini</a> kabul ediyorum.</label>""" if register else ""
    link = back if register else '<p><a href="/register">Yeni hesap oluştur</a></p>'
    return page.reply(200,shell+f"""<h1>{title}</h1><form action="/account" method="post">
<input type="hidden" name="nonce" value="{p.book.nonce(mac)}">
<input type="hidden" name="mode" value="{mode}">
<label>{user}<input name="name" autocomplete="username" required maxlength="254"></label>{email}
<label>Portal şifresi<input name="password" type="password" minlength="12" maxlength="128"
autocomplete="{'new-password' if register else 'current-password'}" required></label>
<small>Bu ağ için ayrı bir şifre kullanın. En az 12 karakter.</small><p>{extra}</p>
<button>{title}</button></form>{link}"""+FOOT)


def submit(page,mac,body,shell):
    p = page.server.portal
    if (not mac or page.path!="/account" or page.headers.get("Host","").lower()!=p.host
            or page.headers.get("Origin")!="https://"+p.host
            or page.headers.get_content_type()!="application/x-www-form-urlencoded"):
        return page.reply(403)
    try:
        form = parse_qs(body.decode(),max_num_fields=8,strict_parsing=True)
        data = {k:v[0] for k,v in form.items() if len(v)==1}
        if data.get("nonce")!=p.book.nonce(mac):
            return page.reply(403)
        state = p.book.accounts.submit(p.book.key(mac),data)
    except (UnicodeError,OSError):
        return page.reply(400,shell+"<p>İşlem tamamlanamadı.</p>"+FOOT)
    except ValueError as exc:
        msg = str(exc) if " " in str(exc) and not str(exc).startswith("bad query") else "Formu kontrol edin."
        return page.reply(400,shell+"<p>"+escape(msg)+'</p><a href="/">Giriş</a> · <a href="/register">Kayıt</a>'+FOOT)
    page.reply(303,location="/")
    if state=="pending":
        p.notify()
