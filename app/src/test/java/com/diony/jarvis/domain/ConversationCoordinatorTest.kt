package com.diony.jarvis.domain

import com.diony.jarvis.config.JarvisSettings
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ConversationCoordinatorTest {

    private class FakeGateway : JarvisActionGateway {
        val sentReplies = mutableListOf<Pair<String, String>>()
        var latestMsg: WhatsappMessagePreview? = WhatsappMessagePreview("msg-1", "Eren Abi", "Neredesin?")

        override fun placeCall(query: String, speakerphone: Boolean) = "Calling $query ($speakerphone)"
        override fun answerIncomingCall(speakerphone: Boolean) = "Answered"
        override fun rejectIncomingCall() = "Rejected"
        override fun switchSpeakerphone(enable: Boolean) = "Speaker=$enable"
        override fun latestWhatsapp(senderQuery: String?) = latestMsg
        override fun sendWhatsappReply(messageId: String, replyText: String): Boolean {
            sentReplies.add(messageId to replyText)
            return true
        }
        override fun toggleFlashlight(enable: Boolean) = "Torch=$enable"
        override fun setAlarm(hour: Int, minute: Int, label: String) = "Alarm $hour:$minute"
        override fun setTimer(seconds: Int, label: String) = "Timer $seconds"
        override fun queryStatus(askTime: Boolean, askBattery: Boolean) = "Saat 17:30"
        override fun adjustVolume(direction: Int, maxOut: Boolean) = "Vol"
        override fun openAppOrMap(query: String, isNavigation: Boolean) = "Open $query"
        override fun saveNoteToPc(content: String) = true
        override fun saveTaskToPc(title: String) = true
        override suspend fun forwardToPc(command: String) = "PC:$command"
        override suspend fun askGemini(apiKey: String, userName: String, prompt: String) = "Gemini: $prompt"
    }

    @Test
    fun neverSendsWhatsappReplyUntilExplicitConfirm() = runTest {
        val gateway = FakeGateway()
        val coordinator = ConversationCoordinator(gateway)
        val settings = JarvisSettings(userName = "Dion")

        val step1 = coordinator.handleUserUtterance("Son mesajı oku", settings)
        assertTrue(step1.spokenResponse.contains("Neredesin?"))
        assertTrue(gateway.sentReplies.isEmpty())

        val step2 = coordinator.handleUserUtterance("cevap yaz", settings)
        assertTrue(step2.shouldFollowUpListen)
        assertTrue(gateway.sentReplies.isEmpty())

        val step3 = coordinator.handleUserUtterance("10 dakikaya geliyorum", settings)
        assertTrue(step3.shouldFollowUpListen)
        assertNotNull(step3.pendingDraft)
        assertTrue(step3.spokenResponse.contains("Göndereyim mi"))
        assertTrue(gateway.sentReplies.isEmpty())

        val step4 = coordinator.handleUserUtterance("gönder", settings)
        assertNull(step4.pendingDraft)
        assertEquals(1, gateway.sentReplies.size)
        assertEquals("msg-1" to "10 dakikaya geliyorum", gateway.sentReplies.first())
    }

    @Test
    fun cancelAbortsWithoutSending() = runTest {
        val gateway = FakeGateway()
        val coordinator = ConversationCoordinator(gateway)
        val settings = JarvisSettings(userName = "Dion")

        val draftTurn = coordinator.handleUserUtterance("cevap yaz yoldayım", settings)
        assertNotNull(draftTurn.pendingDraft)

        val cancelTurn = coordinator.handleUserUtterance("iptal", settings)
        assertNull(cancelTurn.pendingDraft)
        assertTrue(gateway.sentReplies.isEmpty())
        assertTrue(cancelTurn.spokenResponse.contains("İptal"))
    }

    @Test
    fun incomingCallPromptAnswersOnEvetAndRejectsOnHayir() = runTest {
        val gateway = FakeGateway()
        val coordinator = ConversationCoordinator(gateway)
        val settings = JarvisSettings(userName = "Dion")

        val prompt1 = coordinator.startIncomingCallPrompt("Eren Abi")
        assertTrue(prompt1.spokenResponse.contains("Eren Abi arıyor"))
        val ans = coordinator.handleUserUtterance("evet", settings)
        assertEquals("Answered", ans.spokenResponse)

        coordinator.startIncomingCallPrompt("Bilinmeyen")
        val rej = coordinator.handleUserUtterance("hayır", settings)
        assertEquals("Rejected", rej.spokenResponse)
    }

    @Test
    fun syncsNoteAndForwardsPcCommand() = runTest {
        val gateway = FakeGateway()
        val coordinator = ConversationCoordinator(gateway)
        val settings = JarvisSettings(userName = "Dion")

        val noteRes = coordinator.handleUserUtterance("Not al toplantı saat 3", settings)
        assertTrue(noteRes.spokenResponse.contains("PC hafızasına"))

        val pcRes = coordinator.handleUserUtterance("bilgisayarda spotify aç", settings)
        assertEquals("PC:bilgisayarda spotify aç", pcRes.spokenResponse)
    }
}
