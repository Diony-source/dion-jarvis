package com.diony.jarvis.ai

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit

class GeminiClient {

    private val client = OkHttpClient.Builder()
        .connectTimeout(12, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .build()

    sealed class ApiResult {
        data class Success(val text: String) : ApiResult()
        data class Error(val message: String) : ApiResult()
    }

    suspend fun ask(apiKey: String, userName: String, prompt: String): ApiResult = withContext(Dispatchers.IO) {
        val key = apiKey.trim()
        if (key.isEmpty()) {
            return@withContext ApiResult.Error("Gemini API anahtarı ayarlı değil. Kurulum sekmesinden ücretsiz anahtarınızı ekleyin.")
        }
        val systemText = "Sen $userName adlı kullanıcının araç içi ve günlük Türkçe sesli asistanı Jarvis'sin. " +
            "Yanıtların kısa, doğal Türkçe, sesli okunmaya uygun, markdown ve emoji içermeyen en fazla 2 cümle olsun."

        val models = listOf("gemini-2.5-flash", "gemini-2.0-flash")
        var lastError = "Bağlantı kurulamadı."

        for (model in models) {
            val res = callModel(model, key, systemText, prompt)
            if (res is ApiResult.Success) return@withContext res
            if (res is ApiResult.Error) {
                lastError = res.message
                if (!res.message.contains("404")) break
            }
        }
        ApiResult.Error(lastError)
    }

    suspend fun testConnection(apiKey: String): ApiResult =
        ask(apiKey, "Kullanıcı", "Sadece 'Bağlantı başarılı, Jarvis hazır.' yaz.")

    private fun callModel(model: String, key: String, systemPrompt: String, userPrompt: String): ApiResult {
        val url = "https://generativelanguage.googleapis.com/v1beta/models/$model:generateContent?key=$key"
        val bodyJson = JSONObject().apply {
            put(
                "systemInstruction",
                JSONObject().put("parts", JSONArray().put(JSONObject().put("text", systemPrompt)))
            )
            put(
                "contents",
                JSONArray().put(
                    JSONObject().put("parts", JSONArray().put(JSONObject().put("text", userPrompt)))
                )
            )
            put(
                "generationConfig",
                JSONObject()
                    .put("temperature", 0.4)
                    .put("maxOutputTokens", 180)
            )
        }
        val request = Request.Builder()
            .url(url)
            .post(bodyJson.toString().toRequestBody("application/json; charset=utf-8".toMediaType()))
            .build()

        return try {
            client.newCall(request).execute().use { response ->
                val rawBody = response.body?.string().orEmpty()
                if (!response.isSuccessful) {
                    val msg = parseApiError(rawBody, response.code)
                    return ApiResult.Error(msg)
                }
                val parsed = extractText(rawBody)
                if (parsed.isNotBlank()) ApiResult.Success(parsed)
                else ApiResult.Error("Gemini boş yanıt döndürdü.")
            }
        } catch (e: Exception) {
            ApiResult.Error("İnternet veya sunucu hatası: ${e.javaClass.simpleName}")
        }
    }

    private fun extractText(rawJson: String): String {
        val root = JSONObject(rawJson)
        val candidates = root.optJSONArray("candidates") ?: return ""
        if (candidates.length() == 0) return ""
        val parts = candidates.getJSONObject(0).optJSONObject("content")?.optJSONArray("parts") ?: return ""
        val sb = StringBuilder()
        for (i in 0 until parts.length()) {
            sb.append(parts.getJSONObject(i).optString("text", ""))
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
}
