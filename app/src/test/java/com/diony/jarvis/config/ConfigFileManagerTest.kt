package com.diony.jarvis.config

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

class ConfigFileManagerTest {

    @Test
    fun parsesValidFriendConfigJson() {
        val raw = """
            {
              "user_name": "Eren",
              "gemini_api_key": "demo-key-value",
              "wake_word_threshold": 0.22,
              "announce_incoming_calls": true,
              "announce_whatsapp_sender": false,
              "listen_on_lock_screen": true
            }
        """.trimIndent()

        val result = ConfigFileManager.parseJson(raw)
        assertNull(result.errorMessage)
        assertNotNull(result.settings)
        assertEquals("Eren", result.settings?.userName)
        assertEquals("demo-key-value", result.settings?.geminiApiKey)
        assertEquals(0.22f, result.settings?.wakeWordThreshold ?: 0f, 0.001f)
        assertEquals(false, result.settings?.announceWhatsappSender)
    }

    @Test
    fun templateRoundTripFlagsUnfilledPlaceholder() {
        val template = ConfigFileManager.buildTemplateJson("Mert")
        val result = ConfigFileManager.parseJson(template)
        assertNotNull(result.settings)
        assertEquals("Mert", result.settings?.userName)
        assertNotNull(result.errorMessage)
    }
}
