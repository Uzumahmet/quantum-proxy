// Üst durum kartı (Hero), sekme + durum renk geçişi, açık/koyu tema senkronu ve başlık çubuğu rengi

import { copyToClipboard, setBtnBusy, showToast } from "./toast.js";

const DARK_TEXT_HEX = "#E4E8F2";
const LIGHT_TEXT_HEX = "#151C2C";

let apiRef = null;
let curPageKey = "devices";
let curTheme = "dark";
let lastHeaderSig = "";
let curRgb = [0x7a, 0x30, 0x41];
let captionTimer = null;
let hasSentInitialCaption = false;

function hexToRgb(hex) {
  const h = String(hex || "#7A3041").replace("#", "");
  return [
    parseInt(h.slice(0, 2), 16) || 0,
    parseInt(h.slice(2, 4), 16) || 0,
    parseInt(h.slice(4, 6), 16) || 0,
  ];
}

function rgbToHex([r, g, b]) {
  const h = (n) => Math.max(0, Math.min(255, Math.round(n))).toString(16).padStart(2, "0");
  return `#${h(r)}${h(g)}${h(b)}`;
}

// Bulunulan sekmeye, özelliğin açık/kapalı durumuna ve temaya göre üst gradyan renk çiftini seçer
export function getHeaderPalette(pageKey, snap, theme) {
  const isLight = theme === "light";
  const running = Boolean(snap?.running);
  const vpnState = snap?.vpn?.state || "Kesildi";
  const abOn = snap?.adblock ? Boolean(snap.adblock.enabled) : true;
  const blkCount = Array.isArray(snap?.blocked) ? snap.blocked.length : 0;
  const stRunning = Boolean(snap?.speedtest?.running);

  if (pageKey === "vpn") {
    if (vpnState === "Bağlı") return isLight ? ["#DDD3F7", "#EAE3FA"] : ["#5B438A", "#3F346B"];
    if (vpnState === "Bağlanıyor") return isLight ? ["#F6E5C7", "#F8EEDB"] : ["#7C5A34", "#5B4329"];
    return isLight ? ["#E4DFEE", "#EEEBF5"] : ["#493957", "#322A40"];
  }
  if (pageKey === "adblock") {
    if (abOn) return isLight ? ["#CBE4F9", "#DDEFFA"] : ["#22578A", "#21406A"];
    return isLight ? ["#F2D6DE", "#F5E4E9"] : ["#753849", "#522A38"];
  }
  if (pageKey === "domains") {
    return isLight ? ["#D5E3F4", "#E3ECF7"] : ["#2B4E73", "#233C59"];
  }
  if (pageKey === "blocked") {
    if (blkCount > 0) return isLight ? ["#EED8E0", "#F3E6EB"] : ["#6B394A", "#4C2B39"];
    return isLight ? ["#E3E1EC", "#ECEBF3"] : ["#443B54", "#302C40"];
  }
  if (pageKey === "history") {
    return isLight ? ["#D0E8F0", "#E0F0F5"] : ["#275C6E", "#234559"];
  }
  if (pageKey === "speedtest") {
    if (stRunning) return isLight ? ["#C6ECF4", "#DAF3F8"] : ["#1E6F7E", "#284E75"];
    return isLight ? ["#D1E4F7", "#E1EDF9"] : ["#27527A", "#223F60"];
  }
  if (pageKey === "settings") {
    return isLight ? ["#DCE2EE", "#E8ECF4"] : ["#3A435D", "#2A3248"];
  }
  if (["overview","network","pcfilter","guests","accounts","traffic","diagnostics","about"].includes(pageKey))
    return isLight ? ["#dae6fb","#eef3ff"] : ["#243258","#192339"];
  if (running) return isLight ? ["#CBECE6", "#DCF2EE"] : ["#246A67", "#29526D"];
  return isLight ? ["#F2D4DC", "#F5E2E7"] : ["#7A3041", "#5A2A38"];
}

function animateCaptionColor(targetHex, isDark) {
  const targetRgb = hexToRgb(targetHex);
  const textHex = isDark ? DARK_TEXT_HEX : LIGHT_TEXT_HEX;

  if (captionTimer) {
    clearInterval(captionTimer);
    captionTimer = null;
  }
  if (!apiRef?.baslik_rengi) {
    curRgb = [...targetRgb];
    return;
  }
  if (!hasSentInitialCaption) {
    hasSentInitialCaption = true;
    curRgb = [...targetRgb];
    apiRef.baslik_rengi(targetHex, textHex, isDark).catch(() => {});
    return;
  }
  const start = [...curRgb];
  const steps = 10; // 10 x 55 ms = 550 ms (CSS geçişiyle eşzamanlı)
  let step = 0;
  captionTimer = setInterval(() => {
    step += 1;
    const t = step / steps;
    const ease = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
    curRgb = [
      start[0] + (targetRgb[0] - start[0]) * ease,
      start[1] + (targetRgb[1] - start[1]) * ease,
      start[2] + (targetRgb[2] - start[2]) * ease,
    ];
    apiRef.baslik_rengi(rgbToHex(curRgb), textHex, isDark).catch(() => {});
    if (step >= steps) {
      clearInterval(captionTimer);
      captionTimer = null;
      curRgb = [...targetRgb];
    }
  }, 55);
}

export function applyThemeDom(theme) {
  const system = document.body.dataset.system === "true";
  if (system) theme = matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  const norm = theme === "light" ? "light" : "dark";
  curTheme = norm;
  document.body.dataset.theme = norm;
  try {
    localStorage.setItem("qp_theme", norm);
  } catch { /* yerel depolama kapalıysa geç */ }

  const icoUse = document.getElementById("theme-toggle-ico");
  const btn = document.getElementById("btn-toggle-theme");
  if (icoUse) icoUse.setAttribute("href", norm === "light" ? "#i-moon" : "#i-sun");
  if (btn) btn.title = norm === "light" ? "Koyu temaya geç" : "Açık temaya geç";

  document.getElementById("btn-theme-system")?.classList.toggle("active", system);
  document.getElementById("btn-theme-dark")?.classList.toggle("active", !system && norm === "dark");
  document.getElementById("btn-theme-light")?.classList.toggle("active", !system && norm === "light");
}

export function updateHeaderAccent(pageKey, snap) {
  if (pageKey) curPageKey = pageKey;
  const [c1, c2] = getHeaderPalette(curPageKey, snap, curTheme);
  const sig = `${curTheme}|${c1}|${c2}`;
  if (sig === lastHeaderSig) return;
  lastHeaderSig = sig;

  document.body.style.setProperty("--ust-renk", c1);
  document.body.style.setProperty("--ust-renk-2", c2);
  animateCaptionColor(c1, curTheme !== "light");
}

function formatUptime(sec) {
  const s = Math.max(0, Math.floor(sec || 0));
  const hrs = Math.floor(s / 3600);
  const mins = Math.floor((s % 3600) / 60);
  const rem = s % 60;
  return hrs > 0 ? `${hrs} sa ${mins} dk ${rem} sn` : `${mins} dk ${rem} sn`;
}

export function initHero({ api, getSnap, applySnap, onOpenInfo, onJumpLeaks, onJumpVpn, openHotspotPrompt }) {
  apiRef = api;
  try {
    const saved = localStorage.getItem("qp_theme");
    if (saved === "light" || saved === "dark") applyThemeDom(saved);
  } catch { /* geç */ }

  const btnToggle = document.getElementById("btn-toggle-proxy");
  const btnStartAll = document.getElementById("btn-start-all");
  const btnCopyAddr = document.getElementById("btn-copy-addr");
  const btnOpenHs = document.getElementById("btn-open-hotspot");
  const btnDikkat = document.getElementById("btn-dikkat");
  const btnTheme = document.getElementById("btn-toggle-theme");

  btnTheme?.addEventListener("click", async () => {
    const nextTheme = curTheme === "light" ? "dark" : "light";
    applyThemeDom(nextTheme);
    updateHeaderAccent(curPageKey, getSnap?.());
    if (api?.set_ui_theme) {
      const res = await api.set_ui_theme(nextTheme);
      if (res.veri) applySnap(res.veri);
      showToast(res.mesaj, "info");
    }
  });

  btnStartAll?.addEventListener("click", async () => {
    setBtnBusy(btnStartAll, true, "Hazırlanıyor...");
    try {
      const res = await api.start_all();
      if (res.ok) {
        if (res.veri) applySnap(res.veri);
        showToast(res.mesaj, "success");
      } else if (res.veri && res.veri.need_hotspot) {
        openHotspotPrompt();
      } else {
        showToast(res.mesaj, "error");
      }
    } finally {
      setBtnBusy(btnStartAll, false);
    }
  });

  document.getElementById("btn-info-top")?.addEventListener("click", () => onOpenInfo(false));
  document.getElementById("btn-info-side")?.addEventListener("click", () => onOpenInfo(false));
  document.getElementById("vpn-pill")?.addEventListener("click", () => onJumpVpn?.());
  btnDikkat?.addEventListener("click", onJumpLeaks);

  btnOpenHs?.addEventListener("click", async () => {
    const res = await api.open_hotspot_settings();
    showToast(res.mesaj, res.ok ? "info" : "error");
  });

  btnCopyAddr?.addEventListener("click", () => {
    const snap = getSnap();
    if (!snap || snap.hotspot.status !== "açık" || !snap.hotspot.ip) return;
    const text = `Adres: ${snap.hotspot.ip}  Port: ${snap.settings.http_port}`;
    copyToClipboard(text);
  });

  btnToggle?.addEventListener("click", async () => {
    const snap = getSnap();
    if (!snap) return;
    if (snap.running) {
      const res = await api.stop_proxy();
      if (res.veri) applySnap(res.veri);
      showToast(res.mesaj, res.ok ? "info" : "error");
      return;
    }
    if (snap.waiting_for_hotspot) {
      const res = await api.cancel_hotspot_wait();
      if (res.veri) applySnap(res.veri);
      showToast(res.mesaj, "info");
      return;
    }
    const res = await api.start_proxy();
    if (res.ok) {
      if (res.veri) applySnap(res.veri);
      showToast(res.mesaj, "success");
    } else if (res.veri && res.veri.need_hotspot) {
      openHotspotPrompt();
    } else {
      showToast(res.mesaj, "error");
    }
  });
}

export function renderHero(snap, activePage) {
  const isRunning = Boolean(snap.running);
  const status = (isRunning || snap.guest?.active || snap.network?.native?.active) ? "running" : "stopped";
  if (document.body.dataset.state !== status) document.body.dataset.state=status;
  if (snap.settings?.ui_theme && (document.body.dataset.system==="true" || curTheme!==snap.settings.ui_theme || !document.getElementById("theme-toggle-ico").hasAttribute("href"))) {
    applyThemeDom(snap.settings.ui_theme);
  }
  updateHeaderAccent(activePage || curPageKey, snap);

  const titleEl = document.getElementById("hero-status-title");
  const uptimeEl = document.getElementById("hero-uptime");
  const btnToggle = document.getElementById("btn-toggle-proxy");
  const lblToggle = document.getElementById("btn-toggle-label");
  const useToggle = btnToggle?.querySelector("use");

  if (isRunning) {
    titleEl.textContent = "Proxy açık";
    uptimeEl.textContent = formatUptime(snap.uptime_sec);
    lblToggle.textContent = "Durdur";
    btnToggle.classList.add("btn-stop");
    useToggle?.setAttribute("href", "#i-stop");
  } else if (snap.waiting_for_hotspot) {
    titleEl.textContent = "Hotspot Bekleniyor";
    uptimeEl.textContent = "Mobil erişim noktası açılınca otomatik başlayacak...";
    lblToggle.textContent = "İptal";
    btnToggle.classList.add("btn-stop");
    useToggle?.setAttribute("href", "#i-x");
  } else {
    titleEl.textContent = snap.guest?.active ? "Proxy açık" : snap.network?.native?.active ? "Yönlendirme açık" : "Bu bilgisayar";
    uptimeEl.textContent = snap.network?.native?.active ? "Uygulamalar için özel hat seçimi" : "Windows bağlantısı";
    lblToggle.textContent = "Başlat";
    btnToggle.classList.remove("btn-stop");
    useToggle?.setAttribute("href", "#i-play");
  }

  const btnStartAll = document.getElementById("btn-start-all");
  if (btnStartAll) {
    const bothReady = isRunning && snap.vpn?.state === "Bağlı";
    btnStartAll.classList.toggle("hidden", bothReady || Boolean(snap.waiting_for_hotspot));
  }

  const spd = Number(snap.speed_total_mbps || 0).toFixed(2);
  if (activePage === "overview" && document.getElementById("hero-speed").dataset.value!==spd) {
    document.getElementById("hero-speed").dataset.value=spd;
    document.getElementById("hero-speed").innerHTML = `${spd} <small>Mbps</small>`;
  }
  document.getElementById("hero-data").textContent = snap.total_bytes_fmt || "0 B";

  // Hotspot rozeti + Aç düğmesi
  const hsOn = snap.hotspot.status === "açık" && Boolean(snap.hotspot.ip);
  const hsPill = document.getElementById("hotspot-pill");
  const hsText = document.getElementById("hotspot-text");
  const btnOpenHs = document.getElementById("btn-open-hotspot");
  hsPill.classList.toggle("pill-on", hsOn);
  hsPill.classList.toggle("pill-warn", !hsOn);
  hsText.textContent = hsOn ? "Mobil erişim noktası: Açık" : "Mobil erişim noktası: Kapalı";
  btnOpenHs.classList.toggle("hidden", hsOn);

  // Sızıntı / TTL Dikkat rozeti
  const btnDikkat = document.getElementById("btn-dikkat");
  btnDikkat.classList.toggle("hidden", !snap.leaks?.has_warning);

  // Üst çubuk ve sol menü renkli VPN durum göstergesi
  if (snap.vpn) {
    const vState = snap.vpn.state || "Kesildi";
    const vCls = vState === "Bağlı" ? "is-on" : vState === "Bağlanıyor" ? "is-mid" : "is-off";
    const vPill = document.getElementById("vpn-pill");
    const vDot = document.getElementById("vpn-pill-dot");
    const vTxt = document.getElementById("vpn-pill-text");
    const navDot = document.getElementById("nav-vpn-dot");
    if (vPill) vPill.className = `status-pill vpn-pill ${vCls}`;
    if (vDot) vDot.className = `vpn-dot ${vCls}`;
    if (vTxt) vTxt.textContent = vState === "Bağlanıyor" ? "VPN: Bağlanıyor..." : `VPN: ${vState}`;
    if (navDot) navDot.className = `vpn-dot ${vCls}`;
  }

  // Sol adres kartı
  const addrCard = document.getElementById("addr-card");
  addrCard.classList.toggle("is-on", hsOn);
  document.getElementById("addr-host").textContent = hsOn ? snap.hotspot.ip : "Hotspot kapalı";
  document.getElementById("addr-port").textContent = String(snap.settings.http_port);
  document.getElementById("btn-copy-addr").disabled = !hsOn;

  // Kenar çubuğu sayaç rozetleri
  const devBadge = document.getElementById("nav-badge-devices");
  const devCount = snap.devices.length;
  devBadge.textContent = String(devCount);
  devBadge.classList.toggle("hidden", devCount === 0);

  const blkBadge = document.getElementById("nav-badge-blocked");
  const blkCount = snap.blocked.length;
  blkBadge.textContent = String(blkCount);
  blkBadge.classList.toggle("hidden", blkCount === 0);
}
