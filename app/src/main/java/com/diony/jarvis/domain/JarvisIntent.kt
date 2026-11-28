package com.diony.jarvis.domain

sealed class JarvisIntent {
    data class CallContact(val rawQuery: String, val speakerphone: Boolean) : JarvisIntent()
    data class AnswerIncomingCall(val speakerphone: Boolean) : JarvisIntent()
    data object RejectIncomingCall : JarvisIntent()
    data class SwitchSpeakerphone(val enable: Boolean) : JarvisIntent()
    data class ReadWhatsappMessages(val senderQuery: String?) : JarvisIntent()
    data class StartWhatsappReply(
        val senderQuery: String?,
        val initialMessage: String?
    ) : JarvisIntent()
    data object ConfirmPendingAction : JarvisIntent()
    data object CancelPendingAction : JarvisIntent()
    data class ToggleFlashlight(val enable: Boolean) : JarvisIntent()
    data class SetAlarm(val hour: Int, val minute: Int, val label: String = "Jarvis Alarm") : JarvisIntent()
    data class SetTimer(val durationSeconds: Int, val label: String = "Jarvis Sayaç") : JarvisIntent()
    data class QueryStatus(val askTime: Boolean, val askBattery: Boolean) : JarvisIntent()
    data class AdjustVolume(val direction: Int, val maxOut: Boolean = false) : JarvisIntent()
    data class OpenAppOrMap(val query: String, val isNavigation: Boolean) : JarvisIntent()
    data class PlayMedia(val query: String, val platform: String) : JarvisIntent()
    data class MediaControl(val action: String) : JarvisIntent()
    data class SaveNote(val content: String) : JarvisIntent()
    data class SaveTask(val title: String) : JarvisIntent()
    data class ReadMemory(val query: String) : JarvisIntent()
    data class ForwardToPc(val command: String) : JarvisIntent()
    data class GeneralQuestion(val prompt: String) : JarvisIntent()
}
