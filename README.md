# Dion Jarvis (`v0.15.0-beta`)

Windows masaüstünde yüzen ışıklı **JARVIS Küresi** ile **Android** telefonunu (Xiaomi HyperOS / MIUI dahil) tek bir ortak **İkinci Beyin (SQLite + Markdown)** hafızasında birleştiren, sıfır maliyetli (kendi ücretsiz Gemini API anahtarınla çalışan) çok adımlı Türkçe kişisel ajan.

## Öne Çıkan Özellikler
- **Seçilebilir `"Jarvis"` / `"Hey Jarvis"` Uyandırma & Kesintisiz Barge-In:** Küre sağ tık menüsünden `"Jarvis"`, `"Hey Jarvis"` veya `"Her İkisi"` seçilebilir; konuşma arası **3.4 saniye** nefes/es payı verir ve sen konuşurken sözünü kesip yeni komut verebilirsin.
- **Çok Adımlı Masaüstü GUI Ajanı (`ReAct`):** `"Discord'da <kişi>'ye <mesaj> at"`, `"YouTube sekmesindeki videoyu durdur"`, `"Spotify'dan <şarkı> çal"` ve `"İstanbul hava kaç derece"` gibi birleşik/canlı web görevlerini gerçek pencere odaklama, sekme arama (`Ctrl+Shift+A`) ve canlı `wttr.in`/haber aramasıyla yürütür.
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
