package com.diony.jarvis.wakeword

import android.content.Context
import android.media.AudioManager
import android.media.ToneGenerator
import android.util.Log
import com.diony.jarvis.bridge.PcBridgeClient
import com.diony.jarvis.config.SettingsStore
import com.diony.jarvis.domain.AndroidJarvisGateway
import com.diony.jarvis.domain.ConversationCoordinator
import com.diony.jarvis.speech.SpeechSessionController
import com.diony.jarvis.speech.TtsSpeaker
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

class VoiceSessionRunner(
    private val context: Context,
    private val scope: CoroutineScope,
    private val settingsStore: SettingsStore,
    pcBridge: PcBridgeClient
) {
    private val ttsSpeaker = TtsSpeaker(context)
    private val speechController = SpeechSessionController(context)
    private val coordinator = ConversationCoordinator(AndroidJarvisGateway(context, scope, pcBridge))

    suspend fun runVoiceInteraction(openOverlay: Boolean) {
        if (openOverlay) JarvisNotifications.launchOverlayIfPermitted(context)
        playChime()

        var keepListening = true
        var turns = 0
        while (keepListening && turns < 3) {
            turns++
            JarvisHudBus.update {
                it.copy(voicePhase = JarvisVoicePhase.LISTENING_COMMAND, liveTranscript = "Dinleniyor...")
            }
            when (val res = speechController.listenOnce({ p -> JarvisHudBus.update { it.copy(liveTranscript = p) } })) {
                is SpeechSessionController.ListenResult.Recognized -> {
                    val settings = settingsStore.current()
                    JarvisHudBus.update { it.copy(voicePhase = JarvisVoicePhase.PROCESSING) }
                    val turn = coordinator.handleUserUtterance(res.text, settings)
                    JarvisHudBus.appendHistory(res.text, turn.spokenResponse)
                    JarvisHudBus.update { it.copy(voicePhase = JarvisVoicePhase.SPEAKING, pendingDraft = turn.pendingDraft) }
                    ttsSpeaker.speakAndWait(turn.spokenResponse)
                    keepListening = turn.shouldFollowUpListen
                }
                is SpeechSessionController.ListenResult.Error -> {
                    if (turns == 1) {
                        JarvisHudBus.update {
                            it.copy(voicePhase = JarvisVoicePhase.SPEAKING, lastJarvisReply = res.message)
                        }
                        ttsSpeaker.speakAndWait(res.message)
                    }
                    keepListening = false
                }
            }
        }
    }

    suspend fun processTextCommand(text: String, speakAloud: Boolean) {
        val turn = coordinator.handleUserUtterance(text, settingsStore.current())
        JarvisHudBus.appendHistory(text, turn.spokenResponse)
        JarvisHudBus.update { it.copy(pendingDraft = turn.pendingDraft) }
        if (speakAloud) {
            JarvisHudBus.update { it.copy(voicePhase = JarvisVoicePhase.SPEAKING) }
            ttsSpeaker.speakAndWait(turn.spokenResponse)
        }
    }

    suspend fun executeRemoteUtterance(text: String): String {
        val turn = coordinator.handleUserUtterance(text, settingsStore.current())
        JarvisHudBus.appendHistory("[PC] $text", turn.spokenResponse)
        JarvisHudBus.update { it.copy(pendingDraft = turn.pendingDraft) }
        return turn.spokenResponse
    }

    suspend fun resolveDraftAction(confirm: Boolean) {
        val turn = if (confirm) coordinator.confirmDraft() else coordinator.cancelDraft()
        JarvisHudBus.appendHistory(if (confirm) "Gönder (Onay)" else "İptal", turn.spokenResponse)
        JarvisHudBus.update { it.copy(pendingDraft = null, voicePhase = JarvisVoicePhase.SPEAKING) }
        ttsSpeaker.speakAndWait(turn.spokenResponse)
    }

    suspend fun handleIncomingCallRing(callerName: String?) {
        val prompt = coordinator.startIncomingCallPrompt(callerName)
        JarvisHudBus.update {
            it.copy(voicePhase = JarvisVoicePhase.SPEAKING, lastJarvisReply = prompt.spokenResponse)
        }
        ttsSpeaker.speakAndWait(prompt.spokenResponse)
        JarvisHudBus.update {
            it.copy(voicePhase = JarvisVoicePhase.LISTENING_COMMAND, liveTranscript = "Cevap bekleniyor...")
        }
        when (val res = speechController.listenOnce({ p -> JarvisHudBus.update { it.copy(liveTranscript = p) } }, 7000L)) {
            is SpeechSessionController.ListenResult.Recognized -> {
                val turn = coordinator.handleUserUtterance(res.text, settingsStore.current())
                JarvisHudBus.appendHistory(res.text, turn.spokenResponse)
                JarvisHudBus.update { it.copy(voicePhase = JarvisVoicePhase.SPEAKING) }
                ttsSpeaker.speakAndWait(turn.spokenResponse)
            }
            is SpeechSessionController.ListenResult.Error -> coordinator.reset()
        }
    }

    fun stopSpeaking() {
        ttsSpeaker.stopSpeaking()
    }

    fun release() {
        ttsSpeaker.release()
    }

    private fun playChime() {
        try {
            val tone = ToneGenerator(AudioManager.STREAM_MUSIC, 65)
            tone.startTone(ToneGenerator.TONE_PROP_BEEP, 130)
            scope.launch(Dispatchers.Default) {
                delay(220L)
                tone.release()
            }
        } catch (e: Exception) {
            Log.w(TAG, "Tone skipped: ${e.javaClass.simpleName}")
        }
    }

    companion object {
        private const val TAG = "VoiceSessionRunner"
    }
}
