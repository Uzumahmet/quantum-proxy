# -*- coding: utf-8 -*-
"""Quantum Proxy renk paleti (logo renklerinden), aurora gradyanları, tipografi ve ikonlar."""

from pathlib import Path
from tkinter import font as tkfont

APP_TITLE = "Quantum Proxy"
APP_USER_MODEL_ID = "QuantumProxy.App"
ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"

# Çalışıyor durumunda: cyan (#35BADB) -> mavi (#1C4A9F/#2F6BE0) -> mor (#6047B6) -> koyu lacivert (#0E1424 -> #0A1019)
GRADIENT_RUNNING = (
    (0.00, "#1C5D7A"),
    (0.14, "#1C4A9F"),
    (0.30, "#2C2E6E"),
    (0.48, "#161C38"),
    (0.72, "#0E1424"),
    (1.00, "#0A1019"),
)

# Durdu durumunda: aynı aurora yapısının solgun, doygunluğu düşük indigo-gri tonu
GRADIENT_STOPPED = (
    (0.00, "#21283C"),
    (0.16, "#1B2135"),
    (0.36, "#141A2C"),
    (0.66, "#0E1424"),
    (1.00, "#0A1019"),
)

COLORS = {
    "bg_dark": "#0A1019",
    "bg_navy": "#0E1424",
    "bg_surface": "#11172B",
    "bg_surface_alt": "#18213D",
    "bg_card_solid": "#141B33",
    "bg_row": "#131A31",
    "bg_row_alt": "#17203A",
    "bg_hover_row": "#1E2A4D",
    "bg_selected_row": "#1B3355",
    "border": "#28355C",
    "border_bright": "#3A4E85",
    # Marka aksanları (yeşil kullanılmaz)
    "accent": "#35BADB",
    "accent_blue": "#2F6BE0",
    "accent_purple": "#7B5BE0",
    "accent_deep": "#6047B6",
    # Yalnızca anlamsal renkler
    "success": "#35D6C5",
    "danger": "#F05A6E",
    "warning": "#F5B041",
    # Yüksek kontrastlı tipografi (>7:1)
    "text": "#EFF3FB",
    "text_sec": "#B4C0D9",
    "text_dim": "#8593B3",
    "toggle_off": "#323E60",
}

RGBA = {
    "panel_fill": (20, 27, 51, 158),            # ~#141B33, alfa 0.62
    "panel_border": (120, 150, 255, 36),        # rgba(120,150,255,0.14)
    "modal_fill": (15, 21, 40, 245),
    "modal_border": (120, 150, 255, 58),
    "scrim_fill": (6, 10, 18, 175),
    "hotspot_fill": (53, 186, 219, 26),
    "hotspot_border": (53, 186, 219, 105),
    "subcard_fill": (24, 33, 62, 155),
    "subcard_border": (120, 150, 255, 36),
    "nav_sel": (53, 186, 219, 34),
    "nav_sel_border": (53, 186, 219, 82),
    "nav_hover": (120, 150, 255, 24),
    "input_fill": (12, 17, 32, 232),
    "input_border": (120, 150, 255, 48),
    "input_focus": (53, 186, 219, 190),
    "input_error": (240, 90, 110, 210),
    "toast_bg": (17, 24, 46, 242),
}

# (norm_rgba, hover_rgba, press_rgba, border_rgba, text_hex, gradient_pair_or_None)
BUTTON_STYLES = {
    "default": (
        (120, 150, 255, 24), (120, 150, 255, 44), (120, 150, 255, 16),
        (120, 150, 255, 50), "#EFF3FB", None,
    ),
    # Birincil marka gradyanı (Başlat, Uygula, Kaydet): cyan #35BADB -> mor #7B5BE0 + parlama
    "primary": (
        (53, 186, 219, 225), (72, 202, 234, 248), (42, 150, 192, 210),
        (140, 225, 255, 165), "#FFFFFF", ((53, 186, 219, 225), (123, 91, 224, 230)),
    ),
    "start": (
        (53, 186, 219, 230), (75, 205, 238, 250), (42, 152, 195, 215),
        (150, 230, 255, 175), "#FFFFFF", ((53, 186, 219, 232), (123, 91, 224, 236)),
    ),
    "accent": (
        (53, 186, 219, 44), (53, 186, 219, 76), (53, 186, 219, 28),
        (53, 186, 219, 130), "#EFF3FB", None,
    ),
    "purple": (
        (123, 91, 224, 48), (123, 91, 224, 82), (123, 91, 224, 30),
        (123, 91, 224, 138), "#EFF3FB", None,
    ),
    "stop": (
        (240, 90, 110, 62), (240, 90, 110, 96), (240, 90, 110, 40),
        (240, 90, 110, 165), "#EFF3FB", None,
    ),
    "danger": (
        (240, 90, 110, 46), (240, 90, 110, 78), (240, 90, 110, 28),
        (240, 90, 110, 135), "#FFDCE1", None,
    ),
    "warn": (
        (245, 176, 65, 48), (245, 176, 65, 82), (245, 176, 65, 28),
        (245, 176, 65, 145), "#EFF3FB", None,
    ),
    "disabled": (
        (120, 150, 255, 12), (120, 150, 255, 12), (120, 150, 255, 12),
        (120, 150, 255, 22), "#6E7B99", None,
    ),
}

METRICS = {
    "panel_radius": 13,
    "btn_radius": 9,
    "input_radius": 8,
    "sidebar_width": 308,
    "row_height": 36,
    "min_width": 1000,
    "min_height": 680,
}

# Yalnızca Segoe Fluent Icons / Segoe MDL2 Assets (emoji yok)
ICONS = {
    "play": "\uE768",
    "stop": "\uE71A",
    "pause": "\uE769",
    "devices": "\uE839",
    "adblock": "\uE83D",
    "blocked": "\uE8F8",
    "domains": "\uE774",
    "history": "\uE81C",
    "settings": "\uE713",
    "security": "\uE72E",
    "copy": "\uE8C8",
    "check": "\uE73E",
    "cancel": "\uE711",
    "add": "\uE710",
    "delete": "\uE74D",
    "refresh": "\uE72C",
    "save": "\uE74E",
    "warning": "\uE7BA",
    "speed": "\uE945",
    "tray": "\uE73F",
    "firewall": "\uEA18",
    "hotspot": "\uE701",
    "open": "\uE8A7",
    "info": "\uE946",
    "rename": "\uE70F",
    "diag": "\uE9D9",
    "search": "\uE721",
    "import": "\uE8B5",
    "undo": "\uE7A7",
    "phone": "\uE8EA",
    "tablet": "\uE70A",
    "pc": "\uE7F4",
    "shield_off": "\uE730",
    "whitelist": "\uE735",
}

FONTS = {
    "family_ui": "Segoe UI",
    "family_display": "Segoe UI",
    "family_mono": "Consolas",
    "family_icon": "Segoe Fluent Icons",
    "small": ("Segoe UI", 10),
    "small_bold": ("Segoe UI", 10, "bold"),
    "body": ("Segoe UI", 11),
    "body_bold": ("Segoe UI", 11, "bold"),
    "subtitle": ("Segoe UI", 12, "bold"),
    "section": ("Segoe UI", 14, "bold"),
    "title": ("Segoe UI", 17, "bold"),
    "hero_status": ("Segoe UI", 24, "bold"),
    "big_num": ("Segoe UI", 22, "bold"),
    "mono": ("Consolas", 11),
    "mono_small": ("Consolas", 10),
    "icon_sm": ("Segoe Fluent Icons", 12),
    "icon_md": ("Segoe Fluent Icons", 14),
    "icon_lg": ("Segoe Fluent Icons", 18),
}

_FONT_OBJ_CACHE: dict[tuple, tkfont.Font] = {}


def init_theme_fonts(root) -> dict:
    """Windows 11'de kurulu Segoe UI Variable ve Segoe Fluent Icons fontlarını etkinleştirir."""
    _FONT_OBJ_CACHE.clear()
    available = set(tkfont.families(root))
    ui_fam = "Segoe UI Variable Text" if "Segoe UI Variable Text" in available else "Segoe UI"
    disp_fam = "Segoe UI Variable Display" if "Segoe UI Variable Display" in available else ui_fam
    icon_fam = "Segoe Fluent Icons" if "Segoe Fluent Icons" in available else "Segoe MDL2 Assets"
    mono_fam = "Consolas" if "Consolas" in available else "Courier New"

    FONTS.update({
        "family_ui": ui_fam,
        "family_display": disp_fam,
        "family_mono": mono_fam,
        "family_icon": icon_fam,
        "small": (ui_fam, 10),
        "small_bold": (ui_fam, 10, "bold"),
        "body": (ui_fam, 11),
        "body_bold": (ui_fam, 11, "bold"),
        "subtitle": (ui_fam, 12, "bold"),
        "section": (disp_fam, 14, "bold"),
        "title": (disp_fam, 17, "bold"),
        "hero_status": (disp_fam, 24, "bold"),
        "big_num": (disp_fam, 22, "bold"),
        "mono": (mono_fam, 11),
        "mono_small": (mono_fam, 10),
        "icon_sm": (icon_fam, 12),
        "icon_md": (icon_fam, 14),
        "icon_lg": (icon_fam, 18),
    })
    return FONTS


def measure_text(text: str, fnt: tuple) -> int:
    """Metnin gerçek piksel genişliğini tkinter.font.Font.measure() ile ölçer."""
    try:
        obj = _FONT_OBJ_CACHE.get(fnt)
        if obj is None:
            obj = tkfont.Font(font=fnt)
            _FONT_OBJ_CACHE[fnt] = obj
        return obj.measure(text)
    except Exception:
        return len(text) * 9
