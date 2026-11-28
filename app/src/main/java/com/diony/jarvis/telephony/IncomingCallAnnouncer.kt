package com.diony.jarvis.telephony

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.telephony.TelephonyCallback
import android.telephony.TelephonyManager
import android.util.Log
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CoroutineScope

object IncomingCallStore {
    @Volatile
    var currentCaller: String? = null
}

class IncomingCallAnnouncer(
    private val context: Context,
    private val scope: CoroutineScope,
    private val onCallStateChanged: (Int) -> Unit
) {

    private val telephonyManager = context.getSystemService(TelephonyManager::class.java)
    private var registeredCallback: TelephonyCallback? = null

    fun register() {
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.READ_PHONE_STATE)
            != PackageManager.PERMISSION_GRANTED
        ) {
            Log.w(TAG, "READ_PHONE_STATE not granted; IncomingCallAnnouncer skipped.")
            return
        }
        if (registeredCallback != null) return

        val callback = object : TelephonyCallback(), TelephonyCallback.CallStateListener {
            override fun onCallStateChanged(state: Int) {
                if (state == TelephonyManager.CALL_STATE_OFFHOOK && SpeakerRouteCoordinator.isSpeakerPending()) {
                    SpeakerRouteCoordinator.applySpeakerRouteWithRetries(context, true, scope)
                } else if (state == TelephonyManager.CALL_STATE_IDLE) {
                    SpeakerRouteCoordinator.clearPending()
                }
                onCallStateChanged(state)
            }
        }
        try {
            telephonyManager?.registerTelephonyCallback(context.mainExecutor, callback)
            registeredCallback = callback
        } catch (e: Exception) {
            Log.e(TAG, "Failed to register TelephonyCallback", e)
        }
    }

    fun unregister() {
        val cb = registeredCallback ?: return
        try {
            telephonyManager?.unregisterTelephonyCallback(cb)
        } catch (e: Exception) {
            Log.w(TAG, "Error unregistering TelephonyCallback: ${e.javaClass.simpleName}")
        }
        registeredCallback = null
    }

    companion object {
        private const val TAG = "IncomingCallAnnouncer"
    }
}
