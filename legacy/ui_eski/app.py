# -*- coding: utf-8 -*-
"""Quantum Proxy ana pencere: aurora gradyan, cam paneller, 6 modern sekme, logo ve Toast geri bildirim sistemi."""

import os
import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from core.engine import ProxyEngine
from core.stats import format_bytes
from system.leakcheck import check_ttl_and_leaks
from system.netinfo import hotspot_adaptoru
from system.winint import WinTrayIcon
from ui.animations import AnimationHandle, animate_color, animate_float, lerp_gradient, set_animations_paused
from ui.info_modal import InfoDiagnosticsModal
from ui.pages.adblock import AdblockPage
from ui.pages.blocked import BlockedPage
from ui.pages.devices import DevicesPage
from ui.pages.domains import DomainsPage
from ui.pages.history import HistoryPage
from ui.pages.security import SettingsPage
from ui.theme import (
    APP_TITLE,
    ASSETS_DIR,
    COLORS,
    FONTS,
    GRADIENT_RUNNING,
    GRADIENT_STOPPED,
    ICONS,
    METRICS,
    RGBA,
    init_theme_fonts,
    measure_text,
)
from ui.toast import ToastManager
from ui.widgets import GlassButton, GlassPanel, GlowingRing, SidebarNav, make_round_rect_png


class ProxyApp:
    """Quantum Proxy masaüstü uygulaması — hotspot odaklı yerel proxy, reklam engelleyici ve modern cam arayüz."""

    def __init__(self, root: tk.Tk, entry_script: Path, engine: ProxyEngine | None = None, on_init_done=None):
        self.root = root
        self.entry_script = entry_script
        self.engine = engine or ProxyEngine()
        self._on_init_done = on_init_done
        self._init_notified = False
        self._ui_queue: queue.Queue = queue.Queue()
        self._closing = False
        self._active_page = "devices"
        self._uptime_start: float | None = None
        self._tick_count = 0
        self._waiting_for_hotspot = False

        # Gradyan ve animasyon tutamaçları
        self._grad_lines: list[int] = []
        self._grad_t = 0.0
        self._grad_anim = AnimationHandle(root)
        self._resize_handle = AnimationHandle(root)
        self._page_anim = AnimationHandle(root)
        self._hs_color_anim = AnimationHandle(root)

        # Hotspot ve sızıntı durumları
        self._hotspot: dict = {"name": "", "ip": "", "subnet": "", "status": "kapalı"}
        self._hs_color = COLORS["warning"]
        self._has_leak_warning = False
        self._logo_img: tk.PhotoImage | None = None
        self._addr_refs: list = []
        self._addr_btns: list[GlassButton] = []
        self._page_rect = (336, 206, 890, 560)

        init_theme_fonts(root)
        self._configure_window()
        self._configure_ttk_styles()
        self._init_tray()
        self._build_canvas_ui()

        self._refresh_hotspot_async(is_initial=True)
        self._check_leaks_async()
        self._drain_queue()
        self._schedule_fast_tick()
        self._schedule_hotspot_tick()

    def _configure_window(self):
        self.root.title(APP_TITLE)
        self.root.geometry("1220x760")
        self.root.minsize(METRICS["min_width"], METRICS["min_height"])
        self.root.configure(bg=COLORS["bg_dark"])
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.bind("<Unmap>", self._on_window_state)
        self.root.bind("<Map>", self._on_window_state)

    def _on_window_state(self, _evt=None):
        try:
            set_animations_paused(self.root.state() == "iconic")
        except Exception:
            pass

    def _configure_ttk_styles(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.layout("Dark.Treeview", [("Dark.Treeview.treearea", {"sticky": "nswe"})])
        style.configure(
            "Dark.Treeview", background=COLORS["bg_surface"], foreground=COLORS["text"],
            fieldbackground=COLORS["bg_surface"], borderwidth=0, relief="flat",
            rowheight=METRICS["row_height"], font=FONTS["small"],
        )
        style.configure(
            "Dark.Treeview.Heading", background=COLORS["bg_surface_alt"], foreground=COLORS["text_sec"],
            borderwidth=0, relief="flat", padding=(8, 8), font=FONTS["small_bold"],
        )
        style.map(
            "Dark.Treeview",
            background=[("selected", COLORS["bg_selected_row"])],
            foreground=[("selected", COLORS["text"])],
        )
        style.configure(
            "Dark.Vertical.TScrollbar", troughcolor=COLORS["bg_surface"], background="#263357",
            arrowcolor=COLORS["text_sec"], bordercolor=COLORS["bg_surface"],
            darkcolor="#263357", lightcolor="#263357", relief="flat", width=10,
        )
        style.map("Dark.Vertical.TScrollbar", background=[("active", "#3A4E85")])

    def _init_tray(self):
        ico = ASSETS_DIR / "uygulama.ico"
        self.tray = WinTrayIcon(
            APP_TITLE,
            on_show=lambda: self._ui_queue.put(self.restore_from_tray),
            on_toggle=lambda: self._ui_queue.put(self.toggle_proxy),
            on_exit=lambda: self._ui_queue.put(self.on_close),
            icon_path=ico if ico.exists() else None,
        )

    def _build_canvas_ui(self):
        self.canvas = tk.Canvas(self.root, bg=COLORS["bg_dark"], highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)

        self.sidebar_panel = GlassPanel(self.canvas, "sidebar_bg")
        self.page_panel = GlassPanel(self.canvas, "page_bg")
        self.toast = ToastManager(self.canvas, self.root)

        self._build_sidebar()
        self._build_hero()
        self._build_pages()
        self.info_modal = InfoDiagnosticsModal(
            self.canvas, self.root, self.engine,
            get_hotspot_fn=lambda: dict(self._hotspot),
            on_copy_fn=self.copy_to_clipboard,
            on_ui_call=self._ui_queue.put,
            on_visibility_change=self._on_modal_toggle,
        )

        self.canvas.bind("<Configure>", self._on_resize)
        self._layout_all(1220, 760)
        self.show_page("devices", animate=False)

    def _build_sidebar(self):
        logo_p = ASSETS_DIR / "logo_40.png"
        if logo_p.exists():
            try:
                self._logo_img = tk.PhotoImage(file=str(logo_p))
            except Exception:
                self._logo_img = None
        self.ico_logo = self.canvas.create_image(0, 0, image=self._logo_img, anchor="w", tags=("sidebar",)) if self._logo_img else None
        self.lbl_app = self.canvas.create_text(0, 0, text=APP_TITLE, font=FONTS["title"], fill=COLORS["text"], anchor="w", tags=("sidebar",))

        menu = [
            ("devices", ICONS["devices"], "Cihazlar"),
            ("adblock", ICONS["adblock"], "Reklam Engelleyici"),
            ("domains", ICONS["domains"], "Alan Adları"),
            ("blocked", ICONS["blocked"], "Engelli IP'ler"),
            ("history", ICONS["history"], "Geçmiş"),
            ("settings", ICONS["settings"], "Ayarlar"),
        ]
        self.nav = SidebarNav(self.canvas, menu, on_select=self.show_page)
        self.side_div = self.canvas.create_line(0, 0, 0, 0, fill=COLORS["border"], width=1, tags=("sidebar",))

    def _build_hero(self):
        self.ring = GlowingRing(self.canvas, size=100)
        self.lbl_status = self.canvas.create_text(0, 0, text="Durdu", font=FONTS["hero_status"], fill=COLORS["text"], anchor="w", tags=("hero",))
        self.lbl_uptime = self.canvas.create_text(0, 0, text="Proxy kapalı", font=FONTS["body"], fill=COLORS["text_sec"], anchor="w", tags=("hero",))
        self.lbl_notice = self.canvas.create_text(0, 0, text="", font=FONTS["small"], fill=COLORS["accent"], anchor="w", tags=("hero",))

        self.btn_info_top = GlassButton(self.canvas, "", lambda: self.info_modal.open(False), "hero", icon=ICONS["info"], height=42, padx=12)
        self.btn_toggle = GlassButton(self.canvas, "Başlat", self.toggle_proxy, "hero", icon=ICONS["play"], variant="start", height=48, padx=24, min_width=146, font=FONTS["section"])

        self.lbl_spd_cap = self.canvas.create_text(0, 0, text="Anlık hız", font=FONTS["small"], fill=COLORS["text_sec"], anchor="w", tags=("hero",))
        self.lbl_spd_val = self.canvas.create_text(0, 0, text="0.00 Mbps", font=FONTS["big_num"], fill=COLORS["text"], anchor="w", tags=("hero",))
        self.lbl_dat_cap = self.canvas.create_text(0, 0, text="Toplam veri", font=FONTS["small"], fill=COLORS["text_sec"], anchor="w", tags=("hero",))
        self.lbl_dat_val = self.canvas.create_text(0, 0, text="0 B", font=FONTS["big_num"], fill=COLORS["text"], anchor="w", tags=("hero",))

        self.ico_hs = self.canvas.create_text(0, 0, text=ICONS["hotspot"], font=FONTS["icon_sm"], fill=COLORS["warning"], anchor="w", tags=("hero",))
        self.lbl_hs = self.canvas.create_text(0, 0, text="Mobil erişim noktası: Kontrol ediliyor...", font=FONTS["small_bold"], fill=COLORS["text_sec"], anchor="w", tags=("hero",))
        self.btn_open_hs = GlassButton(self.canvas, "Aç", self._open_hotspot_settings, "hero", icon=ICONS["open"], variant="warn", height=28, padx=10, font=FONTS["small_bold"])
        self.btn_dikkat = GlassButton(self.canvas, "Dikkat", self._jump_to_leak_settings, "hero", icon=ICONS["warning"], variant="warn", height=28, padx=10, font=FONTS["small_bold"])

    def _build_pages(self):
        self.page_devices = DevicesPage(
            self.canvas, self.engine,
            on_blocked_changed=lambda: self.page_blocked.refresh(),
            on_open_diagnostics=lambda: self.info_modal.open(auto_diagnose=True),
            on_toast=self.show_toast,
        )
        self.page_adblock = AdblockPage(
            self.canvas, self.engine,
            on_ui_call=self._ui_queue.put,
            on_toast=self.show_toast,
        )
        self.page_domains = DomainsPage(self.canvas, self.engine, on_toast=self.show_toast)
        self.page_blocked = BlockedPage(
            self.canvas, self.engine,
            on_devices_changed=lambda: self.page_devices.refresh_live(force=True),
            on_toast=self.show_toast,
        )
        self.page_history = HistoryPage(self.canvas, self.engine, on_toast=self.show_toast)
        self.page_settings = SettingsPage(
            self.canvas, self.engine, self.entry_script,
            on_recheck_leak=self._check_leaks_async,
            on_minimize_tray=self.minimize_to_tray,
            on_copy_text=self.copy_to_clipboard,
            on_ports_changed=self._render_address_card,
            on_toast=self.show_toast,
        )
        self.pages = {
            "devices": self.page_devices,
            "adblock": self.page_adblock,
            "domains": self.page_domains,
            "blocked": self.page_blocked,
            "history": self.page_history,
            "settings": self.page_settings,
        }

    # -------------------------------------------------------------------------
    # AURORA DİKEY GRADYAN VE ÖLÇÜMLÜ YERLEŞİM
    # -------------------------------------------------------------------------
    def _ensure_gradient(self, w: int, h: int):
        needed = max(1, (h + 1) // 2)
        cur = len(self._grad_lines)
        for i in range(min(cur, needed)):
            self.canvas.coords(self._grad_lines[i], 0, i * 2, w, i * 2)
        if needed > cur:
            for i in range(cur, needed):
                col = lerp_gradient(GRADIENT_STOPPED, GRADIENT_RUNNING, self._grad_t, i / max(1, needed - 1))
                self._grad_lines.append(self.canvas.create_line(0, i * 2, w, i * 2, fill=col, width=2, tags=("grad",)))
        elif needed < cur:
            for lid in self._grad_lines[needed:]:
                self.canvas.delete(lid)
            del self._grad_lines[needed:]
        self._apply_gradient_colors(self._grad_t)

    def _apply_gradient_colors(self, t: float):
        self._grad_t = t
        total = max(1, len(self._grad_lines) - 1)
        for i, lid in enumerate(self._grad_lines):
            self.canvas.itemconfigure(lid, fill=lerp_gradient(GRADIENT_STOPPED, GRADIENT_RUNNING, t, i / total))

    def _on_resize(self, evt):
        w, h = max(METRICS["min_width"], evt.width), max(METRICS["min_height"], evt.height)
        self._ensure_gradient(w, h)
        self._resize_handle.schedule(140, lambda: self._layout_all(w, h))

    def _layout_all(self, w: int, h: int):
        self._ensure_gradient(w, h)
        pad = 14
        sw = METRICS["sidebar_width"]
        self.sidebar_panel.place(pad, pad, sw, h - pad * 2)

        # Sol üst: 40 px Quantum Proxy logosu + marka adı
        sx = pad + 16
        hdr_cy = pad + 34
        if self.ico_logo is not None:
            self.canvas.coords(self.ico_logo, sx, hdr_cy)
            self.canvas.coords(self.lbl_app, sx + 48, hdr_cy)
        else:
            self.canvas.coords(self.lbl_app, sx, hdr_cy)

        nav_top = pad + 64
        self.nav.layout(pad + 10, nav_top, sw - 20)
        div_y = nav_top + self.nav.total_height() + 10
        self.canvas.coords(self.side_div, pad + 16, div_y, pad + sw - 16, div_y)
        self._addr_card_top = div_y + 14
        self._render_address_card()

        cx = pad + sw + 16
        cw = max(480, w - cx - pad)
        self._layout_hero(cx, pad, cw)

        page_y = pad + 186
        page_h = max(320, h - page_y - pad)
        self._page_rect = (cx, page_y, cw, page_h)
        self.page_panel.place(cx, page_y, cw, page_h)
        for page in self.pages.values():
            page.layout(cx, page_y, cw, page_h)

        self.info_modal.layout(w, h)
        self._order_layers()

    def _layout_hero(self, x: int, y: int, w: int):
        self.ring.place(x + 54, y + 52)
        tx = x + 118
        self.canvas.coords(self.lbl_status, tx, y + 32)
        self.canvas.coords(self.lbl_uptime, tx, y + 66)
        self.canvas.coords(self.lbl_notice, tx, y + 90)

        ix = x + w - self.btn_info_top.width - 4
        self.btn_info_top.place(ix, y + 29)
        self.btn_toggle.place(ix - self.btn_toggle.width - 10, y + 26)

        my = y + 114
        self.canvas.coords(self.lbl_spd_cap, x + 8, my)
        self.canvas.coords(self.lbl_spd_val, x + 8, my + 28)

        spd_w = max(measure_text("99.99 Mbps", FONTS["big_num"]), measure_text("Anlık hız", FONTS["small"]))
        col2_x = x + 8 + spd_w + 24
        self.canvas.coords(self.lbl_dat_cap, col2_x, my)
        self.canvas.coords(self.lbl_dat_val, col2_x, my + 28)

        self._hs_area_y = my
        self._hs_area_right = x + w - 6
        self._sync_hotspot_badges(animate=False)

    def _raise_safe(self, tag: str, above: str):
        if self.canvas.find_withtag(tag) and self.canvas.find_withtag(above):
            self.canvas.tag_raise(tag, above)

    def _order_layers(self):
        if self.canvas.find_withtag("grad"):
            self.canvas.tag_lower("grad")
        self._raise_safe("sidebar_bg", "grad")
        self._raise_safe("page_bg", "grad")
        self._raise_safe("sidebar", "sidebar_bg")
        self._raise_safe("addr_card", "sidebar_bg")
        self._raise_safe("hero", "grad")
        for page in self.pages.values():
            self._raise_safe(page.TAG, "page_bg")
        if self.canvas.find_withtag(InfoDiagnosticsModal.TAG):
            self.canvas.tag_raise(InfoDiagnosticsModal.TAG)
        if self.canvas.find_withtag(ToastManager.TAG):
            self.canvas.tag_raise(ToastManager.TAG)

    # -------------------------------------------------------------------------
    # SOL PANEL: "TABLETE GİRECEĞİN ADRES" KARTI (YENİ RENK PALETİ)
    # -------------------------------------------------------------------------
    def _render_address_card(self):
        self.canvas.delete("addr_card")
        self._addr_refs.clear()
        self._addr_btns.clear()

        pad, sw = 14, METRICS["sidebar_width"]
        x, y, w, h = pad + 12, getattr(self, "_addr_card_top", 350), sw - 24, 152
        is_on = self._hotspot["status"] == "açık" and bool(self._hotspot["ip"])
        fill = RGBA["hotspot_fill"] if is_on else RGBA["subcard_fill"]
        border = RGBA["hotspot_border"] if is_on else RGBA["subcard_border"]
        img = make_round_rect_png(w, h, 11, fill, border)
        self._addr_refs.append(img)
        self.canvas.create_image(x, y, image=img, anchor="nw", tags=("addr_card",))

        self.canvas.create_text(x + 14, y + 22, text="Tablete gireceğin adres", font=FONTS["body_bold"], fill=COLORS["text"], anchor="w", tags=("addr_card",))
        btn_i = GlassButton(self.canvas, "", lambda: self.info_modal.open(False), "addr_card", icon=ICONS["info"], height=28, padx=8)
        btn_i.place(x + w - btn_i.width - 10, y + 8)
        self._addr_btns.append(btn_i)

        hs_ip = self._hotspot["ip"] if is_on else "Hotspot kapalı"
        hp = str(self.engine.http_port)

        self.canvas.create_text(x + 14, y + 56, text="Ana makine:", font=FONTS["small"], fill=COLORS["text_sec"], anchor="w", tags=("addr_card",))
        lbl_host_x = x + 14 + measure_text("Ana makine:", FONTS["small"]) + 10
        self.canvas.create_text(lbl_host_x, y + 56, text=hs_ip, font=FONTS["mono"], fill=COLORS["accent"] if is_on else COLORS["warning"], anchor="w", tags=("addr_card",))

        self.canvas.create_text(x + 14, y + 84, text="Port:", font=FONTS["small"], fill=COLORS["text_sec"], anchor="w", tags=("addr_card",))
        lbl_port_x = x + 14 + measure_text("Port:", FONTS["small"]) + 10
        self.canvas.create_text(lbl_port_x, y + 84, text=hp, font=FONTS["mono"], fill=COLORS["text"], anchor="w", tags=("addr_card",))

        copy_str = f"Ana makine: {hs_ip}  Port: {hp}"
        btn_cp = GlassButton(
            self.canvas, "Kopyala", lambda t=copy_str: self.copy_to_clipboard(t), "addr_card",
            icon=ICONS["copy"], variant="accent" if is_on else "default", height=32, padx=14, font=FONTS["small_bold"],
        )
        btn_cp.set_enabled(is_on)
        btn_cp.place(x + 14, y + 108, width=w - 28)
        self._addr_btns.append(btn_cp)
        self._order_layers()

    # -------------------------------------------------------------------------
    # SAYFA GEÇİŞİ
    # -------------------------------------------------------------------------
    def show_page(self, key: str, animate: bool = True):
        old_key = self._active_page
        self._active_page = key
        self.nav.select(key, animate=animate)

        if key == "history":
            self.page_history.refresh(force=True)
        elif key == "blocked":
            self.page_blocked.refresh()
        elif key == "domains":
            self.page_domains.refresh()
        elif key == "adblock":
            self.page_adblock.refresh(force=True)
        elif key == "devices":
            self.page_devices.refresh_live(force=True)

        if not animate or old_key == key:
            for k, p in self.pages.items():
                p.set_visible(k == key)
                if k == key:
                    p.set_fade(1.0)
                    p.layout(*self._page_rect, dy=0)
            return

        old_p, new_p = self.pages[old_key], self.pages[key]

        def _fade_in():
            old_p.set_visible(False)
            new_p.set_visible(True)
            x, y, w, h = self._page_rect

            def _step(t: float):
                new_p.layout(x, y, w, h, dy=int(round(12 * (1.0 - t))))
                new_p.set_fade(t)

            animate_float(self.root, 0.0, 1.0, _step, duration_ms=170, handle=self._page_anim)

        animate_float(self.root, 1.0, 0.0, old_p.set_fade, duration_ms=110, handle=self._page_anim, on_done=_fade_in)

    # -------------------------------------------------------------------------
    # BAŞLAT / DURDUR + HOTSPOT KAPALI "AÇ VE BEKLE" + OTOMATİK REBIND
    # -------------------------------------------------------------------------
    def toggle_proxy(self):
        if self.engine.running:
            self._waiting_for_hotspot = False
            self.engine.stop()
            self._uptime_start = None
            self._apply_running_visuals(False)
            self.show_toast("Quantum Proxy durduruldu.", "info")
            return

        if self._waiting_for_hotspot:
            self._waiting_for_hotspot = False
            self.canvas.itemconfigure(self.lbl_uptime, text="Proxy kapalı", fill=COLORS["text_sec"])
            self.show_toast("Hotspot beklemesi iptal edildi.", "info")
            return

        if self._hotspot["status"] != "açık" or not self._hotspot["ip"]:
            open_wait = messagebox.askyesno(
                "Mobil erişim noktası kapalı",
                "Mobil erişim noktası şu an kapalı. Quantum Proxy yalnızca hotspot üzerinden çalışır.\n\n"
                "Windows Mobil Etkin Nokta ayarını açıp hazır olunca otomatik başlatılsın mı? (Aç ve bekle)",
            )
            if open_wait:
                self._waiting_for_hotspot = True
                self.canvas.itemconfigure(self.lbl_uptime, text="Mobil erişim noktası açılması bekleniyor...", fill=COLORS["warning"])
                self._open_hotspot_settings()
            return

        self._start_on_hotspot()

    def _start_on_hotspot(self):
        hs_ip, hs_sub = self._hotspot["ip"], self._hotspot["subnet"]
        ok, msg = self.engine.start(hs_ip, self.engine.http_port, self.engine.socks_port, allowed_subnet=hs_sub)
        if not ok:
            self.show_toast(f"Başlatılamadı: {msg}", "error")
            messagebox.showerror("Başlatma Hatası", f"Quantum Proxy başlatılamadı:\n{msg}")
            return
        self._waiting_for_hotspot = False
        self._uptime_start = time.time()
        self._apply_running_visuals(True)
        self.show_toast(f"Quantum Proxy başlatıldı ({hs_ip}:{self.engine.http_port}).", "success")

    def _apply_running_visuals(self, running: bool):
        self.page_settings.set_running_state(running, self._hotspot.get("ip", ""))
        self.ring.set_running(running)
        animate_float(self.root, self._grad_t, 1.0 if running else 0.0, self._apply_gradient_colors, duration_ms=500, handle=self._grad_anim)
        if running:
            self.canvas.itemconfigure(self.lbl_status, text="Çalışıyor", fill=COLORS["accent"])
            self.canvas.itemconfigure(self.lbl_uptime, text="0 dk 0 sn", fill=COLORS["text"])
            self.btn_toggle.set_style(text="Durdur", icon=ICONS["stop"], variant="stop")
        else:
            self.canvas.itemconfigure(self.lbl_status, text="Durdu", fill=COLORS["text"])
            self.canvas.itemconfigure(self.lbl_uptime, text="Proxy kapalı", fill=COLORS["text_sec"])
            self.btn_toggle.set_style(text="Başlat", icon=ICONS["play"], variant="start")

    def _sync_hotspot_badges(self, animate: bool = True):
        is_on = self._hotspot["status"] == "açık"
        hy = getattr(self, "_hs_area_y", 128)
        right_edge = getattr(self, "_hs_area_right", 960)
        target_col = COLORS["accent"] if is_on else COLORS["warning"]

        txt = "Mobil erişim noktası: Açık" if is_on else "Mobil erişim noktası: Kapalı"
        txt_w = measure_text(txt, FONTS["small_bold"])
        self.canvas.itemconfigure(self.lbl_hs, text=txt)

        if not is_on:
            self.btn_open_hs.place(right_edge - self.btn_open_hs.width, hy - 6)
            row_right = right_edge - self.btn_open_hs.width - 12
        else:
            self.btn_open_hs.hide()
            row_right = right_edge

        hx = row_right - txt_w - 22
        self.canvas.coords(self.ico_hs, hx, hy + 8)
        self.canvas.coords(self.lbl_hs, hx + 22, hy + 8)

        if self._has_leak_warning:
            self.btn_dikkat.place(right_edge - self.btn_dikkat.width, hy + 28)
        else:
            self.btn_dikkat.hide()

        def _apply(col: str):
            self._hs_color = col
            self.canvas.itemconfigure(self.lbl_hs, fill=col)
            self.canvas.itemconfigure(self.ico_hs, fill=col)

        if animate and target_col.lower() != self._hs_color.lower():
            animate_color(self.root, self._hs_color, target_col, _apply, duration_ms=220, handle=self._hs_color_anim)
        else:
            _apply(target_col)

    def _open_hotspot_settings(self):
        try:
            os.startfile("ms-settings:network-mobilehotspot")
        except Exception as exc:
            self.show_toast(f"Ayar açılamadı: {exc}", "error")

    def _jump_to_leak_settings(self):
        self.show_page("settings")
        self.root.after(220, self.page_settings.scroll_to_leak_section)

    # -------------------------------------------------------------------------
    # ARKA PLAN HOTSPOT (3 SN) + SIZINTI KONTROLÜ + HIZLI DÖNGÜ (1 SN)
    # -------------------------------------------------------------------------
    def _refresh_hotspot_async(self, is_initial: bool = False):
        def worker():
            err_msg = ""
            try:
                hs = hotspot_adaptoru()
            except Exception as exc:
                hs = {"name": "", "ip": "", "subnet": "", "status": "kapalı"}
                err_msg = f"Ağ bilgisi okunamadı: {exc}"
            self._ui_queue.put(lambda: self._apply_hotspot_update(hs, is_initial=is_initial, err_msg=err_msg))

        threading.Thread(target=worker, daemon=True).start()

    def _apply_hotspot_update(self, hs: dict, is_initial: bool = False, err_msg: str = ""):
        old_hs = self._hotspot
        self._hotspot = hs
        self.page_settings.update_hotspot_label(hs.get("ip", "") if hs["status"] == "açık" else "")

        if hs != old_hs or is_initial:
            self._render_address_card()
            self._sync_hotspot_badges(animate=not is_initial)

        if self.engine.running and hs["status"] == "açık" and hs["ip"] and hs["ip"] != self.engine.bind_ip:
            ok, _ = self.engine.rebind(hs["ip"], hs["subnet"])
            if ok:
                self.show_toast(f"Hotspot IP değişti ({hs['ip']}) — otomatik yeniden bağlandı.", "info")

        if self._waiting_for_hotspot and hs["status"] == "açık" and hs["ip"]:
            self._start_on_hotspot()

        if is_initial and not self._init_notified:
            self._init_notified = True
            if self._on_init_done:
                self._on_init_done(err_msg)

    def _check_leaks_async(self):
        def worker():
            res = check_ttl_and_leaks()
            self._ui_queue.put(lambda: self._apply_leak_ui(res))

        threading.Thread(target=worker, daemon=True).start()

    def _apply_leak_ui(self, res: dict):
        self.page_settings.apply_leak_result(res)
        self._has_leak_warning = (res["ipv4_ttl"] != 65) or (res["ipv6_ttl"] != 65) or bool(res["ipv6_exit"])
        self._sync_hotspot_badges(animate=False)

    def _on_modal_toggle(self, opened: bool):
        page = self.pages.get(self._active_page)
        if page:
            page.set_visible(not opened)

    def show_toast(self, message: str, kind: str = "success", undo_callback=None):
        if not self._closing:
            self.toast.show(message, kind=kind, undo_callback=undo_callback)

    def copy_to_clipboard(self, text: str):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.show_toast(f"Panoya kopyalandı: {text}", "success")

    def _drain_queue(self):
        if self._closing:
            return
        try:
            while True:
                self._ui_queue.get_nowait()()
        except queue.Empty:
            pass
        self.root.after(100, self._drain_queue)

    def _schedule_hotspot_tick(self):
        if self._closing:
            return
        self._refresh_hotspot_async(is_initial=False)
        self.root.after(3000, self._schedule_hotspot_tick)

    def _schedule_fast_tick(self):
        if self._closing:
            return
        self._tick_count += 1
        rx_mbps, tx_mbps, total_rx, total_tx = self.engine.stats.sample_speeds()
        self.canvas.itemconfigure(self.lbl_spd_val, text=f"{rx_mbps + tx_mbps:.2f} Mbps")
        self.canvas.itemconfigure(self.lbl_dat_val, text=format_bytes(total_rx + total_tx))

        if self.engine.running and self._uptime_start is not None:
            el = int(time.time() - self._uptime_start)
            mins, secs = divmod(el, 60)
            hrs, mins = divmod(mins, 60)
            self.canvas.itemconfigure(self.lbl_uptime, text=f"{hrs} sa {mins} dk {secs} sn" if hrs else f"{mins} dk {secs} sn")

        self.page_devices.refresh_live()
        if self._active_page == "adblock":
            self.page_adblock.refresh()
        elif self._active_page == "history":
            self.page_history.refresh()
        if self._tick_count % 30 == 0 and self.engine.running:
            self.engine.stats.save_usage()
        self.root.after(1000, self._schedule_fast_tick)

    def minimize_to_tray(self):
        set_animations_paused(True)
        self.root.withdraw()
        self.tray.show()

    def restore_from_tray(self):
        self.tray.hide()
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        set_animations_paused(False)

    def on_close(self):
        self._closing = True
        set_animations_paused(True)
        self.tray.hide()
        self.engine.stop()
        self.root.destroy()
