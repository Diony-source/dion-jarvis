package com.diony.jarvis.telephony

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.telecom.TelecomManager
import android.util.Log
import androidx.core.content.ContextCompat
import com.diony.jarvis.domain.ContactMatchResult
import com.diony.jarvis.domain.TurkishContactMatcher
import kotlinx.coroutines.CoroutineScope

class CallActionExecutor(private val context: Context) {

    sealed class CallOutcome {
        data class Spoken(val message: String) : CallOutcome()
        data class NeedsClarification(val message: String) : CallOutcome()
    }

    fun placeCall(query: String, speakerphone: Boolean, scope: CoroutineScope): CallOutcome {
        if (!hasPermission(Manifest.permission.READ_CONTACTS) || !hasPermission(Manifest.permission.CALL_PHONE)) {
            return CallOutcome.Spoken("Arama yapabilmem için Rehber ve Telefon izinlerini İzinler sekmesinden açmalısın.")
        }

        val contacts = TurkishContactMatcher.loadContacts(context)
        return when (val match = TurkishContactMatcher.match(query, contacts)) {
            is ContactMatchResult.ExactOrBest -> {
                dialNumber(match.contact.phoneNumber, speakerphone, scope)
                val modeText = if (speakerphone) "hoparlörde " else ""
                CallOutcome.Spoken("${match.contact.displayName} ${modeText}aranıyor.")
            }
            is ContactMatchResult.Ambiguous -> {
                val names = match.candidates.joinToString(", ") { it.displayName }
                CallOutcome.NeedsClarification("Rehberde birden fazla kişi buldum: $names. Hangisini arayayım?")
            }
            ContactMatchResult.NotFound -> {
                CallOutcome.Spoken("Rehberde $query isimli bir kişi bulamadım.")
            }
        }
    }

    fun answerCall(speakerphone: Boolean, scope: CoroutineScope): String {
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.ANSWER_PHONE_CALLS)
            != PackageManager.PERMISSION_GRANTED
        ) {
            return "Çağrı yanıtlayabilmem için Telefon yanıtlama izni eksik."
        }
        val telecom = context.getSystemService(TelecomManager::class.java)
            ?: return "Telefon yöneticisine ulaşılamadı."
        return try {
            @Suppress("DEPRECATION")
            telecom.acceptRingingCall()
            if (speakerphone) {
                SpeakerRouteCoordinator.applySpeakerRouteWithRetries(context, true, scope)
                "Aramayı hoparlörde açtım."
            } else {
                "Aramayı açtım."
            }
        } catch (e: SecurityException) {
            Log.e(TAG, "acceptRingingCall permission denied", e)
            "Telefon yanıtlama izni verilmemiş."
        } catch (e: Exception) {
            Log.e(TAG, "acceptRingingCall failed", e)
            "Gelen arama açılamadı."
        }
    }

    fun rejectCall(): String {
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.ANSWER_PHONE_CALLS)
            != PackageManager.PERMISSION_GRANTED
        ) {
            return "Çağrı reddetme izni eksik."
        }
        val telecom = context.getSystemService(TelecomManager::class.java)
            ?: return "Telefon yöneticisine ulaşılamadı."
        return try {
            @Suppress("DEPRECATION")
            telecom.endCall()
            SpeakerRouteCoordinator.clearPending()
            "Aramayı kapattım."
        } catch (e: SecurityException) {
            Log.e(TAG, "endCall permission denied", e)
            "Çağrı reddetme izni verilmemiş."
        } catch (e: Exception) {
            Log.e(TAG, "endCall failed", e)
            "Arama sonlandırılamadı."
        }
    }

    private fun dialNumber(phoneNumber: String, speakerphone: Boolean, scope: CoroutineScope) {
        if (speakerphone) {
            SpeakerRouteCoordinator.applySpeakerRouteWithRetries(context, true, scope)
        } else {
            SpeakerRouteCoordinator.clearPending()
        }
        val intent = Intent(Intent.ACTION_CALL, Uri.fromParts("tel", phoneNumber, null)).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            putExtra(TelecomManager.EXTRA_START_CALL_WITH_SPEAKERPHONE, speakerphone)
        }
        context.startActivity(intent)
    }

    private fun hasPermission(permission: String): Boolean =
        ContextCompat.checkSelfPermission(context, permission) == PackageManager.PERMISSION_GRANTED

    companion object {
        private const val TAG = "CallActionExecutor"
    }
}
