"""Run the packaged web UI against temporary test data in headless Edge."""
import functools
import http.server
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from api import QuantumAPI
from core.engine import ProxyEngine


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_POST(self):
        self.server.result = self.rfile.read(int(self.headers["Content-Length"])).decode()
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args):
        pass


def run():
    edge = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft/Edge/Application/msedge.exe"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        tmp = Path(folder)
        site = tmp / "web"
        shutil.copytree(ROOT / "web", site)
        api = QuantumAPI(entry_script=ROOT / "main.py", engine=ProxyEngine(data_dir=tmp/"data"))
        snap = api.snapshot()
        snap["traffic"]["lines"] = {name:dict(rx=2,tx=1,history=[0,2,1],kind="wifi" if name=="Wi-Fi" else "ethernet")
                                    for name in ("Ethernet","Ethernet 2","Wi-Fi")}
        snap['traffic']['history'] = [0, 2, 5, 1]
        snap.update(ready=True, speed_history=[0, 2, 5, 1], legacy_history_prompt=False)
        snap["guest"].update(active=True, waiting=1, rows=[
            dict(id="pending1", name="Guest 1", kind="pending", ip="192.0.2.1",active=False),
            dict(id="remembered", name="Guest 2", kind="saved", ip=None,active=False)])
        snap["guest"]["accounts"]=[dict(id="alice", name="Alice", status="pending",
           email="alice@example.org", limit=2, terms="4.0-1",accepted=100000, devices=[])]
        snap["usage"]["devices"] = [dict(ip=f"192.0.2.{i}", name=f"Test {i}", state="offline",
            device_type="unknown", active_conns=0, today=0, week=0, month=0, total=0, days=[])
            for i in range(1,28)]
        index = site / "index.html"
        index.write_text(index.read_text(encoding="utf8").replace('<script type="module"', '<script src="fixture.js"></script><script type="module"'), encoding="utf8")
        (site / "fixture.js").write_text("const sample="+json.dumps(snap)+";\n"+"""
const errors=[];
window.onerror = message => errors.push(message);
window.onunhandledrejection = e => errors.push(String(e.reason));
let guestCmd = "",certCmd="",activePolls=0,polls=0;
window.pywebview = {api:new Proxy({snapshot:async()=>sample,
speedtest_start:async()=>({ok:true,veri:{...sample.speedtest,running:true,phase:"download"}}),
speedtest_status:async()=>{
  if (++activePolls>1)errors.push("overlapping speedtest");
  polls++;
  await new Promise(r=>setTimeout(r,580));
  activePolls--;
  return {ok:true,veri:{...sample.speedtest,running:true,live_mbps:42}};
},
running_apps:async()=>["editor.exe"],pick_application:async()=>({ok:true,veri:"player.exe"}),
save_app_profiles:async p=>{sample.network.native.profiles={...p};return {ok:true,veri:sample};},certificate_action:async(a,v)=>{
  certCmd=a;
  if(!v.token||v.terms!==sample.certificate.terms)errors.push("cert data");
  sample.certificate.busy=true;
  sample.certificate.message="DNS test";
  return {ok:true,veri:sample.certificate};
},guest_action:async(a,v)=>{
  guestCmd = a+" "+v;
  if(a==="start")sample.guest.active=true;
  sample.guest.seconds=600;
  return {ok:true,veri:{code:"01234567",state:sample.guest}};
}},{get:(o,k)=>o[k]|| (async()=>({ok:true}))})};
window.onload=async()=>{
  try {
  const wait=ms=>new Promise(r=>setTimeout(r,ms));
  await wait(1700);
  if(!document.querySelector('#dash-chart').getAttribute('d')) errors.push('chart');
  sample.vpn.setup_complete=true;
  sample.hotspot={...sample.hotspot,status:"açık",ip:"192.168.137.1"};
  sample.guest.active=false;
  const quick=document.getElementById("quick-proxy");
  await wait(1550);
  quick.click();
  await wait(100);
  if (!guestCmd.startsWith("start") || !document.getElementById("page-overview").classList.contains("active")) errors.push("quick start");
  for (const theme of ['dark','light']) {
    const lang = document.getElementById("pref-language");
    lang.value = theme === "light" ? "en":"tr";
    lang.dispatchEvent(new Event("change"));
    if (document.documentElement.lang !== lang.value) errors.push("language");
    sample.settings.ui_theme=theme;
    window.__quantumUI.setTheme(theme);
    for (const btn of document.querySelectorAll('.nav-item')) {
    if (document.body.dataset.theme !== theme) errors.push("theme");
    btn.click();
    await wait(260);
    const page=document.querySelector('.page.active');
    if(btn.dataset.page==="settings"){
      document.getElementById("settings-local").click();
      if(!document.getElementById("sec-tls").hidden)errors.push("local settings");
      document.getElementById("settings-network").click();
      if(!document.getElementById("sec-win").hidden)errors.push("network settings");
      const f=document.getElementById("cert-form").elements;
      if(f.host.value!==sample.certificate.host||f.token.type!=="password")errors.push("cert host");
      f.token.value="test-token-never-transmitted";
      f.owner.value="Sample"; f.contact.value="owner@example.org"; f.accept.checked=true;
      const spin=document.getElementById("cert-spinner");
      const submit=document.getElementById("cert-submit");
      submit.click();
      if(spin.hidden||!submit.disabled)errors.push("immediate cert progress");
      await wait(10);
      if(certCmd!=="issue"||f.token.value||f.accept.checked)errors.push("cert submission");
      if(!spin.offsetWidth||getComputedStyle(spin).animationName!=="cert-rotate"||!submit.disabled)errors.push(["spinner",spin.offsetWidth,spin.hidden,getComputedStyle(spin).animationName,submit.disabled,getComputedStyle(spin).display].join(","));
      const {renderCertificate}=await import("./js/certificates.js");
      sample.certificate.busy=false;sample.certificate.valid=true;
      renderCertificate(sample.certificate);
      if(!spin.hidden||submit.disabled||document.getElementById("cert-validity").dataset.kind!=="valid")errors.push("cert done");
      renderCertificate({...sample.certificate,busy:true,action:"renew"});
      if(spin.hidden||document.getElementById("cert-validity").dataset.kind!=="valid")errors.push("renew progress");
      renderCertificate({...sample.certificate,failed:true,message:"Test error"});
      if(!spin.hidden||document.getElementById("cert-feedback").dataset.kind!=="error")errors.push("cert failure");
    }
    if (btn.dataset.page === "guests") {
      const g=id=>document.getElementById("guest-"+id);
      g("name").value="Test";
      g("create").click();
      await wait(10);
      if (!g("code").textContent.includes("01234567")) errors.push("guest invite");
      const buttons=g("rows").querySelectorAll("button");
      for (const [i,expected] of [[0,"save pending1"],[1,"reject pending1"],[2,"forget remembered"]]) {
        buttons[i].click();
        await wait(10);
        if (guestCmd !== expected) errors.push("guest "+expected);
      }
    }
    if (btn.dataset.page === "accounts") {
      const card=document.querySelector("#accounts-body section");
      if(!card) errors.push("account row");
      else {
        card.querySelector("details").open=true;
        card.querySelector(".btn-primary").click();
        await wait(10);
        if (!guestCmd.startsWith("user-active")) errors.push("account approval");
      }
    }
    if (btn.dataset.page !== "overview" && document.querySelector(".hero").offsetHeight && !document.querySelector("#page-overview.is-leaving")) errors.push("persistent header");
    if (btn.dataset.page === "vpn") {
      if(!document.querySelector("#geo-land .map-countries")||document.querySelectorAll("#geo-land .geo-region").length!==6)errors.push("geography");
      document.getElementById("btn-vpn-settings").click();
      for(const tab of document.querySelectorAll("[data-vpn-tab]")){
        tab.click();
        const panel=document.querySelector("[data-vpn-panel]:not([hidden])");
        if(panel?.dataset.vpnPanel!==tab.dataset.vpnTab)errors.push("vpn tabs");
      }
      document.getElementById("btn-close-vpn-settings").click();
    }
    if(btn.dataset.page==="pcfilter" && !document.getElementById("pc-shield").offsetWidth)errors.push("local shield");
    if(btn.dataset.page==="guests" && document.getElementById("manual-options").open)errors.push("proxy details");
    if (btn.dataset.page === "network") {
      if(document.getElementById("line-details").getBoundingClientRect().bottom >
         document.getElementById("app-routing").getBoundingClientRect().top) errors.push("line overlap");
      const picker=document.getElementById("net-program");
      picker.value="editor.exe";picker.dispatchEvent(new Event("change"));
      document.getElementById("net-browse").click();
      await wait(20);
      const lines=document.querySelectorAll("#app-lines select");
      if(lines.length!==2) errors.push("dynamic apps");
      else {
        lines[0].value="wifi";lines[0].dispatchEvent(new Event("change"));
        document.getElementById("net-store").click();await wait(10);
        if(sample.network.native.profiles["editor.exe"]!=="wifi")errors.push("save apps");
      }
    }
    if (btn.dataset.page === "speedtest") {
      const before=polls;
      document.getElementById("btn-st-start").click();
      await wait(1180);
      if (polls-before!==1||!document.getElementById("st-gauge-val").textContent.startsWith("42")) errors.push("speedtest polling");
    }
    if (btn.dataset.page==="diagnostics") {
      const before=polls;
      await wait(600);
      if(polls!==before)errors.push("hidden speedtest");
      sample.speedtest.running=false;
    }
    if (btn.dataset.page === "history") {
      document.getElementById("usage-next").click();
      if (document.getElementById("usage-list").children.length !== 2) errors.push("page 2");
      document.getElementById("usage-prev").click();
    }
    if(page?.id!=='page-'+btn.dataset.page) errors.push(btn.dataset.page);
    if (page && page.scrollWidth>page.clientWidth+3) errors.push('overflow '+page.id);
  }
  }
  } catch(err) {errors.push(String(err)+' '+err.stack);}
  await fetch('/results',{method:'POST',body:errors.length ? errors.join(' | ') : 'PASS'});
};
""", encoding="utf8")
        handler = functools.partial(Handler, directory=str(site))
        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            for size, scale in (("1000,680", "1"), ("1180,760", "1"),
                                ("1180,760", "1.25"), ("1180,760", "1.5")):
                command = [str(edge), "--headless", "--disable-gpu", "--no-first-run",
                           "--disable-background-networking", "--disable-extensions",
                           "--user-data-dir="+str(tmp/("profile"+size+scale)), "--force-device-scale-factor="+scale, "--window-size="+size,
                           "--virtual-time-budget=30000", "--dump-dom",
                           f"http://127.0.0.1:{server.server_port}/"]
                server.result = ""
                result = subprocess.run(command, capture_output=True, timeout=35)
                title = result.stdout.decode("utf8","replace").partition("<title>")[2].partition("</title>")[0]
                for _ in range(40):
                    if server.result:
                        break
                    time.sleep(0.1)
                title = server.result or title
                if not title:
                    print(result.returncode,len(result.stdout),result.stderr[-450:])
                print(size, scale, title[:350])
                if title != "PASS":
                    server.shutdown()
                    raise RuntimeError("UI verification failed")
            server.shutdown()


if __name__ == "__main__":
    run()
