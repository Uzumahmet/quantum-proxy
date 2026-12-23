# -*- coding: utf-8 -*-
"""Alt ortada tüm sayfaların üzerinde yüzen, 3 sn kaydırmalı Toast bildirimleri ve 'Geri al' bağlantısı."""

import tkinter as tk

from ui.animations import AnimationHandle, animate_float
from ui.theme import COLORS, FONTS, ICONS, measure_text

_KIND_STYLES = {
    "success": (COLORS["accent"], "#1D4A66", ICONS["check"]),
    "error": (COLORS["danger"], "#5C2230", ICONS["cancel"]),
    "warning": (COLORS["warning"], "#5C431C", ICONS["warning"]),
    "info": (COLORS["accent_purple"], "#3C2D6E", ICONS["info"]),
}


class ToastManager:
    """root.place() ile tüm sayfaların üstünde (z-order garantili) kayarak açılan alt bildirim."""

    TAG = "toast_layer"

    def __init__(self, canvas: tk.Canvas, root: tk.Tk):
        self.canvas = canvas
        self.root = root
        self._anim = AnimationHandle(root)
        self._hide_anim = AnimationHandle(root)
        self._undo_cb = None
        self._frame: tk.Frame | None = None
        self._active = False

    def show(self, message: str, kind: str = "success", duration_ms: int = 3200, undo_callback=None):
        """Ekranın alt ortasında tüm bileşenlerin üzerinde kayarak giren toast gösterir."""
        self.dismiss_now()
        self._undo_cb = undo_callback
        self._active = True

        accent, border_hex, icon = _KIND_STYLES.get(kind, _KIND_STYLES["success"])
        bg_toast = "#11182E"

        outer = tk.Frame(self.root, bg=border_hex, padx=1, pady=1)
        inner = tk.Frame(outer, bg=bg_toast)
        inner.pack(fill="both", expand=True)

        # Sol anlamsal vurgu şeridi
        tk.Frame(inner, bg=accent, width=4).pack(side="left", fill="y")
        body = tk.Frame(inner, bg=bg_toast, padx=14, pady=10)
        body.pack(side="left", fill="both", expand=True)

        tk.Label(body, text=icon, font=FONTS["icon_md"], bg=bg_toast, fg=accent).pack(side="left", padx=(0, 10))
        tk.Label(body, text=message, font=FONTS["body_bold"], bg=bg_toast, fg=COLORS["text"]).pack(side="left")

        if undo_callback:
            lbl_undo = tk.Label(body, text="Geri al", font=FONTS["small_bold"], bg=bg_toast, fg=COLORS["accent"], cursor="hand2", padx=12)
            lbl_undo.pack(side="left", padx=(12, 0))
            lbl_undo.bind("<Button-1>", self._trigger_undo)

        self._frame = outer
        outer.place(relx=0.5, rely=1.0, anchor="s", y=48)
        outer.tkraise()

        def _move(y_off: float):
            if self._active and self._frame and self._frame.winfo_exists():
                self._frame.place_configure(y=int(round(y_off)))
                self._frame.tkraise()

        animate_float(self.root, 48.0, -22.0, _move, duration_ms=180, handle=self._anim)
        self._hide_anim.schedule(duration_ms, lambda: self._dismiss_slide(-22.0, 54.0, _move))

    def _trigger_undo(self, _evt=None):
        cb = self._undo_cb
        self.dismiss_now()
        if cb:
            cb()

    def _dismiss_slide(self, y0: float, y1: float, move_fn):
        if not self._active:
            return
        animate_float(self.root, y0, y1, move_fn, duration_ms=180, handle=self._anim, on_done=self.dismiss_now)

    def dismiss_now(self):
        self._active = False
        self._undo_cb = None
        self._anim.cancel()
        self._hide_anim.cancel()
        if self._frame is not None:
            try:
                self._frame.destroy()
            except Exception:
                pass
            self._frame = None
