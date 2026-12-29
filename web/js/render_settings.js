// Ayarlar sayfası: sol bölüm geçişleri, odak korumalı veri bağlama, doğrulamalı kayıt ve sızıntı/Windows denetimleri

import { applyThemeDom, updateHeaderAccent } from "./render_hero.js";
import { copyToClipboard, setBtnBusy, showToast } from "./toast.js";

let latestFixCmd = "";
let latestPacUrl = "";

function setErr(inputId, errId, msg) {
  const inp = inputId ? document.getElementById(inputId) : null;
  const err = document.getElementById(errId);
  if (inp) inp.classList.toggle("is-error", Boolean(msg));
  if (err) err.textContent = msg || "";
}

export function initSettings({ api, getSnap, applySnap, openPromptModal }) {
  // Sol bölüm hızlı atlama düğmeleri
  const tocBtns = document.querySelectorAll(".toc-btn");
  const local = ["sec-appearance","sec-win","sec-backup"];
  function selectSection(id) {
    const pc = local.includes(id);
    for (const btn of tocBtns) {
      const hidden = local.includes(btn.dataset.sec) !== pc;
      btn.hidden = hidden;
      btn.classList.toggle("active", btn.dataset.sec === id);
      document.getElementById(btn.dataset.sec).hidden = hidden;
    }
    document.getElementById("settings-local").setAttribute("aria-pressed",pc);
    document.getElementById("settings-network").setAttribute("aria-pressed",!pc);
    if (id !== "sec-tls") document.getElementById("cert-form").elements.token.value = "";
    document.getElementById(id).scrollIntoView({block:"start"});
  }
  tocBtns.forEach(btn => btn.onclick = () => selectSection(btn.dataset.sec));
  document.getElementById("settings-local").onclick = () => selectSection("sec-appearance");
  document.getElementById("settings-network").onclick = () => selectSection("sec-tls");
  selectSection("sec-appearance");

  // 0. Görünüm (Açık / Koyu Tema)
  const applyThemeChoice = async (mode) => {
    applyThemeDom(mode);
    updateHeaderAccent("settings", getSnap?.());
    if (api?.set_ui_theme) {
      const res = await api.set_ui_theme(mode);
      if (res.veri) applySnap(res.veri);
      showToast(res.mesaj, "info");
    }
  };
  document.getElementById("btn-theme-dark")?.addEventListener("click", () => applyThemeChoice("dark"));
  document.getElementById("btn-theme-light")?.addEventListener("click", () => applyThemeChoice("light"));

  // 1. Portlar
  const httpInp = document.getElementById("set-http-port");
  const socksInp = document.getElementById("set-socks-port");
  httpInp?.addEventListener("input", () => setErr("set-http-port", "err-http-port", ""));
  socksInp?.addEventListener("input", () => setErr("set-socks-port", "err-socks-port", ""));

  document.getElementById("btn-save-ports")?.addEventListener("click", async () => {
    setErr("set-http-port", "err-http-port", "");
    setErr("set-socks-port", "err-socks-port", "");
    const res = await api.save_ports(httpInp.value, socksInp.value);
    if (!res.ok) {
      if (res.veri?.field === "http_port") setErr("set-http-port", "err-http-port", res.mesaj);
      else if (res.veri?.field === "socks_port") setErr("set-socks-port", "err-socks-port", res.mesaj);
      showToast(res.mesaj, "error");
      return;
    }
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "success");
  });

  // 2. Cihaz Erişimi & Hız
  const allowNew = document.getElementById("set-allow-new");
  allowNew?.addEventListener("change", async () => {
    const res = await api.set_allow_new_devices(allowNew.checked);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "info");
  });

  const speedInp = document.getElementById("set-global-speed");
  speedInp?.addEventListener("input", () => setErr("set-global-speed", "err-global-speed", ""));
  document.getElementById("btn-save-speed")?.addEventListener("click", async () => {
    setErr("set-global-speed", "err-global-speed", "");
    const res = await api.set_global_speed_limit(speedInp.value);
    if (!res.ok) {
      setErr("set-global-speed", "err-global-speed", res.mesaj);
      return;
    }
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "success");
  });

  // 3. Sadece IPv4 + Yerel DNS Önbelleği + PAC kopyalama
  document.getElementById("btn-copy-pac")?.addEventListener("click", () => {
    if (latestPacUrl) copyToClipboard(latestPacUrl, "Otomatik Proxy (PAC) adresi");
  });

  const ipv4Chk = document.getElementById("set-ipv4-only");
  ipv4Chk?.addEventListener("change", async () => {
    const res = await api.set_ipv4_only(ipv4Chk.checked);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "info");
  });

  const dnsChk = document.getElementById("set-dns-cache");
  dnsChk?.addEventListener("change", async () => {
    const res = await api.set_dns_cache(dnsChk.checked);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "info");
  });

  document.getElementById("btn-clear-dns")?.addEventListener("click", async () => {
    const res = await api.clear_dns_cache();
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "success");
  });

  // 4. Kimlik Doğrulama (şifre göster/gizle dahil)
  const authChk = document.getElementById("set-auth-enabled");
  const userInp = document.getElementById("set-auth-user");
  const passInp = document.getElementById("set-auth-pass");
  const btnEye = document.getElementById("btn-toggle-pass");

  btnEye?.addEventListener("click", () => {
    const showing = passInp.type === "text";
    passInp.type = showing ? "password" : "text";
    btnEye.querySelector("use").setAttribute("href", showing ? "#i-eye" : "#i-eye-off");
  });

  const commitAuth = async () => {
    setErr(null, "err-auth", "");
    userInp.classList.remove("is-error");
    passInp.classList.remove("is-error");
    const res = await api.save_auth(authChk.checked, userInp.value, passInp.value);
    if (!res.ok) {
      authChk.checked = false;
      if (!userInp.value.trim()) userInp.classList.add("is-error");
      if (!passInp.value.trim()) passInp.classList.add("is-error");
      setErr(null, "err-auth", res.mesaj);
      showToast(res.mesaj, "warning");
      return;
    }
    passInp.value = "";
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "success");
  };

  authChk?.addEventListener("change", commitAuth);
  document.getElementById("btn-save-auth")?.addEventListener("click", commitAuth);

  // 5. TTL ve Rota Kontrolü + Tek Tıkla TTL 65 / Orijinal 128
  const btnFixTtl = document.getElementById("btn-fix-ttl65");
  btnFixTtl?.addEventListener("click", async () => {
    setBtnBusy(btnFixTtl, true, "Uygulanıyor...");
    try {
      const res = await api.fix_ttl_65();
      if (res.veri?.snapshot) applySnap(res.veri.snapshot);
      showToast(res.mesaj, res.ok ? "success" : "warning");
    } finally {
      setBtnBusy(btnFixTtl, false);
    }
  });

  const btnResetTtl = document.getElementById("btn-reset-ttl128");
  btnResetTtl?.addEventListener("click", async () => {
    setBtnBusy(btnResetTtl, true, "Döndürülüyor...");
    try {
      const res = await api.reset_ttl_default();
      if (res.veri?.snapshot) applySnap(res.veri.snapshot);
      showToast(res.mesaj, res.ok ? "success" : "warning");
    } finally {
      setBtnBusy(btnResetTtl, false);
    }
  });

  const btnRecheck = document.getElementById("btn-recheck-leaks");
  btnRecheck?.addEventListener("click", async () => {
    setBtnBusy(btnRecheck, true, "Denetleniyor...");
    try {
      const res = await api.recheck_leaks();
      if (res.veri?.snapshot) applySnap(res.veri.snapshot);
      showToast(res.mesaj, res.ok ? "success" : "error");
    } finally {
      setBtnBusy(btnRecheck, false);
    }
  });
  document.getElementById("btn-copy-fix")?.addEventListener("click", () => {
    if (latestFixCmd) copyToClipboard(latestFixCmd, "TTL düzeltme komutu");
  });

  // 6. Windows Entegrasyonu & Bildirimler
  const startupChk = document.getElementById("set-startup");
  startupChk?.addEventListener("change", async () => {
    const res = await api.set_startup(startupChk.checked);
    if (!res.ok) startupChk.checked = !startupChk.checked;
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, res.ok ? "success" : "error");
  });

  document.getElementById("set-speedtest-light").onchange = async e => {
    const res = await api.set_speedtest_light(e.target.checked);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj,res.ok ? "success" : "error");
  };
  document.getElementById("set-portal-required").onchange = async e => {
    const res = await api.set_proxy_requires_portal(e.target.checked);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj,res.ok ? "success" : "error");
  };
  const autoStartChk = document.getElementById("set-auto-start");
  autoStartChk?.addEventListener("change", async () => {
    const res = await api.set_auto_start_on_launch(autoStartChk.checked);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "info");
  });

  const trayNotifChk = document.getElementById("set-tray-notif");
  trayNotifChk?.addEventListener("change", async () => {
    const res = await api.set_tray_notifications(trayNotifChk.checked);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "info");
  });

  const btnFw = document.getElementById("btn-add-firewall");
  btnFw?.addEventListener("click", async () => {
    setBtnBusy(btnFw, true, "İzin isteniyor...");
    try {
      const res = await api.add_firewall_rules();
      showToast(res.mesaj, res.ok ? "success" : "warning");
    } finally {
      setBtnBusy(btnFw, false);
    }
  });

  document.getElementById("btn-min-tray")?.addEventListener("click", async () => {
    const res = await api.minimize_to_tray();
    if (!res.ok) showToast(res.mesaj, "warning");
  });

  // 7. Yedekle / Geri Yükle (.zip)
  const btnExp = document.getElementById("btn-backup-export");
  btnExp?.addEventListener("click", async () => {
    setBtnBusy(btnExp, true, "Yedekleniyor...");
    try {
      const res = await api.export_backup("");
      if (!res.veri?.cancelled) showToast(res.mesaj, res.ok ? "success" : "error");
    } finally {
      setBtnBusy(btnExp, false);
    }
  });

  const btnImp = document.getElementById("btn-backup-import");
  btnImp?.addEventListener("click", () => {
    const doImport = async () => {
      setBtnBusy(btnImp, true, "Yükleniyor...");
      try {
        const res = await api.import_backup("");
        if (!res.veri?.cancelled) {
          if (res.veri?.snapshot) applySnap(res.veri.snapshot);
          showToast(res.mesaj, res.ok ? "success" : "error");
        }
      } finally {
        setBtnBusy(btnImp, false);
      }
    };
    if (openPromptModal) {
      openPromptModal({
        title: "Yedekten Geri Yükle",
        bodyHtml: "Seçeceğiniz .zip yedek dosyasındaki ayarlar, cihaz adları, engeller ve kullanım verileri mevcut ayarların üzerine yazılacak. Devam edilsin mi?",
        confirmText: "Dosya Seç",
        onConfirm: async () => {
          setTimeout(doImport, 20);
          return null;
        },
      });
    } else {
      doImport();
    }
  });
}

export function jumpToLeakSection() {
  document.querySelector('[data-sec="sec-leak"]').click();
}

function hydrateIfUnfocused(id, value) {
  const el = document.getElementById(id);
  if (!el || document.activeElement === el) return;
  const str = String(value ?? "");
  if (el.value !== str) el.value = str;
}

export function renderSettings(snap) {
  const s = snap.settings;
  if (!s) return;

  hydrateIfUnfocused("set-http-port", s.http_port);
  hydrateIfUnfocused("set-socks-port", s.socks_port);
  hydrateIfUnfocused("set-global-speed", s.global_speed_limit_mbps);
  hydrateIfUnfocused("set-auth-user", s.auth_user);
  document.getElementById("set-auth-pass").placeholder = s.has_saved_password ? "Kayıtlı • değiştirmek için yazın" : "Şifre";

  document.getElementById("set-http-port").disabled = snap.running;
  document.getElementById("set-socks-port").disabled = snap.running;
  document.getElementById("btn-save-ports").disabled = snap.running;
  document.getElementById("set-port-lock-note").classList.toggle("hidden", !snap.running);

  const hsOn = snap.hotspot?.status === "açık" && Boolean(snap.hotspot.ip);
  const listenEl = document.getElementById("set-listen-info");
  listenEl.textContent = hsOn
    ? `Dinleme: Mobil Etkin Nokta (${snap.hotspot.ip}) — otomatik`
    : "Dinleme: Mobil Etkin Nokta kapalı — otomatik";
  listenEl.style.color = hsOn ? "" : "var(--warning)";

  latestPacUrl = snap.pac_url || "";
  const pacEl = document.getElementById("set-pac-url");
  const btnPac = document.getElementById("btn-copy-pac");
  if (pacEl) pacEl.textContent = latestPacUrl || "Hotspot açılınca hazır olur";
  if (btnPac) btnPac.disabled = !latestPacUrl;

  document.getElementById("set-allow-new").checked = Boolean(s.allow_new_devices);
  document.getElementById("set-ipv4-only").checked = Boolean(s.ipv4_only);
  const dnsChk = document.getElementById("set-dns-cache");
  if (dnsChk) dnsChk.checked = Boolean(s.dns_cache_enabled);
  const dnsBadge = document.getElementById("set-dns-badge");
  if (dnsBadge && snap.dns_cache) {
    dnsBadge.textContent = `${snap.dns_cache.entries} kayıt • ${snap.dns_cache.hits} isabet`;
  }
  document.getElementById("set-auth-enabled").checked = Boolean(s.auth_enabled);
  document.getElementById("set-startup").checked = Boolean(s.startup_enabled);
  const autoStartChk = document.getElementById("set-auto-start");
  document.getElementById("set-speedtest-light").checked = !!s.speedtest_light;
  document.getElementById("set-portal-required").checked = !!s.proxy_requires_portal;
  if (autoStartChk) autoStartChk.checked = Boolean(s.auto_start_on_launch);
  const trayNotifChk = document.getElementById("set-tray-notif");
  if (trayNotifChk) trayNotifChk.checked = Boolean(s.tray_notifications);

  const authBadge = document.getElementById("set-auth-badge");
  authBadge.textContent = s.auth_enabled ? `Aktif (${s.auth_user})` : "Kapalı";
  authBadge.className = s.auth_enabled ? "badge badge-cyan" : "badge badge-muted";

  // Sızıntı & TTL sonuçları
  const l = snap.leaks;
  if (l?.failed) {
    for (const id of ["leak-ttl4","leak-ttl6","leak-vpn","leak-v6"]) {
      const el = document.getElementById(id);
      el.textContent = "Doğrulanamadı";
      el.className = "leak-v warn";
    }
    document.getElementById("leak-fix-box").classList.add("hidden");
  }
  if (l && l.checked) {
    const t4 = document.getElementById("leak-ttl4");
    t4.textContent = l.ipv4_ttl !== null ? String(l.ipv4_ttl) : "Okunamadı";
    t4.className = `leak-v ${l.ipv4_ttl === 65 ? "ok" : "bad"}`;

    const t6 = document.getElementById("leak-ttl6");
    t6.textContent = l.ipv6_ttl !== null ? String(l.ipv6_ttl) : "Okunamadı";
    t6.className = `leak-v ${l.ipv6_ttl === 65 ? "ok" : "bad"}`;

    const vpn = document.getElementById("leak-vpn");
    vpn.textContent = l.vpn_active ? `Aktif (${l.vpn_name})` : "Aktif VPN yok";
    vpn.className = `leak-v ${l.vpn_active ? "ok" : ""}`;

    const v6 = document.getElementById("leak-v6");
    v6.textContent = l.ipv6_exit ? "Algılandı (Sadece IPv4 önerilir)" : "Varsayılan rota görülmedi";
    v6.className = `leak-v ${l.ipv6_exit ? "warn" : "ok"}`;

    latestFixCmd = l.fix_cmd || "";
    const fixBox = document.getElementById("leak-fix-box");
    const btnCopy = document.getElementById("btn-copy-fix");
    const btnFix = document.getElementById("btn-fix-ttl65");
    const btnReset = document.getElementById("btn-reset-ttl128");
    const already128 = l.ipv4_ttl === 128 && l.ipv6_ttl === 128;
    if (btnReset) {
      btnReset.disabled = already128;
      btnReset.title = already128 ? "TTL zaten Windows orijinal varsayılanında (128)" : "IPv4 TTL ve IPv6 Hop Limit değerlerini Windows varsayılanına (128) döndür";
    }
    if (latestFixCmd) {
      document.getElementById("leak-fix-cmd").textContent = latestFixCmd;
      fixBox.classList.remove("hidden");
      btnCopy.classList.remove("hidden");
      btnFix?.classList.remove("hidden");
    } else {
      fixBox.classList.add("hidden");
      btnCopy.classList.add("hidden");
      btnFix?.classList.add("hidden");
    }
  }
}
