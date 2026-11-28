package com.diony.jarvis.bridge

import android.os.Build
import android.util.Log
import com.diony.jarvis.config.JarvisSettings
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.TimeUnit

sealed class PcLinkState {
    data object Disconnected : PcLinkState()
    data object Connecting : PcLinkState()
    data class Connected(val host: String) : PcLinkState()
}

class PcBridgeClient(
    private val queue: OfflineMemoryQueue,
    private val scope: CoroutineScope,
    private val onRemotePhoneUtterance: suspend (String) -> String
) {
    private val httpClient = OkHttpClient.Builder()
        .pingInterval(20, TimeUnit.SECONDS)
        .connectTimeout(6, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .build()

    private val _linkState = MutableStateFlow<PcLinkState>(PcLinkState.Disconnected)
    val linkState: StateFlow<PcLinkState> = _linkState.asStateFlow()

    private val pendingRpcs = ConcurrentHashMap<String, CompletableDeferred<String>>()
    @Volatile
    private var activeSocket: WebSocket? = null
    @Volatile
    private var currentSettings: JarvisSettings = JarvisSettings()
    private var reconnectJob: Job? = null
    private var hostToggle = 0

    fun configureAndConnect(settings: JarvisSettings) {
        currentSettings = settings
        if (!settings.hasPcConfig()) {
            disconnect()
            return
        }
        if (activeSocket == null) connectNextHost()
    }

    fun disconnect() {
        reconnectJob?.cancel()
        activeSocket?.close(1000, "Disconnected")
        activeSocket = null
        _linkState.value = PcLinkState.Disconnected
    }

    fun syncOrQueueMemory(kind: String, text: String, reply: String = ""): Boolean {
        val ws = activeSocket
        if (ws != null && _linkState.value is PcLinkState.Connected) {
            val payload = JSONObject().apply {
                put("type", "sync_memory")
                put(
                    "items",
                    JSONArray().put(
                        JSONObject().apply {
                            put("kind", kind)
                            put("text", text)
                            put("reply", reply)
                            put("timestamp", System.currentTimeMillis() / 1000L)
                        }
                    )
                )
            }
            if (ws.send(payload.toString())) return true
        }
        queue.enqueue(kind, text, reply)
        return false
    }

    suspend fun sendPcCommand(text: String): String? {
        val ws = activeSocket ?: return null
        if (_linkState.value !is PcLinkState.Connected) return null
        val reqId = UUID.randomUUID().toString().take(10)
        val deferred = CompletableDeferred<String>()
        pendingRpcs[reqId] = deferred

        val frame = JSONObject().apply {
            put("type", "pc_command")
            put("request_id", reqId)
            put("text", text)
        }
        if (!ws.send(frame.toString())) {
            pendingRpcs.remove(reqId)
            return null
        }
        val response = withTimeoutOrNull(12_000L) { deferred.await() }
        pendingRpcs.remove(reqId)
        return response
    }

    private fun connectNextHost() {
        val settings = currentSettings
        if (!settings.hasPcConfig()) return
        val hosts = listOf(settings.pcTailscaleHost, settings.pcLanHost).filter { it.isNotBlank() }
        if (hosts.isEmpty()) return
        val host = hosts[hostToggle % hosts.size]
        hostToggle++

        _linkState.value = PcLinkState.Connecting
        val deviceId = Build.MODEL.replace(" ", "-").lowercase()
        val url = "ws://$host:${settings.pcPort}/ws/device?device_id=$deviceId"
        val req = Request.Builder()
            .url(url)
            .addHeader("Authorization", "Bearer ${settings.pcPairToken}")
            .build()

        activeSocket = httpClient.newWebSocket(req, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                _linkState.value = PcLinkState.Connected(host)
                flushOfflineQueue(webSocket)
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                handleIncomingFrame(webSocket, text)
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                Log.w(TAG, "PC WS failed ($host): ${t.javaClass.simpleName}")
                handleDisconnect(webSocket)
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                handleDisconnect(webSocket)
            }
        })
    }

    private fun handleDisconnect(ws: WebSocket) {
        if (activeSocket === ws) activeSocket = null
        _linkState.value = PcLinkState.Disconnected
        scheduleReconnect()
    }

    private fun scheduleReconnect() {
        if (!currentSettings.hasPcConfig()) return
        reconnectJob?.cancel()
        reconnectJob = scope.launch(Dispatchers.IO) {
            delay(5000L)
            if (activeSocket == null) connectNextHost()
        }
    }

    private fun flushOfflineQueue(ws: WebSocket) {
        val items = queue.peekAll()
        if (items.isEmpty()) return
        val arr = JSONArray()
        for (item in items) {
            arr.put(
                JSONObject().apply {
                    put("kind", item.kind)
                    put("text", item.text)
                    put("reply", item.reply)
                    put("timestamp", item.timestamp)
                }
            )
        }
        val frame = JSONObject().apply {
            put("type", "sync_memory")
            put("items", arr)
        }
        if (ws.send(frame.toString())) {
            queue.removeFirst(items.size)
        }
    }

    private fun handleIncomingFrame(ws: WebSocket, raw: String) {
        val obj = try { JSONObject(raw) } catch (_: Exception) { return }
        when (obj.optString("type")) {
            "pc_command_result" -> {
                val reqId = obj.optString("request_id")
                pendingRpcs[reqId]?.complete(obj.optString("reply", "Tamamlandı."))
            }
            "phone_action" -> {
                val reqId = obj.optString("request_id")
                val utterance = obj.optJSONObject("payload")?.optString("text").orEmpty()
                if (utterance.isBlank()) return
                scope.launch(Dispatchers.Main) {
                    val reply = onRemotePhoneUtterance(utterance)
                    val resp = JSONObject().apply {
                        put("type", "phone_action_result")
                        put("request_id", reqId)
                        put("reply", reply)
                    }
                    ws.send(resp.toString())
                }
            }
        }
    }

    companion object {
        private const val TAG = "PcBridgeClient"
    }
}
