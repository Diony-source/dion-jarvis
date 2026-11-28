package com.diony.jarvis.system

import android.content.Context
import android.content.Intent
import android.hardware.camera2.CameraManager
import android.media.AudioManager
import android.net.Uri
import android.os.BatteryManager
import android.provider.AlarmClock
import android.util.Log
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class SystemCommandExecutor(private val context: Context) {

    fun toggleFlashlight(enable: Boolean): String {
        return try {
            val camManager = context.getSystemService(CameraManager::class.java)
            val cameraId = camManager?.cameraIdList?.firstOrNull()
                ?: return "Cihazda kamera flaşı bulunamadı."
            camManager.setTorchMode(cameraId, enable)
            if (enable) "Feneri açtım." else "Feneri kapattım."
        } catch (e: Exception) {
            Log.e(TAG, "Torch error", e)
            "Fener kontrol edilemedi."
        }
    }

    fun setAlarm(hour: Int, minute: Int, label: String): String {
        val intent = Intent(AlarmClock.ACTION_SET_ALARM).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            putExtra(AlarmClock.EXTRA_HOUR, hour)
            putExtra(AlarmClock.EXTRA_MINUTES, minute)
            putExtra(AlarmClock.EXTRA_MESSAGE, label)
            putExtra(AlarmClock.EXTRA_SKIP_UI, true)
        }
        return try {
            context.startActivity(intent)
            String.format(Locale("tr", "TR"), "Saat %02d:%02d için alarm kurdum.", hour, minute)
        } catch (e: Exception) {
            Log.e(TAG, "Alarm error", e)
            "Alarm uygulaması başlatılamadı."
        }
    }

    fun setTimer(seconds: Int, label: String): String {
        val intent = Intent(AlarmClock.ACTION_SET_TIMER).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            putExtra(AlarmClock.EXTRA_LENGTH, seconds)
            putExtra(AlarmClock.EXTRA_MESSAGE, label)
            putExtra(AlarmClock.EXTRA_SKIP_UI, true)
        }
        return try {
            context.startActivity(intent)
            val mins = seconds / 60
            val rem = seconds % 60
            if (mins > 0 && rem == 0) "$mins dakikalık zamanlayıcı başlattım."
            else "$seconds saniyelik zamanlayıcı başlattım."
        } catch (e: Exception) {
            Log.e(TAG, "Timer error", e)
            "Zamanlayıcı başlatılamadı."
        }
    }

    fun queryStatus(askTime: Boolean, askBattery: Boolean): String {
        val parts = mutableListOf<String>()
        if (askTime || !askBattery) {
            val timeStr = SimpleDateFormat("HH:mm", Locale("tr", "TR")).format(Date())
            parts.add("Saat $timeStr")
        }
        if (askBattery) {
            val bm = context.getSystemService(BatteryManager::class.java)
            val pct = bm?.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY) ?: -1
            if (pct >= 0) parts.add("şarjın yüzde $pct")
        }
        return parts.joinToString(", ") + "."
    }

    fun adjustVolume(direction: Int, maxOut: Boolean): String {
        val audio = context.getSystemService(AudioManager::class.java) ?: return "Ses yöneticisi bulunamadı."
        return try {
            if (maxOut) {
                val max = audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
                audio.setStreamVolume(AudioManager.STREAM_MUSIC, max, 0)
                "Medya sesini en yükseğe aldım."
            } else {
                val flag = if (direction >= 0) AudioManager.ADJUST_RAISE else AudioManager.ADJUST_LOWER
                audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, flag, AudioManager.FLAG_SHOW_UI)
                if (direction >= 0) "Sesi yükselttim." else "Sesi kıstım."
            }
        } catch (e: Exception) {
            Log.e(TAG, "Volume adjust error", e)
            "Ses seviyesi değiştirilemedi."
        }
    }

    fun openAppOrNavigation(query: String, isNavigation: Boolean): String {
        if (isNavigation) {
            val uri = Uri.parse("google.navigation:q=${Uri.encode(query)}")
            val navIntent = Intent(Intent.ACTION_VIEW, uri).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                setPackage("com.google.android.apps.maps")
            }
            return try {
                context.startActivity(navIntent)
                "$query için yol tarifi başlatılıyor."
            } catch (e: Exception) {
                Log.w(TAG, "Google Maps navigation failed, trying generic map URI", e)
                val fallback = Intent(Intent.ACTION_VIEW, Uri.parse("geo:0,0?q=${Uri.encode(query)}")).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                try {
                    context.startActivity(fallback)
                    "$query haritada açılıyor."
                } catch (_: Exception) {
                    "Harita uygulaması bulunamadı."
                }
            }
        }

        val pm = context.packageManager
        val launchable = pm.getInstalledApplications(0).firstOrNull { appInfo ->
            val label = pm.getApplicationLabel(appInfo).toString()
            label.contains(query, ignoreCase = true)
        }
        val launchIntent = launchable?.let { pm.getLaunchIntentForPackage(it.packageName) }
        return if (launchIntent != null) {
            launchIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            context.startActivity(launchIntent)
            "$query açılıyor."
        } else {
            "$query uygulaması cihazda bulunamadı."
        }
    }

    companion object {
        private const val TAG = "SystemCmdExecutor"
    }
}
