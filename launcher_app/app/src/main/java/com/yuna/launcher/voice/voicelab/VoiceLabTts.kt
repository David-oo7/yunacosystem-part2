package com.yuna.launcher.voice.voicelab

import com.yuna.launcher.assistant.online.JsonMini
import java.io.ByteArrayOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.util.Locale
import java.util.UUID

/**
 * VoiceLab (api.voicelab.uz) — Windows ilovasidagi bilan BIR XIL o'zbek ovozi.
 *
 * Windows'da `tools/voicelab_tts.py` shu API'ni ishlatadi; Android'da ilgari
 * faqat Edge TTS (MadinaNeural) bor edi, shuning uchun ovoz ikki qurilmada
 * har xil eshitilardi. Endi kampanion bilan bir xil ovoz ishlatiladi.
 *
 * Protokol (`docs.voicelab.uz/api/tts`):
 *   POST https://api.voicelab.uz/v1/tts
 *        Authorization: Bearer <kalit>, Idempotency-Key: <noyob>
 *        {text, language, voice_id, model_id?, speed}
 *   200 -> audio/wav (24 kHz, mono, 16-bit PCM)
 *   202 -> {"status_url": ...}; holat `completed` bo'lganda `audio_url`
 *          (imzolangan, kalitsiz) yuklab olinadi.
 *
 * Cheklovlar: text 1..5000 (biz 4500 da bo'laklaymiz), speed 0.5..2.0.
 *
 * DIQQAT: bu tarmoq chaqiruvi — faqat IO thread'da chaqiriladi. Kalit
 * log'ga chiqarilmaydi.
 */
class VoiceLabTts(
    private val apiKey: String = API_KEY,
    private val voiceId: String = VOICE_ID,
    private val language: String = LANGUAGE,
    private val modelId: String = MODEL_ID,
    private val timeoutMs: Int = 60_000,
) {

    /**
     * [text]ni WAV baytlariga aylantiradi (24 kHz mono 16-bit).
     *
     * @throws IllegalStateException matn bo'sh, kalit yo'q yoki server xato
     * @throws java.io.IOException tarmoq xatosida
     */
    fun synthesize(text: String, speed: Float = 1.0f): ByteArray {
        val chunks = splitText(text, MAX_CHARS)
        require(chunks.isNotEmpty()) { "VoiceLab: matn bo'sh" }
        require(apiKey.isNotBlank()) { "VoiceLab: API kalit yo'q" }
        require(voiceId.isNotBlank()) { "VoiceLab: voice_id yo'q" }

        val rate = clampSpeed(speed)
        val parts = chunks.take(MAX_CHUNKS).map { chunk ->
            synthesizeChunk(chunk, rate)
        }
        return mergeWav(parts)
    }

    // ------------------------------------------------------------------ HTTP

    private class Resp(val status: Int, val body: ByteArray)

    private fun synthesizeChunk(text: String, speed: Float): ByteArray {
        val payload = buildString {
            append("{\"text\":\"").append(JsonMini.escape(text)).append("\",")
            append("\"language\":\"").append(JsonMini.escape(language)).append("\",")
            append("\"voice_id\":\"").append(JsonMini.escape(voiceId)).append("\",")
            if (modelId.isNotBlank()) {
                append("\"model_id\":\"").append(JsonMini.escape(modelId)).append("\",")
            }
            append("\"speed\":").append(String.format(Locale.US, "%.2f", speed))
            append("}")
        }
        val body = payload.toByteArray(Charsets.UTF_8)
        val resp = requestWithRetry(
            method = "POST",
            url = "$API_BASE$TTS_PATH",
            apiKey = apiKey,
            body = body,
            idempotencyKey = UUID.randomUUID().toString().replace("-", ""),
        )

        when (resp.status) {
            200 -> {
                if (resp.body.size < 64) throw IllegalStateException("VoiceLab bo'sh audio qaytardi")
                return resp.body
            }
            202 -> {
                val node = JsonMini.parse(String(resp.body, Charsets.UTF_8))
                val statusUrl = node?.get("status_url")?.asText().orEmpty()
                return poll(statusUrl)
            }
            else -> throw IllegalStateException(
                "VoiceLab xatosi (${resp.status}): ${errorMessage(resp.body)}"
            )
        }
    }

    /** 202 javobidan keyin generatsiya tugashini kutib, audio'ni yuklaydi. */
    private fun poll(statusUrl: String): ByteArray {
        if (statusUrl.isBlank()) throw IllegalStateException("VoiceLab 202 qaytardi, status_url yo'q")
        val url = if (statusUrl.startsWith("http")) statusUrl
        else "$API_BASE/" + statusUrl.removePrefix("/")
        val deadline = System.currentTimeMillis() + POLL_TIMEOUT_MS

        while (System.currentTimeMillis() < deadline) {
            val resp = requestWithRetry("GET", url, apiKey = apiKey)
            if (resp.status != 200) {
                throw IllegalStateException("VoiceLab holat so'rovi (${resp.status})")
            }
            val node = JsonMini.parse(String(resp.body, Charsets.UTF_8))
            when (node?.get("status")?.asText()?.lowercase()) {
                "completed" -> {
                    val audioUrl = node?.get("audio_url")?.asText().orEmpty()
                    if (audioUrl.isBlank()) throw IllegalStateException("VoiceLab: audio_url yo'q")
                    // Imzolangan URL — kalit yuborilmaydi (hujjat talabi).
                    val audio = requestWithRetry("GET", audioUrl)
                    if (audio.status != 200 || audio.body.isEmpty()) {
                        throw IllegalStateException("VoiceLab audio yuklanmadi (${audio.status})")
                    }
                    return audio.body
                }
                "failed" -> throw IllegalStateException("VoiceLab generatsiya muvaffaqiyatsiz")
            }
            Thread.sleep(1_000)
        }
        throw IllegalStateException("VoiceLab: audio tayyor bo'lmadi (timeout)")
    }

    /** Bitta so'rov; 429/5xx va tarmoq xatosida cheklangan qayta urinish. */
    private fun requestWithRetry(
        method: String,
        url: String,
        apiKey: String? = null,
        body: ByteArray? = null,
        idempotencyKey: String? = null,
    ): Resp {
        var lastError: Exception? = null
        for (attempt in 1..ATTEMPTS) {
            try {
                val resp = request(method, url, apiKey, body, idempotencyKey)
                if (resp.status in RETRYABLE && attempt < ATTEMPTS) {
                    Thread.sleep(600L * attempt)
                    continue
                }
                return resp
            } catch (e: Exception) {
                lastError = e
                if (attempt < ATTEMPTS) Thread.sleep(600L * attempt)
            }
        }
        throw lastError ?: IllegalStateException("VoiceLab: noma'lum xato")
    }

    private fun request(
        method: String,
        url: String,
        apiKey: String?,
        body: ByteArray?,
        idempotencyKey: String?,
    ): Resp {
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = method
            connectTimeout = timeoutMs
            readTimeout = timeoutMs
            instanceFollowRedirects = true
            setRequestProperty("Accept", "application/json, audio/wav")
            apiKey?.let { setRequestProperty("Authorization", "Bearer $it") }
            idempotencyKey?.let { setRequestProperty("Idempotency-Key", it) }
            if (body != null) {
                doOutput = true
                setRequestProperty("Content-Type", "application/json")
            }
        }
        try {
            if (body != null) conn.outputStream.use { it.write(body) }
            val status = conn.responseCode
            val stream = if (status in 200..299) conn.inputStream else conn.errorStream
            val bytes = stream?.use { it.readBytes() } ?: ByteArray(0)
            return Resp(status, bytes)
        } finally {
            conn.disconnect()
        }
    }

    private fun errorMessage(body: ByteArray): String {
        val raw = String(body, Charsets.UTF_8).trim()
        if (raw.isEmpty()) return "javob bo'sh"
        val node = JsonMini.parse(raw)
        val error = node?.get("error")
        val code = error?.get("code")?.asText() ?: error?.get("type")?.asText()
        val message = error?.get("message")?.asText()
        val text = listOfNotNull(code, message).joinToString(": ")
        return (text.ifBlank { node?.get("message")?.asText() ?: raw }).take(200)
    }

    // ------------------------------------------------------- Matn / WAV bilan ishlash

    /** Matnni gap chegaralarida [limit] dan oshmaydigan bo'laklarga ajratadi. */
    private fun splitText(text: String, limit: Int): List<String> {
        val source = text.trim()
        if (source.isEmpty()) return emptyList()
        if (source.length <= limit) return listOf(source)

        val out = ArrayList<String>()
        var current = StringBuilder()
        for (sentenceRaw in source.split(SENTENCE_BREAK)) {
            var sentence = sentenceRaw.trim()
            if (sentence.isEmpty()) continue
            while (sentence.length > limit) {
                var cut = sentence.lastIndexOf(' ', limit - 1)
                if (cut < limit / 2) cut = limit
                if (current.isNotEmpty()) {
                    out += current.toString().trim()
                    current = StringBuilder()
                }
                out += sentence.substring(0, cut).trim()
                sentence = sentence.substring(cut).trimStart()
            }
            val candidate = if (current.isEmpty()) sentence else "$current $sentence"
            if (candidate.length > limit) {
                out += current.toString().trim()
                current = StringBuilder(sentence)
            } else {
                current = StringBuilder(candidate)
            }
        }
        if (current.isNotBlank()) out += current.toString().trim()
        return out.filter { it.isNotBlank() }
    }

    private fun clampSpeed(value: Float): Float = when {
        value.isNaN() -> 1.0f
        else -> value.coerceIn(0.5f, 2.0f)
    }

    /** RIFF/WAV'dan `fmt ` va `data` bo'laklarini ajratadi. */
    private fun readWavParts(bytes: ByteArray): Pair<ByteArray, ByteArray> {
        fun u32(off: Int): Int =
            (bytes[off].toInt() and 0xFF) or
                ((bytes[off + 1].toInt() and 0xFF) shl 8) or
                ((bytes[off + 2].toInt() and 0xFF) shl 16) or
                ((bytes[off + 3].toInt() and 0xFF) shl 24)

        require(bytes.size > 44) { "VoiceLab WAV juda qisqa" }
        require(ascii(bytes, 0) == "RIFF" && ascii(bytes, 8) == "WAVE") { "VoiceLab WAV o'qilmadi" }

        var fmt: ByteArray? = null
        var data: ByteArray? = null
        var off = 12
        while (off + 8 <= bytes.size) {
            val id = ascii(bytes, off)
            val size = u32(off + 4)
            val start = off + 8
            if (size < 0 || start + size > bytes.size) break
            when (id) {
                "fmt " -> if (fmt == null) fmt = bytes.copyOfRange(start, start + size)
                "data" -> if (data == null) data = bytes.copyOfRange(start, start + size)
            }
            off = start + size + (size % 2)
        }
        val fmtBytes = fmt ?: throw IllegalStateException("VoiceLab WAV'da fmt yo'q")
        val dataBytes = data ?: throw IllegalStateException("VoiceLab WAV'da data yo'q")
        return fmtBytes to dataBytes
    }

    /** Bir xil formatdagi WAV bo'laklarini bitta WAV ga birlashtiradi. */
    private fun mergeWav(parts: List<ByteArray>): ByteArray {
        if (parts.isEmpty()) throw IllegalStateException("VoiceLab bo'sh audio qaytardi")
        if (parts.size == 1) return parts[0]

        val parsed = parts.map { readWavParts(it) }
        val fmt = parsed.first().first
        if (parsed.any { !it.first.contentEquals(fmt) }) {
            throw IllegalStateException("VoiceLab bo'laklari turli formatda")
        }
        val total = parsed.sumOf { it.second.size }
        val out = ByteArrayOutputStream(44 + total)
        fun le32(value: Int) {
            out.write(value and 0xFF)
            out.write((value shr 8) and 0xFF)
            out.write((value shr 16) and 0xFF)
            out.write((value shr 24) and 0xFF)
        }
        out.write("RIFF".toByteArray(Charsets.US_ASCII))
        le32(36 + total)
        out.write("WAVE".toByteArray(Charsets.US_ASCII))
        out.write("fmt ".toByteArray(Charsets.US_ASCII))
        le32(fmt.size)
        out.write(fmt)
        out.write("data".toByteArray(Charsets.US_ASCII))
        le32(total)
        parsed.forEach { out.write(it.second) }
        return out.toByteArray()
    }

    private fun ascii(bytes: ByteArray, offset: Int): String =
        String(bytes, offset, 4, Charsets.US_ASCII)

    private companion object {
        const val API_BASE = "https://api.voicelab.uz"
        const val TTS_PATH = "/v1/tts"

        /** Windows `.env` dagi VOICELAB_* qiymatlari bilan bir xil bo'lishi kerak. */
        // Kalit manba kodda: shaxsiy ilova (xuddi backend/atria kalitlari kabi).
        const val API_KEY = "vlk_MvUgbPV2LoCVwzzY_57IdmXszqID-RsPT41UbOzGRLg"
        const val VOICE_ID = "voice_7b350d91-4e56-4bc3-869c-8cd6ba646c3c"
        const val LANGUAGE = "uz"
        const val MODEL_ID = ""

        const val MAX_CHARS = 4500
        const val MAX_CHUNKS = 8

        const val ATTEMPTS = 3
        const val POLL_TIMEOUT_MS = 120_000L
        val RETRYABLE = setOf(429, 500, 502, 503, 504)
        val SENTENCE_BREAK = Regex("(?<=[.!?])\\s+")
    }
}
