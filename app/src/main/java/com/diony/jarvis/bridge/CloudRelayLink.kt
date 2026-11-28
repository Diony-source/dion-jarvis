package com.diony.jarvis.bridge

import android.os.Build
import android.util.Log
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.TimeUnit

class CloudRelayLink(
    private val queue: OfflineMemoryQueue,
    private val scope: CoroutineScope,
    private val onStateChanged: (Boolean) -> Unit,
    private val onRemotePhoneUtterance: suspend (String) -> String = { "Komut işlendi." }
) {
    private val client = OkHttpClient.Builder()
        .pingInterval(25, TimeUnit.SECONDS)
        .connectTimeout(6, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .build()

    private val pending = ConcurrentHashMap<String, CompletableDeferred<String>>()
    @Volatile
    private var socket: WebSocket? = null
    @Volatile
    private var activeToken: String = ""
    @Volatile
    var isConnected: Boolean = false
        private set
    private var reconnectJob: Job? = null
    private var heartbeatJob: Job? = null

    fun connect(pairToken: String) {
        if (pairToken.isBlank()) {
            disconnect()
            return
        }
        if (activeToken == pairToken && socket != null) return
        activeToken = pairToken
        openSocket(pairToken)
    }

    fun disconnect() {
        reconnectJob?.cancel()
        heartbeatJob?.cancel()
        activeToken = ""
        isConnected = false
        socket?.close(1000, "Relay stopped")
        socket = null
    }

    suspend fun sendPcCommand(text: String): String? {
        val tok = activeToken
        if (tok.isBlank() || !isConnected) return null
        val reqId = UUID.randomUUID().toString().take(10)
        val def = CompletableDeferred<String>()
        pending[reqId] = def
        val payload = JSONObject().put("type", "pc_command").put("request_id", reqId).put("text", text)
        if (!postEncrypted(tok, payload)) {
            pending.remove(reqId)
            return null
        }
        val ans = withTimeoutOrNull(14_000L) { def.await() }
        pending.remove(reqId)
        return ans
    }

    fun syncMemory(kind: String, text: String, reply: String = ""): Boolean {
        val tok = activeToken
        if (tok.isBlank() || !isConnected) return false
        val item = JSONObject().put("kind", kind).put("text", text).put("reply", reply).put("timestamp", System.currentTimeMillis() / 1000L)
        val payload = JSONObject().put("type", "sync_memory").put("items", JSONArray().put(item))
        return postEncrypted(tok, payload)
    }

    private fun openSocket(token: String) {
        socket?.close(1000, "reconnect")
        val (_, dnTopic) = PairCrypto.deriveRelayTopics(token)
        val req = Request.Builder().url("wss://ntfy.sh/$dnTopic/ws").build()
        socket = client.newWebSocket(req, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                isConnected = true
                onStateChanged(true)
                startHeartbeat(token)
                flushQueue(token)
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                val evt = try { JSONObject(text) } catch (_: Exception) { return }
                if (evt.optString("event") != "message") return
                val raw = evt.optString("message").trim()
                val dec = PairCrypto.decryptPacket(raw, token, "relay") ?: return
                when (dec.optString("type")) {
                    "pc_command_result" -> pending[dec.optString("request_id")]?.complete(dec.optString("reply", "Tamamlandı."))
                    "phone_action" -> {
                        val rid = dec.optString("request_id")
                        val utterance = dec.optJSONObject("payload")?.optString("text").orEmpty()
                        if (utterance.isBlank()) return
                        scope.launch(Dispatchers.Main) {
                            val reply = onRemotePhoneUtterance(utterance)
                            scope.launch(Dispatchers.IO) {
                                postEncrypted(token, JSONObject().put("type", "phone_action_result").put("request_id", rid).put("reply", reply))
                            }
                        }
                    }
                }
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                Log.w("CloudRelayLink", "Relay ws failed: ${t.javaClass.simpleName}")
                handleClose(webSocket, token)
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                handleClose(webSocket, token)
            }
        })
    }

    private fun startHeartbeat(token: String) {
        heartbeatJob?.cancel()
        val devName = Build.MODEL.replace(" ", "-")
        heartbeatJob = scope.launch(Dispatchers.IO) {
            while (isActive && activeToken == token && isConnected) {
                postEncrypted(token, JSONObject().put("type", "phone_heartbeat").put("device_id", devName))
                delay(45_000L)
            }
        }
    }

    private fun handleClose(ws: WebSocket, token: String) {
        if (socket === ws) socket = null
        isConnected = false
        heartbeatJob?.cancel()
        onStateChanged(false)
        if (activeToken == token && token.isNotBlank()) {
            reconnectJob?.cancel()
            reconnectJob = scope.launch(Dispatchers.IO) {
                delay(6000L)
                if (socket == null && activeToken == token) openSocket(token)
            }
        }
    }

    private fun flushQueue(token: String) {
        val items = queue.peekAll()
        if (items.isEmpty()) return
        val arr = JSONArray()
        for (i in items) {
            arr.put(JSONObject().put("kind", i.kind).put("text", i.text).put("reply", i.reply).put("timestamp", i.timestamp))
        }
        if (postEncrypted(token, JSONObject().put("type", "sync_memory").put("items", arr))) {
            queue.removeFirst(items.size)
        }
    }

    private fun postEncrypted(token: String, payload: JSONObject): Boolean {
        val (upTopic, _) = PairCrypto.deriveRelayTopics(token)
        val env = PairCrypto.encryptPacket(payload, token, "relay")
        val req = Request.Builder()
            .url("https://ntfy.sh/$upTopic")
            .post(env.toRequestBody("text/plain; charset=utf-8".toMediaType()))
            .build()
        return try {
            client.newCall(req).execute().use { it.isSuccessful }
        } catch (_: Exception) {
            false
        }
    }
}
