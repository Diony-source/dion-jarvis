package com.diony.jarvis.ai

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.TimeUnit

class GeminiClient {

    private val client = OkHttpClient.Builder()
        .connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(10, TimeUnit.SECONDS)
        .build()

    sealed class ApiResult {
        data class Success(val text: String) : ApiResult()
        data class Error(val message: String) : ApiResult()
    }

    suspend fun ask(apiKey: String, userName: String, prompt: String, includeAddon: Boolean = true): ApiResult = withContext(Dispatchers.IO) {
        val key = apiKey.trim()
        if (key.isEmpty()) {
            return@withContext ApiResult.Error("Gemini API anahtarı ayarlı değil. Kurulum sekmesinden ücretsiz anahtarınızı ekleyin.")
        }
        val baseSystem = "Sen $userName adlı kullanıcının araç içi ve günlük Türkçe sesli asistanı Jarvis'sin. " +
            "Yanıtların kısa, doğal Türkçe, sesli okunmaya uygun, markdown ve emoji içermeyen en fazla 3 cümle olsun."
        val addon = if (includeAddon) DomainExpertLens.buildSystemAddon(prompt, includeCity = true) else ""
        val systemText = if (addon.isNotBlank()) "$baseSystem\n\n$addon" else baseSystem

        val allModels = listOf("gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-flash-lite-latest")
        val now = System.currentTimeMillis()
        val candidates = allModels.filter { (modelCooldownUntil[it] ?: 0L) <= now }.ifEmpty { listOf("gemini-3.5-flash-lite") }
        var lastError = "Bağlantı kurulamadı."

        for (model in candidates) {
            val res = callModel(model, key, systemText, prompt)
            if (res is ApiResult.Success) return@withContext res
            if (res is ApiResult.Error) {
                lastError = res.message
                if (res.message.contains("404")) modelCooldownUntil[model] = System.currentTimeMillis() + 600_000L
                else if (res.message.contains("429") || res.message.contains("503")) modelCooldownUntil[model] = System.currentTimeMillis() + 120_000L
                val retryable = listOf("404", "429", "503", "Timeout", "SocketTimeout").any { res.message.contains(it) }
                if (!retryable) return@withContext res
            }
        }

        for (discovered in discoverFlashModels(key)) {
            if (discovered in allModels || (modelCooldownUntil[discovered] ?: 0L) > System.currentTimeMillis()) continue
            val fallbackRes = callModel(discovered, key, systemText, prompt)
            if (fallbackRes is ApiResult.Success) return@withContext fallbackRes
            if (fallbackRes is ApiResult.Error) {
                if (fallbackRes.message.contains("429") || fallbackRes.message.contains("503")) {
                    modelCooldownUntil[discovered] = System.currentTimeMillis() + 120_000L
                }
                lastError = fallbackRes.message
            }
        }
        ApiResult.Error(lastError)
    }

    suspend fun testConnection(apiKey: String): ApiResult =
        ask(apiKey, "Kullanıcı", "Sadece 'Bağlantı başarılı, Jarvis hazır.' yaz.", includeAddon = false)

    private fun callModel(model: String, key: String, systemPrompt: String, userPrompt: String): ApiResult {
        val url = "$BASE_URL/models/$model:generateContent"
        val bodyJson = JSONObject().apply {
            put("systemInstruction", JSONObject().put("parts", JSONArray().put(JSONObject().put("text", systemPrompt))))
            put("contents", JSONArray().put(JSONObject().put("parts", JSONArray().put(JSONObject().put("text", userPrompt)))))
            put("generationConfig", JSONObject().put("temperature", 0.4).put("maxOutputTokens", 1024))
        }
        val request = Request.Builder()
            .url(url)
            .addHeader("x-goog-api-key", key)
            .post(bodyJson.toString().toRequestBody("application/json; charset=utf-8".toMediaType()))
            .build()

        return try {
            client.newCall(request).execute().use { response ->
                val rawBody = response.body?.string().orEmpty()
                if (!response.isSuccessful) return ApiResult.Error(parseApiError(rawBody, response.code))
                val parsed = extractText(rawBody)
                if (parsed.isNotBlank()) ApiResult.Success(parsed) else ApiResult.Error("Gemini boş yanıt döndürdü.")
            }
        } catch (e: Exception) {
            ApiResult.Error("İnternet veya sunucu hatası: ${e.javaClass.simpleName}")
        }
    }

    private fun discoverFlashModels(key: String): List<String> {
        val request = Request.Builder().url("$BASE_URL/models").addHeader("x-goog-api-key", key).get().build()
        return try {
            client.newCall(request).execute().use { response ->
                if (!response.isSuccessful) return emptyList()
                val arr = JSONObject(response.body?.string().orEmpty()).optJSONArray("models") ?: return emptyList()
                buildList {
                    for (i in 0 until arr.length()) {
                        val m = arr.getJSONObject(i)
                        val name = m.optString("name", "").removePrefix("models/")
                        val methods = m.optJSONArray("supportedGenerationMethods")?.toString().orEmpty()
                        if (name.contains("flash", ignoreCase = true) && methods.contains("generateContent")) add(name)
                    }
                }
            }
        } catch (_: Exception) {
            emptyList()
        }
    }

    private fun extractText(rawJson: String): String {
        val candidates = JSONObject(rawJson).optJSONArray("candidates") ?: return ""
        if (candidates.length() == 0) return ""
        val parts = candidates.getJSONObject(0).optJSONObject("content")?.optJSONArray("parts") ?: return ""
        val sb = StringBuilder()
        for (i in 0 until parts.length()) {
            val part = parts.getJSONObject(i)
            if (!part.optBoolean("thought", false)) sb.append(part.optString("text", ""))
        }
        return sb.toString().replace("*", "").replace("#", "").trim()
    }

    private fun parseApiError(rawBody: String, code: Int): String {
        return try {
            val msg = JSONObject(rawBody).optJSONObject("error")?.optString("message").orEmpty()
            "HTTP $code: ${msg.ifEmpty { "API hatası" }}"
        } catch (_: Exception) {
            "HTTP $code: API isteği reddedildi."
        }
    }

    companion object {
        private const val BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
        private val modelCooldownUntil = ConcurrentHashMap<String, Long>()
    }
}
