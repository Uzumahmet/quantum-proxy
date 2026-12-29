import { initCertificates, renderCertificate } from "./certificates.js";
import { initPanels, renderPanels } from "./panels.js";
// Quantum Proxy ana ön yüz giriş noktası: SVG sprite, splash buğu açılışı, 1 sn snapshot ve sayfa yönlendirme

import { initModals, openInfoModal, openPromptModal } from "./modal.js";
import { initAdblock, renderAdblock, renderLocal } from "./render_adblock.js";
import { initBlocked, renderBlocked } from "./render_blocked.js";
import { initDevices, renderDevices } from "./render_devices.js";
import { initDomains, renderDomains } from "./render_domains.js";
import { applyThemeDom, initHero, renderHero, updateHeaderAccent } from "./render_hero.js";
import { initHistory, renderHistory } from "./render_history.js";
import { initSettings, jumpToLeakSection, renderSettings } from "./render_settings.js";
import { initSpeedtest, renderSpeedtest, stopFastPoll } from "./render_speedtest.js";
import { initVpn, onVpnTabActivated, openVpnSetupModal, renderVpn } from "./render_vpn.js";
import { showToast } from "./toast.js";

import { initLanguage, translate } from "./language.js";
import { initGuests, renderGuests, renderQuick } from "./guests.js";
import { renderNetwork, initNetwork } from "./network.js";
import { renderOverview } from "./dashboard.js";
const SPLASH_MIN_MS = 500;
const splashStartedAt = performance.now();

let api = null;
let currentSnap = null;
let activePage = "overview";
let splashDismissed = false;
let legacyPromptShown = false;


// Harici adreslere yönlenmeyi kesin olarak engelle
window.open = () => null;
document.addEventListener("click", (e) => {
  const a = e.target.closest("a[href]");
  if (a) e.preventDefault();
});

async function loadSvgSprite() {
  try {
    const res = await fetch("assets/icons.svg");
    if (res.ok) {
      document.getElementById("svg-sprite").innerHTML = await res.text();
    }
  } catch { /* yerel sprite yüklenemezse sessizce geç */ }
}

function moveNavIndicator(pageKey) {
  const nav = document.getElementById("sidebar-nav");
  const ind = document.getElementById("nav-indicator");
  const target = nav?.querySelector(`.nav-item[data-page="${pageKey}"]`);
  if (!ind || !target) return;
  ind.style.transform = `translateY(${target.offsetTop}px)`;
}

function showPage(pageKey) {
  if (pageKey === activePage) return;
  const oldEl = document.getElementById(`page-${activePage}`);
  const newEl = document.getElementById(`page-${pageKey}`);
  if (!newEl) return;

  if (activePage === "diagnostics") document.getElementById("diag-online-result").textContent = "";
  if (activePage === "speedtest") stopFastPoll();
  activePage = pageKey;
  document.querySelectorAll("#sidebar-nav .nav-item").forEach((btn) => {
    const isAct = btn.dataset.page === pageKey;
    btn.classList.toggle("active", isAct);
    btn.setAttribute("aria-selected", isAct ? "true" : "false");
  });
  moveNavIndicator(pageKey);
  updateHeaderAccent(pageKey, currentSnap);

  if (oldEl) {
    oldEl.classList.remove("active");
    oldEl.classList.add("is-leaving");
    setTimeout(() => oldEl.classList.remove("is-leaving"), 130);
  }
  setTimeout(() => {
    if (pageKey !== activePage) return;
    newEl.classList.remove("is-leaving");
    newEl.classList.add("active");
    if (currentSnap) renderAll(currentSnap);
    if (pageKey === "vpn") onVpnTabActivated(currentSnap);
    if (["network","settings"].includes(pageKey) && !Object.keys(currentSnap?.network?.lines || {}).length)
      document.getElementById("net-scan").click();
  }, 95);
}

function dismissSplash() {
  if (splashDismissed) return;
  splashDismissed = true;
  const splash = document.getElementById("splash");
  const shell = document.getElementById("app-shell");
  if (splash) splash.classList.add("is-revealing");
  if (shell) shell.classList.remove("is-blurred");
  setTimeout(() => splash?.remove(), 950);
}

function maybeFinishSplash(snap) {
  if (splashDismissed) return;
  if (snap.init_error) {
    document.getElementById("splash-err-msg").textContent = snap.init_error;
    document.getElementById("splash-err-box").classList.remove("hidden");
    return;
  }
  if (!snap.ready) return;
  const elapsed = performance.now() - splashStartedAt;
  const wait = Math.max(0, SPLASH_MIN_MS - elapsed);
  document.getElementById("splash-status").textContent = "Hazır — Quantum Proxy açılıyor...";
  setTimeout(dismissSplash, wait);
}

function renderAll(snap) {
  currentSnap = snap;
  renderQuick(snap.guest,snap.hotspot);
  const pendingAccounts = snap.guest?.accounts?.filter(u=>u.status==="pending").length || 0;
  const accountBadge = document.getElementById("accounts-badge");
  accountBadge.textContent = pendingAccounts;
  accountBadge.classList.toggle("hidden", !pendingAccounts);
  if (["guests","accounts","settings"].includes(activePage)) renderGuests(snap.guest);
  else {
    const badge = document.getElementById("guest-badge");
    badge.textContent = snap.guest.waiting;
    badge.classList.toggle("hidden", !snap.guest.waiting);
  }
  if (activePage === "guests") {
    const c = snap.certificate;
    document.getElementById("portal-validity").textContent = c?.valid ? "HTTPS · Geçerli " + (c.expires || "") : c?.busy ? "Sertifika bekleniyor…" : "HTTPS ayarlarını kontrol edin";
  }
  if (activePage === "settings") renderCertificate(snap.certificate,snap.guest.config);
  renderPanels(snap,activePage);

  // Özel başlık çubuğu yalnızca frameless modda gösterilir
  document.getElementById("custom-titlebar")?.classList.toggle("hidden", !snap.frameless);

  renderHero(snap, activePage);
  if (["network","overview","settings"].includes(activePage)) renderNetwork(snap.network,snap.running);
  if (activePage === "diagnostics") {
    const l = snap.leaks;
    const notices = document.getElementById("diag-notices");
    const items = (snap.recent_notices || []).map(([at,msg]) => at+" · "+msg);
    notices.textContent = items.join("\n") || "Henüz bildirim yok.";
    document.getElementById("diag-result").textContent =
      (l.failed ? "Yerel kontrol başarısız." : l.checked ? "Yerel kontrol tamamlandı." : "Kontrol bekleniyor.") +
      (l.last_success ? " Son başarılı kontrol " + new Date(l.last_success*1000).toLocaleString("tr-TR") : "") +
      " TTL, VPN bağdaştırıcısı ve IPv6 rotası incelenir. Dış IP ve DNS çıkışı doğrulanmaz.";
  }
  if (activePage === "overview") renderOverview(snap);
  const renderPage = {
    devices: renderDevices, vpn: renderVpn, adblock: renderAdblock, pcfilter: renderLocal,
    domains: renderDomains, blocked: renderBlocked, history: renderHistory,
    speedtest: renderSpeedtest, settings: renderSettings,
  };
  renderPage[activePage]?.(snap);
  if (document.documentElement.lang === "en") {
    translate(document.querySelector(".hero"));
    if (["overview","network"].includes(activePage)) translate(document.getElementById("page-"+activePage));
  }

  if (Array.isArray(snap.notices)) {
    for (const n of snap.notices) {
      showToast(n.mesaj, n.kind || "info");
    }
  }

  if (snap.legacy_history_prompt && !legacyPromptShown) {
    legacyPromptShown = true;
    openPromptModal({
      title: "Eski site geçmişi bulundu",
      bodyHtml: "Eski sürümlerden kalma site geçmişi dosyası bulundu. Silinsin mi?",
      confirmText: "Sil",
      cancelText: "Kalsın",
      onConfirm: async () => {
        const res = await api.legacy_history_answer(true);
        if (res.veri) renderAll(res.veri);
        showToast(res.mesaj, res.ok ? "success" : "error");
        return null;
      },
      onCancel: async () => {
        const res = await api.legacy_history_answer(false);
        if (res.veri) renderAll(res.veri);
        showToast(res.mesaj, "info");
      },
    });
  }
}

function openHotspotPrompt() {
  openPromptModal({
    title: "Mobil erişim noktası kapalı",
    bodyHtml: "Bağlı cihazların manuel proxy hizmeti için mobil etkin nokta gerekir. Windows Mobil Etkin Nokta ayarını açıp hazır olunca proxy otomatik başlatılsın mı?",
    confirmText: "Aç ve bekle",
    onConfirm: async () => {
      const res = await api.open_hotspot_and_wait();
      if (res.veri) renderAll(res.veri);
      showToast(res.mesaj, res.ok ? "info" : "error");
      return null;
    },
  });
}

async function pollSnapshot() {
  if (!api) return;
  try {
    const snap = await api.snapshot();
    if (!snap) throw new Error("Durum verisi alınamadı");
    if (snap) {
      renderAll(snap);
      document.getElementById("stale").classList.add("hidden");
      maybeFinishSplash(snap);
    }
  } catch (err) {
    document.getElementById("stale").classList.remove("hidden");
    document.getElementById("live-state").textContent = "Veri güncel değil";
    if (!splashDismissed) {
      document.getElementById("splash-err-msg").textContent = `Bağlantı hatası: ${err}`;
      document.getElementById("splash-err-box").classList.remove("hidden");
    }
  }
}

function bindChrome() {
  document.getElementById("btn-splash-force")?.addEventListener("click", dismissSplash);
  document.querySelectorAll("#sidebar-nav .nav-item").forEach((btn) => {
    btn.addEventListener("click", () => showPage(btn.dataset.page));
  });
  window.addEventListener("resize", () => moveNavIndicator(activePage));

  document.getElementById("tb-min")?.addEventListener("click", () => api?.win_minimize());
  document.getElementById("tb-max")?.addEventListener("click", () => api?.win_toggle_maximize());
  document.getElementById("tb-close")?.addEventListener("click", () => api?.win_close());

  // Global klavye kısayolları (girdi alanlarında devre dışı)
  const PAGE_KEYS = ["devices", "vpn", "adblock", "domains", "blocked", "history", "speedtest", "settings"];
  document.addEventListener("keydown", (e) => {
    const tag = (document.activeElement?.tagName || "").toUpperCase();
    const editing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || document.activeElement?.isContentEditable;
    if (editing && e.key !== "F1") return;

    if (e.key === "F1" || (e.ctrlKey && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "i")) {
      e.preventDefault();
      const bd = document.getElementById("info-modal-backdrop");
      if (bd && !bd.classList.contains("hidden")) bd.classList.add("hidden");
      else openInfoModal(currentSnap, false);
      return;
    }
    if (e.ctrlKey && !e.shiftKey && !e.altKey && e.key >= "1" && e.key <= "8") {
      e.preventDefault();
      const target = PAGE_KEYS[Number(e.key) - 1];
      if (target) showPage(target);
      return;
    }
    if (e.ctrlKey && e.shiftKey && !e.altKey && e.key.toLowerCase() === "s") {
      e.preventDefault();
      document.getElementById("btn-toggle-proxy")?.click();
      return;
    }
    if (e.ctrlKey && e.shiftKey && !e.altKey && e.key.toLowerCase() === "v") {
      e.preventDefault();
      const vState = currentSnap?.vpn?.state;
      if (vState === "Bağlı" || vState === "Bağlanıyor") {
        document.getElementById("btn-vpn-disconnect")?.click();
      } else {
        document.getElementById("btn-vpn-smart")?.click();
      }
    }
  });
}

function initAppearance() {
  const prefs = document.body.dataset;
  function change(key,val) {
    prefs[key] = String(val);
    try { localStorage.setItem("qp_"+key,prefs[key]); } catch {}
    moveNavIndicator(activePage);
  }
  for (const key of ["narrow","compact","still","accent","system"]) {
    const input = document.getElementById("pref-"+key);
    try { prefs[key] = localStorage.getItem("qp_"+key) || (key === "accent" ? "default":"false"); } catch {}
    if (!input) continue;
    if (key === "accent") input.value = prefs[key];
    else input.checked = prefs[key] === "true";
    input.onchange = () => change(key,key === "accent" ? input.value : input.checked);
  }
  for (const item of document.querySelectorAll(".nav-item")) {
    item.title = item.querySelector("span").textContent;
    item.setAttribute("aria-label",item.title);
  }
  for (const id of ["btn-theme-dark","btn-theme-light","btn-toggle-theme"])
    document.getElementById(id).addEventListener("click",()=>change("system",false),true);
  document.getElementById("btn-theme-system").onclick = () => {
    change("system",true);
    applyThemeDom("dark");
    updateHeaderAccent(activePage,currentSnap);
  };
}

async function bootApp() {
  await loadSvgSprite();
  initAppearance();
  bindChrome();
  moveNavIndicator(activePage);

  api = window.pywebview?.api;
  if (!api) {
    document.getElementById("splash-err-msg").textContent = "Python köprüsü başlatılamadı.";
    document.getElementById("splash-err-box").classList.remove("hidden");
    return;
  }

  const ctx = {
    api,
    getSnap: () => currentSnap,
    applySnap: renderAll,
    onOpenInfo: (autoDiag) => openInfoModal(currentSnap, autoDiag),
    onJumpLeaks: () => { showPage("settings"); setTimeout(jumpToLeakSection, 220); },
    onJumpVpn: () => showPage("vpn"),
    onHeaderUpdate: () => updateHeaderAccent(activePage, currentSnap),
    openHotspotPrompt,
    openPromptModal,
  };

  document.querySelectorAll("[data-setting]").forEach(b => b.onclick = () => {
    showPage("settings");
    setTimeout(() => { if (activePage === "settings") document.querySelector('[data-sec="'+b.dataset.setting+'"]').click(); }, 130);
  });
  document.querySelectorAll("[data-jump]").forEach(b => b.onclick = () => showPage(b.dataset.jump));
  document.getElementById("diag-open").onclick = () => ctx.onOpenInfo(true);
  document.getElementById("diag-local").onclick = ctx.onJumpLeaks;
  document.getElementById("diag-online").onclick = async e => {
    const btn = e.currentTarget;
    const out = document.getElementById("diag-online-result");
    btn.disabled = true;
    out.textContent = "Çıkış kontrol ediliyor…";
    try {
      const r = await api.external_checks();
      const unknown = "Doğrulanamadı";
      out.textContent = "IPv4 · "+(r.v4 || unknown)+"   IPv6 · "+(r.v6 || unknown)+"   DNS · "+(r.dns ? "Çözümlendi" : unknown);
    } catch { out.textContent = "Çıkış doğrulanamadı."; }
    finally { btn.disabled = false; }
  };
  const quality = document.getElementById("diag-quality");
  quality.parentElement.ontoggle = async () => {
    if (!quality.parentElement.open) return;
    const rows = await api.recent_vpn_quality();
    quality.replaceChildren();
    for (const row of rows) {
      const p = document.createElement("p");
      const state = row.success ? "Bağlandı" : "Başarısız · sunucu ve hesap ayarlarını kontrol edin";
      p.textContent = [new Date(row.ts*1000).toLocaleString("tr-TR"),state,
        row.duration_sec+" sn",(row.ping_ms ?? "—")+" ms",(row.avg_speed_mbps ?? "—")+" Mbps"].join(" · ");
      quality.append(p);
    }
    if (!rows.length) quality.textContent = "Bağlantı geçmişi yok.";
  };
  document.getElementById("diag-signature").onclick = async () => {
    const res = await api.verify_update();
    showToast(res.mesaj,res.ok ? "success" : "error");
  };
  document.getElementById("diag-export").onclick = async () => {
    const res = await api.export_diagnostics();
    showToast(res.mesaj,res.ok ? "success" : "error");
  };
  try {
    document.getElementById("welcome-tip").classList.toggle("hidden", localStorage.getItem("qp_tip") === "done");
  } catch {}
  document.getElementById("welcome-help").onclick = () => ctx.onOpenInfo(false);
  document.getElementById("welcome-hide").onclick = () => {
    document.getElementById("welcome-tip").classList.add("hidden");
    try { localStorage.setItem("qp_tip","done"); } catch {}
  };
  initNetwork(ctx);
  initGuests(ctx);
  initPanels(ctx);
  initCertificates(ctx);
  initLanguage();
  initModals(ctx);
  initHero(ctx);
  initDevices(ctx);
  initVpn(ctx);
  initAdblock(ctx);
  initDomains(ctx);
  initBlocked(ctx);
  initHistory(ctx);
  initSpeedtest(ctx);
  initSettings(ctx);

  // İlk hızlı anlık görüntü (splash sırasında veri hazır olur)
  async function refresh() {
    await pollSnapshot();
    setTimeout(refresh, document.hidden ? 5000 : activePage === "speedtest" && currentSnap?.speedtest?.running ? 2500 : 1450);
  }
  refresh();

  // Açılış gecikirse kullanıcıya beklemeden devam etme seçeneği ver.
  setTimeout(() => { if (!splashDismissed) document.getElementById("splash-err-box").classList.remove("hidden"); }, 3600);
}

// Doğrulama test kancası (ekran görüntüsü betiği sayfa/splash durumlarını kontrol edebilir)
window.__quantumUI = {
  showPage,
  openInfo: (autoDiag = false) => openInfoModal(currentSnap, autoDiag),
  closeInfo: () => document.getElementById("info-modal-backdrop")?.classList.add("hidden"),
  openVpnSetup: (showGuide = false) => openVpnSetupModal(showGuide),
  setTheme: (mode) => { applyThemeDom(mode); updateHeaderAccent(activePage, currentSnap); },
  dismissSplash,
  showToast,
  applySnap: renderAll,
};

if (window.pywebview && window.pywebview.api) {
  bootApp();
} else {
  window.addEventListener("pywebviewready", bootApp, { once: true });
}
