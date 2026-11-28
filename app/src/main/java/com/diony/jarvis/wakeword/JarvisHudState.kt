package com.diony.jarvis.wakeword

import com.diony.jarvis.domain.PendingWhatsappDraft
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update

enum class JarvisVoicePhase {
    STOPPED,
    WAITING_WAKE_WORD,
    LISTENING_COMMAND,
    PROCESSING,
    SPEAKING
}

data class CommandLogItem(
    val userText: String,
    val jarvisReply: String,
    val timestampMs: Long = System.currentTimeMillis()
)

data class JarvisHudState(
    val serviceRunning: Boolean = false,
    val voicePhase: JarvisVoicePhase = JarvisVoicePhase.STOPPED,
    val lastWakeScore: Float = 0f,
    val liveTranscript: String = "",
    val lastJarvisReply: String = "Hazır. 'Hey Jarvis' diyebilir veya alttan komut test edebilirsin.",
    val pendingDraft: PendingWhatsappDraft? = null,
    val history: List<CommandLogItem> = emptyList(),
    val statusError: String? = null,
    val pcConnected: Boolean = false,
    val pcHostLabel: String = "PC Köprüsü: Ayarlı değil",
    val offlineQueueCount: Int = 0
)

object JarvisHudBus {
    private val _state = MutableStateFlow(JarvisHudState())
    val state: StateFlow<JarvisHudState> = _state.asStateFlow()

    fun update(transform: (JarvisHudState) -> JarvisHudState) {
        _state.update(transform)
    }

    fun appendHistory(userText: String, jarvisReply: String) {
        _state.update { current ->
            val updated = listOf(CommandLogItem(userText, jarvisReply)) + current.history
            current.copy(
                liveTranscript = userText,
                lastJarvisReply = jarvisReply,
                history = updated.take(15)
            )
        }
    }
}
