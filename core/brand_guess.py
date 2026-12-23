# -*- coding: utf-8 -*-
"""Pasif alan adı gözlemi ve rastgele olmayan MAC OUI tablosu ile cihaz marka tahmini (sıfır dış istek)."""

# (anahtar alt-parça, marka adı, cihaz türü ikonu: phone / tablet / pc)
_DOMAIN_BRAND_RULES: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (("miui.com", "xiaomi.com", "xiaomi.net", "mi.com"), "Xiaomi", "phone"),
    (("dbankcloud.", "hicloud.com", "huawei.com", "hwcdn.net"), "Huawei", "phone"),
    (("icloud.com", "apple.com", "mzstatic.com", "aaplimg.com", "cdn-apple.com"), "Apple", "tablet"),
    (("samsung.com", "samsungcloud.com", "samsungapps.com", "samsungdm.com", "samsungqbe.com"), "Samsung", "phone"),
    (("oppo.com", "heytap.com", "heytapdl.com", "heytapmobile.com", "coloros.com"), "Oppo", "phone"),
    (("vivo.com", "vivoglobal.com", "iqoo.com"), "vivo", "phone"),
    (("oneplus.com", "oneplus.net"), "OnePlus", "phone"),
    (("windowsupdate.com", "microsoft.com", "windows.com", "msftconnecttest.com"), "Windows", "pc"),
)

_ANDROID_FALLBACK_HINTS: tuple[str, ...] = (
    "googleapis.com",
    "gstatic.com",
    "android.clients.google.com",
    "connectivitycheck.gstatic.com",
)

# Yaygın 50 üretici OUI öneki (yalnızca yerel yönetilen / rastgele MAC biti KAPALI ise kullanılır)
_OUI_VENDORS: dict[str, tuple[str, str]] = {
    "0017F2": ("Apple", "tablet"), "001B63": ("Apple", "tablet"), "28CFE9": ("Apple", "tablet"),
    "3C15C2": ("Apple", "tablet"), "60F81D": ("Apple", "tablet"), "A483E7": ("Apple", "tablet"),
    "D023DB": ("Apple", "tablet"), "F01898": ("Apple", "tablet"), "F45C89": ("Apple", "tablet"),
    "001632": ("Samsung", "phone"), "002119": ("Samsung", "phone"), "1C5A3E": ("Samsung", "phone"),
    "3423BA": ("Samsung", "phone"), "5001BB": ("Samsung", "phone"), "8425DB": ("Samsung", "phone"),
    "A0821F": ("Samsung", "phone"), "C44202": ("Samsung", "phone"), "D890E8": ("Samsung", "phone"),
    "009EC8": ("Xiaomi", "phone"), "14F65A": ("Xiaomi", "phone"), "28E31F": ("Xiaomi", "phone"),
    "34CE00": ("Xiaomi", "phone"), "64B473": ("Xiaomi", "phone"), "7C1DD9": ("Xiaomi", "phone"),
    "98FAE3": ("Xiaomi", "phone"), "F0B429": ("Xiaomi", "phone"),
    "00E0FC": ("Huawei", "phone"), "04BD70": ("Huawei", "phone"), "240995": ("Huawei", "phone"),
    "4846FB": ("Huawei", "phone"), "70723C": ("Huawei", "phone"), "A49947": ("Huawei", "phone"),
    "1C77F6": ("Oppo", "phone"), "2C5BB8": ("Oppo", "phone"), "8C0EE3": ("Oppo", "phone"),
    "A43D78": ("Oppo", "phone"),
    "184E16": ("vivo", "phone"), "4C49E3": ("vivo", "phone"), "9C99A0": ("vivo", "phone"),
    "94652D": ("OnePlus", "phone"), "C0EEFB": ("OnePlus", "phone"),
    "001A11": ("Google", "phone"), "3C5AB4": ("Google", "phone"), "F4F5D8": ("Google", "phone"),
    "00155D": ("Windows", "pc"), "281878": ("Windows", "pc"), "7CED8D": ("Windows", "pc"),
    "001E65": ("Intel PC", "pc"), "3C970E": ("Lenovo", "pc"), "B05ADA": ("HP", "pc"),
}


def normalize_mac(mac: str) -> str:
    """MAC adresini AA-BB-CC-DD-EE-FF biçimine getirir."""
    raw = mac.strip().upper().replace(":", "-")
    parts = raw.split("-")
    if len(parts) == 6 and all(len(p) == 2 for p in parts):
        return "-".join(parts)
    return ""


def is_locally_administered_mac(mac: str) -> bool:
    """MAC adresinin yerel yönetilen (rastgele) biti (0x02) açıksa True döner."""
    norm = normalize_mac(mac)
    if not norm:
        return True
    try:
        first_byte = int(norm.split("-", 1)[0], 16)
        return bool(first_byte & 0x02)
    except ValueError:
        return True


def guess_brand_from_mac(mac: str) -> tuple[str, str]:
    """Rastgele olmayan MAC için gömülü OUI tablosundan (marka, cihaz_türü) döner."""
    norm = normalize_mac(mac)
    if not norm or is_locally_administered_mac(norm):
        return "", "unknown"
    prefix = norm.replace("-", "")[:6]
    return _OUI_VENDORS.get(prefix, ("", "unknown"))


def guess_brand_from_domains(domains: set[str] | list[str]) -> tuple[str, str]:
    """Yalnızca proxy'den geçen hedef alan adlarına bakarak pasif marka tahmini yapar."""
    if not domains:
        return "", "unknown"
    scores: dict[str, int] = {}
    types: dict[str, str] = {}
    has_android_hint = False

    for dom in domains:
        low = dom.strip().lower()
        if not low:
            continue
        for patterns, brand, dev_type in _DOMAIN_BRAND_RULES:
            if any(p in low for p in patterns):
                scores[brand] = scores.get(brand, 0) + 1
                types[brand] = dev_type
                break
        if any(h in low for h in _ANDROID_FALLBACK_HINTS):
            has_android_hint = True

    if scores:
        best = max(scores, key=lambda k: scores[k])
        return best, types[best]
    if has_android_hint:
        return "Android", "phone"
    return "", "unknown"


def guess_brand_from_host(host: str) -> tuple[str, str]:
    """Tek bir hedef adından yalnızca marka anahtar sözcüğünü çıkarır; adın kendisi hiçbir yerde saklanmaz."""
    low = (host or "").strip().lower()
    if not low:
        return "", "unknown"
    for patterns, brand, dev_type in _DOMAIN_BRAND_RULES:
        if any(p in low for p in patterns):
            return brand, dev_type
    if any(h in low for h in _ANDROID_FALLBACK_HINTS):
        return "Android", "phone"
    return "", "unknown"


def format_estimated_brand(brand: str) -> str:
    """Tahmini marka adını kullanıcı dostu alt etiket olarak biçimlendirir."""
    if not brand:
        return ""
    if brand in ("Windows", "Intel PC", "Lenovo", "HP"):
        return f"{brand} bilgisayar (tahmini)"
    return f"{brand} cihaz (tahmini)"
