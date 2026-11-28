package com.diony.jarvis

import com.diony.jarvis.ai.DomainExpertLens
import com.diony.jarvis.bridge.PairCrypto
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PairCryptoAndExpertTest {

    @Test
    fun pairCryptoRoundtripAndTamperRejection() {
        val secret = "614829307:482910"
        val payload = JSONObject().put("kind", "pair_hello").put("user_name", "Dion")
        val env = PairCrypto.encryptPacket(payload, secret, saltLabel = "pair")

        assertTrue(!env.contains("Dion"))
        assertNull(PairCrypto.decryptPacket(env, "614829307:999999", saltLabel = "pair"))

        val decrypted = PairCrypto.decryptPacket(env, secret, saltLabel = "pair")
        assertNotNull(decrypted)
        assertEquals("pair_hello", decrypted?.getString("kind"))
        assertEquals("Dion", decrypted?.getString("user_name"))
    }

    @Test
    fun pairTopicAndRelayTopicDeterministic() {
        assertEquals("614-829-307", PairCrypto.formatJarvisId("614829307"))
        assertEquals(
            PairCrypto.derivePairTopic("614-829-307", "482910"),
            PairCrypto.derivePairTopic("614829307", "482910")
        )
        val (up, dn) = PairCrypto.deriveRelayTopics("tok123")
        assertTrue(up.startsWith("djv_up_") && dn.startsWith("djv_dn_") && up != dn)
    }

    @Test
    fun kotlinDecryptsPythonGeneratedVector() {
        val pyVec = "eyJ2IjoxLCJ0cyI6NDEwMjQ0NDgwMCwibiI6IjIyM2Q0NWMxOGM1MWMwYzU0NDI2MjNmYyIsImN0IjoiMHpMN0h2N0R1Q1Q3NGdNMmF0elN0UzNSalE0N0tha2ZRQk5zZnFselBRS1NNZ1lNVW5PQTFRIiwibWFjIjoiYTRkNzU3ZDU3Yzg1MzY5YTM5ZmUzNjc4YmI2MDRlZDVjOGRkNGE4NDE3YWJlNmM5MDZhODE5ZDljYjY5YzRlYyJ9"
        val dec = PairCrypto.decryptPacket(
            tokenStr = pyVec,
            secret = "614829307:482910",
            saltLabel = "pair",
            maxSkewSec = 120L,
            nowOverrideSec = 4102444805L
        )
        assertNotNull(dec)
        assertEquals("pair_hello", dec?.getString("kind"))
        assertEquals("Dion", dec?.getString("user_name"))
    }

    @Test
    fun domainExpertLensRoutesArtAndMusic() {
        assertEquals("art_master", DomainExpertLens.detectDomain("Kara kalem gölge ve perspektif çizimi"))
        assertTrue(DomainExpertLens.selectLensInstruction("Resim anatomi çalışması").contains("Ressam"))
        assertEquals("music_master", DomainExpertLens.detectDomain("Gitar akorları ve ritim"))
        assertTrue(DomainExpertLens.selectLensInstruction("Piyano armoni").contains("Müzisyen"))
    }
}
