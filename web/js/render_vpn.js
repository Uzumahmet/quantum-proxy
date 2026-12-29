// VPN sekmesi: Sade 2 katmanlı görünüm, etkileşimli Avrupa haritası, mevcut VPN'leri kapatma ve Ayrıntılar katmanı

import { setBtnBusy, showToast } from "./toast.js";

let lastScoreSig = "";
let mapDragged = false;
let lastVpnState = "Kesildi";
let lastVpnSnap = null;
let vpnApiRef = null;
let savedPwdHydrated = false;

async function hydrateSavedVpnPassword(force = false) {
  if (!vpnApiRef?.vpn_get_saved_password) return;
  try {
    const res = await vpnApiRef.vpn_get_saved_password();
    const pwd = res?.veri?.password || "";
    const usr = res?.veri?.username || "";
    for (const id of ["vpn-pass", "vpns-pass"]) {
      const el = document.getElementById(id);
      if (!el) continue;
      if (force || (document.activeElement !== el && !el.value)) {
        el.value = pwd;
      }
    }
    if (usr) {
      for (const id of ["vpn-user", "vpns-user"]) {
        const el = document.getElementById(id);
        if (el && !el.value && document.activeElement !== el) el.value = usr;
      }
    }
  } catch {
    // sessiz geç
  }
}

function resetPasswordMask(inputId, btnId) {
  const inp = document.getElementById(inputId);
  const btn = document.getElementById(btnId);
  if (inp) inp.type = "password";
  btn?.querySelector("use")?.setAttribute("href", "#i-eye");
}

function isVpnSetupMissing(v) {
  if (!v) return false;
  if (typeof v.setup_complete === "boolean") return !v.setup_complete;
  const srvCnt = (v.smart?.servers || []).length;
  return !v.exe_found || !v.has_saved_auth || srvCnt === 0;
}

export function openVpnSetupModal(showGuide = false) {
  const bd = document.getElementById("vpn-setup-backdrop");
  const guide = document.getElementById("vpn-setup-guide");
  if (!bd) return;
  bd.classList.remove("hidden");
  if (guide) guide.classList.toggle("hidden", !showGuide);
  resetPasswordMask("vpns-pass", "btn-vpns-eye");
  hydrateSavedVpnPassword(true);
  const uInp = document.getElementById("vpns-user");
  const pInp = document.getElementById("vpns-pass");
  setTimeout(() => {
    if (uInp && !uInp.value.trim()) uInp.focus();
    else if (pInp && !lastVpnSnap?.has_saved_auth) pInp.focus();
  }, 40);
}

export function closeVpnSetupModal() {
  document.getElementById("vpn-setup-backdrop")?.classList.add("hidden");
  resetPasswordMask("vpns-pass", "btn-vpns-eye");
}

export function onVpnTabActivated(snap) {
  const v = snap?.vpn || lastVpnSnap;
  if (v && isVpnSetupMissing(v)) {
    openVpnSetupModal(false);
  }
}

// Sürüklenebilir ve yakınlaştırılabilir Avrupa + Türkiye haritası görünüm kutusu
const MAP_DEFAULT_VB = { x: 160, y: 60, w: 1140, h: 868 };
const MAP_BOUNDS = { minX: -330, maxX: 1840, minY: -270, maxY: 1300, minW: 470, maxW: 1650 };
let mapVb = { ...MAP_DEFAULT_VB };

function applyMapViewBox() {
  const svg = document.getElementById("vpn-europe-map");
  if (!svg) return;
  const aspect = MAP_DEFAULT_VB.h / MAP_DEFAULT_VB.w;
  mapVb.w = Math.max(MAP_BOUNDS.minW, Math.min(MAP_BOUNDS.maxW, mapVb.w));
  mapVb.h = mapVb.w * aspect;
  mapVb.x = Math.max(MAP_BOUNDS.minX, Math.min(MAP_BOUNDS.maxX - mapVb.w, mapVb.x));
  mapVb.y = Math.max(MAP_BOUNDS.minY, Math.min(MAP_BOUNDS.maxY - mapVb.h, mapVb.y));
  svg.setAttribute("viewBox", `${mapVb.x.toFixed(1)} ${mapVb.y.toFixed(1)} ${mapVb.w.toFixed(1)} ${mapVb.h.toFixed(1)}`);
}

function initMapPanZoom() {
  const box = document.getElementById("vpn-map-bg");
  const svg = document.getElementById("vpn-europe-map");
  if (!box || !svg) return;

  const land = document.getElementById("geo-land");
  fetch("assets/europe.svg").then(r => {
    if (!r.ok) throw Error();
    return r.text();
  }).then(raw => {
    const doc = new DOMParser().parseFromString(raw,"image/svg+xml");
    if (!doc.querySelector(".map-countries")) throw Error();
    land.replaceChildren(...Array.from(doc.documentElement.children));
    updateMap(lastVpnSnap?.active_country,lastVpnSnap?.state === "Bağlı");
  }).catch(() => showToast("Harita yüklenemedi. Sunucu listesini kullanabilirsiniz.","warning"));
  svg.addEventListener("keydown",e => {
    if ((e.key === "Enter" || e.key === " ") && e.target.closest("[data-country]")) {
      e.preventDefault();
      if (!e.repeat) e.target.dispatchEvent(new MouseEvent("click",{bubbles:true}));
    }
  });
  let frame;
  function paint() {
    if (!frame) frame=requestAnimationFrame(() => { frame=0;applyMapViewBox(); });
  }
  let dragging = false;
  let startClientX = 0;
  let startClientY = 0;
  let startVbX = 0;
  let startVbY = 0;

  box.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || e.target.closest("[data-country]")) return;
    dragging = true;
    mapDragged = false;
    startClientX = e.clientX;
    startClientY = e.clientY;
    startVbX = mapVb.x;
    startVbY = mapVb.y;
    box.classList.add("is-dragging");
    try { box.setPointerCapture(e.pointerId); } catch {}
  });

  box.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    const dxPx = e.clientX - startClientX;
    const dyPx = e.clientY - startClientY;
    if (Math.hypot(dxPx, dyPx) >= 5) mapDragged = true;
    const rect = box.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const scale = Math.max(mapVb.w / rect.width, mapVb.h / rect.height);
    mapVb.x = startVbX - dxPx * scale;
    mapVb.y = startVbY - dyPx * scale;
    paint();
  });

  const endDrag = (e) => {
    if (!dragging) return;
    dragging = false;
    box.classList.remove("is-dragging");
    try { box.releasePointerCapture(e.pointerId); } catch {}
    if (mapDragged) setTimeout(() => { mapDragged = false; }, 60);
  };
  box.addEventListener("pointerup", endDrag);
  box.addEventListener("pointercancel", endDrag);

  box.addEventListener("wheel", (e) => {
    e.preventDefault();
    const factor = e.deltaY > 0 ? 1.12 : 0.89;
    const rect = box.getBoundingClientRect();
    const scale = Math.max(mapVb.w / rect.width, mapVb.h / rect.height);
    const rx = .5 + (e.clientX - rect.left - rect.width/2)*scale/mapVb.w;
    const ry = .5 + (e.clientY - rect.top - rect.height/2)*scale/mapVb.h;
    const oldW = mapVb.w;
    const oldH = mapVb.h;
    mapVb.w = Math.max(MAP_BOUNDS.minW, Math.min(MAP_BOUNDS.maxW, oldW * factor));
    const newH = mapVb.w * (MAP_DEFAULT_VB.h / MAP_DEFAULT_VB.w);
    mapVb.x += (oldW - mapVb.w) * rx;
    mapVb.y += (oldH - newH) * ry;
    paint();
  }, { passive: false });

  const zoomCenter = (factor) => {
    const oldW = mapVb.w;
    const oldH = mapVb.h;
    mapVb.w = Math.max(MAP_BOUNDS.minW, Math.min(MAP_BOUNDS.maxW, oldW * factor));
    const newH = mapVb.w * (MAP_DEFAULT_VB.h / MAP_DEFAULT_VB.w);
    mapVb.x += (oldW - mapVb.w) * 0.5;
    mapVb.y += (oldH - newH) * 0.5;
    applyMapViewBox();
  };
  document.getElementById("btn-map-zoom-in")?.addEventListener("click", () => zoomCenter(0.82));
  document.getElementById("btn-map-zoom-out")?.addEventListener("click", () => zoomCenter(1.22));
  document.getElementById("btn-map-reset")?.addEventListener("click", () => {
    mapVb = { ...MAP_DEFAULT_VB };
    applyMapViewBox();
  });
}

function openVpnSettings() {
  document.getElementById("vpn-settings-backdrop")?.classList.remove("hidden");
  resetPasswordMask("vpn-pass", "btn-vpn-eye");
  hydrateSavedVpnPassword(true);
}

function closeVpnSettings() {
  document.getElementById("vpn-settings-backdrop")?.classList.add("hidden");
  resetPasswordMask("vpn-pass", "btn-vpn-eye");
}

function formatDuration(sec) {
  const s = Math.max(0, Math.floor(sec || 0));
  if (s === 0) return "-";
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  return h > 0 ? `${h} sa ${m} dk ${r} sn` : `${m} dk ${r} sn`;
}

function hydrateIfUnfocused(id, value) {
  const el = document.getElementById(id);
  if (!el || document.activeElement === el) return;
  const str = String(value ?? "");
  if (el.value !== str) el.value = str;
}

function stateCls(state) {
  if (state === "Bağlı") return "is-on";
  if (state === "Bağlanıyor") return "is-mid";
  return "is-off";
}

function friendlyLatencyClient(ms) {
  if (ms === null || ms === undefined) return "Bilinmiyor";
  if (ms <= 85) return "Çok iyi";
  if (ms <= 160) return "İyi";
  if (ms <= 280) return "Orta";
  return "Yavaş";
}

export function initVpn({ api, applySnap }) {
  vpnApiRef = api;
  const exeInp = document.getElementById("vpn-exe-path");
  const userInp = document.getElementById("vpn-user");
  const passInp = document.getElementById("vpn-pass");
  const btnEye = document.getElementById("btn-vpn-eye");
  const btnSmart = document.getElementById("btn-vpn-smart");
  const btnSwitch = document.getElementById("btn-vpn-switch");
  const btnDisc = document.getElementById("btn-vpn-disconnect");
  const btnKillAll = document.getElementById("btn-vpn-kill-all");
  const btnSave = document.getElementById("btn-vpn-save");
  const modalBd = document.getElementById("vpn-settings-backdrop");

  initMapPanZoom();
  const tabs = modalBd.querySelectorAll("[data-vpn-tab]");
  tabs.forEach(tab => tab.onclick = () => {
    const id = tab.dataset.vpnTab;
    tabs.forEach(t=>t.setAttribute("aria-pressed",t===tab));
    modalBd.querySelectorAll("[data-vpn-panel]").forEach(p=>p.hidden=p.dataset.vpnPanel!==id);
    modalBd.querySelector(".modal-body").scrollTop=0;
    resetPasswordMask("vpn-pass","btn-vpn-eye");
  });
  document.getElementById("vpn-search").oninput=filterServers;

  document.getElementById("btn-vpn-settings")?.addEventListener("click", openVpnSettings);
  document.getElementById("btn-close-vpn-settings")?.addEventListener("click", closeVpnSettings);
  modalBd?.addEventListener("click", (e) => { if (e.target === modalBd) closeVpnSettings(); });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeVpnSettings();
      closeVpnSetupModal();
    }
  });

  // VPN Kurulum popup ve (i) adım adım rehber olayları
  const setupBd = document.getElementById("vpn-setup-backdrop");
  const setupGuide = document.getElementById("vpn-setup-guide");
  const sExeInp = document.getElementById("vpns-exe-path");
  const sUserInp = document.getElementById("vpns-user");
  const sPassInp = document.getElementById("vpns-pass");
  const sEyeBtn = document.getElementById("btn-vpns-eye");

  document.getElementById("btn-close-vpn-setup")?.addEventListener("click", closeVpnSetupModal);
  setupBd?.addEventListener("click", (e) => { if (e.target === setupBd) closeVpnSetupModal(); });
  const toggleGuide = () => setupGuide?.classList.toggle("hidden");
  document.getElementById("btn-vpn-setup-guide")?.addEventListener("click", toggleGuide);
  document.getElementById("btn-vpns-guide-foot")?.addEventListener("click", toggleGuide);
  document.getElementById("btn-vpn-guide-close")?.addEventListener("click", () => setupGuide?.classList.add("hidden"));
  document.getElementById("btn-vpn-settings-guide")?.addEventListener("click", () => {
    closeVpnSettings();
    openVpnSetupModal(true);
  });
  document.getElementById("btn-vpn-dl-ovpn")?.addEventListener("click", async () => {
    const res = await api.vpn_open_download_page();
    showToast(res.mesaj, res.ok ? "info" : "error");
  });
  sEyeBtn?.addEventListener("click", async () => {
    const showing = sPassInp.type === "text";
    if (!showing && !sPassInp.value) await hydrateSavedVpnPassword(true);
    sPassInp.type = showing ? "password" : "text";
    sEyeBtn.querySelector("use")?.setAttribute("href", showing ? "#i-eye" : "#i-eye-off");
  });
  document.getElementById("btn-vpns-pick-exe")?.addEventListener("click", async () => {
    const res = await api.vpn_pick_exe();
    if (res.veri && !res.veri.cancelled) applySnap(res.veri);
    if (!res.veri?.cancelled) showToast(res.mesaj, res.ok ? "success" : "error");
  });
  document.getElementById("btn-vpns-folder")?.addEventListener("click", async () => {
    const res = await api.vpn_open_folder();
    showToast(res.mesaj, res.ok ? "info" : "error");
  });
  document.getElementById("btn-vpns-rescan")?.addEventListener("click", async () => {
    const res = await api.vpn_rescan();
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, res.ok ? "success" : "error");
  });
  document.getElementById("btn-vpns-save")?.addEventListener("click", async () => {
    const res = await api.vpn_save_settings(sExeInp?.value || "", sUserInp?.value || "", sPassInp?.value || "");
    if (res.veri) applySnap(res.veri);
    if (res.ok && sPassInp?.value && passInp) passInp.value = sPassInp.value;
    showToast(res.mesaj, res.ok ? "success" : "error");
  });
  const btnSetupGo = document.getElementById("btn-vpns-save-connect");
  btnSetupGo?.addEventListener("click", async () => {
    setBtnBusy(btnSetupGo, true, "Kaydediliyor...");
    try {
      const saveRes = await api.vpn_save_settings(sExeInp?.value || "", sUserInp?.value || "", sPassInp?.value || "");
      if (saveRes.veri) applySnap(saveRes.veri);
      if (!saveRes.ok) {
        showToast(saveRes.mesaj, "error");
        return;
      }
      if (sPassInp?.value && passInp) passInp.value = sPassInp.value;
      const vNow = saveRes.veri?.vpn || lastVpnSnap;
      if (vNow && isVpnSetupMissing(vNow)) {
        const miss = !vNow.exe_found
          ? "Geçerli openvpn.exe dosyasını seçin."
          : !vNow.has_saved_auth
            ? "OpenVPN kullanıcı adı ve şifresini girin."
            : "OpenVPN\\ ülke klasörlerine en az bir .ovpn dosyası ekleyip Yeniden Tara'ya basın.";
        showToast(miss, "warning");
        return;
      }
      closeVpnSetupModal();
      const conRes = await api.vpn_smart_connect(sExeInp?.value || "", sUserInp?.value || "", "");
      if (conRes.veri && !conRes.veri.relaunching) applySnap(conRes.veri);
      showToast(conRes.mesaj, conRes.ok ? "info" : "error");
    } finally {
      setBtnBusy(btnSetupGo, false);
    }
  });

  btnEye?.addEventListener("click", async () => {
    const showing = passInp.type === "text";
    if (!showing && !passInp.value) await hydrateSavedVpnPassword(true);
    passInp.type = showing ? "password" : "text";
    btnEye.querySelector("use")?.setAttribute("href", showing ? "#i-eye" : "#i-eye-off");
  });

  document.getElementById("btn-vpn-pick-exe")?.addEventListener("click", async () => {
    const res = await api.vpn_pick_exe();
    if (res.veri && !res.veri.cancelled) applySnap(res.veri);
    if (!res.veri?.cancelled) showToast(res.mesaj, res.ok ? "success" : "error");
  });

  document.getElementById("btn-vpn-folder")?.addEventListener("click", async () => {
    const res = await api.vpn_open_folder();
    showToast(res.mesaj, res.ok ? "info" : "error");
  });

  document.getElementById("btn-vpn-rescan")?.addEventListener("click", async () => {
    const res = await api.vpn_rescan();
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, res.ok ? "success" : "error");
  });

  btnSave?.addEventListener("click", async () => {
    const res = await api.vpn_save_settings(exeInp.value, userInp.value, passInp.value);
    if (res.veri) applySnap(res.veri);
    if (res.ok && passInp.value && sPassInp) sPassInp.value = passInp.value;
    showToast(res.mesaj, res.ok ? "success" : "error");
  });

  const runSmart = async (triggerBtn = btnSmart) => {
    if (lastVpnSnap && isVpnSetupMissing(lastVpnSnap)) {
      openVpnSetupModal(false);
      return;
    }
    setBtnBusy(triggerBtn, true, "Bağlanıyor...");
    try {
      const res = await api.vpn_smart_connect(exeInp.value, userInp.value, passInp.value);
      if (res.veri && !res.veri.relaunching) applySnap(res.veri);
      showToast(res.mesaj, res.ok ? "info" : "error");
    } finally {
      setBtnBusy(triggerBtn, false);
    }
  };
  btnSmart?.addEventListener("click", () => runSmart(btnSmart));
  btnSwitch?.addEventListener("click", () => runSmart(btnSwitch));
  document.getElementById("btn-vpn-retry-better")?.addEventListener("click", () => runSmart(btnSwitch));

  document.getElementById("btn-vpn-dismiss-low")?.addEventListener("click", async () => {
    const res = await api.vpn_dismiss_low_speed();
    if (res.veri) applySnap(res.veri);
  });

  document.getElementById("btn-vpn-cancel-smart")?.addEventListener("click", async () => {
    const res = await api.vpn_cancel_smart();
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "info");
  });

  btnDisc?.addEventListener("click", async () => {
    setBtnBusy(btnDisc, true, lastVpnState === "Bağlanıyor" ? "İptal ediliyor..." : "Kesiliyor...");
    try {
      const res = lastVpnState === "Bağlanıyor" ? await api.vpn_cancel_smart() : await api.vpn_disconnect();
      if (res.veri) applySnap(res.veri);
      showToast(res.mesaj, res.ok ? "info" : "error");
    } finally {
      setBtnBusy(btnDisc, false);
    }
  });

  btnKillAll?.addEventListener("click", async () => {
    setBtnBusy(btnKillAll, true, "Kapatılıyor...");
    try {
      const res = await api.vpn_kill_all();
      if (res.veri) applySnap(res.veri);
      showToast(res.mesaj, res.ok ? "success" : "error");
    } finally {
      setBtnBusy(btnKillAll, false);
    }
  });

  const btnInstPerm = document.getElementById("btn-vpn-install-perm");
  btnInstPerm?.addEventListener("click", async () => {
    setBtnBusy(btnInstPerm, true, "Kuruluyor...");
    try {
      const res = await api.vpn_install_permanent();
      if (res.veri) applySnap(res.veri);
      showToast(res.mesaj, res.ok ? "success" : "error");
    } finally {
      setBtnBusy(btnInstPerm, false);
    }
  });

  const btnUninstPerm = document.getElementById("btn-vpn-uninstall-perm");
  btnUninstPerm?.addEventListener("click", async () => {
    setBtnBusy(btnUninstPerm, true, "Kaldırılıyor...");
    try {
      const res = await api.vpn_uninstall_permanent();
      if (res.veri) applySnap(res.veri);
      showToast(res.mesaj, res.ok ? "info" : "error");
    } finally {
      setBtnBusy(btnUninstPerm, false);
    }
  });

  // Harita üzerinde bir ülkeye tıklayınca o ülkenin en iyi sunucusuna bağlan (sürüklerken tetiklenmez)
  document.getElementById("vpn-europe-map")?.addEventListener("click", async (e) => {
    if (mapDragged) return;
    if (e.target.closest("#map-home-tr")) {
      showToast("Türkiye rota başlangıcını temsil eder. Bağlanmak için sunucu seçin.", "info");
      return;
    }
    const node = e.target.closest(".map-node[data-country]");
    if (!node) return;
    if (lastVpnSnap && isVpnSetupMissing(lastVpnSnap)) {
      openVpnSetupModal(false);
      return;
    }
    const country = node.dataset.country;
    if (!(lastVpnSnap?.smart?.servers || []).some(s=>s.country===country)) {
      showToast(country+" için sunucu profili bulunamadı.","info");
      return;
    }
    const res = await api.vpn_connect_country(country, exeInp.value, userInp.value, passInp.value);
    if (res.veri && !res.veri.relaunching) applySnap(res.veri);
    showToast(res.mesaj, res.ok ? "info" : "error");
  });

  document.getElementById("vpn-killswitch")?.addEventListener("change", async (e) => {
    const res = await api.vpn_set_killswitch(e.target.checked);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, res.ok ? (e.target.checked ? "success" : "warning") : "error");
  });

  document.getElementById("vpn-speed-test")?.addEventListener("change", async (e) => {
    const res = await api.vpn_set_speed_test(e.target.checked);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "info");
  });

  document.getElementById("vpn-auto-switch")?.addEventListener("change", async (e) => {
    const res = await api.vpn_set_auto_switch(e.target.checked);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "info");
  });

  document.getElementById("vpn-auto-reconnect")?.addEventListener("change", async (e) => {
    const res = await api.vpn_set_auto_reconnect(e.target.checked);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "info");
  });

  document.getElementById("vpn-lock-toggle")?.addEventListener("change", async (e) => {
    const res = await api.vpn_set_lock(e.target.checked, "");
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, res.ok ? "info" : "error");
  });

  document.getElementById("vpn-score-list")?.addEventListener("click", async (e) => {
    const btnCon = e.target.closest("button[data-vpn-connect]");
    if (btnCon) {
      const res = await api.vpn_connect_server(btnCon.dataset.vpnConnect, exeInp.value, userInp.value, passInp.value);
      if (res.veri && !res.veri.relaunching) applySnap(res.veri);
      showToast(res.mesaj, res.ok ? "info" : "error");
      return;
    }
    const btnLock = e.target.closest("button[data-vpn-lock]");
    if (btnLock) {
      const lockedNow = btnLock.dataset.isLocked === "1";
      const res = await api.vpn_set_lock(!lockedNow, btnLock.dataset.vpnLock);
      if (res.veri) applySnap(res.veri);
      showToast(res.mesaj, "info");
    }
  });
}

function updateMap(activeCountry, isConnected) {
  const svg = document.getElementById("vpn-europe-map");
  if (!svg) return;
  let activeNode = null;
  const servers = lastVpnSnap?.smart?.servers || [];
  svg.querySelectorAll(".map-node").forEach((n) => {
    const pool = servers.filter(s => s.country === n.dataset.country);
    const hint = n.dataset.country + (pool.length ? " · "+pool.length+" sunucu" + (pool[0].latency_label ? " · "+pool[0].latency_label : "") : " · Profil yok");
    if (n.getAttribute("aria-label") !== hint) {
      n.setAttribute("aria-label",hint);
      n.querySelector("title").textContent = hint;
      n.classList.toggle("available",pool.length>0);
    }
    const isAct = Boolean(isConnected && activeCountry && n.dataset.country === activeCountry);
    n.classList.toggle("is-active", isAct);
    if (isAct) activeNode = n;
  });
  svg.querySelectorAll(".map-countries path[id^='map-poly-']").forEach((p) => {
    const cName = p.id.replace("map-poly-", "");
    p.classList.toggle("is-active", Boolean(isConnected && activeCountry && cName === activeCountry));
  });

  // Türkiye -> Aktif VPN ülkesi bağlantı yayı
  const arc = document.getElementById("vpn-route-arc");
  const home = document.getElementById("map-home-tr");
  if (arc && home) {
    if (isConnected && activeNode) {
      const x1 = parseFloat(home.dataset.x || "936");
      const y1 = parseFloat(home.dataset.y || "847");
      const x2 = parseFloat(activeNode.dataset.x || "361");
      const y2 = parseFloat(activeNode.dataset.y || "456");
      const mx = (x1 + x2) / 2;
      const my = Math.min(y1, y2) - Math.max(70, Math.hypot(x2 - x1, y2 - y1) * 0.22);
      arc.setAttribute("d", `M${x1},${y1} Q${mx.toFixed(1)},${my.toFixed(1)} ${x2},${y2}`);
      arc.classList.remove("hidden");
    } else {
      arc.classList.add("hidden");
      arc.setAttribute("d", "");
    }
  }
}

function filterServers() {
  const query = document.getElementById("vpn-search").value.trim().toLocaleLowerCase("tr");
  const rows = document.getElementById("vpn-score-list").children;
  let visible = 0;
  for(const row of rows) {
    row.hidden = !row.querySelector(".vpn-score-name").textContent.toLocaleLowerCase("tr").includes(query);
    if(!row.hidden) visible++;
  }
  document.getElementById("vpn-no-match").hidden = !rows.length || !!visible;
}

function renderScoreboard(v) {
  const smart = v.smart || {};
  const servers = smart.servers || [];
  const activeId = v.active_server_id || "";
  const lockedId = v.locked_server || "";

  document.getElementById("vpn-srv-count").textContent = `${servers.length} sunucu`;
  const invBadge = document.getElementById("vpn-invalid-badge");
  if (smart.invalid_count > 0) {
    invBadge.textContent = `${smart.invalid_count} bozuk dosya atlandı`;
    invBadge.classList.remove("hidden");
  } else {
    invBadge.classList.add("hidden");
  }

  const emptyBox = document.getElementById("vpn-empty-guide");
  const hdr = document.getElementById("vpn-score-hdr");
  const list = document.getElementById("vpn-score-list");

  if (servers.length === 0) {
    emptyBox.classList.remove("hidden");
    hdr.classList.add("hidden");
    list.innerHTML = "";
    filterServers();
    lastScoreSig = "empty";
    return;
  }

  emptyBox.classList.add("hidden");
  hdr.classList.remove("hidden");

  const sig = JSON.stringify([activeId, lockedId, servers.map((s) => [s.id, s.latency_label, s.quality_stars, s.drops_text])]);
  if (sig === lastScoreSig) return;
  lastScoreSig = sig;

  list.innerHTML = "";
  for (const s of servers) {
    const isAct = s.id === activeId && v.state === "Bağlı";
    const isLck = s.id === lockedId;
    const row = document.createElement("div");
    row.className = isAct ? "vpn-score-row vpn-score-grid is-active" : "vpn-score-row vpn-score-grid";

    row.innerHTML = `
      <span class="mono-sm muted">#${s.rank || "-"}</span>
      <div class="vpn-score-name">
        <strong></strong>
        <span></span>
      </div>
      <span class="align-r"></span>
      <span class="align-r" style="color:#A9B7F2;font-weight:600"></span>
      <span class="align-r muted" style="font-size:12px"></span>
      <div class="vpn-score-acts">
        <button class="btn btn-glass btn-sm" type="button" data-vpn-connect="${s.id}">Bağlan</button>
        <button class="btn ${isLck ? "btn-primary" : "btn-glass"} btn-sm" type="button" data-vpn-lock="${s.id}" data-is-locked="${isLck ? "1" : "0"}">${isLck ? "Kilitli" : "Kilitle"}</button>
      </div>
    `;
    const nameDiv = row.querySelector(".vpn-score-name");
    nameDiv.children[0].textContent = s.server_name;
    nameDiv.children[1].textContent = s.country;
    row.children[2].textContent = s.latency_label || friendlyLatencyClient(s.ping_ms);
    row.children[3].textContent = `${s.quality_stars || "★★★☆☆"}`;
    row.children[4].textContent = s.drops_24h === 0 ? "Hiç kesilmedi" : `${s.drops_24h} kez kesildi`;
    list.appendChild(row);
  }
  filterServers();
}

export function renderVpn(snap) {
  const v = snap.vpn;
  if (!v) return;
  lastVpnSnap = v;
  const smart = v.smart || {};

  // Mevcut logo + dönen daire yükleme katmanı
  const overlay = document.getElementById("vpn-overlay");
  if (overlay) {
    overlay.classList.toggle("hidden", !smart.busy);
    if (smart.busy) {
      document.getElementById("vpn-ov-title").textContent = smart.title || "Kurulum için bekleyin";
      document.getElementById("vpn-ov-detail").textContent = smart.detail || "Sunucular kontrol ediliyor...";
      document.getElementById("vpn-ov-bar").style.width = `${Math.max(4, smart.progress || 5)}%`;
    }
  }

  const cls = stateCls(v.state);
  const dot = document.getElementById("vpn-state-dot");
  if (dot) dot.className = `vpn-dot vpn-dot-lg ${cls}`;

  const titleEl = document.getElementById("vpn-state-title");
  const subEl = document.getElementById("vpn-state-sub");
  const rsnEl = document.getElementById("vpn-reason-line");
  const activeMeta = (smart.servers || []).find((s) => s.id === v.active_server_id);

  if (v.state === "Bağlı") {
    titleEl.textContent = v.active_country ? `Güvenli bağlantı açık, ${v.active_country}` : "Güvenli bağlantı açık";
    subEl.textContent = v.active_server_name || "Bağlı";
    rsnEl.textContent = v.selection_reason || activeMeta?.reason || "Şu an en hızlı ve en kararlı sunucu";
    rsnEl.classList.remove("hidden");
  } else if (v.state === "Bağlanıyor") {
    titleEl.textContent = "Güvenli bağlantı kuruluyor...";
    subEl.textContent = v.active_server_name ? `${v.active_server_name} sunucusuna bağlanılıyor...` : "Hazırlanıyor...";
    rsnEl.classList.add("hidden");
  } else {
    titleEl.textContent = "Güvenli bağlantı kapalı";
    subEl.textContent = "Bağlan'a basın veya haritadan bir ülke seçin.";
    rsnEl.classList.add("hidden");
  }

  const pageEl = document.getElementById("page-vpn");
  if (pageEl) pageEl.classList.toggle("is-connected", v.state === "Bağlı");
  updateMap(v.active_country, v.state === "Bağlı");

  // Duruma göre düğmeleri değiştir (Kapalı: Bağlan | Bağlanıyor: İptal Et | Bağlı: Sunucu Değiştir + Bağlantıyı Kes)
  lastVpnState = smart.busy ? "Bağlanıyor" : (v.state || "Kesildi");
  const isConn = v.state === "Bağlı" && !smart.busy;
  const isBusy = v.state === "Bağlanıyor" || Boolean(smart.busy);

  const btnSmart = document.getElementById("btn-vpn-smart");
  const btnSwitch = document.getElementById("btn-vpn-switch");
  const btnDisc = document.getElementById("btn-vpn-disconnect");

  if (btnSmart) {
    btnSmart.classList.toggle("hidden", isConn || isBusy);
    if (btnSmart.dataset.busy !== "1") btnSmart.disabled = isBusy;
  }
  if (btnSwitch) {
    btnSwitch.classList.toggle("hidden", !isConn);
    if (btnSwitch.dataset.busy !== "1") btnSwitch.disabled = isBusy;
  }
  if (btnDisc) {
    btnDisc.classList.toggle("hidden", !isConn && !isBusy);
    if (btnDisc.dataset.busy !== "1") {
      btnDisc.disabled = false;
      const sp = btnDisc.querySelector("span");
      if (sp) sp.textContent = isBusy ? "İptal Et" : "Bağlantıyı Kes";
    }
  }

  // Uyarı & hata şeritleri
  const errBox = document.getElementById("vpn-error-box");
  if (v.last_error) {
    document.getElementById("vpn-error-text").textContent = v.last_error;
    errBox.classList.remove("hidden");
  } else {
    errBox.classList.add("hidden");
  }
  const hsWarn = document.getElementById("vpn-hotspot-warn");
  if (smart.hotspot_warning) {
    document.getElementById("vpn-hotspot-warn-text").textContent = smart.hotspot_warning;
    hsWarn.classList.remove("hidden");
  } else {
    hsWarn.classList.add("hidden");
  }
  document.getElementById("vpn-low-speed-box")?.classList.toggle("hidden", !v.low_speed_prompt);

  // Alt konum ve IP şeridi
  const locText = v.state === "Bağlı"
    ? (v.active_country && v.active_server_name && v.active_server_name !== v.active_country
      ? `${v.active_country} • ${v.active_server_name}`
      : (v.active_server_name || v.active_country || "Bağlı"))
    : (v.state === "Bağlanıyor" ? (v.active_server_name || "Bağlanılıyor...") : "Bağlı değil");
  document.getElementById("vpn-server-label").textContent = locText;
  document.getElementById("vpn-server-ip").textContent = (v.state === "Bağlı" || v.state === "Bağlanıyor") ? (v.server_ip || "-") : "-";
  document.getElementById("vpn-uptime").textContent = v.state === "Bağlı" ? formatDuration(v.uptime_sec) : "-";
  document.getElementById("vpn-bytes").textContent = `${v.rx_fmt || "0 B"} / ${v.tx_fmt || "0 B"}`;

  const perm = v.perm || {};
  const adm = document.getElementById("vpn-admin-badge");
  if (adm) {
    if (perm.installed && perm.ready_without_uac) {
      adm.textContent = "Kalıcı Yetki Aktif (UAC sormaz)";
      adm.className = "badge badge-cyan";
    } else if (v.is_admin) {
      adm.textContent = "Yönetici Yetkisi Aktif";
      adm.className = "badge badge-cyan";
    } else {
      adm.textContent = "İlk bağlantıda 1 kez yetki kurulur";
      adm.className = "badge badge-muted";
    }
  }

  const btnInst = document.getElementById("btn-vpn-install-perm");
  const btnUninst = document.getElementById("btn-vpn-uninstall-perm");
  const permDesc = document.getElementById("vpn-perm-desc");
  if (btnInst && btnUninst) {
    const isInstalled = Boolean(perm.installed);
    btnInst.classList.toggle("hidden", isInstalled && Boolean(perm.ready_without_uac));
    btnUninst.classList.toggle("hidden", !isInstalled);
    if (permDesc) {
      permDesc.textContent = (isInstalled && perm.ready_without_uac)
        ? "Arka plan VPN yardımcısı aktif. Bilgisayar yeniden başlasa bile bir daha izin sorulmaz ve pencere kapanmaz."
        : "Tek seferlik izinle kurulur; bilgisayar yeniden başlasa bile bir daha izin istemez ve pencere kapanmaz.";
    }
  }

  const ks = document.getElementById("vpn-killswitch");
  if (ks && ks.checked !== Boolean(v.killswitch)) ks.checked = Boolean(v.killswitch);
  document.getElementById("vpn-ks-note")?.classList.toggle("hidden", !v.proxy_blocked);

  const st = document.getElementById("vpn-speed-test");
  if (st && st.checked !== Boolean(v.speed_test)) st.checked = Boolean(v.speed_test);

  const asw = document.getElementById("vpn-auto-switch");
  if (asw && asw.checked !== Boolean(v.auto_switch)) asw.checked = Boolean(v.auto_switch);

  const arec = document.getElementById("vpn-auto-reconnect");
  if (arec && arec.checked !== Boolean(v.auto_reconnect)) arec.checked = Boolean(v.auto_reconnect);

  const lck = document.getElementById("vpn-lock-toggle");
  const hasLock = Boolean(v.locked_server);
  if (lck && lck.checked !== hasLock) lck.checked = hasLock;
  const lckLbl = document.getElementById("vpn-lock-label");
  if (lckLbl) lckLbl.textContent = hasLock ? "Sunucu kilitli" : "Sunucuyu kilitle";

  hydrateIfUnfocused("vpn-exe-path", v.exe_path);
  hydrateIfUnfocused("vpn-user", v.username);

  const exeBadge = document.getElementById("vpn-exe-badge");
  if (exeBadge) {
    exeBadge.textContent = v.exe_found ? "Bulundu" : "Bulunamadı";
    exeBadge.className = v.exe_found ? "badge badge-cyan" : "badge badge-danger";
  }

  const passInp = document.getElementById("vpn-pass");
  const hint = document.getElementById("vpn-auth-hint");
  if (v.has_saved_auth) {
    if (!savedPwdHydrated) {
      savedPwdHydrated = true;
      hydrateSavedVpnPassword(false);
    }
    if (passInp) passInp.placeholder = "Kayıtlı şifre (görmek için göz simgesine basın)";
    if (hint) hint.textContent = "vpn\\auth.txt kayıtlı ve yalnızca mevcut Windows kullanıcısına izinli.";
  } else {
    savedPwdHydrated = false;
    if (passInp) passInp.placeholder = "Şifre girin";
    if (hint) hint.textContent = "Kaydet veya bağlan dediğinizde vpn\\auth.txt oluşturulup güvenli şekilde kilitlenir.";
  }

  renderScoreboard(v);

  // VPN Kurulum popup durum şeridi ve form senkronizasyonu
  hydrateIfUnfocused("vpns-exe-path", v.exe_path);
  hydrateIfUnfocused("vpns-user", v.username);
  const sExeBadge = document.getElementById("vpns-exe-badge");
  if (sExeBadge) {
    sExeBadge.textContent = v.exe_found ? "Bulundu" : "Bulunamadı";
    sExeBadge.className = v.exe_found ? "badge badge-cyan" : "badge badge-danger";
  }
  const sPass = document.getElementById("vpns-pass");
  if (sPass) {
    sPass.placeholder = v.has_saved_auth ? "Kayıtlı şifre mevcut (değiştirmek için yazın)" : "OpenVPN şifreniz";
  }
  const srvCnt = (smart.servers || []).length;
  const sSrvHint = document.getElementById("vpns-srv-hint");
  if (sSrvHint) {
    sSrvHint.textContent = srvCnt > 0
      ? `${srvCnt} geçerli .ovpn sunucu dosyası hazır.`
      : "Henüz .ovpn dosyası yok — OpenVPN klasörüne ülke dosyalarınızı ekleyin.";
  }

  const setChip = (id, txtId, cls, text) => {
    const el = document.getElementById(id);
    const tx = document.getElementById(txtId);
    if (el) el.className = `vpn-check-chip ${cls}`;
    if (tx) tx.textContent = text;
  };
  setChip("vpns-chk-exe", "vpns-chk-exe-txt", v.exe_found ? "is-ok" : "is-miss", v.exe_found ? "Motor: Hazır" : "Motor: Eksik");
  setChip(
    "vpns-chk-drv",
    "vpns-chk-drv-txt",
    v.driver_ok ? "is-ok" : "is-warn",
    v.driver_ok ? `Sürücü: ${v.driver_name || "Hazır"}` : "Sürücü: Gerekli",
  );
  setChip("vpns-chk-auth", "vpns-chk-auth-txt", v.has_saved_auth ? "is-ok" : "is-miss", v.has_saved_auth ? "Hesap: Kayıtlı" : "Hesap: Girilmedi");
  setChip("vpns-chk-srv", "vpns-chk-srv-txt", srvCnt > 0 ? "is-ok" : "is-miss", srvCnt > 0 ? `${srvCnt} Sunucu` : ".ovpn Eksik");
  document.getElementById("vpns-drv-warn")?.classList.toggle("hidden", Boolean(v.driver_ok));
}
