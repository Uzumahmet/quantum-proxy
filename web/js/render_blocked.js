// Engelli IP'ler sayfası: kart satırları, arama, doğrulamalı IP Engelle formu ve Geri al toast'ı

import { makeIcon, showToast } from "./toast.js";

let lastSnap = null;
let lastSig = "";

export function initBlocked({ api, applySnap }) {
  const btnShow = document.getElementById("btn-show-block-ip");
  const form = document.getElementById("block-ip-form");
  const inp = document.getElementById("block-ip-input");
  const err = document.getElementById("block-ip-error");
  const btnCancel = document.getElementById("btn-cancel-block-ip");
  const search = document.getElementById("blocked-search");

  const closeForm = () => {
    form.classList.add("hidden");
    inp.value = "";
    inp.classList.remove("is-error");
    err.textContent = "";
  };

  btnShow?.addEventListener("click", () => {
    form.classList.toggle("hidden");
    if (!form.classList.contains("hidden")) inp.focus();
  });
  btnCancel?.addEventListener("click", closeForm);
  inp?.addEventListener("input", () => { inp.classList.remove("is-error"); err.textContent = ""; });
  search?.addEventListener("input", () => { lastSig = ""; if (lastSnap) renderBlocked(lastSnap); });

  form?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const ip = inp.value.trim();
    if (!ip) {
      inp.classList.add("is-error");
      err.textContent = "IPv4 adresi boş bırakılamaz.";
      inp.focus();
      return;
    }
    const res = await api.block_device(ip);
    if (!res.ok) {
      inp.classList.add("is-error");
      err.textContent = res.mesaj;
      inp.focus();
      return;
    }
    closeForm();
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "warning", async () => {
      const u = await api.unblock_device(ip);
      if (u.veri) applySnap(u.veri);
      showToast(`${ip} engeli geri alındı.`, "info");
    });
  });

  document.getElementById("blocked-list")?.addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-unblock-ip]");
    if (!btn) return;
    const ip = btn.dataset.unblockIp;
    const res = await api.unblock_device(ip);
    if (res.veri) applySnap(res.veri);
    showToast(res.mesaj, "success", async () => {
      const b = await api.block_device(ip);
      if (b.veri) applySnap(b.veri);
      showToast(`${ip} tekrar engellendi.`, "warning");
    });
  });
}

export function renderBlocked(snap) {
  lastSnap = snap;
  const all = snap.blocked || [];
  document.getElementById("blocked-count-pill").textContent = `${all.length} kayıt`;

  const q = (document.getElementById("blocked-search")?.value || "").trim().toLowerCase();
  const rows = all.filter((e) => !q || e.ip.toLowerCase().includes(q) || (e.name || "").toLowerCase().includes(q));
  const sig = `${q}|${JSON.stringify(rows)}`;
  if (sig === lastSig) return;
  lastSig = sig;

  const list = document.getElementById("blocked-list");
  list.innerHTML = "";

  if (all.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.innerHTML = `
      <div class="empty-icon"></div>
      <h4>Henüz engellenmiş cihaz yok</h4>
      <p>Cihazlar ekranından bir cihazı engelleyebilir veya yukarıdaki "IP Engelle" düğmesiyle doğrudan IPv4 adresi ekleyebilirsiniz.</p>
    `;
    empty.querySelector(".empty-icon").appendChild(makeIcon("i-blocked"));
    list.appendChild(empty);
    return;
  }

  if (rows.length === 0) {
    const p = document.createElement("p");
    p.className = "muted";
    p.style.padding = "20px";
    p.style.textAlign = "center";
    p.textContent = "Aramanızla eşleşen engelli kayıt bulunamadı.";
    list.appendChild(p);
    return;
  }

  for (const entry of rows) {
    const row = document.createElement("div");
    row.className = "list-card-row";
    const left = document.createElement("div");
    left.className = "list-card-left";
    left.appendChild(makeIcon("i-blocked", "ico-danger ico-lg"));

    const info = document.createElement("div");
    info.innerHTML = `
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
        <span class="list-card-title"></span>
        <span class="mono-sm" style="color:#A9B7F2"></span>
      </div>
      <div class="list-card-sub"></div>
    `;
    info.querySelector(".list-card-title").textContent = entry.name || "Bilinmeyen cihaz";
    info.querySelector(".mono-sm").textContent = entry.ip;
    info.querySelector(".list-card-sub").textContent = `Engel tarihi: ${entry.date || "-"}`;
    left.appendChild(info);

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn-glass btn-sm";
    btn.dataset.unblockIp = entry.ip;
    btn.append(makeIcon("i-check", "ico-cyan"), Object.assign(document.createElement("span"), { textContent: "Engeli Kaldır" }));

    row.append(left, btn);
    list.appendChild(row);
  }
}
