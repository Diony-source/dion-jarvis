# Dion Jarvis — Android Kurulum Rehberi

Hedef cihazlar: **Xiaomi Redmi Note 11 Pro (Android 13 / MIUI 14)** ve **Xiaomi Redmi Note 13 (Android 15 / HyperOS)**

## 1. Telefona Kurulum (Dion & Arkadaşı İçin)
1. `Jarvis-beta.apk` dosyasını telefona atıp dokunun (*"Bilinmeyen uygulamalara izin ver"* uyarısını onaylayın).
2. Uygulamayı açın ve **İzinler** sekmesindeki 5 adımı sırasıyla açın:
   - **Mikrofon, Rehber, Arama, Bildirim**
   - **WhatsApp Bildirim Okuyucu** *(WhatsApp'a ban riski olmadan erişim sağlar)*
   - **Üstte Göster** *(Kilit ekranında Jarvis penceresini açar)*
   - **Pil Tasarrufu: Kısıtlama Yok**
   - **Erişilebilirlik → İndirilen Uygulamalar → Dion Jarvis Hoparlör Yardımcısı** *(Aramada hoparlör garantisi)*
3. Xiaomi'ye özel alt kutudan:
   - **Otomatik Başlat** → Açık
   - **Diğer İzinler** → *Kilit ekranında göster* ve *Arka planda yürütülürken açılır pencereleri görüntüle* → **Her Zaman İzin Ver**

## 2. Ücretsiz Gemini API Anahtarı Bağlama (Arkadaşına Gönderirken)
Arama, hoparlör ve WhatsApp okuma/yanıtlama **API anahtarsız** çalışır. Genel sorular için:
- **Yöntem A (Uygulama İçinden):** **Kurulum** sekmesine gir → *"1. Anahtar Al"* (`aistudio.google.com/apikey` — ücretsiz) → Anahtarı kopyala → *"2. Yapıştır"* → **Kaydet** → *"3. Bağlantıyı Test Et"*.
- **Yöntem B (Dosya ile):** `jarvis-kurulum-ornegi.json` içindeki `BURAYA_GEMINI_API_KEY_YAZIN` yerine anahtarını yaz, telefona at ve **Kurulum** sekmesinden **"Dosyadan İçe Aktar"** butonuna bas.

## 3. Örnek Sesli Komutlar
- *"Hey Jarvis"* → **"Eren abimi hoparlörde ara"**
- *"Hey Jarvis"* → **"Hoparlörde aç"** / **"Meşgule at"** / **"Hoparlöre geç"**
- *"Hey Jarvis"* → **"Son WhatsApp mesajını oku"**
- *"Hey Jarvis"* → **"Cevap yaz 10 dakikaya oradayım"** → *(Jarvis geri okur)* → **"Gönder"** veya **"İptal"**
- *"Hey Jarvis"* → **"Feneri aç"**, **"Sabah 8 buçuğa alarm kur"**, **"Saat ve şarj kaç"**, **"Kadıköy'e yol tarifi aç"**
