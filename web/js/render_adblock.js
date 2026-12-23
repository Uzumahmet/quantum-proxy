// Reklam Engelleyici sayfası: etkileşimli Kalkan sahnesi, yüzen pop-up'lar, sayaçlar ve Özelleştir (kategoriler + liste sağlayıcıları) modalı

import { setBtnBusy, showToast } from "./toast.js";

let animNums = { today: 0, total: 0 };

function fmtCount(n) {
  return Number(n || 0).toLocaleString("tr-TR");
}

function animateCounter(el, key, targetVal) {
  const from = animNums[key] ?? 0;
  if (from === targetVal) {
    el.textContent = String(targetVal);
    return;
  }
  const start = performance.now();
  const dur = 360;
  const tick = (now) => {
    const t = Math.min(1, (now - start) / dur);
    const eased = 1 - Math.pow(1 - t, 3);
    const cur = Math.round(from + (targetVal - from) * eased);
    el.textContent = String(cur);
    if (t < 1) {
      requestAnimationFrame(tick);
    } else {
      animNums[key] = targetVal;
      el.textContent = String(targetVal);
    }
  };
  requestAnimationFrame(tick);
}

export function openAdblockModal() {
  document.getElementById("ab-modal-backdrop")?.classList.remove("hidden");
}

export function closeAdblockModal() {
  document.getElementById("ab-modal-backdrop")?.classList.add("hidden");
}

export function initAdblock({ api, applySnap }) {
  const master = document.getElementById("ab-master-toggle");
  const shieldBtn = document.getElementById("btn-ab-shield");
  const modalBd = document.getElementById("ab-modal-backdrop");

  const setEnabled = async (nextVal) => {
    const res = await api.set_adblock_enabled(nextVal);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, res.ok ? (nextVal ? "success" : "warning") : "error");
  };

  master?.addEventListener("change", () => setEnabled(master.checked));
  shieldBtn?.addEventListener("click", () => {
    const nextVal = !(master?.checked);
    if (master) master.checked = nextVal;
    setEnabled(nextVal);
  });

  const localChk = document.getElementById("ab-local-pc-toggle");
  localChk?.addEventListener("change", async () => {
    const res = await api.set_adblock_local_pc(localChk.checked);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, res.ok ? (localChk.checked ? "success" : "info") : "error");
  });

  document.getElementById("btn-ab-customize")?.addEventListener("click", openAdblockModal);
  document.getElementById("btn-close-ab-modal")?.addEventListener("click", closeAdblockModal);
  modalBd?.addEventListener("click", (e) => { if (e.target === modalBd) closeAdblockModal(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeAdblockModal(); });

  const triggerUpdate = async (pid = "") => {
    const res = await api.update_blocklists_now(pid);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, res.ok ? "info" : "warning");
  };

  document.getElementById("btn-ab-update-stage")?.addEventListener("click", () => triggerUpdate(""));
  document.getElementById("btn-ab-update-all")?.addEventListener("click", () => triggerUpdate(""));

  document.getElementById("ab-prov-auto-toggle")?.addEventListener("change", async (e) => {
    const res = await api.set_blocklist_auto_update(e.target.checked);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, res.ok ? "info" : "error");
  });

  // Sağlayıcı aç/kapa ve tekli güncelleme delegasyonu
  const provRoot = document.getElementById("ab-providers-list");
  provRoot?.addEventListener("change", async (e) => {
    const inp = e.target.closest("input[data-prov-id]");
    if (!inp) return;
    const res = await api.set_blocklist_provider(inp.dataset.provId, inp.checked);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, res.ok ? (inp.checked ? "success" : "info") : "error");
  });
  provRoot?.addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-prov-refresh]");
    if (!btn) return;
    await triggerUpdate(btn.dataset.provRefresh);
  });

  const btnImp = document.getElementById("btn-ab-import");
  btnImp?.addEventListener("click", async () => {
    setBtnBusy(btnImp, true, "Yükleniyor...");
    try {
      const res = await api.import_adblock_file();
      if (res.veri && !res.veri.cancelled) applySnap(res.veri);
      if (!res.veri?.cancelled) showToast(res.mesaj, res.ok ? "success" : "error");
    } finally {
      setBtnBusy(btnImp, false);
    }
  });

  document.getElementById("btn-ab-clear-imp")?.addEventListener("click", async () => {
    const res = await api.clear_imported_adblock();
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, res.ok ? "info" : "error");
  });

  document.getElementById("btn-ab-clear-exempt")?.addEventListener("click", async () => {
    const res = await api.clear_adblock_exemptions();
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, res.ok ? "success" : "error");
  });

  // Kategori delegasyonu (Özelleştir modalı içinde)
  document.getElementById("ab-categories")?.addEventListener("change", async (e) => {
    const inp = e.target.closest("input[data-cat-key]");
    if (!inp) return;
    const key = inp.dataset.catKey;
    const res = await api.set_adblock_category(key, inp.checked);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, res.ok ? (inp.checked ? "success" : "info") : "error");
  });
}

function renderProviders(prov) {
  if (!prov) return;
  const totalBadge = document.getElementById("ab-prov-total-badge");
  if (totalBadge) {
    totalBadge.textContent = prov.updating
      ? "Güncelleniyor..."
      : `${fmtCount(prov.total_domains)} aktif adres`;
  }

  const autoChk = document.getElementById("ab-prov-auto-toggle");
  if (autoChk && autoChk.checked !== Boolean(prov.auto_update)) {
    autoChk.checked = Boolean(prov.auto_update);
  }

  const btnAll = document.getElementById("btn-ab-update-all");
  const btnStage = document.getElementById("btn-ab-update-stage");
  for (const b of [btnAll, btnStage]) {
    if (!b) continue;
    b.disabled = Boolean(prov.updating);
    const sp = b.querySelector("span");
    if (sp) sp.textContent = prov.updating ? "Güncelleniyor..." : (b === btnAll ? "Şimdi Güncelle" : "Listeleri Güncelle");
  }

  const root = document.getElementById("ab-providers-list");
  if (!root) return;

  for (const item of prov.items || []) {
    let row = root.querySelector(`[data-prov-row="${item.id}"]`);
    if (!row) {
      row = document.createElement("div");
      row.className = "subcard ab-prov-row";
      row.dataset.provRow = item.id;
      row.innerHTML = `
        <div class="ab-prov-info">
          <div class="ab-prov-title">
            <strong class="prov-name"></strong>
            <span class="badge badge-muted prov-fmt"></span>
            <span class="prov-meta muted"></span>
          </div>
          <p class="muted prov-desc"></p>
          <p class="prov-err hidden"></p>
        </div>
        <div class="ab-prov-acts">
          <button class="icon-btn prov-ref-btn" type="button" data-prov-refresh="${item.id}" title="Bu listeyi güncelle">
            <svg class="ico"><use href="#i-refresh"></use></svg>
          </button>
          <label class="toggle-md" aria-label="${item.name}">
            <input type="checkbox" class="toggle-input" data-prov-id="${item.id}">
            <span class="toggle-track"><span class="toggle-thumb"></span></span>
          </label>
        </div>
      `;
      row.querySelector(".prov-name").textContent = item.name;
      row.querySelector(".prov-fmt").textContent = item.format;
      row.querySelector(".prov-desc").textContent = item.desc;
      root.appendChild(row);
    }

    const metaEl = row.querySelector(".prov-meta");
    if (item.updating) {
      metaEl.textContent = "İndiriliyor...";
    } else if (item.domain_count > 0) {
      metaEl.textContent = `${fmtCount(item.domain_count)} adres • ${item.last_updated_fmt}`;
    } else {
      metaEl.textContent = item.last_updated_fmt;
    }

    const errEl = row.querySelector(".prov-err");
    if (item.last_error) {
      errEl.textContent = item.last_error;
      errEl.classList.remove("hidden");
    } else {
      errEl.classList.add("hidden");
    }

    const refBtn = row.querySelector(".prov-ref-btn");
    if (refBtn) refBtn.disabled = Boolean(prov.updating);

    const chk = row.querySelector(`input[data-prov-id="${item.id}"]`);
    if (chk && chk.checked !== Boolean(item.enabled)) chk.checked = Boolean(item.enabled);
  }
}

export function renderAdblock(snap) {
  const ab = snap.adblock;
  if (!ab) return;

  const isOn = Boolean(ab.enabled);
  const stage = document.getElementById("ab-stage");
  if (stage) stage.dataset.enabled = isOn ? "on" : "off";

  const master = document.getElementById("ab-master-toggle");
  if (master && master.checked !== isOn) master.checked = isOn;

  const badge = document.getElementById("ab-status-badge");
  badge.textContent = isOn ? "Koruma Açık" : "Kapalı";
  badge.className = isOn ? "badge badge-cyan" : "badge badge-danger";

  const prov = ab.providers;
  const provPill = document.getElementById("ab-prov-pill");
  if (provPill && prov) {
    if (prov.updating) {
      provPill.textContent = "Listeler güncelleniyor...";
      provPill.className = "badge badge-warn";
    } else if (prov.total_domains > 0) {
      provPill.textContent = `${fmtCount(prov.total_domains)} güncel adres`;
      provPill.className = "badge badge-muted";
    } else {
      provPill.textContent = "Gömülü listeler";
      provPill.className = "badge badge-muted";
    }
  }

  const lbl = document.getElementById("ab-toggle-lbl");
  if (lbl) lbl.textContent = isOn ? "Koruma Açık" : "Koruma Kapalı";

  const localEnabled = Boolean(ab.local_pc_enabled);
  const localActive = Boolean(ab.local_pc_active);
  const localPort = Number(ab.local_pc_port || 0);
  const localChk = document.getElementById("ab-local-pc-toggle");
  if (localChk && localChk.checked !== localEnabled) localChk.checked = localEnabled;

  const localCard = document.getElementById("ab-local-pc-card");
  if (localCard) localCard.classList.toggle("is-off", !(isOn && localEnabled));

  const localPill = document.getElementById("ab-local-pill");
  const localBadge = document.getElementById("ab-local-state-badge");
  if (isOn && localActive) {
    if (localPill) { localPill.textContent = "Bu Bilgisayar: Aktif"; localPill.className = "badge badge-cyan"; }
    if (localBadge) { localBadge.textContent = localPort ? `Aktif (127.0.0.1:${localPort})` : "Aktif"; localBadge.className = "badge badge-cyan"; }
  } else if (isOn && localEnabled) {
    if (localPill) { localPill.textContent = "Bu Bilgisayar: Açık"; localPill.className = "badge badge-cyan"; }
    if (localBadge) { localBadge.textContent = "Etkin"; localBadge.className = "badge badge-cyan"; }
  } else if (!isOn && localEnabled) {
    if (localPill) { localPill.textContent = "Bu Bilgisayar: Beklemede"; localPill.className = "badge badge-muted"; }
    if (localBadge) { localBadge.textContent = "Ana koruma kapalı"; localBadge.className = "badge badge-muted"; }
  } else {
    if (localPill) { localPill.textContent = "Bu Bilgisayar: Kapalı"; localPill.className = "badge badge-muted"; }
    if (localBadge) { localBadge.textContent = "Kapalı"; localBadge.className = "badge badge-muted"; }
  }

  const desc = document.getElementById("ab-stage-desc");
  if (desc) {
    if (!isOn) {
      desc.textContent = "Koruma kapalı. Bu bilgisayarda ve bağlı cihazlarda reklamlar, açılır pencereler ve takipçiler görünebilir.";
    } else if (localEnabled) {
      desc.textContent = "Bu bilgisayarda ve bağlı cihazlarda reklam, açılır pencere ve takipçiler engelleniyor; YouTube videoları ve temel servisler korunur.";
    } else {
      desc.textContent = "Yalnızca bağlı cihazlardaki reklamlar engelleniyor. Bu bilgisayarı da korumak için aşağıdaki anahtarı açın.";
    }
  }

  animateCounter(document.getElementById("ab-today-count"), "today", ab.today_count || 0);
  animateCounter(document.getElementById("ab-total-count"), "total", ab.total_count || 0);

  const exWarn = document.getElementById("ab-exempt-warn");
  const exCnt = Number(ab.exempt_count || 0);
  if (exWarn) {
    exWarn.classList.toggle("hidden", exCnt <= 0);
    if (exCnt > 0) {
      const txt = document.getElementById("ab-exempt-warn-text");
      if (txt) {
        txt.textContent = `Dikkat: ${exCnt} cihaz reklam engelleyiciden muaf tutuluyor — bu cihazda reklamlar engellenmez.`;
      }
    }
  }

  // 4 sade kategori kartı (Özelleştir modalı içinde)
  const catRoot = document.getElementById("ab-categories");
  for (const cat of ab.categories) {
    let card = catRoot.querySelector(`[data-cat-card="${cat.key}"]`);
    if (!card) {
      card = document.createElement("div");
      card.className = "subcard cat-card";
      card.dataset.catCard = cat.key;
      card.innerHTML = `
        <div class="cat-info">
          <div class="cat-title-row">
            <span class="cat-name"></span>
          </div>
          <p class="muted cat-desc"></p>
          <p class="cat-note hidden"></p>
        </div>
        <label class="toggle-md" aria-label="${cat.label}">
          <input type="checkbox" class="toggle-input" data-cat-key="${cat.key}">
          <span class="toggle-track"><span class="toggle-thumb"></span></span>
        </label>
      `;
      card.querySelector(".cat-name").textContent = cat.label;
      card.querySelector(".cat-desc").textContent = cat.desc;
      if (cat.warning) {
        const note = card.querySelector(".cat-note");
        note.textContent = "Bazı uygulamaların çalışmasını etkileyebilir.";
        note.classList.remove("hidden");
      }
      catRoot.appendChild(card);
    }
    const chk = card.querySelector(`input[data-cat-key="${cat.key}"]`);
    if (chk && chk.checked !== cat.enabled) chk.checked = cat.enabled;
  }

  renderProviders(prov);

  // Kendi listem bağlantısının yanındaki küçük bilgi
  const impDesc = document.getElementById("ab-import-desc");
  const btnClear = document.getElementById("btn-ab-clear-imp");
  if (ab.imported_count > 0) {
    impDesc.textContent = `(${fmtCount(ab.imported_count)} adres eklendi)`;
    btnClear.classList.remove("hidden");
  } else {
    impDesc.textContent = "";
    btnClear.classList.add("hidden");
  }
}
