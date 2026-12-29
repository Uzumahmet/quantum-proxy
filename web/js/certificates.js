import {showToast} from "./toast.js";
const el = key => document.getElementById("cert-"+key);
let current, initialized=false, sending="", localError="";

function setText(key,value) {
  if(el(key).textContent!==value)el(key).textContent=value;
}

export function renderCertificate(c, config={}) {
  if(!c)return;
  current=c;
  const f=el("form").elements;
  if(!initialized){
    f.host.value=c.host;
    f.owner.value=config.owner||"";
    f.contact.value=config.contact||"";
    f.auto.checked=c.auto;
    initialized=true;
  }
  el("domain").textContent=config.host||c.host;
  el("mode").textContent=c.auto?"Otomatik yenileme açık":"Manuel yenileme";
  el("expiry").textContent=c.expires?"Geçerlilik sonu · "+c.expires:"Sertifika henüz yüklenmedi";
  const starting=sending==="issue"||sending==="cleanup";
  const busy=starting||c.busy;
  const action=starting?sending:c.action;
  const cleaning=action==="cleanup";
  const pendingTitle=cleaning?"DNS kaydı temizleniyor…":
    action==="renew"?"Sertifikanız yenileniyor…":"Sertifikanız bekleniyor…";
  const failed=!!localError||c.failed;
  const heading=busy?pendingTitle:failed?"İşlem tamamlanamadı":"";
  const detail=starting?"İşlem başlatılıyor…":localError||c.message||
    (c.valid?"Portal için geçerli bir sertifika kayıtlı.":"Başvuru için DuckDNS hesabınızdaki token’ı aşağıdaki alana girin.");
  setText("validity",c.valid?"✓ Sertifika etkin":c.expires?"Sertifika geçersiz":"Sertifika yok");
  el("validity").dataset.kind=c.valid?"valid":"inactive";
  el("feedback").dataset.kind=busy?"busy":failed?"error":c.valid?"success":"idle";
  el("spinner").hidden=!busy;
  el("heading").hidden=!heading;
  setText("heading",heading);
  setText("status",detail);
  el("clean").hidden=!c.pending||busy;
  el("forget").hidden=!c.saved;
  el("form").setAttribute("aria-busy",String(busy));
  el("submit").disabled=!!(busy||sending||c.pending);
  setText("submit",busy?pendingTitle:"Sertifika al ve üyeliği etkinleştir");
  el("forget").disabled=el("clean").disabled=!!(busy||sending);
  if(busy) f.token.value="";
}

export function initCertificates({api,getSnap}){
  async function send(action,data={}){
    if(sending)return;
    sending=action;
    localError="";
    renderCertificate(current,getSnap()?.guest?.config);
    if(action==="issue")el("feedback").scrollIntoView({block:"nearest"});
    try {
      const r=await api.certificate_action(action,data);
      if(!r.ok){localError=r.mesaj;showToast(localError,"error");}
      else current=r.veri;
      if(action==="forget"&&r.ok)el("form").elements.auto.checked=false;
    }catch{localError="Sertifika hizmetine ulaşılamadı.";showToast(localError,"error");}
    finally{
      sending="";
      renderCertificate(current,getSnap()?.guest?.config);
    }
  }
  el("form").onsubmit=e=>{
    e.preventDefault();
    const f=e.target.elements;
    const data={host:f.host.value,owner:f.owner.value,contact:f.contact.value,
      token:f.token.value,auto:f.auto.checked,terms:f.accept.checked?current.terms:""};
    f.token.value="";
    f.accept.checked=false;
    send("issue",data);
  };
  el("terms").onclick=()=>send("terms");
  el("clean").onclick=()=>send("cleanup");
  el("forget").onclick=()=>send("forget");
  document.querySelectorAll(".nav-item").forEach(b=>b.addEventListener("click",()=>{
    if(b.dataset.page!=="settings")el("form").elements.token.value="";
  }));
}
