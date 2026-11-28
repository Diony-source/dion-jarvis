package com.diony.jarvis.speech

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.util.Log
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

class SpeechSessionController(context: Context) {

    private val appContext = context.applicationContext

    sealed class ListenResult {
        data class Recognized(val text: String) : ListenResult()
        data class Error(val code: Int, val message: String) : ListenResult()
    }

    suspend fun listenOnce(
        onPartial: (String) -> Unit = {},
        timeoutMs: Long = 25_000L
    ): ListenResult = withContext(Dispatchers.Main) {
        if (!SpeechRecognizer.isRecognitionAvailable(appContext)) {
            return@withContext ListenResult.Error(-1, "Cihazda konuşma tanıma servisi bulunamadı.")
        }

        val deferred = CompletableDeferred<ListenResult>()
        val recognizer = SpeechRecognizer.createSpeechRecognizer(appContext)
        recognizer.setRecognitionListener(object : RecognitionListener {
            override fun onReadyForSpeech(params: Bundle?) = Unit
            override fun onBeginningOfSpeech() = Unit
            override fun onRmsChanged(rmsdB: Float) = Unit
            override fun onBufferReceived(buffer: ByteArray?) = Unit
            override fun onEndOfSpeech() = Unit
            override fun onEvent(eventType: Int, params: Bundle?) = Unit

            override fun onPartialResults(partialResults: Bundle?) {
                val partial = partialResults?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                    ?.firstOrNull().orEmpty()
                if (partial.isNotBlank()) onPartial(partial)
            }

            override fun onResults(results: Bundle?) {
                val best = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                    ?.firstOrNull().orEmpty().trim()
                if (!deferred.isCompleted) {
                    if (best.isNotEmpty()) deferred.complete(ListenResult.Recognized(best))
                    else deferred.complete(ListenResult.Error(SpeechRecognizer.ERROR_NO_MATCH, "Ses anlaşılamadı."))
                }
            }

            override fun onError(error: Int) {
                if (!deferred.isCompleted) {
                    deferred.complete(ListenResult.Error(error, mapError(error)))
                }
            }
        })

        val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            putExtra(RecognizerIntent.EXTRA_LANGUAGE, "tr-TR")
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, "tr-TR")
            putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
            putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 3)
            putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 3500L)
            putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, 3200L)
            putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_MINIMUM_LENGTH_MILLIS, 3000L)
        }

        recognizer.startListening(intent)
        val result = withTimeoutOrNull(timeoutMs) { deferred.await() }
            ?: ListenResult.Error(SpeechRecognizer.ERROR_SPEECH_TIMEOUT, "Konuşma zaman aşımına uğradı.")

        try {
            recognizer.stopListening()
            recognizer.destroy()
        } catch (e: Exception) {
            Log.w(TAG, "Recognizer cleanup warning: ${e.javaClass.simpleName}")
        }
        result
    }

    private fun mapError(error: Int): String = when (error) {
        SpeechRecognizer.ERROR_AUDIO -> "Mikrofon ses hatası."
        SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> "Mikrofon izni eksik."
        SpeechRecognizer.ERROR_NETWORK, SpeechRecognizer.ERROR_NETWORK_TIMEOUT -> "Konuşma tanıma için ağ bağlantısı gerekli."
        SpeechRecognizer.ERROR_NO_MATCH -> "Söylenen anlaşılamadı."
        SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> "Ses duyulmadı."
        SpeechRecognizer.ERROR_RECOGNIZER_BUSY -> "Mikrofon başka bir uygulama tarafından kullanılıyor."
        else -> "Ses tanıma hatası ($error)."
    }

    companion object {
        private const val TAG = "SpeechSessionCtrl"
    }
}
