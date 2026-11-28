# Dion Jarvis — PC + Android Birleşik Kurulum Rehberi

## 1. PC Tarafı (Ana Beyin & Ortak Hafıza)
1. **Tailscale (Dışarıdan/Arabadan PC'ye Bağlanmak İçin):** Bilgisayarında başlat menüsünden **Tailscale**'i aç ve Google/Microsoft hesabınla giriş yap.
2. **PC Jarvis'i Başlat:** [JARVIS_PC_BASLAT.bat](file:///c:/Users/Diony/Desktop/dion-jarvis/JARVIS_PC_BASLAT.bat) dosyasına çift tıkla. Tarayıcıda `http://127.0.0.1:8765` açılır.
3. Sağ alttaki **Kurulum** bölümüne ücretsiz Google AI Studio (`aistudio.google.com/apikey`) Gemini anahtarını yapıştır → **Kaydet**.
4. **"Telefon Dosyası İndir"** butonuna bas; inen `jarvis-config.json` dosyasını telefonuna at.
5. PC mikrofonundan `"Hey Jarvis"` demek istersen üstteki **Hey Jarvis Aç/Kapat** düğmesini aç.

## 2. Telefon Tarafı (Redmi Note 13 HyperOS & Redmi Note 11 Pro MIUI 14)
1. `Jarvis-beta.apk` (`v0.10.0-beta`) dosyasını telefona kur.
2. Arabadan/dışarıdan evdeki PC'ye erişim için telefona da Play Store'dan **Tailscale** kurup **aynı hesapla** giriş yap.
3. Jarvis uygulamasında **Kurulum** → **Dosyadan İçe Aktar** deyip PC'den indirdiğin `jarvis-config.json` dosyasını seç (`PC Bağlı` ışığı yeşil yanar).
4. **İzinler** sekmesinden 5 izni ve Xiaomi **Otomatik Başlat** / **Kilit Ekranında Göster** izinlerini aç.

## 3. Arkadaşına Paylaşırken
- Kendi PC'ni paylaşmak istemiyorsan arkadaşına yalnızca `Jarvis-beta.apk` + [jarvis-kurulum-ornegi.json](file:///c:/Users/Diony/Desktop/dion-jarvis/jarvis-kurulum-ornegi.json) at; kendi Gemini anahtarını girip kullanır.
- Arkadaşın da kendi PC'sinde aynı sistemi kurmak isterse bu klasörü (`JARVIS_PC_BASLAT.bat` dahil) kullanabilir.

## 4. Güvenlik Kalkanı (PC Yetkileri)
- `C:\Windows\System32`, `Program Files`, disk formatlama, `HKLM` ve kök dizin silme komutları **kesin engellidir**.
- PC kapatma veya PowerShell komutu çalıştırma gibi kritik işlemler her zaman senin **"Onayla"** demeni bekler.
