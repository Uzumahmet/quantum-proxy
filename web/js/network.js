import { showToast } from "./toast.js";
const el = id => document.getElementById("net-"+id);
const labels = {off:"Windows", wifi:"Wi-Fi", ethernet:"Ethernet", auto:"Otomatik"};
const types = {apps:"Uygulama", domains:"Alan adı", devices:"Cihaz"};
let draft;
let programs, pending = false, locked, scanned = false;
function drawPrograms() {
  const root = document.getElementById("app-lines");
  root.replaceChildren();
  if (!Object.keys(programs).length) root.textContent = "Seçilmeyen uygulamalar Windows bağlantısını kullanır.";
  for (const [exe,mode] of Object.entries(programs)) {
    const row = document.createElement("div");
    row.className = "filter-line";
    const name = document.createElement("span");
    name.textContent = exe;
    const select = document.createElement("select");
    select.className = "input";
    select.setAttribute("aria-label",exe);
    for (const key of ["wifi","ethernet"]) select.add(new Option(labels[key],key));
    select.value = mode;
    select.onchange = () => { programs[exe] = select.value; };
    const remove = document.createElement("button");
    remove.textContent = "Kaldır";
    remove.className = "btn btn-glass";
    remove.onclick = () => { delete programs[exe]; drawPrograms(); };
    row.append(name,select,remove);
    root.append(row);
  }
  updateControls();
}
function updateControls() {
  document.querySelectorAll("#app-routing select,#app-routing button").forEach(b => {
    b.disabled = pending || (b.id === "apps-toggle" ? !locked && !Object.keys(programs).length : locked);
  });
}
function renderApps(state) {
  if (!state) return;
  if (!programs || locked !== state.active) {
    programs = {...state.profiles};
    locked = state.active;
    drawPrograms();
  }
  if (!pending) {
    document.getElementById("apps-state").textContent = state.status;
    document.getElementById("apps-toggle").textContent = state.active ? "Durdur" : "Yönlendirmeyi başlat";
  }
}

function entries() {
  const list = el("entries");
  list.replaceChildren();
  for (const kind of Object.keys(types)) {
    for (const [target,line] of Object.entries(draft[kind])) {
      const row = document.createElement("div");
      row.className = "dash-head";
      row.textContent = types[kind]+" · "+target+" → "+labels[line];
      const remove = document.createElement("button");
      remove.className = "btn btn-glass btn-sm";
      remove.textContent = "Kaldır";
      remove.onclick = () => { delete draft[kind][target]; entries(); };
      row.append(remove);
      list.append(row);
    }
  }
}

export function renderNetwork(n,proxyRunning) {
  if (!n) return;
  renderApps(n.native);
  const mode = n.config.mode;
  const hint = n.native?.active && Object.values(n.native.profiles).some(x => x !== "default" && !n.lines[x]);
  if (hint) document.getElementById("apps-state").textContent = "Seçilen bağlantı kullanılamıyor";
  document.getElementById("dash-route").textContent = n.native?.active ? "Uygulamalar" : !proxyRunning ? "Windows" : mode !== "off" && n.vpn ? "Askıda" : labels[mode];
  if (!draft) {
    draft = structuredClone(n.config);
    el("mode").value = mode;
    entries();
  }
  for (const key of ["wifi","ethernet"]) {
    el(key+"-name").textContent = n.names?.[key] || labels[key];
    el(key).textContent = n.lines[key] || "—";
    el(key+"-count").textContent = n.native?.active ? (n.native.counts[key] || 0)+" uygulama akışı" : (n.counts[key] || 0)+" proxy bağlantısı" + (n.latency?.[key] != null ? " · "+n.latency[key]+" ms TCP" : "");
  }
  el("status").textContent = n.status+" · "+(mode === "off" ? "Yönlendirme kapalı" :
    n.vpn ? "VPN koruması nedeniyle askıda" : n.last ? "Son seçim · "+n.last : "Yeni bağlantı bekleniyor");
}

export function initNetwork({api,applySnap,getSnap}) {
  const picker = el("program");
  function add(exe) {
    if (!exe || locked || pending || !programs) return;
    if (!programs[exe] && Object.keys(programs).length >= 64) return showToast("En fazla 64 uygulama seçilebilir.","error");
    programs[exe] ??= getSnap()?.network?.lines?.wifi ? "wifi" : "ethernet";
    drawPrograms();
  }
  picker.onchange = () => { add(picker.value); picker.value = ""; };
  el("browse").onclick = async () => {
    const r = await api.pick_application();
    if (!r.ok) showToast(r.mesaj,"error"); else add(r.veri);
  };
  el("refresh").onclick = async () => {
    scanned = true;
    el("refresh").disabled = true;
    try {
      const list = await api.running_apps();
      picker.replaceChildren(new Option("Çalışan uygulama seç…",""),...list.map(name=>new Option(name,name)));
    } catch { scanned = false; showToast("Uygulama listesi alınamadı.","error"); }
    finally { updateControls(); }
  };
  document.querySelector('[data-page="network"]').addEventListener("click", () => {
    if (!scanned && programs && !locked) el("refresh").click();
  });
  async function run(save) {
    const current = getSnap()?.network?.native;
    if (!current || pending) return;
    pending = true;
    updateControls();
    document.getElementById("apps-state").textContent = save ? "Kaydediliyor…" : current.active ? "Durduruluyor…" : "Windows izni bekleniyor…";
    try {
      const res = save ? await api.save_app_profiles(programs) : current.active ? await api.stop_app_routes() : await api.start_app_routes(programs);
      if (res.veri) applySnap(res.veri);
      showToast(res.mesaj,res.ok ? "success" : "error");
    } catch { showToast("İşlem tamamlanamadı.","error"); }
    finally {
      pending = false;
      renderApps(getSnap().network.native);
      updateControls();
    }
  }
  document.getElementById("apps-toggle").onclick = () => run(false);
  el("store").onclick = () => run(true);
  el("kind").onchange = () => {
    const kind = el("kind").value;
    el("target").value = "";
    el("target").placeholder = {devices:"192.168.137.50",domains:"example.org"}[kind];
  };
  el("target").onfocus = () => {
    const values = {devices:getSnap().devices.map(d=>d.ip), domains:[]};
    el("hints").replaceChildren(...values[el("kind").value].map(v=>new Option(v,v)));
  };
  el("add").onclick = () => {
    const target = el("target").value.trim().toLowerCase();
    if (!draft || !target || target === "__proto__") return;
    draft[el("kind").value][target] = el("line").value;
    el("target").value = "";
    entries();
  };
  el("scan").onclick = async () => {
    el("scan").disabled = true;
    try { const result = await api.network_scan(); if (result?.config) renderNetwork(result,getSnap()?.running); }
    finally { el("scan").disabled = false; }
  };
  el("save").onclick = async () => {
    if (!draft) return;
    el("save").disabled = true;
    try {
      draft.mode = el("mode").value;
      const res = await api.network_save(draft);
      if (res.ok) { draft = null; applySnap(res.veri); }
      showToast(res.mesaj,res.ok ? "success" : "error");
    } finally { el("save").disabled = false; }
  };
}
