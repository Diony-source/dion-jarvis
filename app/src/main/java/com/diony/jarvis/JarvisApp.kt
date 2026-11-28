package com.diony.jarvis

import android.app.Application
import com.diony.jarvis.config.SettingsStore

class JarvisApp : Application() {
    lateinit var settingsStore: SettingsStore
        private set

    override fun onCreate() {
        super.onCreate()
        settingsStore = SettingsStore(this)
    }
}
