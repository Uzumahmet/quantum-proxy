# -*- coding: utf-8 -*-
"""Quantum Proxy saf Python RGBA/gradyan PNG üreticisi, cam/gradyan düğmeler, doğrulamalı girişler ve navigasyon."""

import base64
import math
import struct
import tkinter as tk
import zlib
from collections import OrderedDict
from tkinter import ttk

from ui.animations import AnimationHandle, animate_float, animations_paused, lerp_color
from ui.theme import BUTTON_STYLES, COLORS, FONTS, ICONS, METRICS, RGBA, measure_text

_PNG_CACHE: OrderedDict[tuple, tk.PhotoImage] = OrderedDict()
_PNG_CACHE_MAX = 640


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def _build_photo_from_rows(w: int, h: int, rows: list[bytes]) -> tk.PhotoImage:
    raw = b"".join(b"\x00" + r for r in rows)
    ihdr = struct.pack("!IIBBBBB", w, h, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", zlib.compress(raw, 5)) + _png_chunk(b"IEND", b"")
    return tk.PhotoImage(data=base64.b64encode(png).decode("ascii"))


def _blend_over(fg: tuple[int, int, int, int], bg: tuple[int, int, int, int]) -> bytes:
    fa, ba = fg[3] / 255.0, bg[3] / 255.0
    out_a = fa + ba * (1.0 - fa)
    if out_a <= 1e-6:
        return b"\x00\x00\x00\x00"
    r = int((fg[0] * fa + bg[0] * ba * (1.0 - fa)) / out_a)
    g = int((fg[1] * fa + bg[1] * ba * (1.0 - fa)) / out_a)
    b = int((fg[2] * fa + bg[2] * ba * (1.0 - fa)) / out_a)
    return bytes((r, g, b, int(round(out_a * 255))))


def _corner_pixel(dist: float, r: float, fill: tuple, border: tuple, has_border: bool) -> bytes:
    cov_out = max(0.0, min(1.0, r - dist + 0.5))
    if cov_out <= 0.0:
        return b"\x00\x00\x00\x00"
    if not has_border:
        return bytes((fill[0], fill[1], fill[2], int(round(fill[3] * cov_out))))
    cov_in = max(0.0, min(1.0, (r - 1.0) - dist + 0.5))
    fa, ba = (border[3] * (cov_out - cov_in)) / 255.0, (fill[3] * cov_out) / 255.0
    oa = fa + ba * (1.0 - fa)
    if oa <= 1e-6:
        return b"\x00\x00\x00\x00"
    cr = int((border[0] * fa + fill[0] * ba * (1.0 - fa)) / oa)
    cg = int((border[1] * fa + fill[1] * ba * (1.0 - fa)) / oa)
    cb = int((border[2] * fa + fill[2] * ba * (1.0 - fa)) / oa)
    return bytes((cr, cg, cb, int(round(min(255.0, oa * 255.0)))))


def _cache_put(key: tuple, img: tk.PhotoImage) -> tk.PhotoImage:
    _PNG_CACHE[key] = img
    if len(_PNG_CACHE) > _PNG_CACHE_MAX:
        _PNG_CACHE.popitem(last=False)
    return img


def make_round_rect_png(
    w: int,
    h: int,
    radius: int,
    fill_rgba: tuple[int, int, int, int],
    border_rgba: tuple[int, int, int, int] = (0, 0, 0, 0),
    inset: int = 0,
) -> tk.PhotoImage:
    """Anti-aliased köşeli, önbellekli RGBA yuvarlak dikdörtgen (isteğe bağlı %96 basma içe çekmeli)."""
    w, h = max(4, int(w)), max(4, int(h))
    ins = max(0, min(int(inset), w // 6, h // 6))
    key = ("rrect", w, h, int(radius), fill_rgba, border_rgba, ins)
    if key in _PNG_CACHE:
        _PNG_CACHE.move_to_end(key)
        return _PNG_CACHE[key]

    iw, ih = w - 2 * ins, h - 2 * ins
    r = max(1, min(int(radius), iw // 2, ih // 2))
    has_b = border_rgba[3] > 0
    fill_px = bytes(fill_rgba)
    edge_px = _blend_over(border_rgba, fill_rgba) if has_b else fill_px
    mid_w = max(0, iw - 2 * r)
    pad_lr = b"\x00\x00\x00\x00" * ins

    top_rows: list[bytes] = []
    for y in range(r):
        dy = (r - 0.5) - y
        left_px = [_corner_pixel(math.hypot((r - 0.5) - x, dy), float(r), fill_rgba, border_rgba, has_b) for x in range(r)]
        mid_px = (edge_px if (y == 0 and has_b) else fill_px) * mid_w
        top_rows.append(pad_lr + b"".join(left_px) + mid_px + b"".join(reversed(left_px)) + pad_lr)

    body_inner = (edge_px + fill_px * max(0, iw - 2) + edge_px) if has_b else (fill_px * iw)
    body_row = pad_lr + body_inner + pad_lr
    empty_row = b"\x00\x00\x00\x00" * w
    rows = [empty_row] * ins + top_rows + [body_row] * max(0, ih - 2 * r) + list(reversed(top_rows)) + [empty_row] * ins
    return _cache_put(key, _build_photo_from_rows(w, h, rows))


def make_gradient_rect_png(
    w: int,
    h: int,
    radius: int,
    left_rgba: tuple[int, int, int, int],
    right_rgba: tuple[int, int, int, int],
    border_rgba: tuple[int, int, int, int] = (0, 0, 0, 0),
    boost: float = 0.0,
    inset: int = 0,
) -> tk.PhotoImage:
    """Birincil düğmeler ve açık anahtarlar için yatay cyan->mor gradyan + üst parlama PNG üretir."""
    w, h = max(4, int(w)), max(4, int(h))
    ins = max(0, min(int(inset), w // 6, h // 6))
    key = ("grect", w, h, int(radius), left_rgba, right_rgba, border_rgba, round(boost, 2), ins)
    if key in _PNG_CACHE:
        _PNG_CACHE.move_to_end(key)
        return _PNG_CACHE[key]

    iw, ih = w - 2 * ins, h - 2 * ins
    r = max(1, min(int(radius), iw // 2, ih // 2))
    has_b = border_rgba[3] > 0
    pad_lr = b"\x00\x00\x00\x00" * ins

    # Yatay renk tablosu (her x sütunu için bir kez hesaplanır)
    col_rgba: list[tuple[int, int, int, int]] = []
    denom = max(1, iw - 1)
    for x in range(iw):
        t = x / denom
        c = [
            max(0, min(255, int(round(left_rgba[k] + (right_rgba[k] - left_rgba[k]) * t + (boost * 34 if k < 3 else 0)))))
            for k in range(4)
        ]
        col_rgba.append((c[0], c[1], c[2], c[3]))

    # Gövde satırı (orta satırlar aynıdır, üst kenarda hafif cam parıltısı)
    def _build_body(y_local: int) -> bytes:
        shine = 18 if y_local == 1 else (9 if y_local == 2 else 0)
        row = bytearray(pad_lr)
        for x in range(iw):
            cr, cg, cb, ca = col_rgba[x]
            if shine:
                cr, cg, cb = min(255, cr + shine), min(255, cg + shine), min(255, cb + shine)
            px = (cr, cg, cb, ca)
            if has_b and (x == 0 or x == iw - 1 or y_local == 0 or y_local == ih - 1):
                row.extend(_blend_over(border_rgba, px))
            else:
                row.extend(px)
        row.extend(pad_lr)
        return bytes(row)

    top_rows: list[bytes] = []
    bot_rows: list[bytes] = []
    for y in range(r):
        dy = (r - 0.5) - y
        row_t = bytearray(pad_lr)
        row_b = bytearray(pad_lr)
        for x in range(iw):
            px = col_rgba[x]
            if x < r:
                d = math.hypot((r - 0.5) - x, dy)
                cpx = _corner_pixel(d, float(r), px, border_rgba, has_b)
                row_t.extend(cpx)
                row_b.extend(cpx)
            elif x >= iw - r:
                d = math.hypot((x - (iw - r)) + 0.5, dy)
                cpx = _corner_pixel(d, float(r), px, border_rgba, has_b)
                row_t.extend(cpx)
                row_b.extend(cpx)
            else:
                if has_b and y == 0:
                    epx = _blend_over(border_rgba, px)
                    row_t.extend(epx)
                    row_b.extend(epx)
                else:
                    sh = 18 if y == 1 else (8 if y == 2 else 0)
                    row_t.extend((min(255, px[0] + sh), min(255, px[1] + sh), min(255, px[2] + sh), px[3]))
                    row_b.extend(px)
        row_t.extend(pad_lr)
        row_b.extend(pad_lr)
        top_rows.append(bytes(row_t))
        bot_rows.append(bytes(row_b))

    plain_body = _build_body(r)
    mid_count = max(0, ih - 2 * r)
    empty_row = b"\x00\x00\x00\x00" * w
    rows = [empty_row] * ins + top_rows + [plain_body] * mid_count + list(reversed(bot_rows)) + [empty_row] * ins
    return _cache_put(key, _build_photo_from_rows(w, h, rows))


def make_glow_ring_png(
    size: int,
    inner_rgb: tuple[int, int, int],
    outer_rgb: tuple[int, int, int] | None = None,
    max_alpha: float = 0.78,
    scale: float = 1.0,
    dot_radius: float = 9.0,
) -> tk.PhotoImage:
    """Cyan->mor çift tonlu aurora radyal parlama halkası ve beyaz merkez noktası üretir."""
    outer = outer_rgb or inner_rgb
    key = ("glow2", size, inner_rgb, outer, round(max_alpha, 3), round(scale, 3), round(dot_radius, 1))
    if key in _PNG_CACHE:
        _PNG_CACHE.move_to_end(key)
        return _PNG_CACHE[key]

    half = size // 2
    max_r = (size * 0.47) * scale
    ring_r = dot_radius + 5.0
    quad_rows: list[bytes] = []

    for y in range(half):
        dy = (half - 0.5) - y
        left = bytearray()
        for x in range(half):
            d = math.hypot((half - 0.5) - x, dy)
            norm = min(1.0, d / max(1.0, max_r))
            cr = int(inner_rgb[0] + (outer[0] - inner_rgb[0]) * norm)
            cg = int(inner_rgb[1] + (outer[1] - inner_rgb[1]) * norm)
            cb = int(inner_rgb[2] + (outer[2] - inner_rgb[2]) * norm)
            if d <= dot_radius + 0.6:
                cov = max(0.0, min(1.0, dot_radius - d + 0.5))
                a_glow = max_alpha * max(0.0, 1.0 - norm) ** 1.6
                r_px = int(255 * cov + cr * (1.0 - cov))
                g_px = int(255 * cov + cg * (1.0 - cov))
                b_px = int(255 * cov + cb * (1.0 - cov))
                a_px = int(round(min(1.0, cov + a_glow * (1.0 - cov)) * 255))
                left.extend((r_px, g_px, b_px, a_px))
            elif d < max_r:
                halo = (1.0 - norm) ** 2.0 * max_alpha
                rim = math.exp(-((d - ring_r) ** 2) / 16.0) * (max_alpha * 0.72)
                left.extend((cr, cg, cb, int(round(min(1.0, halo + rim) * 255))))
            else:
                left.extend((0, 0, 0, 0))
        right = bytearray()
        for i in range(len(left) - 4, -1, -4):
            right.extend(left[i : i + 4])
        quad_rows.append(bytes(left + right))

    rows = quad_rows + list(reversed(quad_rows))
    return _cache_put(key, _build_photo_from_rows(half * 2, half * 2, rows))


class GlassPanel:
    """Canvas üzerinde yarı saydam koyu lacivert-mor cam paneli yönetir."""

    def __init__(self, canvas: tk.Canvas, tag: str, fill_rgba=RGBA["panel_fill"], border_rgba=RGBA["panel_border"], radius: int = METRICS["panel_radius"]):
        self.canvas = canvas
        self.tag = tag
        self.fill_rgba = fill_rgba
        self.border_rgba = border_rgba
        self.radius = radius
        self._img: tk.PhotoImage | None = None
        self._item_id: int | None = None

    def place(self, x: int, y: int, w: int, h: int, fill_rgba=None, border_rgba=None):
        if fill_rgba is not None:
            self.fill_rgba = fill_rgba
        if border_rgba is not None:
            self.border_rgba = border_rgba
        w, h = max(8, int(w)), max(8, int(h))
        self._img = make_round_rect_png(w, h, self.radius, self.fill_rgba, self.border_rgba)
        if self._item_id is None:
            self._item_id = self.canvas.create_image(x, y, image=self._img, anchor="nw", tags=(self.tag, "glass_panel"))
        else:
            self.canvas.coords(self._item_id, x, y)
            self.canvas.itemconfigure(self._item_id, image=self._img, state="normal")

    def hide(self):
        if self._item_id is not None:
            self.canvas.itemconfigure(self._item_id, state="hidden")


class GlassButton:
    """Gradyan veya cam düğme: hover geçişi, %96 basma ölçeği ve meşgul/tik geri bildirimi."""

    HOVER_STEPS = 5

    def __init__(
        self,
        canvas: tk.Canvas,
        text: str,
        command,
        tag_group: str,
        icon: str = "",
        variant: str = "default",
        height: int = 36,
        padx: int = 16,
        min_width: int = 0,
        font=None,
    ):
        self.canvas = canvas
        self.text = text
        self.command = command
        self.tag_group = tag_group
        self.icon = icon
        self.variant = variant
        self.height = height
        self.padx = padx
        self.min_width = min_width
        self.font = font or FONTS["body_bold"]
        self.uid = f"gbtn_{id(self)}"
        self.width = self._compute_width()
        self._enabled = True
        self._busy = False
        self._spin_angle = 0
        self._saved_label = (text, icon)
        self._frame_idx = 0
        self._target_idx = 0
        self._pressed = False
        self._anim = AnimationHandle(canvas)
        self._busy_anim = AnimationHandle(canvas)
        self._hover_frames: list[tk.PhotoImage] = []
        self._pressed_img: tk.PhotoImage | None = None
        self._disabled_img: tk.PhotoImage | None = None
        self._fg = COLORS["text"]
        self._img_id: int | None = None
        self._txt_id: int | None = None
        self._ico_id: int | None = None
        self._spin_id: int | None = None
        self._x = self._y = 0
        self._rebuild_frames()

    def _compute_width(self) -> int:
        tw = measure_text(self.text, self.font) if self.text else 0
        ico_w = (22 if self.text else 18) if self.icon else 0
        return max(self.min_width, tw + ico_w + self.padx * 2)

    def _rebuild_frames(self):
        norm, hov, prs, border, fg, grad = BUTTON_STYLES[self.variant]
        self._fg = fg
        self._hover_frames = []
        rad = METRICS["btn_radius"]
        if grad is not None:
            g_left, g_right = grad
            for i in range(self.HOVER_STEPS):
                t = i / max(1, self.HOVER_STEPS - 1)
                self._hover_frames.append(make_gradient_rect_png(self.width, self.height, rad, g_left, g_right, border, boost=t * 0.85))
            self._pressed_img = make_gradient_rect_png(self.width, self.height, rad, g_left, g_right, border, boost=0.35, inset=1)
        else:
            for i in range(self.HOVER_STEPS):
                t = i / max(1, self.HOVER_STEPS - 1)
                rgba = tuple(int(round(norm[c] + (hov[c] - norm[c]) * t)) for c in range(4))
                self._hover_frames.append(make_round_rect_png(self.width, self.height, rad, rgba, border))
            self._pressed_img = make_round_rect_png(self.width, self.height, rad, prs, border, inset=1)
        dn, _, _, db, _, _ = BUTTON_STYLES["disabled"]
        self._disabled_img = make_round_rect_png(self.width, self.height, rad, dn, db)

    def place(self, x: int, y: int, width: int | None = None):
        self._x, self._y = int(x), int(y)
        if width is not None and int(width) != self.width:
            self.width = max(30, int(width))
            self._rebuild_frames()
        tags = (self.tag_group, self.uid)
        img = self._hover_frames[self._frame_idx] if self._enabled else self._disabled_img
        if self._img_id is None:
            self._img_id = self.canvas.create_image(x, y, image=img, anchor="nw", tags=tags)
            self._txt_id = self.canvas.create_text(0, 0, text=self.text, font=self.font, fill=self._fg, anchor="w", tags=tags)
            self._ico_id = self.canvas.create_text(0, 0, text=self.icon, font=FONTS["icon_sm"], fill=self._fg, anchor="center", tags=tags)
            self._spin_id = self.canvas.create_arc(0, 0, 14, 14, start=0, extent=230, style="arc", outline=COLORS["text"], width=2, state="hidden", tags=tags)
            self._bind_events()
        else:
            self.canvas.coords(self._img_id, x, y)
            self.canvas.itemconfigure(self._img_id, image=img, state="normal")
        self._layout_label(x, y)

    def _layout_label(self, x: int, y: int):
        cy = y + self.height / 2.0
        fg = self._fg if self._enabled else BUTTON_STYLES["disabled"][4]
        tw = measure_text(self.text, self.font) if self.text else 0
        if self._busy and self._spin_id is not None:
            sx = x + (self.width - (16 + 8 + tw)) / 2.0
            self.canvas.coords(self._spin_id, sx, cy - 7, sx + 14, cy + 7)
            self.canvas.itemconfigure(self._spin_id, state="normal", outline=fg)
            self.canvas.itemconfigure(self._ico_id, state="hidden")
            self.canvas.coords(self._txt_id, sx + 22, cy)
            self.canvas.itemconfigure(self._txt_id, anchor="w", text=self.text, fill=fg, state="normal")
            return
        if self._spin_id is not None:
            self.canvas.itemconfigure(self._spin_id, state="hidden")
        if self.icon and self.text:
            sx = x + (self.width - (18 + 8 + tw)) / 2.0
            self.canvas.coords(self._ico_id, sx + 9, cy)
            self.canvas.coords(self._txt_id, sx + 26, cy)
            self.canvas.itemconfigure(self._txt_id, anchor="w", text=self.text, fill=fg, state="normal")
            self.canvas.itemconfigure(self._ico_id, text=self.icon, fill=fg, state="normal")
        elif self.icon:
            self.canvas.coords(self._ico_id, x + self.width / 2.0, cy)
            self.canvas.itemconfigure(self._ico_id, text=self.icon, fill=fg, state="normal")
            self.canvas.itemconfigure(self._txt_id, state="hidden")
        else:
            self.canvas.coords(self._txt_id, x + self.width / 2.0, cy)
            self.canvas.itemconfigure(self._txt_id, anchor="center", text=self.text, fill=fg, state="normal")
            self.canvas.itemconfigure(self._ico_id, state="hidden")

    def _bind_events(self):
        self.canvas.tag_bind(self.uid, "<Enter>", lambda _e: self._on_hover(True))
        self.canvas.tag_bind(self.uid, "<Leave>", lambda _e: self._on_hover(False))
        self.canvas.tag_bind(self.uid, "<ButtonPress-1>", self._on_press)
        self.canvas.tag_bind(self.uid, "<ButtonRelease-1>", self._on_release)

    def _on_hover(self, entering: bool):
        if not self._enabled or self._busy:
            self.canvas.configure(cursor="")
            return
        self.canvas.configure(cursor="hand2" if entering else "")
        self._target_idx = (self.HOVER_STEPS - 1) if entering else 0
        self._step_hover()

    def _step_hover(self):
        if self._pressed or not self._enabled or self._img_id is None:
            return
        if self._frame_idx == self._target_idx:
            return
        self._frame_idx += 1 if self._target_idx > self._frame_idx else -1
        self.canvas.itemconfigure(self._img_id, image=self._hover_frames[self._frame_idx])
        if self._frame_idx != self._target_idx:
            self._anim.schedule(24, self._step_hover)

    def _on_press(self, _evt):
        if not self._enabled or self._busy or self._img_id is None:
            return
        self._pressed = True
        self.canvas.itemconfigure(self._img_id, image=self._pressed_img)

    def _on_release(self, _evt):
        if not self._enabled or self._busy or self._img_id is None:
            return
        was_pressed = self._pressed
        self._pressed = False
        self.canvas.itemconfigure(self._img_id, image=self._hover_frames[self._frame_idx])
        if was_pressed and self.command:
            self.command()

    def set_busy(self, busy: bool, busy_text: str = "Uygulanıyor...", flash_done: bool = False):
        """Uzun işlemlerde dönen gösterge, bitince kısa tik geri bildirimi gösterir."""
        self._busy_anim.cancel()
        if busy:
            if not self._busy:
                self._saved_label = (self.text, self.icon)
            self._busy = True
            self.text = busy_text
            self._layout_label(self._x, self._y)
            self._spin_tick()
        else:
            self._busy = False
            orig_txt, orig_ico = self._saved_label
            if flash_done:
                self.text, self.icon = orig_txt, ICONS["check"]
                self._layout_label(self._x, self._y)
                self._busy_anim.schedule(900, lambda: self.set_style(text=orig_txt, icon=orig_ico))
            else:
                self.set_style(text=orig_txt, icon=orig_ico)

    def _spin_tick(self):
        if not self._busy or not self.canvas.winfo_exists() or self._spin_id is None:
            return
        self._spin_angle = (self._spin_angle - 18) % 360
        self.canvas.itemconfigure(self._spin_id, start=self._spin_angle)
        self._busy_anim.schedule(32, self._spin_tick)

    def set_enabled(self, enabled: bool):
        if self._enabled == enabled:
            return
        self._enabled = enabled
        self._frame_idx = 0
        self._target_idx = 0
        self._pressed = False
        if self._img_id is not None:
            img = self._hover_frames[0] if enabled else self._disabled_img
            self.canvas.itemconfigure(self._img_id, image=img)
            self._layout_label(self._x, self._y)

    def set_style(self, text: str | None = None, icon: str | None = None, variant: str | None = None):
        if text is not None:
            self.text = text
        if icon is not None:
            self.icon = icon
        if variant is not None:
            self.variant = variant
            self._rebuild_frames()
        if self._img_id is not None:
            img = self._hover_frames[self._frame_idx] if self._enabled else self._disabled_img
            self.canvas.itemconfigure(self._img_id, image=img)
            self._layout_label(self._x, self._y)

    def hide(self):
        self._busy_anim.cancel()
        for iid in (self._img_id, self._txt_id, self._ico_id, self._spin_id):
            if iid is not None:
                self.canvas.itemconfigure(iid, state="hidden")


class StandaloneToggle(tk.Canvas):
    """Kartlarda kullanılan kaydırma animasyonlu anahtar (açıkken cyan->mor gradyan, kapalıyken koyu gri)."""

    def __init__(self, parent, var: tk.BooleanVar, command, bg: str = COLORS["bg_card_solid"], width: int = 48, height: int = 26):
        super().__init__(parent, width=width, height=height, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.var = var
        self.command = command
        self._tw, self._th = width, height
        self._pos = 1.0 if var.get() else 0.0
        self._anim = AnimationHandle(self)
        self._on_img = make_gradient_rect_png(width - 2, height - 2, (height - 2) // 2, (53, 186, 219, 255), (123, 91, 224, 255))
        self._off_img = make_round_rect_png(width - 2, height - 2, (height - 2) // 2, (50, 62, 96, 255), (120, 150, 255, 55))
        self.bind("<Button-1>", self._toggle)
        self._draw(self._pos)

    def _toggle(self, _evt=None):
        self.var.set(not self.var.get())
        self.sync(animate=True)
        if self.command:
            self.command()

    def sync(self, animate: bool = True):
        target = 1.0 if self.var.get() else 0.0
        if animate:
            animate_float(self, self._pos, target, self._draw, duration_ms=150, handle=self._anim)
        else:
            self._draw(target)

    def _draw(self, pos: float):
        self._pos = pos
        self.delete("all")
        r = (self._th - 2) // 2
        if pos >= 0.55:
            self.create_image(1, 1, image=self._on_img, anchor="nw")
        elif pos <= 0.15:
            self.create_image(1, 1, image=self._off_img, anchor="nw")
        else:
            mid = lerp_color(COLORS["toggle_off"], COLORS["accent"], pos)
            self.create_oval(1, 1, self._th - 1, self._th - 1, fill=mid, outline="")
            self.create_oval(self._tw - self._th + 1, 1, self._tw - 1, self._th - 1, fill=mid, outline="")
            self.create_rectangle(r + 1, 1, self._tw - r - 1, self._th - 1, fill=mid, outline="")
        knob_r = (self._th - 10) / 2.0
        cx = (r + 1) + pos * (self._tw - 2 * r - 2)
        cy = self._th / 2.0
        self.create_oval(cx - knob_r, cy - knob_r, cx + knob_r, cy + knob_r, fill="#FFFFFF", outline="")


class StandaloneGlassButton(tk.Canvas):
    """Kart içi gradyan/cam düğme: %96 basma animasyonu, dönen meşgul göstergesi ve tik geri bildirimi."""

    def __init__(
        self,
        parent,
        text: str,
        command,
        icon: str = "",
        variant: str = "default",
        height: int = 34,
        padx: int = 14,
        min_width: int = 0,
        bg: str = COLORS["bg_card_solid"],
        font=None,
    ):
        self._text = text
        self._icon = icon
        self._command = command
        self._variant = variant
        self._height = height
        self._font = font or FONTS["small_bold"]
        self._enabled = True
        self._busy = False
        self._spin_angle = 0
        self._saved_label = (text, icon)
        tw = measure_text(text, self._font) if text else 0
        w = max(min_width, 34, tw + (22 if icon else 0) + padx * 2)
        super().__init__(parent, width=w, height=height, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self._btn_w = w
        self._busy_anim = AnimationHandle(self)
        self._build_imgs()
        self._img_id = self.create_image(0, 0, image=self._img_norm, anchor="nw")
        self._spin_id = self.create_arc(0, 0, 14, 14, start=0, extent=230, style="arc", outline=self._fg, width=2, state="hidden")
        self._draw_label()
        self.bind("<Enter>", lambda _e: (self._enabled and not self._busy) and self.itemconfigure(self._img_id, image=self._img_hov))
        self.bind("<Leave>", lambda _e: (self._enabled and not self._busy) and self.itemconfigure(self._img_id, image=self._img_norm))
        self.bind("<ButtonPress-1>", lambda _e: (self._enabled and not self._busy) and self.itemconfigure(self._img_id, image=self._img_prs))
        self.bind("<ButtonRelease-1>", self._on_release)

    def _build_imgs(self):
        norm, hov, prs, border, fg, grad = BUTTON_STYLES[self._variant]
        self._fg = fg
        rad = METRICS["btn_radius"]
        if grad is not None:
            gl, gr = grad
            self._img_norm = make_gradient_rect_png(self._btn_w, self._height, rad, gl, gr, border, boost=0.0)
            self._img_hov = make_gradient_rect_png(self._btn_w, self._height, rad, gl, gr, border, boost=0.8)
            self._img_prs = make_gradient_rect_png(self._btn_w, self._height, rad, gl, gr, border, boost=0.35, inset=1)
        else:
            self._img_norm = make_round_rect_png(self._btn_w, self._height, rad, norm, border)
            self._img_hov = make_round_rect_png(self._btn_w, self._height, rad, hov, border)
            self._img_prs = make_round_rect_png(self._btn_w, self._height, rad, prs, border, inset=1)
        dn, _, _, db, _, _ = BUTTON_STYLES["disabled"]
        self._img_dis = make_round_rect_png(self._btn_w, self._height, rad, dn, db)

    def _draw_label(self):
        self.delete("lbl")
        fg = self._fg if self._enabled else BUTTON_STYLES["disabled"][4]
        cy = self._height / 2.0
        tw = measure_text(self._text, self._font) if self._text else 0
        if self._busy:
            sx = (self._btn_w - (14 + 8 + tw)) / 2.0
            self.coords(self._spin_id, sx, cy - 7, sx + 14, cy + 7)
            self.itemconfigure(self._spin_id, state="normal", outline=fg)
            self.create_text(sx + 22, cy, text=self._text, font=self._font, fill=fg, anchor="w", tags="lbl")
            return
        self.itemconfigure(self._spin_id, state="hidden")
        if self._icon and self._text:
            sx = (self._btn_w - (16 + 7 + tw)) / 2.0
            self.create_text(sx + 8, cy, text=self._icon, font=FONTS["icon_sm"], fill=fg, anchor="center", tags="lbl")
            self.create_text(sx + 23, cy, text=self._text, font=self._font, fill=fg, anchor="w", tags="lbl")
        else:
            self.create_text(self._btn_w / 2.0, cy, text=self._text or self._icon, font=self._font if self._text else FONTS["icon_sm"], fill=fg, anchor="center", tags="lbl")

    def _on_release(self, _evt):
        if not self._enabled or self._busy:
            return
        self.itemconfigure(self._img_id, image=self._img_hov)
        if self._command:
            self._command()

    def set_busy(self, busy: bool, busy_text: str = "Uygulanıyor...", flash_done: bool = False):
        self._busy_anim.cancel()
        if busy:
            if not self._busy:
                self._saved_label = (self._text, self._icon)
            self._busy = True
            self._text = busy_text
            self._draw_label()
            self._spin_tick()
        else:
            self._busy = False
            orig_t, orig_i = self._saved_label
            if flash_done:
                self._text, self._icon = orig_t, ICONS["check"]
                self._draw_label()
                self._busy_anim.schedule(850, lambda: self.set_label(orig_t, orig_i))
            else:
                self.set_label(orig_t, orig_i)

    def _spin_tick(self):
        if not self._busy or not self.winfo_exists():
            return
        self._spin_angle = (self._spin_angle - 18) % 360
        self.itemconfigure(self._spin_id, start=self._spin_angle)
        self._busy_anim.schedule(32, self._spin_tick)

    def set_label(self, text: str, icon: str | None = None, variant: str | None = None):
        self._text = text
        if icon is not None:
            self._icon = icon
        if variant is not None and variant != self._variant:
            self._variant = variant
            self._build_imgs()
            self.itemconfigure(self._img_id, image=self._img_norm if self._enabled else self._img_dis)
        self._draw_label()

    def set_enabled(self, enabled: bool):
        self._enabled = enabled
        self.configure(cursor="hand2" if enabled else "arrow")
        self.itemconfigure(self._img_id, image=self._img_norm if enabled else self._img_dis)
        self._draw_label()


class ValidatedInput(tk.Frame):
    """Yuvarlak köşeli, odakta cyan, hata durumunda kırmızı çerçeveli ve alt mesajlı giriş kutusu."""

    def __init__(
        self,
        parent,
        var: tk.StringVar,
        width: int = 200,
        height: int = 36,
        placeholder: str = "",
        show: str = "",
        mono: bool = False,
        bg: str = COLORS["bg_card_solid"],
        on_enter=None,
    ):
        super().__init__(parent, bg=bg)
        self.var = var
        self._inp_w = width
        self._inp_h = height
        self._bg = bg
        self._focused = False
        self._has_error = False
        self._placeholder = placeholder
        self._real_show = show
        self._showing_ph = False

        self._box = tk.Canvas(self, width=width, height=height, bg=bg, highlightthickness=0, bd=0)
        self._box.pack(anchor="w")
        self._rebuild_imgs()
        self._bg_id = self._box.create_image(0, 0, image=self._img_norm, anchor="nw")

        fnt = FONTS["mono"] if mono else FONTS["body"]
        self.entry = tk.Entry(
            self._box, textvariable=var, show=show, bg="#0C1120", fg=COLORS["text"],
            insertbackground=COLORS["accent"], disabledbackground="#101526", disabledforeground=COLORS["text_dim"],
            relief="flat", bd=0, highlightthickness=0, font=fnt,
        )
        self._win_id = self._box.create_window(10, height // 2, window=self.entry, anchor="w", width=max(30, width - 20), height=max(18, height - 10))
        self.err_lbl = tk.Label(self, text="", font=FONTS["small"], bg=bg, fg=COLORS["danger"], anchor="w", justify="left")

        self.entry.bind("<FocusIn>", self._on_focus_in)
        self.entry.bind("<FocusOut>", self._on_focus_out)
        self.entry.bind("<KeyRelease>", lambda _e: self._has_error and self.clear_error())
        if on_enter:
            self.entry.bind("<Return>", lambda _e: on_enter())
        if placeholder and not var.get():
            self._show_placeholder()

    def _rebuild_imgs(self):
        r = METRICS["input_radius"]
        self._img_norm = make_round_rect_png(self._inp_w, self._inp_h, r, RGBA["input_fill"], RGBA["input_border"])
        self._img_focus = make_round_rect_png(self._inp_w, self._inp_h, r, RGBA["input_fill"], RGBA["input_focus"])
        self._img_err = make_round_rect_png(self._inp_w, self._inp_h, r, RGBA["input_fill"], RGBA["input_error"])

    def _show_placeholder(self):
        self._showing_ph = True
        self.entry.configure(show="", fg=COLORS["text_dim"])
        self.var.set(self._placeholder)

    def _on_focus_in(self, _evt=None):
        self._focused = True
        if self._showing_ph:
            self._showing_ph = False
            self.var.set("")
            self.entry.configure(show=self._real_show, fg=COLORS["text"])
        self._refresh_border()

    def _on_focus_out(self, _evt=None):
        self._focused = False
        if self._placeholder and not self.var.get():
            self._show_placeholder()
        self._refresh_border()

    def _refresh_border(self):
        img = self._img_err if self._has_error else (self._img_focus if self._focused else self._img_norm)
        self._box.itemconfigure(self._bg_id, image=img)

    def get_clean(self) -> str:
        return "" if self._showing_ph else self.var.get().strip()

    def set_value(self, text: str):
        self._showing_ph = False
        self.entry.configure(show=self._real_show, fg=COLORS["text"])
        self.var.set(text)
        if not text and self._placeholder and not self._focused:
            self._show_placeholder()

    def set_error(self, message: str):
        self._has_error = True
        self._refresh_border()
        self.err_lbl.configure(text=message)
        if not self.err_lbl.winfo_ismapped():
            self.err_lbl.pack(anchor="w", pady=(3, 0))

    def clear_error(self):
        if not self._has_error:
            return
        self._has_error = False
        self._refresh_border()
        self.err_lbl.pack_forget()

    def set_disabled(self, disabled: bool):
        self.entry.configure(state="disabled" if disabled else "normal")


def make_pill_badge(parent, text: str, fg_hex: str, bg_rgba: tuple[int, int, int, int], bg_parent: str = COLORS["bg_row"]) -> tk.Canvas:
    """Yuvarlak köşeli durum/protokol/sınır rozeti oluşturur."""
    tw = measure_text(text, FONTS["small_bold"])
    w, h = max(36, tw + 18), 24
    c = tk.Canvas(parent, width=w, height=h, bg=bg_parent, highlightthickness=0, bd=0)
    img = make_round_rect_png(w, h, 11, bg_rgba, (bg_rgba[0], bg_rgba[1], bg_rgba[2], min(255, bg_rgba[3] + 55)))
    c._pill_img = img
    c.create_image(0, 0, image=img, anchor="nw")
    c.create_text(w / 2.0, h / 2.0, text=text, font=FONTS["small_bold"], fill=fg_hex, anchor="center")
    return c


class DarkScrollFrame(tk.Frame):
    """İnce karanlık kaydırma çubuklu, tekerlek destekli kaydırılabilir kart listesi kapsayıcısı."""

    def __init__(self, parent, bg: str = COLORS["bg_surface"]):
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview, style="Dark.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=self.sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.sb.pack(side="right", fill="y")

        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=max(260, e.width - 4)))
        self.canvas.bind("<Enter>", self._bind_wheel)
        self.canvas.bind("<Leave>", self._unbind_wheel)

    def _bind_wheel(self, _evt=None):
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)

    def _unbind_wheel(self, _evt=None):
        self.canvas.unbind_all("<MouseWheel>")

    def _on_wheel(self, evt):
        if self.canvas.winfo_exists():
            self.canvas.yview_scroll(int(-1 * (evt.delta / 120)), "units")


class InfoTooltipBadge(tk.Label):
    """Ayarların yanında duran küçük (i) simgesi; üzerine gelince açıklama baloncuğu açar."""

    def __init__(self, parent, tooltip_text: str, bg: str = COLORS["bg_card_solid"]):
        super().__init__(parent, text=ICONS["info"], font=FONTS["icon_sm"], bg=bg, fg=COLORS["text_sec"], cursor="hand2", padx=4)
        self._tip_text = tooltip_text
        self._tip_win: tk.Toplevel | None = None
        self.bind("<Enter>", self._show)
        self.bind("<Leave>", self._hide)

    def _show(self, _evt=None):
        self.configure(fg=COLORS["accent"])
        if self._tip_win:
            return
        win = tk.Toplevel(self)
        win.wm_overrideredirect(True)
        win.attributes("-topmost", True)
        win.wm_geometry(f"+{self.winfo_rootx() + 18}+{self.winfo_rooty() + 24}")
        box = tk.Frame(win, bg=COLORS["border_bright"], padx=1, pady=1)
        box.pack()
        tk.Label(
            box, text=self._tip_text, font=FONTS["small"], bg="#101629", fg=COLORS["text"],
            justify="left", wraplength=320, padx=12, pady=8,
        ).pack()
        self._tip_win = win

    def _hide(self, _evt=None):
        self.configure(fg=COLORS["text_sec"])
        if self._tip_win:
            try:
                self._tip_win.destroy()
            except Exception:
                pass
            self._tip_win = None


class GlowingRing:
    """Quantum Proxy aurora halkası: çalışırken cyan->mor 12 kare nefes alır, durunca solgun indigo-gri."""

    def __init__(self, canvas: tk.Canvas, size: int = 104):
        self.canvas = canvas
        self.size = size
        self._running = False
        self._idx = 0
        self._anim = AnimationHandle(canvas)
        self._item_id: int | None = None
        self._run_frames = [
            make_glow_ring_png(
                size, (53, 186, 219), (123, 91, 224),
                max_alpha=0.58 + ((math.sin(2.0 * math.pi * i / 12.0) + 1.0) / 2.0) * 0.28,
                scale=0.95 + ((math.sin(2.0 * math.pi * i / 12.0) + 1.0) / 2.0) * 0.10,
                dot_radius=9.5,
            )
            for i in range(12)
        ]
        self._stop_frame = make_glow_ring_png(size, (124, 136, 174), (72, 82, 118), max_alpha=0.42, scale=0.96, dot_radius=8.5)

    def place(self, cx: int, cy: int):
        img = self._run_frames[self._idx] if self._running else self._stop_frame
        if self._item_id is None:
            self._item_id = self.canvas.create_image(cx, cy, image=img, anchor="center", tags=("hero",))
        else:
            self.canvas.coords(self._item_id, cx, cy)
            self.canvas.itemconfigure(self._item_id, image=img)

    def set_running(self, running: bool):
        self._running = running
        self._anim.cancel()
        if self._item_id is None:
            return
        if running:
            self._tick()
        else:
            self.canvas.itemconfigure(self._item_id, image=self._stop_frame)

    def _tick(self):
        if not self._running or not self.canvas.winfo_exists():
            return
        if not animations_paused() and self._item_id is not None:
            self._idx = (self._idx + 1) % len(self._run_frames)
            self.canvas.itemconfigure(self._item_id, image=self._run_frames[self._idx])
        self._anim.schedule(165, self._tick)


class SidebarNav:
    """Sol menü: kayarak geçen cyan->mor vurgu çubuğu ve yarı saydam cam seçim kapsülü."""

    ITEM_H = 40
    ITEM_GAP = 4

    def __init__(self, canvas: tk.Canvas, items: list[tuple[str, str, str]], on_select):
        self.canvas = canvas
        self.items = items
        self.on_select = on_select
        self._selected = items[0][0]
        self._hovered: str | None = None
        self._x = self._y = self._w = 0
        self._bar_y = 0.0
        self._bar_anim = AnimationHandle(canvas)
        self._sel_img: tk.PhotoImage | None = None
        self._hov_img: tk.PhotoImage | None = None
        self._bar_img: tk.PhotoImage | None = None
        self._bg_ids: dict[str, int] = {}
        self._ico_ids: dict[str, int] = {}
        self._txt_ids: dict[str, int] = {}
        self._bar_id: int | None = None

    def total_height(self) -> int:
        return len(self.items) * (self.ITEM_H + self.ITEM_GAP)

    def layout(self, x: int, y: int, width: int):
        self._x, self._y, self._w = int(x), int(y), max(120, int(width))
        self._sel_img = make_round_rect_png(self._w, self.ITEM_H, 9, RGBA["nav_sel"], RGBA["nav_sel_border"])
        self._hov_img = make_round_rect_png(self._w, self.ITEM_H, 9, RGBA["nav_hover"])
        self._bar_img = make_gradient_rect_png(4, self.ITEM_H - 16, 2, (53, 186, 219, 255), (123, 91, 224, 255))
        for idx, (key, icon, label) in enumerate(self.items):
            iy = self._y + idx * (self.ITEM_H + self.ITEM_GAP)
            tag = f"nav_{key}"
            if key not in self._bg_ids:
                self._bg_ids[key] = self.canvas.create_image(self._x, iy, image=self._sel_img, anchor="nw", state="hidden", tags=("sidebar", tag))
                self._ico_ids[key] = self.canvas.create_text(self._x + 24, iy + self.ITEM_H / 2, text=icon, font=FONTS["icon_md"], fill=COLORS["text_sec"], anchor="center", tags=("sidebar", tag))
                self._txt_ids[key] = self.canvas.create_text(self._x + 48, iy + self.ITEM_H / 2, text=label, font=FONTS["body"], fill=COLORS["text_sec"], anchor="w", tags=("sidebar", tag))
                self.canvas.create_rectangle(self._x, iy, self._x + self._w, iy + self.ITEM_H, fill="", outline="", tags=("sidebar", tag, f"navhit_{key}"))
                self.canvas.tag_bind(tag, "<Enter>", lambda _e, k=key: self._set_hover(k))
                self.canvas.tag_bind(tag, "<Leave>", lambda _e, k=key: self._clear_hover(k))
                self.canvas.tag_bind(tag, "<Button-1>", lambda _e, k=key: self.on_select(k))
            else:
                self.canvas.coords(self._bg_ids[key], self._x, iy)
                self.canvas.coords(self._ico_ids[key], self._x + 24, iy + self.ITEM_H / 2)
                self.canvas.coords(self._txt_ids[key], self._x + 48, iy + self.ITEM_H / 2)
                self.canvas.coords(f"navhit_{key}", self._x, iy, self._x + self._w, iy + self.ITEM_H)
        self._ensure_bar()
        self._refresh_visuals()

    def _ensure_bar(self):
        ty = self._item_y(self._selected) + 8
        if self._bar_id is None:
            self._bar_y = float(ty)
            self._bar_id = self.canvas.create_image(self._x + 2, ty, image=self._bar_img, anchor="nw", tags=("sidebar", "nav_bar"))
        else:
            self.canvas.coords(self._bar_id, self._x + 2, self._bar_y)
            self.canvas.itemconfigure(self._bar_id, image=self._bar_img)

    def _item_y(self, key: str) -> int:
        for idx, (k, _, _) in enumerate(self.items):
            if k == key:
                return self._y + idx * (self.ITEM_H + self.ITEM_GAP)
        return self._y

    def select(self, key: str, animate: bool = True):
        self._selected = key
        target_y = float(self._item_y(key) + 8)
        if animate and self._bar_id is not None:
            animate_float(self.canvas, self._bar_y, target_y, self._move_bar, duration_ms=180, handle=self._bar_anim)
        else:
            self._move_bar(target_y)
        self._refresh_visuals()

    def _move_bar(self, new_y: float):
        self._bar_y = new_y
        if self._bar_id is not None:
            self.canvas.coords(self._bar_id, self._x + 2, new_y)

    def _set_hover(self, key: str):
        self._hovered = key
        self.canvas.configure(cursor="hand2")
        self._refresh_visuals()

    def _clear_hover(self, key: str):
        if self._hovered == key:
            self._hovered = None
            self.canvas.configure(cursor="")
            self._refresh_visuals()

    def _refresh_visuals(self):
        for key, _, _ in self.items:
            if key not in self._bg_ids:
                continue
            is_sel = key == self._selected
            is_hov = key == self._hovered and not is_sel
            if is_sel:
                self.canvas.itemconfigure(self._bg_ids[key], image=self._sel_img, state="normal")
                self.canvas.itemconfigure(self._ico_ids[key], fill=COLORS["accent"])
                self.canvas.itemconfigure(self._txt_ids[key], fill=COLORS["text"], font=FONTS["body_bold"])
            elif is_hov:
                self.canvas.itemconfigure(self._bg_ids[key], image=self._hov_img, state="normal")
                self.canvas.itemconfigure(self._ico_ids[key], fill=COLORS["text"])
                self.canvas.itemconfigure(self._txt_ids[key], fill=COLORS["text"], font=FONTS["body"])
            else:
                self.canvas.itemconfigure(self._bg_ids[key], state="hidden")
                self.canvas.itemconfigure(self._ico_ids[key], fill=COLORS["text_sec"])
                self.canvas.itemconfigure(self._txt_ids[key], fill=COLORS["text_sec"], font=FONTS["body"])
