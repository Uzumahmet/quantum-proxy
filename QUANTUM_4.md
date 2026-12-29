# Quantum Proxy 4.2.0 • Windows önizlemesi

Genel Bakış ekranındaki **Proxy başlat** doğrudan Wi-Fi oturum hizmetini çalıştırır. Etkin nokta kapalıysa Windows ayarları açılır. 90 saniye içinde etkin noktayı açarsanız işlem sürer. Beklemeyi aynı düğmeden iptal edebilirsiniz. Manuel HTTP ve SOCKS5 başlatma tercihiniz korunur.

## İlk çalıştırma

- Kurulumdan önce açık sürümü kapatın. 4.1 aynı uygulama kimliğini ve Windows kullanıcısının mevcut veri klasörünü kullanır. İki sürümü aynı anda çalıştırmayın.
- Genel Bakış’taki grafik Wi-Fi ve Ethernet sayaçlarını gösterir. Yerel ağ trafiği dahildir. Proxy hızı ve proxy kullanım geçmişi yalnızca manuel proxy üzerinden geçen trafiği sayar.
- Bu bilgisayar ve Bağlı cihazlar bölümlerindeki reklam filtreleri ayrıdır. İlk geçişte yerel tercihler eski ayarlardan kopyalanır. Bilgisayar filtresi Windows proxy ayarlarına uyan uygulamalarda çalışır. Uygulama yönlendirmesi açıkken duraklar. Portal tarafındaki DNS filtresi yalnızca bu DNS hizmetine ulaşan sorgulara uygulanır.
- Bağlantı Yönetimi’nde çalışan bir programı veya .exe dosyasını seçip Wi-Fi ya da Ethernet atayın. Kaydetme işlemi yönlendirmeyi başlatmaz. Yönlendirmeyi başlattıktan sonra yeni TCP ve UDP bağlantıları seçilen hattı kullanır. Seçim aynı işlem adına sahip uygulamaları kapsar. Alt işlemleri ayrı ekleyin.
- Proxy bölümünde manuel HTTP ve SOCKS5 hizmeti varsayılan olarak portal onayına bağlıdır. Portal durduğunda manuel proxy kapanır. Bağımsız kullanım ve portlar için Ayarlar → Bağlantı → Proxy portları bölümüne bakın.
- Ayarlar → Bağlantı → Ağ altında tek bağlantılı hız testi seçilebilir. Bu yöntem çoklu bağlantıdan daha düşük sonuç verebilir.

## Proxy

1. Windows mobil etkin noktasını güçlü bir Wi-Fi parolası ile açın. Yalnızca kendi yönettiğiniz ve paylaşım izniniz olan ağı kullanın. Portal Windows Wi-Fi Direct üzerinde 192.168.137.1/24 ve IPv4 gerektirir.
2. Kalıcı hesaplar için Ayarlar → Bağlantı → Portal ve HTTPS bölümünden HTTPS ayarlarını kaydedin. Alan adının sertifikada bulunması, sertifika zincirinin telefonda güvenilir olması ve PEM anahtarının yalnızca yetkili kullanıcı tarafından okunabilmesi gerekir. Uygulama özel anahtarın dosya yolunu saklar. Alternatif olarak Portal ve HTTPS bölümünde DuckDNS ile Let’s Encrypt başvurusu yapılabilir. Sertifika uyarılarını geçmeyin.
3. HTTPS yapılandırılmadığında sadece tek kullanımlık davet kodu sunulur. HTTP sayfasına kalıcı şifre girmeyin. Kod 10 dakika, onay isteği 5 dakika geçerlidir.
4. Proxy’yi başlatıp Windows yönetici iznini verin. Durum Açık olduktan sonra Wi-Fi bilgilerini paylaşın. Telefonda ağ oturum bildirimini açın. Bildirim görünmezse QR kodu okutun veya portalda gösterilen adresi açın. Özel DNS ve bazı cihazların bağlantı denetimleri otomatik bildirimi engelleyebilir.
5. Üyelik modunda kayıt isteğini Kullanıcı Yönetimi’nden onaylayın. E-posta doğrulama hizmeti yoktur. Adresi kullanıcı bildirir. Başlangıç sınırı hesap başına iki kayıtlı cihazdır. Çevrimdışı cihazlar da sayılır. Aynı Wi-Fi cihaz adresiyle yeniden bağlantıda izin hatırlanır. Özel MAC değişirse tekrar giriş gerekir. MAC adresi tek başına güvenilir bir kimlik kanıtı değildir.
6. Hız, kota ve hat tercihleri manuel proxy trafiğine uygulanır. Hat tercihi için proxy yönlendirmesi açık olmalıdır. Erişim saatleri ve hesap askıya alma portalda da geçerlidir. Windows paylaşımı kendi çıkışını kullanır. VPN'in telefona uygulandığını varsaymayın.
7. Paylaşımı sona erdirirken önce Windows mobil etkin noktasını kapatın. Uygulama veya yardımcı süreç kapanırsa geçici filtreler kalkar ve Windows paylaşımı onaysız sürebilir.

## Veriler ve sürüm sınırları

Hesaplar ve HTTPS yapılandırması Windows hesabına bağlı portal.dat içinde saklanır. Şifreler tuzlu scrypt özeti olarak tutulur. Bu dosya standart ayar yedeğine dahil değildir. KVKK ve sözleşme metinleri taslaktır. Gerçek kullanım öncesinde işletmeci bilgilerini, saklama sürelerini, aktarım koşullarını ve hukuki dayanağı gözden geçirin.

Fiziksel Android ve iPhone üzerinde otomatik bildirim, bağlantı öncesi internet engeli, aynı cihazla yeniden bağlanma, VPN çıkışı ve Windows yeniden başlatma sonrası davranış ayrıca doğrulanmalıdır. Bu önizlemeyi doğrulanmış bir ağ güvenlik sınırı olarak kullanmayın.

## DuckDNS üzerinden HTTPS

1. Hesabınıza eklediğiniz tam DuckDNS adını kontrol edin. Alan adını yalnızca bu portal için ayırın. DNS doğrulaması aynı alt alan adındaki TXT kayıtlarını kullanır.
2. Portal kapalıyken Portal ve HTTPS bölümünde token, ağ sorumlusu ve iletişim e-postasını girin. Son iki alan telefonlardaki aydınlatma metninde görünür. Token paylaşmayın. Sözleşmeyi inceleyin ve kabul ediyorsanız başvuruyu başlatın.
3. İşlem DuckDNS TXT kaydını günceller, DNS doğrulamasını bekler ve sertifikayı yükler. Modemden port açılmaz. Yerel portal DNS hizmeti telefondaki alan adını hotspot adresine çözer. Özel DNS bu işlemi engelleyebilir.
4. Uygulama açıkken isteğe bağlı yenileme altı saatte bir kontrol edilir ve sertifika süresinin son üçte birinde başlar. Token bu özellik açıksa şifrelenerek saklanır. Yarım kalmış işlemlerde geçici doğrulama verileri temizleme tamamlanana kadar korunur.
5. Doğrulama başarısız olursa sertifikayı tekrar istemeden önce durumu kontrol edin. Yeniden denemeler sertifika otoritesinin başvuru sınırlarına tabidir. Sözleşme sürümü değiştiğinde otomatik işlem durur.

## Android bağlantı denetimi

Telefonun Wi-Fi proxy ayarını Yok olarak bırakın. Proxy açıkken ağı tekrar bağlayın. Portal sekmesinde yalnızca toplam DNS kontrolü, oturum yönlendirmesi ve portal isteği sayıları gösterilir. Android bildirimi çıkmazsa aynı ekranda gösterilen HTTPS adresini telefon tarayıcısından açın. Sertifika uyarısını geçmeyin.

HTTPS ile yapılandırılan portal /capport yolunda oturum durumunu sunar. Bu adresin DHCP seçeneği 114 ile ilanı için uyumlu ağ altyapısı gerekir. Windows mobil etkin noktası üzerinde bu seçenek otomatik olarak eklenmez.
