// Veri Kullanımı (Geçmiş) sayfası: 3 katmanlı düzen (Özet KPI -> Cihaz Bazlı Kullanım -> Günlük Grafik)

import { makeIcon, setBtnBusy, showToast } from "./toast.js";

const DEVICE_ICON_MAP = {
  phone: "i-phone",
  tablet: "i-tablet",
  pc: "i-pc",
  unknown: "i-devices",
};

const ALL_KEY = "__ALL__";

let selectedIp = null; // cihaz IP'si veya ALL_KEY ("Tüm cihazlar")
let chartSpan = 7;     // 7 | 30
let lastUsage = null;
let lastSig = "";
let pageIndex = 0;
const PAGE_SIZE = 25;

function formatBytes(num) {
  const n = Number(num || 0);
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  return `${(n / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

function shortDate(iso) {
  if (!iso || iso.length < 10) return iso || "";
  return `${iso.slice(8, 10)}.${iso.slice(5, 7)}`;
}

function stateMeta(dev) {
  const st = dev.state || (dev.is_online ? "online" : "offline");
  if (st === "online") {
    const extra = dev.active_conns > 0
      ? `Şu an bağlı (${dev.active_conns} aktif bağlantı)`
      : (dev.last_seen ? `Oturumda bağlı (son: ${dev.last_seen})` : "Şu an bağlı");
    return { cls: "is-online", label: "Bağlı", tip: extra, offline: false };
  }
  if (st === "blocked") {
    return { cls: "is-blocked", label: "Engelli", tip: "Engellenmiş cihaz", offline: true };
  }
  return { cls: "is-offline", label: "Çevrimdışı", tip: "Önceki oturumdan kayıtlı kullanım", offline: true };
}

export function initHistory({ api, applySnap, openPromptModal }) {
  for (const [id,delta] of [["usage-prev",-1],["usage-next",1]]) {
    document.getElementById(id).onclick = () => {
      pageIndex += delta;
      renderHistory({usage:lastUsage});
    };
  }
  const btnCsv = document.getElementById("btn-usage-csv");
  const btnClear = document.getElementById("btn-usage-clear");
  const btn7 = document.getElementById("usage-span-7");
  const btn30 = document.getElementById("usage-span-30");
  const btnAllChart = document.getElementById("btn-usage-all-chart");
  const kpiGrid = document.getElementById("usage-kpi-grid");

  btnCsv?.addEventListener("click", async () => {
    setBtnBusy(btnCsv, true, "Kaydediliyor...");
    try {
      const res = await api.export_usage_csv();
      if (!res.veri?.cancelled) showToast(res.mesaj, res.ok ? "success" : "warning");
    } finally {
      setBtnBusy(btnCsv, false);
    }
  });

  btnClear?.addEventListener("click", () => {
    openPromptModal({
      title: "Kullanım geçmişini temizle",
      bodyHtml: "Tüm cihazların günlük ve toplam veri kullanım kayıtları silinsin mi?",
      confirmText: "Temizle",
      onConfirm: async () => {
        const res = await api.clear_usage();
        selectedIp = null;
        lastSig = "";
        if (res.veri) applySnap(res.veri);
        showToast(res.mesaj, res.ok ? "info" : "error");
        return null;
      },
    });
  });

  const setSpan = (span) => {
    chartSpan = span;
    btn7?.classList.toggle("active", span === 7);
    btn30?.classList.toggle("active", span === 30);
    renderChart();
  };
  btn7?.addEventListener("click", () => setSpan(7));
  btn30?.addEventListener("click", () => setSpan(30));

  const selectAll = () => {
    selectedIp = ALL_KEY;
    syncSelection();
  };
  btnAllChart?.addEventListener("click", selectAll);
  kpiGrid?.addEventListener("click", selectAll);
  kpiGrid?.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      selectAll();
    }
  });
}

function getActiveChartSeries() {
  const devices = lastUsage?.devices || [];
  if (selectedIp && selectedIp !== ALL_KEY) {
    const dev = devices.find((d) => d.ip === selectedIp);
    if (dev && Array.isArray(dev.days) && dev.days.length > 0) {
      return { label: dev.name, days: dev.days, isAll: false };
    }
  }
  const overall = lastUsage?.overall_days;
  if (Array.isArray(overall) && overall.length > 0) {
    return { label: "Tüm cihazlar", days: overall, isAll: true };
  }
  if (devices[0]?.days?.length) {
    return { label: devices[0].name, days: devices[0].days, isAll: false };
  }
  return null;
}

function renderChart() {
  const card = document.getElementById("usage-chart-card");
  const titleEl = document.getElementById("usage-chart-title");
  const periodEl = document.getElementById("usage-chart-period");
  const maxEl = document.getElementById("usage-chart-max");
  const chartEl = document.getElementById("usage-chart");
  const axisEl = document.getElementById("usage-axis");
  const btnAll = document.getElementById("btn-usage-all-chart");

  const series = getActiveChartSeries();
  if (!series) {
    card.classList.add("hidden");
    return;
  }

  card.classList.remove("hidden");
  titleEl.textContent = `${series.label} — Son ${chartSpan} gün`;
  btnAll?.classList.toggle("active", series.isAll);

  const slice = series.days.slice(-chartSpan);
  const periodTotal = slice.reduce((acc, pt) => acc + Number(pt.bytes || 0), 0);
  const maxVal = Math.max(0, ...slice.map((x) => Number(x.bytes || 0)));

  if (periodEl) periodEl.textContent = formatBytes(periodTotal);
  if (maxEl) maxEl.textContent = maxVal > 0 ? formatBytes(maxVal) : "";

  chartEl.classList.toggle("is-dense", chartSpan > 7);
  chartEl.innerHTML = "";
  const safeMax = Math.max(1, maxVal);
  for (const pt of slice) {
    const b = Number(pt.bytes || 0);
    const col = document.createElement("div");
    col.className = "bar-col";
    col.title = `${shortDate(pt.date)}: ${formatBytes(b)}`;

    const bar = document.createElement("div");
    bar.className = b === 0 ? "bar zero" : "bar";
    const pct = b === 0 ? 4 : Math.max(10, Math.round((b / safeMax) * 100));
    bar.style.height = `${pct}%`;

    col.appendChild(bar);
    chartEl.appendChild(col);
  }

  if (axisEl) {
    axisEl.innerHTML = "";
    if (chartSpan === 7) {
      axisEl.classList.add("is-per-day");
      slice.forEach((pt, idx) => {
        const sp = document.createElement("span");
        sp.textContent = shortDate(pt.date);
        if (idx === slice.length - 1) sp.classList.add("is-today");
        axisEl.appendChild(sp);
      });
    } else {
      axisEl.classList.remove("is-per-day");
      const midIdx = Math.floor(slice.length / 2);
      for (const idx of [0, midIdx, slice.length - 1]) {
        const sp = document.createElement("span");
        sp.textContent = shortDate(slice[idx]?.date);
        axisEl.appendChild(sp);
      }
    }
  }
}

function syncSelection() {
  const list = document.getElementById("usage-list");
  const kpiGrid = document.getElementById("usage-kpi-grid");
  const isAll = selectedIp === ALL_KEY;
  kpiGrid?.classList.toggle("is-selected", isAll);
  for (const row of list.children) {
    row.classList.toggle("selected", !isAll && row.dataset.ip === selectedIp);
  }
  renderChart();
}

function buildUsageRow(dev) {
  const row = document.createElement("div");
  row.className = "usage-row usage-grid";
  row.dataset.ip = dev.ip;
  row.tabIndex = 0;
  row.innerHTML = `
    <div class="usage-dev-cell">
      <div class="usage-dev-ico" data-role="ico"></div>
      <div class="usage-dev-meta">
        <div class="usage-dev-top">
          <span class="usage-name" data-role="name"></span>
          <span class="usage-share-txt" data-role="share"></span>
        </div>
        <div class="usage-share-track"><div class="usage-share-fill" data-role="bar"></div></div>
      </div>
    </div>
    <div class="usage-status-cell">
      <span class="usage-state-pill" data-role="pill">
        <span class="usage-state-dot"></span>
        <span data-role="pill-lbl"></span>
      </span>
    </div>
    <span class="usage-num is-strong" data-role="today"></span>
    <span class="usage-num dim" data-role="week"></span>
    <span class="usage-num dim" data-role="month"></span>
    <span class="usage-num is-strong" data-role="total"></span>
  `;

  const selectThis = () => {
    selectedIp = dev.ip;
    syncSelection();
  };
  row.addEventListener("click", selectThis);
  row.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      selectThis();
    }
  });
  return row;
}

function patchUsageRow(row, dev) {
  const meta = stateMeta(dev);
  row.classList.toggle("is-offline", meta.offline);

  const icoId = DEVICE_ICON_MAP[dev.device_type] || "i-devices";
  const icoBox = row.querySelector('[data-role="ico"]');
  if (icoBox && icoBox.dataset.ico !== icoId) {
    icoBox.dataset.ico = icoId;
    icoBox.innerHTML = "";
    icoBox.appendChild(makeIcon(icoId));
  }

  const nameEl = row.querySelector('[data-role="name"]');
  nameEl.textContent = dev.name;
  nameEl.title = dev.name;

  const pct = Math.max(0, Math.min(100, Number(dev.share_pct ?? 0)));
  const shareEl = row.querySelector('[data-role="share"]');
  shareEl.textContent = pct >= 1 ? `%${Math.round(pct)}` : (pct > 0 ? "<%1" : "");

  const barEl = row.querySelector('[data-role="bar"]');
  barEl.style.width = `${Math.max(pct > 0 ? 4 : 0, pct)}%`;

  const pillEl = row.querySelector('[data-role="pill"]');
  pillEl.className = `usage-state-pill ${meta.cls}`;
  pillEl.title = meta.tip;
  row.querySelector('[data-role="pill-lbl"]').textContent = meta.label;

  row.querySelector('[data-role="today"]').textContent = formatBytes(dev.today);
  row.querySelector('[data-role="week"]').textContent = formatBytes(dev.week);
  row.querySelector('[data-role="month"]').textContent = formatBytes(dev.month);
  row.querySelector('[data-role="total"]').textContent = formatBytes(dev.total);
}

export function renderHistory(snap) {
  const usage = snap.usage || { totals: { today: 0, week: 0, month: 0, total: 0 }, overall_days: [], devices: [] };
  lastUsage = usage;
  const devices = usage.devices || [];

  const headMeta = document.getElementById("usage-head-meta");
  const kpiGrid = document.getElementById("usage-kpi-grid");
  const devPanel = document.getElementById("usage-devices-panel");
  const onlinePill = document.getElementById("usage-online-pill");
  const offlinePill = document.getElementById("usage-offline-pill");
  const list = document.getElementById("usage-list");
  const empty = document.getElementById("usage-empty");
  const chartCard = document.getElementById("usage-chart-card");

  if (devices.length === 0) {
    selectedIp = null;
    lastSig = "empty";
    headMeta?.classList.add("hidden");
    kpiGrid?.classList.add("hidden");
    devPanel?.classList.add("hidden");
    list.innerHTML = "";
    chartCard?.classList.add("hidden");
    empty?.classList.remove("hidden");
    return;
  }

  empty?.classList.add("hidden");
  headMeta?.classList.remove("hidden");
  kpiGrid?.classList.remove("hidden");
  devPanel?.classList.remove("hidden");

  if (!selectedIp || (selectedIp !== ALL_KEY && !devices.some((d) => d.ip === selectedIp))) {
    selectedIp = devices.length > 1 ? ALL_KEY : devices[0].ip;
  }

  const pages = Math.ceil(devices.length/PAGE_SIZE);
  pageIndex = Math.max(0,Math.min(pageIndex,pages-1));
  const visible = devices.slice(pageIndex*PAGE_SIZE,(pageIndex+1)*PAGE_SIZE);
  document.getElementById("usage-pages").classList.toggle("hidden",pages <= 1);
  document.getElementById("usage-number").textContent = (pageIndex+1)+" / "+pages;
  document.getElementById("usage-prev").disabled = !pageIndex;
  document.getElementById("usage-next").disabled = pageIndex+1 >= pages;
  const sig = JSON.stringify([
    pageIndex, usage.totals,
    devices.map((d) => [d.ip, d.name, d.state, d.active_conns, d.device_type, d.share_pct, d.today, d.week, d.month, d.total]),
  ]);
  if (sig === lastSig) {
    syncSelection();
    return;
  }
  lastSig = sig;

  // Katman 1: Özet KPI kartları
  const t = usage.totals || {};
  document.getElementById("usage-kpi-today").textContent = formatBytes(t.today);
  document.getElementById("usage-kpi-week").textContent = formatBytes(t.week);
  document.getElementById("usage-kpi-month").textContent = formatBytes(t.month);
  document.getElementById("usage-kpi-total").textContent = formatBytes(t.total);

  // Katman 2 üst özet rozetleri
  const onlineCnt = devices.filter((d) => d.state === "online" || d.is_online).length;
  const offlineCnt = devices.length - onlineCnt;
  if (headMeta) headMeta.textContent = `${devices.length} cihaz`;
  if (onlinePill) {
    onlinePill.textContent = `${onlineCnt} bağlı`;
    onlinePill.classList.toggle("hidden", onlineCnt === 0);
  }
  if (offlinePill) {
    offlinePill.textContent = `${offlineCnt} çevrimdışı`;
    offlinePill.classList.toggle("hidden", offlineCnt === 0);
  }

  // Anahtarlı DOM fark güncellemesi
  const existing = new Map();
  for (const child of list.children) existing.set(child.dataset.ip, child);
  const keep = new Set(visible.map((d) => d.ip));
  for (const [ip, node] of existing.entries()) {
    if (!keep.has(ip)) node.remove();
  }

  visible.forEach((dev, idx) => {
    let row = existing.get(dev.ip);
    if (!row) row = buildUsageRow(dev);
    patchUsageRow(row, dev);
    const cur = list.children[idx];
    if (cur !== row) list.insertBefore(row, cur || null);
  });

  syncSelection();
}
