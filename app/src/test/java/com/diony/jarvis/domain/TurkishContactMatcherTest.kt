package com.diony.jarvis.domain

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class TurkishContactMatcherTest {

    private val sampleContacts = listOf(
        ContactEntry("1", "Eren Abi", "+905551112233"),
        ContactEntry("2", "Annem", "+905552223344"),
        ContactEntry("3", "Çağrı Yılmaz", "+905553334455"),
        ContactEntry("4", "Ahmet İş", "+905554445566"),
        ContactEntry("5", "Ahmet Ev", "+905556667788")
    )

    @Test
    fun matchesTurkishPossessiveAndAccusativeForms() {
        val r1 = TurkishContactMatcher.match("eren abimi", sampleContacts)
        assertTrue(r1 is ContactMatchResult.ExactOrBest)
        assertEquals("Eren Abi", (r1 as ContactMatchResult.ExactOrBest).contact.displayName)

        val r2 = TurkishContactMatcher.match("annemi", sampleContacts)
        assertTrue(r2 is ContactMatchResult.ExactOrBest)
        assertEquals("Annem", (r2 as ContactMatchResult.ExactOrBest).contact.displayName)

        val r3 = TurkishContactMatcher.match("çağrı'yı", sampleContacts)
        assertTrue(r3 is ContactMatchResult.ExactOrBest)
        assertEquals("Çağrı Yılmaz", (r3 as ContactMatchResult.ExactOrBest).contact.displayName)
    }

    @Test
    fun flagsAmbiguousFirstNameMatches() {
        val res = TurkishContactMatcher.match("ahmet", sampleContacts)
        assertTrue(res is ContactMatchResult.Ambiguous)
        assertEquals(2, (res as ContactMatchResult.Ambiguous).candidates.size)
    }
}
