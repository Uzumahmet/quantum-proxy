<div align="center">

<img src="web/assets/logo_256.png" alt="Quantum Proxy logosu" width="128">

# Quantum Proxy

**Yerel Proxy, Reklam Engelleme ve OpenVPN Yönetim Aracı**

![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6)
![Python](https://img.shields.io/badge/python-3.12-3776AB)
![License](https://img.shields.io/badge/license-MIT-green)

</div>

---

## 3.2.0 önizlemesi

### Windows uygulamalarını yönlendirme

1. Önceki Quantum Proxy örneğini sistem tepsisinden tamamen kapatın. Birden çok örneğin aynı Windows otomatik proxy ayarını yönetmesine izin vermeyin.
2. **İnternet Yönetimi → Windows uygulamaları** bölümünü açın. Wi-Fi ve USB bağlantısı için **Yenile** ile adaptörleri kontrol edin. Bağdaştırıcı adı değişmiş olsa da donanım türü ve etkin IPv4 varsayılan rotası kullanılır. Aynı türde birden fazla uygun hat varsa seçim uygulanmaz.
3. Chrome, Discord ve Steam için ayrı ayrı **Varsayılan**, **Wi-Fi** veya **Ethernet** seçin. Örneğin Chrome için Wi-Fi, Discord ve Steam için Ethernet belirleyin. **Yönlendirmeyi başlat** düğmesini kullanın ve Windows yönetici iznini onaylayın. Windows uygulamaları için hotspot açmanız, proxy portu girmeniz veya üstteki proxy sunucusunu başlatmanız gerekmez.
4. Önceden açık oturumlarda uygulamayı yeniden başlatmak gerekebilir. Hat değiştirmek için **Durdur** düğmesini kullanın, tercihi değiştirip yeniden başlatın. Tercihler korunur, sanal adaptör yeniden başlatmada otomatik etkinleşmez.

**Kapsam** — Uygulama modu Windows x64 üzerinde sing-box motoruyla geçici bir sanal adaptör oluşturur. İnternet trafiği adaptörden geçer. İşlem adı eşleşen TCP ve UDP akışları seçili fiziksel hatta gönderilir. Eşleşmeyen akışlar motorun otomatik belirlediği varsayılan hat üzerinden çıkar. Yerel ağlar kapsam dışındadır. Windows sistem DNS çözümleyicisinin sorguları her zaman uygulamayla aynı hattan çıkmayabilir. Uygulama seçimi gizlilik veya kesin ağ yalıtımı garantisi vermez.

- Chrome için chrome.exe, Discord için Discord.exe, DiscordPTB.exe ve DiscordCanary.exe, Steam için steam.exe, steamwebhelper.exe ve steamservice.exe tanınır. Oyunlar ve bağımsız güncelleyiciler farklı işlemlerdir.
- Uygulama modu çalışırken Quantum Proxy kendi yerel PC reklam proxy’sini duraklatır ve durdurulduğunda önceki tercihine döner. Başka bir kurumsal proxy varsa uygulamanın yerine proxy işlemi görülebilir.
- OpenVPN bağlantısı ile uygulama modu birbirini dışlar. Hotspot Kill Switch ayrı olarak proxy istemcilerini korur. Uygulama modu bir VPN değildir. Bir hattın kesilmesi açık bağlantıları düşürebilir.
- Ayrı çalıştırılan [sing-box 1.14.12](https://github.com/SagerNet/sing-box/releases/tag/v1.14.12) kendi lisansı kapsamındadır. Kaynaktan çalıştırırken önce python tools/fetch_engine.py komutuyla resmi Windows paketini hazırlayın. Arşiv ve motor SHA-256 denetiminden geçer. Kurulum paketinde motor bulunur. OpenVPN programı ve kişisel sunucu profilleri dahil değildir.

### Proxy istemcileri

HTTP, CONNECT ve SOCKS5 TCP yanında IPv4 UDP ASSOCIATE desteklenir. UDP için istemcinin SOCKS5 UDP desteği gerekir. Standart telefon HTTP proxy ayarı UDP iletmez. UDP oturumu TCP kontrol bağlantısına ve istemci adresine bağlıdır. Parçalanmış SOCKS paketleri, yerel hedefler ve IPv6 UDP adresleri desteklenmez. Oturum başına en fazla 64 uzak akış açılır. Yanıt alınmayan akışlar 90 saniyede kapatılır.

**Proxy çıkışı** bölümü ayrı çalışır. Cihaz adresi, alan adı veya yerel proxy’ye ulaşan işlem adı için hat belirleyip kaydedin. VPN ve Kill Switch, fiziksel hat tercihinden önce gelir. Otomatik mod TCP bağlantı sürelerini, başarısızlıkları ve eşzamanlı bağlantı isteklerini kullanır. UDP aynı hedefe ait iletileri tek hatta tutar. Hatların tek bir indirmede hızlarını toplamaz.

### Görünüm ve tanılama

Genel Bakış son 60 hız örneğini ve günlük sayaçları gösterir. Cihazların sağ tık menüsü profil ve çıkış seçimini açar. Geçmiş ekranı 25 cihazı bir sayfada gösterir. Ayarlar içinde İngilizce menü önizlemesi bulunur. Ayrıntılı bölümler ve birçok hata mesajı henüz Türkçedir.

İsteğe bağlı dış kontrol ipify üzerinden dış IPv4 ve IPv6 adreslerini okur, sistem çözücüsüne example.com sorar. DNS sızıntısı kanıtı oluşturmaz. Tanılama raporuna IP adresleri dahil edilmez. Tanılama ekranında son 10 VPN denemesi ve yerel güncelleme dosyası için imza denetimi vardır. Sadece geçerli, aynı sertifika ile imzalanmış, daha yeni bir Quantum Proxy paketi kabul edilir. İmzasız önizleme güven zinciri kuramaz. Doğrulama dosyayı çalıştırmaz.

### Saklama ve testler

Proxy parolası mevcut Windows hesabına bağlı DPAPI ile kaydedilir. Eski ayarlar ilk açılışta taşınır. Eski ZIP yedekler geriye dönük temizlenmez. Yeni yedekler proxy kimliğini ve yerel yönlendirme tercihlerini içermez. Geri yükleme yerel kimliği korur ve önceki verileri tarihli bir ZIP dosyasına kaydeder. Bu dosya cihaz bilgileri içerebilir.

Python 3.12 ortamında bağımlılıkları güncellemek için `python -m pip install -r requirements.txt` kullanın. Yerel testler `python -B -m unittest discover -s tests`, geçici verilerle Edge arayüz testi `python -B tools/ui_smoke.py` ile çalışır. Dış bağlantı testi için PowerShell içinde `$env:QP_ONLINE_TESTS='1'` ayarlanır.

## 📖 Tanıtım

**Quantum Proxy**, Windows için geliştirilmiş açık kaynaklı bir **ağ aracıdır**. Bilgisayarınızda yerel bir
**HTTP ve SOCKS5 proxy sunucusu** çalıştırır; Windows Mobil Erişim Noktası (hotspot) üzerinden bağlanan
cihazların trafiğini yönetmenizi, **reklam ve izleyici alan adlarını engellemenizi**, **DNS önbelleği** ile
çözümleme hızını artırmanızı, **hız ve yerel rota kontrolleri** yapmanızı ve **OpenVPN** bağlantılarınızı tek
bir modern arayüzden yönetmenizi sağlar.

Arayüz, [pywebview](https://pywebview.flowrl.com/) ile yerel bir pencerede çalışan HTML/CSS/JS (`web/`)
uygulamasıdır; tüm veriler yalnızca sizin bilgisayarınızda tutulur.

> [!WARNING]
> ### ⚠️ Sorumluluk Reddi (Disclaimer)
>
> Bu yazılım **yalnızca eğitim amaçlı ve kendi kişisel ağınızı test etmek** için geliştirilmiştir.
>
> - Yazılımın kullanımından doğabilecek her türlü sonuçtan **kullanıcı sorumludur**; geliştirici(ler) hiçbir
>   doğrudan veya dolaylı zarardan sorumlu tutulamaz.
> - İnternet servis sağlayıcınızın (İSS), mobil operatörünüzün, VPN sağlayıcınızın veya diğer üçüncü taraf
>   hizmetlerin **kullanım şartlarına ve sözleşmelerine uymak tamamen kullanıcının sorumluluğundadır.**
> - Yazılımı yalnızca **sahibi olduğunuz veya açıkça yetkilendirildiğiniz** ağlarda ve cihazlarda kullanın.
>   Başkalarına ait trafiği izinsiz izlemek, yönlendirmek veya kısıtlamak yürürlükteki yasalara
>   (ör. 5651 sayılı Kanun, KVKK) aykırı olabilir.
> - Yazılım MIT Lisansı kapsamında **"OLDUĞU GİBİ"**, hiçbir garanti verilmeden sunulmaktadır.

---

## ✨ Özellikler

- 🌐 **HTTP / HTTPS (CONNECT) ve SOCKS5 proxy** — asenkron (`asyncio`) proxy motoru, isteğe bağlı kullanıcı adı/şifre doğrulaması
- 📶 **Hotspot entegrasyonu** — Windows Mobil Erişim Noktası alt ağını otomatik algılama, istemciler için statik IP önerisi
- 🛡️ **Reklam ve izleyici engelleme** — hazır engel listeleri, yerel adblock motoru, özel alan adı / beyaz liste yönetimi
- ⚡ **DNS önbelleği** — TTL tabanlı çözümleme önbelleği ile daha hızlı bağlantılar
- 📱 **Cihaz yönetimi** — bağlı cihazları listeleme, marka tahmini, cihaz engelleme, hız limiti ve kota tanımlama
- 📊 **Alan adı takibi ve istatistikler** — cihaz bazında trafik, alan adı istatistikleri, geçmiş
- 🚀 **Hız testi** — indirme/yükleme ve gecikme ölçümü
- 🔍 **Yerel ağ denetimi** — TTL, VPN bağdaştırıcısı ve IPv6 varsayılan rotası. Harici DNS veya IP çıkışını doğrulamaz.
- 🔐 **OpenVPN yönetimi** — `.ovpn` sunucu listesi, ülke bazlı akıllı bağlantı, sunucu puanlama, yönetici yetkili yardımcı servis
- 🧹 **Gizlilik odaklı** — kişisel veriler depoya girmez; `.ovpn` dosyaları yorum satırlarından arındırılır
- 🖥️ **Modern arayüz** — koyu/açık tema, sistem tepsisi, Windows koyu başlık çubuğu
- 📦 **Paketleme** — PyInstaller ile tek klasör uygulama ve Inno Setup kurulum sihirbazı betikleri

---

## 🗂️ Proje Yapısı

```text
quantum-proxy/
├── main.py                 # Giriş noktası: pywebview penceresi, tepsi simgesi, Win32 entegrasyonu
├── api.py                  # Arayüz ↔ Python köprüsü (QuantumAPI, {ok, mesaj, veri} sözleşmesi)
├── vpn_helper.py           # Yönetici yetkili OpenVPN yardımcı servisi (token korumalı)
├── chrome.py               # Windows 11 pencere çerçevesi: DWM koyu mod, başlık rengi, simge
├── requirements.txt        # Çalışma zamanı bağımlılıkları (pywebview, psutil)
├── kurulum.bat             # .venv oluşturur ve bağımlılıkları kurar
├── baslat.bat              # Uygulamayı başlatır
├── uygulama_yap.bat        # PyInstaller ile uygulama derler
├── installer_yap.bat       # Inno Setup kurulum paketi hazırlar
├── proxy_ikon.ico          # Uygulama simgesi
│
├── core/                   # Proxy motoru ve iş mantığı
│   ├── engine.py           #   Ana proxy motoru (başlat/durdur/yeniden bağla)
│   ├── http_proxy.py       #   HTTP/HTTPS proxy + PAC dosyası
│   ├── socks5_proxy.py     #   SOCKS5 proxy
│   ├── dns_cache.py        #   DNS önbelleği
│   ├── access.py           #   Erişim kontrolü, cihaz/alan adı engelleme
│   ├── local_adblock.py    #   Yerel reklam engelleme motoru
│   ├── adblock_listeleri.py / adblock_providers.py
│   ├── domain_tracker.py   #   Alan adı takibi
│   ├── stats.py / quota.py / limiter.py
│   ├── brand_guess.py      #   Cihaz marka tahmini
│   └── storage.py / backup.py
│
├── system/                 # Windows ve ağ entegrasyonu
│   ├── openvpn.py          #   OpenVPN süreç ve yönetim arayüzü
│   ├── vpn_store.py / vpn_smart.py / vpn_probe.py / vpn_perm.py
│   ├── speedtest.py        #   Hız testi
│   ├── leakcheck.py        #   Yerel ağ kontrolü
│   ├── netinfo.py          #   Ağ arayüzü ve hotspot bilgisi
│   ├── winproxy.py         #   Windows sistem proxy ayarları
│   ├── winint.py / shell.py
│
├── web/                    # Arayüz (HTML/CSS/JS)
│   ├── index.html
│   ├── css/                #   tokens, layout, components, theme2, light
│   ├── js/                 #   render_*.js sayfa modülleri, modal, toast
│   └── assets/             #   logo ve SVG ikonlar
│
├── tools/                  # Geliştirici araçları
│   ├── gizlilik_tara.py    #   Kişisel veri / gizli anahtar taraması
│   ├── sanitizasyon_ovpn.py#   .ovpn dosyalarını kişisel yorumlardan arındırma
│   ├── varlik_uret.py      #   Logo / ikon varlıkları üretimi (Pillow)
│   └── kisayol_olustur.py  #   Masaüstü kısayolu oluşturma
│
├── tests/                  # Birim testleri
├── installer/              # Kurulum yardımcıları (uninstall_launcher.cs)
└── legacy/
    └── ui_eski/            # Eski (Tkinter tabanlı) arayüz — arşiv, artık kullanılmıyor
```

> [!NOTE]
> `legacy/ui_eski/` klasörü, web tabanlı arayüze geçilmeden önceki eski masaüstü arayüzünü yalnızca referans
> amacıyla içerir. Uygulama tarafından içe aktarılmaz ve bakım yapılmaz.

---

## 🛠️ Kurulum (Windows)

### Gereksinimler

- Windows 10 / 11
- [Python 3.12](https://www.python.org/downloads/) (kurulumda **"Add Python to PATH"** seçeneğini işaretleyin)
- *(İsteğe bağlı)* VPN özellikleri için [OpenVPN](https://openvpn.net/community-downloads/) ve kendi VPN sağlayıcınızdan aldığınız `.ovpn` dosyaları

### Yöntem 1 — Otomatik kurulum (önerilen)

```bat
git clone https://github.com/Uzumahmet/quantum-proxy.git
cd quantum-proxy
kurulum.bat
```

`kurulum.bat`, proje klasöründe bir `.venv` sanal ortamı oluşturur ve `requirements.txt` içindeki bağımlılıkları kurar.

### Yöntem 2 — Elle kurulum

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

---

## ▶️ Çalıştırma

```bat
baslat.bat
```

veya sanal ortam etkinken:

```bat
python main.py
```

> [!TIP]
> Hotspot ve sistem proxy ayarları ile OpenVPN bağlantısı gibi bazı işlemler **yönetici yetkisi** gerektirebilir.
> Uygulama gerektiğinde yetki ister.

### OpenVPN sunucularını ekleme

Depoda hiçbir `.ovpn` dosyası veya VPN kimlik bilgisi **bulunmaz**. Kendi sağlayıcınızdan aldığınız dosyaları proje
kökünde `OpenVPN/<Ülke>/` klasörlerine yerleştirin (bu klasör `.gitignore` tarafından dışarıda bırakılır).
Kullanıcı adı/şifre arayüzdeki VPN ayarlarından girilir ve yalnızca yerel diskte saklanır.

---

## 🧪 Testleri Çalıştırma

```bat
pip install pytest
pytest tests/
```

Testler standart `unittest` uyumludur; pytest olmadan da çalıştırabilirsiniz:

```bat
python -m unittest discover -s tests -t .
```

---

## 🤝 Katkıda Bulunma

Katkılarınızı memnuniyetle karşılıyoruz! Pull request göndermeden önce:

1. Testlerin geçtiğinden emin olun (`pytest tests/`).
2. **Gizlilik taramasını çalıştırın** — depoya kişisel dosya, yerel kullanıcı yolu, özel anahtar/sertifika veya
   API anahtarı girmediğini doğrular:

   ```bat
   python tools/gizlilik_tara.py
   ```

3. Kurulum paketi hazırlıyorsanız `.ovpn` dosyalarını önce arındırın:

   ```bat
   python tools/sanitizasyon_ovpn.py OpenVPN dist\sahne\OpenVPN_default
   python tools/gizlilik_tara.py dist\sahne
   ```

> [!CAUTION]
> `settings.json`, `auth.txt`, `helper_token.txt`, `vpn/`, `OpenVPN/` gibi çalışma zamanı dosyaları kişisel veri
> içerir ve **asla** commit edilmemelidir. Bunlar `.gitignore` ile dışarıda bırakılmıştır.

---

## 📄 Lisans

Bu proje **MIT Lisansı** ile lisanslanmıştır. Ayrıntılar için [LICENSE](LICENSE) dosyasına bakın.

Copyright © 2026 [Uzumahmet](https://github.com/Uzumahmet)
