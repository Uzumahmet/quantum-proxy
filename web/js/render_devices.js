// Cihazlar sayfası: anahtarlı DOM farkı, sağ tık bağlam menüsü, hız/ad modalı ve cihaz reklam muafiyeti

import { makeIcon, showToast } from "./toast.js";

const DEVICE_ICON_MAP = {
  phone: "i-phone",
  tablet: "i-tablet",
  pc: "i-pc",
  unknown: "i-devices",
};

let selectedIp = null;
let lastDevices = [];
let lastTotalSpeedHist = [];
let ctxRefs = null;

function getSelectedDevice() {
  return lastDevices.find((d) => d.ip === selectedIp) || null;
}

function formatRemShort(sec) {
  const s = Math.max(0, Math.floor(sec || 0));
  if (s >= 3600) return `${Math.ceil(s / 3600)} sa`;
  return `${Math.max(1, Math.ceil(s / 60))} dk`;
}

function renderSparkline() {
  const titleEl = document.getElementById("dev-spark-title");
  const numsEl = document.getElementById("dev-spark-nums");
  const areaEl = document.getElementById("dev-spark-area");
  const lineEl = document.getElementById("dev-spark-line");
  if (!areaEl || !lineEl) return;

  const dev = getSelectedDevice();
  const series = (dev && Array.isArray(dev.speed_history) && dev.speed_history.length > 0)
    ? dev.speed_history
    : lastTotalSpeedHist;
  const label = dev ? dev.primary_name : "Tüm cihazlar";
  const cur = series.length ? Number(series[series.length - 1] || 0) : 0;
  const peak = series.length ? Math.max(...series.map((v) => Number(v || 0))) : 0;

  if (titleEl) titleEl.textContent = `Son 60 sn hız • ${label}`;
  if (numsEl) numsEl.textContent = `Şimdi: ${cur.toFixed(2)} Mbps • Tepe: ${peak.toFixed(2)} Mbps`;

  const w = 240;
  const h = 34;
  const padY = 4;
  const pts = series.length >= 2 ? series : [0, cur];
  const safeMax = Math.max(0.5, peak);
  const stepX = w / Math.max(1, pts.length - 1);
  const coords = pts.map((val, i) => {
    const x = (i * stepX).toFixed(1);
    const ratio = Math.min(1, Math.max(0, Number(val || 0) / safeMax));
    const y = (h - padY - ratio * (h - padY * 2)).toFixed(1);
    return [x, y];
  });
  const lineD = coords.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x},${y}`).join(" ");
  const areaD = `${lineD} L${w},${h} L0,${h} Z`;
  lineEl.setAttribute("d", lineD);
  areaEl.setAttribute("d", areaD);
}

function statusMeta(status) {
  if (status === "Onaylı") return { label: "Aktif", cls: "badge-cyan" };
  if (status === "Onay bekliyor") return { label: "Onay bekliyor", cls: "badge-warn" };
  return { label: "Engelli", cls: "badge-danger" };
}

export function initDevices({ api, applySnap, onOpenInfo, openPromptModal }) {
  ctxRefs = { api, applySnap, onOpenInfo, openPromptModal };

  document.getElementById("btn-empty-diag")?.addEventListener("click", () => onOpenInfo(true));
  document.getElementById("btn-empty-info")?.addEventListener("click", () => onOpenInfo(false));

  document.getElementById("dev-act-approve")?.addEventListener("click", () => doApprove(selectedIp));
  document.getElementById("dev-act-block")?.addEventListener("click", () => doBlock(selectedIp));
  document.getElementById("dev-act-unblock")?.addEventListener("click", () => doUnblock(selectedIp));
  document.getElementById("dev-act-limit")?.addEventListener("click", () => openLimitModal(getSelectedDevice()));
  document.getElementById("dev-act-quota")?.addEventListener("click", () => openQuotaModal(getSelectedDevice()));
  document.getElementById("dev-act-pause")?.addEventListener("click", () => openPauseModal(getSelectedDevice()));
  document.getElementById("dev-act-rename")?.addEventListener("click", () => openRenameModal(getSelectedDevice()));

  const exemptInput = document.getElementById("device-exempt-toggle");
  exemptInput?.addEventListener("change", async () => {
    const dev = getSelectedDevice();
    if (!dev) return;
    await doToggleExempt(dev.ip, exemptInput.checked);
  });

  // Sağ tık menüsünü dışarı tıklayınca veya Esc ile kapat
  document.addEventListener("click", hideContextMenu);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") hideContextMenu(); });
}

async function doApprove(ip) {
  if (!ip) return;
  const res = await ctxRefs.api.approve_device(ip);
  if (res.veri) ctxRefs.applySnap(res.veri);
  showToast(res.mesaj, res.ok ? "success" : "error");
}

async function doBlock(ip) {
  if (!ip) return;
  const res = await ctxRefs.api.block_device(ip);
  if (res.veri) ctxRefs.applySnap(res.veri);
  showToast(res.mesaj, res.ok ? "warning" : "error", async () => {
    const u = await ctxRefs.api.unblock_device(ip);
    if (u.veri) ctxRefs.applySnap(u.veri);
    showToast("Cihaz engeli geri alındı.", "info");
  });
}

async function doUnblock(ip) {
  if (!ip) return;
  const res = await ctxRefs.api.unblock_device(ip);
  if (res.veri) ctxRefs.applySnap(res.veri);
  showToast(res.mesaj, res.ok ? "success" : "error");
}

async function doToggleExempt(ip, exempt) {
  const res = await ctxRefs.api.set_device_adblock_exempt(ip, exempt);
  if (res.veri) ctxRefs.applySnap(res.veri);
  showToast(res.mesaj, res.ok ? (exempt ? "info" : "success") : "error");
}

function openProfile(dev) {
  const select = document.createElement("select");
  select.className = "input";
  select.setAttribute("aria-label","Cihaz profili");
  for (const [id,name] of Object.entries({
    standard:"Standart · hız ve günlük kota sınırsız",
    guest:"Misafir · 10 Mbps · 2 GB/gün",
    saving:"Tasarruf · 5 Mbps · 1 GB/gün",
    tv:"Televizyon · 25 Mbps · 10 GB/gün",
  })) select.add(new Option(name,id));
  ctxRefs.openPromptModal({
    title: "Cihaz profili — " + dev.primary_name,
    confirmText: "Uygula",
    buildBody: container => {
      const info = document.createElement("p");
      info.textContent = "Aylık kota, erişim saatleri ve reklam tercihleri korunur. Özel değerler için Hız ve Kota seçeneklerini kullanın.";
      container.append(select,info);
    },
    onConfirm: async () => {
      const res = await ctxRefs.api.apply_device_profile(dev.ip,select.value);
      if (!res.ok) return res.mesaj;
      ctxRefs.applySnap(res.veri);
      showToast(res.mesaj,"success");
      return null;
    },
  });
}

function openLimitModal(dev) {
  if (!dev) return;
  ctxRefs.openPromptModal({
    title: `Hız Sınırı — ${dev.primary_name}`,
    label: "Mbps cinsinden üst sınır (0 veya boş = sınırsız):",
    value: dev.speed_limit_mbps > 0 ? String(dev.speed_limit_mbps) : "",
    placeholder: "ör. 5",
    mono: true,
    confirmText: "Uygula",
    onConfirm: async (val) => {
      const res = await ctxRefs.api.set_device_limit(dev.ip, val);
      if (!res.ok) return res.mesaj;
      if (res.veri) ctxRefs.applySnap(res.veri);
      showToast(res.mesaj, "success");
      return null;
    },
  });
}

function openRenameModal(dev) {
  if (!dev) return;
  ctxRefs.openPromptModal({
    title: "Cihazı Yeniden Adlandır",
    label: `${dev.ip} için özel cihaz adı (boş bırakırsanız varsayılana döner):`,
    value: dev.is_estimated ? "" : dev.primary_name,
    placeholder: "ör. Salon Cihazı",
    confirmText: "Kaydet",
    onConfirm: async (val) => {
      const res = await ctxRefs.api.rename_device(dev.ip, val);
      if (!res.ok) return res.mesaj;
      if (res.veri) ctxRefs.applySnap(res.veri);
      showToast(res.mesaj, "success");
      return null;
    },
  });
}

async function doQuickPause(ip, minutes) {
  const res = await ctxRefs.api.pause_device(ip, minutes);
  if (res.veri) ctxRefs.applySnap(res.veri);
  showToast(res.mesaj, res.ok ? (minutes > 0 ? "warning" : "success") : "error");
}

function openQuotaModal(dev) {
  if (!dev) return;
  const q = dev.quota || { daily_gb: 0, monthly_gb: 0 };
  let dInp = null;
  let mInp = null;
  ctxRefs.openPromptModal({
    title: `Veri Kotası — ${dev.primary_name}`,
    confirmText: "Uygula",
    buildBody: (container) => {
      const stack = document.createElement("div");
      stack.className = "modal-form-stack";
      stack.innerHTML = `
        <p class="muted">Kota dolduğunda cihazın bağlantısı otomatik durdurulur (0 = sınırsız).</p>
        <div class="modal-form-row">
          <div class="field-wrap">
            <label class="field-lbl">Günlük kota (GB)</label>
            <input id="q-daily-inp" class="input mono" type="text" placeholder="ör. 2">
          </div>
          <div class="field-wrap">
            <label class="field-lbl">Aylık kota (GB)</label>
            <input id="q-monthly-inp" class="input mono" type="text" placeholder="ör. 30">
          </div>
        </div>
      `;
      dInp = stack.querySelector("#q-daily-inp");
      mInp = stack.querySelector("#q-monthly-inp");
      dInp.value = q.daily_gb > 0 ? String(q.daily_gb) : "";
      mInp.value = q.monthly_gb > 0 ? String(q.monthly_gb) : "";
      container.appendChild(stack);
    },
    onConfirm: async () => {
      const res = await ctxRefs.api.set_device_quota(dev.ip, dInp?.value || "0", mInp?.value || "0");
      if (!res.ok) return res.mesaj;
      if (res.veri) ctxRefs.applySnap(res.veri);
      showToast(res.mesaj, "success");
      return null;
    },
  });
}

function openPauseModal(dev) {
  if (!dev) return;
  const sc = dev.schedule || { enabled: false, start: "23:00", end: "07:00" };
  let chk = null;
  let stInp = null;
  let enInp = null;
  ctxRefs.openPromptModal({
    title: `Duraklat ve Sessiz Saat — ${dev.primary_name}`,
    confirmText: "Zamanlamayı Kaydet",
    buildBody: (container) => {
      const stack = document.createElement("div");
      stack.className = "modal-form-stack";
      stack.innerHTML = `
        <div>
          <span class="field-lbl">Hızlı geçici duraklatma</span>
          <div class="pause-chips" style="margin-top:6px;">
            <button type="button" class="btn btn-glass btn-sm" data-pmin="15">15 dk Duraklat</button>
            <button type="button" class="btn btn-glass btn-sm" data-pmin="60">1 saat Duraklat</button>
            <button type="button" class="btn btn-glass btn-sm" data-pmin="0">Duraklatmayı Kaldır</button>
          </div>
        </div>
        <div class="divider"></div>
        <div class="set-switch-row">
          <span>Sessiz saat zamanlaması (otomatik kes)</span>
          <label class="toggle-md"><input id="sc-en-inp" type="checkbox" class="toggle-input"><span class="toggle-track"><span class="toggle-thumb"></span></span></label>
        </div>
        <div class="modal-form-row">
          <div class="field-wrap">
            <label class="field-lbl">Başlangıç (SS:DD)</label>
            <input id="sc-st-inp" class="input mono" type="text" placeholder="23:00">
          </div>
          <div class="field-wrap">
            <label class="field-lbl">Bitiş (SS:DD)</label>
            <input id="sc-en-time" class="input mono" type="text" placeholder="07:00">
          </div>
        </div>
      `;
      chk = stack.querySelector("#sc-en-inp");
      stInp = stack.querySelector("#sc-st-inp");
      enInp = stack.querySelector("#sc-en-time");
      chk.checked = Boolean(sc.enabled);
      stInp.value = sc.start || "23:00";
      enInp.value = sc.end || "07:00";
      stack.querySelectorAll("button[data-pmin]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await doQuickPause(dev.ip, Number(btn.dataset.pmin));
          document.getElementById("prompt-modal-backdrop")?.classList.add("hidden");
        });
      });
      container.appendChild(stack);
    },
    onConfirm: async () => {
      const res = await ctxRefs.api.set_device_schedule(dev.ip, Boolean(chk?.checked), stInp?.value || "", enInp?.value || "");
      if (!res.ok) return res.mesaj;
      if (res.veri) ctxRefs.applySnap(res.veri);
      showToast(res.mesaj, "success");
      return null;
    },
  });
}

function hideContextMenu() {
  document.getElementById("device-ctx-menu")?.classList.add("hidden");
}

function showContextMenu(evt, dev) {
  evt.preventDefault();
  selectedIp = dev.ip;
  syncSelectionUI();

  const menu = document.getElementById("device-ctx-menu");
  menu.innerHTML = "";
  const items = [
    dev.status !== "Onaylı" && { icon: "i-check", text: "İzin Ver", fn: () => doApprove(dev.ip) },
    dev.status !== "Engelli" && { icon: "i-blocked", text: "Engelle", danger: true, fn: () => doBlock(dev.ip) },
    dev.status === "Engelli" && { icon: "i-check", text: "Engeli Kaldır", fn: () => doUnblock(dev.ip) },
    { sep: true },
    { icon: "i-wifi", text: "İnternet Çıkışını Seç...", fn: () => {
      document.querySelector('[data-page="network"]').click();
      const kind = document.getElementById("net-kind");
      kind.value = "devices";
      kind.dispatchEvent(new Event("change"));
      document.getElementById("net-target").value = dev.ip;
      setTimeout(() => document.getElementById("net-line").focus(),180);
    } },
    { icon: "i-star", text: "Cihaz Profili...", fn: () => openProfile(dev) },
    { icon: "i-gauge", text: "Hız Sınırı Ayarla...", fn: () => openLimitModal(dev) },
    { icon: "i-activity", text: "Veri Kotası Ayarla...", fn: () => openQuotaModal(dev) },
    dev.pause?.paused
      ? { icon: "i-play", text: "Duraklatmayı Kaldır", fn: () => doQuickPause(dev.ip, 0) }
      : { icon: "i-pause", text: "15 dk Duraklat", fn: () => doQuickPause(dev.ip, 15) },
    { icon: "i-history", text: "Duraklat / Sessiz Saat...", fn: () => openPauseModal(dev) },
    { icon: "i-edit", text: "Yeniden Adlandır...", fn: () => openRenameModal(dev) },
    {
      icon: "i-adblock",
      text: dev.adblock_exempt ? "Bu cihaz için reklam engelleyiciyi aç" : "Bu cihaz için reklam engelleyiciyi kapat",
      fn: () => doToggleExempt(dev.ip, !dev.adblock_exempt),
    },
  ].filter(Boolean);

  for (const item of items) {
    if (item.sep) {
      const sep = document.createElement("div");
      sep.className = "ctx-sep";
      menu.appendChild(sep);
      continue;
    }
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = item.danger ? "ctx-item danger" : "ctx-item";
    btn.append(makeIcon(item.icon), Object.assign(document.createElement("span"), { textContent: item.text }));
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      hideContextMenu();
      item.fn();
    });
    menu.appendChild(btn);
  }

  menu.classList.remove("hidden");
  const mw = menu.offsetWidth || 230;
  const mh = menu.offsetHeight || 200;
  const x = Math.min(evt.clientX, window.innerWidth - mw - 12);
  const y = Math.min(evt.clientY, window.innerHeight - mh - 12);
  menu.style.left = `${Math.max(8, x)}px`;
  menu.style.top = `${Math.max(8, y)}px`;
}

function syncSelectionUI() {
  const dev = getSelectedDevice();
  const list = document.getElementById("devices-list");
  for (const row of list.children) {
    row.classList.toggle("selected", row.dataset.ip === selectedIp);
  }

  document.getElementById("dev-act-approve").disabled = !dev || dev.status === "Onaylı";
  document.getElementById("dev-act-block").disabled = !dev || dev.status === "Engelli";
  document.getElementById("dev-act-unblock").disabled = !dev || dev.status !== "Engelli";
  document.getElementById("dev-act-limit").disabled = !dev;
  document.getElementById("dev-act-quota").disabled = !dev;
  document.getElementById("dev-act-pause").disabled = !dev;
  document.getElementById("dev-act-rename").disabled = !dev;
  renderSparkline();

  const detailTxt = document.getElementById("device-detail-text");
  const exemptWrap = document.getElementById("device-exempt-wrap");
  const exemptChk = document.getElementById("device-exempt-toggle");

  if (!dev) {
    detailTxt.textContent = "Ayrıntı, reklam muafiyeti veya sağ tık eylemleri için bir cihaz seçin.";
    exemptWrap.classList.add("hidden");
    return;
  }
  const macPart = dev.mac ? ` • ${dev.mac}` : "";
  detailTxt.textContent = `${dev.ip}${macPart} • Günlük ${dev.daily_fmt} • Aylık ${dev.monthly_fmt} • Son görülme ${dev.last_seen}`;
  exemptChk.checked = Boolean(dev.adblock_exempt);
  exemptWrap.classList.remove("hidden");
}

function createDeviceRow(dev) {
  const row = document.createElement("div");
  row.className = "device-row devices-grid";
  row.dataset.ip = dev.ip;
  row.tabIndex = 0;

  row.innerHTML = `
    <div class="dev-identity">
      <div class="dev-ico-box"></div>
      <div class="dev-name-wrap">
        <div class="dev-name-line">
          <span class="dev-name"></span>
          <span class="badge badge-violet dev-limit-badge hidden"></span>
          <span class="badge badge-muted dev-quota-badge hidden"></span>
          <span class="badge badge-warn dev-pause-badge hidden"></span>
          <span class="badge badge-warn dev-exempt-badge hidden">Reklam Muaf</span>
        </div>
        <div class="dev-sub">
          <span class="mono dev-ip-lbl"></span>
          <span class="dev-est-lbl hidden"></span>
        </div>
      </div>
    </div>
    <div><span class="badge dev-status-badge"></span></div>
    <div class="align-r dev-metric dim dev-conns"></div>
    <div class="align-r dev-metric dev-speed"></div>
    <div class="align-r dev-metric dim dev-total"></div>
  `;

  row.addEventListener("click", () => {
    selectedIp = dev.ip;
    syncSelectionUI();
  });
  row.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      selectedIp = dev.ip;
      syncSelectionUI();
    }
  });
  row.addEventListener("contextmenu", (e) => {
    const fresh = lastDevices.find((d) => d.ip === row.dataset.ip) || dev;
    showContextMenu(e, fresh);
  });
  return row;
}

function patchDeviceRow(row, dev) {
  const sig = JSON.stringify([
    dev.primary_name, dev.estimated_label, dev.is_estimated, dev.device_type,
    dev.status, dev.active_conns, dev.speed_mbps, dev.total_bytes_fmt,
    dev.speed_limit_mbps, dev.adblock_exempt, dev.quota, dev.pause,
  ]);
  if (row.dataset.sig === sig) {
    row.classList.toggle("selected", dev.ip === selectedIp);
    return;
  }
  row.dataset.sig = sig;
  row.classList.toggle("selected", dev.ip === selectedIp);
  row.classList.toggle("is-blocked", dev.status === "Engelli");

  const icoId = DEVICE_ICON_MAP[dev.device_type] || "i-devices";
  const icoBox = row.querySelector(".dev-ico-box");
  if (icoBox.dataset.ico !== icoId) {
    icoBox.dataset.ico = icoId;
    icoBox.innerHTML = "";
    icoBox.appendChild(makeIcon(icoId));
  }

  row.querySelector(".dev-name").textContent = dev.primary_name;
  row.querySelector(".dev-ip-lbl").textContent = dev.ip;

  const estEl = row.querySelector(".dev-est-lbl");
  if (dev.is_estimated && dev.estimated_label) {
    estEl.textContent = `• ${dev.estimated_label}`;
    estEl.classList.remove("hidden");
  } else {
    estEl.classList.add("hidden");
  }

  const limBadge = row.querySelector(".dev-limit-badge");
  if (dev.speed_limit_mbps > 0) {
    limBadge.textContent = `${dev.speed_limit_mbps} Mbps sınır`;
    limBadge.classList.remove("hidden");
  } else {
    limBadge.classList.add("hidden");
  }

  const qBadge = row.querySelector(".dev-quota-badge");
  const q = dev.quota || {};
  if (qBadge) {
    if (q.daily_gb > 0 || q.monthly_gb > 0) {
      const pct = Math.round(Math.max(q.daily_pct || 0, q.monthly_pct || 0));
      qBadge.textContent = q.exceeded ? "Kota doldu" : `Kota %${pct}`;
      qBadge.className = `badge dev-quota-badge ${q.exceeded ? "badge-danger" : q.warning ? "badge-warn" : "badge-muted"}`;
    } else {
      qBadge.className = "badge badge-muted dev-quota-badge hidden";
    }
  }

  const pBadge = row.querySelector(".dev-pause-badge");
  const p = dev.pause || {};
  if (pBadge) {
    if (p.paused) {
      pBadge.textContent = p.by_schedule ? "Sessiz saat" : `Duraklatıldı • ${formatRemShort(p.remaining_sec)}`;
      pBadge.classList.remove("hidden");
    } else {
      pBadge.classList.add("hidden");
    }
  }

  row.querySelector(".dev-exempt-badge").classList.toggle("hidden", !dev.adblock_exempt);

  const st = statusMeta(dev.status);
  const stBadge = row.querySelector(".dev-status-badge");
  stBadge.className = `badge dev-status-badge ${st.cls}`;
  stBadge.textContent = st.label;

  row.querySelector(".dev-conns").textContent = String(dev.active_conns);
  row.querySelector(".dev-speed").textContent = `${Number(dev.speed_mbps).toFixed(2)} Mbps`;
  row.querySelector(".dev-total").textContent = dev.total_bytes_fmt;
}

export function renderDevices(snap) {
  lastDevices = snap.devices || [];
  lastTotalSpeedHist = Array.isArray(snap.speed_history) ? snap.speed_history : [];
  document.getElementById("devices-count-pill").textContent = `${lastDevices.length} cihaz`;

  const list = document.getElementById("devices-list");
  const empty = document.getElementById("devices-empty");
  const colHdr = document.getElementById("devices-col-hdr");

  if (lastDevices.length === 0) {
    selectedIp = null;
    list.innerHTML = "";
    list.classList.add("hidden");
    colHdr.classList.add("hidden");
    empty.classList.remove("hidden");
    syncSelectionUI();
    return;
  }

  empty.classList.add("hidden");
  list.classList.remove("hidden");
  colHdr.classList.remove("hidden");

  if (selectedIp && !lastDevices.some((d) => d.ip === selectedIp)) {
    selectedIp = null;
  }

  // Anahtarlı DOM uzlaştırma (sıfır titreme, seçim ve odak korunur)
  const existing = new Map();
  for (const child of list.children) existing.set(child.dataset.ip, child);

  const keepIps = new Set(lastDevices.map((d) => d.ip));
  for (const [ip, node] of existing.entries()) {
    if (!keepIps.has(ip)) node.remove();
  }

  lastDevices.forEach((dev, idx) => {
    let row = existing.get(dev.ip);
    if (!row) row = createDeviceRow(dev);
    patchDeviceRow(row, dev);
    const currentAtIdx = list.children[idx];
    if (currentAtIdx !== row) {
      list.insertBefore(row, currentAtIdx || null);
    }
  });

  syncSelectionUI();
}
