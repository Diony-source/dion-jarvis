# Dion Jarvis — PC + Android Birleşik Kurulum Rehberi

## 1. PC Tarafı (Masaüstü Yüzen JARVIS Küresi + Ortak Hafıza)
1. **Tailscale (Dışarıdan/Arabadan PC'ye Bağlanmak İçin):** Başlat menüsünden **Tailscale**'i aç ve Google/Microsoft hesabınla giriş yap.
2. **PC Jarvis'i Başlat:** [JARVIS_PC_BASLAT.bat](file:///c:/Users/Diony/Desktop/dion-jarvis/JARVIS_PC_BASLAT.bat) dosyasına çift tıkla. Sağ altta yüzen ışıklı **JARVIS Küresi** açılır (sürükleyip istediğin yere koyabilirsin).
3. **Nasıl Konuşursun?**
   - **`Ctrl + Alt` (Basılı Tut & Konuş):** Basılı tutarken konuş, bıraktığın an Jarvis ekranını görüp sesli yanıtlar! Jarvis konuşurken tekrar `Ctrl + Alt` basarsan hemen susup seni dinler.
   - **`Ctrl + Shift` (veya Küreye Çift Tık):** Hızlı yazma kutusunu açar/kapatır.
   - **Sağ Tık Menüsü:** Küre boyutu (`Normal / Küçük / Mini`), **Ekran Görüşü**, **Eller Serbest "Hey Jarvis"**, **Mikrofon / Hoparlör Seçimi** (ör. Corsair veya Webcam mikrofonu), **Sesi Test Et** ve **Web Kontrol Paneli (`http://127.0.0.1:8765`)**.
4. **Telefon Eşleştirme Dosyası:** Web Kontrol Panelinden ücretsiz Google AI Studio (`aistudio.google.com/apikey`) anahtarını kaydet → **"Telefon Dosyası İndir"** (`jarvis-config.json`) butonuna basıp telefonuna at.

## 2. Telefon Tarafı (Redmi Note 13 HyperOS & Redmi Note 11 Pro MIUI 14)
1. [Jarvis-beta.apk](file:///c:/Users/Diony/Desktop/dion-jarvis/Jarvis-beta.apk) (`v0.11.0-beta`) dosyasını telefona kur.
2. Arabadan/dışarıdan evdeki PC'ye erişim için telefona **Tailscale** kurup **aynı hesapla** giriş yap.
3. Jarvis uygulamasında **Kurulum → Dosyadan İçe Aktar** deyip PC'den indirdiğin `jarvis-config.json` dosyasını seç (`PC Bağlı` ışığı yeşil yanar).
4. **İzinler** sekmesinden 5 izni ve Xiaomi **Otomatik Başlat** / **Kilit Ekranında Göster** izinlerini aç.

## 3. Arkadaşına Paylaşırken
- Kendi PC'ni paylaşmak istemiyorsan arkadaşına yalnızca `Jarvis-beta.apk` + [jarvis-kurulum-ornegi.json](file:///c:/Users/Diony/Desktop/dion-jarvis/jarvis-kurulum-ornegi.json) at; kendi Gemini anahtarını girip kullanır.
- Arkadaşın da kendi PC'sinde yüzen JARVIS küresini kullanmak isterse bu klasörü (`JARVIS_PC_BASLAT.bat` dahil) çalıştırabilir.

## 4. Güvenlik Kalkanı (PC Yetkileri)
- `C:\Windows\System32`, `Program Files`, disk formatlama, `HKLM` ve kök dizin silme komutları **kesin engellidir**.
- PC kapatma veya PowerShell komutu çalıştırma gibi kritik işlemler her zaman senin **"Onayla"** demeni bekler.
