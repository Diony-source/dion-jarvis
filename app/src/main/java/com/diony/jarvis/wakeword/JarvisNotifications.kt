package com.diony.jarvis.wakeword

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.provider.Settings
import androidx.core.app.NotificationCompat
import com.diony.jarvis.R
import com.diony.jarvis.bridge.OfflineMemoryQueue
import com.diony.jarvis.bridge.PcBridgeClient
import com.diony.jarvis.bridge.PcLinkState
import com.diony.jarvis.config.SettingsStore
import com.diony.jarvis.ui.JarvisOverlayActivity
import com.diony.jarvis.ui.MainActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.launch

object JarvisNotifications {

    const val CHANNEL_ID = "jarvis_guard_channel"
    const val CHANNEL_OVERLAY = "jarvis_overlay_channel"
    const val NOTIFICATION_ID = 4001
    const val OVERLAY_NOTIF_ID = 4002

    fun createChannels(context: Context) {
        val nm = context.getSystemService(NotificationManager::class.java) ?: return
        val guard = NotificationChannel(
            CHANNEL_ID,
            "Jarvis Arka Plan Kalkanı",
            NotificationManager.IMPORTANCE_LOW
        ).apply { description = "Hey Jarvis ses dinleme servisi" }
        val overlay = NotificationChannel(
            CHANNEL_OVERLAY,
            "Jarvis Kilit Ekranı",
            NotificationManager.IMPORTANCE_HIGH
        ).apply { description = "Kilit ekranında Jarvis komuta penceresi" }
        nm.createNotificationChannel(guard)
        nm.createNotificationChannel(overlay)
    }

    fun buildGuardNotification(context: Context, status: String): Notification {
        val openMain = PendingIntent.getActivity(
            context, 100, Intent(context, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE
        )
        val listenNowPi = PendingIntent.getService(
            context, 101,
            Intent(context, JarvisListenService::class.java).setAction(JarvisListenService.ACTION_LISTEN_NOW),
            PendingIntent.FLAG_IMMUTABLE
        )
        val stopPi = PendingIntent.getService(
            context, 102,
            Intent(context, JarvisListenService::class.java).setAction(JarvisListenService.ACTION_STOP),
            PendingIntent.FLAG_IMMUTABLE
        )
        return NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_jarvis_mic)
            .setContentTitle("Dion Jarvis Aktif")
            .setContentText(status)
            .setContentIntent(openMain)
            .setOngoing(true)
            .addAction(0, "Şimdi Dinle", listenNowPi)
            .addAction(0, "Durdur", stopPi)
            .build()
    }

    fun launchOverlayIfPermitted(context: Context) {
        val overlayIntent = Intent(context, JarvisOverlayActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        }
        if (Settings.canDrawOverlays(context)) {
            context.startActivity(overlayIntent)
            return
        }
        val nm = context.getSystemService(NotificationManager::class.java) ?: return
        val pi = PendingIntent.getActivity(
            context, 103, overlayIntent,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        val alert = NotificationCompat.Builder(context, CHANNEL_OVERLAY)
            .setSmallIcon(R.drawable.ic_jarvis_mic)
            .setContentTitle("Jarvis Dinliyor")
            .setContentText("Komutunuz bekleniyor...")
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_CALL)
            .setFullScreenIntent(pi, true)
            .setAutoCancel(true)
            .build()
        nm.notify(OVERLAY_NOTIF_ID, alert)
    }

    fun observePcBridge(
        scope: CoroutineScope,
        settingsStore: SettingsStore,
        offlineQueue: OfflineMemoryQueue,
        pcBridge: PcBridgeClient
    ) {
        scope.launch {
            offlineQueue.pendingCount.collectLatest { count ->
                JarvisHudBus.update { it.copy(offlineQueueCount = count) }
            }
        }
        scope.launch {
            pcBridge.linkState.collectLatest { link ->
                val (connected, label) = when (link) {
                    is PcLinkState.Connected -> true to "PC Bağlı (${link.host})"
                    PcLinkState.Connecting -> false to "PC Bağlanıyor..."
                    PcLinkState.Disconnected -> false to if (settingsStore.current().hasPcConfig()) "PC Çevrimdışı" else "PC Ayarlı Değil"
                }
                JarvisHudBus.update { it.copy(pcConnected = connected, pcHostLabel = label) }
            }
        }
        pcBridge.configureAndConnect(settingsStore.current())
    }
}
