# -*- coding: utf-8 -*-
"""Ayarlar sayfası: bölüm atlama şeridi, doğrulamalı girişler, anlık geri bildirim, sızıntı kontrolü ve Windows entegrasyonu."""

import tkinter as tk
from pathlib import Path

from system.winint import add_windows_firewall_rules, is_startup_enabled, set_startup_enabled
from ui.theme import COLORS, FONTS, ICONS
from ui.widgets import (
    DarkScrollFrame,
    InfoTooltipBadge,
    StandaloneGlassButton,
    StandaloneToggle,
    ValidatedInput,
)


class SettingsPage:
    """Modern Windows 11 ayar düzeni: Bağlantı, Cihaz Erişimi, Ağ, Kimlik Doğrulama, Sızıntı Kontrolü ve Windows."""

    TAG = "page_settings"

    def __init__(
        self,
        canvas: tk.Canvas,
        engine,
        entry_script: Path,
        on_recheck_leak,
        on_minimize_tray,
        on_copy_text,
        on_ports_changed,
        on_toast,
    ):
        self.canvas = canvas
        self.engine = engine
        self.entry_script = entry_script
        self.on_recheck_leak = on_recheck_leak
        self.on_minimize_tray = on_minimize_tray
        self.on_copy_text = on_copy_text
        self.on_ports_changed = on_ports_changed
        self.on_toast = on_toast
        self._visible = False
        self._win_id: int | None = None
        self._fix_cmd = ""
        self._sections: dict[str, tk.Frame] = {}
        self._desc_labels: list[tk.Label] = []
        self._build_ui()

    def _build_ui(self):
        bg = COLORS["bg_surface"]
        self.wrapper = tk.Frame(self.canvas, bg=bg)

        # Üst bölüm hızlı atlama şeridi (iOS/Win11 ayar hissi)
        top_nav = tk.Frame(self.wrapper, bg=bg)
        top_nav.pack(fill="x", padx=14, pady=(10, 6))
        tk.Label(top_nav, text="Ayarlar", font=FONTS["section"], bg=bg, fg=COLORS["text"]).pack(side="left", padx=(0, 14))
        for key, lbl in [
            ("conn", "Bağlantı"),
            ("access", "Erişim & Ağ"),
            ("auth", "Kimlik"),
            ("leak", "Sızıntı"),
            ("win", "Windows"),
        ]:
            StandaloneGlassButton(
                top_nav, lbl, lambda k=key: self.scroll_to_section(k),
                variant="default", height=28, padx=10, bg=bg, font=FONTS["small"],
            ).pack(side="left", padx=(0, 6))

        self.scroll = DarkScrollFrame(self.wrapper, bg=bg)
        self.scroll.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        inn = self.scroll.inner

        self._sections["conn"] = self._build_connection_card(inn)
        self._sections["access"] = self._build_access_and_net_card(inn)
        self._sections["auth"] = self._build_auth_card(inn)
        self._sections["leak"] = self._build_leak_card(inn)
        self._sections["win"] = self._build_windows_card(inn)

    def _make_card(self, parent, title: str, desc: str) -> tk.Frame:
        card = tk.Frame(parent, bg=COLORS["bg_card_solid"], padx=16, pady=14, highlightbackground=COLORS["border"], highlightthickness=1)
        card.pack(fill="x", padx=4, pady=(0, 10))
        tk.Label(card, text=title, font=FONTS["subtitle"], bg=COLORS["bg_card_solid"], fg=COLORS["text"], anchor="w").pack(fill="x")
        lbl_d = tk.Label(card, text=desc, font=FONTS["small"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"], justify="left", wraplength=500, anchor="w")
        lbl_d.pack(fill="x", pady=(2, 10))
        self._desc_labels.append(lbl_d)
        return card

    # 1. BAĞLANTI
    def _build_connection_card(self, parent) -> tk.Frame:
        card = self._make_card(parent, "Bağlantı", "Proxy yalnızca bilgisayarın Mobil Etkin Nokta arayüzünde otomatik dinler.")
        row = tk.Frame(card, bg=COLORS["bg_card_solid"])
        row.pack(fill="x")

        tk.Label(row, text="HTTP Port", font=FONTS["small_bold"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"]).pack(side="left", padx=(0, 8))
        self.var_http = tk.StringVar(value=str(self.engine.http_port))
        self.inp_http = ValidatedInput(row, self.var_http, width=88, height=34, mono=True, bg=COLORS["bg_card_solid"], on_enter=self._save_ports)
        self.inp_http.pack(side="left", padx=(0, 16))

        tk.Label(row, text="SOCKS5 Port", font=FONTS["small_bold"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"]).pack(side="left", padx=(0, 8))
        self.var_socks = tk.StringVar(value=str(self.engine.socks_port))
        self.inp_socks = ValidatedInput(row, self.var_socks, width=88, height=34, mono=True, bg=COLORS["bg_card_solid"], on_enter=self._save_ports)
        self.inp_socks.pack(side="left", padx=(0, 14))

        self.btn_ports = StandaloneGlassButton(row, "Uygula", self._save_ports, icon=ICONS["check"], variant="primary", height=34, padx=16, bg=COLORS["bg_card_solid"])
        self.btn_ports.pack(side="left")

        self.lbl_listen_info = tk.Label(card, text="Dinleme: Mobil Etkin Nokta (bekleniyor) — otomatik", font=FONTS["small_bold"], bg=COLORS["bg_card_solid"], fg=COLORS["accent"], anchor="w")
        self.lbl_listen_info.pack(fill="x", pady=(10, 0))
        self.lbl_port_note = tk.Label(card, text="", font=FONTS["small"], bg=COLORS["bg_card_solid"], fg=COLORS["warning"], anchor="w")
        self.lbl_port_note.pack(fill="x", pady=(2, 0))
        return card

    # 2. CİHAZ ERİŞİMİ + AĞ (Sadece IPv4)
    def _build_access_and_net_card(self, parent) -> tk.Frame:
        card = self._make_card(parent, "Cihaz Erişimi ve Ağ", "Yeni bağlanan cihazların otomatik izni, genel hız sınırı ve IPv4 çıkışı.")

        r1 = tk.Frame(card, bg=COLORS["bg_card_solid"])
        r1.pack(fill="x", pady=(0, 10))
        tk.Label(r1, text="Yeni cihazlara otomatik izin ver", font=FONTS["body"], bg=COLORS["bg_card_solid"], fg=COLORS["text"]).pack(side="left")
        InfoTooltipBadge(r1, "Kapalıyken yeni bağlanan cihazlar internet alamaz; Cihazlar sayfasında 'Onay bekliyor' görünür.").pack(side="left", padx=(6, 0))
        self.var_allow_new = tk.BooleanVar(value=self.engine.access.allow_new_devices)
        StandaloneToggle(r1, self.var_allow_new, self._toggle_allow_new, bg=COLORS["bg_card_solid"]).pack(side="right")

        r2 = tk.Frame(card, bg=COLORS["bg_card_solid"])
        r2.pack(fill="x", pady=(0, 10))
        tk.Label(r2, text="Sadece IPv4 kullan", font=FONTS["body"], bg=COLORS["bg_card_solid"], fg=COLORS["text"]).pack(side="left")
        InfoTooltipBadge(r2, "Açıkken hedeflere yalnızca IPv4 ile bağlanılır; operatör veya VPN IPv6 sızıntısı önlenir.").pack(side="left", padx=(6, 0))
        self.var_ipv4 = tk.BooleanVar(value=self.engine.ipv4_only)
        StandaloneToggle(r2, self.var_ipv4, self._toggle_ipv4, bg=COLORS["bg_card_solid"]).pack(side="right")

        tk.Frame(card, bg=COLORS["border"], height=1).pack(fill="x", pady=(2, 10))
        r3 = tk.Frame(card, bg=COLORS["bg_card_solid"])
        r3.pack(fill="x")
        tk.Label(r3, text="Cihaz başına hız sınırı (Mbps, 0 = sınırsız)", font=FONTS["body"], bg=COLORS["bg_card_solid"], fg=COLORS["text"]).pack(side="left", padx=(0, 8))
        InfoTooltipBadge(r3, "Tek bir cihazın tüm internet bağlantısını tüketmesini önlemek için genel üst sınır.").pack(side="left", padx=(0, 10))
        self.var_speed = tk.StringVar(value=str(self.engine.limiter.global_limit_mbps))
        self.inp_speed = ValidatedInput(r3, self.var_speed, width=84, height=34, mono=True, bg=COLORS["bg_card_solid"], on_enter=self._save_speed)
        self.inp_speed.pack(side="left", padx=(0, 10))
        StandaloneGlassButton(r3, "Uygula", self._save_speed, icon=ICONS["speed"], variant="primary", height=34, padx=14, bg=COLORS["bg_card_solid"]).pack(side="left")
        return card

    # 3. KİMLİK DOĞRULAMA
    def _build_auth_card(self, parent) -> tk.Frame:
        card = self._make_card(parent, "Kimlik Doğrulama", "HTTP (407) ve SOCKS5 (RFC 1929) için kullanıcı adı / şifre koruması.")
        top = tk.Frame(card, bg=COLORS["bg_card_solid"])
        top.pack(fill="x", pady=(0, 10))
        tk.Label(top, text="Kullanıcı adı / şifre doğrulamasını etkinleştir", font=FONTS["body"], bg=COLORS["bg_card_solid"], fg=COLORS["text"]).pack(side="left")
        InfoTooltipBadge(top, "Açıkken tablet veya uygulama proxy ayarında bu bilgileri girmeden çıkış yapamaz.").pack(side="left", padx=(6, 8))
        self.lbl_auth_badge = tk.Label(top, text="", font=FONTS["small_bold"], bg=COLORS["bg_surface_alt"], fg=COLORS["accent"], padx=9, pady=2)
        self.lbl_auth_badge.pack(side="left")
        self.var_auth = tk.BooleanVar(value=self.engine.auth_enabled)
        self.tog_auth = StandaloneToggle(top, self.var_auth, self._toggle_auth, bg=COLORS["bg_card_solid"])
        self.tog_auth.pack(side="right")

        r = tk.Frame(card, bg=COLORS["bg_card_solid"])
        r.pack(fill="x")
        tk.Label(r, text="Kullanıcı:", font=FONTS["small_bold"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"]).pack(side="left", padx=(0, 6))
        self.var_user = tk.StringVar(value=self.engine.auth_user)
        self.inp_user = ValidatedInput(r, self.var_user, width=140, height=34, bg=COLORS["bg_card_solid"], on_enter=self._save_auth)
        self.inp_user.pack(side="left", padx=(0, 14))

        tk.Label(r, text="Şifre:", font=FONTS["small_bold"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"]).pack(side="left", padx=(0, 6))
        self.var_pass = tk.StringVar(value=self.engine.auth_pass)
        self.inp_pass = ValidatedInput(r, self.var_pass, width=140, height=34, show="*", bg=COLORS["bg_card_solid"], on_enter=self._save_auth)
        self.inp_pass.pack(side="left", padx=(0, 14))

        self.btn_auth_save = StandaloneGlassButton(r, "Kaydet", self._save_auth, icon=ICONS["save"], variant="primary", height=34, padx=14, bg=COLORS["bg_card_solid"])
        self.btn_auth_save.pack(side="left")
        self._refresh_auth_badge()
        return card

    # 4. TTL VE SIZINTI KONTROLÜ
    def _build_leak_card(self, parent) -> tk.Frame:
        card = self._make_card(parent, "TTL ve Sızıntı Kontrolü", "IPv4 TTL, IPv6 Hop Limit, VPN bağdaştırıcısı ve olası IPv6 çıkış durumu.")
        self.lbl_ttl4 = tk.Label(card, text="IPv4 TTL: Kontrol ediliyor...", font=FONTS["body"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"], anchor="w")
        self.lbl_ttl4.pack(fill="x", pady=1)
        self.lbl_ttl6 = tk.Label(card, text="IPv6 Hop Limit: Kontrol ediliyor...", font=FONTS["body"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"], anchor="w")
        self.lbl_ttl6.pack(fill="x", pady=1)
        self.lbl_vpn = tk.Label(card, text="VPN Durumu: Kontrol ediliyor...", font=FONTS["body"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"], anchor="w")
        self.lbl_vpn.pack(fill="x", pady=1)
        self.lbl_v6 = tk.Label(card, text="IPv6 Çıkışı: Kontrol ediliyor...", font=FONTS["body"], bg=COLORS["bg_card_solid"], fg=COLORS["text_sec"], anchor="w")
        self.lbl_v6.pack(fill="x", pady=1)

        self.lbl_warn = tk.Label(card, text="", font=FONTS["small_bold"], bg=COLORS["bg_card_solid"], fg=COLORS["danger"], justify="left", wraplength=600, anchor="w")
        self.lbl_warn.pack(fill="x", pady=(6, 0))
        self.lbl_fix = tk.Label(card, text="", font=FONTS["mono_small"], bg="#10162B", fg=COLORS["accent"], justify="left", wraplength=580, anchor="w", padx=10, pady=6)

        act = tk.Frame(card, bg=COLORS["bg_card_solid"])
        act.pack(fill="x", pady=(10, 0))
        self.btn_recheck = StandaloneGlassButton(act, "Şimdi Kontrol Et", self._trigger_recheck, icon=ICONS["refresh"], variant="accent", height=34, padx=14, bg=COLORS["bg_card_solid"])
        self.btn_recheck.pack(side="left", padx=(0, 8))
        self.btn_copy_fix = StandaloneGlassButton(act, "Düzeltme Komutunu Kopyala", self._copy_fix, icon=ICONS["copy"], variant="default", height=34, padx=14, bg=COLORS["bg_card_solid"])
        return card

    # 5. WINDOWS ENTEGRASYONU
    def _build_windows_card(self, parent) -> tk.Frame:
        card = self._make_card(parent, "Windows Entegrasyonu", "Quantum Proxy güvenlik duvarı kuralları, açılışta başlatma ve sistem tepsisi.")
        r1 = tk.Frame(card, bg=COLORS["bg_card_solid"])
        r1.pack(fill="x", pady=(0, 12))
        tk.Label(r1, text="Windows açılışında Quantum Proxy'yi otomatik başlat", font=FONTS["body"], bg=COLORS["bg_card_solid"], fg=COLORS["text"]).pack(side="left")
        self.var_startup = tk.BooleanVar(value=is_startup_enabled())
        StandaloneToggle(r1, self.var_startup, self._toggle_startup, bg=COLORS["bg_card_solid"]).pack(side="right")

        r2 = tk.Frame(card, bg=COLORS["bg_card_solid"])
        r2.pack(fill="x")
        self.btn_fw = StandaloneGlassButton(r2, "Güvenlik Duvarı Kuralı Ekle", self._add_firewall, icon=ICONS["firewall"], variant="primary", height=36, padx=16, bg=COLORS["bg_card_solid"])
        self.btn_fw.pack(side="left", padx=(0, 10))
        StandaloneGlassButton(r2, "Sistem Tepsisine Küçült", self.on_minimize_tray, icon=ICONS["tray"], variant="default", height=36, padx=16, bg=COLORS["bg_card_solid"]).pack(side="left")
        return card

    # -------------------------------------------------------------------------
    # YERLEŞİM VE DURUM GÜNCELLEME
    # -------------------------------------------------------------------------
    def layout(self, x: int, y: int, w: int, h: int, dy: int = 0):
        px, py = x + 6, y + 6 + dy
        pw, ph = max(360, w - 12), max(240, h - 12)
        if self._win_id is None:
            self._win_id = self.canvas.create_window(px, py, window=self.wrapper, anchor="nw", width=pw, height=ph, tags=(self.TAG,))
        else:
            self.canvas.coords(self._win_id, px, py)
            self.canvas.itemconfigure(self._win_id, width=pw, height=ph, state="normal" if self._visible else "hidden")
        wl = max(340, pw - 96)
        for lbl in self._desc_labels:
            lbl.configure(wraplength=wl)

    def set_visible(self, visible: bool):
        self._visible = visible
        if self._win_id is not None:
            self.canvas.itemconfigure(self._win_id, state="normal" if visible else "hidden")

    def set_fade(self, alpha: float):
        pass

    def scroll_to_section(self, key: str):
        sec = self._sections.get(key)
        if not sec:
            return
        self.wrapper.update_idletasks()
        total_h = max(1, self.scroll.inner.winfo_height())
        frac = max(0.0, min(1.0, sec.winfo_y() / total_h))
        self.scroll.canvas.yview_moveto(frac)

    def scroll_to_leak_section(self):
        self.scroll_to_section("leak")

    def update_hotspot_label(self, ip: str):
        txt = f"Dinleme: Mobil Etkin Nokta ({ip}) — otomatik" if ip else "Dinleme: Mobil Etkin Nokta kapalı — otomatik"
        self.lbl_listen_info.configure(text=txt, fg=COLORS["accent"] if ip else COLORS["warning"])

    def set_running_state(self, running: bool, ip: str = ""):
        self.inp_http.set_disabled(running)
        self.inp_socks.set_disabled(running)
        self.btn_ports.set_enabled(not running)
        self.lbl_port_note.configure(text="Portları değiştirmek için önce proxy'yi durdurun." if running else "")
        if ip:
            self.update_hotspot_label(ip)

    def apply_leak_result(self, res: dict):
        self.btn_recheck.set_busy(False, flash_done=True)
        v4, v6 = res["ipv4_ttl"], res["ipv6_ttl"]
        self.lbl_ttl4.configure(text=f"IPv4 TTL: {v4 if v4 is not None else 'Okunamadı'}", fg=COLORS["accent"] if v4 == 65 else COLORS["danger"])
        self.lbl_ttl6.configure(text=f"IPv6 Hop Limit: {v6 if v6 is not None else 'Okunamadı'}", fg=COLORS["accent"] if v6 == 65 else COLORS["danger"])
        self.lbl_vpn.configure(
            text=f"VPN Durumu: Aktif ({res['vpn_name']})" if res["vpn_active"] else "VPN Durumu: Aktif VPN bağdaştırıcısı yok",
            fg=COLORS["accent"] if res["vpn_active"] else COLORS["text_sec"],
        )
        self.lbl_v6.configure(
            text="IPv6 Çıkışı: Algılandı (Sadece IPv4 açılabilir)" if res["ipv6_exit"] else "IPv6 Çıkışı: Sızıntı algılanmadı",
            fg=COLORS["warning"] if res["ipv6_exit"] else COLORS["accent"],
        )
        warns = []
        if v4 != 65 or v6 != 65:
            warns.append("TTL/Hop Limit 65 değil! Yönetici PowerShell ile aşağıdaki komutu çalıştırın:")
            self._fix_cmd = "netsh int ipv4 set global defaultcurhoplimit=65 ; netsh int ipv6 set global defaultcurhoplimit=65"
            self.lbl_fix.configure(text=self._fix_cmd)
            if not self.lbl_fix.winfo_ismapped():
                self.lbl_fix.pack(fill="x", pady=(4, 0))
            if not self.btn_copy_fix.winfo_ismapped():
                self.btn_copy_fix.pack(side="left")
        else:
            self._fix_cmd = ""
            self.lbl_fix.pack_forget()
            self.btn_copy_fix.pack_forget()
        if res["ipv6_exit"]:
            warns.append("IPv6 çıkışı algılandı; gerekirse 'Sadece IPv4 kullan' anahtarını açın.")
        self.lbl_warn.configure(text=" ".join(warns))

    # -------------------------------------------------------------------------
    # DOĞRULAMALI AYAR KAYITLARI + ANLIK GERİ BİLDİRİM
    # -------------------------------------------------------------------------
    def _save_ports(self):
        if self.engine.running:
            self.on_toast("Port değiştirmek için önce proxy'yi durdurun.", "warning")
            return
        self.inp_http.clear_error()
        self.inp_socks.clear_error()
        try:
            hp = int(self.inp_http.get_clean())
            if not (1 <= hp <= 65535):
                raise ValueError()
        except ValueError:
            self.inp_http.set_error("1 - 65535 arası sayı girin.")
            return
        try:
            sp = int(self.inp_socks.get_clean())
            if not (1 <= sp <= 65535):
                raise ValueError()
        except ValueError:
            self.inp_socks.set_error("1 - 65535 arası sayı girin.")
            return
        if hp == sp:
            self.inp_socks.set_error("HTTP ve SOCKS5 portları aynı olamaz.")
            return
        self.engine.http_port, self.engine.socks_port = hp, sp
        self.engine.save_settings()
        self.on_ports_changed()
        self.on_toast(f"Port ayarları kaydedildi (HTTP: {hp}, SOCKS5: {sp}).", "success")

    def _toggle_allow_new(self):
        val = self.var_allow_new.get()
        self.engine.access.allow_new_devices = val
        self.engine.save_settings()
        self.on_toast("Yeni cihazlar otomatik onaylanacak." if val else "Yeni cihazlar için manuel onay istenecek.", "info")

    def _toggle_ipv4(self):
        val = self.var_ipv4.get()
        self.engine.ipv4_only = val
        self.engine.save_settings()
        self.on_toast("Sadece IPv4 çıkışı etkinleştirildi." if val else "IPv4 + IPv6 çıkışı etkinleştirildi.", "info")

    def _save_speed(self):
        self.inp_speed.clear_error()
        raw = self.inp_speed.get_clean()
        try:
            val = 0.0 if not raw else float(raw.replace(",", "."))
            if val < 0 or val > 10000:
                raise ValueError()
        except ValueError:
            self.inp_speed.set_error("0 - 10000 arası geçerli bir Mbps girin.")
            return
        self.engine.limiter.set_global_limit(val)
        self.engine.save_settings()
        msg = f"Genel hız sınırı {val:g} Mbps olarak uygulandı." if val > 0 else "Genel hız sınırı kaldırıldı (sınırsız)."
        self.on_toast(msg, "success")

    def _refresh_auth_badge(self):
        if self.engine.auth_enabled:
            self.lbl_auth_badge.configure(text=f"Doğrulama Aktif ({self.engine.auth_user})", fg=COLORS["accent"])
        else:
            self.lbl_auth_badge.configure(text="Doğrulama Kapalı", fg=COLORS["text_dim"])

    def _toggle_auth(self):
        want = self.var_auth.get()
        if want and (not self.inp_user.get_clean() or not self.inp_pass.get_clean()):
            self.var_auth.set(False)
            self.tog_auth.sync(animate=True)
            self.inp_user.set_error("Önce kullanıcı adı ve şifre girin.")
            self.on_toast("Doğrulamayı açmadan önce kullanıcı adı ve şifre girin.", "warning")
            return
        self.engine.auth_enabled = want
        self.engine.auth_user = self.inp_user.get_clean()
        self.engine.auth_pass = self.inp_pass.get_clean()
        self.engine.save_settings()
        self._refresh_auth_badge()
        self.on_toast("Kimlik doğrulama etkinleştirildi." if want else "Kimlik doğrulama kapatıldı.", "success" if want else "info")

    def _save_auth(self):
        self.inp_user.clear_error()
        self.inp_pass.clear_error()
        u, p = self.inp_user.get_clean(), self.inp_pass.get_clean()
        if self.var_auth.get() and (not u or not p):
            if not u:
                self.inp_user.set_error("Kullanıcı adı boş olamaz.")
            if not p:
                self.inp_pass.set_error("Şifre boş olamaz.")
            return
        self.engine.auth_user, self.engine.auth_pass = u, p
        self.engine.auth_enabled = self.var_auth.get()
        self.engine.save_settings()
        self._refresh_auth_badge()
        self.on_toast("Kimlik doğrulama bilgileri kaydedildi.", "success")

    def _trigger_recheck(self):
        self.btn_recheck.set_busy(True, "Denetleniyor...")
        self.on_recheck_leak()

    def _copy_fix(self):
        if self._fix_cmd:
            self.on_copy_text(self._fix_cmd)

    def _toggle_startup(self):
        ok = set_startup_enabled(self.var_startup.get(), self.entry_script)
        if not ok:
            self.var_startup.set(is_startup_enabled())
            self.on_toast("Windows başlangıç kaydı güncellenemedi.", "error")
        else:
            msg = "Windows açılışında otomatik başlatma açıldı." if self.var_startup.get() else "Otomatik başlatma kapatıldı."
            self.on_toast(msg, "success")

    def _add_firewall(self):
        self.btn_fw.set_busy(True, "İzin isteniyor...")
        ok = add_windows_firewall_rules(self.engine.http_port, self.engine.socks_port)
        self.btn_fw.set_busy(False, flash_done=ok)
        if ok:
            self.on_toast(f"Quantum Proxy güvenlik duvarı kuralları istendi (TCP {self.engine.http_port} & {self.engine.socks_port}).", "success")
        else:
            self.on_toast("Güvenlik duvarı izni iptal edildi veya başarısız oldu.", "warning")
