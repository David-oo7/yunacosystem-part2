package com.yuna.launcher.hub

import com.yuna.launcher.assistant.online.JsonNode
import java.io.IOException
import java.io.InputStream
import java.io.InterruptedIOException
import java.io.OutputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.util.concurrent.atomic.AtomicLong

/**
 * HubClient - telefonni laptopdagi Aelira hub'iga (Tailscale tarmog'i orqali)
 * ulaydigan oddiy TCP mijoz. Python `net/hub_server.py` mobil protokolining
 * mijoz tomonini bajaradi: HELLO => CHAT_REQ / LAPTOP_CMD => javoblar.
 *
 * Siyosat:
 *  - blokllovchi socket IO - faqat IO oqimida chaqiriladi (Dispatchers.IO);
 *  - ulanish/xatoda halol xabar qaytadi - soxta javob uydirmaymiz;
 *  - token EncryptedSharedPreferences'dan o'qiladi, loglarga yozilmaydi.
 */
class HubClient(
    /** ANDROID_ID kabi barqaror identifikator - hub device_id shu bo'yicha kuzatadi. */
    private val deviceId: String,
    private val deviceName: String,
) {
    private val seq = AtomicLong(System.currentTimeMillis())

    /** So'rovlar orasidagi bog'lovchi id (Python tomonda ham `req_id`). */
    fun nextReqId(): String = "mob-${seq.incrementAndGet()}"

    /**
     * Ulanish + HELLO(role=mobile) qiladi va [Session] qaytaradi.
     * Token xato / host javob bermasa [Result.failure] aniq sabab bilan keladi.
     */
    fun open(host: String, port: Int, token: String, connectTimeoutMs: Int = 10_000): Result<Session> =
        try {
            val socket = Socket()
            socket.connect(InetSocketAddress(host, port), connectTimeoutMs)
            socket.soTimeout = connectTimeoutMs
            val input = socket.getInputStream()
            val output = socket.getOutputStream()
            HubProtocol.send(
                output,
                HubProtocol.HELLO,
                mapOf(
                    "token" to token,
                    "device_id" to deviceId,
                    "name" to deviceName,
                    "role" to "mobile",
                ),
            )
            val ack = HubProtocol.recv(input)
            socket.soTimeout = 0 // keyingi o'qishlar Session timeout'lariga bo'ysunadi
            when {
                ack == null || ack["kind"]?.asText() != HubProtocol.HELLO_ACK -> {
                    runCatching { socket.close() }
                    Result.failure(IOException("HELLO_ACK kelmadi - server javob bermadi"))
                }
                !HubProtocol.truthy(ack["ok"]) -> {
                    runCatching { socket.close() }
                    val reason = ack["reason"]?.asText().orEmpty()
                    Result.failure(IOException(reason.ifBlank { "Ulanish rad etildi (token/device_id)" }))
                }
                else -> Result.success(Session(socket, input, output))
            }
        } catch (e: Exception) {
            Result.failure(e)
        }

    /** Ulangan holda [block] ni bajaradi; session har xolda yopiladi. */
    fun withSession(host: String, port: Int, token: String, block: (Session) -> Unit): Result<Unit> =
        open(host, port, token).mapCatching { session ->
            try {
                block(session)
            } finally {
                session.close()
            }
        }

    /** ochiq seansni qayta ishlatish (so'rovlar orasida qayta-qayta ulanmaslik uchun). */
    @Volatile
    private var cached: CachedSession? = null
    private val cacheLock = Any()

    private class CachedSession(val key: String, val session: Session)

    fun sessionKey(host: String, port: Int, token: String, userId: String) =
        "$host:$port:$userId:${token.hashCode()}"

    /**
     * CHAT_REQ yuborib javob oladi. Mos ochiq session bo'lsa shuni ishlatadi;
     * bo'lmasa yoki uzilgan bo'lsa yangi ochadi va muvaffaqiyatda ochiq
     * qoldiradi (keyingi so'rovlar tezroq bo'ladi).
     */
    fun chatCached(
        host: String,
        port: Int,
        token: String,
        userId: String,
        text: String,
        timeoutMs: Int = 45_000,
    ): Result<String> {
        val key = sessionKey(host, port, token, userId)
        // Eski/xato kalitli ochiq session bo'lsa - yopamiz.
        synchronized(cacheLock) {
            val entry = cached
            if (entry != null && (entry.key != key || entry.session.isClosed)) {
                runCatching { entry.session.close() }
                cached = null
            }
        }
        val reqId = nextReqId()
        return runCatching {
            val session = synchronized(cacheLock) { cached?.session }
                ?: open(host, port, token).getOrThrow().also { fresh ->
                    synchronized(cacheLock) { cached = CachedSession(key, fresh) }
                }
            try {
                session.chat(userId, text, timeoutMs, reqId = reqId)
            } catch (e: Throwable) {
                // Ishlmagan session tashlab yuboriladi - keyingi urinish ochiladi.
                synchronized(cacheLock) {
                    runCatching { session.close() }
                    cached = null
                }
                throw e
            }
        }
    }

    fun closeCachedSession() {
        synchronized(cacheLock) {
            cached?.let { runCatching { it.session.close() } }
            cached = null
        }
    }

    /**
     * Xotiralarni (notes) laptopga MEM_PUSH orqali uzatadi. [chatCached] kabi
     * mos ochiq session'ni qayta ishlatadi; uzilgan bo'lsa yangi ochadi.
     * Muvaffaqiyatda server saqlagan son ([HubResult.Synced.saved] manosi) qaytadi.
     */
    fun pushMemoriesCached(
        host: String,
        port: Int,
        token: String,
        userId: String,
        memories: List<Map<String, Any?>>,
        timeoutMs: Int = 20_000,
    ): Result<Int> {
        if (memories.isEmpty()) return Result.success(0)
        val key = sessionKey(host, port, token, userId)
        synchronized(cacheLock) {
            val entry = cached
            if (entry != null && (entry.key != key || entry.session.isClosed)) {
                runCatching { entry.session.close() }
                cached = null
            }
        }
        val reqId = nextReqId()
        return runCatching {
            val session = synchronized(cacheLock) { cached?.session }
                ?: open(host, port, token).getOrThrow().also { fresh ->
                    synchronized(cacheLock) { cached = CachedSession(key, fresh) }
                }
            try {
                session.memPush(userId, memories, timeoutMs, reqId = reqId)
            } catch (e: Throwable) {
                synchronized(cacheLock) {
                    runCatching { session.close() }
                    cached = null
                }
                throw e
            }
        }
    }

    /** Bitta ochiq TCP ulanish; bitta so'rov => bitta javob (hub bir oqimli). */
    inner class Session(
        private val socket: Socket,
        private val input: InputStream,
        private val output: OutputStream,
    ) {
        val isClosed: Boolean get() = socket.isClosed

        fun close() {
            runCatching { socket.close() }
        }

        /** [block] ni socket soTimeout bilan qayta o'raydi; timeout -> IOException. */
        private fun <T> await(timeoutMs: Int, block: () -> T): T {
            socket.soTimeout = timeoutMs.coerceAtLeast(1_000)
            return try {
                block()
            } catch (e: InterruptedIOException) {
                throw IOException("Javob kutilayotib vaqt tugadi (${timeoutMs} ms)", e)
            } finally {
                socket.soTimeout = 0
            }
        }

        /**
         * Kutilgan [kind] javobgacha bo'lgan xabarlarni o'qiydi. EOF -> null.
         * DEVICE_REVOKED kabi oraliq xabarlar shu yerda tashlab yuboriladi.
         */
        private fun awaitKind(kind: String, timeoutMs: Int): JsonNode? = await(timeoutMs) {
            var found: JsonNode? = null
            var done = false
            while (!done) {
                val msg = HubProtocol.recv(input)
                if (msg == null) {
                    found = null // EOF - ulanish yopildi
                    done = true
                } else if (msg["kind"]?.asText() == kind) {
                    found = msg
                    done = true
                }
                // boshqa turdagi oraliq xabarlar (DEVICE_REVOKED...) tashlanadi.
            }
            found
        }

        /** CHAT_REQ => CHAT_RESP.result (laptopdagi Aelira assistant javobi). */
        fun chat(userId: String, text: String, timeoutMs: Int = 45_000, reqId: String = nextReqId()): String {
            HubProtocol.send(
                output,
                HubProtocol.CHAT_REQ,
                mapOf("req_id" to reqId, "user_id" to userId, "text" to text),
            )
            val resp = awaitKind(HubProtocol.CHAT_RESP, timeoutMs)
                ?: throw IOException("Ulanish yopildi (CHAT_RESP kelmadi)")
            val gotReq = resp["req_id"]?.asText()
            if (gotReq != null && gotReq != reqId) throw IOException("Javob req_id mos kelmadi")
            return resp["result"]?.asText().orEmpty()
        }

        /**
         * MEM_PUSH => SYNC_ACK: xotiralarni laptop bazasiga yuboradi.
         * [memories] har biri {content, category, importance}. Server `ok` va
         * `saved` ni qaytaradi; ok bo'lmasa/topilmasa [IOException].
         */
        fun memPush(
            userId: String,
            memories: List<Map<String, Any?>>,
            timeoutMs: Int = 20_000,
            reqId: String = nextReqId(),
        ): Int {
            HubProtocol.send(
                output,
                HubProtocol.MEM_PUSH,
                mapOf(
                    "req_id" to reqId,
                    "user_id" to userId,
                    "memories" to memories,
                ),
            )
            val ack = awaitKind(HubProtocol.SYNC_ACK, timeoutMs)
                ?: throw IOException("Ulanish yopildi (SYNC_ACK kelmadi)")
            val gotReq = ack["req_id"]?.asText()
            if (gotReq != null && gotReq != reqId) throw IOException("Javob req_id mos kelmadi")
            if (!HubProtocol.truthy(ack["ok"])) {
                throw IOException(ack["reason"]?.asText().orEmpty().ifBlank { "laptop xotirani saqlamadi" })
            }
            return ack["saved"]?.let { (it as? JsonNode.Num)?.value?.toInt() } ?: memories.size
        }

        /** LAPTOP_CMD => LAPTOP_CMD_RESP.result (hub'dagi oq ro'yxat amallari). */
        fun laptopCmd(
            name: String,
            arguments: Map<String, Any?>,
            userId: String,
            timeoutMs: Int = 20_000,
            reqId: String = nextReqId(),
        ): String {
            HubProtocol.send(
                output,
                HubProtocol.LAPTOP_CMD,
                mapOf(
                    "req_id" to reqId,
                    "name" to name,
                    // hub Python tomoni str arguments'ni json.loads qiladi -
                    // shuning uchun obyektani SATR ko'rinishida yuboramiz.
                    "arguments" to HubProtocol.encodeObject(arguments),
                    "user_id" to userId,
                ),
            )
            val resp = awaitKind(HubProtocol.LAPTOP_CMD_RESP, timeoutMs)
                ?: throw IOException("Ulanish yopildi (LAPTOP_CMD_RESP kelmadi)")
            return resp["result"]?.asText().orEmpty()
        }

        /** Xavfli amal tasdig'i uchun CONFIRM (javob kutilmaydi). */
        fun confirm(confirmationId: String, approved: Boolean, userId: String) {
            HubProtocol.send(
                output,
                HubProtocol.CONFIRM,
                mapOf(
                    "confirmation_id" to confirmationId,
                    "approved" to approved,
                    "user_id" to userId,
                ),
            )
        }

        /** HEARTBEAT - hub last_seen ni yangilab boradi (uzun seanslar uchun). */
        fun heartbeat() {
            HubProtocol.send(output, HubProtocol.HEARTBEAT)
        }
    }
}
