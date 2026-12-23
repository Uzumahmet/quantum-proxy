# -*- coding: utf-8 -*-
"""Quantum Proxy yükleme (splash) ekranı: bulanık aurora arka plan, dönen yaylar ve 'buğu çekilir' açılışı."""

import time
import tkinter as tk
from pathlib import Path

from ui.animations import AnimationHandle, STEP_MS, ease_out_cubic
from ui.theme import APP_TITLE, ASSETS_DIR, COLORS, FONTS


class SplashScreen:
    """Ana pencere arka planda hazırlanırken gösterilen kenarlıksız buğulu aurora açılış ekranı."""

    WIDTH = 760
    HEIGHT = 460
    MIN_DISPLAY_SEC = 1.8

    def __init__(self, root: tk.Tk, on_complete):
        self.root = root
        self.on_complete = on_complete
        self._start_time = time.monotonic()
        self._ready = False
        self._revealing = False
        self._closed = False
        self._angle = 0.0
        self._intro_idx = 0
        self._breath_idx = 0
        self._breath_tick = 0
        self._mist_drift = 0.0

        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=COLORS["bg_dark"])
        self._center_window()

        self.canvas = tk.Canvas(self.win, width=self.WIDTH, height=self.HEIGHT, bg=COLORS["bg_dark"], highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)

        self._anim = AnimationHandle(self.win)
        self._reveal_anim = AnimationHandle(self.win)
        self._refs: list[tk.PhotoImage] = []
        self._load_assets()
        self._build_scene()
        self._tick_loop()

    def _center_window(self):
        sw = self.win.winfo_screenwidth()
        sh = self.win.winfo_screenheight()
        x = max(0, (sw - self.WIDTH) // 2)
        y = max(0, (sh - self.HEIGHT) // 2)
        self.win.geometry(f"{self.WIDTH}x{self.HEIGHT}+{x}+{y}")

    def _safe_photo(self, path: Path) -> tk.PhotoImage | None:
        if not path.exists():
            return None
        try:
            img = tk.PhotoImage(file=str(path))
            self._refs.append(img)
            return img
        except Exception:
            return None

    def _load_assets(self):
        self._bg_img = self._safe_photo(ASSETS_DIR / "splash_arka.png")
        self._sis1_img = self._safe_photo(ASSETS_DIR / "sis_1.png")
        self._sis2_img = self._safe_photo(ASSETS_DIR / "sis_2.png")
        self._logo_img = self._safe_photo(ASSETS_DIR / "logo_256.png")

        fdir = ASSETS_DIR / "splash_frames"
        self._intro_frames = [im for i in range(6) if (im := self._safe_photo(fdir / f"intro_{i}.png"))]
        self._breath_frames = [im for i in range(6) if (im := self._safe_photo(fdir / f"breath_{i}.png"))]
        self._outro_frames = [im for i in range(5) if (im := self._safe_photo(fdir / f"outro_{i}.png"))]
        self._sis1_fades = [im for i in range(3) if (im := self._safe_photo(fdir / f"sis_1_f{i}.png"))]
        self._sis2_fades = [im for i in range(3) if (im := self._safe_photo(fdir / f"sis_2_f{i}.png"))]

    def _build_scene(self):
        cx, cy = self.WIDTH // 2, 184
        if self._bg_img:
            self.canvas.create_image(0, 0, image=self._bg_img, anchor="nw")
        else:
            self.canvas.create_rectangle(0, 0, self.WIDTH, self.HEIGHT, fill=COLORS["bg_navy"], outline=COLORS["border"])

        # Dönen iki ince aurora yayı (cyan -> mor)
        r = 122
        self._arc_bg = self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r, outline="#223154", width=2)
        self._arc_cyan = self.canvas.create_arc(cx - r, cy - r, cx + r, cy + r, start=0, extent=115, style="arc", outline=COLORS["accent"], width=3)
        self._arc_purple = self.canvas.create_arc(cx - r, cy - r, cx + r, cy + r, start=180, extent=115, style="arc", outline=COLORS["accent_purple"], width=3)

        first_logo = self._intro_frames[0] if self._intro_frames else self._logo_img
        self._logo_id = self.canvas.create_image(cx, cy, image=first_logo, anchor="center") if first_logo else None

        self._title_id = self.canvas.create_text(cx, 342, text=APP_TITLE, font=(FONTS["family_display"], 24, "bold"), fill=COLORS["text"], anchor="center")
        self._status_id = self.canvas.create_text(cx, 378, text="Başlatılıyor...", font=FONTS["body"], fill=COLORS["text_sec"], anchor="center")
        self._error_id = self.canvas.create_text(cx, 408, text="", font=FONTS["small_bold"], fill=COLORS["danger"], anchor="center")

        # Üstte süzülen buğu/sis katmanları
        self._sis1_id = self.canvas.create_image(0, 0, image=self._sis1_img, anchor="nw") if self._sis1_img else None
        self._sis2_id = self.canvas.create_image(0, 0, image=self._sis2_img, anchor="nw") if self._sis2_img else None

    def set_status(self, text: str):
        if not self._closed and self.win.winfo_exists():
            self.canvas.itemconfigure(self._status_id, text=text)

    def set_error(self, error_text: str):
        if not self._closed and self.win.winfo_exists():
            self.canvas.itemconfigure(self._error_id, text=error_text[:95])

    def mark_ready(self):
        """Arka plan hazırlığı tamamlanınca çağrılır; minimum süre dolunca buğu çekilir."""
        self._ready = True
        self._check_reveal()

    def _check_reveal(self):
        if self._revealing or self._closed or not self._ready:
            return
        elapsed = time.monotonic() - self._start_time
        if elapsed >= self.MIN_DISPLAY_SEC:
            self._start_mist_reveal()

    def _tick_loop(self):
        if self._closed or self._revealing or not self.win.winfo_exists():
            return
        # Dönen cyan + mor yaylar (16 ms adım)
        self._angle = (self._angle - 3.6) % 360.0
        self.canvas.itemconfigure(self._arc_cyan, start=self._angle)
        self.canvas.itemconfigure(self._arc_purple, start=(self._angle + 180.0) % 360.0)

        # Logo yumuşak giriş (fade+büyüme), ardından yavaş nefes alma
        self._breath_tick += 1
        if self._logo_id is not None:
            if self._intro_idx < len(self._intro_frames):
                if self._breath_tick % 3 == 0:
                    self.canvas.itemconfigure(self._logo_id, image=self._intro_frames[self._intro_idx])
                    self._intro_idx += 1
            elif self._breath_frames and self._breath_tick % 10 == 0:
                self._breath_idx = (self._breath_idx + 1) % len(self._breath_frames)
                self.canvas.itemconfigure(self._logo_id, image=self._breath_frames[self._breath_idx])

        # Buğu katmanları hafifçe süzülür
        self._mist_drift += 0.03
        if self._sis1_id:
            self.canvas.coords(self._sis1_id, int(-10 + 10 * (1.0 if self._mist_drift % 2 < 1 else 0.5)), 0)
        self._check_reveal()
        self._anim.schedule(STEP_MS, self._tick_loop)

    def _start_mist_reveal(self):
        """'Buğu çekilir' açılışı: sis sağa-sola kayıp solar, ana pencere alpha 0->1 belirir."""
        self._revealing = True
        self._anim.cancel()
        self.canvas.itemconfigure(self._arc_bg, state="hidden")
        self.canvas.itemconfigure(self._arc_cyan, state="hidden")
        self.canvas.itemconfigure(self._arc_purple, state="hidden")

        # Ana pencereyi alpha 0 ile aç
        alpha_ok = True
        try:
            self.root.attributes("-alpha", 0.0)
            self.root.deiconify()
            self.root.lift()
            self.win.lift()
        except Exception:
            alpha_ok = False

        if not alpha_ok:
            self._finish_reveal()
            return

        total_steps = 44  # ~700 ms (16 ms * 44)
        state = {"step": 0}

        def _step():
            if self._closed or not self.win.winfo_exists():
                return
            state["step"] += 1
            t = ease_out_cubic(state["step"] / total_steps)

            # Sis 1 sola, Sis 2 sağa kayar ve kademeli solar
            shift = int(round(270 * t))
            fade_idx = min(2, int(t * 3.2))
            if self._sis1_id:
                self.canvas.coords(self._sis1_id, -shift, 0)
                if self._sis1_fades:
                    self.canvas.itemconfigure(self._sis1_id, image=self._sis1_fades[fade_idx])
            if self._sis2_id:
                self.canvas.coords(self._sis2_id, shift, 0)
                if self._sis2_fades:
                    self.canvas.itemconfigure(self._sis2_id, image=self._sis2_fades[fade_idx])

            # Logo hafif büyüyüp solar
            if self._logo_id and self._outro_frames:
                oidx = min(len(self._outro_frames) - 1, int(t * len(self._outro_frames)))
                self.canvas.itemconfigure(self._logo_id, image=self._outro_frames[oidx])

            try:
                self.win.attributes("-alpha", max(0.0, 1.0 - t))
                self.root.attributes("-alpha", min(1.0, t))
            except Exception:
                self._finish_reveal()
                return

            if state["step"] < total_steps:
                self._reveal_anim.schedule(STEP_MS, _step)
            else:
                self._finish_reveal()

        self._reveal_anim.schedule(STEP_MS, _step)

    def _finish_reveal(self):
        if self._closed:
            return
        self._closed = True
        self._anim.cancel()
        self._reveal_anim.cancel()
        try:
            self.root.attributes("-alpha", 1.0)
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
        except Exception:
            pass
        try:
            self.win.destroy()
        except Exception:
            pass
        if self.on_complete:
            self.on_complete()
