package com.yuna.launcher.voice.edge

import java.io.ByteArrayOutputStream
import java.util.UUID


/**
 * Microsoft Edge'ning onlayn TTS xizmati (`uz-UZ-MadinaNeural` ovoz) -
 * Android'da o'zbek tilida nutq yo'qligi sababli qo'shilgan.
 *
 * Protocol `edge-tts 7.3.1` (Python) kutubxonasining MODALLANUSSISi:
 *  1. `wss://speech.platform.bing.com/.../readaloud/edge/v1` ga Sec-MS-GEC
 *     tokenli WebSocket upgrade;
 *  2. `speech.config` (outputFormat=audio-24khz-48kbitrate-mono-mp3);
 *  3. SSML (`X-Locale` o'rniga ssml ichida xml:lang);
 *  4. binary `Path:audio` frame'lari yig'iladi, `Path:turn.end` tugaydi.
 *
 * DIQQAT: bu tarmoq chaqiruvi - faqat IO thread'da chaqiriladi. Kalit/
 * token log'ga chiqarilmaydi (maxfiylik talabi).
 */
class EdgeTts {

    /**
     * [text]ni [voice] bilan MP3 baytlariga aylantiradi.
     * Uzun matn bo'lsa bir necha SSML so'roviga bo'linadi (edge-tts'dagidek).
     * @throws IllegalStateException audio kelmasa; IOException tarmoq xatosida.
     */
    fun synthesize(
        text: String,
        voice: String = VOICE_UZ_MADINA,
        rate: String = "+0%",
        volume: String = "+0%",
        pitch: String = "+0Hz",
    ): ByteArray {
        val cleaned = removeIncompatibleCharacters(text)
        val chunks = splitChunks(escapeXml(cleaned), MAX_SSML_TEXT_BYTES)
        require(chunks.isNotEmpty()) { "Matn bo'sh" }

        val gec = EdgeSecMsGec.generateNow()
        val path = "/consumer/speech/synthesize/readaloud/edge/v1" +
            "?TrustedClientToken=${EdgeSecMsGec.TRUSTED_CLIENT_TOKEN}" +
            "&ConnectionId=${UUID.randomUUID().toString().replace("-", "")}" +
            "&Sec-MS-GEC=$gec" +
            "&Sec-MS-GEC-Version=${EdgeSecMsGec.SEC_MS_GEC_VERSION}"
        val ws = MiniWebSocket.connect(HOST, path, headers())

        return try {
            ws.sendText(speechConfig())
            val audio = ByteArrayOutputStream(64 * 1024)
            var receivedAny = false
            for (chunk in chunks) {
                ws.sendText(ssmlRequest(chunk, voice, rate, volume, pitch))
                var done = false
                while (!done) {
                    val frame = ws.receive()
                    if (frame.opcode == MiniWebSocket.OP_BINARY) {
                        val part = extractAudio(frame.payload)
                        if (part != null) {
                            audio.write(part)
                            receivedAny = true
                        }
                    } else {
                        val message = String(frame.payload, Charsets.UTF_8)
                        if (pathOf(message) == "turn.end") done = true
                        // audio.metadata / response / turn.start - e'tiborsiz.
                    }
                }
            }
            if (!receivedAny) throw IllegalStateException("Edge TTS audio yubormadi")
            audio.toByteArray()
        } finally {
            runCatching { ws.close() }
        }
    }

    // ------------------------------------------------------------------
    // Protookol qismlari (edge_tts/communicate.py bilan bir xil)
    // ------------------------------------------------------------------

    private fun headers(): Map<String, String> = mapOf(
        "Pragma" to "no-cache",
        "Cache-Control" to "no-cache",
        "User-Agent" to USER_AGENT,
        "Accept-Encoding" to "gzip, deflate, br, zstd",
        "Accept-Language" to "en-US,en;q=0.9",
        "Origin" to ORIGIN,
        // MUID - random cookie; server uni talab qilmaydi, lekin Edge o'zi yuboradi.
        "Cookie" to "muid=${UUID.randomUUID().toString().replace("-", "").uppercase()};",
    )

    private fun speechConfig(): String =
        "X-Timestamp:${javascriptDate()}\r\n" +
            "Content-Type:application/json; charset=utf-8\r\n" +
            "Path:speech.config\r\n\r\n" +
            """{"context":{"synthesis":{"audio":{"metadataoptions":{""" +
            """"sentenceBoundaryEnabled":"true","wordBoundaryEnabled":"false"},""" +
            """"outputFormat":"audio-24khz-48kbitrate-mono-mp3"}}}}""" + "\r\n"

    private fun ssmlRequest(
        escapedText: String,
        voice: String,
        rate: String,
        volume: String,
        pitch: String,
    ): String {
        val requestId = UUID.randomUUID().toString().replace("-", "")
        val ssml = "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='en-US'>" +
            "<voice name='$voice'>" +
            "<prosody pitch='$pitch' rate='$rate' volume='$volume'>$escapedText</prosody>" +
            "</voice></speak>"
        return "X-RequestId:$requestId\r\n" +
            "Content-Type:application/ssml+xml\r\n" +
            "X-Timestamp:${javascriptDate()}Z\r\n" + // oxiragi Z - Edge bug'i, shunday saqlanadi
            "Path:ssml\r\n\r\n$ssml"
    }

    /** Matn message'ida `Path:<qiymat>` sarlavhasini topadi. */
    private fun pathOf(message: String): String? =
        Regex("Path:([^\r\n]+)").find(message)?.groupValues?.getOrNull(1)?.trim()

    /** Binary frame: [2 bayt uzunlik][sarlavhalar\r\n\r\n][MP3 bo'lagi]. */
    private fun extractAudio(payload: ByteArray): ByteArray? {
        if (payload.size < 2) return null
        val headerLength = ((payload[0].toInt() and 0xFF) shl 8) or (payload[1].toInt() and 0xFF)
        if (headerLength > payload.size) return null
        val headerText = String(payload, 2, (headerLength - 2).coerceAtLeast(0), Charsets.UTF_8)
        val isAudio = pathOf(headerText) == "audio"
        val start = headerLength + 2
        if (start >= payload.size) return null // Content-Type yo'q tugash bo'lagi
        return if (isAudio) payload.copyOfRange(start, payload.size) else null
    }

    internal companion object {
        const val TAG = "YunaEdgeTts"
        const val HOST = "speech.platform.bing.com"
        const val VOICE_UZ_MADINA = "uz-UZ-MadinaNeural"
        private const val ORIGIN = "chrome-extension://jdiccldimpdaibmpdkjnbmckianbfold"
        private const val USER_AGENT =
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 " +
                "(KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36 Edg/143.0.0.0"
        private const val MAX_SSML_TEXT_BYTES = 4096

        /** edge-tts'dagi `remove_incompatible_characters` bilan bir xil. */
        fun removeIncompatibleCharacters(input: String): String =
            input.map { ch ->
                val code = ch.code
                if ((code in 0..8) || (code in 11..12) || (code in 14..31)) ' ' else ch
            }.joinToString("")

        /** edge-tts `html.escape(quote=True)`ga mos. */
        fun escapeXml(input: String): String = buildString(input.length) {
            for (ch in input) {
                when (ch) {
                    '&' -> append("&amp;")
                    '<' -> append("&lt;")
                    '>' -> append("&gt;")
                    '"' -> append("&quot;")
                    '\'' -> append("&#x27;")
                    else -> append(ch)
                }
            }
        }

        /** Bo'sh joy chegarasida ~4096 baytlik bo'laklarga bo'ladi. */
        fun splitChunks(escaped: String, maxBytes: Int): List<String> {
            if (escaped.isBlank()) return emptyList()
            val out = ArrayList<String>()
            val current = StringBuilder()
            var currentBytes = 0
            for (word in escaped.split(" ")) {
                val wordBytes = word.toByteArray(Charsets.UTF_8).size + 1
                if (current.isNotEmpty() && currentBytes + wordBytes > maxBytes) {
                    out += current.toString()
                    current.setLength(0)
                    currentBytes = 0
                }
                if (current.isNotEmpty()) {
                    current.append(' ')
                    currentBytes++
                }
                current.append(word)
                currentBytes += word.toByteArray(Charsets.UTF_8).size
            }
            if (current.isNotEmpty()) out += current.toString()
            return out
        }

        /** edge-tts `date_to_string()` - JS uslubidagi UTC sana. */
        fun javascriptDate(): String {
            val format = java.text.SimpleDateFormat(
                "EEE MMM dd yyyy HH:mm:ss 'GMT+0000 (Coordinated Universal Time)'",
                java.util.Locale.US,
            )
            format.timeZone = java.util.TimeZone.getTimeZone("UTC")
            return format.format(java.util.Date())
        }
    }
}
