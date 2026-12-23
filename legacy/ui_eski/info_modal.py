# -*- coding: utf-8 -*-
"""Quantum Proxy (i) Bilgi, dinamik kurulum rehberi, manuel IP önerici ve Bağlantı Tanılama cam penceresi."""

import threading
import tkinter as tk
from tkinter import ttk

from system.netinfo import run_diagnostics, suggest_static_client_ip
from ui.animations import AnimationHandle, animate_float
from ui.theme import APP_TITLE, COLORS, FONTS, ICONS, RGBA
from ui.widgets import StandaloneGlassButton, make_round_rect_png


class InfoDiagnosticsModal:
    """Ortada açılan, Esc/Kapat ile kapanan, kaydırılabilir cam (i) rehber ve tanılama paneli."""

    TAG = "info_modal"

    def __init__(self, canvas: tk.Canvas, root: tk.Tk, engine, get_hotspot_fn, on_copy_fn, on_ui_call, on_visibility_change):
        self.canvas = canvas
        self.root = root
        self.engine = engine
        self.get_hotspot = get_hotspot_fn
        self.on_copy = on_copy_fn
        self.on_ui_call = on_ui_call
        self.on_visibility_change = on_visibility_change
        self._visible = False
        self._next_octet = 50
        self._suggested_ip = ""
        self._scrim_img: tk.PhotoImage | None = None
        self._panel_img: tk.PhotoImage | None = None
        self._anim = AnimationHandle(root)
        self._scrim_id: int | None = None
        self._panel_id: int | None = None
        self._win_id: int | None = None
        self._inner: tk.Frame | None = None
        self._scroll_canvas: tk.Canvas | None = None
        self._diag_box: tk.Frame | None = None
        self._btn_diag: StandaloneGlassButton | None = None
        self._lbl_ip_val: tk.Label | None = None
        self._build_container()

    def _build_container(self):
        self.wrapper = tk.Frame(self.canvas, bg=COLORS["bg_surface"])
        hdr = tk.Frame(self.wrapper, bg=COLORS["bg_surface"], padx=18, pady=12)
        hdr.pack(fill="x")
        StandaloneGlassButton(hdr, "Kapat", self.close, icon=ICONS["cancel"], height=32, padx=14, bg=COLORS["bg_surface"]).pack(side="right")
        tk.Label(hdr, text=ICONS["info"], font=FONTS["icon_md"], bg=COLORS["bg_surface"], fg=COLORS["accent"]).pack(side="left", padx=(0, 10))
        tk.Label(hdr, text=f"{APP_TITLE} — Kurulum ve Tanılama", font=FONTS["section"], bg=COLORS["bg_surface"], fg=COLORS["text"]).pack(side="left")

        tk.Frame(self.wrapper, bg=COLORS["border"], height=1).pack(fill="x", padx=16)

        body_wrap = tk.Frame(self.wrapper, bg=COLORS["bg_surface"])
        body_wrap.pack(fill="both", expand=True, padx=10, pady=8)

        self._scroll_canvas = tk.Canvas(body_wrap, bg=COLORS["bg_surface"], highlightthickness=0, bd=0)
        sb = ttk.Scrollbar(body_wrap, orient="vertical", command=self._scroll_canvas.yview, style="Dark.Vertical.TScrollbar")
        self._scroll_canvas.configure(yscrollcommand=sb.set)
        self._scroll_canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        self._inner = tk.Frame(self._scroll_canvas, bg=COLORS["bg_surface"], padx=12, pady=8)
        self._inner_win = self._scroll_canvas.create_window((0, 0), window=self._inner, anchor="nw")
        self._inner.bind("<Configure>", lambda _e: self._scroll_canvas.configure(scrollregion=self._scroll_canvas.bbox("all")))
        self._scroll_canvas.bind("<Configure>", lambda e: self._scroll_canvas.itemconfigure(self._inner_win, width=max(300, e.width - 4)))
        self._scroll_canvas.bind("<MouseWheel>", self._on_mousewheel)

    def _on_mousewheel(self, evt):
        if self._scroll_canvas:
            self._scroll_canvas.yview_scroll(int(-1 * (evt.delta / 120)), "units")

    def open(self, auto_diagnose: bool = False):
        """Dinamik değerlerle içeriği oluşturup ortada yumuşak geçişle açar."""
        self._visible = True
        self.on_visibility_change(True)
        self._populate_content()
        self.layout(max(900, self.canvas.winfo_width()), max(600, self.canvas.winfo_height()))
        self.wrapper.tkraise()
        self.root.bind("<Escape>", lambda _e: self.close())
        self._scroll_canvas.yview_moveto(0.0)

        w, h = max(900, self.canvas.winfo_width()), max(600, self.canvas.winfo_height())
        mw, mh = min(780, w - 80), min(620, h - 64)
        cx, cy = (w - mw) // 2, (h - mh) // 2

        def _slide(t: float):
            dy = int(round(14 * (1.0 - t)))
            if self._panel_id:
                self.canvas.coords(self._panel_id, cx, cy + dy)
            if self._win_id:
                self.canvas.coords(self._win_id, cx + 8, cy + 8 + dy)

        animate_float(self.root, 0.0, 1.0, _slide, duration_ms=170, handle=self._anim)
        if auto_diagnose:
            self.run_diagnostics_async()

    def close(self):
        if not self._visible:
            return
        self._visible = False
        self.root.unbind("<Escape>")
        self.canvas.itemconfigure(self.TAG, state="hidden")
        self.on_visibility_change(False)

    def layout(self, w: int, h: int):
        if not self._visible:
            return
        mw, mh = min(780, max(540, w - 80)), min(640, max(440, h - 70))
        cx, cy = (w - mw) // 2, (h - mh) // 2
        self._scrim_img = make_round_rect_png(w, h, 1, RGBA["scrim_fill"])
        self._panel_img = make_round_rect_png(mw, mh, 14, RGBA["modal_fill"], RGBA["modal_border"])

        if self._scrim_id is None:
            self._scrim_id = self.canvas.create_image(0, 0, image=self._scrim_img, anchor="nw", tags=(self.TAG, "modal_scrim"))
            self._panel_id = self.canvas.create_image(cx, cy, image=self._panel_img, anchor="nw", tags=(self.TAG,))
            self._win_id = self.canvas.create_window(cx + 8, cy + 8, window=self.wrapper, anchor="nw", width=mw - 16, height=mh - 16, tags=(self.TAG,))
            self.canvas.tag_bind("modal_scrim", "<Button-1>", lambda _e: self.close())
        else:
            self.canvas.coords(self._scrim_id, 0, 0)
            self.canvas.itemconfigure(self._scrim_id, image=self._scrim_img, state="normal")
            self.canvas.coords(self._panel_id, cx, cy)
            self.canvas.itemconfigure(self._panel_id, image=self._panel_img, state="normal")
            self.canvas.coords(self._win_id, cx + 8, cy + 8)
            self.canvas.itemconfigure(self._win_id, width=mw - 16, height=mh - 16, state="normal")
        self.canvas.tag_raise(self.TAG)

    def _populate_content(self):
        for child in self._inner.winfo_children():
            child.destroy()

        hs = self.get_hotspot()
        hs_ip = hs.get("ip") or "192.168.137.1"
        hs_subnet = hs.get("subnet") or "192.168.137.0/24"
        hp, sp = self.engine.http_port, self.engine.socks_port

        self._build_diagnostics_section()

        self._add_section(
            "a) Quantum Proxy ne işe yarar?",
            "Telefondan aldığın interneti bu bilgisayar üzerinden tablete veya diğer cihazlara yerel bir ara sunucu (proxy) ile paylaşır. Bağlı cihazları izleyebilir, reklamları engelleyebilir, cihazlara hız sınırı koyabilir veya erişimi kesebilirsin.",
        )
        self._add_section(
            "b) Nasıl çalışır?",
            "Telefon (USB bağlantı paylaşımı veya telefonun hotspot'u) -> Bu bilgisayar -> Bilgisayarın Mobil etkin noktası -> Tablet.\nÖnce bilgisayara telefonla internet ver, sonra Windows'ta Ayarlar > Ağ ve internet > Mobil etkin nokta'yı aç ve tableti bu hotspot'a bağla.",
        )
        self._add_section(
            "c) Ana makine nedir?",
            f"Proxy'nin çalıştığı BU BİLGİSAYARIN hotspot adresidir ({hs_ip}). Tabletin kendi IP adresi değildir. Tablet Quantum Proxy sunucusuna bu adresten ulaşır.",
        )
        self._add_section(
            "d) Port nedir?",
            f"Aynı adresteki kapı numarasıdır. Tablet Wi-Fi proxy ayarına {hp} yazılır (HTTP proxy). {sp} portu SOCKS5'tir; Android Wi-Fi proxy ekranına yazılmaz, yalnızca SOCKS5 destekleyen uygulamalar içindir.",
        )
        self._add_section(
            "e) Tablete proxy ayarı",
            f"Android: Ayarlar > Wi-Fi > hotspot ağının ayrıntıları > Gelişmiş > Proxy: Manuel > Proxy ana makine adı: {hs_ip}, Proxy bağlantı noktası: {hp}, 'Atlatma' boş.\n"
            f"iPad: Ayarlar > Wi-Fi > ağın (i) simgesi > Proxy'yi Yapılandır > Manuel > Sunucu: {hs_ip}, Bağlantı noktası: {hp}.\n"
            "Kimlik doğrulama açıksa kullanıcı adı ve şifre de girilir.",
        )
        self._build_manual_ip_section(hs_ip, hs_subnet)
        self._add_section(
            "g) Çalışmıyorsa kontrol listesi",
            "• Quantum Proxy 'Çalışıyor' durumunda mı?\n"
            "• Mobil etkin nokta 'Açık' mı? (Bilgisayar internete bağlı değilse Windows hotspot'u açmaz.)\n"
            "• Tablet bu bilgisayarın hotspot ağına bağlı mı?\n"
            f"• Ana makine ({hs_ip}) ve Port ({hp}) doğru yazıldı mı?\n"
            "• Ayarlar > Windows bölümünden Güvenlik Duvarı kuralı eklendi mi?\n"
            "• 'Yeni cihazlara izin ver' kapalıysa cihaz Cihazlar sayfasında 'Onay bekliyor' durumunda mı?",
        )

    def _build_diagnostics_section(self):
        card = tk.Frame(self._inner, bg=COLORS["bg_card_solid"], padx=14, pady=12, highlightbackground=COLORS["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, 12))
        top = tk.Frame(card, bg=COLORS["bg_card_solid"])
        top.pack(fill="x")
        tk.Label(top, text="Bağlantı Tanılama", font=FONTS["subtitle"], bg=COLORS["bg_card_solid"], fg=COLORS["accent"]).pack(side="left")
        self._btn_diag = StandaloneGlassButton(
            top, "Bağlantı Tanılama", self.run_diagnostics_async,
            icon=ICONS["diag"], variant="primary", height=32, padx=14, bg=COLORS["bg_card_solid"],
        )
        self._btn_diag.pack(side="right")

        self._diag_box = tk.Frame(card, bg=COLORS["bg_card_solid"])
        self._diag_box.pack(fill="x", pady=(8, 0))
        tk.Label(
            self._diag_box,
            text="Hotspot, VPN, proxy portları, güvenlik duvarı ve bağlı cihazları tek tıkla kontrol etmek için düğmeye basın.",
            font=FONTS["small"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"], justify="left", wraplength=660, anchor="w",
        ).pack(fill="x")

    def run_diagnostics_async(self):
        if self._btn_diag and self._btn_diag.winfo_exists():
            self._btn_diag.set_busy(True, "Denetleniyor...")
        if self._diag_box:
            for c in self._diag_box.winfo_children():
                c.destroy()
            tk.Label(self._diag_box, text="Bağlantı denetleniyor...", font=FONTS["small"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"], anchor="w").pack(fill="x")

        def worker():
            res = run_diagnostics(self.engine, self.get_hotspot())
            self.on_ui_call(lambda: self._render_diag_result(res))

        threading.Thread(target=worker, daemon=True).start()

    def _render_diag_result(self, res: dict):
        if self._btn_diag and self._btn_diag.winfo_exists():
            self._btn_diag.set_busy(False, flash_done=True)
        if not self._diag_box or not self._diag_box.winfo_exists():
            return
        for c in self._diag_box.winfo_children():
            c.destroy()
        for ok, msg in res["steps"]:
            row = tk.Frame(self._diag_box, bg=COLORS["bg_card_solid"])
            row.pack(fill="x", pady=2)
            tk.Label(row, text=ICONS["check"] if ok else ICONS["cancel"], font=FONTS["icon_sm"], bg=COLORS["bg_card_solid"], fg=COLORS["accent"] if ok else COLORS["danger"]).pack(side="left", padx=(0, 8))
            tk.Label(row, text=msg, font=FONTS["small"], bg=COLORS["bg_card_solid"], fg=COLORS["text"], justify="left", wraplength=620, anchor="w").pack(side="left", fill="x")
        tk.Label(
            self._diag_box, text=res["next_step"], font=FONTS["body_bold"], bg=COLORS["bg_card_solid"],
            fg=COLORS["warning"], justify="left", wraplength=660, anchor="w", pady=6,
        ).pack(fill="x", pady=(6, 0))

    def _build_manual_ip_section(self, hs_ip: str, hs_subnet: str):
        card = tk.Frame(self._inner, bg=COLORS["bg_card_solid"], padx=14, pady=12, highlightbackground=COLORS["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, 12))
        tk.Label(card, text="f) VPN açıkken / otomatik adres alamıyorsa (manuel ağ ayarı)", font=FONTS["subtitle"], bg=COLORS["bg_card_solid"], fg=COLORS["text"], anchor="w").pack(fill="x")
        tk.Label(
            card,
            text="VPN açıkken Windows hotspot'u bazen tabletlere otomatik adres vermez veya yanlış ağ geçidi verir. Bu durumda tablette hotspot ağının IP ayarlarını elle gir:",
            font=FONTS["small"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"], justify="left", wraplength=660, anchor="w",
        ).pack(fill="x", pady=(4, 10))

        self._compute_next_ip(hs_subnet)
        self._lbl_ip_val = self._add_copy_row(card, "Cihaz IP önerisi:", self._suggested_ip, dynamic=True)
        StandaloneGlassButton(
            card, "Başka cihaz için yeni öneri", lambda: self._cycle_ip(hs_subnet),
            icon=ICONS["refresh"], variant="accent", height=30, padx=12, bg=COLORS["bg_card_solid"],
        ).pack(anchor="w", pady=(2, 8))

        self._add_copy_row(card, "Ağ geçidi / Yönlendirici:", hs_ip)
        self._add_copy_row(card, "Ağ öneki / Alt ağ maskesi:", "24  (iPad: 255.255.255.0)", copy_val="255.255.255.0")
        self._add_copy_row(card, "DNS:", hs_ip)

        tk.Label(
            card,
            text="Android: Ayarlar > Wi-Fi > hotspot ağı > Gelişmiş > IP ayarları: Statik.\n"
                 "iPad: Wi-Fi (i) > IP'yi Yapılandır > Manuel. SONRA madde (e)'deki proxy ayarını gir.\n"
                 "Not: Tablet 'internet yok' uyarısı verebilir; Wi-Fi'de kalmasını onayla, proxy üzerinden çalışır.",
            font=FONTS["small"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"], justify="left", wraplength=660, anchor="w",
        ).pack(fill="x", pady=(8, 0))

    def _compute_next_ip(self, hs_subnet: str):
        busy = {d["ip"] for d in self.engine.stats.get_device_snapshots()}
        hs = self.get_hotspot()
        if hs.get("ip"):
            busy.add(hs["ip"])
        ip, nxt = suggest_static_client_ip(hs_subnet, busy, start_host=self._next_octet)
        self._suggested_ip = ip
        self._next_octet = nxt

    def _cycle_ip(self, hs_subnet: str):
        self._compute_next_ip(hs_subnet)
        if self._lbl_ip_val and self._lbl_ip_val.winfo_exists():
            self._lbl_ip_val.configure(text=self._suggested_ip)

    def _add_copy_row(self, parent, label: str, value: str, copy_val: str | None = None, dynamic: bool = False) -> tk.Label:
        row = tk.Frame(parent, bg=COLORS["bg_card_solid"])
        row.pack(fill="x", pady=3)
        tk.Label(row, text=label, font=FONTS["small_bold"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"]).pack(side="left", padx=(0, 10))
        val_lbl = tk.Label(row, text=value, font=FONTS["mono"], bg=COLORS["bg_card_solid"], fg=COLORS["accent"])
        val_lbl.pack(side="left")

        def _do_copy():
            self.on_copy(self._suggested_ip if dynamic else (copy_val or value))

        StandaloneGlassButton(row, "Kopyala", _do_copy, icon=ICONS["copy"], height=28, padx=10, bg=COLORS["bg_card_solid"]).pack(side="right")
        return val_lbl

    def _add_section(self, title: str, body: str):
        card = tk.Frame(self._inner, bg=COLORS["bg_card_solid"], padx=14, pady=12, highlightbackground=COLORS["border"], highlightthickness=1)
        card.pack(fill="x", pady=(0, 10))
        tk.Label(card, text=title, font=FONTS["subtitle"], bg=COLORS["bg_card_solid"], fg=COLORS["text"], anchor="w").pack(fill="x")
        tk.Label(card, text=body, font=FONTS["small"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"], justify="left", wraplength=660, anchor="w").pack(fill="x", pady=(4, 0))
