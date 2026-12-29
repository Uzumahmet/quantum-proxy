import {showToast} from "./toast.js";
const el = id => document.getElementById(id);
let change, last;
export function initPanels({api,applySnap}) {
  change = async (...args) => {
    const r = await api.pc_rule(...args);
    if (r.ok) applySnap(r.veri);
    else { last=null; showToast(r.mesaj,"error"); }
    return r.ok;
  };
  el("pc-search").oninput = filterSites;
  el("pc-form").onsubmit = async e => {
    e.preventDefault();
    const host = el("pc-host").value;
    if (await change(el("pc-type").value,host.trim(),true) && el("pc-host").value===host) el("pc-host").value="";
  };
}
function row(parent, title, info) {
  const div=document.createElement("div");
  div.className="filter-line";
  const text=document.createElement("span");
  text.textContent=title;
  const b=document.createElement("b");
  b.textContent=info;
  div.append(text,b); parent.append(div);
  return div;
}
export function renderPanels(s,page) {
  el("sum-pc").textContent=s.adblock.local_pc_active?"Aktif":s.adblock.local_pc_enabled?"Beklemede":"Kapalı";
  el("sum-portal").textContent=s.guest.active?"Aktif":"Kapalı";
  el("sum-pending").textContent=s.guest.accounts?.filter(a=>a.status==="pending").length||0;
  el("proxy-detail").textContent=s.running?"Çalışıyor":s.settings.proxy_requires_portal?"Portala bağlı · Kapalı":"Bağımsız · Kapalı";
  if (page==="network" || page==="traffic") {
    const root=el(page==="traffic"?"traffic-list":"line-details");
    const names=Object.keys(s.traffic.lines);
    const sig=JSON.stringify(names);
    if (root.dataset.lines!==sig) {
      root.dataset.lines=sig;
      root.replaceChildren();
      for (const name of names) {
        const canvas=document.createElement("canvas");
        canvas.width=160;canvas.height=32;canvas.setAttribute("aria-label",name+" · Son 60 ölçüm");
        row(root,name,"").append(canvas);
      }
      if(!names.length) root.textContent="Adaptör bekleniyor";
    }
    const style=getComputedStyle(root);
    names.forEach((name,index)=>{
      const l=s.traffic.lines[name], line=root.children[index];
      line.children[1].textContent="↓ "+l.rx.toFixed(3)+" Mbps     ↑ "+l.tx.toFixed(3)+" Mbps";
      const ctx=line.lastChild.getContext("2d");
      const peak=Math.max(.001,...l.history);
      ctx.clearRect(0,0,160,32);
      ctx.beginPath();
      ctx.strokeStyle=style.getPropertyValue(l.kind==="wifi"?"--accent":"--cyan").trim();
      ctx.lineWidth=2;
      l.history.forEach((v,i)=>ctx.lineTo((60-l.history.length+i)*159/59,30-v*28/peak));
      ctx.stroke();
    });
    if (page==="traffic") {
      const graph=el("traffic-graph");
      const values=s.traffic.history.slice(-60);
      const peak=Math.max(.001,...values);
      while(graph.children.length<60) graph.append(document.createElement("div"));
      Array.from(graph.children).forEach((bar,i)=>{
        const n=values[values.length-60+i];
        bar.style.height=n==null?"0%":Math.max(1,n*100/peak)+"%";
        bar.title=n==null?"":n.toFixed(3)+" Mbps";
      });
    }
  }
  if(page!=="pcfilter") return;
  const p=s.pc_filter;
  el("pc-stats").textContent="Bugün "+p.today_count+" · Toplam "+p.total_count;
  const key=JSON.stringify([p.categories,p.allow,p.deny]);
  if(key===last)return;
  last=key;
  el("pc-cats").replaceChildren();
  for(const c of p.categories) {
    const line=row(el("pc-cats"),c.label,String(c.count));
    const box=document.createElement("input");
    box.type="checkbox";box.checked=c.enabled;box.setAttribute("aria-label",c.label);
    box.onchange=()=>change("category",c.key,box.checked);
    line.append(box);
  }
  el("pc-rules").replaceChildren();
  for(const k of ["allow","deny"]) for(const host of p[k]){
    const line=row(el("pc-rules"),host,k==="deny"?"Engelli":"İzinli");
    const b=document.createElement("button");
    b.textContent="Kaldır";b.className="btn btn-glass";
    b.onclick=()=>change(k,host,false);line.append(b);
  }
  filterSites();
}
function filterSites() {
  const query = el("pc-search").value.trim().toLowerCase();
  const rows = el("pc-rules").children;
  let count = 0;
  for (const row of rows) {
    row.hidden = !row.firstChild.textContent.toLowerCase().includes(query);
    if (!row.hidden) count++;
  }
  el("pc-count").textContent = rows.length ? count+" / "+rows.length+" site" : "Henüz site eklenmedi";
}
