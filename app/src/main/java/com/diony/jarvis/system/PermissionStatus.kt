package com.diony.jarvis.system

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.provider.Settings
import androidx.core.content.ContextCompat
import com.diony.jarvis.telephony.JarvisAccessibilityService
import com.diony.jarvis.whatsapp.WhatsappNotificationService

object PermissionStatus {

    fun runtimePermissions(): Array<String> {
        val list = mutableListOf(
            Manifest.permission.RECORD_AUDIO,
            Manifest.permission.CALL_PHONE,
            Manifest.permission.ANSWER_PHONE_CALLS,
            Manifest.permission.READ_PHONE_STATE,
            Manifest.permission.READ_CALL_LOG,
            Manifest.permission.READ_CONTACTS
        )
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            list.add(Manifest.permission.POST_NOTIFICATIONS)
        }
        return list.toTypedArray()
    }

    fun runtimeGranted(context: Context): Boolean =
        runtimePermissions().all {
            ContextCompat.checkSelfPermission(context, it) == PackageManager.PERMISSION_GRANTED
        }

    fun notificationAccess(context: Context): Boolean =
        WhatsappNotificationService.isEnabled(context)

    fun accessibility(context: Context): Boolean =
        JarvisAccessibilityService.isEnabled(context)

    fun overlay(context: Context): Boolean =
        Settings.canDrawOverlays(context)

    fun battery(context: Context): Boolean =
        XiaomiPermissionHelper.isBatteryOptimizationIgnored(context)

    fun allGranted(context: Context): Boolean =
        runtimeGranted(context) &&
            notificationAccess(context) &&
            accessibility(context) &&
            overlay(context) &&
            battery(context)
}
