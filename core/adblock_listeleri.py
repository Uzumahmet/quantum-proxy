# -*- coding: utf-8 -*-
"""Gömülü Reklam Engelleyici kategori listeleri, temel alan adı koruması ve çok biçimli (Domains/Hosts/ABP) ayrıştırıcı."""

import re
from pathlib import Path

# Temel uygulama ve video servislerinin çalışması için gerekli ana alan adları.
# Hiçbir varsayılan, yerel veya uzaktan indirilen blok listesi bunları engelleyemez.
SAFE_ESSENTIAL_DOMAINS: frozenset[str] = frozenset({
    # Google & YouTube
    "google.com",
    "www.google.com",
    "googleapis.com",
    "gstatic.com",
    "accounts.google.com",
    "play.google.com",
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "googlevideo.com",
    "ytimg.com",
    "ggpht.com",
    "youtubei.googleapis.com",
    # Meta (Instagram, Facebook, WhatsApp)
    "graph.instagram.com",
    "instagram.com",
    "www.instagram.com",
    "i.instagram.com",
    "facebook.com",
    "www.facebook.com",
    "m.facebook.com",
    "web.facebook.com",
    "graph.facebook.com",
    "connect.facebook.net",
    "fbcdn.net",
    "fbsbx.com",
    "whatsapp.com",
    "whatsapp.net",
    # Oyun motorları ve platform çekirdekleri (yalnızca reklam alt alan adları engellenmeli)
    "unity3d.com",
    "unity.com",
    "apple.com",
    "icloud.com",
    "mzstatic.com",
    "microsoft.com",
    "live.com",
    "windowsupdate.com",
    "tiktok.com",
    "tiktokcdn.com",
    "cloudflare.com",
    "akamaihd.net",
    "cloudfront.net",
    "fastly.net",
    "amazonaws.com",
})

# Hem kendisi hem tüm alt alan adları korunan kritik servis ağaçları (örn. *.googlevideo.com)
SAFE_ESSENTIAL_SUBTREES: frozenset[str] = frozenset({
    "googlevideo.com",
    "graph.facebook.com",
    "graph.instagram.com",
    "whatsapp.net",
    "whatsapp.com",
    "ytimg.com",
    "fbcdn.net",
    "accounts.google.com",
    "play.google.com",
})

_DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_ABP_DOMAIN_RE = re.compile(r"^\|\|([a-z0-9._-]+)\^(?:\$([^/]+))?$", re.IGNORECASE)
_ABP_EXCEPT_RE = re.compile(r"^@@\|\|([a-z0-9._-]+)\^(?:\$([^/]+))?$", re.IGNORECASE)

ADBLOCK_CATEGORIES: dict[str, dict] = {
    "reklamlar": {
        "label": "Reklamlar",
        "desc": "Web siteleri ve mobil uygulamalardaki reklam ağlarını engeller (temel servisler korunur).",
        "warning": "",
        "default_enabled": True,
        "domains": [
            # Google (AdMob, AdSense, DoubleClick) — reklam uç noktaları
            "googleads.g.doubleclick.net",
            "doubleclick.net",
            "pagead2.googlesyndication.com",
            "tpc.googlesyndication.com",
            "ade.googlesyndication.com",
            "googlesyndication.com",
            "adservice.google.com",
            "googleadservices.com",
            # Unity Ads (Oyun içi video reklamlar — unity3d.com ana alanı korunur)
            "unityads.unity3d.com",
            "auction.unityads.unity3d.com",
            "config.unityads.unity3d.com",
            "adserver.unityads.unity3d.com",
            # AppLovin & ironSource (yalnızca reklam/SDK uç noktaları)
            "d.applovin.com",
            "rt.applovin.com",
            "ms.applovin.com",
            "applvn.com",
            "init.supersonicads.com",
            "outcome-ssp.supersonicads.com",
            "logs.ironsrc.mobi",
            # Yaygın mobil reklam ağları (Vungle, Mintegral, Chartboost, InMobi, Pangle, Meta Audience Network)
            "ads.api.vungle.com",
            "events.api.vungle.com",
            "net.rayjump.com",
            "live.chartboost.com",
            "ads.inmobi.com",
            "api-access.pangolin-sdk-toutiao.com",
            "an.facebook.com",
            # Diğer web ve mobil reklam ağları
            "adnxs.com",
            "ads.yahoo.com",
            "taboola.com",
            "outbrain.com",
            "criteo.com",
            "criteo.net",
            "rubiconproject.com",
            "pubmatic.com",
            "openx.net",
            "amazon-adsystem.com",
            "moatads.com",
            "startappservice.com",
            "adcolony.com",
            "media.net",
            "popads.net",
            "propellerads.com",
            "mgid.com",
            "admob.com",
            "adroll.com",
            "casalemedia.com",
            "smartadserver.com",
            "revcontent.com",
            "zemanta.com",
            "yieldmo.com",
            "fyber.com",
            "adsrvr.org",
            "bidswitch.net",
            "serving-sys.com",
            "2mdn.net",
            "an.yandex.ru",
            "yandexadexchange.net",
            "ads.stickyadstv.com",
            "adform.net",
            "adition.com",
            "adtech.de",
            "adtechus.com",
            "teads.tv",
            "spotxchange.com",
            "springserve.com",
            "connatix.com",
            "33across.com",
            "sharethrough.com",
            "triplelift.com",
            "gumgum.com",
            "lijit.com",
            "sovrn.com",
            "indexww.com",
            "undertone.com",
            "kargo.com",
            "sonobi.com",
            "rtbhouse.com",
            "adblade.com",
            "infolinks.com",
            "chitika.net",
            "bidgear.com",
            "adgebra.co.in",
            "adxpremium.services",
        ],
    },
    "popunder": {
        "label": "Açılır Pencere / Tıklama Yönlendirme",
        "desc": "Siteye tıklayınca yeni sekmede açılan pop-under, zorla yönlendirme ve bahis/reklam sayfalarını engeller.",
        "warning": "",
        "default_enabled": True,
        "domains": [
            # Pop-under ve zorla yeni sekme reklam ağları
            "popads.net",
            "popcash.net",
            "popunder.net",
            "popmyads.com",
            "popundertotal.com",
            "popunderjs.com",
            "popunders.net",
            "pophost.net",
            "popmonetizer.net",
            "poprtb.com",
            # PropellerAds / Monetag / OnClick ve dönen yönlendirme alan adları
            "propellerads.com",
            "propellerclick.com",
            "monetag.com",
            "onclickalgo.com",
            "onclicksuper.com",
            "onclickmax.com",
            "onclicktop.com",
            "onclickperformance.com",
            "superonclick.com",
            "onclkds.com",
            "oclasrv.com",
            "onclasrv.com",
            "alwingulla.com",
            "acscdn.com",
            "dolohen.com",
            "deloplen.com",
            "iclickcdn.com",
            "tzegilo.com",
            "glizauvo.net",
            "thaudray.com",
            "vemtoutcheeg.com",
            "stoampaliy.net",
            "uproimp.com",
            "aweptasm.com",
            "choupsee.com",
            "couphaup.com",
            "woapsoor.com",
            "ofgogoatan.com",
            "whoursie.com",
            "shebudriftaiter.net",
            # Adsterra ve tıklama yönlendirme kapıları
            "adsterra.com",
            "highperformanceformat.com",
            "profitablegatecpm.com",
            "effectivegatecpm.com",
            "highrevenuegate.com",
            "highrevenuenetwork.com",
            "revenuecpmgate.com",
            "topcreativeformat.com",
            "profitabledisplaynetwork.com",
            "wayfarerorthodox.com",
            "otieu.com",
            "madurird.com",
            # ExoClick / TrafficStars / TrafficJunky / JuicyAds / TwinRed
            "exoclick.com",
            "exosrv.com",
            "exdynsrv.com",
            "realsrv.com",
            "magsrv.com",
            "pemsrv.com",
            "tsyndicate.com",
            "adtng.com",
            "juicyads.com",
            "trafficjunky.net",
            "trafficjunky.com",
            "trafficfactory.biz",
            "trafficstars.com",
            "trafficforce.com",
            "twinred.com",
            "ero-advertising.com",
            "plugrush.com",
            "xlirdr.com",
            "xxxjmp.com",
            "rmhfrtnd.com",
            # HilltopAds, Clickadu, AdMaven, Galaksion, RollerAds, Evadav, ZeroPark, AdCash, Push/Redirect ağları
            "hilltopads.net",
            "hilltopads.com",
            "clickadu.com",
            "clickaine.com",
            "admaven.com",
            "ad-maven.com",
            "galaksion.com",
            "rollerads.com",
            "evadav.com",
            "richpush.co",
            "richads.com",
            "zeropark.com",
            "adcash.com",
            "ufpcdn.com",
            "adreactor.com",
            "adsco.re",
            "adspyglass.com",
            "betteradsystem.com",
            "clksite.com",
            "directrev.com",
            "wpadmngr.com",
            "pushame.com",
            "pushnami.com",
            "pushground.com",
            "push-house.com",
            "ultrapush.co",
            "kadam.net",
            "mondiad.com",
            "a-ads.com",
            "adskeeper.com",
            "adskeeper.co.uk",
            "bidvertiser.com",
            "revrtb.com",
            "adright.co",
            "redirectvoluum.com",
            "trackvoluum.com",
        ],
    },
    "takipciler": {
        "label": "Takipçiler / Analitik",
        "desc": "Davranış takibi, ölçüm pikselleri ve uygulama içi analiz servislerini engeller.",
        "warning": "Bazı uygulamaları bozabilir",
        "default_enabled": False,
        "domains": [
            "google-analytics.com",
            "ssl.google-analytics.com",
            "app-measurement.com",
            "crashlytics.com",
            "analytics.tiktok.com",
            "log-va.tiktokv.com",
            "mixpanel.com",
            "amplitude.com",
            "segment.io",
            "segment.com",
            "hotjar.com",
            "branch.io",
            "adjust.com",
            "appsflyer.com",
            "scorecardresearch.com",
            "quantserve.com",
            "flurry.com",
            "newrelic.com",
            "bugsnag.com",
            "fullstory.com",
            "kochava.com",
            "singular.net",
            "clevertap.com",
            "onesignal.com",
            "omtrdc.net",
            "demdex.net",
        ],
    },
    "telemetri": {
        "label": "Telemetri",
        "desc": "İşletim sistemi ve üretici cihaz kullanım / tanılama aktarımlarını engeller.",
        "warning": "Bazı uygulamaları bozabilir",
        "default_enabled": False,
        "domains": [
            "telemetry.microsoft.com",
            "vortex.data.microsoft.com",
            "settings-win.data.microsoft.com",
            "watson.telemetry.microsoft.com",
            "events.data.microsoft.com",
            "self.events.data.microsoft.com",
            "dc.services.visualstudio.com",
            "metrics.icloud.com",
            "xp.apple.com",
            "metrics.apple.com",
            "data.mistat.xiaomi.com",
            "tracking.miui.com",
            "sdkconfig.ad.xiaomi.com",
            "logservice.hicloud.com",
            "metrics.data.hicloud.com",
            "smetrics.samsung.com",
            "diagmon-serviceapi.samsungdm.com",
            "analytics.samsungknox.com",
            "data.flurry.com",
            "telemetry.mozilla.org",
            "incoming.telemetry.mozilla.org",
        ],
    },
    "kotu_amacli": {
        "label": "Kötü Amaçlı / Oltalama",
        "desc": "Bilinen kripto madenci, zararlı betik ve oltalama alan adlarını engeller.",
        "warning": "Bazı uygulamaları bozabilir",
        "default_enabled": False,
        "domains": [
            "coinhive.com",
            "coin-hive.com",
            "cryptoloot.pro",
            "crypto-loot.com",
            "authedmine.com",
            "minero.cc",
            "webminepool.com",
            "jsecoin.com",
            "coinerra.com",
            "papoto.com",
            "webmine.cz",
            "ppoi.org",
            "monerominer.rocks",
            "malware-check.disconnect.me",
            "phishing.testing.invalid",
            "eicar-test.invalid",
        ],
    },
}


def all_builtin_domains() -> dict[str, str]:
    """Gömülü tüm alan adlarını {alan_adi: kategori_anahtari} sözlüğü olarak döner."""
    mapping: dict[str, str] = {}
    for cat_key, meta in ADBLOCK_CATEGORIES.items():
        for dom in meta["domains"]:
            mapping[dom.lower()] = cat_key
    return mapping


def is_protected_essential(domain: str) -> bool:
    """Ana alan adları ve kritik video/oturum alt ağaçlarının yanlışlıkla engellenmesini önler."""
    d = (domain or "").strip().lower().rstrip(".")
    if not d:
        return False
    if d in SAFE_ESSENTIAL_DOMAINS:
        return True
    parts = d.split(".")
    for idx in range(0, len(parts) - 1):
        if ".".join(parts[idx:]) in SAFE_ESSENTIAL_SUBTREES:
            return True
    return False


def normalize_domain(raw: str) -> str:
    """Kullanıcı veya dosya girdisinden temiz alan adı çıkarır (geçersizse boş döner)."""
    s = (raw or "").strip().lower()
    if not s or s.startswith("#") or s.startswith("!"):
        return ""
    if s.startswith("*."):
        s = s[2:]
    if "://" in s:
        s = s.split("://", 1)[1]
    s = s.split("/", 1)[0].split(":", 1)[0].strip(".")
    if not s or "." not in s or " " in s or len(s) > 253:
        return ""
    if s in ("localhost", "localhost.localdomain", "broadcasthost", "0.0.0.0", "127.0.0.1", "ip6-localhost", "ip6-loopback"):
        return ""
    labels = s.split(".")
    if len(labels) < 2 or labels[-1].isdigit():
        return ""
    for lbl in labels:
        if not _DOMAIN_LABEL_RE.match(lbl):
            return ""
    return s


def _abp_options_allow_domain_block(opts: str | None) -> bool:
    """ABP seçenekleri tüm alan adını engellemeye uygun mu kontrol eder (yalnızca site-içi/kısıtlı kuralları atlar)."""
    if not opts:
        return True
    for tok in opts.lower().split(","):
        t = tok.strip()
        if not t:
            continue
        # domain=... veya denyallow=... gibi bağlama özel EasyList seçenekleri DNS/alan-adı engeline çevrilmemeli
        if t.startswith(("domain=", "denyallow=", "csp=", "redirect", "rewrite", "removeparam", "replace", "sitekey=")):
            return False
        if t in ("~third-party", "first-party", "1p", "elemhide", "generichide", "genericblock", "popup", "document"):
            return False
    return True


def parse_blocklist_text(text: str) -> tuple[set[str], set[str]]:
    """Domains, Wildcard (*.x), Hosts (0.0.0.0) ve Adblock Plus (||x^ / @@||x^) biçimlerini tek geçişte ayrıştırır."""
    blocked: set[str] = set()
    exceptions: set[str] = set()

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line[0] in ("#", "!", "["):
            continue
        # Kozmetik / öğe gizleme / regex kurallarını atla
        if "##" in line or "#@#" in line or "#?#" in line or "$$" in line or (line.startswith("/") and line.endswith("/")):
            continue

        # 1) Adblock istisna kuralı: @@||ornek.com^
        if line.startswith("@@"):
            m_ex = _ABP_EXCEPT_RE.match(line)
            if m_ex and _abp_options_allow_domain_block(m_ex.group(2)):
                dom = normalize_domain(m_ex.group(1))
                if dom:
                    exceptions.add(dom)
            continue

        # 2) Adblock alan adı engel kuralı: ||reklam.ornek.com^ (yol içeren ||site.com/ads/* kuralı atlanır!)
        if line.startswith("||"):
            m_blk = _ABP_DOMAIN_RE.match(line)
            if m_blk and _abp_options_allow_domain_block(m_blk.group(2)):
                dom = normalize_domain(m_blk.group(1))
                if dom and not is_protected_essential(dom):
                    blocked.add(dom)
            continue

        # Diğer ABP sözdizimi satırlarını atla (yol/desen tabanlı filtreler)
        if any(ch in line for ch in ("/", "^", "$", "|")):
            continue

        # 3) Hosts veya düz / wildcard alan adı satırı
        clean_line = line.split("#", 1)[0].strip()
        if not clean_line:
            continue
        parts = clean_line.split()
        candidate = parts[1] if len(parts) >= 2 and parts[0] in ("0.0.0.0", "127.0.0.1", "::", "::1") else parts[0]
        dom = normalize_domain(candidate)
        if dom and not is_protected_essential(dom):
            blocked.add(dom)

    if exceptions:
        blocked.difference_update(exceptions)
    return blocked, exceptions


def parse_local_domain_file(path: Path) -> list[str]:
    """Yerel .txt, hosts veya Adblock biçimindeki engel listesini okur ve benzersiz alan adlarını döner."""
    text = Path(path).read_text(encoding="utf-8", errors="ignore")
    blocked, _ = parse_blocklist_text(text)
    return sorted(blocked)
