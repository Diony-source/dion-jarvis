package com.diony.jarvis.bridge

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import org.json.JSONArray
import org.json.JSONObject

data class QueuedMemoryItem(
    val kind: String,
    val text: String,
    val reply: String = "",
    val timestamp: Long = System.currentTimeMillis() / 1000L
)

class OfflineMemoryQueue(context: Context) {

    private val prefs = context.applicationContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
    private val lock = Any()
    private val _pendingCount = MutableStateFlow(readItems().size)
    val pendingCount: StateFlow<Int> = _pendingCount.asStateFlow()

    fun enqueue(kind: String, text: String, reply: String = "") {
        val cleanText = text.trim()
        if (cleanText.isEmpty()) return
        synchronized(lock) {
            val items = readItems().toMutableList()
            items.add(QueuedMemoryItem(kind = kind, text = cleanText, reply = reply.trim()))
            writeItems(items.takeLast(MAX_ITEMS))
        }
    }

    fun peekAll(): List<QueuedMemoryItem> = synchronized(lock) { readItems() }

    fun removeFirst(count: Int) {
        if (count <= 0) return
        synchronized(lock) {
            val items = readItems()
            writeItems(items.drop(count.coerceAtMost(items.size)))
        }
    }

    private fun readItems(): List<QueuedMemoryItem> {
        val raw = prefs.getString(KEY_QUEUE, "[]") ?: "[]"
        return try {
            val arr = JSONArray(raw)
            buildList {
                for (i in 0 until arr.length()) {
                    val obj = arr.getJSONObject(i)
                    add(
                        QueuedMemoryItem(
                            kind = obj.optString("kind", "note"),
                            text = obj.optString("text", ""),
                            reply = obj.optString("reply", ""),
                            timestamp = obj.optLong("timestamp", System.currentTimeMillis() / 1000L)
                        )
                    )
                }
            }
        } catch (_: Exception) {
            emptyList()
        }
    }

    private fun writeItems(items: List<QueuedMemoryItem>) {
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
        prefs.edit().putString(KEY_QUEUE, arr.toString()).apply()
        _pendingCount.value = items.size
    }

    companion object {
        private const val PREFS_NAME = "jarvis_offline_queue"
        private const val KEY_QUEUE = "queued_items"
        private const val MAX_ITEMS = 100
    }
}
