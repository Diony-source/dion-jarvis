# Dion Jarvis (`v0.13.0-beta`)

Windows masaüstünde yüzen ışıklı **JARVIS Küresi** ile **Android** telefonunu (Xiaomi HyperOS / MIUI dahil) tek bir ortak **İkinci Beyin (SQLite + Markdown)** hafızasında birleştiren, sıfır maliyetli (kendi ücretsiz Gemini API anahtarınla çalışan) Türkçe kişisel sesli asistan.

## Öne Çıkan Özellikler
- **Doğrudan `"Jarvis"` / `"Hey Jarvis"` Uyandırma & Konuşma Bölme (`Barge-in`):** Hem `"Hey Jarvis"` hem tek başına `"Jarvis"` ile açılır; konuşurken `"Jarvis!"`, `"Dur"` veya `"Sus"` dediğinde sesini anında keser ve kendi hoparlör yankısını eler.
- **Spotify, YouTube ve Medya Kontrolü:** `"Spotify'dan Duman Senden Daha Güzel aç"` dediğinde şarkıyı bulup oynatır; `"YouTube'dan ... aç"`, `"Müziği durdur"`, `"Sonraki şarkı"` komutlarını çalıştırır.
- **Ekrana Bakma & Otomatik Tıklama:** `mss` + `Gemini Flash` ile aktif ekranını görür, nişangâh gösterir ve güvenli pencerelerde `"Ekranımdaki videoyu aç"` komutuyla doğrudan tıklama yapar.
- **İkinci Beyin (Otomatik Kalıcı Hafıza):** Konuşmalardan fikirlerini, düşüncelerini ve tercihlerini otomatik olarak `facts` tablosuna ve `pc-core/data/ikinci_beyin.md` dosyasına kaydeder; PC ve telefon ortak hafızayı kullanır. Yerel `Ollama` yedek desteği vardır.
- **Android Telefon Özellikleri:** Hoparlörde arama açma/cevaplama, ban risksiz WhatsApp bildirim okuma ve sesli onaylı yanıtlama, Tailscale/Wi-Fi üzerinden PC kontrolü ve **uygulama içi otomatik OTA güncelleme**.
- **3 Katmanlı Güvenlik (`CommandGuard`):** `System32`, disk formatlama, `HKLM` ve bankacılık ekranlarında yıkıcı işlemler/tıklamalar kesin engellidir; kritik PC komutları onay ister.

## Hızlı Başlangıç
1. Masaüstünde [JARVIS_PC_BASLAT.bat](JARVIS_PC_BASLAT.bat) çalıştırıp sağ tık → Web Kontrol Panelinden ücretsiz Gemini API anahtarını gir.
2. Telefona [Releases](https://github.com/Diony-source/dion-jarvis/releases) üzerinden `Jarvis-beta.apk` kur (ya da USB kablo ile [TELEFON_USB_KURULUM.bat](TELEFON_USB_KURULUM.bat) kullan).
3. Tüm ayrıntılar için: [KURULUM_REHBERI.md](KURULUM_REHBERI.md).

## Açık Kaynak Mimari İlhamları
Tamamen MIT lisansıyla sıfırdan yazılmıştır; mimari tasarımda **Stanford `OpenJarvis` (Apache-2.0)** donanım/sistem brifingi, **`RustamovAkrom/JARVIS` (MIT)** masaüstü araç & avatar yaklaşımı, **`Boran-Sert/Jarvis_AI` (MIT)** Türkçe Spotify/komut yönlendirmesi ve **`microsoft/JARVIS` (MIT)** çoklu araç orkestrasyonundan yararlanılmıştır.
