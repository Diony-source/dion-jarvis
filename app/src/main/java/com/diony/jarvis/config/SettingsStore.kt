package com.diony.jarvis.config

import android.content.Context
import android.content.SharedPreferences
import android.util.Log
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

class SettingsStore(context: Context) {

    private val appContext = context.applicationContext
    private val plainPrefs: SharedPreferences =
        appContext.getSharedPreferences(PLAIN_PREFS_NAME, Context.MODE_PRIVATE)
    private val secretPrefs: SharedPreferences = createSecretPrefs(appContext)

    private val _settings = MutableStateFlow(loadFromPrefs())
    val settings: StateFlow<JarvisSettings> = _settings.asStateFlow()

    fun current(): JarvisSettings = _settings.value

    fun update(transform: (JarvisSettings) -> JarvisSettings) {
        val updated = transform(_settings.value).let { s ->
            s.copy(
                userName = s.userName.trim().ifEmpty { "Dion" },
                geminiApiKey = s.geminiApiKey.trim(),
                wakeWordThreshold = s.wakeWordThreshold.coerceIn(0.05f, 0.70f),
                pcTailscaleHost = s.pcTailscaleHost.trim(),
                pcLanHost = s.pcLanHost.trim(),
                pcPort = s.pcPort.coerceIn(1024, 65535),
                pcPairToken = s.pcPairToken.trim(),
                pcJarvisId = s.pcJarvisId.trim()
            )
        }
        plainPrefs.edit()
            .putString(KEY_USER_NAME, updated.userName)
            .putFloat(KEY_THRESHOLD, updated.wakeWordThreshold)
            .putBoolean(KEY_ANNOUNCE_CALLS, updated.announceIncomingCalls)
            .putBoolean(KEY_ANNOUNCE_WA, updated.announceWhatsappSender)
            .putBoolean(KEY_LISTEN_LOCKSCREEN, updated.listenOnLockScreen)
            .putString(KEY_PC_TAILSCALE, updated.pcTailscaleHost)
            .putString(KEY_PC_LAN, updated.pcLanHost)
            .putInt(KEY_PC_PORT, updated.pcPort)
            .putString(KEY_PC_JARVIS_ID, updated.pcJarvisId)
            .apply()
        secretPrefs.edit()
            .putString(KEY_GEMINI_API, updated.geminiApiKey)
            .putString(KEY_PC_TOKEN, updated.pcPairToken)
            .apply()
        _settings.value = updated
    }

    fun isServiceEnabled(): Boolean = plainPrefs.getBoolean(KEY_SERVICE_ENABLED, false)

    fun setServiceEnabled(enabled: Boolean) {
        plainPrefs.edit().putBoolean(KEY_SERVICE_ENABLED, enabled).apply()
    }

    private fun loadFromPrefs(): JarvisSettings {
        return JarvisSettings(
            userName = plainPrefs.getString(KEY_USER_NAME, "Dion") ?: "Dion",
            geminiApiKey = secretPrefs.getString(KEY_GEMINI_API, "") ?: "",
            wakeWordThreshold = plainPrefs.getFloat(KEY_THRESHOLD, 0.12f).coerceIn(0.05f, 0.70f),
            announceIncomingCalls = plainPrefs.getBoolean(KEY_ANNOUNCE_CALLS, true),
            announceWhatsappSender = plainPrefs.getBoolean(KEY_ANNOUNCE_WA, true),
            listenOnLockScreen = plainPrefs.getBoolean(KEY_LISTEN_LOCKSCREEN, true),
            pcTailscaleHost = plainPrefs.getString(KEY_PC_TAILSCALE, "") ?: "",
            pcLanHost = plainPrefs.getString(KEY_PC_LAN, "") ?: "",
            pcPort = plainPrefs.getInt(KEY_PC_PORT, 8765),
            pcPairToken = secretPrefs.getString(KEY_PC_TOKEN, "") ?: "",
            pcJarvisId = plainPrefs.getString(KEY_PC_JARVIS_ID, "") ?: ""
        )
    }

    private fun createSecretPrefs(ctx: Context): SharedPreferences {
        return try {
            val masterKey = MasterKey.Builder(ctx)
                .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
                .build()
            EncryptedSharedPreferences.create(
                ctx,
                SECRET_PREFS_NAME,
                masterKey,
                EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
                EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
            )
        } catch (e: Exception) {
            Log.w(TAG, "EncryptedSharedPreferences unavailable: ${e.javaClass.simpleName}")
            ctx.getSharedPreferences(SECRET_FALLBACK_NAME, Context.MODE_PRIVATE)
        }
    }

    companion object {
        private const val TAG = "SettingsStore"
        private const val PLAIN_PREFS_NAME = "jarvis_prefs"
        private const val SECRET_PREFS_NAME = "jarvis_secure_prefs"
        private const val SECRET_FALLBACK_NAME = "jarvis_secure_fallback"
        private const val KEY_USER_NAME = "user_name"
        private const val KEY_GEMINI_API = "gemini_api_key"
        private const val KEY_THRESHOLD = "wake_threshold"
        private const val KEY_ANNOUNCE_CALLS = "announce_calls"
        private const val KEY_ANNOUNCE_WA = "announce_whatsapp"
        private const val KEY_LISTEN_LOCKSCREEN = "listen_lockscreen"
        private const val KEY_SERVICE_ENABLED = "service_enabled"
        private const val KEY_PC_TAILSCALE = "pc_tailscale_host"
        private const val KEY_PC_LAN = "pc_lan_host"
        private const val KEY_PC_PORT = "pc_port"
        private const val KEY_PC_TOKEN = "pc_pair_token"
        private const val KEY_PC_JARVIS_ID = "pc_jarvis_id"
    }
}
