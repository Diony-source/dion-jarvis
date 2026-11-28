package com.diony.jarvis.domain

import com.diony.jarvis.config.JarvisSettings

data class PendingWhatsappDraft(
    val senderName: String,
    val messageId: String,
    val draftText: String
)

data class WhatsappMessagePreview(
    val id: String,
    val senderName: String,
    val text: String
)

interface JarvisActionGateway {
    fun placeCall(query: String, speakerphone: Boolean): String
    fun answerIncomingCall(speakerphone: Boolean): String
    fun rejectIncomingCall(): String
    fun switchSpeakerphone(enable: Boolean): String
    fun latestWhatsapp(senderQuery: String?): WhatsappMessagePreview?
    fun sendWhatsappReply(messageId: String, replyText: String): Boolean
    fun toggleFlashlight(enable: Boolean): String
    fun setAlarm(hour: Int, minute: Int, label: String): String
    fun setTimer(seconds: Int, label: String): String
    fun queryStatus(askTime: Boolean, askBattery: Boolean): String
    fun adjustVolume(direction: Int, maxOut: Boolean): String
    fun openAppOrMap(query: String, isNavigation: Boolean): String
    fun playMedia(query: String, platform: String): String = openAppOrMap("$platform $query", false)
    fun controlMedia(action: String): String = "Medya kontrolü yapıldı."
    fun saveNoteToPc(content: String): Boolean = false
    fun saveTaskToPc(title: String): Boolean = false
    suspend fun forwardToPc(command: String): String? = null
    fun logTurnToPc(userText: String, jarvisReply: String) = Unit
    suspend fun askGemini(apiKey: String, userName: String, prompt: String): String
}

class ConversationCoordinator(private val gateway: JarvisActionGateway) {

    sealed class DialogState {
        data object Idle : DialogState()
        data object AwaitingIncomingCallDecision : DialogState()
        data class AwaitingWhatsappDictation(val target: WhatsappMessagePreview) : DialogState()
        data class AwaitingWhatsappConfirmation(val draft: PendingWhatsappDraft) : DialogState()
    }

    data class TurnResult(
        val spokenResponse: String,
        val shouldFollowUpListen: Boolean = false,
        val pendingDraft: PendingWhatsappDraft? = null
    )

    var state: DialogState = DialogState.Idle
        private set

    fun activePendingDraft(): PendingWhatsappDraft? =
        (state as? DialogState.AwaitingWhatsappConfirmation)?.draft

    fun reset() {
        state = DialogState.Idle
    }

    fun startIncomingCallPrompt(callerName: String?): TurnResult {
        state = DialogState.AwaitingIncomingCallDecision
        val label = callerName?.takeIf { it.isNotBlank() } ?: "Birisi"
        return TurnResult(
            spokenResponse = "$label arıyor. Hoparlörde açayım mı?",
            shouldFollowUpListen = true
        )
    }

    suspend fun handleUserUtterance(rawText: String, settings: JarvisSettings): TurnResult {
        val trimmed = rawText.trim()
        if (trimmed.isEmpty()) {
            return TurnResult("Seni duyamadım ${settings.userName}.")
        }

        val currentState = state
        if (currentState is DialogState.AwaitingIncomingCallDecision) {
            state = DialogState.Idle
            return when (TurkishIntentParser.parse(trimmed, hasPendingConfirmation = true)) {
                is JarvisIntent.ConfirmPendingAction, is JarvisIntent.AnswerIncomingCall ->
                    TurnResult(gateway.answerIncomingCall(speakerphone = true))
                is JarvisIntent.CancelPendingAction, is JarvisIntent.RejectIncomingCall ->
                    TurnResult(gateway.rejectIncomingCall())
                else -> executeFreshIntent(TurkishIntentParser.parse(trimmed), settings)
            }
        }
        if (currentState is DialogState.AwaitingWhatsappDictation) {
            val intentCheck = TurkishIntentParser.parse(trimmed, hasPendingConfirmation = true)
            if (intentCheck is JarvisIntent.CancelPendingAction) {
                state = DialogState.Idle
                return TurnResult("WhatsApp yanıtını iptal ettim.")
            }
            val draft = PendingWhatsappDraft(
                senderName = currentState.target.senderName,
                messageId = currentState.target.id,
                draftText = trimmed
            )
            state = DialogState.AwaitingWhatsappConfirmation(draft)
            return TurnResult(
                spokenResponse = "${draft.senderName} kişisine şöyle yazıyorum: $trimmed. Göndereyim mi?",
                shouldFollowUpListen = true,
                pendingDraft = draft
            )
        }

        if (currentState is DialogState.AwaitingWhatsappConfirmation) {
            return when (TurkishIntentParser.parse(trimmed, hasPendingConfirmation = true)) {
                is JarvisIntent.ConfirmPendingAction -> confirmDraft()
                is JarvisIntent.CancelPendingAction -> cancelDraft()
                else -> TurnResult(
                    spokenResponse = "Anlayamadım. Göndermemi istersen gönder, vazgeçtiysen iptal de.",
                    shouldFollowUpListen = true,
                    pendingDraft = currentState.draft
                )
            }
        }

        return executeFreshIntent(TurkishIntentParser.parse(trimmed), settings)
    }

    fun confirmDraft(): TurnResult {
        val current = state as? DialogState.AwaitingWhatsappConfirmation
            ?: return TurnResult("Bekleyen bir mesaj taslağı yok.")
        state = DialogState.Idle
        val ok = gateway.sendWhatsappReply(current.draft.messageId, current.draft.draftText)
        val response = if (ok) {
            "${current.draft.senderName} kişisine mesajın gönderildi."
        } else {
            "Mesaj gönderilemedi; WhatsApp bildirimi kapanmış olabilir."
        }
        return TurnResult(response)
    }

    fun cancelDraft(): TurnResult {
        state = DialogState.Idle
        return TurnResult("İptal ettim, göndermedim.")
    }

    private suspend fun executeFreshIntent(intent: JarvisIntent, settings: JarvisSettings): TurnResult {
        return when (intent) {
            is JarvisIntent.CallContact -> TurnResult(gateway.placeCall(intent.rawQuery, intent.speakerphone))
            is JarvisIntent.AnswerIncomingCall -> TurnResult(gateway.answerIncomingCall(intent.speakerphone))
            is JarvisIntent.RejectIncomingCall -> TurnResult(gateway.rejectIncomingCall())
            is JarvisIntent.SwitchSpeakerphone -> TurnResult(gateway.switchSpeakerphone(intent.enable))
            is JarvisIntent.ReadWhatsappMessages -> handleReadWhatsapp(intent.senderQuery)
            is JarvisIntent.StartWhatsappReply -> handleStartReply(intent.senderQuery, intent.initialMessage)
            is JarvisIntent.ConfirmPendingAction -> TurnResult("Onay bekleyen bir işlem yok.")
            is JarvisIntent.CancelPendingAction -> TurnResult("Aktif bir işlem yok.")
            is JarvisIntent.ToggleFlashlight -> TurnResult(gateway.toggleFlashlight(intent.enable))
            is JarvisIntent.SetAlarm -> TurnResult(gateway.setAlarm(intent.hour, intent.minute, intent.label))
            is JarvisIntent.SetTimer -> TurnResult(gateway.setTimer(intent.durationSeconds, intent.label))
            is JarvisIntent.QueryStatus -> TurnResult(gateway.queryStatus(intent.askTime, intent.askBattery))
            is JarvisIntent.AdjustVolume -> TurnResult(gateway.adjustVolume(intent.direction, intent.maxOut))
            is JarvisIntent.OpenAppOrMap -> TurnResult(gateway.openAppOrMap(intent.query, intent.isNavigation))
            is JarvisIntent.PlayMedia -> TurnResult(gateway.playMedia(intent.query, intent.platform))
            is JarvisIntent.MediaControl -> TurnResult(gateway.controlMedia(intent.action))
            is JarvisIntent.SaveNote -> {
                val synced = gateway.saveNoteToPc(intent.content)
                val msg = if (synced) "Notunu PC hafızasına kaydettim: ${intent.content}"
                else "Notunu telefona kaydettim, PC bağlanınca aktaracağım."
                TurnResult(msg)
            }
            is JarvisIntent.SaveTask -> {
                val synced = gateway.saveTaskToPc(intent.title)
                val msg = if (synced) "Görev listene ekledim: ${intent.title}"
                else "Görevi kuyruğa aldım, PC bağlanınca aktaracağım."
                TurnResult(msg)
            }
            is JarvisIntent.ReadMemory -> {
                val pcReply = gateway.forwardToPc(intent.query)
                TurnResult(pcReply ?: "Ortak hafızayı okumak için PC bağlantısı şu an çevrimdışı.")
            }
            is JarvisIntent.ForwardToPc -> {
                val pcReply = gateway.forwardToPc(intent.command)
                TurnResult(pcReply ?: "Bilgisayara ulaşılamadı. Tailscale veya Wi-Fi köprüsünü kontrol et.")
            }
            is JarvisIntent.GeneralQuestion -> {
                val pcReply = gateway.forwardToPc(intent.prompt)
                val reply = if (!pcReply.isNullOrBlank()) pcReply else {
                    gateway.askGemini(settings.geminiApiKey, settings.userName, intent.prompt).also {
                        gateway.logTurnToPc(intent.prompt, it)
                    }
                }
                TurnResult(reply)
            }
        }
    }

    private fun handleReadWhatsapp(senderQuery: String?): TurnResult {
        val msg = gateway.latestWhatsapp(senderQuery)
            ?: return TurnResult("Okunacak yeni WhatsApp bildirimi bulunamadı.")
        return TurnResult(
            spokenResponse = "${msg.senderName} şunu yazdı: ${msg.text}. Cevap yazmamı ister misin?",
            shouldFollowUpListen = false
        )
    }

    private fun handleStartReply(senderQuery: String?, initialMessage: String?): TurnResult {
        val target = gateway.latestWhatsapp(senderQuery)
            ?: return TurnResult("Yanıt verilecek güncel bir WhatsApp mesajı bulamadım.")
        if (initialMessage.isNullOrBlank()) {
            state = DialogState.AwaitingWhatsappDictation(target)
            return TurnResult(
                spokenResponse = "${target.senderName} için ne yazmamı istersin?",
                shouldFollowUpListen = true
            )
        }
        val draft = PendingWhatsappDraft(
            senderName = target.senderName,
            messageId = target.id,
            draftText = initialMessage.trim()
        )
        state = DialogState.AwaitingWhatsappConfirmation(draft)
        return TurnResult(
            spokenResponse = "${draft.senderName} kişisine şöyle yazıyorum: ${draft.draftText}. Göndereyim mi?",
            shouldFollowUpListen = true,
            pendingDraft = draft
        )
    }
}
