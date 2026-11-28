package com.diony.jarvis.ai

import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.util.concurrent.TimeUnit

object DomainExpertLens {

    @Volatile
    private var cachedCity: String = ""
    @Volatile
    private var cachedAtMs: Long = 0L

    private val geoClient = OkHttpClient.Builder().connectTimeout(3, TimeUnit.SECONDS).readTimeout(3, TimeUnit.SECONDS).build()

    fun foldTr(text: String): String {
        val sb = StringBuilder(text.length)
        for (ch in text.trim().lowercase()) {
            sb.append(
                when (ch) {
                    'ç' -> 'c'
                    'ğ' -> 'g'
                    'ı', 'î' -> 'i'
                    'ö' -> 'o'
                    'ş' -> 's'
                    'ü', 'û' -> 'u'
                    'â' -> 'a'
                    else -> ch
                }
            )
        }
        return sb.toString()
    }

    fun detectDomain(prompt: String): String {
        val f = foldTr(prompt)
        return when {
            listOf("cizim", "resim", "eskiz", "perspektif", "anatomi", "golge", "kompozisyon", "boya", "firca").any { it in f } -> "art_master"
            listOf("akor", "melodi", "ritim", "bpm", "gam", "armoni", "gitar", "piyano", "beste", "mix", "enstruman").any { it in f } -> "music_master"
            listOf("kod", "yazilim", "algoritma", "python", "kotlin", "hata", "bug", "veritabani", "api").any { it in f } -> "code_architect"
            listOf("matematik", "fizik", "kimya", "uzay", "denklem", "mantik", "felsefe").any { it in f } -> "science_sage"
            else -> "general"
        }
    }

    fun selectLensInstruction(prompt: String): String = when (detectDomain(prompt)) {
        "art_master" -> "Usta Ressam Perspektifi: Form, oran, ışık-gölge ve pratik çizim adımlarıyla yanıtla."
        "music_master" -> "Virtüöz Müzisyen Perspektifi: Armoni, ritim, ton ve düzenleme derinliğiyle yanıtla."
        "code_architect" -> "Baş Yazılım Mimarı Perspektifi: Kök neden ve temiz çözüm odaklı yanıtla."
        "science_sage" -> "Bilim & Mantık Perspektifi: Doğrulanmış gerçeklere sadık kal; yanlış önermeleri nazikçe düzelt."
        else -> ""
    }

    fun detectCityCached(): String {
        val now = System.currentTimeMillis()
        if (cachedCity.isNotBlank() && (now - cachedAtMs) < 1_800_000L) return cachedCity
        return try {
            val req = Request.Builder().url("https://ipwho.is/").get().build()
            geoClient.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return cachedCity
                val obj = JSONObject(resp.body?.string().orEmpty())
                val city = obj.optString("city").ifBlank { obj.optString("region") }.trim()
                if (city.isNotBlank()) {
                    cachedCity = city
                    cachedAtMs = now
                }
                cachedCity
            }
        } catch (_: Exception) {
            cachedCity
        }
    }

    fun buildSystemAddon(prompt: String, includeCity: Boolean = true): String {
        val parts = mutableListOf<String>()
        if (includeCity) {
            val city = detectCityCached()
            if (city.isNotBlank()) parts += "Kullanıcının algılanan konumu: $city (Hava sorulursa şehir sorma, burayı esas al)."
        }
        val lens = selectLensInstruction(prompt)
        if (lens.isNotBlank()) parts += lens
        parts += "Nesnel gerçek: '2+2=5' gibi yanlış iddiaları asla doğru sayma, nazikçe doğrusunu söyle."
        return parts.joinToString("\n")
    }
}
