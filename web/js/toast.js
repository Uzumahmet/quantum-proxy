// Alt kısımda 3 sn kayan Toast bildirimleri, pano kopyalama ve düğme meşgul göstergesi

const toastRoot = () => document.getElementById("toast-container");

export function showToast(message, kind = "success", undoFn = null, durationMs = 3200) {
  const root = toastRoot();
  if (!root || !message) return;

  const iconMap = {
    success: "i-check",
    error: "i-x",
    warning: "i-alert",
    info: "i-info",
  };
  const icoId = iconMap[kind] || "i-check";

  const el = document.createElement("div");
  el.className = `toast ${kind}`;

  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "ico");
  svg.style.color = kind === "error" ? "var(--danger)" : kind === "warning" ? "var(--warning)" : "var(--cyan)";
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", `#${icoId}`);
  svg.appendChild(use);

  const txt = document.createElement("span");
  txt.textContent = message;
  el.append(svg, txt);

  let timer = null;
  const dismiss = () => {
    if (!el.isConnected) return;
    if (timer) clearTimeout(timer);
    el.classList.add("is-out");
    setTimeout(() => el.remove(), 210);
  };

  if (typeof undoFn === "function") {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "toast-undo";
    btn.textContent = "Geri al";
    btn.addEventListener("click", async () => {
      dismiss();
      await undoFn();
    });
    el.appendChild(btn);
  }

  // Ekranda aynı anda en fazla 3 toast dursun
  while (root.children.length >= 3) {
    root.firstElementChild.remove();
  }
  root.appendChild(el);
  timer = setTimeout(dismiss, durationMs);
}

export async function copyToClipboard(text, label = "") {
  if (!text) return;
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      throw new Error("fallback");
    }
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
  }
  showToast(label ? `Panoya kopyalandı: ${label}` : `Panoya kopyalandı: ${text}`, "success");
}

export function setBtnBusy(btn, busy, busyLabel = "Uygulanıyor...") {
  if (!btn) return;
  if (busy) {
    if (!btn.dataset.origHtml) btn.dataset.origHtml = btn.innerHTML;
    btn.classList.add("is-busy");
    btn.disabled = true;
    btn.innerHTML = `<span class="spinner" aria-hidden="true"></span><span>${busyLabel}</span>`;
  } else {
    btn.classList.remove("is-busy");
    btn.disabled = false;
    if (btn.dataset.origHtml) {
      btn.innerHTML = btn.dataset.origHtml;
      delete btn.dataset.origHtml;
    }
  }
}

export function makeIcon(id, extraClass = "") {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", extraClass ? `ico ${extraClass}` : "ico");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", `#${id}`);
  svg.appendChild(use);
  return svg;
}
