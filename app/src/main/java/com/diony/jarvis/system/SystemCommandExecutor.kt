package com.diony.jarvis.system

import android.app.SearchManager
import android.content.Context
import android.content.Intent
import android.hardware.camera2.CameraManager
import android.media.AudioManager
import android.net.Uri
import android.os.BatteryManager
import android.provider.AlarmClock
import android.provider.MediaStore
import android.util.Log
import android.view.KeyEvent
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

    fun playMedia(query: String, platform: String): String {
        val clean = query.trim()
        if (clean.isEmpty()) return openAppOrNavigation(platform, isNavigation = false)
        if (platform == "youtube") {
            val ytIntent = Intent(Intent.ACTION_SEARCH).apply {
                setPackage("com.google.android.youtube")
                putExtra(SearchManager.QUERY, clean)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            return try {
                context.startActivity(ytIntent)
                "YouTube'da $clean açılıyor."
            } catch (_: Exception) {
                val web = Intent(Intent.ACTION_VIEW, Uri.parse("https://www.youtube.com/results?search_query=${Uri.encode(clean)}")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                context.startActivity(web)
                "YouTube'da $clean açılıyor."
            }
        }
        val playIntent = Intent(MediaStore.INTENT_ACTION_MEDIA_PLAY_FROM_SEARCH).apply {
            setPackage("com.spotify.music")
            putExtra(MediaStore.EXTRA_MEDIA_FOCUS, "vnd.android.cursor.item/*")
            putExtra(SearchManager.QUERY, clean)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        return try {
            context.startActivity(playIntent)
            "Spotify'da $clean çalınıyor."
        } catch (e: Exception) {
            Log.w(TAG, "Spotify direct play failed, trying spotify URI", e)
            try {
                context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("spotify:search:${Uri.encode(clean)}")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                "Spotify'da $clean aranıyor."
            } catch (_: Exception) {
                context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://open.spotify.com/search/${Uri.encode(clean)}")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                "Spotify'da $clean açılıyor."
            }
        }
    }

    fun controlMedia(action: String): String {
        val audio = context.getSystemService(AudioManager::class.java) ?: return "Medya kontrolü kullanılamıyor."
        val keyCode = when (action) {
            "next" -> KeyEvent.KEYCODE_MEDIA_NEXT
            "prev" -> KeyEvent.KEYCODE_MEDIA_PREVIOUS
            else -> KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE
        }
        audio.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, keyCode))
        audio.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_UP, keyCode))
        return when (action) {
            "next" -> "Sonraki şarkıya geçildi."
            "prev" -> "Önceki şarkıya geçildi."
            else -> "Medya oynatma değiştirildi."
        }
    }

    companion object {
        private const val TAG = "SystemCmdExecutor"
    }
}
