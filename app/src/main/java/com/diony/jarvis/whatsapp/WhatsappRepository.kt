package com.diony.jarvis.whatsapp

import android.app.PendingIntent
import android.app.RemoteInput
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

data class WhatsappMessage(
    val id: String,
    val senderName: String,
    val text: String,
    val timestampMs: Long,
    val replyIntent: PendingIntent?,
    val remoteInputs: Array<RemoteInput>?,
    val packageName: String
)

object WhatsappRepository {

    private const val MAX_MESSAGES = 30
    private val _messages = MutableStateFlow<List<WhatsappMessage>>(emptyList())
    val messages: StateFlow<List<WhatsappMessage>> = _messages.asStateFlow()

    fun addOrUpdate(message: WhatsappMessage) {
        val current = _messages.value.toMutableList()
        val existingIdx = current.indexOfFirst {
            it.senderName.equals(message.senderName, ignoreCase = true) && it.text == message.text
        }
        if (existingIdx >= 0) {
            current[existingIdx] = message
        } else {
            current.add(0, message)
        }
        _messages.value = current.take(MAX_MESSAGES)
    }

    fun latest(senderQuery: String? = null): WhatsappMessage? {
        val list = _messages.value
        if (senderQuery.isNullOrBlank()) return list.firstOrNull()
        val q = senderQuery.trim().lowercase()
        return list.firstOrNull { it.senderName.lowercase().contains(q) }
    }

    fun recentUnread(limit: Int = 3): List<WhatsappMessage> = _messages.value.take(limit)

    fun clearForTests() {
        _messages.value = emptyList()
    }
}
