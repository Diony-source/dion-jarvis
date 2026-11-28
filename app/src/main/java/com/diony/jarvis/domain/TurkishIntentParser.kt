package com.diony.jarvis.domain

object TurkishIntentParser {

    private val confirmPhrases = setOf(
        "evet", "gonder", "yolla", "onayla", "onayliyorum", "tamam", "olur", "gonder gitsin", "evet gonder"
    )
    private val cancelPhrases = setOf(
        "iptal", "hayir", "vazgec", "gonderme", "yollama", "dur", "iptal et"
    )
    private val speakerTokens = listOf("hoparlor", "sesli", "dis ses", "disa ver")

    fun parse(rawInput: String, hasPendingConfirmation: Boolean = false): JarvisIntent {
        val original = rawInput.trim()
            .replace(Regex("^(?i)(?:hey\\s+)?(?:jarvis|carvis|jarviz|carviz|charvis)[,.:!\\s-]*"), "")
            .trim()
        val folded = TurkishTextNormalizer.foldAscii(original)

        if (folded.isEmpty()) return JarvisIntent.GeneralQuestion("")

        if (hasPendingConfirmation) {
            if (confirmPhrases.any { folded == it || folded.startsWith("$it ") }) {
                return JarvisIntent.ConfirmPendingAction
            }
            if (cancelPhrases.any { folded == it || folded.startsWith("$it ") }) {
                return JarvisIntent.CancelPendingAction
            }
        }

        if (folded in setOf("iptal", "iptal et", "vazgec")) {
            return JarvisIntent.CancelPendingAction
        }

        val wantsSpeaker = speakerTokens.any { folded.contains(it) }

        parseCallControl(folded, wantsSpeaker)?.let { return it }
        parseMemoryAndPc(original, folded)?.let { return it }
        parseWhatsapp(original, folded)?.let { return it }
        parseOutgoingCall(original, folded, wantsSpeaker)?.let { return it }
        parseSystemControls(original, folded)?.let { return it }

        return JarvisIntent.GeneralQuestion(original)
    }

    private fun parseCallControl(folded: String, wantsSpeaker: Boolean): JarvisIntent? {
        val rejectHints = listOf("reddet", "mesgule at", "mesgul", "aramayi kapat", "cagriyi kapat", "cagriyi reddet", "telefonu kapat")
        if (rejectHints.any { folded.contains(it) }) return JarvisIntent.RejectIncomingCall

        val answerHints = listOf(
            "aramayi ac", "cagriyi ac", "telefonu ac", "cevapla", "aramayi cevapla",
            "hoparlorle ac", "hoparlorde ac", "hoparlordea", "ac bunu"
        )
        if (answerHints.any { folded.contains(it) } || folded == "ac") {
            return JarvisIntent.AnswerIncomingCall(speakerphone = wantsSpeaker || folded.contains("ac"))
        }

        val speakerSwitchOn = listOf("hoparlore gec", "hoparloru ac", "sesi disa ver", "hoparlore al")
        if (speakerSwitchOn.any { folded.contains(it) } || folded == "hoparlor ac") {
            return JarvisIntent.SwitchSpeakerphone(true)
        }

        val speakerSwitchOff = listOf("hoparloru kapat", "hoparlorden cik", "ahizeye gec", "ahizeye al")
        if (speakerSwitchOff.any { folded.contains(it) }) return JarvisIntent.SwitchSpeakerphone(false)

        return null
    }

    private fun parseMemoryAndPc(original: String, folded: String): JarvisIntent? {
        if (folded.startsWith("not al ") || folded.startsWith("not ekle ")) {
            val content = original.replace(Regex("^(?i)(not al|not ekle)\\s*[:,-]?\\s*"), "").trim()
            if (content.isNotEmpty()) return JarvisIntent.SaveNote(content)
        }
        if (folded.startsWith("gorev ekle ") || folded.startsWith("yapilacak ekle ")) {
            val title = original.replace(Regex("^(?i)(görev ekle|gorev ekle|yapılacak ekle|yapilacak ekle)\\s*[:,-]?\\s*"), "").trim()
            if (title.isNotEmpty()) return JarvisIntent.SaveTask(title)
        }
        if (folded.contains("notlarimi oku") || folded.contains("ne not almistim") || folded.contains("gorevlerimi oku")) {
            return JarvisIntent.ReadMemory(original)
        }
        if (folded.startsWith("bilgisayarda ") || folded.startsWith("pc de ") || folded.startsWith("pc'de ") ||
            (folded.contains("bilgisayari") && folded.contains("kapat"))
        ) {
            return JarvisIntent.ForwardToPc(original)
        }
        return null
    }

    private fun parseWhatsapp(original: String, folded: String): JarvisIntent? {
        val hasWaHint = folded.contains("whatsapp") || folded.contains("vatsap") || folded.contains("mesaj")
        val replyHints = listOf("cevap yaz", "cevap ver", "yanit yaz", "yanitla", "mesaj yaz", "mesaj at", "yaz ")
        if (replyHints.any { folded.contains(it) } && (hasWaHint || folded.contains("cevap") || folded.contains("yanit"))) {
            val messageAfterKeyword = extractReplyBody(original, folded)
            val sender = extractSenderBeforeMessage(folded)
            return JarvisIntent.StartWhatsappReply(senderQuery = sender, initialMessage = messageAfterKeyword)
        }

        val readHints = listOf("mesaji oku", "mesajlari oku", "mesajini oku", "mesaj var mi", "kim yazmis", "ne yazmis")
        if (readHints.any { folded.contains(it) } || (hasWaHint && folded.contains("oku"))) {
            val sender = extractSenderBeforeMessage(folded)
            return JarvisIntent.ReadWhatsappMessages(senderQuery = sender)
        }
        return null
    }

    private fun parseOutgoingCall(original: String, folded: String, wantsSpeaker: Boolean): JarvisIntent? {
        val callVerbs = listOf("ara", "arar misin", "caldir", "bagla")
        val endsWithCall = callVerbs.any { folded == it || folded.endsWith(" $it") }
        val startsWithAra = folded.startsWith("ara ")
        if (!endsWithCall && !startsWithAra) return null

        val cleanedTokens = TurkishTextNormalizer.foldAscii(original)
            .split(' ')
            .filter { token ->
                token.isNotBlank() && token !in setOf(
                    "hey", "jarvis", "lutfen", "bana", "simdi", "hemen", "ara", "arar", "misin",
                    "caldir", "bagla", "hoparlor", "hoparlorde", "hoparlore", "hoparlorle",
                    "acik", "acikta", "sesli", "dis", "ses", "uzerinden", "ile"
                )
            }
        val query = cleanedTokens.joinToString(" ").trim()
        if (query.isEmpty()) return null
        return JarvisIntent.CallContact(rawQuery = query, speakerphone = wantsSpeaker)
    }

    private fun parseSystemControls(original: String, folded: String): JarvisIntent? {
        if (folded.contains("fener") || folded.contains("el feneri") || folded.contains("flas")) {
            val disable = folded.contains("kapat") || folded.contains("sondur")
            return JarvisIntent.ToggleFlashlight(enable = !disable)
        }
        if (folded.contains("saat kac") || folded.contains("sarj") || folded.contains("batarya") || folded.contains("pil")) {
            return JarvisIntent.QueryStatus(
                askTime = folded.contains("saat"),
                askBattery = folded.contains("sarj") || folded.contains("batarya") || folded.contains("pil")
            )
        }
        if (folded.contains("alarm")) {
            val (hour, minute) = extractTime(folded)
            return JarvisIntent.SetAlarm(hour, minute)
        }
        if (folded.contains("zamanlayici") || folded.contains("sayac") || folded.contains("kronometre")) {
            val seconds = extractDurationSeconds(folded)
            if (seconds > 0) return JarvisIntent.SetTimer(seconds)
        }
        if (folded.contains("sesi") || folded.contains("ses ")) {
            return when {
                folded.contains("fulle") || folded.contains("en yuksek") || folded.contains("son ses") ->
                    JarvisIntent.AdjustVolume(1, maxOut = true)
                folded.contains("ac") || folded.contains("yukselt") || folded.contains("artir") ->
                    JarvisIntent.AdjustVolume(1)
                folded.contains("kis") || folded.contains("azalt") || folded.contains("dusur") ->
                    JarvisIntent.AdjustVolume(-1)
                else -> null
            }
        }
        if (folded.contains("yol tarifi") || folded.contains("navigasyon") || folded.contains("rotayi ac")) {
            val place = original.replace(Regex("(?i)(yol tarifi|navigasyon|ac|baslat|goster)"), "").trim()
            return JarvisIntent.OpenAppOrMap(place.ifEmpty { original }, isNavigation = true)
        }
        if (folded.contains("muzigi durdur") || folded.contains("sarkiyi durdur") || folded.contains("devam ettir")) {
            return JarvisIntent.MediaControl("play_pause")
        }
        if (folded.contains("siradaki sarki") || folded.contains("sonraki sarki") || folded.contains("sarkiyi gec")) {
            return JarvisIntent.MediaControl("next")
        }
        if (folded.contains("onceki sarki")) return JarvisIntent.MediaControl("prev")

        val isSpotify = folded.contains("spotify") || folded.contains("spotifi") ||
            folded.contains("sarkisini ") || folded.contains("muzigini ") || folded.contains("parcasini ") ||
            folded.endsWith(" cal")
        val isYoutube = folded.contains("youtube") && (folded.contains("ac") || folded.contains("cal") || folded.contains("oynat"))
        if (isSpotify || isYoutube) {
            val cleanQuery = original
                .replace(Regex("(?i)\\b(spotify'?dan|spotifidan|spotify'?da|spotify|youtube'?dan|youtubedan|youtube|müziğini|muzigini|şarkısını|sarkisini|parçasını|parcasini|videosunu|bana|lütfen|lutfen|hemen)\\b"), " ")
                .replace(Regex("(?i)\\s+(aç|ac|çal|cal|başlat|baslat|oynat)$"), "")
                .replace(Regex("\\s+"), " ")
                .trim(' ', ',', '.', ':')
            if (cleanQuery.isNotEmpty()) {
                return JarvisIntent.PlayMedia(cleanQuery, if (isYoutube) "youtube" else "spotify")
            }
        }
        if (folded.endsWith(" ac") || folded.endsWith(" baslat")) {
            val appName = original.replace(Regex("(?i)\\s+(aç|ac|başlat|baslat)$"), "").trim()
            if (appName.isNotEmpty() && !appName.equals("aramayı", true) && !appName.equals("telefonu", true)) {
                return JarvisIntent.OpenAppOrMap(appName, isNavigation = false)
            }
        }
        return null
    }

    private fun extractReplyBody(original: String, folded: String): String? {
        val triggers = listOf("cevap yaz", "cevap ver", "yanit yaz", "yanitla", "mesaj yaz", "mesaj at")
        val matched = triggers.firstOrNull { folded.contains(it) } ?: return null
        val idx = folded.indexOf(matched)
        val afterLength = idx + matched.length
        if (afterLength >= folded.length) return null
        val tail = original.drop(afterLength.coerceAtMost(original.length))
            .trim(' ', ':', ',', '-', '"')
        return tail.ifEmpty { null }
    }

    private fun extractSenderBeforeMessage(folded: String): String? {
        val match = Regex("([a-z0-9\\s]{2,24})\\s+(?:dan|den|tan|ten|in|un|nun)\\s+(?:gelen\\s+)?mesaj").find(folded)
        val candidate = match?.groupValues?.getOrNull(1)?.trim()
        return candidate?.takeIf { it !in setOf("whatsapp", "vatsap", "son", "bana") }
    }

    private fun extractTime(folded: String): Pair<Int, Int> {
        val colon = Regex("(\\d{1,2})[:.](\\d{2})").find(folded)
        if (colon != null) {
            return colon.groupValues[1].toInt().coerceIn(0, 23) to
                colon.groupValues[2].toInt().coerceIn(0, 59)
        }
        val num = Regex("\\b(\\d{1,2})\\b").find(folded)?.groupValues?.get(1)?.toIntOrNull() ?: 8
        val minute = when {
            folded.contains("bucuk") || folded.contains("bucug") -> 30
            folded.contains("ceyrek") || folded.contains("ceyreg") -> 15
            else -> 0
        }
        val hour = if (folded.contains("aksam") && num in 1..11) num + 12 else num.coerceIn(0, 23)
        return hour to minute
    }

    private fun extractDurationSeconds(folded: String): Int {
        val num = Regex("\\b(\\d{1,3})\\b").find(folded)?.groupValues?.get(1)?.toIntOrNull() ?: return 0
        return when {
            folded.contains("saat") -> num * 3600
            folded.contains("saniye") -> num
            else -> num * 60
        }
    }
}
