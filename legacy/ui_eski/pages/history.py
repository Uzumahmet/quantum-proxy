# -*- coding: utf-8 -*-
"""Geçmiş sayfası: canlı akış (nabız noktası + Duraklat), cihaz filtresi, arama, engel nedeni ve CSV dışa aktarma."""

import csv
import tkinter as tk
from tkinter import filedialog, ttk

from ui.animations import AnimationHandle, animations_paused
from ui.theme import COLORS, FONTS, ICONS, measure_text
from ui.widgets import StandaloneGlassButton, ValidatedInput


class HistoryPage:
    """Canlı bağlantı akışını zebra satırlar, renkli durumlar ve engel nedenleriyle gösterir."""

    TAG = "page_history"

    def __init__(self, canvas: tk.Canvas, engine, on_toast):
        self.canvas = canvas
        self.engine = engine
        self.on_toast = on_toast
        self._visible = False
        self._paused = False
        self._pulse_on = True
        self._pulse_anim = AnimationHandle(canvas)
        self._last_sig = None
        self._hovered_row = ""
        self._selected_device_filter = "Tüm cihazlar"
        self._win_id: int | None = None
        self._build_ui()
        self._pulse_tick()

    def _build_ui(self):
        bg = COLORS["bg_surface"]
        self.wrapper = tk.Frame(self.canvas, bg=bg)

        # Üst başlık + Canlı göstergesi + Duraklat + CSV + Temizle (sağ düğmeler önce pack — asla kırpılmaz)
        hdr = tk.Frame(self.wrapper, bg=bg)
        hdr.pack(fill="x", padx=14, pady=(12, 8))

        right_btns = tk.Frame(hdr, bg=bg)
        right_btns.pack(side="right")
        self.btn_pause = StandaloneGlassButton(right_btns, "Duraklat", self._toggle_pause, icon=ICONS["pause"], variant="default", height=32, padx=10, bg=bg)
        self.btn_pause.pack(side="left", padx=(0, 6))
        self.btn_csv = StandaloneGlassButton(right_btns, "CSV Aktar", self._export_csv, icon=ICONS["save"], variant="accent", height=32, padx=10, bg=bg)
        self.btn_csv.pack(side="left", padx=(0, 6))
        StandaloneGlassButton(right_btns, "Temizle", self._clear, icon=ICONS["delete"], variant="danger", height=32, padx=10, bg=bg).pack(side="left")

        tk.Label(hdr, text="Geçmiş", font=FONTS["section"], bg=bg, fg=COLORS["text"]).pack(side="left")

        live_box = tk.Frame(hdr, bg=COLORS["bg_surface_alt"], padx=9, pady=4)
        live_box.pack(side="left", padx=(10, 0))
        self.dot_canvas = tk.Canvas(live_box, width=10, height=10, bg=COLORS["bg_surface_alt"], highlightthickness=0, bd=0)
        self.dot_canvas.pack(side="left", padx=(0, 6))
        self._dot_id = self.dot_canvas.create_oval(1, 1, 9, 9, fill=COLORS["accent"], outline="")
        self.lbl_live = tk.Label(live_box, text="Canlı", font=FONTS["small_bold"], bg=COLORS["bg_surface_alt"], fg=COLORS["accent"])
        self.lbl_live.pack(side="left")

        # Filtre satırı: arama + koyu temalı cihaz filtresi menüsü
        fbar = tk.Frame(self.wrapper, bg=bg)
        fbar.pack(fill="x", padx=14, pady=(0, 8))
        self.var_search = tk.StringVar()
        self.inp_search = ValidatedInput(fbar, self.var_search, width=260, height=34, placeholder="Alan adı, IP veya engel nedeni ara...", bg=bg)
        self.inp_search.pack(side="left", padx=(0, 10))
        self.var_search.trace_add("write", lambda *_: self.refresh(force=True))

        self.btn_dev_filter = StandaloneGlassButton(fbar, "Cihaz: Tümü", self._open_device_menu, icon=ICONS["devices"], variant="default", height=34, padx=12, bg=bg)
        self.btn_dev_filter.pack(side="left")
        self.lbl_stats = tk.Label(fbar, text="0 kayıt", font=FONTS["small"], bg=bg, fg=COLORS["text_dim"])
        self.lbl_stats.pack(side="right")

        # Tablo (modern koyu tema + zebra satırlar + hover + engel nedeni sütunu)
        tbl_wrap = tk.Frame(self.wrapper, bg=COLORS["bg_card_solid"], padx=1, pady=1, highlightbackground=COLORS["border"], highlightthickness=1)
        tbl_wrap.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        inner = tk.Frame(tbl_wrap, bg=COLORS["bg_surface"])
        inner.pack(fill="both", expand=True)

        cols = ("time", "proto", "ip", "target", "status")
        self.tree = ttk.Treeview(inner, columns=cols, show="headings", style="Dark.Treeview", selectmode="browse")
        specs = [
            ("time", "Saat", 76, 68, "center", False),
            ("proto", "Protokol", 88, 76, "center", False),
            ("ip", "Cihaz", 136, 110, "w", False),
            ("target", "Hedef Alan Adı", 240, 160, "w", True),
            ("status", "Durum / Neden", 210, 150, "w", False),
        ]
        for key, title, w, mw, anc, stretch in specs:
            self.tree.heading(key, text=title, anchor=anc)
            self.tree.column(key, width=w, minwidth=mw, anchor=anc, stretch=stretch)

        self.tree.tag_configure("even", background=COLORS["bg_row"], foreground=COLORS["text"])
        self.tree.tag_configure("odd", background=COLORS["bg_row_alt"], foreground=COLORS["text"])
        self.tree.tag_configure("ok_even", background=COLORS["bg_row"], foreground=COLORS["accent"])
        self.tree.tag_configure("ok_odd", background=COLORS["bg_row_alt"], foreground=COLORS["accent"])
        self.tree.tag_configure("blocked", background="#241526", foreground=COLORS["danger"])
        self.tree.tag_configure("warn", background="#241E16", foreground=COLORS["warning"])
        self.tree.tag_configure("sys", background=COLORS["bg_row_alt"], foreground="#B9A6FF")
        self.tree.tag_configure("hover", background=COLORS["bg_hover_row"])

        self.tree.bind("<Motion>", self._on_motion)
        self.tree.bind("<Leave>", self._on_leave)

        sb = ttk.Scrollbar(inner, orient="vertical", command=self.tree.yview, style="Dark.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        # Boş durum kaplaması
        self.empty_lbl = tk.Label(
            inner, text="Henüz trafik kaydı yok. Proxy başlatılıp cihaz bağlandığında canlı akış burada görünür.",
            font=FONTS["body"], bg=COLORS["bg_surface"], fg=COLORS["text_dim"], justify="center", wraplength=420,
        )

    def layout(self, x: int, y: int, w: int, h: int, dy: int = 0):
        px, py = x + 6, y + 6 + dy
        pw, ph = max(360, w - 12), max(240, h - 12)
        if self._win_id is None:
            self._win_id = self.canvas.create_window(px, py, window=self.wrapper, anchor="nw", width=pw, height=ph, tags=(self.TAG,))
        else:
            self.canvas.coords(self._win_id, px, py)
            self.canvas.itemconfigure(self._win_id, width=pw, height=ph, state="normal" if self._visible else "hidden")
        # Sütun genişliklerini Font.measure() ile gerçek metin genişliğine göre ayarla (sıfır kırpılma)
        avail = max(460, pw - 48)
        w_time = measure_text("00:00:00", FONTS["small"]) + 16
        w_proto = max(measure_text("Protokol", FONTS["small_bold"]), measure_text("SOCKS5", FONTS["small"])) + 18
        w_ip = measure_text("192.168.137.250", FONTS["small"]) + 16
        rem = max(200, avail - (w_time + w_proto + w_ip))
        w_status = min(rem - 110, max(150, int(rem * 0.50)))
        w_target = max(110, rem - w_status)
        self.tree.column("time", width=w_time, minwidth=w_time)
        self.tree.column("proto", width=w_proto, minwidth=w_proto)
        self.tree.column("ip", width=w_ip, minwidth=w_ip)
        self.tree.column("target", width=w_target, minwidth=100)
        self.tree.column("status", width=w_status, minwidth=130)

    def set_visible(self, visible: bool):
        self._visible = visible
        if self._win_id is not None:
            self.canvas.itemconfigure(self._win_id, state="normal" if visible else "hidden")
        if visible:
            self.refresh(force=True)

    def set_fade(self, alpha: float):
        pass

    def _pulse_tick(self):
        if not self.canvas.winfo_exists():
            return
        if not animations_paused() and not self._paused and self._visible:
            self._pulse_on = not self._pulse_on
            col = COLORS["accent"] if self._pulse_on else "#1D5E74"
            self.dot_canvas.itemconfigure(self._dot_id, fill=col)
        self._pulse_anim.schedule(700, self._pulse_tick)

    def _toggle_pause(self):
        self._paused = not self._paused
        if self._paused:
            self.btn_pause.set_label("Devam Et", ICONS["play"], variant="primary")
            self.lbl_live.configure(text="Duraklatıldı", fg=COLORS["warning"])
            self.dot_canvas.itemconfigure(self._dot_id, fill=COLORS["warning"])
            self.on_toast("Canlı akış duraklatıldı.", "info")
        else:
            self.btn_pause.set_label("Duraklat", ICONS["pause"], variant="default")
            self.lbl_live.configure(text="Canlı", fg=COLORS["accent"])
            self.dot_canvas.itemconfigure(self._dot_id, fill=COLORS["accent"])
            self.refresh(force=True)
            self.on_toast("Canlı akış devam ediyor.", "success")

    def _open_device_menu(self):
        hist = self.engine.stats.get_history()
        ips = sorted({r[2] for r in hist if r[2]})
        menu = tk.Menu(
            self.wrapper, tearoff=0, bg=COLORS["bg_card_solid"], fg=COLORS["text"],
            activebackground=COLORS["bg_selected_row"], activeforeground=COLORS["accent"],
            font=FONTS["small"], bd=1, relief="flat",
        )
        menu.add_command(label="Tüm cihazlar", command=lambda: self._set_device_filter("Tüm cihazlar"))
        for ip in ips:
            name = self.engine.stats.get_display_name(ip)
            lbl = f"{name} ({ip})" if name and name != "Bilinmeyen cihaz" else ip
            menu.add_command(label=lbl, command=lambda target=ip: self._set_device_filter(target))
        x = self.btn_dev_filter.winfo_rootx()
        y = self.btn_dev_filter.winfo_rooty() + self.btn_dev_filter.winfo_height() + 2
        menu.tk_popup(x, y)

    def _set_device_filter(self, ip_or_all: str):
        self._selected_device_filter = ip_or_all
        short = "Cihaz: Tümü" if ip_or_all == "Tüm cihazlar" else f"Cihaz: {ip_or_all}"
        self.btn_dev_filter.set_label(short)
        self.refresh(force=True)

    def _on_motion(self, evt):
        iid = self.tree.identify_row(evt.y)
        if iid == self._hovered_row:
            return
        self._clear_hover()
        if iid and self.tree.exists(iid):
            tags = list(self.tree.item(iid, "tags"))
            if "hover" not in tags:
                tags.append("hover")
                self.tree.item(iid, tags=tuple(tags))
            self._hovered_row = iid

    def _on_leave(self, _evt):
        self._clear_hover()

    def _clear_hover(self):
        if self._hovered_row and self.tree.exists(self._hovered_row):
            tags = tuple(t for t in self.tree.item(self._hovered_row, "tags") if t != "hover")
            self.tree.item(self._hovered_row, tags=tags)
        self._hovered_row = ""

    def refresh(self, force: bool = False):
        if self._paused and not force:
            return
        hist = self.engine.stats.get_history()
        q = self.inp_search.get_clean().lower()
        dev_f = self._selected_device_filter
        sig = (len(hist), hist[-1] if hist else None, q, dev_f)
        if not force and sig == self._last_sig:
            return
        self._last_sig = sig

        self._hovered_row = ""
        self.tree.delete(*self.tree.get_children())

        rows = []
        for ts, proto, ip, target, status in reversed(hist[-500:]):
            if dev_f != "Tüm cihazlar" and ip != dev_f:
                continue
            if q and q not in f"{ts} {proto} {ip} {target} {status}".lower():
                continue
            rows.append((ts, proto, ip, target, status))

        self.lbl_stats.configure(text=f"{len(rows)} kayıt")
        if not rows:
            self.empty_lbl.place(relx=0.5, rely=0.5, anchor="center")
            return
        self.empty_lbl.place_forget()

        for idx, (ts, proto, ip, target, status) in enumerate(rows):
            low_st = status.lower()
            if "engel" in low_st or "reddedildi" in low_st:
                disp_st = status
                tag = "blocked"
            elif proto == "SİSTEM" or proto == "GÜVENLİK":
                disp_st = status
                tag = "sys"
            elif "502" in status or "407" in status or "hata" in low_st or "zaman" in low_st:
                disp_st = status
                tag = "warn"
            else:
                disp_st = "OK" if status == "OK" else status
                tag = "even" if idx % 2 == 0 else "odd"
            self.tree.insert("", "end", values=(ts, proto, ip, target, disp_st), tags=(tag,))

    def _export_csv(self):
        hist = self.engine.stats.get_history()
        if not hist:
            self.on_toast("Dışa aktarılacak geçmiş kaydı yok.", "warning")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", filetypes=[("CSV Dosyası", "*.csv")], initialfile="quantum_proxy_gecmis.csv",
        )
        if not path:
            return
        self.btn_csv.set_busy(True, "Kaydediliyor...")
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as fp:
                writer = csv.writer(fp)
                writer.writerow(["Saat", "Protokol", "İstemci IP", "Hedef", "Durum / Neden"])
                writer.writerows(hist)
            self.btn_csv.set_busy(False, flash_done=True)
            self.on_toast(f"{len(hist)} kayıt CSV olarak dışa aktarıldı.", "success")
        except Exception as exc:
            self.btn_csv.set_busy(False, flash_done=False)
            self.on_toast(f"CSV kaydedilemedi: {exc}", "error")

    def _clear(self):
        self.engine.stats.clear_logs()
        self.refresh(force=True)
        self.on_toast("Bağlantı geçmişi temizlendi.", "info")
