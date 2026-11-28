package com.diony.jarvis.wakeword

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.diony.jarvis.config.SettingsStore

class BootCompletedReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        if (intent?.action != Intent.ACTION_BOOT_COMPLETED) return
        val store = SettingsStore(context)
        if (store.isServiceEnabled()) {
            JarvisListenService.startGuard(context)
        }
    }
}
