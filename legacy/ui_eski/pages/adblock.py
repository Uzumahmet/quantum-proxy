# -*- coding: utf-8 -*-
"""Reklam Engelleyici sayfası: ana anahtar, sayaçlar, 4 kategori kartı, yerel dosya içe aktarma ve canlı son engeller."""

import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

from core.adblock_listeleri import parse_local_domain_file
from ui.theme import COLORS, FONTS, ICONS
from ui.widgets import DarkScrollFrame, StandaloneGlassButton, StandaloneToggle, make_pill_badge


class AdblockPage:
    """Gömülü kategorilerle çalışan, internet indirmesiz Reklam Engelleyici sayfası."""

    TAG = "page_adblock"

    def __init__(self, canvas: tk.Canvas, engine, on_ui_call, on_toast):
        self.canvas = canvas
        self.engine = engine
        self.on_ui_call = on_ui_call
        self.on_toast = on_toast
        self._visible = False
        self._win_id: int | None = None
        self._cat_vars: dict[str, tk.BooleanVar] = {}
        self._cat_toggles: dict[str, StandaloneToggle] = {}
        self._last_recent_sig = None
        self._build_ui()

    def _build_ui(self):
        bg = COLORS["bg_surface"]
        self.wrapper = tk.Frame(self.canvas, bg=bg)
        self.scroll = DarkScrollFrame(self.wrapper, bg=bg)
        self.scroll.pack(fill="both", expand=True, padx=12, pady=10)
        inn = self.scroll.inner

        # 1. Üst Ana Kontrol Kartı (sağ anahtar önce pack edilir — dar pencerede asla kırpılmaz)
        top_card = self._make_card(inn)
        self.var_master = tk.BooleanVar(value=self.engine.access.adblock_enabled)
        self.tog_master = StandaloneToggle(top_card, self.var_master, self._toggle_master, bg=COLORS["bg_card_solid"], width=54, height=30)
        self.tog_master.pack(side="right", padx=(12, 0))

        left = tk.Frame(top_card, bg=COLORS["bg_card_solid"])
        left.pack(side="left", fill="x", expand=True)
        head = tk.Frame(left, bg=COLORS["bg_card_solid"])
        head.pack(anchor="w")
        tk.Label(head, text=ICONS["adblock"], font=FONTS["icon_lg"], bg=COLORS["bg_card_solid"], fg=COLORS["accent"]).pack(side="left", padx=(0, 10))
        tk.Label(head, text="Reklam Engelleyici", font=FONTS["section"], bg=COLORS["bg_card_solid"], fg=COLORS["text"]).pack(side="left")
        self.lbl_state_badge = tk.Label(head, text="", font=FONTS["small_bold"], bg=COLORS["bg_surface_alt"], fg=COLORS["accent"], padx=10, pady=2)
        self.lbl_state_badge.pack(side="left", padx=(10, 0))
        self._wrap_labels: list[tk.Label] = []
        lbl_top_desc = tk.Label(
            left,
            text="Tüm bağlı cihazlardaki reklam ve takipçileri yerel listelerle engeller. Alt alan adları otomatik eşleşir, internetten hiçbir şey indirilmez.",
            font=FONTS["small"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"], justify="left", wraplength=440, anchor="w",
        )
        lbl_top_desc.pack(anchor="w", pady=(6, 0))
        self._wrap_labels.append(lbl_top_desc)

        # 2. İki Sayaç Kartı (Bugün & Toplam)
        stat_row = tk.Frame(inn, bg=bg)
        stat_row.pack(fill="x", pady=(0, 10))
        c1 = tk.Frame(stat_row, bg=COLORS["bg_card_solid"], padx=16, pady=12, highlightbackground=COLORS["border"], highlightthickness=1)
        c1.pack(side="left", fill="x", expand=True, padx=(0, 6))
        tk.Label(c1, text="Bugün engellenen istek", font=FONTS["small"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"]).pack(anchor="w")
        self.lbl_today = tk.Label(c1, text="0", font=FONTS["big_num"], bg=COLORS["bg_card_solid"], fg=COLORS["accent"])
        self.lbl_today.pack(anchor="w", pady=(2, 0))

        c2 = tk.Frame(stat_row, bg=COLORS["bg_card_solid"], padx=16, pady=12, highlightbackground=COLORS["border"], highlightthickness=1)
        c2.pack(side="left", fill="x", expand=True, padx=(6, 0))
        tk.Label(c2, text="Toplam engellenen", font=FONTS["small"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"]).pack(anchor="w")
        self.lbl_total = tk.Label(c2, text="0", font=FONTS["big_num"], bg=COLORS["bg_card_solid"], fg=COLORS["text"])
        self.lbl_total.pack(anchor="w", pady=(2, 0))

        # 3. Kategori Kartları
        tk.Label(inn, text="Engelleme Kategorileri", font=FONTS["subtitle"], bg=bg, fg=COLORS["text"], anchor="w").pack(fill="x", pady=(2, 6))
        self.cat_container = tk.Frame(inn, bg=bg)
        self.cat_container.pack(fill="x")
        self._build_category_cards()

        # 4. Yerel Dosyadan İçe Aktarma Kartı
        imp_card = self._make_card(inn)
        imp_left = tk.Frame(imp_card, bg=COLORS["bg_card_solid"])
        imp_left.pack(side="left", fill="x", expand=True)
        tk.Label(imp_left, text="Yerel Kural Listesi (.txt / hosts)", font=FONTS["body_bold"], bg=COLORS["bg_card_solid"], fg=COLORS["text"]).pack(anchor="w")
        self.lbl_imported = tk.Label(
            imp_left, text="İçe aktarılan ek kural yok. Bilgisayarınızdaki yerel hosts veya .txt listelerini ekleyebilirsiniz.",
            font=FONTS["small"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"], justify="left", wraplength=440, anchor="w",
        )
        self.lbl_imported.pack(anchor="w", pady=(3, 0))
        imp_right = tk.Frame(imp_card, bg=COLORS["bg_card_solid"])
        imp_right.pack(side="right", padx=(10, 0))
        self.btn_import = StandaloneGlassButton(imp_right, "Dosyadan İçe Aktar", self._import_file, icon=ICONS["import"], variant="primary", height=34, padx=14, bg=COLORS["bg_card_solid"])
        self.btn_import.pack(side="left", padx=(0, 6))
        self.btn_clear_imp = StandaloneGlassButton(imp_right, "Temizle", self._clear_imported, icon=ICONS["delete"], variant="danger", height=34, padx=12, bg=COLORS["bg_card_solid"])
        self.btn_clear_imp.pack(side="left")

        # 5. Son Engellenen Alan Adları (Canlı Mini Liste)
        tk.Label(inn, text="Son Engellenen Alan Adları", font=FONTS["subtitle"], bg=bg, fg=COLORS["text"], anchor="w").pack(fill="x", pady=(6, 6))
        self.recent_card = tk.Frame(inn, bg=COLORS["bg_card_solid"], padx=14, pady=12, highlightbackground=COLORS["border"], highlightthickness=1)
        self.recent_card.pack(fill="x", pady=(0, 8))

        self.refresh(force=True)

    def _make_card(self, parent) -> tk.Frame:
        c = tk.Frame(parent, bg=COLORS["bg_card_solid"], padx=16, pady=14, highlightbackground=COLORS["border"], highlightthickness=1)
        c.pack(fill="x", pady=(0, 10))
        return c

    def _build_category_cards(self):
        snap = self.engine.access.get_adblock_snapshot()
        for cat in snap["categories"]:
            card = self._make_card(self.cat_container)
            var = tk.BooleanVar(value=cat["enabled"])
            self._cat_vars[cat["key"]] = var
            tog = StandaloneToggle(
                card, var, lambda k=cat["key"], lbl=cat["label"]: self._toggle_category(k, lbl),
                bg=COLORS["bg_card_solid"],
            )
            tog.pack(side="right", padx=(12, 0))
            self._cat_toggles[cat["key"]] = tog

            left = tk.Frame(card, bg=COLORS["bg_card_solid"])
            left.pack(side="left", fill="x", expand=True)

            title_row = tk.Frame(left, bg=COLORS["bg_card_solid"])
            title_row.pack(anchor="w")
            tk.Label(title_row, text=cat["label"], font=FONTS["body_bold"], bg=COLORS["bg_card_solid"], fg=COLORS["text"]).pack(side="left")
            make_pill_badge(title_row, f"{cat['count']} kural", COLORS["accent"], (53, 186, 219, 36), bg_parent=COLORS["bg_card_solid"]).pack(side="left", padx=(8, 0))
            if cat["warning"]:
                make_pill_badge(title_row, cat["warning"], COLORS["warning"], (245, 176, 65, 44), bg_parent=COLORS["bg_card_solid"]).pack(side="left", padx=(8, 0))

            lbl_d = tk.Label(left, text=cat["desc"], font=FONTS["small"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"], justify="left", wraplength=440, anchor="w")
            lbl_d.pack(anchor="w", pady=(4, 0))
            self._wrap_labels.append(lbl_d)

    def layout(self, x: int, y: int, w: int, h: int, dy: int = 0):
        px, py = x + 6, y + 6 + dy
        pw, ph = max(360, w - 12), max(240, h - 12)
        if self._win_id is None:
            self._win_id = self.canvas.create_window(px, py, window=self.wrapper, anchor="nw", width=pw, height=ph, tags=(self.TAG,))
        else:
            self.canvas.coords(self._win_id, px, py)
            self.canvas.itemconfigure(self._win_id, width=pw, height=ph, state="normal" if self._visible else "hidden")
        wl = max(320, pw - 165)
        for lbl in self._wrap_labels:
            lbl.configure(wraplength=wl)

    def set_visible(self, visible: bool):
        self._visible = visible
        if self._win_id is not None:
            self.canvas.itemconfigure(self._win_id, state="normal" if visible else "hidden")
        if visible:
            self.refresh(force=True)

    def set_fade(self, alpha: float):
        pass

    def _toggle_master(self):
        enabled = self.var_master.get()
        self.engine.access.set_adblock_enabled(enabled)
        self.engine.save_settings()
        self.refresh(force=True)
        self.on_toast("Reklam Engelleyici etkinleştirildi." if enabled else "Reklam Engelleyici kapatıldı.", "success" if enabled else "warning")

    def _toggle_category(self, key: str, label: str):
        enabled = self._cat_vars[key].get()
        self.engine.access.set_category_enabled(key, enabled)
        self.refresh(force=True)
        self.on_toast(f"{label} kategorisi {'açıldı' if enabled else 'kapatıldı'}.", "success" if enabled else "info")

    def _import_file(self):
        path_str = filedialog.askopenfilename(
            title="Yerel Engel Listesi Seç (.txt veya hosts)",
            filetypes=[("Metin / Hosts Dosyası", "*.txt *.hosts *.*")],
        )
        if not path_str:
            return
        self.btn_import.set_busy(True, "Yükleniyor...")

        def worker():
            try:
                doms = parse_local_domain_file(Path(path_str))
                added = self.engine.access.import_local_rules(doms)
                self.on_ui_call(lambda: self._on_import_done(added, len(doms), ""))
            except Exception as exc:
                self.on_ui_call(lambda: self._on_import_done(0, 0, str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _on_import_done(self, added: int, parsed: int, err: str):
        self.btn_import.set_busy(False, flash_done=not err)
        self.refresh(force=True)
        if err:
            self.on_toast(f"Dosya okunamadı: {err}", "error")
        elif parsed == 0:
            self.on_toast("Dosyada geçerli alan adı bulunamadı.", "warning")
        else:
            self.on_toast(f"{added} yeni kural içe aktarıldı (toplam okunan: {parsed}).", "success")

    def _clear_imported(self):
        self.engine.access.clear_imported_rules()
        self.refresh(force=True)
        self.on_toast("İçe aktarılan yerel kurallar temizlendi.", "info")

    def refresh(self, force: bool = False):
        snap = self.engine.access.get_adblock_snapshot()
        self.var_master.set(snap["enabled"])
        self.tog_master.sync(animate=False)
        if snap["enabled"]:
            self.lbl_state_badge.configure(text="Koruma Açık", fg=COLORS["accent"])
        else:
            self.lbl_state_badge.configure(text="Kapalı", fg=COLORS["text_dim"])

        self.lbl_today.configure(text=str(snap["today_count"]))
        self.lbl_total.configure(text=str(snap["total_count"]))

        imp = snap["imported_count"]
        if imp > 0:
            self.lbl_imported.configure(text=f"{imp} yerel kural aktif olarak engelleme listesinde.")
            self.btn_clear_imp.set_enabled(True)
        else:
            self.lbl_imported.configure(text="İçe aktarılan ek kural yok. Yerel .txt veya hosts dosyası ekleyebilirsiniz.")
            self.btn_clear_imp.set_enabled(False)

        recent = snap["recent"][:10]
        sig = tuple(recent)
        if not force and sig == self._last_recent_sig:
            return
        self._last_recent_sig = sig

        for child in self.recent_card.winfo_children():
            child.destroy()
        if not recent:
            tk.Label(self.recent_card, text="Henüz engellenen alan adı yok. Reklam istekleri yakalandıkça burada anlık görünür.", font=FONTS["small"], bg=COLORS["bg_card_solid"], fg=COLORS["text_dim"], anchor="w").pack(fill="x")
            return
        for ts, dom, reason, cip in recent:
            row = tk.Frame(self.recent_card, bg=COLORS["bg_row"], padx=10, pady=6)
            row.pack(fill="x", pady=(0, 4))
            tk.Label(row, text=ts, font=FONTS["mono_small"], bg=COLORS["bg_row"], fg=COLORS["text_dim"], width=9, anchor="w").pack(side="left")
            tk.Label(row, text=dom, font=FONTS["body_bold"], bg=COLORS["bg_row"], fg=COLORS["text"], anchor="w").pack(side="left", fill="x", expand=True)
            make_pill_badge(row, reason, COLORS["danger"], (240, 90, 110, 44), bg_parent=COLORS["bg_row"]).pack(side="right", padx=(8, 0))
            if cip:
                tk.Label(row, text=cip, font=FONTS["mono_small"], bg=COLORS["bg_row"], fg=COLORS["text_dim"]).pack(side="right", padx=(8, 0))
