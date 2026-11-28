package com.diony.jarvis.bridge

import org.json.JSONObject
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64
import javax.crypto.Mac
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.PBEKeySpec
import javax.crypto.spec.SecretKeySpec
import kotlin.math.abs

object PairCrypto {

    private val rng = SecureRandom()

    fun normalizeJarvisId(raw: String): String =
        raw.filter { it.isDigit() }.take(9)

    fun formatJarvisId(raw: String): String {
        val d = normalizeJarvisId(raw)
        return if (d.length == 9) "${d.substring(0, 3)}-${d.substring(3, 6)}-${d.substring(6, 9)}" else d
    }

    fun deriveKeys(secret: String, saltLabel: String = "relay"): Pair<ByteArray, ByteArray> {
        val factory = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256")
        val salt = "dion-jarvis-v1:$saltLabel".toByteArray(Charsets.UTF_8)
        val spec = PBEKeySpec(secret.toCharArray(), salt, 60_000, 512)
        val dk = factory.generateSecret(spec).encoded
        return dk.copyOfRange(0, 32) to dk.copyOfRange(32, 64)
    }

    fun derivePairTopic(jarvisId: String, pin: String): String {
        val norm = normalizeJarvisId(jarvisId)
        val macHex = hmacSha256Hex(pin.trim().toByteArray(Charsets.UTF_8), norm.toByteArray(Charsets.UTF_8))
        return "djv_pair_${macHex.take(24)}"
    }

    fun deriveRelayTopics(pairToken: String): Pair<String, String> {
        val tok = pairToken.trim().toByteArray(Charsets.UTF_8)
        val up = sha256Hex("up:".toByteArray(Charsets.UTF_8) + tok).take(26)
        val dn = sha256Hex("dn:".toByteArray(Charsets.UTF_8) + tok).take(26)
        return "djv_up_$up" to "djv_dn_$dn"
    }

    fun encryptPacket(
        payload: JSONObject,
        secret: String,
        saltLabel: String = "relay",
        tsOverride: Long? = null
    ): String {
        val (kEnc, kMac) = deriveKeys(secret, saltLabel)
        val nonce = ByteArray(12).also { rng.nextBytes(it) }
        val nonceHex = nonce.toHex()
        val ts = tsOverride ?: (System.currentTimeMillis() / 1000L)
        val plain = payload.toString().toByteArray(Charsets.UTF_8)
        val stream = xorKeystream(kEnc, nonce, plain.size)
        val ct = ByteArray(plain.size) { i -> (plain[i].toInt() xor stream[i].toInt()).toByte() }
        val ctB64 = Base64.getUrlEncoder().withoutPadding().encodeToString(ct)
        val macInput = "1:$ts:$nonceHex:$ctB64".toByteArray(Charsets.UTF_8)
        val macHex = hmacSha256Hex(kMac, macInput)
        val env = JSONObject()
            .put("v", 1)
            .put("ts", ts)
            .put("n", nonceHex)
            .put("ct", ctB64)
            .put("mac", macHex)
        return Base64.getUrlEncoder().withoutPadding().encodeToString(env.toString().toByteArray(Charsets.UTF_8))
    }

    fun decryptPacket(
        tokenStr: String,
        secret: String,
        saltLabel: String = "relay",
        maxSkewSec: Long = 86_400L,
        nowOverrideSec: Long? = null
    ): JSONObject? {
        return try {
            val envBytes = Base64.getUrlDecoder().decode(tokenStr.trim())
            val env = JSONObject(String(envBytes, Charsets.UTF_8))
            if (env.optInt("v", 0) != 1) return null
            val ts = env.getLong("ts")
            val nonceHex = env.getString("n")
            val ctB64 = env.getString("ct")
            val macHex = env.getString("mac")
            val now = nowOverrideSec ?: (System.currentTimeMillis() / 1000L)
            if (abs(now - ts) > maxSkewSec) return null

            val (kEnc, kMac) = deriveKeys(secret, saltLabel)
            val expectedMac = hmacSha256Hex(kMac, "1:$ts:$nonceHex:$ctB64".toByteArray(Charsets.UTF_8))
            if (!MessageDigest.isEqual(macHex.toByteArray(Charsets.UTF_8), expectedMac.toByteArray(Charsets.UTF_8))) {
                return null
            }
            val nonce = hexToBytes(nonceHex)
            val ct = Base64.getUrlDecoder().decode(ctB64)
            val stream = xorKeystream(kEnc, nonce, ct.size)
            val plain = ByteArray(ct.size) { i -> (ct[i].toInt() xor stream[i].toInt()).toByte() }
            JSONObject(String(plain, Charsets.UTF_8))
        } catch (_: Exception) {
            null
        }
    }

    private fun xorKeystream(kEnc: ByteArray, nonce: ByteArray, length: Int): ByteArray {
        val out = ByteArray(length)
        var pos = 0
        var counter = 0
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(kEnc, "HmacSHA256"))
        while (pos < length) {
            val ctrBytes = byteArrayOf(
                ((counter ushr 24) and 0xFF).toByte(),
                ((counter ushr 16) and 0xFF).toByte(),
                ((counter ushr 8) and 0xFF).toByte(),
                (counter and 0xFF).toByte()
            )
            mac.update(nonce)
            mac.update(ctrBytes)
            val block = mac.doFinal()
            val take = minOf(block.size, length - pos)
            System.arraycopy(block, 0, out, pos, take)
            pos += take
            counter++
        }
        return out
    }

    private fun hmacSha256Hex(key: ByteArray, data: ByteArray): String {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(key, "HmacSHA256"))
        return mac.doFinal(data).toHex()
    }

    private fun sha256Hex(data: ByteArray): String =
        MessageDigest.getInstance("SHA-256").digest(data).toHex()

    private fun ByteArray.toHex(): String = joinToString("") { "%02x".format(it) }

    private fun hexToBytes(hex: String): ByteArray {
        val len = hex.length / 2
        return ByteArray(len) { i -> hex.substring(i * 2, i * 2 + 2).toInt(16).toByte() }
    }
}
