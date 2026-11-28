package com.diony.jarvis.telephony

import android.content.Context
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.util.Log
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

object SpeakerRouteCoordinator {

    private const val TAG = "SpeakerRouteCoord"
    @Volatile
    private var pendingSpeakerOnCall: Boolean = false
    @Volatile
    private var pendingExpiresAtMs: Long = 0L

    fun markSpeakerRequested(enable: Boolean) {
        pendingSpeakerOnCall = enable
        pendingExpiresAtMs = if (enable) System.currentTimeMillis() + 18_000L else 0L
    }

    fun isSpeakerPending(): Boolean {
        if (!pendingSpeakerOnCall) return false
        if (System.currentTimeMillis() > pendingExpiresAtMs) {
            pendingSpeakerOnCall = false
            return false
        }
        return true
    }

    fun clearPending() {
        pendingSpeakerOnCall = false
        pendingExpiresAtMs = 0L
    }

    fun applySpeakerRouteWithRetries(context: Context, enable: Boolean, scope: CoroutineScope) {
        markSpeakerRequested(enable)
        scope.launch(Dispatchers.Main) {
            setSpeakerphone(context, enable, respectCarBluetooth = false)
            if (enable) {
                delay(300L)
                setSpeakerphone(context, true, respectCarBluetooth = false)
                delay(650L)
                setSpeakerphone(context, true, respectCarBluetooth = false)
                delay(900L)
                setSpeakerphone(context, true, respectCarBluetooth = false)
            }
        }
    }

    fun setSpeakerphone(context: Context, enable: Boolean, respectCarBluetooth: Boolean = true): Boolean {
        val audioManager = context.getSystemService(AudioManager::class.java) ?: return false
        return try {
            if (!enable) {
                audioManager.clearCommunicationDevice()
                @Suppress("DEPRECATION")
                audioManager.isSpeakerphoneOn = false
                clearPending()
                return true
            }

            val devices = audioManager.availableCommunicationDevices
            if (respectCarBluetooth) {
                val activeCarBt = devices.firstOrNull {
                    it.type == AudioDeviceInfo.TYPE_BLUETOOTH_SCO ||
                        it.type == AudioDeviceInfo.TYPE_BLE_HEADSET
                }
                if (activeCarBt != null && audioManager.communicationDevice?.id == activeCarBt.id) {
                    Log.i(TAG, "Car Bluetooth communication device active; keeping car audio route.")
                    return true
                }
            }

            val speaker = devices.firstOrNull { it.type == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER }
            if (speaker != null) {
                audioManager.mode = AudioManager.MODE_IN_COMMUNICATION
                val applied = audioManager.setCommunicationDevice(speaker)
                @Suppress("DEPRECATION")
                audioManager.isSpeakerphoneOn = true
                Log.i(TAG, "setCommunicationDevice(BUILTIN_SPEAKER) -> $applied")
                applied
            } else {
                @Suppress("DEPRECATION")
                audioManager.isSpeakerphoneOn = true
                true
            }
        } catch (e: Exception) {
            Log.e(TAG, "Speaker routing error", e)
            false
        }
    }
}
