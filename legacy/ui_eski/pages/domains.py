# -*- coding: utf-8 -*-
"""Alan Adları sayfası: Kullanıcının Özel Engelleri (alt alan adı seçeneği) ve İzin Listesi (Beyaz Liste) sekmeleri."""

import tkinter as tk

from ui.theme import COLORS, FONTS, ICONS
from ui.widgets import (
    DarkScrollFrame,
    StandaloneGlassButton,
    StandaloneToggle,
    ValidatedInput,
    make_pill_badge,
)


class DomainsPage:
    """Kullanıcıya özel engellenen alan adları ve her kuralın üzerinde öncelikli Beyaz Liste yönetimi."""

    TAG = "page_domains"

    def __init__(self, canvas: tk.Canvas, engine, on_toast):
        self.canvas = canvas
        self.engine = engine
        self.on_toast = on_toast
        self._visible = False
        self._active_tab = "custom"  # "custom" | "whitelist"
        self._win_id: int | None = None
        self._build_ui()

    def _build_ui(self):
        bg = COLORS["bg_surface"]
        self.wrapper = tk.Frame(self.canvas, bg=bg)

        # Üst başlık + sekme düğmeleri
        top = tk.Frame(self.wrapper, bg=bg)
        top.pack(fill="x", padx=14, pady=(12, 8))
        tk.Label(top, text="Alan Adları", font=FONTS["section"], bg=bg, fg=COLORS["text"]).pack(side="left")

        tab_box = tk.Frame(top, bg=bg)
        tab_box.pack(side="right")
        self.btn_tab_custom = StandaloneGlassButton(
            tab_box, "Özel Engeller", lambda: self._switch_tab("custom"),
            icon=ICONS["domains"], variant="primary", height=32, padx=14, bg=bg,
        )
        self.btn_tab_custom.pack(side="left", padx=(0, 8))
        self.btn_tab_white = StandaloneGlassButton(
            tab_box, "İzin Listesi (Beyaz Liste)", lambda: self._switch_tab("whitelist"),
            icon=ICONS["whitelist"], variant="default", height=32, padx=14, bg=bg,
        )
        self.btn_tab_white.pack(side="left")

        # Ekleme kartı (doğrulamalı giriş + alt alan adı anahtarı)
        add_card = tk.Frame(self.wrapper, bg=COLORS["bg_card_solid"], padx=14, pady=12, highlightbackground=COLORS["border"], highlightthickness=1)
        add_card.pack(fill="x", padx=14, pady=(0, 10))

        self.lbl_hint = tk.Label(
            add_card,
            text="Kendi engellemek istediğiniz alan adlarını ekleyin. Reklam engelleyici listeleri ayrı sekmeden yönetilir.",
            font=FONTS["small"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"], anchor="w", justify="left", wraplength=520,
        )
        self.lbl_hint.pack(fill="x", pady=(0, 8))

        inp_row = tk.Frame(add_card, bg=COLORS["bg_card_solid"])
        inp_row.pack(fill="x")
        self.btn_add = StandaloneGlassButton(inp_row, "Engelle", self._add_item, icon=ICONS["add"], variant="primary", height=36, padx=16, bg=COLORS["bg_card_solid"])
        self.btn_add.pack(side="right")

        self.var_domain = tk.StringVar()
        self.inp_domain = ValidatedInput(
            inp_row, self.var_domain, width=320, height=36,
            placeholder="ör. reklam.ornek.com", bg=COLORS["bg_card_solid"], on_enter=self._add_item,
        )
        self.inp_domain.pack(side="left", padx=(0, 10))

        self.sub_wrap = tk.Frame(add_card, bg=COLORS["bg_card_solid"])
        self.sub_wrap.pack(fill="x", pady=(8, 0))
        self.var_sub = tk.BooleanVar(value=True)
        self.tog_sub = StandaloneToggle(self.sub_wrap, self.var_sub, None, bg=COLORS["bg_card_solid"], width=44, height=24)
        self.tog_sub.pack(side="left", padx=(0, 8))
        tk.Label(self.sub_wrap, text="Alt alan adlarını da kapsar", font=FONTS["small"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"]).pack(side="left")

        # Kart satır listesi (DarkScrollFrame)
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
        self.lbl_hint.configure(wraplength=max(320, pw - 72))

    def set_visible(self, visible: bool):
        self._visible = visible
        if self._win_id is not None:
            self.canvas.itemconfigure(self._win_id, state="normal" if visible else "hidden")
        if visible:
            self.refresh()

    def set_fade(self, alpha: float):
        pass

    def _switch_tab(self, tab: str):
        self._active_tab = tab
        self.inp_domain.clear_error()
        if tab == "custom":
            self.btn_tab_custom.set_label("Özel Engeller", ICONS["domains"], variant="primary")
            self.btn_tab_white.set_label("İzin Listesi (Beyaz Liste)", ICONS["whitelist"], variant="default")
            self.lbl_hint.configure(text="Yalnızca sizin eklediğiniz özel engeller. Reklam Engelleyici kategorileri kendi sekmesinden yönetilir.")
            self.btn_add.set_label("Engelle", ICONS["add"], variant="primary")
            if not self.sub_wrap.winfo_ismapped():
                self.sub_wrap.pack(fill="x", pady=(8, 0))
        else:
            self.btn_tab_custom.set_label("Özel Engeller", ICONS["domains"], variant="default")
            self.btn_tab_white.set_label("İzin Listesi (Beyaz Liste)", ICONS["whitelist"], variant="primary")
            self.lbl_hint.configure(text="Buradaki alan adları Reklam Engelleyici kategorilerinde olsa bile hiçbir zaman engellenmez.")
            self.btn_add.set_label("İzin Ver", ICONS["check"], variant="primary")
            self.sub_wrap.pack_forget()
        self.refresh()

    def _add_item(self):
        raw = self.inp_domain.get_clean()
        if not raw:
            self.inp_domain.set_error("Alan adı boş bırakılamaz.")
            return
        if self._active_tab == "custom":
            inc_sub = self.var_sub.get()
            ok, res = self.engine.access.add_custom_domain(raw, include_subdomains=inc_sub)
            if not ok:
                self.inp_domain.set_error(res)
                return
            self.inp_domain.clear_error()
            self.inp_domain.set_value("")
            self.refresh()
            self.on_toast(f"'{res}' özel engel listesine eklendi.", "success")
        else:
            ok, res = self.engine.access.add_whitelist_domain(raw)
            if not ok:
                self.inp_domain.set_error(res)
                return
            self.inp_domain.clear_error()
            self.inp_domain.set_value("")
            self.refresh()
            self.on_toast(f"'{res}' izin listesine (beyaz liste) eklendi.", "success")

    def _delete_custom(self, dom: str, inc_sub: bool):
        self.engine.access.remove_custom_domain(dom)
        self.refresh()

        def _undo():
            self.engine.access.add_custom_domain(dom, include_subdomains=inc_sub)
            self.refresh()
            self.on_toast(f"'{dom}' geri yüklendi.", "info")

        self.on_toast(f"'{dom}' özel engellerden kaldırıldı.", "info", undo_callback=_undo)

    def _delete_whitelist(self, dom: str):
        self.engine.access.remove_whitelist_domain(dom)
        self.refresh()

        def _undo():
            self.engine.access.add_whitelist_domain(dom)
            self.refresh()
            self.on_toast(f"'{dom}' tekrar izin listesine eklendi.", "info")

        self.on_toast(f"'{dom}' izin listesinden kaldırıldı.", "info", undo_callback=_undo)

    def refresh(self):
        for child in self.scroll.inner.winfo_children():
            child.destroy()

        if self._active_tab == "custom":
            rules = self.engine.access.get_custom_domains()
            if not rules:
                self._render_empty(
                    ICONS["domains"], "Henüz özel engellenmiş alan adı yok",
                    "Yukarıdaki kutudan kişisel olarak engellemek istediğiniz bir alan adı ekleyebilirsiniz.",
                )
                return
            for rule in rules:
                self._render_row(
                    icon=ICONS["domains"],
                    icon_col=COLORS["danger"],
                    title=rule["domain"],
                    badge_txt="Alt alan adları dahil" if rule["include_subdomains"] else "Yalnızca tam eşleşme",
                    badge_fg=COLORS["accent"] if rule["include_subdomains"] else COLORS["text_sec"],
                    badge_rgba=(53, 186, 219, 36) if rule["include_subdomains"] else (120, 150, 255, 28),
                    on_delete=lambda d=rule["domain"], s=rule["include_subdomains"]: self._delete_custom(d, s),
                )
        else:
            wl = self.engine.access.get_whitelist()
            if not wl:
                self._render_empty(
                    ICONS["whitelist"], "İzin listesi (Beyaz Liste) boş",
                    "Reklam Engelleyici tarafından yanlışlıkla engellenen bir site olursa buraya ekleyerek muaf tutabilirsiniz.",
                )
                return
            for dom in wl:
                self._render_row(
                    icon=ICONS["check"],
                    icon_col=COLORS["accent"],
                    title=dom,
                    badge_txt="Beyaz Liste • Her zaman izinli",
                    badge_fg=COLORS["accent"],
                    badge_rgba=(53, 186, 219, 42),
                    on_delete=lambda d=dom: self._delete_whitelist(d),
                )

    def _render_row(self, icon: str, icon_col: str, title: str, badge_txt: str, badge_fg: str, badge_rgba: tuple, on_delete):
        row = tk.Frame(self.scroll.inner, bg=COLORS["bg_row"], padx=14, pady=10, highlightbackground=COLORS["border"], highlightthickness=1)
        row.pack(fill="x", pady=(0, 6))
        tk.Label(row, text=icon, font=FONTS["icon_md"], bg=COLORS["bg_row"], fg=icon_col).pack(side="left", padx=(0, 12))
        info = tk.Frame(row, bg=COLORS["bg_row"])
        info.pack(side="left", fill="x", expand=True)
        tk.Label(info, text=title, font=FONTS["body_bold"], bg=COLORS["bg_row"], fg=COLORS["text"], anchor="w").pack(side="left")
        make_pill_badge(info, badge_txt, badge_fg, badge_rgba, bg_parent=COLORS["bg_row"]).pack(side="left", padx=(10, 0))
        StandaloneGlassButton(row, "Sil", on_delete, icon=ICONS["delete"], variant="danger", height=30, padx=12, bg=COLORS["bg_row"]).pack(side="right")

    def _render_empty(self, icon: str, title: str, desc: str):
        box = tk.Frame(self.scroll.inner, bg=COLORS["bg_card_solid"], padx=24, pady=34, highlightbackground=COLORS["border"], highlightthickness=1)
        box.pack(fill="x", pady=12)
        tk.Label(box, text=icon, font=(FONTS["family_icon"], 28), bg=COLORS["bg_card_solid"], fg=COLORS["accent"]).pack(pady=(0, 8))
        tk.Label(box, text=title, font=FONTS["subtitle"], bg=COLORS["bg_card_solid"], fg=COLORS["text"]).pack()
        tk.Label(box, text=desc, font=FONTS["body"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"], justify="center", wraplength=460).pack(pady=(6, 12))
        StandaloneGlassButton(box, "Alan Adı Ekle", lambda: self.inp_domain.entry.focus_set(), icon=ICONS["add"], variant="accent", height=34, padx=16, bg=COLORS["bg_card_solid"]).pack()
