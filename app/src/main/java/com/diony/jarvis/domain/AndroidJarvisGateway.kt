package com.diony.jarvis.domain

import android.content.Context
import com.diony.jarvis.ai.GeminiClient
import com.diony.jarvis.system.SystemCommandExecutor
import com.diony.jarvis.telephony.CallActionExecutor
import com.diony.jarvis.telephony.SpeakerRouteCoordinator
import com.diony.jarvis.whatsapp.WhatsappNotificationService
import com.diony.jarvis.whatsapp.WhatsappRepository
import kotlinx.coroutines.CoroutineScope

class AndroidJarvisGateway(
    private val context: Context,
    private val scope: CoroutineScope,
    private val geminiClient: GeminiClient = GeminiClient()
) : JarvisActionGateway {

    private val callExecutor = CallActionExecutor(context)
    private val systemExecutor = SystemCommandExecutor(context)

    override fun placeCall(query: String, speakerphone: Boolean): String {
        return when (val outcome = callExecutor.placeCall(query, speakerphone, scope)) {
            is CallActionExecutor.CallOutcome.Spoken -> outcome.message
            is CallActionExecutor.CallOutcome.NeedsClarification -> outcome.message
        }
    }

    override fun answerIncomingCall(speakerphone: Boolean): String =
        callExecutor.answerCall(speakerphone, scope)

    override fun rejectIncomingCall(): String =
        callExecutor.rejectCall()

    override fun switchSpeakerphone(enable: Boolean): String {
        val ok = SpeakerRouteCoordinator.setSpeakerphone(context, enable, respectCarBluetooth = false)
        return when {
            ok && enable -> "Hoparlöre geçtim."
            ok && !enable -> "Ahizeye geçtim."
            else -> "Ses çıkışını değiştiremedim."
        }
    }

    override fun latestWhatsapp(senderQuery: String?): WhatsappMessagePreview? {
        val msg = WhatsappRepository.latest(senderQuery) ?: return null
        return WhatsappMessagePreview(id = msg.id, senderName = msg.senderName, text = msg.text)
    }

    override fun sendWhatsappReply(messageId: String, replyText: String): Boolean {
        val target = WhatsappRepository.messages.value.firstOrNull { it.id == messageId } ?: return false
        return WhatsappNotificationService.sendConfirmedReply(context, target, replyText)
    }

    override fun toggleFlashlight(enable: Boolean): String = systemExecutor.toggleFlashlight(enable)

    override fun setAlarm(hour: Int, minute: Int, label: String): String =
        systemExecutor.setAlarm(hour, minute, label)

    override fun setTimer(seconds: Int, label: String): String =
        systemExecutor.setTimer(seconds, label)

    override fun queryStatus(askTime: Boolean, askBattery: Boolean): String =
        systemExecutor.queryStatus(askTime, askBattery)

    override fun adjustVolume(direction: Int, maxOut: Boolean): String =
        systemExecutor.adjustVolume(direction, maxOut)

    override fun openAppOrMap(query: String, isNavigation: Boolean): String =
        systemExecutor.openAppOrNavigation(query, isNavigation)

    override suspend fun askGemini(apiKey: String, userName: String, prompt: String): String {
        return when (val result = geminiClient.ask(apiKey, userName, prompt)) {
            is GeminiClient.ApiResult.Success -> result.text
            is GeminiClient.ApiResult.Error -> result.message
        }
    }
}
