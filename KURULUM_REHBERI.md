# Dion Jarvis — Sıfırdan Adım Adım Kurulum Rehberi (`v0.16.0-beta`)

Hiç teknik bilgin olmasa bile bu sırayı takip ederek hem PC hem Android telefonunu **harici hiçbir ek program veya dosya transferi olmadan** 2 dakikada bağlayabilirsin.
Açık kaynak GitHub deposu ve güncel sürümler: https://github.com/Diony-source/dion-jarvis/releases

---

## 0. Neler Lazım?
- **1 adet Windows PC** (bu klasör masaüstünde hazır).
- **1 adet Android telefon** (Redmi Note 13 HyperOS / Redmi Note 11 Pro MIUI veya herhangi bir Android).
- **1 adet Google hesabı** (yalnızca ücretsiz Gemini anahtarı için). Tailscale veya ek VPN gerekmez.

---

## 1. Ücretsiz Gemini Anahtarını Al (2 Dakika)
1. Tarayıcıdan şuraya git: https://aistudio.google.com/apikey
2. Google hesabınla giriş yap → sağ üstte **Create API key** butonuna bas → çıkan anahtarı **Copy** ile kopyala.

---

## 2. PC Kurulumu (Yüzen JARVIS Küresi)
1. [JARVIS_PC_BASLAT.bat](file:///c:/Users/Diony/Desktop/dion-jarvis/JARVIS_PC_BASLAT.bat) dosyasına çift tıkla.
2. Siyah pencere kapanır ve ekranının sağ altında mavi **JARVIS Küresi** açılır (sürükleyip istediğin yere koyabilirsin).
3. **Konuşma yolları:**
   - **"Jarvis"** veya **"Hey Jarvis"** de: kendiliğinden dinlemeye geçer.
   - **`Ctrl + Alt` basılı tut → konuş → bırak:** Anında ekranını görüp sesli cevap verir (Jarvis konuşurken basarsan sözünü keser).
   - **`Ctrl + Shift`** (veya küreye çift tık): Hızlı yazma kutusunu açar.
4. Küreye **sağ tıkla → Web Kontrol Panelini Aç** (`http://127.0.0.1:8765`).
5. 1. adımda kopyaladığın **Gemini API Anahtarı**nı yapıştır ve **Kaydet**'e bas.
6. Mikrofon seçimi için küreye **sağ tıkla → Mikrofon Seç** üzerinden kullandığın mikrofonu seç (ör. `Logitech Webcam C925e` veya kulaklık).

---

## 3. Telefon + PC Eşleştirme (TeamViewer / AnyDesk Mantığı — Ek Program Yok)
1. PC'de yüzen **JARVIS Küresi**ne sağ tıkla → **"Telefon Eşleştir: ID ... • Şifre ..."** satırını gör (veya tıklayıp panoya kopyala).
2. Telefonda **Jarvis** uygulamasını aç → alt menüden **Kurulum** sekmesine gir → **Hızlı PC Eşleştirme** kartına gel.
3. Aynı Wi-Fi'daysan **Wi-Fi'da Bul**'a bas (ID otomatik gelir), veya dışarıdaysan 9 haneli **Jarvis ID** + 6 haneli **Şifre**yi yazıp **Tek Tuşla Eşleştir**'e bas.
4. Gemini API anahtarın, kullanıcı adın ve şifreli köprü bilgileri iki cihaz arasında otomatik eşitlenir; evde Wi-Fi'dan, dışarıda 4.5G'den **uçtan uca şifreli** çalışmaya başlar. İstersen **Komuta** sekmesindeki **PC Ekranına Göz At (İsteğe Bağlı)** kartını açıp bilgisayar ekranını da anlık görebilirsin.

---

## 4. Telefona Kurulum (İki Yoldan Birini Seç)

### 4A. KOLAY YOL — USB Kablo ile Tek Tık (Önerilen, "Kısıtlanmış Ayar" Çıkmaz)
Bu yol uygulamayı kurar, Play Protect ve "Kısıtlanmış ayar" engelini aşar, neredeyse tüm izinleri kendi verir:

1. **Telefonda Geliştirici Seçeneklerini Aç (1 kere yapılır):**
   - **Ayarlar → Telefon hakkında** gir.
   - **OS sürümü** (HyperOS) veya **MIUI sürümü** yazısına art arda **7 kez** dokun ("Artık geliştiricisiniz" yazar).
   - **Ayarlar → Ek ayarlar → Geliştirici seçenekleri** menüsüne gir ve şu 3 ayarı aç:
     1. **USB hata ayıklama** → Açık
     2. **USB üzerinden yükle** → Açık *(Xiaomi bu adımda SIM kart ve Mi hesabı girişi isteyebilir)*
     3. **USB hata ayıklama (Güvenlik ayarları)** → Açık
2. PC'de [JARVIS_PC_BASLAT.bat](file:///c:/Users/Diony/Desktop/dion-jarvis/JARVIS_PC_BASLAT.bat) açık olsun.
3. Telefonu USB kablo ile PC'ye bağla; telefon ekranında çıkan **"USB hata ayıklamaya izin ver"** uyarısında **İzin ver**'e dokun.
4. PC'de [TELEFON_USB_KURULUM.bat](file:///c:/Users/Diony/Desktop/dion-jarvis/TELEFON_USB_KURULUM.bat) dosyasına çift tıkla; işlem bitince telefonunda Jarvis otomatik açılır ve ayar dosyan `İndirilenler` klasörüne atılmış olur.

---

### 4B. KABLOSUZ YOL — USB Olmadan Telefona Kurulum
1. [Jarvis-beta.apk](file:///c:/Users/Diony/Desktop/dion-jarvis/Jarvis-beta.apk) (`v0.12.0-beta`) dosyasını WhatsApp (kendine mesaj) veya USB ile telefona atıp dokunarak kur.
2. **Play Protect uyarısı çıkarsa:** **Daha fazla ayrıntı → Yine de yükle** de. Çıkmazsa: **Play Store → Profil → Play Protect → Ayarlar (dişli) → Uygulamaları tara** geçici kapatıp kur, sonra tekrar aç.
3. Jarvis'i ilk açtığında çıkan mikrofon, arama, rehber, bildirim izinlerine sırayla **İzin ver** de; **Kurulum Sihirbazı** seni eksik izinlere götürecektir.
4. **Bildirim Erişimi veya Hoparlör Asistanı'nda "Kısıtlanmış ayar" derse:**
   *(Redmi Note 13 HyperOS & Redmi Note 11 Pro MIUI 14 ikisinde de aynı yerdedir)*
   1. Önce açmaya çalıştığın sayfada Jarvis düğmesine **1 kez** dokun ("Kısıtlanmış ayar" uyarısı görünsün).
   2. Geri gelip sihirbazda/kartta **Uygulama Bilgisi** butonuna bas *(veya **Ayarlar → Uygulamalar → Jarvis**)*.
   3. Ekranın **sağ üst köşesindeki `⋮` (üç nokta)** simgesine dokun → **Kısıtlanmış ayarlara izin ver** de.
   4. Tekrar Jarvis → **İzinler** sekmesinden **WhatsApp Bildirim Okuyucu** ve **Hoparlör Asistanı** anahtarlarını aç.

---

## 5. PC Beyin Köprüsü'nü Bağlama (Telefon + PC Tek Beyin)
1. PC'de küreye sağ tık → **Web Kontrol Panelini Aç** → **"Telefon Dosyası İndir"** butonuna bas (`jarvis-config.json` iner; 4A USB yolunu kullandıysan bu dosya telefonunun **İndirilenler** klasörüne zaten otomatik kopyalandı).
2. Kablosuz yoldaysan `jarvis-config.json` dosyasını WhatsApp'ta kendine atıp telefona indir.
3. Telefonda Jarvis uygulamasını aç → alt menüden **Kurulum** sekmesine gir.
4. **Dosyadan İçe Aktar** butonuna bas → İndirilenler'den `jarvis-config.json` dosyasını seç.
5. `Komuta` sekmesinde **PC Bağlı** rozeti yeşil yandığında telefonun ve PC'n artık ortak hafıza ve komutla tek beyin gibi çalışır.

---

## 6. Otomatik Uygulama İçi Güncelleme (OTA) ve Sorun Giderme
- **Telefonda Otomatik Güncelleme:** `v0.13.0-beta` kurulduktan sonra Jarvis açıldığında hem PC köprüsünü (`http://<pc-ip>:8765/api/apk/latest`) hem de GitHub Releases (`Diony-source/dion-jarvis`) sayfasını kendisi kontrol eder; yeni sürüm varsa **"Hemen Güncelle"** penceresi çıkarır (istersen **Kurulum → Güncellemeleri Kontrol Et** butonuna basabilirsin).
- **PC Bağlı yeşil yanmıyorsa:** PC'de Jarvis'in açık olduğundan, aynı Wi-Fi'da olduğundan veya dışarıdaysan her iki cihazda Tailscale'in **Connected** göründüğünden emin ol. Sonra **Kurulum → PC Bağlantısını Kaydet & Bağlan** butonuna bas.
- **PC mikrofondan ses almıyorsa:** Küreye sağ tık → **Mikrofon Seç** listesinden doğru mikrofonu seç.
- **PC tarafında hata detayı görmek istersen:** [jarvis.log](file:///c:/Users/Diony/Desktop/dion-jarvis/pc-core/data/jarvis.log) dosyasına bakabilir veya canlı konsol için [JARVIS_PC_HATA_AYIKLAMA.bat](file:///c:/Users/Diony/Desktop/dion-jarvis/JARVIS_PC_HATA_AYIKLAMA.bat) çalıştırabilirsin.

---

## 7. Arkadaş Paylaşımı & Güvenlik Kalkanı
- **Arkadaşın kullanacaksa:** Kendi PC'ni paylaşmak istemiyorsan ona sadece [Jarvis-beta.apk](file:///c:/Users/Diony/Desktop/dion-jarvis/Jarvis-beta.apk) + [jarvis-kurulum-ornegi.json](file:///c:/Users/Diony/Desktop/dion-jarvis/jarvis-kurulum-ornegi.json) at; kendi Gemini anahtarını girip kullanır.
- **Güvenlik:** PC'de `C:\Windows\System32`, `Program Files`, disk formatlama ve `HKLM` kayıt defteri işlemleri **kesin engellidir**; PC kapatma ve PowerShell gibi kritik komutlar ise mutlaka senin **Onayla** demeni bekler.
