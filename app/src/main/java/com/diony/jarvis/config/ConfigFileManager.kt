package com.diony.jarvis.config

import org.json.JSONObject

object ConfigFileManager {

    const val TEMPLATE_PLACEHOLDER = "BURAYA_GEMINI_API_KEY_YAZIN"

    data class ParseResult(
        val settings: JarvisSettings?,
        val errorMessage: String? = null
    )

    fun buildTemplateJson(currentUserName: String = "Arkadaşım"): String {
        val root = JSONObject().apply {
            put("user_name", currentUserName.ifBlank { "Arkadaşım" })
            put("gemini_api_key", TEMPLATE_PLACEHOLDER)
            put("pc_tailscale_host", "")
            put("pc_lan_host", "")
            put("pc_port", 8765)
            put("pair_token", "")
            put("wake_word_threshold", 0.18)
            put("announce_incoming_calls", true)
            put("announce_whatsapp_sender", true)
            put("listen_on_lock_screen", true)
            put(
                "aciklama",
                "aistudio.google.com adresinden ucretsiz Gemini API anahtari alip yapistirin; PC baglantisi icin PC panelinden Telefon Dosyasi Indir butonunu kullanin."
            )
        }
        return root.toString(2) + "\n"
    }

    fun parseJson(rawJson: String, existing: JarvisSettings = JarvisSettings()): ParseResult {
        return try {
            val obj = JSONObject(rawJson.trim())
            val userName = obj.optString("user_name", existing.userName).trim().ifEmpty { existing.userName }
            val rawKey = obj.optString("gemini_api_key", "").trim()
            val cleanKey = if (rawKey == TEMPLATE_PLACEHOLDER || rawKey.isEmpty()) existing.geminiApiKey else rawKey
            val threshold = obj.optDouble("wake_word_threshold", existing.wakeWordThreshold.toDouble())
                .toFloat()
                .coerceIn(0.05f, 0.70f)

            val parsed = JarvisSettings(
                userName = userName,
                geminiApiKey = cleanKey,
                wakeWordThreshold = threshold,
                announceIncomingCalls = obj.optBoolean("announce_incoming_calls", existing.announceIncomingCalls),
                announceWhatsappSender = obj.optBoolean("announce_whatsapp_sender", existing.announceWhatsappSender),
                listenOnLockScreen = obj.optBoolean("listen_on_lock_screen", existing.listenOnLockScreen),
                pcTailscaleHost = obj.optString("pc_tailscale_host", existing.pcTailscaleHost).trim(),
                pcLanHost = obj.optString("pc_lan_host", existing.pcLanHost).trim(),
                pcPort = obj.optInt("pc_port", existing.pcPort).coerceIn(1024, 65535),
                pcPairToken = obj.optString("pair_token", existing.pcPairToken).trim(),
                pcJarvisId = obj.optString("pc_jarvis_id", existing.pcJarvisId).trim()
            )

            if (rawKey == TEMPLATE_PLACEHOLDER) {
                ParseResult(
                    settings = parsed.copy(geminiApiKey = existing.geminiApiKey),
                    errorMessage = "Dosya yüklendi ancak gemini_api_key alanı hâlâ örnek metin içeriyor."
                )
            } else {
                ParseResult(parsed)
            }
        } catch (e: Exception) {
            ParseResult(
                settings = null,
                errorMessage = "Kurulum dosyası geçerli JSON formatında değil: ${e.message ?: "bilinmeyen hata"}"
            )
        }
    }
}
