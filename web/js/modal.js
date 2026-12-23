// (i) Sade "Nasıl bağlanırım?" yardım paneli + Bağlantı Tanılama ve Genel Eylem Modalı

import { copyToClipboard, makeIcon, setBtnBusy, showToast } from "./toast.js";

let apiRef = null;

export function initModals({ api }) {
  apiRef = api;

  const infoBd = document.getElementById("info-modal-backdrop");
  const promptBd = document.getElementById("prompt-modal-backdrop");

  document.getElementById("btn-close-info")?.addEventListener("click", closeInfoModal);
  infoBd?.addEventListener("click", (e) => { if (e.target === infoBd) closeInfoModal(); });

  document.getElementById("btn-close-prompt")?.addEventListener("click", closePromptModal);
  promptBd?.addEventListener("click", (e) => { if (e.target === promptBd) closePromptModal(); });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closePromptModal();
      closeInfoModal();
    }
  });
}

export function closeInfoModal() {
  document.getElementById("info-modal-backdrop")?.classList.add("hidden");
}

export function closePromptModal() {
  document.getElementById("prompt-modal-backdrop")?.classList.add("hidden");
}

export function openPromptModal({
  title,
  label = "",
  value = "",
  placeholder = "",
  mono = false,
  confirmText = "Kaydet",
  cancelText = "İptal",
  onConfirm,
  onCancel = null,
  bodyHtml = null,
  buildBody = null,
}) {
  const bd = document.getElementById("prompt-modal-backdrop");
  const titleEl = document.getElementById("prompt-title");
  const body = document.getElementById("prompt-body");
  const foot = document.getElementById("prompt-foot");

  titleEl.textContent = title;
  body.innerHTML = "";
  foot.innerHTML = "";

  let inp = null;
  let errEl = null;

  if (typeof buildBody === "function") {
    buildBody(body);
    errEl = document.createElement("span");
    errEl.className = "field-err";
    body.appendChild(errEl);
  } else if (bodyHtml) {
    const p = document.createElement("p");
    p.className = "muted";
    p.style.fontSize = "14.5px";
    p.style.color = "var(--text)";
    p.textContent = bodyHtml;
    body.appendChild(p);
  } else {
    const wrap = document.createElement("div");
    wrap.className = "field-wrap";
    const lbl = document.createElement("label");
    lbl.className = "field-lbl";
    lbl.textContent = label;
    inp = document.createElement("input");
    inp.className = mono ? "input mono" : "input";
    inp.value = value;
    inp.placeholder = placeholder;
    errEl = document.createElement("span");
    errEl.className = "field-err";
    inp.addEventListener("input", () => { inp.classList.remove("is-error"); errEl.textContent = ""; });
    wrap.append(lbl, inp, errEl);
    body.appendChild(wrap);
  }

  const btnCancel = document.createElement("button");
  btnCancel.type = "button";
  btnCancel.className = "btn btn-glass";
  btnCancel.textContent = cancelText;
  btnCancel.addEventListener("click", async () => {
    if (onCancel) await onCancel();
    closePromptModal();
  });

  const btnOk = document.createElement("button");
  btnOk.type = "button";
  btnOk.className = "btn btn-primary";
  btnOk.textContent = confirmText;

  const submit = async () => {
    const errMsg = await onConfirm(inp ? inp.value : null);
    if (errMsg && errEl) {
      if (inp) inp.classList.add("is-error");
      errEl.textContent = errMsg;
      if (inp) inp.focus();
      return;
    }
    closePromptModal();
  };

  btnOk.addEventListener("click", submit);
  if (inp) {
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") submit(); });
  }

  foot.append(btnCancel, btnOk);
  bd.classList.remove("hidden");
  setTimeout(() => (inp || btnOk).focus(), 30);
}

function makeCopyKv(label, value, copyVal = null) {
  const row = document.createElement("div");
  row.className = "copy-kv";
  const left = document.createElement("div");
  left.innerHTML = `<span class="copy-kv-k"></span> <span class="mono copy-kv-v"></span>`;
  left.querySelector(".copy-kv-k").textContent = `${label}:`;
  const valSpan = left.querySelector(".copy-kv-v");
  valSpan.textContent = value;

  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "btn btn-glass btn-sm";
  btn.append(makeIcon("i-copy"), Object.assign(document.createElement("span"), { textContent: "Kopyala" }));
  btn.addEventListener("click", () => copyToClipboard(copyVal ? copyVal() : value));
  row.append(left, btn);
  return { row, valSpan };
}

function makeAccordion(title, initiallyOpen = false) {
  const wrap = document.createElement("div");
  wrap.className = initiallyOpen ? "acc open" : "acc";

  const head = document.createElement("button");
  head.type = "button";
  head.className = "acc-head";
  head.setAttribute("aria-expanded", initiallyOpen ? "true" : "false");
  head.append(Object.assign(document.createElement("span"), { textContent: title }), makeIcon("i-plus"));

  const content = document.createElement("div");
  content.className = "acc-body";

  head.addEventListener("click", () => {
    const isOpen = wrap.classList.toggle("open");
    head.setAttribute("aria-expanded", isOpen ? "true" : "false");
  });

  wrap.append(head, content);
  return { wrap, content };
}

export async function openInfoModal(snap, autoDiagnose = false) {
  const bd = document.getElementById("info-modal-backdrop");
  const body = document.getElementById("info-modal-body");
  const hsIp = snap?.hotspot?.ip || "192.168.137.1";
  const hp = snap?.settings?.http_port || 3128;
  const sp = snap?.settings?.socks_port || 1080;

  let suggestedIp = hsIp.replace(/\.\d+$/, ".50");
  try {
    const sug = await apiRef.suggest_static_ip(true);
    if (sug.ok && sug.veri?.ip) suggestedIp = sug.veri.ip;
  } catch { /* yedek değer */ }

  body.innerHTML = "";

  // 1. Üstte büyük, kopyalanabilir Adres & Port kutusu + küçük (i) tooltip'leri
  const addrBox = document.createElement("div");
  addrBox.className = "addr-box";
  addrBox.innerHTML = `
    <div class="addr-box-vals">
      <div class="addr-box-item">
        <span class="addr-box-k">Adres <span class="tip-icon" data-tip="Bu bilgisayarın cihazlara görünen numarası"><svg class="ico"><use href="#i-info"></use></svg></span></span>
        <span class="addr-box-v" id="help-val-ip"></span>
      </div>
      <div class="addr-box-item">
        <span class="addr-box-k">Port <span class="tip-icon" data-tip="Aynı adresteki kapı numarası"><svg class="ico"><use href="#i-info"></use></svg></span></span>
        <span class="addr-box-v" id="help-val-port"></span>
      </div>
    </div>
    <button id="btn-help-copy" class="btn btn-primary btn-sm" type="button">
      <svg class="ico"><use href="#i-copy"></use></svg><span>Kopyala</span>
    </button>
  `;
  addrBox.querySelector("#help-val-ip").textContent = hsIp;
  addrBox.querySelector("#help-val-port").textContent = String(hp);
  addrBox.querySelector("#btn-help-copy").addEventListener("click", () => {
    copyToClipboard(`Adres: ${hsIp}  Port: ${hp}`);
  });
  body.appendChild(addrBox);

  // 2. 3 adımlı kısa liste (ikonlu)
  const steps = document.createElement("ol");
  steps.className = "help-steps";
  const stepItems = [
    { ico: "i-wifi", text: "1. Bilgisayarda Mobil etkin noktayı aç." },
    { ico: "i-devices", text: "2. Cihazı bu Wi-Fi ağına bağla." },
    { ico: "i-settings", text: "3. Cihazın Wi-Fi ayarında Proxy'yi \"Manuel\" yap, adresi ve portu yaz." },
  ];
  for (const s of stepItems) {
    const li = document.createElement("li");
    const box = document.createElement("span");
    box.className = "help-step-ico";
    box.appendChild(makeIcon(s.ico));
    const txt = document.createElement("span");
    txt.textContent = s.text;
    li.append(box, txt);
    steps.appendChild(li);
  }
  body.appendChild(steps);

  // 3. Küçük platform sekmeleri: Android | iPhone / iPad (en çok 3 satır)
  const tabsWrap = document.createElement("div");
  tabsWrap.className = "help-tabs";
  const seg = document.createElement("div");
  seg.className = "seg-tabs";
  seg.style.alignSelf = "flex-start";

  const btnAndroid = document.createElement("button");
  btnAndroid.type = "button";
  btnAndroid.className = "seg-btn active";
  btnAndroid.textContent = "Android";

  const btnIos = document.createElement("button");
  btnIos.type = "button";
  btnIos.className = "seg-btn";
  btnIos.textContent = "iPhone / iPad";

  const tabText = document.createElement("p");
  tabText.className = "help-tab-text";

  const ANDROID_GUIDE = `Ayarlar > Wi-Fi > bağlı ağın ayrıntıları > Gelişmiş > Proxy: Manuel.\nAna makine: ${hsIp}  •  Bağlantı noktası: ${hp}  •  "Atlatma" boş bırakılır.`;
  const IOS_GUIDE = `Ayarlar > Wi-Fi > ağın yanındaki (i) simgesi > Proxy'yi Yapılandır > Manuel.\nSunucu: ${hsIp}  •  Bağlantı noktası: ${hp}  •  Kaydet'e dokunun.`;

  const setPlatform = (os) => {
    btnAndroid.classList.toggle("active", os === "android");
    btnIos.classList.toggle("active", os === "ios");
    tabText.style.whiteSpace = "pre-line";
    tabText.textContent = os === "android" ? ANDROID_GUIDE : IOS_GUIDE;
  };
  btnAndroid.addEventListener("click", () => setPlatform("android"));
  btnIos.addEventListener("click", () => setPlatform("ios"));
  setPlatform("android");

  seg.append(btnAndroid, btnIos);
  tabsWrap.append(seg, tabText);
  body.appendChild(tabsWrap);

  if (snap?.pac_url) {
    body.appendChild(makeCopyKv("Otomatik Proxy (PAC)", snap.pac_url).row);
  }

  // 4. Accordion 1: Çalışmıyor mu? (kapalı başlar, autoDiagnose ise açılır)
  const acc1 = makeAccordion("Çalışmıyor mu?", autoDiagnose);
  const ul = document.createElement("ul");
  for (const item of [
    "Üstte Quantum Proxy \"Çalışıyor\" durumunda mı?",
    "Bilgisayarın Mobil etkin noktası açık mı?",
    `Adres (${hsIp}) ve port (${hp}) doğru yazıldı mı?`,
    "Ayarlar > Windows bölümünden güvenlik duvarı izni verildi mi?",
  ]) {
    const li = document.createElement("li");
    li.textContent = item;
    ul.appendChild(li);
  }
  const diagRow = document.createElement("div");
  diagRow.style.marginTop = "6px";
  const btnDiag = document.createElement("button");
  btnDiag.type = "button";
  btnDiag.id = "btn-run-diag";
  btnDiag.className = "btn btn-primary btn-sm";
  btnDiag.append(makeIcon("i-activity"), Object.assign(document.createElement("span"), { textContent: "Bağlantı Tanılama" }));
  diagRow.appendChild(btnDiag);

  const diagArea = document.createElement("div");
  diagArea.id = "diag-result-area";

  const runDiag = async () => {
    setBtnBusy(btnDiag, true, "Denetleniyor...");
    diagArea.innerHTML = `<p class="muted">Denetleniyor...</p>`;
    try {
      const res = await apiRef.run_diagnostics();
      diagArea.innerHTML = "";
      if (res.ok && res.veri) {
        for (const step of res.veri.steps) {
          const line = document.createElement("div");
          line.className = "diag-step";
          line.append(
            makeIcon(step.ok ? "i-check" : "i-x", step.ok ? "ico-cyan" : "ico-danger"),
            Object.assign(document.createElement("span"), { textContent: step.text }),
          );
          diagArea.appendChild(line);
        }
        const next = document.createElement("div");
        next.className = "diag-next";
        next.textContent = res.veri.next_step;
        diagArea.appendChild(next);
      }
    } finally {
      setBtnBusy(btnDiag, false);
    }
  };
  btnDiag.addEventListener("click", runDiag);

  acc1.content.append(ul, diagRow, diagArea);
  body.appendChild(acc1.wrap);

  // 5. Accordion 2: VPN açıkken adres alamıyorsa (kapalı başlar)
  const acc2 = makeAccordion("VPN açıkken adres alamıyorsa", false);
  const vpnIntro = document.createElement("p");
  vpnIntro.className = "muted";
  vpnIntro.textContent = "VPN açıkken Windows bazen cihazlara otomatik adres vermez. Cihazda IP ayarını Statik / Manuel yapıp şu değerleri gir:";
  acc2.content.appendChild(vpnIntro);

  const kvIp = makeCopyKv("Cihaz IP önerisi", suggestedIp, () => suggestedIp);
  acc2.content.appendChild(kvIp.row);

  const btnNextIp = document.createElement("button");
  btnNextIp.type = "button";
  btnNextIp.className = "btn btn-glass btn-sm";
  btnNextIp.style.alignSelf = "flex-start";
  btnNextIp.append(makeIcon("i-refresh"), Object.assign(document.createElement("span"), { textContent: "Başka cihaz için yeni öneri" }));
  btnNextIp.addEventListener("click", async () => {
    const sug = await apiRef.suggest_static_ip(false);
    if (sug.ok && sug.veri?.ip) {
      suggestedIp = sug.veri.ip;
      kvIp.valSpan.textContent = suggestedIp;
      showToast(`Yeni cihaz IP önerisi: ${suggestedIp}`, "info");
    }
  });
  acc2.content.appendChild(btnNextIp);

  acc2.content.appendChild(makeCopyKv("Ağ geçidi / Yönlendirici", hsIp).row);
  acc2.content.appendChild(makeCopyKv("Önek / Alt ağ maskesi", "24  (iOS: 255.255.255.0)", () => "255.255.255.0").row);
  acc2.content.appendChild(makeCopyKv("DNS", hsIp).row);

  const vpnFoot = document.createElement("p");
  vpnFoot.className = "muted";
  vpnFoot.textContent = "Sonra yukarıdaki proxy ayarını gir. Cihaz \"internet yok\" derse Wi-Fi'de kalmayı onayla.";
  acc2.content.appendChild(vpnFoot);
  body.appendChild(acc2.wrap);

  // 6. En altta tek satır SOCKS5 notu
  const foot = document.createElement("p");
  foot.className = "help-foot";
  foot.textContent = `SOCKS5 portu: ${sp} — yalnızca SOCKS5 destekleyen uygulamalar içindir.`;
  body.appendChild(foot);

  bd.classList.remove("hidden");
  body.scrollTop = 0;
  if (autoDiagnose) runDiag();
}
