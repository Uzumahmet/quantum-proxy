<div align="center">

<img src="web/assets/logo_256.png" alt="Quantum Proxy logosu" width="128">

# Quantum Proxy

**Yerel Proxy, Reklam Engelleme ve OpenVPN Yönetim Aracı**

![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6)
![Python](https://img.shields.io/badge/python-3.12-3776AB)
![License](https://img.shields.io/badge/license-MIT-green)

</div>

---

## Quantum Proxy 4.2.0 r4

**[Windows x64 kurulum paketini indir](https://github.com/Uzumahmet/quantum-proxy/releases/download/v4.2.0-r4/QuantumProxy_4.2.0_Setup_r4.exe)** · [Sürüm notları](https://github.com/Uzumahmet/quantum-proxy/releases/tag/v4.2.0-r4) · [Geçmiş sürümler](https://github.com/Uzumahmet/quantum-proxy/releases)

**Cihazlarım** sayfasında hesabınıza bağlı cihazları görebilir ve şifrenizi doğrulayarak diğer cihazların erişimini kaldırabilirsiniz. Windows giriş sayfasını otomatik açmazsa bağlı cihazın tarayıcısında [yerel ağ geçidini](http://192.168.137.1/) açın. Şifrenizi yalnızca geçerli sertifikaya sahip HTTPS giriş sayfasında girin.

![Quantum Proxy 4.2.0 VPN haritası, örnek sunucularla koyu tema](docs/vpn-4.2.png)

### İlk kullanım

- **Bu bilgisayar** bölümünde Bağlantı Yönetimi’ni açın. Çalışan bir uygulamayı veya bir .exe dosyasını seçin. Wi-Fi ya da Ethernet atayın ve yönlendirmeyi başlatın. Yönetici onayından sonra yeni TCP ve UDP bağlantıları seçtiğiniz hattı kullanır. Uygulama adıyla eşleşen tüm işlemler etkilenir. İki hattı aynı anda farklı uygulamalar için kullanabilirsiniz. Tek bir bağlantının hızı iki hattın toplamı olmaz.
- **Genel Bakış → Proxy başlat** telefonların Wi-Fi ile oturum açmasını başlatır. Etkin nokta kapalıysa Windows ayarlarını açar ve 90 saniye bekler. Windows yönetici iznini verip Proxy durumunu kontrol edin. Paylaşımı bitirirken önce etkin noktayı kapatın. HTTP ve SOCKS5 seçenekleri Proxy sayfasındaki Manuel proxy bölümündedir.
- **Reklam Engelleyici** bu bilgisayarda Windows proxy ayarlarını kullanan uygulamaları filtreler. Uygulama yönlendirmesi sırasında yerel filtre duraklar. Bağlı cihazların filtresi ayrı yönetilir.
- **VPN** haritasındaki işaretler örnek rota noktalarıdır. Kullanılabilir sunucular kendi OpenVPN profillerinize bağlıdır. VPN ayarlarında bağlantı, sunucu arama, güvenlik ve hesap bölümleri bulunur. VPN ile fiziksel uygulama yönlendirmesi birlikte kullanılamaz.

[Telefon girişi, HTTPS ve ağ paylaşımı rehberi](QUANTUM_4.md) · [Harita verisi, Natural Earth 1:50m](https://www.naturalearthdata.com/) (kamu malı)

Haritayı yeniden üretmek için Natural Earth [ülke sınırlarını](https://github.com/nvkelso/natural-earth-vector/blob/master/geojson/ne_50m_admin_0_countries.geojson) build/ne50.json olarak kaydedin. Shapely 2.1 yüklü geliştirme ortamında python tools/build_map.py komutunu çalıştırın. Uygulama haritayı çevrimdışı kullanır.

3.1.0–4.0.3 arşiv etiketleri yalnızca yükleyici bilgisi ve SHA-256 özeti içerir. O sürümler için Releases bölümündeki .exe dosyasını kullanın. 4.1.0 ve sonraki sürümlerin kaynak kodu da etiketlidir.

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

## 🛠️ Kaynaktan kurulum (Windows)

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
