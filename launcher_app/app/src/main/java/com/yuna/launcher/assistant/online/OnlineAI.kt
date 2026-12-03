package com.yuna.launcher.assistant.online

import com.yuna.launcher.domain.model.ChatMessage
import com.yuna.launcher.domain.model.MessageRole
import java.net.HttpURLConnection
import java.net.URI
import java.net.URL
import java.util.concurrent.TimeoutException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * AI provayder sozlamasi va xavfsizlik tekshiruvi.
 *
 * Qoidalar (prompt 5- va 12-bo'limlar):
 *  - tashqi manzillar FAQAT HTTPS;
 *  - http:// faqat loopback yoki mahalliy (RFC1918) manzilga ruxsat etiladi
 *    (Ollama/LM Studio kabi lokal modellar uchun);
 *  - kalit bu yerda faqat so'rov vaqtida turadi, diskka yozilmaydi.
 */
data class ProviderConfig(
    val baseUrl: String,
    val model: String,
    val apiKey: String,
    val timeoutMs: Int = DEFAULT_TIMEOUT_MS,
) {
    /** chat/completions to'liq manzili (OpenAI-mos API'lar uchun). */
    fun completionsUrl(): String {
        val trimmed = baseUrl.trim().trimEnd('/')
        return if (trimmed.endsWith("/chat/completions")) trimmed else "$trimmed/chat/completions"
    }

    /** Xato bo'lsa foydalanuvchiga ko'rsatiladigan xabar, aks holda null. */
    fun validate(): String? {
        val url = baseUrl.trim()
        if (url.isBlank()) return "AI manzili (base URL) kiritilmagan."
        if (model.isBlank()) return "Model nomi kiritilmagan."
        val uri = runCatching { URI(url) }.getOrNull()
            ?: return "Manzil noto'g'ri: $url"
        val scheme = uri.scheme?.lowercase()
        if (scheme != "http" && scheme != "https") return "Manzil http:// yoki https:// bilan boshlanishi kerak."
        val host = uri.host
        if (host.isNullOrBlank()) return "Manzilda host nomi yo'q."
        if (scheme == "http" && !isLocalHost(host)) {
            return "Xavfsizlik: tashqi manzil faqat https:// bo'lishi kerak ($host)."
        }
        if (timeoutMs < 1_000 || timeoutMs > 120_000) return "Taym-aut 1000..120000 ms oralig'ida bo'lsin."
        return null
    }

    companion object {
        const val DEFAULT_TIMEOUT_MS = 20_000

        /** Loopback va maxsus mahalliy tarmoq manzillari (RFC1918). */
        fun isLocalHost(host: String): Boolean {
            val h = host.lowercase().removePrefix("[").removeSuffix("]")
            if (h == "localhost" || h.endsWith(".localhost")) return true
            if (h == "::1") return true
            if (h.startsWith("127.")) return true
            if (h.startsWith("10.")) return true
            if (h.startsWith("192.168.")) return true
            if (h.startsWith("169.254.")) return true // link-local
            if (h.startsWith("172.")) {
                val second = h.substringAfter('.').substringBefore('.').toIntOrNull() ?: -1
                if (second in 16..31) return true
            }
            if (h.startsWith("fc") || h.startsWith("fd")) return true // ULA
            return false
        }
    }
}

/** HTTP javobi (status + body). */
data class HttpResp(val status: Int, val body: String)

/** So'rov tashuvchi qatlam - testlarda almashtirish uchun interfeys. */
interface HttpTransport {
    fun postJson(url: String, jsonBody: String, apiKey: String, timeoutMs: Int): HttpResp
}

/** Standart HttpURLConnection implementatsiyasi (HTTPS, taym-aut bilan). */
class OpenAiHttpTransport : HttpTransport {
    override fun postJson(url: String, jsonBody: String, apiKey: String, timeoutMs: Int): HttpResp {
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            connectTimeout = timeoutMs
            readTimeout = timeoutMs
            doOutput = true
            instanceFollowRedirects = true
            setRequestProperty("Content-Type", "application/json; charset=utf-8")
            setRequestProperty("Accept", "application/json")
            if (apiKey.isNotBlank()) setRequestProperty("Authorization", "Bearer $apiKey")
        }
        return try {
            conn.outputStream.use { it.write(jsonBody.toByteArray(Charsets.UTF_8)) }
            val status = conn.responseCode
            val stream = if (status in 200..299) conn.inputStream else conn.errorStream
            val body = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            HttpResp(status, body)
        } finally {
            conn.disconnect()
        }
    }
}

/** AI javobi natijasi. */
sealed interface AiResult {
    data class Ok(val text: String) : AiResult

    /** [retryable] = true - tarmoq/limit/xizmat xatosi, qayta urinish ma'noli. */
    data class Failed(val message: String, val retryable: Boolean) : AiResult
}

/**
 * Onlayn AI mijozzi: OpenAI-mos `/chat/completions` API'lariga so'rov yuboradi.
 * Groq, OpenRouter, Gemini-ning OpenAI-mos uchi va lokal Ollama/LM Studio shu
 * kontrakt bilan ishlaydi - kalit foydalanuvchi tomonidan kiritiladi.
 */
class OnlineAI(
    private val transport: HttpTransport = OpenAiHttpTransport(),
    private val ioDispatcher: CoroutineDispatcher = Dispatchers.IO,
) {

    /** So'rovni bajaradi; hech qachon exception o'tkazmaydi (AiResult.Failed qaytaradi). */
    suspend fun complete(
        config: ProviderConfig,
        systemPrompt: String,
        history: List<ChatMessage>,
        userText: String,
    ): AiResult {
        config.validate()?.let { return AiResult.Failed(it, retryable = false) }
        val body = buildBody(config.model, systemPrompt, history, userText)
        return withContext(ioDispatcher) {
            try {
                val resp = transport.postJson(
                    url = config.completionsUrl(),
                    jsonBody = body,
                    apiKey = config.apiKey,
                    timeoutMs = config.timeoutMs,
                )
                mapResponse(resp)
            } catch (exc: TimeoutException) {
                AiResult.Failed("Server javob berishga ulurmadi (taym-aut).", retryable = true)
            } catch (exc: java.io.IOException) {
                AiResult.Failed("Tarmoq uzildi yoki serverga yetib bo'lmadi.", retryable = true)
            } catch (exc: Exception) {
                AiResult.Failed("So'rov bajarilmadi: ${exc.message ?: exc.javaClass.simpleName}", retryable = false)
            }
        }
    }

    /**
     * OpenAI-mos so'rov tanasi: {"model":..,"messages":[..],"temperature":0.6,"stream":false}
     * Mahalliy xizmatlar uchun qo'shimcha maydonlar yuborilmaydi (eng keng moslik).
     */
    internal fun buildBody(
        model: String,
        systemPrompt: String,
        history: List<ChatMessage>,
        userText: String,
    ): String {
        val messages = StringBuilder()

        fun push(role: String, content: String) {
            if (messages.isNotEmpty()) messages.append(',')
            messages.append("""{"role":"$role","content":"${JsonMini.escape(content)}"}""")
        }

        push("system", systemPrompt)
        history.takeLast(MAX_HISTORY).forEach { msg ->
            if (msg.text.isNotBlank()) {
                push(
                    if (msg.role == MessageRole.ASSISTANT) "assistant" else "user",
                    msg.text,
                )
            }
        }
        push("user", userText)

        return buildString {
            append('{')
            append("\"model\":\"").append(JsonMini.escape(model)).append("\",")
            append("\"temperature\":0.6,")
            append("\"stream\":false,")
            append("\"messages\":[").append(messages).append(']')
            append('}')
        }
    }

    /**
     * Tasvir tushunish (vision): base64 JPEG/PNG + savol. OpenAI-mos
     * content-part formati (`image_url` data URL) - Gemini/OpenRouter va ko'p
     * vizual modellar qo'llab-quvvatlaydi. Xato bo'lsa [AiResult.Failed].
     */
    suspend fun completeWithImage(
        config: ProviderConfig,
        systemPrompt: String,
        question: String,
        imageBase64: String,
        mime: String = "image/jpeg",
    ): AiResult {
        config.validate()?.let { return AiResult.Failed(it, retryable = false) }
        val body = buildImageBody(config.model, systemPrompt, question, imageBase64, mime)
        return withContext(ioDispatcher) {
            try {
                val resp = transport.postJson(
                    url = config.completionsUrl(),
                    jsonBody = body,
                    apiKey = config.apiKey,
                    timeoutMs = config.timeoutMs,
                )
                mapResponse(resp)
            } catch (exc: TimeoutException) {
                AiResult.Failed("Server javob berishga ulurmadi (taym-aut).", retryable = true)
            } catch (exc: java.io.IOException) {
                AiResult.Failed("Tarmoq uzildi yoki serverga yetib bo'lmadi.", retryable = true)
            } catch (exc: Exception) {
                AiResult.Failed("So'rov bajarilmadi: ${exc.message ?: exc.javaClass.simpleName}", retryable = false)
            }
        }
    }

    /**
     * Vision so'rov tanasi: system (matn) + user (content massiv: text + image_url).
     * [imageBase64] - data URL ichidagi sof base64 (prefiksiz).
     */
    internal fun buildImageBody(
        model: String,
        systemPrompt: String,
        question: String,
        imageBase64: String,
        mime: String,
    ): String {
        val userContent = buildString {
            append("""{"role":"user","content":[""")
            append("""{"type":"text","text":"${JsonMini.escape(question)}"},""")
            append("""{"type":"image_url","image_url":{"url":"data:$mime;base64,${JsonMini.escape(imageBase64)}"}}""")
            append("]}")
        }
        val system = """{"role":"system","content":"${JsonMini.escape(systemPrompt)}"}"""
        return buildString {
            append('{')
            append("\"model\":\"").append(JsonMini.escape(model)).append("\",")
            append("\"temperature\":0.6,")
            append("\"stream\":false,")
            append("\"messages\":[").append(system).append(',').append(userContent).append(']')
            append('}')
        }
    }

    private fun mapResponse(resp: HttpResp): AiResult {
        val node = JsonMini.parse(resp.body)
        if (resp.status in 200..299) {
            val content = node?.dig("choices", 0, "message", "content")?.asText()
            if (!content.isNullOrBlank()) return AiResult.Ok(content.trim())
            val plain = node?.dig("content")?.asText() ?: node?.dig("output_text")?.asText()
            return if (!plain.isNullOrBlank()) AiResult.Ok(plain.trim())
            else AiResult.Failed("Server javobi kutilgan formatda kelmadi.", retryable = false)
        }
        val apiMessage = node?.dig("error", "message")?.asText()
            ?: node?.dig("message")?.asText()
            ?: resp.body.take(160)
        return when (resp.status) {
            401, 403 -> AiResult.Failed("API kaliti yaroqsiz yoki ruxsat yo'q: $apiMessage", retryable = false)
            404 -> AiResult.Failed("Model yoki manzil topilmadi: $apiMessage", retryable = false)
            429 -> AiResult.Failed("So'rov limiti tugadi (birovdan keyin qayta urinib ko'ring).", retryable = true)
            in 500..599 -> AiResult.Failed("Provayder xatosi (${resp.status}): $apiMessage", retryable = true)
            else -> AiResult.Failed("Server xatosi (${resp.status}): $apiMessage", retryable = false)
        }
    }

    private companion object {
        const val MAX_HISTORY = 12
    }
}
