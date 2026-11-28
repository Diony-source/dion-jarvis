package com.diony.jarvis.config

data class JarvisSettings(
    val userName: String = "Dion",
    val geminiApiKey: String = "",
    val wakeWordThreshold: Float = 0.18f,
    val announceIncomingCalls: Boolean = true,
    val announceWhatsappSender: Boolean = true,
    val listenOnLockScreen: Boolean = true,
    val pcTailscaleHost: String = "",
    val pcLanHost: String = "",
    val pcPort: Int = 8765,
    val pcPairToken: String = ""
) {
    fun maskedApiKey(): String {
        val trimmed = geminiApiKey.trim()
        if (trimmed.isEmpty()) return "Ayarlı değil"
        if (trimmed.length <= 8) return "••••"
        return "${trimmed.take(4)}••••${trimmed.takeLast(4)}"
    }

    fun hasPcConfig(): Boolean =
        pcPairToken.isNotBlank() && (pcTailscaleHost.isNotBlank() || pcLanHost.isNotBlank())
}
