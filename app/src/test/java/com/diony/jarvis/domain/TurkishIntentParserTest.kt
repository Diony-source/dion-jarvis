package com.diony.jarvis.domain

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TurkishIntentParserTest {

    @Test
    fun parsesCallWithSpeakerphoneVariations() {
        val i1 = TurkishIntentParser.parse("Eren abimi hoparlörde ara")
        assertTrue(i1 is JarvisIntent.CallContact)
        assertEquals("eren abimi", (i1 as JarvisIntent.CallContact).rawQuery)
        assertTrue(i1.speakerphone)

        val i2 = TurkishIntentParser.parse("hoparlör açık Eren'i ara")
        assertTrue(i2 is JarvisIntent.CallContact)
        assertEquals("eren i", (i2 as JarvisIntent.CallContact).rawQuery)
        assertTrue(i2.speakerphone)
    }

    @Test
    fun parsesIncomingCallAnswerRejectAndSpeakerSwitch() {
        val ans = TurkishIntentParser.parse("hoparlörde aç")
        assertTrue(ans is JarvisIntent.AnswerIncomingCall)
        assertTrue((ans as JarvisIntent.AnswerIncomingCall).speakerphone)

        assertEquals(JarvisIntent.RejectIncomingCall, TurkishIntentParser.parse("meşgule at"))
        assertEquals(JarvisIntent.SwitchSpeakerphone(true), TurkishIntentParser.parse("hoparlöre geç"))
        assertEquals(JarvisIntent.SwitchSpeakerphone(false), TurkishIntentParser.parse("ahizeye geç"))
    }

    @Test
    fun parsesWhatsappReadAndReply() {
        val read = TurkishIntentParser.parse("Son WhatsApp mesajını oku")
        assertTrue(read is JarvisIntent.ReadWhatsappMessages)
        assertNull((read as JarvisIntent.ReadWhatsappMessages).senderQuery)

        val replyWithText = TurkishIntentParser.parse("WhatsApp'tan cevap yaz 10 dakikaya oradayım")
        assertTrue(replyWithText is JarvisIntent.StartWhatsappReply)
        assertEquals("10 dakikaya oradayım", (replyWithText as JarvisIntent.StartWhatsappReply).initialMessage)
    }

    @Test
    fun parsesConfirmCancelOnlyWhenPending() {
        assertEquals(
            JarvisIntent.ConfirmPendingAction,
            TurkishIntentParser.parse("gönder", hasPendingConfirmation = true)
        )
        assertEquals(
            JarvisIntent.CancelPendingAction,
            TurkishIntentParser.parse("iptal", hasPendingConfirmation = true)
        )
    }

    @Test
    fun parsesSystemCommands() {
        assertEquals(JarvisIntent.ToggleFlashlight(true), TurkishIntentParser.parse("feneri aç"))
        assertEquals(JarvisIntent.ToggleFlashlight(false), TurkishIntentParser.parse("feneri kapat"))
        assertEquals(JarvisIntent.SetAlarm(8, 30), TurkishIntentParser.parse("sabah 8 buçuğa alarm kur"))
        assertEquals(JarvisIntent.SetTimer(600), TurkishIntentParser.parse("10 dakika zamanlayıcı başlat"))
        assertEquals(JarvisIntent.QueryStatus(askTime = true, askBattery = true), TurkishIntentParser.parse("saat ve şarj kaç"))
        assertEquals(JarvisIntent.SaveNote("yarın ara"), TurkishIntentParser.parse("Not al yarın ara"))
        assertEquals(JarvisIntent.SaveTask("Fatura öde"), TurkishIntentParser.parse("Görev ekle Fatura öde"))
        assertEquals(JarvisIntent.ForwardToPc("bilgisayarda spotify aç"), TurkishIntentParser.parse("bilgisayarda spotify aç"))
    }

    @Test
    fun parsesSpotifyYoutubeAndWakePrefixStripping() {
        val sp = TurkishIntentParser.parse("hey jarvis spotifidan duman senden daha guzel muzigini ac")
        assertTrue(sp is JarvisIntent.PlayMedia)
        assertEquals("spotify", (sp as JarvisIntent.PlayMedia).platform)
        assertEquals("duman senden daha guzel", sp.query)

        val yt = TurkishIntentParser.parse("Jarvis YouTube'dan Barış Özcan videosunu aç")
        assertTrue(yt is JarvisIntent.PlayMedia)
        assertEquals("youtube", (yt as JarvisIntent.PlayMedia).platform)

        assertEquals(JarvisIntent.MediaControl("next"), TurkishIntentParser.parse("Jarvis sonraki şarkı"))
    }
}
