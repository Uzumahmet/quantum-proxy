// Translate only known UI elements. Device and domain names are never rewritten.
const labels = {
  "Proxy başlat":"Start proxy","Wi-Fi ile oturum açma":"Wi-Fi sign-in","HTTPS ve sertifika":"HTTPS and certificate",
  "Bağlantı tanılaması":"Connection diagnostics","Manuel proxy · HTTP ve SOCKS5":"Manual proxy · HTTP and SOCKS5",
  "Bu cihaz":"This device","Portal ve HTTPS":"Portal and HTTPS","Proxy çıkışı":"Proxy routing","Proxy portları":"Proxy ports",
  "Çalışan uygulama seç…":"Select running app…","Çalışan uygulamalar":"Running apps","Dosyadan seç…":"Browse…",
  "Seçimleri kaydet":"Save selection","Yenile":"Refresh","Proxy ayarları":"Proxy settings",
  "Windows bağlantısı":"Windows connection","Portal açık":"Portal active","Proxy açık":"Proxy active",
  "Sertifika Yönetimi":"Certificate management",
  "Bu bilgisayar":"This PC","Bağlı cihazlar":"Connected devices","Uygulama Yönlendirme":"App routing",
  "Bağlantı Yönetimi":"Connection management","Kullanıcı Yönetimi":"User management","Ortak hizmetler":"Shared services",
  "Proxy Yönetimi":"Proxy management","Canlı Trafik":"Live traffic","Hakkında":"About",
  "Proxy hızı":"Proxy speed","Proxy verisi":"Proxy data","Adaptör trafiği · Wi-Fi ve Ethernet":"Adapter traffic · Wi-Fi and Ethernet",
  "Erişim Portalı":"Access portal", "Manuel proxy":"Manual proxy", "Otomatik oturum açma":"Automatic sign-in",
  "Misafir daveti":"Guest invitation", "Tek kullanım · 10 dakika":"Single use · 10 minutes",
  "Etkin nokta ayarları":"Hotspot settings", "Şifre oluştur":"Generate code", "İstekler ve izinler":"Requests and permissions",
  "Cihazı hatırla":"Remember device", "Manuel bağlantı rehberi":"Manual setup guide",
  "Genel":"General", "Genel Bakış":"Overview", "Cihazlar":"Devices", "İnternet Yönetimi":"Network management",
  "Koruma":"Protection", "Reklam Engelleme":"Ad blocking", "Erişim Kuralları":"Access rules",
  "Analiz":"Analytics", "Alan Adları":"Domains", "Geçmiş":"History", "Hız Testi":"Speed test",
  "Sistem":"System", "Tanılama":"Diagnostics", "Ayarlar":"Settings", "Anlık hız":"Current speed",
  "Toplam veri":"Total data", "Başlat":"Start", "Durdur":"Stop", "Durdu":"Stopped", "Çalışıyor":"Running",
  "Proxy kapalı":"Proxy off", "Aktif cihazlar":"Active devices", "Toplam trafik":"Total traffic",
  "↓ İndirme":"↓ Download", "↑ Yükleme":"↑ Upload", "Son 60 ölçüm":"Last 60 samples", "Şimdi":"Now",
  "Bugünkü kullanım":"Used today", "Bugün engellenen":"Blocked today", "İnternet çıkışı":"Internet connection",
  "Hat seç":"Choose network", "Rehber":"Setup guide", "Bağlı Cihazlar":"Connected devices",
  "Bilgisayar için İnternet Yönetimi’ni, telefon bağlantısı için kurulum rehberini açın.":"Choose a network for this PC or open the setup guide to connect a phone.",
  "Görünüm":"Appearance","Bağlantı":"Connection","Cihaz Erişimi":"Device access","Ağ":"Network",
  "Kimlik Doğrulama":"Authentication","TTL ve Rota":"TTL and routes","Yedekleme":"Backup",
  "Uygulama teması":"Application theme","Koyu Tema":"Dark","Açık Tema":"Light","Vurgu rengi":"Accent color",
  "Kompakt görünüm":"Compact view","Dar menü":"Narrow sidebar","Hareketi azalt":"Reduce motion",
  "Windows uygulamaları":"Windows applications","Varsayılan":"Default","Kapalı":"Off","Yenile ↻":"Refresh ↻",
  "Adaptörler":"Adapters","Windows yönetici izni gerekir.":"Windows administrator approval required.",
  "Yönlendirmeyi başlat":"Start routing","TCP ve UDP etkin":"TCP and UDP active","Proxy çıkışı":"Proxy connection",
  "TCP ve UDP · Uygulama içinde proxy ayarı gerekmez. Yeni bağlantılar için çıkış seçin.":"TCP and UDP · Choose the interface for new connections. No in-app proxy setup required.",
  "Kapalı · Windows":"Off · Windows","Otomatik · Yük ve gecikme":"Auto · Load and latency",
  "Cihaz IP":"Device IP","Alan adı":"Domain","Uygulama":"Application","Otomatik":"Automatic",
  "Ekle":"Add","Kaydet":"Save","Kaldır":"Remove","Aç":"Open","Kopyala":"Copy","Cihaza girilecek adres":"Device proxy address",
  "Bağlantı tanılama ve kurulum rehberi":"Connection diagnostics and setup guide",
  "Yerel ağ ve rota kontrolü":"Local network and route check",
  "Güncelleme dosyasının imzasını kontrol et":"Verify update signature",
  "Kimlik bilgisi içermeyen tanılama raporunu kaydet":"Save a redacted diagnostic report",
  "İsteğe bağlı çıkış testi":"Optional connection test","IP ve DNS kontrolünü başlat":"Check IP and DNS",
  "Son 10 VPN bağlantısının kalitesi":"Last 10 VPN connections","Bu oturumdaki bildirimler":"Notifications this session",
  "Bugün":"Today","Bu Hafta":"This week","Bu Ay":"This month","Toplam":"Total","Cihaz Bazlı Kullanım":"Usage by device",
  "Engelli IP'ler":"Blocked IPs","İzin Ver":"Allow","Engelle":"Block","Engeli Kaldır":"Unblock",
  "Hız":"Speed","Kota":"Quota","Duraklat":"Pause","Ad":"Name","Cihaz":"Device","Durum":"Status",
  "İndirme":"Download","Yükleme":"Upload","Kalite":"Quality","Temizle":"Clear","İptal":"Cancel",
};
const originals = new WeakMap();
let lang = "tr";
export function translate(root) {
  if (!root) return;
  const walker = document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const key = node.data.trim();
    if (lang === "en" && Object.hasOwn(labels,key)) {
      originals.set(node,node.data);
      node.data = node.data.replace(key,labels[key]);
    } else if (lang === "tr" && originals.has(node)) {
      node.data = originals.get(node);
      originals.delete(node);
    }
  }
}
export function initLanguage() {
  const select = document.getElementById("pref-language");
  try { select.value = localStorage.getItem("qp_language") === "en" ? "en" : "tr"; } catch {}
  function apply() {
    lang = select.value;
    document.documentElement.lang = lang;
    document.querySelectorAll(".nav-list,.settings-toc,.page-title,.toc-btn,.page-head,.addr-card,.hero,.usage-kpi-grid,.usage-panel-head,#page-overview,#page-network,#page-guests,#sec-appearance,#page-diagnostics").forEach(translate);
    for (const btn of document.querySelectorAll(".nav-item")) {
      btn.title = btn.querySelector("span").textContent;
      btn.setAttribute("aria-label",btn.title);
    }
  }
  select.onchange = () => {
    try { localStorage.setItem("qp_language",select.value); } catch {}
    apply();
  };
  apply();
}
