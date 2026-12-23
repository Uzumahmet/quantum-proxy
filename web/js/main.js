// Quantum Proxy ana ön yüz giriş noktası: SVG sprite, splash buğu açılışı, 1 sn snapshot ve sayfa yönlendirme

import { initModals, openInfoModal, openPromptModal } from "./modal.js";
import { initAdblock, renderAdblock } from "./render_adblock.js";
import { initBlocked, renderBlocked } from "./render_blocked.js";
import { initDevices, renderDevices } from "./render_devices.js";
import { initDomains, renderDomains } from "./render_domains.js";
import { applyThemeDom, initHero, renderHero, updateHeaderAccent } from "./render_hero.js";
import { initHistory, renderHistory } from "./render_history.js";
import { initSettings, jumpToLeakSection, renderSettings } from "./render_settings.js";
import { initSpeedtest, renderSpeedtest } from "./render_speedtest.js";
import { initVpn, onVpnTabActivated, openVpnSetupModal, renderVpn } from "./render_vpn.js";
import { showToast } from "./toast.js";

const SPLASH_MIN_MS = 1800;
const splashStartedAt = performance.now();

let api = null;
let currentSnap = null;
let activePage = "devices";
let splashDismissed = false;
let legacyPromptShown = false;
let pollTimer = null;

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
    newEl.classList.add("active");
    if (currentSnap) renderAll(currentSnap);
    if (pageKey === "vpn") onVpnTabActivated(currentSnap);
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

  // Özel başlık çubuğu yalnızca frameless modda gösterilir
  document.getElementById("custom-titlebar")?.classList.toggle("hidden", !snap.frameless);

  renderHero(snap, activePage);
  renderDevices(snap);
  renderVpn(snap);
  renderAdblock(snap);
  renderDomains(snap);
  renderBlocked(snap);
  renderHistory(snap);
  renderSpeedtest(snap);
  renderSettings(snap);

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
    bodyHtml: "Quantum Proxy yalnızca bilgisayarın Mobil Etkin Noktası üzerinden çalışır. Windows Mobil Etkin Nokta ayarını açıp hazır olunca proxy otomatik başlatılsın mı?",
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
    if (snap) {
      renderAll(snap);
      maybeFinishSplash(snap);
    }
  } catch (err) {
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

async function bootApp() {
  await loadSvgSprite();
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
  await pollSnapshot();
  pollTimer = setInterval(pollSnapshot, 1000);

  // Güvenlik ağı: arka plan hazır mesajı gecikirse en geç 3.6 sn'de yine aç
  setTimeout(() => { if (!splashDismissed) dismissSplash(); }, 3600);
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
