package com.diony.jarvis.domain

import java.util.Locale

object TurkishTextNormalizer {
    private val turkishLocale = Locale("tr", "TR")

    fun lowerTr(text: String): String = text.trim().lowercase(turkishLocale)

    fun foldAscii(text: String): String {
        val lowered = lowerTr(text)
        val sb = StringBuilder(lowered.length)
        for (ch in lowered) {
            sb.append(
                when (ch) {
                    'ç' -> 'c'
                    'ğ' -> 'g'
                    'ı' -> 'i'
                    'ö' -> 'o'
                    'ş' -> 's'
                    'ü' -> 'u'
                    'â' -> 'a'
                    'î' -> 'i'
                    'û' -> 'u'
                    '\'', '’', '`' -> ' '
                    else -> ch
                }
            )
        }
        return sb.toString()
            .replace(Regex("[^a-z0-9\\s]"), " ")
            .replace(Regex("\\s+"), " ")
            .trim()
    }

    fun tokenizeFolded(text: String): List<String> =
        foldAscii(text).split(' ').filter { it.isNotBlank() }
}
