const byId = id => document.getElementById(id);
const format = new Intl.NumberFormat("tr-TR",{maximumFractionDigits:3});
const number = value => format.format(value || 0);
let frame, last = null;
const reduce = matchMedia("(prefers-reduced-motion: reduce)");
function draw(t) {
  byId("dash-rx").textContent = number(t.rx)+" Mbps";
  byId("dash-tx").textContent = number(t.tx)+" Mbps";
  const data = t.history;
  const peak = Math.max(.001,...data);
  const start = 60-data.length;
  const x = i => (i*600/59).toFixed(1);
  const path = data.map((v,i) => (i ? "L":"M")+x(start+i)+" "+(118-114*v/peak).toFixed(1)).join(" ");
  byId("dash-chart").setAttribute("d",path);
  byId("dash-area").setAttribute("d",path ? path+" L600 120 L"+x(start)+" 120Z" : "");
  last = t;
}

function animate(t) {
  cancelAnimationFrame(frame);
  const from = last;
  if (!from || reduce.matches || document.hidden || document.body.dataset.still==="true") return draw(t);
  const start=performance.now();
  let painted=-100;
  const next = now => {
    if (document.hidden || !byId("page-overview").classList.contains("active")) { last=null;return; }
    const progress=Math.min(1,(now-start)/600);
    if (progress>=1) return draw(t);
    if (now-painted>=40) {
      painted=now;
      const k=progress*progress*(3-2*progress);
      const mix=(a,b)=>a+(b-a)*k;
      draw({rx:mix(from.rx,t.rx),tx:mix(from.tx,t.tx),
        history:t.history.map((n,i)=>mix(from.history[from.history.length-t.history.length+i]||0,n))});
    }
    frame=requestAnimationFrame(next);
  };
  frame=requestAnimationFrame(next);
}
export function renderOverview(s) {
  byId("live-state").textContent = Object.keys(s.traffic.lines).length ? "● Canlı" : "Adaptör bekleniyor";
  byId("dash-count").textContent = s.devices.filter(d => d.active_conns > 0).length;
  const bytes = s.usage.totals.today;
  const unit = Math.min(4, Math.max(0, Math.floor(Math.log(bytes || 1)/Math.log(1024))));
  byId("dash-today").textContent = number(bytes/1024**unit) + " " + ["B","KB","MB","GB","TB"][unit];
  byId("dash-block").textContent = number(s.adblock.today_count);
  const data = s.traffic.history.slice(-60);
  const peak = Math.max(0,...data);
  byId("dash-peak").textContent = data.length ? "En yüksek " + number(peak) + " Mbps" : "Ölçüm bekleniyor";
  animate({rx:s.traffic.rx,tx:s.traffic.tx,history:data});
}
