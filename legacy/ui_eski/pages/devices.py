# -*- coding: utf-8 -*-
"""Cihazlar sayfası: kart/tablo hibrit cihaz satırları, marka tahmini, hız rozeti, reklam muafiyeti ve anlık geri bildirim."""

import tkinter as tk

from core.stats import format_bytes
from ui.theme import COLORS, FONTS, ICONS
from ui.widgets import (
    DarkScrollFrame,
    StandaloneGlassButton,
    StandaloneToggle,
    ValidatedInput,
    make_pill_badge,
)

_DEVICE_ICONS = {
    "phone": ICONS["phone"],
    "tablet": ICONS["tablet"],
    "pc": ICONS["pc"],
    "unknown": ICONS["devices"],
}

_STATUS_BADGE = {
    "Onaylı": ("Aktif", COLORS["accent"], (53, 186, 219, 44)),
    "Onay bekliyor": ("Onay bekliyor", COLORS["warning"], (245, 176, 65, 48)),
    "Engelli": ("Engelli", COLORS["danger"], (240, 90, 110, 48)),
}


class DevicesPage:
    """Bağlı cihazları modern kart satırları, durum/sınır rozetleri ve ayrıntı şeridiyle yönetir."""

    TAG = "page_devices"

    def __init__(self, canvas: tk.Canvas, engine, on_blocked_changed, on_open_diagnostics, on_toast):
        self.canvas = canvas
        self.engine = engine
        self.on_blocked_changed = on_blocked_changed
        self.on_open_diagnostics = on_open_diagnostics
        self.on_toast = on_toast
        self._visible = False
        self._selected_ip: str | None = None
        self._last_sig = None
        self._row_widgets: dict[str, dict] = {}
        self._inline_editor_mode: str | None = None
        self._win_id: int | None = None
        self._build_ui()

    def _build_ui(self):
        bg = COLORS["bg_surface"]
        self.wrapper = tk.Frame(self.canvas, bg=bg)

        # Üst başlık + sayaç rozeti
        hdr = tk.Frame(self.wrapper, bg=bg)
        hdr.pack(fill="x", padx=14, pady=(12, 6))
        tk.Label(hdr, text="Bağlı Cihazlar", font=FONTS["section"], bg=bg, fg=COLORS["text"]).pack(side="left")
        self.lbl_count = tk.Label(hdr, text="0 cihaz", font=FONTS["small_bold"], bg=COLORS["bg_surface_alt"], fg=COLORS["accent"], padx=10, pady=3)
        self.lbl_count.pack(side="left", padx=(10, 0))

        # Eylem araç çubuğu (iki satıra sığabilen duyarlı düzen)
        self.toolbar = tk.Frame(self.wrapper, bg=bg)
        self.toolbar.pack(fill="x", padx=14, pady=(0, 8))
        self.btn_approve = StandaloneGlassButton(self.toolbar, "İzin Ver", self._approve, icon=ICONS["check"], variant="accent", height=32, padx=12, bg=bg)
        self.btn_block = StandaloneGlassButton(self.toolbar, "Engelle", self._block, icon=ICONS["blocked"], variant="danger", height=32, padx=12, bg=bg)
        self.btn_unblock = StandaloneGlassButton(self.toolbar, "Engeli Kaldır", self._unblock, icon=ICONS["check"], variant="default", height=32, padx=12, bg=bg)
        self.btn_limit = StandaloneGlassButton(self.toolbar, "Hız Sınırı", lambda: self._open_inline_editor("limit"), icon=ICONS["speed"], variant="default", height=32, padx=12, bg=bg)
        self.btn_rename = StandaloneGlassButton(self.toolbar, "Yeniden Adlandır", lambda: self._open_inline_editor("rename"), icon=ICONS["rename"], variant="default", height=32, padx=12, bg=bg)
        self._action_btns = [self.btn_approve, self.btn_block, self.btn_unblock, self.btn_limit, self.btn_rename]
        for idx, b in enumerate(self._action_btns):
            b.grid(row=0, column=idx, padx=(0, 8), pady=2, sticky="w")
            b.set_enabled(False)

        # Satır içi doğrulamalı düzenleyici (Hız Sınırı / Yeniden Adlandır — pencere açmadan anında!)
        self.editor_bar = tk.Frame(self.wrapper, bg=COLORS["bg_card_solid"], padx=14, pady=10, highlightbackground=COLORS["border_bright"], highlightthickness=1)
        self.lbl_edit_title = tk.Label(self.editor_bar, text="", font=FONTS["small_bold"], bg=COLORS["bg_card_solid"], fg=COLORS["accent"])
        self.lbl_edit_title.pack(side="left", padx=(0, 10))
        self.edit_var = tk.StringVar()
        self.edit_input = ValidatedInput(self.editor_bar, self.edit_var, width=210, height=34, bg=COLORS["bg_card_solid"], on_enter=self._commit_inline_editor)
        self.edit_input.pack(side="left", padx=(0, 10))
        StandaloneGlassButton(self.editor_bar, "Uygula", self._commit_inline_editor, icon=ICONS["check"], variant="primary", height=32, padx=14, bg=COLORS["bg_card_solid"]).pack(side="left", padx=(0, 6))
        StandaloneGlassButton(self.editor_bar, "İptal", self._close_inline_editor, icon=ICONS["cancel"], variant="default", height=32, padx=10, bg=COLORS["bg_card_solid"]).pack(side="left")

        # Sütun başlık şeridi
        self.col_hdr = tk.Frame(self.wrapper, bg=COLORS["bg_surface_alt"], padx=14, pady=7)
        self.col_hdr.pack(fill="x", padx=14, pady=(0, 6))
        tk.Label(self.col_hdr, text="Cihaz", font=FONTS["small_bold"], bg=COLORS["bg_surface_alt"], fg=COLORS["text_sec"], anchor="w").pack(side="left", fill="x", expand=True)
        tk.Label(self.col_hdr, text="Durum", font=FONTS["small_bold"], bg=COLORS["bg_surface_alt"], fg=COLORS["text_sec"], width=15, anchor="center").pack(side="left", padx=6)
        tk.Label(self.col_hdr, text="Anlık Hız", font=FONTS["small_bold"], bg=COLORS["bg_surface_alt"], fg=COLORS["text_sec"], width=12, anchor="e").pack(side="left", padx=6)
        tk.Label(self.col_hdr, text="Toplam Veri", font=FONTS["small_bold"], bg=COLORS["bg_surface_alt"], fg=COLORS["text_sec"], width=12, anchor="e").pack(side="left", padx=(6, 4))

        # Alt ayrıntı şeridi + cihaz bazlı Reklam Engelleyici muafiyet anahtarı (önce bottom pack — asla gizlenmez)
        self.detail_bar = tk.Frame(self.wrapper, bg=COLORS["bg_card_solid"], padx=14, pady=8, highlightbackground=COLORS["border"], highlightthickness=1)
        self.detail_bar.pack(side="bottom", fill="x", padx=14, pady=(0, 10))
        self.exempt_wrap = tk.Frame(self.detail_bar, bg=COLORS["bg_card_solid"])
        tk.Label(self.exempt_wrap, text="Reklam engelleyiciyi kapat", font=FONTS["small"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"]).pack(side="left", padx=(0, 8))
        self.var_exempt = tk.BooleanVar(value=False)
        self.tog_exempt = StandaloneToggle(self.exempt_wrap, self.var_exempt, self._toggle_exempt, bg=COLORS["bg_card_solid"], width=44, height=24)
        self.tog_exempt.pack(side="left")

        self.lbl_detail = tk.Label(self.detail_bar, text="Ayrıntı ve reklam muafiyeti için bir cihaz seçin.", font=FONTS["small"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"], anchor="w")
        self.lbl_detail.pack(side="left", fill="x", expand=True)

        # Kart listesi (DarkScrollFrame)
        self.scroll = DarkScrollFrame(self.wrapper, bg=bg)
        self.scroll.pack(fill="both", expand=True, padx=14, pady=(0, 6))

        # Boş durum kartı (siyah kutu yerine modern ikon + metin + tanılama düğmesi)
        self.empty_box = tk.Frame(self.scroll.inner, bg=COLORS["bg_card_solid"], padx=26, pady=34, highlightbackground=COLORS["border"], highlightthickness=1)
        tk.Label(self.empty_box, text=ICONS["devices"], font=(FONTS["family_icon"], 30), bg=COLORS["bg_card_solid"], fg=COLORS["accent"]).pack(pady=(0, 10))
        tk.Label(self.empty_box, text="Henüz bağlı cihaz yok", font=FONTS["subtitle"], bg=COLORS["bg_card_solid"], fg=COLORS["text"]).pack()
        tk.Label(
            self.empty_box,
            text="Tabletin Wi-Fi'sini bu bilgisayarın hotspot'una bağla ve proxy ayarını gir.\nNasıl yapılacağı için soldaki (i) simgesine tıkla.",
            font=FONTS["body"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"], justify="center", wraplength=480,
        ).pack(pady=(6, 14))
        StandaloneGlassButton(
            self.empty_box, "Bağlantı Tanılama", self.on_open_diagnostics,
            icon=ICONS["diag"], variant="primary", height=36, padx=18, bg=COLORS["bg_card_solid"],
        ).pack()

    def layout(self, x: int, y: int, w: int, h: int, dy: int = 0):
        px, py = x + 6, y + 6 + dy
        pw, ph = max(360, w - 12), max(240, h - 12)
        if self._win_id is None:
            self._win_id = self.canvas.create_window(px, py, window=self.wrapper, anchor="nw", width=pw, height=ph, tags=(self.TAG,))
        else:
            self.canvas.coords(self._win_id, px, py)
            self.canvas.itemconfigure(self._win_id, width=pw, height=ph, state="normal" if self._visible else "hidden")
        self._reflow_toolbar(pw)

    def _reflow_toolbar(self, width: int):
        """Dar pencerede (1000x680) düğmelerin sağdan kırpılmaması için yalnızca grid ile 1 veya 2 satıra dizer."""
        compact = width < 670
        for b in self._action_btns:
            b.grid_forget()
        if compact:
            for idx, b in enumerate(self._action_btns):
                b.grid(row=idx // 3, column=idx % 3, padx=(0, 8), pady=2, sticky="w")
        else:
            for idx, b in enumerate(self._action_btns):
                b.grid(row=0, column=idx, padx=(0, 8), pady=2, sticky="w")

    def set_visible(self, visible: bool):
        self._visible = visible
        if self._win_id is not None:
            self.canvas.itemconfigure(self._win_id, state="normal" if visible else "hidden")
        if visible:
            self.refresh_live(force=True)

    def set_fade(self, alpha: float):
        pass

    def _get_selected_device(self) -> dict | None:
        if not self._selected_ip:
            return None
        for d in self.engine.stats.get_device_snapshots():
            if d["ip"] == self._selected_ip:
                return d
        return None

    def _select_ip(self, ip: str):
        self._selected_ip = ip
        self._close_inline_editor()
        self.refresh_live(force=True)

    def _sync_selection_controls(self, dev: dict | None):
        has = dev is not None
        for b in self._action_btns:
            b.set_enabled(has)
        if not dev:
            self.lbl_detail.configure(text="Ayrıntı ve reklam muafiyeti için bir cihaz seçin.", fg=COLORS["text_sec"])
            self.exempt_wrap.pack_forget()
            return
        self.btn_approve.set_enabled(dev["status"] != "Onaylı")
        self.btn_block.set_enabled(dev["status"] != "Engelli")
        self.btn_unblock.set_enabled(dev["status"] == "Engelli")

        self.lbl_detail.configure(
            text=f"{dev['ip']}  •  {dev['active_conns']} bağlantı  •  Son {dev['last_seen'] or '-'}",
            fg=COLORS["text_sec"],
        )
        exempt = self.engine.access.is_device_exempt(dev["ip"], dev.get("mac", ""))
        self.var_exempt.set(exempt)
        self.tog_exempt.sync(animate=False)
        if not self.exempt_wrap.winfo_ismapped():
            self.exempt_wrap.pack(side="right", padx=(10, 0), before=self.lbl_detail)

    def refresh_live(self, force: bool = False):
        snaps = sorted(
            self.engine.stats.get_device_snapshots(),
            key=lambda d: (d["status"] == "Engelli", d["status"] != "Onay bekliyor", -d["active_conns"], d["ip"]),
        )
        self.lbl_count.configure(text=f"{len(snaps)} cihaz")

        sig = (
            self._selected_ip,
            tuple(
                (
                    d["ip"], d["primary_name"], d["estimated_label"], d["status"], d["device_type"],
                    round(d["speed_mbps"], 2), d["rx_bytes"] + d["tx_bytes"],
                    self.engine.limiter.get_device_limit(d["ip"]),
                    self.engine.access.is_device_exempt(d["ip"], d.get("mac", "")),
                    d["active_conns"], d["last_seen"],
                )
                for d in snaps
            ),
        )
        if not force and sig == self._last_sig:
            return
        self._last_sig = sig

        for child in list(self.scroll.inner.winfo_children()):
            if child is not self.empty_box:
                child.destroy()
        self._row_widgets.clear()

        if not snaps:
            self._selected_ip = None
            self.empty_box.pack(fill="x", pady=14, padx=2)
            self._sync_selection_controls(None)
            return

        self.empty_box.pack_forget()
        if self._selected_ip and not any(d["ip"] == self._selected_ip for d in snaps):
            self._selected_ip = None

        selected_dev = None
        for d in snaps:
            if d["ip"] == self._selected_ip:
                selected_dev = d
            self._create_device_card(d)
        self._sync_selection_controls(selected_dev)

    def _create_device_card(self, dev: dict):
        ip = dev["ip"]
        is_sel = ip == self._selected_ip
        is_blk = dev["status"] == "Engelli"
        row_bg = COLORS["bg_selected_row"] if is_sel else COLORS["bg_row"]
        border_col = COLORS["accent"] if is_sel else COLORS["border"]

        outer = tk.Frame(self.scroll.inner, bg=row_bg, highlightbackground=border_col, highlightthickness=1, cursor="hand2")
        outer.pack(fill="x", pady=(0, 6))

        # Sol seçim vurgu çubuğu
        bar = tk.Frame(outer, bg=COLORS["accent"] if is_sel else row_bg, width=4)
        bar.pack(side="left", fill="y")

        body = tk.Frame(outer, bg=row_bg, padx=12, pady=10)
        body.pack(side="left", fill="both", expand=True)

        # Cihaz ikonu
        ico_char = _DEVICE_ICONS.get(dev["device_type"], ICONS["devices"])
        ico_col = COLORS["text_dim"] if is_blk else (COLORS["accent"] if is_sel else COLORS["text_sec"])
        lbl_ico = tk.Label(body, text=ico_char, font=FONTS["icon_lg"], bg=row_bg, fg=ico_col, width=2)
        lbl_ico.pack(side="left", padx=(0, 10))

        # Ad + tahmini marka alt metni + sınır/muafiyet rozetleri
        name_col = tk.Frame(body, bg=row_bg)
        name_col.pack(side="left", fill="x", expand=True)

        top_line = tk.Frame(name_col, bg=row_bg)
        top_line.pack(fill="x", anchor="w")
        fg_main = COLORS["text_dim"] if is_blk else COLORS["text"]
        tk.Label(top_line, text=dev["primary_name"], font=FONTS["body_bold"], bg=row_bg, fg=fg_main, anchor="w").pack(side="left")

        lim = self.engine.limiter.get_device_limit(ip)
        if lim > 0:
            lim_txt = f"{lim:g} Mbps sınır"
            make_pill_badge(top_line, lim_txt, "#D6C9FF", (123, 91, 224, 62), bg_parent=row_bg).pack(side="left", padx=(8, 0))
        if self.engine.access.is_device_exempt(ip, dev.get("mac", "")):
            make_pill_badge(top_line, "Reklam Muaf", COLORS["warning"], (245, 176, 65, 48), bg_parent=row_bg).pack(side="left", padx=(8, 0))

        if dev.get("is_estimated") and dev.get("estimated_label"):
            tk.Label(name_col, text=dev["estimated_label"], font=FONTS["small"], bg=row_bg, fg=COLORS["text_dim"], anchor="w").pack(anchor="w")

        # Durum rozeti
        st_lbl, st_fg, st_rgba = _STATUS_BADGE.get(dev["status"], (dev["status"], COLORS["text_sec"], (120, 150, 255, 36)))
        st_wrap = tk.Frame(body, bg=row_bg, width=124)
        st_wrap.pack(side="left", padx=6)
        make_pill_badge(st_wrap, st_lbl, st_fg, st_rgba, bg_parent=row_bg).pack(anchor="center")

        # Anlık hız ve toplam veri
        spd_lbl = tk.Label(body, text=f"{dev['speed_mbps']:.2f} Mbps", font=FONTS["body"], bg=row_bg, fg=COLORS["text_dim"] if is_blk else COLORS["text"], width=12, anchor="e")
        spd_lbl.pack(side="left", padx=6)
        tot_lbl = tk.Label(body, text=format_bytes(dev["rx_bytes"] + dev["tx_bytes"]), font=FONTS["body"], bg=row_bg, fg=COLORS["text_sec"], width=12, anchor="e")
        tot_lbl.pack(side="left", padx=(6, 0))

        # Hover ve tıklama bağlamaları
        self._bind_card_events(outer, ip, is_sel)

    def _bind_card_events(self, widget, ip: str, is_sel: bool):
        def _set_bg(w, color: str):
            try:
                if isinstance(w, (tk.Frame, tk.Label, tk.Canvas)) and not hasattr(w, "_pill_img"):
                    w.configure(bg=color)
            except Exception:
                pass
            for ch in w.winfo_children():
                _set_bg(ch, color)

        def _enter(_e):
            if not is_sel:
                _set_bg(widget, COLORS["bg_hover_row"])

        def _leave(_e):
            if not is_sel:
                _set_bg(widget, COLORS["bg_row"])

        def _bind_rec(w):
            w.bind("<Button-1>", lambda _e, target=ip: self._select_ip(target))
            w.bind("<Enter>", _enter)
            w.bind("<Leave>", _leave)
            for ch in w.winfo_children():
                _bind_rec(ch)

        _bind_rec(widget)

    # -------------------------------------------------------------------------
    # ANLIK GERİ BİLDİRİMLİ CİHAZ İŞLEMLERİ
    # -------------------------------------------------------------------------
    def _approve(self):
        if not self._selected_ip:
            return
        ip = self._selected_ip
        self.engine.approve_ip(ip)
        self.on_blocked_changed()
        self.refresh_live(force=True)
        self.on_toast("Cihaza erişim izni verildi.", "success")

    def _block(self):
        if not self._selected_ip:
            return
        ip = self._selected_ip
        self.engine.block_ip(ip)
        self.on_blocked_changed()
        self.refresh_live(force=True)

        def _undo():
            self.engine.unblock_ip(ip)
            self.on_blocked_changed()
            self.refresh_live(force=True)
            self.on_toast("Cihaz engeli geri alındı.", "info")

        self.on_toast("Cihaz engellendi.", "warning", undo_callback=_undo)

    def _unblock(self):
        if not self._selected_ip:
            return
        ip = self._selected_ip
        self.engine.unblock_ip(ip)
        self.on_blocked_changed()
        self.refresh_live(force=True)
        self.on_toast("Cihaz engeli kaldırıldı.", "success")

    def _toggle_exempt(self):
        dev = self._get_selected_device()
        if not dev:
            return
        exempt = self.var_exempt.get()
        self.engine.access.set_device_exempt(dev["ip"], exempt, dev.get("mac", ""))
        self.refresh_live(force=True)
        msg = "Bu cihaz için reklam engelleyici kapatıldı." if exempt else "Bu cihaz için reklam engelleyici tekrar açıldı."
        self.on_toast(msg, "info" if exempt else "success")

    def _open_inline_editor(self, mode: str):
        dev = self._get_selected_device()
        if not dev:
            return
        self._inline_editor_mode = mode
        self.edit_input.clear_error()
        if mode == "limit":
            cur = self.engine.limiter.get_device_limit(dev["ip"])
            self.lbl_edit_title.configure(text=f"Hız Sınırı ({dev['primary_name']}) — Mbps (0 = sınırsız):")
            self.edit_input.set_value("" if cur <= 0 else f"{cur:g}")
        else:
            self.lbl_edit_title.configure(text=f"Cihazı Yeniden Adlandır ({dev['ip']}):")
            self.edit_input.set_value(dev["primary_name"] if not dev["is_estimated"] else "")
        self.editor_bar.pack(fill="x", padx=14, pady=(0, 8), before=self.col_hdr)
        self.edit_input.entry.focus_set()

    def _close_inline_editor(self):
        self._inline_editor_mode = None
        self.edit_input.clear_error()
        self.editor_bar.pack_forget()

    def _commit_inline_editor(self):
        dev = self._get_selected_device()
        if not dev or not self._inline_editor_mode:
            return
        val = self.edit_input.get_clean()
        if self._inline_editor_mode == "limit":
            try:
                mbps = 0.0 if not val else float(val.replace(",", "."))
                if mbps < 0 or mbps > 10000:
                    raise ValueError()
            except ValueError:
                self.edit_input.set_error("0 ile 10000 arasında geçerli bir Mbps değeri girin.")
                return
            self.engine.limiter.set_device_limit(dev["ip"], mbps)
            self.engine.save_settings()
            self._close_inline_editor()
            self.refresh_live(force=True)
            msg = f"Hız sınırı {mbps:g} Mbps olarak uygulandı." if mbps > 0 else "Cihaz hız sınırı kaldırıldı."
            self.on_toast(msg, "success")
        else:
            self.engine.rename_device(dev["ip"], val)
            self._close_inline_editor()
            self.refresh_live(force=True)
            self.on_toast("Cihaz adı kaydedildi." if val else "Özel cihaz adı sıfırlandı.", "success")
