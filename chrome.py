# -*- coding: utf-8 -*-
"""Windows 11 pencere çerçevesi: DWM koyu mod, başlık/kenarlık rengi (sayfanın üst rengiyle dikişsiz) ve WM_SETICON."""

import ctypes
import ctypes.wintypes as wintypes
import re

DEFAULT_TOP_HEX = "#7A3041"   # Durdu üst rengi (CSS --ust-renk ile aynı olmalı)
TEXT_HEX = "#E4E8F2"
LIGHT_TEXT_HEX = "#151C2C"
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _colorref(hex_color: str) -> int:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return r | (g << 8) | (b << 16)


def get_hwnd(window) -> int:
    try:
        native = getattr(window, "native", None)
        if native is not None and hasattr(native, "Handle"):
            return int(native.Handle.ToInt64())
    except Exception:
        pass
    try:
        return int(ctypes.windll.user32.FindWindowW(None, "Quantum Proxy"))
    except Exception:
        return 0


def _dwm_set(hwnd: int, attr: int, value: int) -> int:
    fn = ctypes.windll.dwmapi.DwmSetWindowAttribute
    fn.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    val = ctypes.c_int(value)
    return fn(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val))


def set_caption_color(window, hex_color: str, text_hex: str = "", dark_mode: bool | None = None) -> bool:
    """Başlık çubuğu (35), kenarlık (34), yazı (36) ve açık/koyu pencere modunu (20) ayarlar."""
    if not _HEX_RE.match(hex_color or ""):
        return False
    try:
        hwnd = get_hwnd(window)
        if not hwnd:
            return False
        if dark_mode is not None:
            mode_val = 1 if dark_mode else 0
            if _dwm_set(hwnd, 20, mode_val) != 0:
                _dwm_set(hwnd, 19, mode_val)
        c = _colorref(hex_color)
        txt = text_hex if _HEX_RE.match(text_hex or "") else (LIGHT_TEXT_HEX if dark_mode is False else TEXT_HEX)
        _dwm_set(hwnd, 35, c)
        _dwm_set(hwnd, 34, c)
        _dwm_set(hwnd, 36, _colorref(txt))
        return True
    except Exception:
        return False


def apply_win11_window_chrome(window, ico_path=None, top_hex: str = DEFAULT_TOP_HEX, dark_mode: bool = True):
    """Koyu/açık mod + yuvarlak köşe + üst renk başlık + pencere simgesi."""
    try:
        hwnd = get_hwnd(window)
        if not hwnd:
            return
        _dwm_set(hwnd, 33, 2)
        set_caption_color(window, top_hex, dark_mode=dark_mode)
    except Exception:
        return

    if ico_path and ctypes.windll.kernel32.GetFileAttributesW(str(ico_path)) != 0xFFFFFFFF:
        try:
            user32 = ctypes.windll.user32
            user32.LoadImageW.restype = wintypes.HANDLE
            user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user32.SendMessageW.restype = ctypes.c_ssize_t
            small = user32.LoadImageW(None, str(ico_path), 1, 16, 16, 0x0010)
            big = user32.LoadImageW(None, str(ico_path), 1, 32, 32, 0x0010)
            if small:
                user32.SendMessageW(hwnd, 0x0080, 0, small)
            if big:
                user32.SendMessageW(hwnd, 0x0080, 1, big)
        except Exception:
            pass
