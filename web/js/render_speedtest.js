// İnternet Hız Testi sayfası: canlı yarım daire gösterge, anlık hız akış grafiği ve son ölçümler listesi

import { showToast } from "./toast.js";

const ARC_LEN = 351.86; // r=112 yarım daire yay uzunluğu (pi * 112)
let apiRef = null;
let onHeaderRefresh = null;
let fastTimer = null;
let getSnapRef = null;
let lastHistSig = "";

function escapeHtml(s) {
  return String(s ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

// Logaritmik hisli gösterge eşlemesi: 0->0, 25->0.25, 100->0.50, 250->0.75, 500+->1.0
function mbpsToFraction(mbps) {
  const v = Math.max(0, Number(mbps) || 0);
  if (v <= 0) return 0;
  if (v <= 25) return (v / 25) * 0.25;
  if (v <= 100) return 0.25 + ((v - 25) / 75) * 0.25;
  if (v <= 250) return 0.50 + ((v - 100) / 150) * 0.25;
  return Math.min(1, 0.75 + ((v - 250) / 250) * 0.25);
}

function buildWavePaths(samples, maxVal) {
  if (!Array.isArray(samples) || samples.length < 2) return { line: "", area: "" };
  const w = 320;
  const h = 64;
  const topPad = 6;
  const botPad = 4;
  const span = h - topPad - botPad;
  const ceiling = Math.max(10, maxVal);
  const stepX = w / Math.max(1, samples.length - 1);
  const pts = samples.map((val, idx) => {
    const x = +(idx * stepX).toFixed(1);
    const ratio = Math.min(1, Math.max(0, Number(val || 0) / ceiling));
    const y = +(h - botPad - ratio * span).toFixed(1);
    return [x, y];
  });
  const line = pts.map(([x, y], i) => `${i === 0 ? "M" : "L"} ${x} ${y}`).join(" ");
  const lastX = pts[pts.length - 1][0];
  const area = `${line} L ${lastX} ${h} L 0 ${h} Z`;
  return { line, area };
}

function qualityBadgeClass(q) {
  if (q === "Çok İyi" || q === "İyi") return "badge-cyan";
  if (q === "Orta") return "badge-warn";
  return "badge-danger";
}

let polling = false, generation = 0, lastView = "";
const visible = () => !document.hidden && document.getElementById("page-speedtest").classList.contains("active");

export function stopFastPoll() {
  generation++;
  clearTimeout(fastTimer);
  fastTimer = null;
}

function startFastPoll() {
  if (fastTimer || polling || !visible()) return;
  const epoch = generation;
  fastTimer = setTimeout(async () => {
    fastTimer = null;
    if (!visible() || epoch !== generation) return;
    polling = true;
    try {
      const res = await apiRef.speedtest_status();
      const cur = getSnapRef?.();
      if (!visible() || epoch !== generation || !res?.veri || !cur?.speedtest?.running) return;
      cur.speedtest = {history:cur.speedtest.history,...res.veri};
      renderSpeedtestData(cur.speedtest,cur);
      if (!res.veri.running) onHeaderRefresh?.();
    } catch { /* The normal snapshot refresh also updates this view. */ }
    finally {
      polling = false;
      if (getSnapRef?.()?.speedtest?.running) startFastPoll();
    }
  }, 360);
}

export function initSpeedtest({ api, getSnap, onHeaderUpdate }) {
  apiRef = api;
  getSnapRef = getSnap;
  onHeaderRefresh = onHeaderUpdate;

  const btnStart = document.getElementById("btn-st-start");
  const btnCancel = document.getElementById("btn-st-cancel");
  const btnClear = document.getElementById("btn-st-clear");

  btnStart?.addEventListener("click", async () => {
    if (!api?.speedtest_start) return;
    const res = await api.speedtest_start();
    const cur = getSnap?.();
    if (res.veri) {
      if (cur) cur.speedtest = res.veri;
      renderSpeedtestData(res.veri, cur);
    }
    if (res.ok) {
      startFastPoll();
      onHeaderRefresh?.();
    } else {
      showToast(res.mesaj || "Hız testi başlatılamadı.", "warning");
    }
  });

  btnCancel?.addEventListener("click", async () => {
    if (!api?.speedtest_cancel) return;
    stopFastPoll();
    const res = await api.speedtest_cancel();
    const cur = getSnap?.();
    if (res.veri) {
      if (cur) cur.speedtest = res.veri;
      renderSpeedtestData(res.veri, cur);
    }
    onHeaderRefresh?.();
    showToast(res.mesaj || "Hız testi iptal edildi.", "info");
  });

  btnClear?.addEventListener("click", async () => {
    if (!api?.speedtest_clear_history) return;
    const res = await api.speedtest_clear_history();
    if (res.veri) renderSpeedtestData(res.veri, getSnap?.());
    showToast(res.mesaj || "Hız testi geçmişi temizlendi.", "info");
  });
}

function renderSpeedtestData(st, snap) {
  if (!st) return;

  const running = Boolean(st.running);
  if (running) startFastPoll();
  else stopFastPoll();
  const view = JSON.stringify([st,snap?.vpn?.state,snap?.vpn?.active_country]);
  if (view === lastView) return;
  lastView = view;

  // Üst rota ve sunucu rozetleri
  const routePill = document.getElementById("st-route-pill");
  const serverPill = document.getElementById("st-server-pill");
  const qualBadge = document.getElementById("st-quality-badge");

  if (routePill) {
    let routeText = st.route_label || "Doğrudan bağlantı";
    let viaVpn = routeText.startsWith("VPN");
    if (!running && snap?.vpn) {
      viaVpn = snap.vpn.state === "Bağlı";
      routeText = viaVpn
        ? (snap.vpn.active_country ? `VPN (${snap.vpn.active_country})` : "VPN üzerinden")
        : "Doğrudan bağlantı";
    }
    routePill.textContent = routeText;
    routePill.className = `badge ${viaVpn ? "badge-violet" : "badge-muted"}`;
  }

  if (serverPill) {
    const loc = st.server_loc || "";
    serverPill.textContent = loc || "Cloudflare";
    serverPill.classList.toggle("hidden", !loc);
  }

  if (qualBadge) {
    const q = st.quality || "";
    qualBadge.textContent = q;
    qualBadge.className = `badge ${qualityBadgeClass(q)}${q && !running ? "" : " hidden"}`;
  }

  // Gösterge yay ve büyük sayı
  const displayVal = running
    ? (st.phase === "ping" ? 0 : Number(st.live_mbps || 0))
    : Number(st.download_mbps || 0);
  const frac = mbpsToFraction(displayVal);
  const arcEl = document.getElementById("st-arc-fill");
  if (arcEl) arcEl.style.strokeDashoffset = (ARC_LEN * (1 - frac)).toFixed(2);

  const gaugeVal = document.getElementById("st-gauge-val");
  if (gaugeVal) gaugeVal.textContent = displayVal.toFixed(displayVal >= 100 ? 1 : 2);

  const phaseLbl = document.getElementById("st-phase-lbl");
  if (phaseLbl) phaseLbl.textContent = st.phase_label || "Ölçüme hazır";

  const progBar = document.getElementById("st-prog-bar");
  if (progBar) progBar.style.width = `${Math.max(0, Math.min(100, Number(st.progress || 0)))}%`;

  // Düğmeler
  const btnStart = document.getElementById("btn-st-start");
  const btnCancel = document.getElementById("btn-st-cancel");
  if (btnStart) {
    btnStart.classList.toggle("hidden", running);
    const lbl = btnStart.querySelector("span");
    if (lbl) lbl.textContent = st.has_result ? "Tekrar Ölç" : "Hız Testini Başlat";
  }
  if (btnCancel) btnCancel.classList.toggle("hidden", !running);

  // Hata kutusu
  const errBox = document.getElementById("st-err-box");
  if (errBox) {
    const hasErr = Boolean(st.error) && !running;
    errBox.textContent = st.error || "";
    errBox.classList.toggle("hidden", !hasErr);
  }

  // 4 Metrik kartı
  const hasAny = running || Boolean(st.has_result);
  const fmtNum = (val, digits = 1) => (hasAny && Number(val) > 0 ? Number(val).toFixed(digits) : "—");
  const dlEl = document.getElementById("st-dl-val");
  const ulEl = document.getElementById("st-ul-val");
  const pingEl = document.getElementById("st-ping-val");
  const jitEl = document.getElementById("st-jitter-val");
  if (dlEl) dlEl.textContent = fmtNum(st.download_mbps, st.download_mbps >= 100 ? 1 : 2);
  if (ulEl) ulEl.textContent = fmtNum(st.upload_mbps, st.upload_mbps >= 100 ? 1 : 2);
  if (pingEl) pingEl.textContent = fmtNum(st.ping_ms, 0);
  if (jitEl) jitEl.textContent = fmtNum(st.jitter_ms, 1);

  // Anlık hız dalga grafiği (indirme + yükleme)
  const dlS = st.dl_samples || [];
  const ulS = st.ul_samples || [];
  const peak = Math.max(20, ...dlS, ...ulS);
  const dlP = buildWavePaths(dlS, peak);
  const ulP = buildWavePaths(ulS, peak);
  document.getElementById("st-dl-line")?.setAttribute("d", dlP.line);
  document.getElementById("st-dl-area")?.setAttribute("d", dlP.area);
  document.getElementById("st-ul-line")?.setAttribute("d", ulP.line);
  document.getElementById("st-ul-area")?.setAttribute("d", ulP.area);

  // Son ölçümler listesi (değişmediyse DOM'u yeniden çizme)
  const hist = Array.isArray(st.history) ? st.history : [];
  const sig = JSON.stringify(hist);
  if (sig !== lastHistSig) {
    lastHistSig = sig;
    const listEl = document.getElementById("st-hist-list");
    const clearBtn = document.getElementById("btn-st-clear");
    if (clearBtn) clearBtn.disabled = hist.length === 0;
    if (listEl) {
      if (hist.length === 0) {
        listEl.innerHTML = '<p class="st-hist-empty">Henüz hız ölçümü yapılmadı. Başlat\'a basarak bağlantınızı test edebilirsiniz.</p>';
      } else {
        listEl.innerHTML = hist
          .map((h) => {
            const cls = qualityBadgeClass(h.quality);
            const routeCls = h.via_vpn ? "badge-violet" : "badge-muted";
            const dl = Number(h.download_mbps || 0).toFixed(1);
            const ul = Number(h.upload_mbps || 0).toFixed(1);
            const pg = Math.round(Number(h.ping_ms || 0));
            return `
              <div class="st-hist-row st-hist-grid">
                <span class="mono-sm muted">${escapeHtml(h.time_label || "-")}</span>
                <span><span class="badge ${routeCls}">${escapeHtml((h.route_label || "Doğrudan")+(h.light ? " · Tek akış" : ""))}</span></span>
                <span class="align-r mono-sm">${pg} ms</span>
                <span class="align-r st-val-dl"><strong>${dl}</strong> Mbps</span>
                <span class="align-r st-val-ul"><strong>${ul}</strong> Mbps</span>
                <span class="align-r"><span class="badge ${cls}">${escapeHtml(h.quality || "-")}</span></span>
              </div>`;
          })
          .join("");
      }
    }
  }
}

export function renderSpeedtest(snap) {
  if (!snap?.speedtest) return;
  renderSpeedtestData(snap.speedtest, snap);
}
