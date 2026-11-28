package com.diony.jarvis.bridge

import android.util.Log
import com.diony.jarvis.config.JarvisSettings
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONObject
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.util.Base64
import java.util.UUID
import java.util.concurrent.TimeUnit

data class DiscoveredPc(val jarvisId: String, val lanHost: String, val port: Int, val pcName: String)
data class QuickPairResult(val ok: Boolean, val message: String, val updatedSettings: JarvisSettings? = null)

object QuickPairClient {

    private val client = OkHttpClient.Builder()
        .connectTimeout(5, TimeUnit.SECONDS)
        .readTimeout(12, TimeUnit.SECONDS)
        .build()

    suspend fun discoverOnLan(): DiscoveredPc? = withContext(Dispatchers.IO) {
        var sock: DatagramSocket? = null
        try {
            sock = DatagramSocket()
            sock.broadcast = true
            sock.soTimeout = 1400
            val msg = "JARVIS_DISCOVER_V1".toByteArray(Charsets.UTF_8)
            val pkt = DatagramPacket(msg, msg.size, InetAddress.getByName("255.255.255.255"), 8766)
            sock.send(pkt)
            val buf = ByteArray(1024)
            val resp = DatagramPacket(buf, buf.size)
            sock.receive(resp)
            val obj = JSONObject(String(resp.data, 0, resp.length, Charsets.UTF_8))
            val jid = obj.optString("jarvis_id")
            if (jid.isNotBlank()) {
                DiscoveredPc(
                    jarvisId = jid,
                    lanHost = obj.optString("lan_host", resp.address.hostAddress.orEmpty()),
                    port = obj.optInt("port", 8765),
                    pcName = obj.optString("pc_name", "PC")
                )
            } else null
        } catch (_: Exception) {
            null
        } finally {
            sock?.close()
        }
    }

    suspend fun pairWithPc(jarvisId: String, pin: String, existing: JarvisSettings): QuickPairResult = withContext(Dispatchers.IO) {
        val normId = PairCrypto.normalizeJarvisId(jarvisId)
        val cleanPin = pin.filter { it.isDigit() }
        if (normId.length != 9 || cleanPin.length != 6) {
            return@withContext QuickPairResult(false, "Lütfen 9 haneli Jarvis ID ve 6 haneli şifreyi eksiksiz gir.")
        }
        val secret = "$normId:$cleanPin"
        val hello = JSONObject()
            .put("kind", "pair_hello")
            .put("gemini_api_key", existing.geminiApiKey)
        val env = PairCrypto.encryptPacket(hello, secret, saltLabel = "pair")

        val discovered = discoverOnLan()
        val lanHost = discovered?.lanHost ?: existing.pcLanHost
        val lanPort = discovered?.port ?: existing.pcPort
        if (lanHost.isNotBlank()) {
            val lanWelcome = tryLanClaim(lanHost, lanPort, env, secret)
            if (lanWelcome != null) {
                return@withContext QuickPairResult(true, "Aynı Wi-Fi üzerinden anında eşleştirildi!", applyWelcome(lanWelcome, existing))
            }
        }

        val cloudWelcome = tryCloudClaim(normId, cleanPin, env, secret)
        if (cloudWelcome != null) {
            return@withContext QuickPairResult(true, "Şifreli bulut tüneli üzerinden eşleştirildi!", applyWelcome(cloudWelcome, existing))
        }
        QuickPairResult(false, "Eşleşme sağlanamadı. PC Jarvis açık mı ve ID/Şifre doğru mu?")
    }

    private fun tryLanClaim(host: String, port: Int, env: String, secret: String): JSONObject? {
        return try {
            val body = JSONObject().put("envelope", env).toString()
                .toRequestBody("application/json; charset=utf-8".toMediaType())
            val req = Request.Builder().url("http://$host:$port/api/pair/claim").post(body).build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                val outEnv = JSONObject(resp.body?.string().orEmpty()).optString("envelope")
                val dec = PairCrypto.decryptPacket(outEnv, secret, saltLabel = "pair")
                if (dec?.optString("kind") == "pair_welcome") dec else null
            }
        } catch (_: Exception) {
            null
        }
    }

    private suspend fun tryCloudClaim(normId: String, pin: String, env: String, secret: String): JSONObject? {
        val topic = PairCrypto.derivePairTopic(normId, pin)
        val deferred = CompletableDeferred<JSONObject?>()
        val wsReq = Request.Builder().url("wss://ntfy.sh/$topic/ws").build()
        val ws = client.newWebSocket(wsReq, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                val postReq = Request.Builder()
                    .url("https://ntfy.sh/$topic")
                    .post(env.toRequestBody("text/plain; charset=utf-8".toMediaType()))
                    .build()
                try { client.newCall(postReq).execute().close() } catch (e: Exception) { Log.d("QuickPair", "post skipped: ${e.javaClass.simpleName}") }
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                val evt = try { JSONObject(text) } catch (_: Exception) { return }
                if (evt.optString("event") != "message") return
                val msg = evt.optString("message").trim()
                val dec = PairCrypto.decryptPacket(msg, secret, saltLabel = "pair")
                if (dec?.optString("kind") == "pair_welcome" && !deferred.isCompleted) {
                    deferred.complete(dec)
                }
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                if (!deferred.isCompleted) deferred.complete(null)
            }
        })
        val res = withTimeoutOrNull(9500L) { deferred.await() }
        ws.close(1000, "done")
        return res
    }

    private fun applyWelcome(w: JSONObject, existing: JarvisSettings): JarvisSettings {
        val key = w.optString("gemini_api_key").trim().ifEmpty { existing.geminiApiKey }
        return existing.copy(
            userName = w.optString("user_name").trim().ifEmpty { existing.userName },
            geminiApiKey = key,
            pcJarvisId = PairCrypto.formatJarvisId(w.optString("pc_jarvis_id", existing.pcJarvisId)),
            pcLanHost = w.optString("pc_lan_host", existing.pcLanHost).trim(),
            pcTailscaleHost = w.optString("pc_tailscale_host", existing.pcTailscaleHost).trim(),
            pcPort = w.optInt("pc_port", existing.pcPort).coerceIn(1024, 65535),
            pcPairToken = w.optString("pair_token", existing.pcPairToken).trim()
        )
    }

    suspend fun fetchScreenPeek(settings: JarvisSettings, monitor: Int = 1): ByteArray? = withContext(Dispatchers.IO) {
        if (!settings.hasPcConfig()) return@withContext null
        val lanHosts = listOf(settings.pcLanHost, settings.pcTailscaleHost).filter { it.isNotBlank() }
        for (h in lanHosts) {
            try {
                val req = Request.Builder()
                    .url("http://$h:${settings.pcPort}/api/screen/peek?monitor=$monitor")
                    .addHeader("Authorization", "Bearer ${settings.pcPairToken}")
                    .build()
                client.newCall(req).execute().use { resp ->
                    if (resp.isSuccessful) {
                        val bytes = resp.body?.bytes()
                        if (bytes != null && bytes.isNotEmpty()) return@withContext bytes
                    }
                }
            } catch (_: Exception) {
                continue
            }
        }
        fetchCloudScreenPeek(settings.pcPairToken, monitor)
    }

    private suspend fun fetchCloudScreenPeek(token: String, monitor: Int): ByteArray? {
        val (upTopic, dnTopic) = PairCrypto.deriveRelayTopics(token)
        val reqId = UUID.randomUUID().toString().take(10)
        val env = PairCrypto.encryptPacket(JSONObject().put("type", "pc_screen_peek").put("request_id", reqId).put("monitor", monitor), token, "relay")
        val deferred = CompletableDeferred<ByteArray?>()
        val ws = client.newWebSocket(Request.Builder().url("wss://ntfy.sh/$dnTopic/ws").build(), object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                val post = Request.Builder().url("https://ntfy.sh/$upTopic").post(env.toRequestBody("text/plain".toMediaType())).build()
                try { client.newCall(post).execute().close() } catch (e: Exception) { Log.d("QuickPair", "peek req skipped: ${e.javaClass.simpleName}") }
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                val evt = try { JSONObject(text) } catch (_: Exception) { return }
                if (evt.optString("event") != "message") return
                val attUrl = evt.optJSONObject("attachment")?.optString("url").orEmpty()
                val rawEnv = if (attUrl.isNotBlank()) downloadText(attUrl) else evt.optString("message").trim()
                val dec = PairCrypto.decryptPacket(rawEnv, token, "relay") ?: return
                if (dec.optString("type") == "pc_screen_peek_result" && dec.optString("request_id") == reqId) {
                    val b64 = dec.optString("jpeg_b64")
                    if (b64.isNotBlank() && !deferred.isCompleted) {
                        deferred.complete(Base64.getDecoder().decode(b64))
                    }
                }
            }
        })
        val out = withTimeoutOrNull(9000L) { deferred.await() }
        ws.close(1000, "done")
        return out
    }

    private fun downloadText(url: String): String {
        return try {
            client.newCall(Request.Builder().url(url).get().build()).execute().use { it.body?.string().orEmpty().trim() }
        } catch (_: Exception) {
            ""
        }
    }
}
