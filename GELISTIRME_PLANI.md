# Quantum Proxy geliştirme planı

## 3.2.0 kurulu sürümde iki hat testi

- 3.0.0 ve VPN yardımcısı kapatıldı. 3.2.0 kullanıcı bazında kuruldu. Kurulum, dosya eşleştirmesi ve kurulu kopyanın öz testi başarılı. Eski sürüm kaldırılmadı.
- Kurulu 3.2.0 yardımcısı ve gerçek Chrome ile Steam kullanıldı. Chrome boş profil ile, proxy ayarı verilmeden çalıştı. Steam istemcisi ve mağaza trafiği denendi. Ölçümlerde uygulamaların uzak TCP uçları, motorun aynı uçlara açtığı fiziksel kaynak adresli bağlantılar ve hat sayaçları karşılaştırıldı.
- Chrome → Ethernet 2 ve Steam → Wi-Fi için 7 eşzamanlı örnek, ters seçimde 10 eşzamanlı örnek alındı. Bunlar veri aktarım hızı veya tek akışta hız birleştirme ölçümü değildir.
- Test yönlendirmesi ve geçici adaptör kapatıldı. İki fiziksel rota da etkin kaldı. Kurulu 3.2.0 ana penceresi açıldı. Discord, oyun süreçleri ve telefon trafiği bu doğrulamaya dahil değil.

## 3.2.0 önceki doğrulama kaydı

- Wi-Fi ve Ethernet 2 gerçek fiziksel adaptör olarak algılandı. İki hattan ayrı ayrı HTTPS ve UDP DNS yanıtı alındı. Bu, iki hattın bağımsız abonelikler olduğunu tek başına ispatlamaz.
- Windows işlem eşleştirmesi ve iki ayrı fiziksel hatta TCP/UDP çıkışı için test süreci kullanıldı. Yönetici izinli sanal adaptör testi yalnızca 1.0.0.1/32 rotasını kapsadı. Test sonunda geçici adaptör ve motor kapandı.
- Eski Quantum Proxy PAC ayarı aktifken gerçek Chrome trafiği varsayılan çıkışta görüldü. Ayrı boş profilde mevcut PAC etkisi kaldırılınca aynı test Ethernet 2 üzerinden doğrulandı. Yeni uygulama modu kendi yerel PAC filtresini duraklatır. Chrome ve Steam için sonraki kurulum testi yukarıda kayıtlıdır. Discord ve fiziksel telefonla eşzamanlı kullanım açık testlerdir.
- Trafik motoru ve arayüz dosyalarının dahil edildiği Windows derlemesi öz testi ve paket gizlilik taramasını geçti. Edge kontrolü 1000×680 ile 1180×760, ikinci boyutta ayrıca %125 ve %150 ölçeklendirmeyi, menü dilini ve sayfalamayı kapsıyor.
- Dış IP testi IPv4 ve DNS yanıtı aldı. IPv6 sonucu doğrulanamadı. VPN kalite geçmişi, imza denetimi, İngilizce menü önizlemesi ve API ayrıştırması eklendi. İmzalı dağıtım için uygun yayıncı sertifikası bulunmuyor.
- Geçici sayaçlarla 30 çağrı ölçümünde boş durumda 8047 bayt, 0,28 ms/çağrı ve 36 MiB RSS görüldü. 100 sentetik cihazda 212352 bayt, 9,97 ms/çağrı, 7,29 ms CPU/çağrı ve 44,8 MiB RSS ölçüldü. Bunlar arayüz köprüsü ölçümüdür.

Her adımda ilgili kodu, testleri ve kullanıcı belgelerini birlikte güncelle. Kabul koşulları doğrulanınca kutuyu işaretle. Gerçek donanım gerektiren ve denenemeyen senaryoları ayrıca kaydet.

## 1. Test izolasyonu ve parola koruması

- [x] Gerçek OpenVPN süreçlerini kapatan test çağrılarını taklit et. Cihaz testlerini bağımsız çalıştır. İnternet gerektiren testleri yerel testlerden ayır.
- [x] Proxy parolasını Windows korumalı depolamaya taşı. Eski kaydı ancak yeni kayıt doğrulandıktan sonra kaldır. Parolayı düzenli durum yanıtlarından ve ZIP yedeklerinden çıkar. Eski yedeklerden açık parola geri yükleme.
- [x] Yedek sürümünü ve veri şemalarını doğrula. Önizleme, geri yükleme öncesi yedek ve hata halinde geri alma ekle.

**Kabul ölçütü** — Örnek parola ayar dosyasında, ZIP’te ve durum yanıtında bulunmuyor. Yeniden başlatma sonrası doğrulama çalışıyor. Yarım kalan geri yüklemede önceki veriler korunuyor.

## 2. Genel Bakış ve yeni menü

- [x] Açılış sayfasını Genel Bakış yap. Mevcut işlevleri, kısayolları ve ayarları koru.

| Grup | Sayfalar |
| --- | --- |
| Genel | Genel Bakış · Cihazlar · İnternet Yönetimi |
| Koruma | VPN · Reklam Engelleme · Erişim Kuralları |
| Analiz | Alan Adları · Geçmiş · Hız Testi |
| Sistem | Tanılama · Ayarlar |

- [x] Engellenenler ekranını Erişim Kuralları altında erişilebilir tut. Kurulum rehberini ve ağ kontrollerini Tanılama ile ilişkilendir.
- [x] Üstte proxy, VPN ve hotspot durumlarını ve başlatma eylemlerini göster. Altına indirme, yükleme, bağlı cihaz sayısı, canlı trafik grafiği, günlük kullanım ve engelleme sayısı ekle. Oturum ve gün toplamlarını ayır.
- [x] Bağlantı kopunca eski değerleri canlı gösterme. Boş, yükleniyor ve hata durumlarını tasarla. Açılış beklemesini kısalt, hataları görünür tut.
- [x] Daraltılabilir menü, kompakt görünüm, sistem teması, vurgu rengi ve azaltılmış hareket seçeneklerini ekle.
- [x] Cihaz kartlarını ve ilk kurulumu iyileştir.

**Kabul ölçütü** — Tüm eski işlemlere yeni menüden ulaşılabiliyor. Açık ve koyu temalarda, 1000×680 ve 1180×760 pencerelerde, %100, %125 ve %150 ölçeklerde temel eylemler erişilebilir. Grafikler gerçek sayaçlarla uyuşuyor.

## 3. Tanılama ve bağlantı kalitesi

- [x] Mevcut TTL ve rota kontrolünü doğru adlandır. Başarısız ölçümü ve son başarılı kontrol zamanını göster. README’yi eşleştir.
- [x] İsteğe bağlı dış IP, DNS ve IPv6 kontrolleri için kullanılan hizmetleri ve gönderilen bilgileri açıkla. Sonucu doğrulanamadı durumunu destekle.
- [x] VPN bağlantı kalitesi geçmişi ve anlaşılır hata önerileri ekle.

**Kabul ölçütü** — Kullanıcı yerel gözlem ile dış ölçümü ayırt edebiliyor. Başarısız kontrol başarılı görünmüyor.

## 4. Performans ve bakım

- [x] Periyodik sorguların çakışmasını engelle. Görünür sayfayı güncelle ve arka planda sorguları seyrekleştir.
- [x] Boşta ve yük altında CPU, RAM ve durum yanıtı boyutunu ölç. Uzun listeleri sayfala.
- [ ] JavaScript köprüsünü koruyarak api.py görevlerini modüllere ayır. Windows otomatik testleri ve uzun süreli bağlantı testleri ekle.

**Kabul ölçütü** — Aynı yükte önceki ve sonraki ölçümler kayıtlı. Arka planda gizli sayfalar sürekli çizilmiyor. Köprü sözleşmesi testleri geçiyor.

## 5. İnternet Yönetimi ve işlem bazlı yönlendirme

Wi-Fi okul ağına, Ethernet sınırsız mobil internete bağlı. Her iki hat da otomatik seçimde eşit aday. Hat seçimini kota yerine erişilebilirlik, gecikme ve yük belirlesin. Mobil hat için kota, tasarruf modu ve limit uyarıları bu sürümün kapsamı dışında. Mevcut cihaz kotalarını koru.

### 5.1. Proxy’ye bağlı telefon ve tabletler

- [x] Sunucu gerektirmeyen işlem kurallarını yük dağıtımından bağımsız çalıştır. Kullanıcı hedef alan adı veya cihaz için Wi-Fi, Ethernet ya da Otomatik seçebilsin. Belirli hat seçildiyse o hat kesildiğinde izin olmadan diğerine geçme.
- [x] Telefon ve tablette yalnızca proxy üzerinden geçen trafiği yönet. Uzak uygulama adını tahmin etme. Hedef alan adı görünmediğinde cihaz kuralına dön.

### 5.2. Windows uygulamaları

- [x] Kullanıcının son tercihine göre yerel proxy portu girmeden çalışan işlem bazlı mod ekle.
- [x] Windows uygulama seçimlerini, TCP ve UDP motorunu, UAC yardımcı sürecini ve SOCKS5 UDP aktarımını ekle.
- [ ] Tam masaüstü oturumunda uygulama kapanırken PAC geri dönüşünü doğrula.
- [x] Chrome ve Steam için gerçek çıkış hatlarını iki yönde test et.
- [ ] Discord ile canlı test yap.

### 5.3. Ortak hat seçimi ve yük dengeleme

- [x] denge_yamasi içindeki kaynak IP seçimi ve sırayla deneme mantığını kullan. denge.txt yerine arayüz ayarı, IP sayısı yerine farklı adaptör kimlikleri, tek rota kontrolü yerine VPN durumu kullan. DNS önbelleğini koru ve tüm denemelere ortak süre sınırı koy.

- [ ] Öncelik sırası VPN ve erişim kısıtları, açık uygulama profili, hedef alan adı, cihaz, genel tercih olsun. Kurala uyan bağlantıda hangi hattın neden seçildiğini göster. Aynı kuralları HTTP, CONNECT ve SOCKS5 için test et.

- [x] Otomatik seçimi, sabit hattı, bağlantı gecikmesine göre sıralamayı ve yeniden denemeyi simülasyonla test et.
- [ ] Önce iki bağımsız internet çıkışını ve hotspot ile eşzamanlı çalışmayı doğrula. Genel Bakış’ta hatların erişim durumunu, kullanımını ve seçili modu göster.
- [ ] Yönlendirme kapalıyken Windows tercihlerini koru. Otomatik modda hat kesilince yeni bağlantıları çalışan hatta geçir. Sabit hat kurallarını koru.
- [ ] Sonra cihaz veya oturum bazlı ağırlıklı yük dağıtımını dene. Hem DNS önbelleği isabetinde hem normal bağlantı yolunda aynı çıkış politikasını uygula.
- [ ] VPN ve Kill Switch kuralları öncelikli olsun. VPN üzerinden çıkış doğrulanamıyorsa fiziksel hatlara doğrudan geçişi engelle.
- [x] Ek sunucu gerektiren tek akış birleştirmesini şimdilik kapsam dışında tut. Bağımsız bağlantıları iki hatta dağıtan modu açıkça yük dengeleme olarak adlandır.

**Kabul ölçütü** — Bir telefon ve bir Windows uygulaması aynı anda farklı hatlardan çıkabiliyor. Hat seçimleri ters çevrildiğinde yeni bağlantılar doğru hattı kullanıyor. Tek hat, paralel trafik, hat kaybı, geri dönüş ve VPN kesintisi denenmiş. Mevcut bağlantı kopmaları ve toplam hız ölçümleri kaydedilmiş.

## 6. Cihazlar ve raporlar

- [x] Standart, Misafir, Tasarruf, Televizyon ve Özel profillerini mevcut kota, hız, zamanlama ve engel kurallarıyla birleştir.
- [x] Yeni cihaz bildirimleri, bildirim merkezi, günlük ve aylık raporlar, veri saklama ve silme seçenekleri ekle.

**Kabul ölçütü** — Profil değişiklikleri yeniden başlatma sonrasında korunuyor. Gün ve ay geçişinde raporlar doğru hesaplanıyor.

## 7. Dağıtım

- [x] 3.1.0 önizleme kurulum paketini derle, gizlilik taramasını çalıştır ve kişisel verileri içermeyen destek raporu ekle.
- [x] Yerel imza denetimi ve Türkçe/İngilizce menü seçimi ekle.
- [ ] Yayıncı imzası, otomatik dağıtım kanalı ve kalan İngilizce çevirileri tamamla.
- [ ] Windows 10 ve 11 üzerinde temiz kurulum, yükseltme ve kaldırmayı dene. Ekran görüntülerini ve belgeleri yenile. Kullanılmayan eski arayüzü bağımlılık kontrolünden sonra arşivle.

**Kabul ölçütü** — Geçersiz imzalı paket reddediliyor. Yükseltme kullanıcı verilerini koruyor. Tanılama paketinde parola veya jeton bulunmuyor.
