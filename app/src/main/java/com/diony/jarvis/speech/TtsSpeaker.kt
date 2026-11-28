package com.diony.jarvis.speech

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.os.Bundle
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.util.Log
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.util.Locale
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap

class TtsSpeaker(context: Context) {

    private val appContext = context.applicationContext
    private val audioManager = appContext.getSystemService(AudioManager::class.java)
    private val readyDeferred = CompletableDeferred<Boolean>()
    private val pendingUtterances = ConcurrentHashMap<String, CompletableDeferred<Unit>>()

    private val audioAttrs = AudioAttributes.Builder()
        .setUsage(AudioAttributes.USAGE_ASSISTANCE_NAVIGATION_GUIDANCE)
        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
        .build()

    private val tts: TextToSpeech = TextToSpeech(appContext) { status ->
        if (status == TextToSpeech.SUCCESS) {
            configureLanguage()
            readyDeferred.complete(true)
        } else {
            Log.e(TAG, "TextToSpeech init failed with status=$status")
            readyDeferred.complete(false)
        }
    }

    init {
        tts.setAudioAttributes(audioAttrs)
        tts.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(utteranceId: String?) = Unit
            override fun onDone(utteranceId: String?) {
                utteranceId?.let { pendingUtterances.remove(it)?.complete(Unit) }
            }
            @Deprecated("Deprecated in Java")
            override fun onError(utteranceId: String?) {
                utteranceId?.let { pendingUtterances.remove(it)?.complete(Unit) }
            }
            override fun onError(utteranceId: String?, errorCode: Int) {
                utteranceId?.let { pendingUtterances.remove(it)?.complete(Unit) }
            }
        })
    }

    private fun configureLanguage() {
        val tr = Locale("tr", "TR")
        val res = tts.setLanguage(tr)
        if (res == TextToSpeech.LANG_MISSING_DATA || res == TextToSpeech.LANG_NOT_SUPPORTED) {
            Log.w(TAG, "Turkish TTS data missing, falling back to default locale")
        }
        tts.setSpeechRate(1.06f)
    }

    suspend fun speakAndWait(text: String) {
        val clean = text.trim()
        if (clean.isEmpty()) return
        val isReady = withTimeoutOrNull(3500L) { readyDeferred.await() } ?: false
        if (!isReady) return

        val focusRequest = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
            .setAudioAttributes(audioAttrs)
            .build()
        audioManager?.requestAudioFocus(focusRequest)

        val utteranceId = UUID.randomUUID().toString()
        val done = CompletableDeferred<Unit>()
        pendingUtterances[utteranceId] = done

        withContext(Dispatchers.Main) {
            val params = Bundle().apply {
                putInt(TextToSpeech.Engine.KEY_PARAM_STREAM, AudioManager.STREAM_MUSIC)
            }
            tts.speak(clean, TextToSpeech.QUEUE_FLUSH, params, utteranceId)
        }

        val estTimeoutMs = (clean.length * 95L + 3500L).coerceIn(4500L, 18000L)
        withTimeoutOrNull(estTimeoutMs) { done.await() }
        pendingUtterances.remove(utteranceId)
        audioManager?.abandonAudioFocusRequest(focusRequest)
    }

    fun stopSpeaking() {
        tts.stop()
        pendingUtterances.values.forEach { it.complete(Unit) }
        pendingUtterances.clear()
    }

    fun release() {
        stopSpeaking()
        tts.shutdown()
    }

    companion object {
        private const val TAG = "TtsSpeaker"
    }
}
