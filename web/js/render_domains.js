// Alan Adları sayfası: Canlı tablo (1 sn), Ana alan adı gruplama + Detay, Cihaz/Tümü Engelleme, Gruplar, Beyaz Liste ve CSV

import { makeIcon, setBtnBusy, showToast } from "./toast.js";

let activeTab = "live"; // "live" | "blocked" | "groups" | "whitelist"
let selectedRoot = null;
const expandedRoots = new Set();
let lastSnap = null;
let lastLiveSig = "";
let lastBlockedSig = "";
let lastGroupsSig = "";
let lastWhiteSig = "";
let ctxRefs = null;

function getMonitor() {
  return lastSnap?.domain_monitor || { live: [], devices: [], blocked_rules: [], groups: [], total_blocked_attempts: 0 };
}

function getSelectedRow() {
  return getMonitor().live.find((r) => r.root === selectedRoot) || null;
}

function getWhitelistSet() {
  return new Set((lastSnap?.whitelist || []).map((d) => String(d).toLowerCase()));
}

function syncToolbarButtons() {
  const row = getSelectedRow();
  const wlBtn = document.getElementById("btn-dom-whitelist");
  if (wlBtn) {
    wlBtn.disabled = !row || Boolean(row.is_ip);
    const inWl = row && !row.is_ip && getWhitelistSet().has(row.root.toLowerCase());
    const sp = wlBtn.querySelector("span");
    if (sp) sp.textContent = inWl ? "İzin Listesinden Çıkar" : "İzin Listesi";
  }
  document.getElementById("btn-dom-block-all").disabled = !row;
  document.getElementById("btn-dom-block-dev").disabled = !row;
  document.getElementById("btn-dom-to-group").disabled = !row;
}

async function toggleQuickWhitelist(domain) {
  const clean = String(domain || "").trim().toLowerCase();
  if (!clean) return;
  const inWl = getWhitelistSet().has(clean);
  if (inWl) {
    const res = await ctxRefs.api.remove_whitelist_domain(clean);
    lastLiveSig = "";
    if (res.veri) ctxRefs.applySnap(res.veri);
    showToast(res.mesaj, res.ok ? "info" : "error");
    return;
  }
  const res = await ctxRefs.api.add_whitelist_domain(clean);
  lastLiveSig = "";
  if (res.veri) ctxRefs.applySnap(res.veri);
  if (res.ok) {
    showToast(`${clean} izin listesine eklendi (reklam engelleyiciden muaf).`, "success", async () => {
      const u = await ctxRefs.api.remove_whitelist_domain(clean);
      lastLiveSig = "";
      if (u.veri) ctxRefs.applySnap(u.veri);
      showToast("İzin listesi değişikliği geri alındı.", "info");
    });
  } else {
    showToast(res.mesaj, "error");
  }
}

export function initDomains({ api, applySnap, openPromptModal }) {
  ctxRefs = { api, applySnap, openPromptModal };

  const tabs = {
    live: [document.getElementById("tab-dom-live"), document.getElementById("dom-panel-live")],
    blocked: [document.getElementById("tab-dom-blocked"), document.getElementById("dom-panel-blocked")],
    groups: [document.getElementById("tab-dom-groups"), document.getElementById("dom-panel-groups")],
    whitelist: [document.getElementById("tab-whitelist"), document.getElementById("dom-panel-whitelist")],
  };

  const switchTab = (key) => {
    activeTab = key;
    for (const [k, [btn, panel]] of Object.entries(tabs)) {
      btn?.classList.toggle("active", k === key);
      panel?.classList.toggle("hidden", k !== key);
    }
    if (lastSnap) renderDomains(lastSnap);
  };
  for (const [k, [btn]] of Object.entries(tabs)) {
    btn?.addEventListener("click", () => switchTab(k));
  }

  // Filtre ve arama
  document.getElementById("dom-device-filter")?.addEventListener("change", () => { lastLiveSig = ""; if (lastSnap) renderDomains(lastSnap); });
  document.getElementById("domains-search")?.addEventListener("input", () => { lastLiveSig = ""; if (lastSnap) renderDomains(lastSnap); });

  // CSV Dışa Aktar
  const btnCsv = document.getElementById("btn-dom-csv");
  btnCsv?.addEventListener("click", async () => {
    setBtnBusy(btnCsv, true, "Kaydediliyor...");
    try {
      const res = await api.dom_export_csv();
      if (!res.veri?.cancelled) showToast(res.mesaj, res.ok ? "success" : "warning");
    } finally {
      setBtnBusy(btnCsv, false);
    }
  });

  // Canlı tablo: Tek tık İzin Listesine Ekle / Çıkar
  document.getElementById("btn-dom-whitelist")?.addEventListener("click", async () => {
    const row = getSelectedRow();
    if (!row || row.is_ip) return;
    await toggleQuickWhitelist(row.root);
  });

  // Canlı tablo: Tüm cihazlarda engelle
  document.getElementById("btn-dom-block-all")?.addEventListener("click", async () => {
    const row = getSelectedRow();
    if (!row) return;
    const res = await api.dom_block(row.root, "all");
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, res.ok ? "warning" : "error");
  });

  // Canlı tablo: Sadece seçili cihazda engelle
  document.getElementById("btn-dom-block-dev")?.addEventListener("click", async () => {
    const row = getSelectedRow();
    if (!row) return;
    const devFilter = document.getElementById("dom-device-filter")?.value || "";
    const targetIp = devFilter || (row.device_ips.length === 1 ? row.device_ips[0] : "");
    if (targetIp) {
      const res = await api.dom_block(row.root, targetIp);
      if (res.veri) applySnap(res.veri);
      showToast(res.mesaj, res.ok ? "warning" : "error");
      return;
    }
    openPromptModal({
      title: `Cihazda Engelle — ${row.root}`,
      label: `Engellenecek cihaz IP'si (kullananlar: ${row.device_ips.join(", ")}):`,
      value: row.device_ips[0] || "",
      mono: true,
      confirmText: "Engelle",
      onConfirm: async (ipVal) => {
        const clean = (ipVal || "").trim();
        if (!clean) return "Cihaz IP'si girin.";
        const res = await api.dom_block(row.root, clean);
        if (!res.ok) return res.mesaj;
        if (res.veri) applySnap(res.veri);
        showToast(res.mesaj, "warning");
        return null;
      },
    });
  });

  // Canlı tablo: Gruba Ekle
  document.getElementById("btn-dom-to-group")?.addEventListener("click", () => {
    const row = getSelectedRow();
    if (!row) return;
    const groups = getMonitor().groups || [];
    const hint = groups.length > 0 ? `Mevcut gruplar: ${groups.map((g) => g.name).join(", ")}` : "Henüz grup yok — yeni grup adı yazabilirsiniz (ör. TikTok)";
    openPromptModal({
      title: `Gruba Ekle — ${row.root}`,
      label: `Grup adı (${hint}):`,
      value: groups[0]?.name || "",
      placeholder: "ör. TikTok",
      confirmText: "Ekle",
      onConfirm: async (gName) => {
        const clean = (gName || "").trim();
        if (!clean) return "Grup adı boş olamaz.";
        if (!groups.some((g) => g.name.toLowerCase() === clean.toLowerCase())) {
          const cr = await api.dom_group_create(clean);
          if (!cr.ok) return cr.mesaj;
        }
        const match = (getMonitor().groups || []).find((g) => g.name.toLowerCase() === clean.toLowerCase());
        const finalName = match ? match.name : clean;
        const res = await api.dom_group_add_domain(finalName, row.root);
        if (!res.ok) return res.mesaj;
        if (res.veri) applySnap(res.veri);
        showToast(res.mesaj, "success");
        return null;
      },
    });
  });

  // Engelli Alan Adları manuel ekleme formu
  const blkForm = document.getElementById("dom-block-form");
  const blkInp = document.getElementById("dom-block-input");
  const blkErr = document.getElementById("dom-block-error");
  blkInp?.addEventListener("input", () => { blkInp.classList.remove("is-error"); blkErr.textContent = ""; });
  blkForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const raw = blkInp.value.trim();
    const scope = document.getElementById("dom-block-scope")?.value || "all";
    if (!raw) {
      blkInp.classList.add("is-error");
      blkErr.textContent = "Alan adı veya IP boş olamaz.";
      return;
    }
    const res = await api.dom_block(raw, scope);
    if (!res.ok) {
      blkInp.classList.add("is-error");
      blkErr.textContent = res.mesaj;
      return;
    }
    blkInp.value = "";
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "warning");
  });

  // Engelli listesinden kaldırma delegasyonu
  document.getElementById("dom-blocked-list")?.addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-unblock-pat]");
    if (!btn) return;
    const res = await api.dom_unblock(btn.dataset.unblockPat, btn.dataset.unblockScope);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "success");
  });

  // Grup oluşturma formu
  const grpForm = document.getElementById("dom-group-form");
  const grpInp = document.getElementById("dom-group-input");
  const grpErr = document.getElementById("dom-group-error");
  grpInp?.addEventListener("input", () => { grpInp.classList.remove("is-error"); grpErr.textContent = ""; });
  grpForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = grpInp.value.trim();
    if (!name) {
      grpInp.classList.add("is-error");
      grpErr.textContent = "Grup adı boş olamaz.";
      return;
    }
    const res = await api.dom_group_create(name);
    if (!res.ok) {
      grpInp.classList.add("is-error");
      grpErr.textContent = res.mesaj;
      return;
    }
    grpInp.value = "";
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "success");
  });

  // Grup aç/kapa, sil, alan adı ekle/çıkar delegasyonu
  const grpList = document.getElementById("dom-groups-list");
  grpList?.addEventListener("change", async (e) => {
    const chk = e.target.closest("input[data-grp-toggle]");
    if (!chk) return;
    const res = await api.dom_group_toggle(chk.dataset.grpToggle, chk.checked);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, chk.checked ? "warning" : "info");
  });
  grpList?.addEventListener("click", async (e) => {
    const btnDel = e.target.closest("button[data-grp-del]");
    if (btnDel) {
      const res = await api.dom_group_delete(btnDel.dataset.grpDel);
      if (res.veri) applySnap(res.veri);
      showToast(res.mesaj, "info");
      return;
    }
    const btnRm = e.target.closest("button[data-grp-rm-dom]");
    if (btnRm) {
      const res = await api.dom_group_remove_domain(btnRm.dataset.grpName, btnRm.dataset.grpRmDom);
      if (res.veri) applySnap(res.veri);
      showToast(res.mesaj, "info");
      return;
    }
    const btnAdd = e.target.closest("button[data-grp-add-btn]");
    if (btnAdd) {
      const card = btnAdd.closest(".dom-group-card");
      const inp = card?.querySelector("input[data-grp-add-inp]");
      const val = (inp?.value || "").trim();
      if (!val) return;
      const res = await api.dom_group_add_domain(btnAdd.dataset.grpAddBtn, val);
      if (res.ok && inp) inp.value = "";
      if (res.veri) applySnap(res.veri);
      showToast(res.mesaj, res.ok ? "success" : "error");
    }
  });

  // İzin listesi (Beyaz liste)
  const wlForm = document.getElementById("whitelist-add-form");
  const wlInp = document.getElementById("whitelist-input");
  const wlErr = document.getElementById("whitelist-error");
  wlInp?.addEventListener("input", () => { wlInp.classList.remove("is-error"); wlErr.textContent = ""; });
  wlForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const raw = wlInp.value.trim();
    if (!raw) {
      wlInp.classList.add("is-error");
      wlErr.textContent = "Alan adı boş bırakılamaz.";
      return;
    }
    const res = await api.add_whitelist_domain(raw);
    if (!res.ok) {
      wlInp.classList.add("is-error");
      wlErr.textContent = res.mesaj;
      return;
    }
    wlInp.value = "";
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "success");
  });
  document.getElementById("whitelist-list")?.addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-del-wl]");
    if (!btn) return;
    const res = await api.remove_whitelist_domain(btn.dataset.delWl);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "info");
  });
}

function syncDeviceSelects(mon) {
  const devs = mon.devices || [];
  const sig = JSON.stringify(devs);

  const fSel = document.getElementById("dom-device-filter");
  if (fSel && fSel.dataset.sig !== sig) {
    fSel.dataset.sig = sig;
    const cur = fSel.value;
    fSel.innerHTML = `<option value="">Tüm cihazlar</option>`;
    for (const d of devs) {
      const opt = document.createElement("option");
      opt.value = d.ip;
      opt.textContent = d.name && d.name !== d.ip ? `${d.name} (${d.ip})` : d.ip;
      fSel.appendChild(opt);
    }
    fSel.value = devs.some((d) => d.ip === cur) ? cur : "";
  }

  const sSel = document.getElementById("dom-block-scope");
  if (sSel && sSel.dataset.sig !== sig) {
    sSel.dataset.sig = sig;
    const cur = sSel.value;
    sSel.innerHTML = `<option value="all">Tüm cihazlar</option>`;
    for (const d of devs) {
      const opt = document.createElement("option");
      opt.value = d.ip;
      opt.textContent = d.name && d.name !== d.ip ? `${d.name} (${d.ip})` : d.ip;
      sSel.appendChild(opt);
    }
    sSel.value = cur === "all" || devs.some((d) => d.ip === cur) ? cur : "all";
  }
}

function renderLiveTab(mon) {
  const devFilter = document.getElementById("dom-device-filter")?.value || "";
  const q = (document.getElementById("domains-search")?.value || "").trim().toLowerCase();

  const rows = [];
  for (const r of mon.live || []) {
    if (devFilter && !r.device_ips.includes(devFilter)) continue;
    if (q) {
      const subHit = r.subdomains.some((s) => s.host.includes(q));
      const hit = r.root.includes(q) || r.display.toLowerCase().includes(q) || (r.reverse_dns || "").toLowerCase().includes(q) || subHit;
      if (!hit) continue;
    }
    // Cihaz filtresi varsa metrikleri o cihaza göre topla
    if (devFilter) {
      const subs = r.subdomains.filter((s) => s.client_ip === devFilter);
      const totB = subs.reduce((a, s) => a + s.total_bytes, 0);
      const conns = subs.reduce((a, s) => a + s.conns, 0);
      const blk = subs.reduce((a, s) => a + s.blocked_attempts, 0);
      rows.push({ ...r, device_count: 1, conns, total_mb: Number((totB / 1_048_576).toFixed(2)), blocked_attempts: blk, subdomains: subs });
    } else {
      rows.push(r);
    }
  }

  if (selectedRoot && !rows.some((r) => r.root === selectedRoot)) selectedRoot = null;
  syncToolbarButtons();

  const wlSet = getWhitelistSet();
  const sig = JSON.stringify([devFilter, q, selectedRoot, [...expandedRoots], [...wlSet], rows.map((r) => [r.root, r.device_count, r.conns, r.total_mb, r.blocked_attempts, r.last_seen, r.reverse_dns])]);
  if (sig === lastLiveSig) return;
  lastLiveSig = sig;

  const list = document.getElementById("dom-live-list");
  list.innerHTML = "";

  if (rows.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.innerHTML = `
      <div class="empty-icon"></div>
      <h4>${q || devFilter ? "Eşleşen alan adı bulunamadı" : "Henüz alan adı kaydı yok"}</h4>
      <p>Cihazlar proxy üzerinden bağlandıkça hedef alan adları ve çıplak IP bağlantıları burada canlı olarak gruplanır.</p>
    `;
    empty.querySelector(".empty-icon").appendChild(makeIcon("i-domains"));
    list.appendChild(empty);
    return;
  }

  for (const r of rows) {
    const wrap = document.createElement("div");
    wrap.className = r.root === selectedRoot ? "dom-row-wrap selected" : "dom-row-wrap";

    const mainRow = document.createElement("div");
    mainRow.className = "dom-live-row dom-live-grid";

    const uniqueSubs = new Set(r.subdomains.map((s) => s.host)).size;
    const subHint = r.is_ip
      ? (r.reverse_dns ? `Ters DNS: ${r.reverse_dns}` : "Alan adı olmadan doğrudan IP bağlantısı")
      : `${uniqueSubs} alt alan adı • İlk: ${r.first_seen}`;

    const isWl = !r.is_ip && wlSet.has(r.root.toLowerCase());
    mainRow.innerHTML = `
      <div class="dom-name-col">
        <div class="dom-name-line">
          <span class="dom-root-txt ${r.is_ip ? "mono" : ""}"></span>
          ${r.is_ip ? '<span class="badge badge-warn">IP</span>' : ""}
          ${isWl ? '<span class="badge badge-cyan">İzinli</span>' : ""}
          ${r.blocked_attempts > 0 ? `<span class="badge badge-danger">${r.blocked_attempts} engel</span>` : ""}
        </div>
        <span class="dom-sub-meta"></span>
      </div>
      <span class="align-r mono-sm">${r.device_count}</span>
      <span class="align-r mono-sm">${r.conns}</span>
      <span class="align-r mono-sm">${r.total_mb.toFixed(2)}</span>
      <span class="align-r mono-sm muted">${r.last_seen}</span>
      <div class="dom-row-acts">
        ${r.is_ip ? "" : `<button class="btn-wl-quick ${isWl ? "is-whitelisted" : ""}" type="button" data-quick-wl="" title="${isWl ? "İzin listesinden çıkar" : "Tek tıkla izin listesine ekle (reklam engelleyiciden muaf)"}"></button>`}
        <button class="btn btn-glass btn-sm" type="button" data-detay="1">${expandedRoots.has(r.root) ? "Gizle" : "Detay"}</button>
      </div>
    `;
    mainRow.querySelector(".dom-root-txt").textContent = r.display;
    mainRow.querySelector(".dom-root-txt").title = r.display;
    mainRow.querySelector(".dom-sub-meta").textContent = subHint;
    const wlQuick = mainRow.querySelector(".btn-wl-quick");
    if (wlQuick) {
      wlQuick.appendChild(makeIcon("i-adblock"));
      wlQuick.addEventListener("click", (e) => {
        e.stopPropagation();
        toggleQuickWhitelist(r.root);
      });
    }

    mainRow.addEventListener("click", (e) => {
      if (e.target.closest("button")) return;
      selectedRoot = r.root;
      lastLiveSig = "";
      renderLiveTab(mon);
    });
    mainRow.querySelector('button[data-detay="1"]').addEventListener("click", (e) => {
      e.stopPropagation();
      if (expandedRoots.has(r.root)) expandedRoots.delete(r.root);
      else expandedRoots.add(r.root);
      lastLiveSig = "";
      renderLiveTab(mon);
    });
    wrap.appendChild(mainRow);

    if (expandedRoots.has(r.root)) {
      const box = document.createElement("div");
      box.className = "dom-detay-box";
      for (const s of r.subdomains) {
        const subWl = !r.is_ip && wlSet.has(s.host.toLowerCase());
        const sr = document.createElement("div");
        sr.className = "dom-sub-row";
        sr.innerHTML = `
          <span class="mono-sm" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap"></span>
          <span class="muted"></span>
          <span class="align-r mono-sm">${s.conns} bağ.</span>
          <span class="align-r mono-sm">↓${s.rx_mb.toFixed(2)} / ↑${s.tx_mb.toFixed(2)} MB</span>
          <span class="dom-sub-time mono-sm muted">
            <span>${s.last_seen}</span>
            ${r.is_ip ? "" : `<button type="button" class="btn btn-glass dom-sub-wl-btn">${subWl ? "İzinli ✓" : "İzin Ver"}</button>`}
          </span>
        `;
        sr.children[0].textContent = s.host;
        sr.children[0].title = `${s.host} • İlk: ${s.first_seen} • Son: ${s.last_seen}`;
        sr.children[1].textContent = `${s.device_name} (${s.client_ip})`;
        const subBtn = sr.querySelector(".dom-sub-wl-btn");
        if (subBtn) {
          subBtn.addEventListener("click", (e) => {
            e.stopPropagation();
            toggleQuickWhitelist(s.host);
          });
        }
        box.appendChild(sr);
      }
      wrap.appendChild(box);
    }
    list.appendChild(wrap);
  }
}

function renderBlockedTab(mon) {
  const rules = mon.blocked_rules || [];
  const sig = JSON.stringify(rules);
  if (sig === lastBlockedSig) return;
  lastBlockedSig = sig;

  const list = document.getElementById("dom-blocked-list");
  list.innerHTML = "";
  if (rules.length === 0) {
    list.innerHTML = `<div class="empty-state"><h4>Engelli alan adı yok</h4><p>Canlı listeden seçip engellediğiniz alan adları ve IP'ler blocked_domains.json içinde burada görünür.</p></div>`;
    return;
  }
  for (const r of rules) {
    const row = document.createElement("div");
    row.className = "list-card-row";
    const left = document.createElement("div");
    left.className = "list-card-left";
    left.appendChild(makeIcon("i-blocked", "ico-danger"));

    const title = document.createElement("span");
    title.className = r.is_ip ? "list-card-title mono" : "list-card-title";
    title.textContent = r.is_ip ? `${r.pattern} (IP)` : `*.${r.pattern}`;

    const scopeBadge = document.createElement("span");
    scopeBadge.className = r.scope === "all" ? "badge badge-danger" : "badge badge-warn";
    scopeBadge.textContent = r.scope === "all" ? "Tüm cihazlar" : `Cihaz: ${r.scope}`;

    left.append(title, scopeBadge);

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn-glass btn-sm";
    btn.dataset.unblockPat = r.pattern;
    btn.dataset.unblockScope = r.scope;
    btn.append(makeIcon("i-check", "ico-cyan"), Object.assign(document.createElement("span"), { textContent: "Engeli Kaldır" }));

    row.append(left, btn);
    list.appendChild(row);
  }
}

function renderGroupsTab(mon) {
  const groups = mon.groups || [];
  const sig = JSON.stringify(groups);
  if (sig === lastGroupsSig) return;
  lastGroupsSig = sig;

  const list = document.getElementById("dom-groups-list");
  list.innerHTML = "";
  if (groups.length === 0) {
    list.innerHTML = `<div class="empty-state"><h4>Henüz grup oluşturulmadı</h4><p>Yukarıdan örneğin "TikTok" veya "Oyunlar" grubu oluşturup Canlı listeden alan adları ekleyerek tek tıkla açıp kapatabilirsiniz.</p></div>`;
    return;
  }
  for (const g of groups) {
    const card = document.createElement("div");
    card.className = "dom-group-card";

    const head = document.createElement("div");
    head.className = "dom-group-head";
    const left = document.createElement("div");
    left.style.display = "flex";
    left.style.alignItems = "center";
    left.style.gap = "10px";
    const nameEl = document.createElement("strong");
    nameEl.textContent = g.name;
    const cnt = document.createElement("span");
    cnt.className = g.enabled ? "badge badge-danger" : "badge badge-muted";
    cnt.textContent = `${g.domains.length} adres • ${g.enabled ? "Engelli" : "Kapalı"}`;
    left.append(nameEl, cnt);

    const right = document.createElement("div");
    right.style.display = "flex";
    right.style.alignItems = "center";
    right.style.gap = "10px";
    right.innerHTML = `
      <label class="toggle-md" aria-label="${g.name} grubunu aç veya kapat">
        <input type="checkbox" class="toggle-input" data-grp-toggle="${g.name}" ${g.enabled ? "checked" : ""}>
        <span class="toggle-track"><span class="toggle-thumb"></span></span>
      </label>
      <button class="btn btn-danger btn-sm" type="button" data-grp-del="${g.name}">Sil</button>
    `;
    head.append(left, right);
    card.appendChild(head);

    const chips = document.createElement("div");
    chips.className = "dom-chips";
    if (g.domains.length === 0) {
      const m = document.createElement("span");
      m.className = "muted";
      m.textContent = "Bu grupta henüz alan adı yok. Canlı tablodan 'Gruba Ekle' ile ekleyebilirsiniz.";
      chips.appendChild(m);
    } else {
      for (const d of g.domains) {
        const chip = document.createElement("span");
        chip.className = "dom-chip mono-sm";
        chip.append(document.createTextNode(d));
        const x = document.createElement("button");
        x.type = "button";
        x.textContent = "×";
        x.title = "Gruptan çıkar";
        x.dataset.grpName = g.name;
        x.dataset.grpRmDom = d;
        chip.appendChild(x);
        chips.appendChild(chip);
      }
    }
    card.appendChild(chips);

    const addRow = document.createElement("div");
    addRow.className = "add-form";
    addRow.innerHTML = `
      <input class="input grow" type="text" placeholder="Bu gruba alan adı ekle (ör. tiktokv.com)" data-grp-add-inp="1">
      <button class="btn btn-glass btn-sm" type="button" data-grp-add-btn="${g.name}">Ekle</button>
    `;
    card.appendChild(addRow);
    list.appendChild(card);
  }
}

function renderWhitelistTab(snap) {
  const items = snap.whitelist || [];
  const sig = JSON.stringify(items);
  if (sig === lastWhiteSig) return;
  lastWhiteSig = sig;

  const list = document.getElementById("whitelist-list");
  list.innerHTML = "";
  if (items.length === 0) {
    list.innerHTML = `<div class="empty-state"><h4>İzin listesi boş</h4><p>Yanlışlıkla engellenen bir site olursa buraya ekleyerek muaf tutabilirsiniz.</p></div>`;
    return;
  }
  for (const dom of items) {
    const row = document.createElement("div");
    row.className = "list-card-row";
    const left = document.createElement("div");
    left.className = "list-card-left";
    left.append(makeIcon("i-check", "ico-cyan"), Object.assign(document.createElement("span"), { className: "list-card-title", textContent: dom }));
    const del = document.createElement("button");
    del.type = "button";
    del.className = "btn btn-danger btn-sm";
    del.dataset.delWl = dom;
    del.append(makeIcon("i-trash"), Object.assign(document.createElement("span"), { textContent: "Sil" }));
    row.append(left, del);
    list.appendChild(row);
  }
}

export function renderDomains(snap) {
  lastSnap = snap;
  const mon = getMonitor();
  document.getElementById("dom-blocked-attempts-pill").textContent = `${mon.total_blocked_attempts || 0} engellenen`;
  syncDeviceSelects(mon);

  if (activeTab === "live") renderLiveTab(mon);
  else if (activeTab === "blocked") renderBlockedTab(mon);
  else if (activeTab === "groups") renderGroupsTab(mon);
  else renderWhitelistTab(snap);
}
