# -*- coding: utf-8 -*-
"""Engelli IP'ler sayfası: arama, IP engelleme çubuğu, kart satırları (ad, IP, tarih, Engeli Kaldır) ve boş durum."""

import ipaddress
import tkinter as tk

from ui.theme import COLORS, FONTS, ICONS
from ui.widgets import DarkScrollFrame, StandaloneGlassButton, ValidatedInput


class BlockedPage:
    """Engelli cihaz/IP adreslerini modern kart listesi ve 'Geri al' destekli bildirimlerle yönetir."""

    TAG = "page_blocked"

    def __init__(self, canvas: tk.Canvas, engine, on_devices_changed, on_toast):
        self.canvas = canvas
        self.engine = engine
        self.on_devices_changed = on_devices_changed
        self.on_toast = on_toast
        self._visible = False
        self._win_id: int | None = None
        self._add_open = False
        self._build_ui()

    def _build_ui(self):
        bg = COLORS["bg_surface"]
        self.wrapper = tk.Frame(self.canvas, bg=bg)

        # Üst başlık + arama + "IP Engelle" düğmesi
        hdr = tk.Frame(self.wrapper, bg=bg)
        hdr.pack(fill="x", padx=14, pady=(12, 8))
        tk.Label(hdr, text="Engelli IP'ler", font=FONTS["section"], bg=bg, fg=COLORS["text"]).pack(side="left")
        self.lbl_count = tk.Label(hdr, text="0 kayıt", font=FONTS["small_bold"], bg=COLORS["bg_surface_alt"], fg=COLORS["danger"], padx=10, pady=3)
        self.lbl_count.pack(side="left", padx=(10, 0))

        self.btn_toggle_add = StandaloneGlassButton(hdr, "IP Engelle", self._toggle_add_bar, icon=ICONS["add"], variant="danger", height=34, padx=14, bg=bg)
        self.btn_toggle_add.pack(side="right")

        # Arama kutusu
        search_row = tk.Frame(self.wrapper, bg=bg)
        search_row.pack(fill="x", padx=14, pady=(0, 8))
        self.var_search = tk.StringVar()
        self.inp_search = ValidatedInput(search_row, self.var_search, width=280, height=34, placeholder="IP veya cihaz adı ara...", bg=bg)
        self.inp_search.pack(side="left")
        self.var_search.trace_add("write", lambda *_: self.refresh())

        # Açılır IP Engelleme çubuğu (doğrulamalı)
        self.add_bar = tk.Frame(self.wrapper, bg=COLORS["bg_card_solid"], padx=14, pady=10, highlightbackground=COLORS["border_bright"], highlightthickness=1)
        tk.Label(self.add_bar, text="Engellenecek IPv4:", font=FONTS["small_bold"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"]).pack(side="left", padx=(0, 8))
        self.var_new_ip = tk.StringVar()
        self.inp_new_ip = ValidatedInput(self.add_bar, self.var_new_ip, width=180, height=34, placeholder="192.168.137.50", mono=True, bg=COLORS["bg_card_solid"], on_enter=self._commit_block_ip)
        self.inp_new_ip.pack(side="left", padx=(0, 10))
        StandaloneGlassButton(self.add_bar, "Engelle", self._commit_block_ip, icon=ICONS["blocked"], variant="danger", height=34, padx=14, bg=COLORS["bg_card_solid"]).pack(side="left", padx=(0, 6))
        StandaloneGlassButton(self.add_bar, "İptal", self._toggle_add_bar, icon=ICONS["cancel"], variant="default", height=34, padx=10, bg=COLORS["bg_card_solid"]).pack(side="left")

        # Kart listesi
        self.scroll = DarkScrollFrame(self.wrapper, bg=bg)
        self.scroll.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        self.refresh()

    def layout(self, x: int, y: int, w: int, h: int, dy: int = 0):
        px, py = x + 6, y + 6 + dy
        pw, ph = max(360, w - 12), max(240, h - 12)
        if self._win_id is None:
            self._win_id = self.canvas.create_window(px, py, window=self.wrapper, anchor="nw", width=pw, height=ph, tags=(self.TAG,))
        else:
            self.canvas.coords(self._win_id, px, py)
            self.canvas.itemconfigure(self._win_id, width=pw, height=ph, state="normal" if self._visible else "hidden")

    def set_visible(self, visible: bool):
        self._visible = visible
        if self._win_id is not None:
            self.canvas.itemconfigure(self._win_id, state="normal" if visible else "hidden")
        if visible:
            self.refresh()

    def set_fade(self, alpha: float):
        pass

    def _toggle_add_bar(self):
        self._add_open = not self._add_open
        self.inp_new_ip.clear_error()
        if self._add_open:
            self.inp_new_ip.set_value("")
            self.add_bar.pack(fill="x", padx=14, pady=(0, 8), before=self.scroll)
            self.inp_new_ip.entry.focus_set()
        else:
            self.add_bar.pack_forget()

    def _commit_block_ip(self):
        raw = self.inp_new_ip.get_clean()
        try:
            ip_obj = ipaddress.IPv4Address(raw)
        except ValueError:
            self.inp_new_ip.set_error("Geçerli bir IPv4 adresi girin (ör. 192.168.137.50).")
            return
        ip_str = str(ip_obj)
        self.engine.block_ip(ip_str)
        self._toggle_add_bar()
        self.refresh()
        self.on_devices_changed()
        self.on_toast(f"{ip_str} engellendi.", "warning", undo_callback=lambda: self._unblock(ip_str, silent_undo=True))

    def _unblock(self, ip: str, silent_undo: bool = False):
        self.engine.unblock_ip(ip)
        self.refresh()
        self.on_devices_changed()
        if silent_undo:
            self.on_toast(f"{ip} engeli geri alındı.", "info")
            return

        def _reblock():
            self.engine.block_ip(ip)
            self.refresh()
            self.on_devices_changed()
            self.on_toast(f"{ip} tekrar engellendi.", "warning")

        self.on_toast(f"{ip} engeli kaldırıldı.", "success", undo_callback=_reblock)

    def refresh(self):
        entries = self.engine.access.get_blocked_entries()
        self.lbl_count.configure(text=f"{len(entries)} kayıt")
        q = self.inp_search.get_clean().lower()
        filtered = [e for e in entries if not q or q in e["ip"].lower() or q in e["name"].lower()]

        for child in self.scroll.inner.winfo_children():
            child.destroy()

        if not entries:
            box = tk.Frame(self.scroll.inner, bg=COLORS["bg_card_solid"], padx=24, pady=36, highlightbackground=COLORS["border"], highlightthickness=1)
            box.pack(fill="x", pady=12)
            tk.Label(box, text=ICONS["blocked"], font=(FONTS["family_icon"], 28), bg=COLORS["bg_card_solid"], fg=COLORS["accent"]).pack(pady=(0, 8))
            tk.Label(box, text="Henüz engellenmiş cihaz yok", font=FONTS["subtitle"], bg=COLORS["bg_card_solid"], fg=COLORS["text"]).pack()
            tk.Label(
                box, text="Cihazlar ekranından bir cihaz seçip 'Engelle' diyebilir veya yukarıdaki 'IP Engelle' düğmesini kullanabilirsiniz.",
                font=FONTS["body"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"], justify="center", wraplength=460,
            ).pack(pady=(6, 14))
            StandaloneGlassButton(box, "IP Engelle", lambda: (not self._add_open) and self._toggle_add_bar(), icon=ICONS["add"], variant="danger", height=34, padx=16, bg=COLORS["bg_card_solid"]).pack()
            return

        if not filtered:
            tk.Label(self.scroll.inner, text="Aramanızla eşleşen engelli kayıt bulunamadı.", font=FONTS["body"], bg=COLORS["bg_surface"], fg=COLORS["text_dim"], pady=24).pack()
            return

        for entry in filtered:
            row = tk.Frame(self.scroll.inner, bg=COLORS["bg_row"], padx=14, pady=12, highlightbackground=COLORS["border"], highlightthickness=1)
            row.pack(fill="x", pady=(0, 6))
            tk.Label(row, text=ICONS["blocked"], font=FONTS["icon_lg"], bg=COLORS["bg_row"], fg=COLORS["danger"]).pack(side="left", padx=(0, 12))

            info = tk.Frame(row, bg=COLORS["bg_row"])
            info.pack(side="left", fill="x", expand=True)
            top_l = tk.Frame(info, bg=COLORS["bg_row"])
            top_l.pack(anchor="w")
            tk.Label(top_l, text=entry["name"], font=FONTS["body_bold"], bg=COLORS["bg_row"], fg=COLORS["text"]).pack(side="left")
            tk.Label(top_l, text=f"  •  {entry['ip']}", font=FONTS["mono_small"], bg=COLORS["bg_row"], fg=COLORS["accent"]).pack(side="left")
            tk.Label(info, text=f"Engel tarihi: {entry['date']}", font=FONTS["small"], bg=COLORS["bg_row"], fg=COLORS["text_dim"]).pack(anchor="w", pady=(2, 0))

            StandaloneGlassButton(
                row, "Engeli Kaldır", lambda ip=entry["ip"]: self._unblock(ip),
                icon=ICONS["check"], variant="accent", height=32, padx=14, bg=COLORS["bg_row"],
            ).pack(side="right")
