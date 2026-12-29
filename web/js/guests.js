import { showToast } from "./toast.js";
const el = id => document.getElementById("guest-"+id);
let busy = false, invite = "", lastRows, state, act;
const label = (tr,en) => document.documentElement.lang === "en" ? en : tr;

let qrUrl = "", bridge;
function updateQr(url) {
  if (!bridge || qrUrl === url) return;
  qrUrl = url;
  const image = el("qr");
  image.hidden = true;
  image.removeAttribute("src");
  if (url) bridge.portal_qr().then(src => {
    if (url === qrUrl && src) { image.src = src; image.hidden = false; }
  }).catch(() => { if (url === qrUrl) qrUrl = ""; });
}

let waitingUntil=0;
export function renderQuick(g,hotspot) {
  const quick = document.getElementById("quick-proxy");
  if (g.active || Date.now() >= waitingUntil) waitingUntil=0;
  if (waitingUntil && hotspot?.status==="açık" && hotspot.ip && !busy) {
    waitingUntil=0;
    queueMicrotask(()=>quick.click());
  }
  quick.disabled=busy || g.active;
  quick.textContent=busy ? label("İşleniyor…","Working…") : g.active ? label("Proxy açık","Proxy active") : waitingUntil ? label("Etkin nokta bekleniyor · İptal","Waiting for hotspot · Cancel") : label("Proxy başlat","Start proxy");
}
export function renderGuests(g) {
  if (!g) return;
  state = g;
  renderAccounts(g);
  el("rows").closest("article").hidden = !!g.config?.host;
  el("badge").textContent = g.waiting;
  el("badge").classList.toggle("hidden", !g.waiting);
  el("state").textContent = busy ? label("İşleniyor…","Working…") : g.active ? label("Açık","Active") : label("Kapalı","Off");
  el("state").classList.toggle("on",g.active);
  el("toggle").textContent = g.active ? label("Durdur","Stop") : label("Başlat","Start");
  el("toggle").disabled = busy;
  el("name").placeholder = label("Davet adı","Invitation name");
  el("create").textContent = g.seconds ? label("Şifreyi yenile","Replace code") : label("Şifre oluştur","Generate code");
  el("create").disabled = busy || !g.active;
  const p=g.progress||{};
  el("guide").hidden=g.active;
  el("gateway").textContent=g.url||"yerel ağ geçidi";
  el("detection").hidden=!g.active;
  el("detection").textContent=g.active ?
    "Tanımlanan cihaz · "+(g.detected||0)+"   /   DNS kontrolü · "+(p.dns||0)+"   /   Oturum yönlendirmesi · "+(p.redirect||0)+"   /   Portal isteği · "+(p.page||0) : "";
  updateQr(g.active && g.entry || "");
  el("url").textContent = g.entry || g.url || label("Başlatıldığında adres burada görünür.","Start to see the address.");
  el("error").textContent = g.error;
  if (!g.seconds && !busy) invite = "";
  el("code").textContent = invite && g.seconds ? invite+" · "+Math.ceil(g.seconds/60)+label(" dk"," min") : "";
  const key = JSON.stringify([g.rows,document.documentElement.lang]);
  if (lastRows === key) return;
  lastRows = key;
  const list = el("rows");
  list.replaceChildren();
  if (!g.rows.length) list.textContent = label("Henüz istek yok.","No requests yet.");
  for (const row of g.rows) {
    const line = document.createElement("div");
    line.className = "guest-line";
    const name = document.createElement("span");
    const kind = row.kind==="pending" ? label("Onay bekliyor","Pending") :
      row.kind==="saved" ? label("Hatırlanıyor","Remembered") : label("Bu oturum","This session");
    name.textContent = [row.name,kind,row.ip,row.active ? label("İzinli","Allowed") : ""].filter(Boolean).join(" · ");
    line.append(name);
    function button(title, action, primary=false) {
      const b = document.createElement("button");
      b.textContent = title;
      b.className = primary ? "btn btn-primary" : "btn";
      b.onclick = () => act(action==="approve" ? (el("remember").checked ? "save":"once") : action,row.id);
      line.append(b);
    }
    if (row.kind==="pending") {
      button(label("Onayla","Approve"),"approve",true);
      button(label("Reddet","Reject"),"reject");
    } else button(label("İzni kaldır","Revoke"),"forget");
    list.append(line);
  }
}

export function initGuests({api,onOpenInfo,getSnap,applySnap}) {
  const quick = document.getElementById("quick-proxy");
  quick.onclick = async () => {
    const snap = getSnap();
    if (!snap || snap.guest.active || busy) return;
    if (waitingUntil) {
      waitingUntil=0;
      renderQuick(snap.guest);
      return;
    }
    state=snap.guest;
    quick.disabled=true;
    quick.textContent="Başlatılıyor…";
    try {
      if (!snap.hotspot.ip || snap.hotspot.status !== "açık") {
        waitingUntil=Date.now()+90000;
        const result = await api.open_hotspot_settings();
        if (!result?.ok) waitingUntil=0;
        showToast(result?.ok ? "90 saniye içinde etkin noktayı açınca Proxy başlayacak." : "Windows etkin nokta ayarları açılamadı.", "info");
        return;
      }
      await act("start");
      if (state.active) showToast("Proxy açıldı. Telefonunuzdan Wi-Fi ağına katılabilirsiniz.","success");
      applySnap(await api.snapshot());
    } catch { showToast("Proxy başlatılamadı.","error"); }
    finally { quick.disabled=false;renderQuick(getSnap().guest); }
  };
  bridge = api;
  act = async (action,value="") => {
    if (busy) return;
    busy = true;
    renderGuests(state);
    try {
      const r = await api.guest_action(action,value);
      if (!r.ok) return showToast(r.mesaj,"error");
      if (action==="invite") invite = value+" · "+r.veri.code;
      state = r.veri.state;
      if(action==="user-reset") {
        const out=document.getElementById("new-password");
        out.textContent="Yeni şifre · "+r.veri.code;
        setTimeout(()=>out.textContent="",30000);
      }
      if(action==="setup") showToast("Üyelik ayarları kaydedildi.");
    } catch (e) { showToast(String(e),"error"); }
    finally { busy=false; renderGuests(state); }
  };
  document.getElementById("account-form").onsubmit=e=>{
    e.preventDefault();
    act("setup",Object.fromEntries(new FormData(e.target)));
  };
  el("toggle").onclick = () => act(state.active ? "stop":"start");
  el("form").onsubmit = e => { e.preventDefault(); act("invite",el("name").value.trim()); };
  el("settings").onclick = () => api.open_hotspot_settings();
  el("help").onclick = () => onOpenInfo(false);
}

let accountKey,configured;
function renderAccounts(g) {
  const id = key => document.getElementById(key);
  const config=g.config||{};
  const users=[...(g.accounts||[])].sort((a,b)=>Number(b.status==="pending")-Number(a.status==="pending"));
  const events=id("account-events");
  const history=(g.events||[]).join("\n");
  events.hidden=!history;
  const messages=events.querySelector("div");
  if(messages.textContent!==history){
    messages.style.whiteSpace="pre-line";
    messages.textContent=history;
  }
  const meterText=u=>"Manuel proxy · Bugün "+((u.daily||0)/1048576).toFixed(1)+" MB · Ay "+((u.monthly||0)/1048576).toFixed(1)+" MB";
  for(const user of users){
    const meter=document.getElementById("usage-account-"+user.id);
    if(meter)meter.textContent=meterText(user);
    for(const device of user.devices){
      const status=id("device-access-"+device.id);
      if(status)status.textContent=device.access||"";
    }
  }
  const key=JSON.stringify([users.map(({daily,monthly,...rest})=>rest),config],(k,v)=>k==="access"?undefined:v);
  if(key===accountKey)return;
  accountKey=key;
  if(configured!==JSON.stringify(config)) {
    configured=JSON.stringify(config);
    id("account-settings").open=false;
    for (const [k,v] of Object.entries(config)) id("account-form").elements.namedItem(k).value=v;
  }
  id("quick-access").hidden=!!config.host;
  id("account-mode").textContent=config.host?"Üyelik · "+config.host:"Üyelik için HTTPS ayarlarını tamamlayın";
  const root=id("accounts-body");
  root.replaceChildren();
  if(!users.length)root.textContent="Kayıtlı hesap yok.";
  for(const u of users){
    const card=document.createElement("section");
    root.append(card);
    const title=document.createElement("strong");
    title.textContent=u.name+" · "+u.email+" · "+({pending:"Onay bekliyor",active:"Aktif",suspended:"Askıda"})[u.status];
    card.append(title);
    const info=document.createElement("p");
    info.textContent="Sözleşme "+u.terms+" · "+new Date(u.accepted*1000).toLocaleString("tr-TR");
    card.append(info);
    const usage=document.createElement("p");
    usage.id="usage-account-"+u.id;
    usage.textContent=meterText(u);
    card.append(usage);
    const line=document.createElement("div"); line.className="guest-line";card.append(line);
    const limit=document.createElement("input");
    limit.className="input";limit.type="number";limit.min=1;limit.max=32;limit.value=u.limit;
    limit.setAttribute("aria-label","En fazla cihaz sayısı");
    line.append("Cihaz "+u.devices.length+" / ",limit);
    function button(text,action,value,confirm=false,parent=line){
      const b=document.createElement("button");b.textContent=text;
      b.className="btn "+(action==="active"?"btn-primary":"btn-glass");
      b.onclick=()=>{
        if(confirm && b.textContent===text){
          b.textContent="Onayla · "+text;
          setTimeout(()=>b.textContent=text,4000);return;
        }
        act("user-"+action,{id:u.id,value:action==="limit"?limit.value:value});
      };
      parent.append(b);
    }
    button("Sınırı kaydet","limit");
    if(u.status!=="active")button("Onayla","active");
    else button("Askıya al","suspended");
    button("Oturumları kapat","logout",null,true);
    button("Şifreyi sıfırla","reset",null,true);
    button(u.status==="pending"?"Reddet":"Hesabı sil","delete",null,true);
    const details=document.createElement("details");
    const summary=document.createElement("summary");
    summary.textContent="Erişim saatleri ve proxy sınırları";
    details.append(summary);
    const form=document.createElement("form");
    form.className="guest-line";
    for(const [k,text] of Object.entries({start:"Başlangıç",end:"Bitiş",speed:"Mbps",daily:"Günlük MB",monthly:"Aylık MB",route:"Proxy çıkışı"})){
      const label=document.createElement("label");
      const field=document.createElement(k==="route"?"select":"input");
      field.className="input";field.name=k;
      if(k==="route"){
        for(const [v,t] of Object.entries({default:"Varsayılan",wifi:"Wi-Fi",ethernet:"Ethernet",auto:"Otomatik"}))
          field.add(new Option(t,v));
        field.value=u.policy?.route||"default";
      } else {
        field.type=["start","end"].includes(k)?"time":"number";
        if(field.type==="number") field.min="0";
        field.value=u.policy?.[k]??(field.type==="time"?"00:00":0);
      }
      field.required=true;
      label.append(text,field);form.append(label);
    }
    const btn=document.createElement("button");
    btn.className="btn btn-primary";btn.textContent="Kaydet";form.append(btn);
    form.onsubmit=e=>{e.preventDefault();act("user-policy",{id:u.id,value:Object.fromEntries(new FormData(form))});};
    const note=document.createElement("p");
    note.textContent="Eşit saatler tüm gün erişim sağlar. Hız ve kota için 0 sınırsızdır. Hat seçimi proxy yönlendirmesi açıkken çalışır. Saatler dışında bu sınırlar yalnızca manuel proxy trafiğine uygulanır.";
    details.append(note,form);card.append(details);
    for(const d of u.devices){
      const device=document.createElement("div");device.className="filter-line";
      const detail=document.createElement("span");
      detail.textContent="Cihaz "+d.id.slice(0,6)+" · "+(d.ip||"Çevrimdışı")+" · Son giriş "+new Date(d.since*1000).toLocaleString("tr-TR");
      const status=document.createElement("span");
      status.id="device-access-"+d.id;
      status.textContent=d.access||"";
      device.append(detail,status);card.append(device);
      button("Cihazı kaldır","revoke",d.id,true,device);
    }
  }
}
