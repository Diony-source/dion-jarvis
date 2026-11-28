package com.diony.jarvis.domain

import android.content.Context
import android.provider.ContactsContract

data class ContactEntry(
    val id: String,
    val displayName: String,
    val phoneNumber: String
)

sealed class ContactMatchResult {
    data class ExactOrBest(val contact: ContactEntry) : ContactMatchResult()
    data class Ambiguous(val candidates: List<ContactEntry>) : ContactMatchResult()
    data object NotFound : ContactMatchResult()
}

object TurkishContactMatcher {

    private val possessiveAccusativeSuffixes = listOf(
        "larimizi", "lerimiz", "larimi", "lerimi",
        "imizi", "imiz", "umuzu", "umuz",
        "imi", "umi", "ami", "emi",
        "im", "um", "am", "em",
        "yi", "yu", "ya", "ye",
        "i", "u", "a", "e"
    )

    fun normalizeQueryToken(token: String): List<String> {
        val base = TurkishTextNormalizer.foldAscii(token)
        if (base.length <= 2) return listOf(base)
        val variants = linkedSetOf(base)
        for (suffix in possessiveAccusativeSuffixes) {
            if (base.endsWith(suffix) && base.length - suffix.length >= 2) {
                variants.add(base.dropLast(suffix.length))
            }
        }
        return variants.toList()
    }

    fun match(rawQuery: String, contacts: List<ContactEntry>): ContactMatchResult {
        val queryFolded = TurkishTextNormalizer.foldAscii(rawQuery)
        if (queryFolded.isBlank() || contacts.isEmpty()) return ContactMatchResult.NotFound

        val queryTokens = queryFolded.split(' ').filter { it.isNotBlank() }
        val tokenVariants = queryTokens.map { normalizeQueryToken(it) }

        val scored = contacts.mapNotNull { entry ->
            val nameFolded = TurkishTextNormalizer.foldAscii(entry.displayName)
            if (nameFolded.isBlank()) return@mapNotNull null

            val score = scoreCandidate(queryFolded, tokenVariants, nameFolded)
            if (score > 0) entry to score else null
        }.sortedByDescending { it.second }

        if (scored.isEmpty()) return ContactMatchResult.NotFound

        val topScore = scored.first().second
        val closeMatches = scored
            .filter { it.second >= topScore - 10 && it.second >= 60 }
            .distinctBy { TurkishTextNormalizer.foldAscii(it.first.displayName) }

        return if (closeMatches.size > 1 && topScore < 115) {
            ContactMatchResult.Ambiguous(closeMatches.take(3).map { it.first })
        } else {
            ContactMatchResult.ExactOrBest(scored.first().first)
        }
    }

    private fun scoreCandidate(
        queryFolded: String,
        tokenVariants: List<List<String>>,
        nameFolded: String
    ): Int {
        if (nameFolded == queryFolded) return 140
        val nameTokens = nameFolded.split(' ').filter { it.isNotBlank() }

        var total = 0
        var matchedTokens = 0
        for (variants in tokenVariants) {
            val bestTokenMatch = variants.maxOfOrNull { v ->
                when {
                    nameTokens.any { it == v } -> 55
                    nameTokens.any { it.startsWith(v) && v.length >= 2 } -> 42
                    nameFolded.contains(v) && v.length >= 3 -> 30
                    else -> 0
                }
            } ?: 0
            if (bestTokenMatch > 0) {
                matchedTokens++
                total += bestTokenMatch
            }
        }
        if (matchedTokens == tokenVariants.size && tokenVariants.isNotEmpty()) {
            total += 25
        }
        return total
    }

    fun loadContacts(context: Context): List<ContactEntry> {
        val result = mutableListOf<ContactEntry>()
        val seen = HashSet<String>()
        val projection = arrayOf(
            ContactsContract.CommonDataKinds.Phone.CONTACT_ID,
            ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
            ContactsContract.CommonDataKinds.Phone.NUMBER
        )
        context.contentResolver.query(
            ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
            projection,
            null,
            null,
            "${ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME} ASC"
        )?.use { cursor ->
            val idIdx = cursor.getColumnIndexOrThrow(ContactsContract.CommonDataKinds.Phone.CONTACT_ID)
            val nameIdx = cursor.getColumnIndexOrThrow(ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME)
            val numIdx = cursor.getColumnIndexOrThrow(ContactsContract.CommonDataKinds.Phone.NUMBER)
            while (cursor.moveToNext()) {
                val id = cursor.getString(idIdx) ?: continue
                val name = cursor.getString(nameIdx)?.trim().orEmpty()
                val number = cursor.getString(numIdx)?.trim().orEmpty()
                if (name.isEmpty() || number.isEmpty()) continue
                val dedupeKey = "${TurkishTextNormalizer.foldAscii(name)}|${number.filter { it.isDigit() || it == '+' }}"
                if (seen.add(dedupeKey)) {
                    result.add(ContactEntry(id = id, displayName = name, phoneNumber = number))
                }
            }
        }
        return result
    }
}
