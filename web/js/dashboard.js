const byId = id => document.getElementById(id);
const number = value => Number(value || 0).toLocaleString("tr-TR", {maximumFractionDigits:3});
export function renderOverview(s) {
  byId("live-state").textContent = Object.keys(s.traffic.lines).length ? "● Canlı" : "Adaptör bekleniyor";
  byId("dash-rx").textContent = number(s.traffic.rx) + " Mbps";
  byId("dash-tx").textContent = number(s.traffic.tx) + " Mbps";
  byId("dash-count").textContent = s.devices.filter(d => d.active_conns > 0).length;
  const bytes = s.usage.totals.today;
  const unit = Math.min(4, Math.max(0, Math.floor(Math.log(bytes || 1)/Math.log(1024))));
  byId("dash-today").textContent = number(bytes/1024**unit) + " " + ["B","KB","MB","GB","TB"][unit];
  byId("dash-block").textContent = number(s.adblock.today_count);
  const data = s.traffic.history.slice(-60);
  const peak = Math.max(0,...data);
  byId("dash-peak").textContent = data.length ? "En yüksek " + number(peak) + " Mbps" : "Ölçüm bekleniyor";
  const start = 60-data.length;
  const x = i => i*600/59;
  const path = data.map((v,i) => (i ? "L":"M") + x(start+i) + " " + (118-114*v/(peak||1))).join(" ");
  byId("dash-chart").setAttribute("d",path);
  byId("dash-area").setAttribute("d",path ? path+" L600 120 L"+x(start)+" 120Z" : "");
}
