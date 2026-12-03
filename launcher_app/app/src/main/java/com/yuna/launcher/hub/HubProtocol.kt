package com.yuna.launcher.hub

import com.yuna.launcher.assistant.online.JsonMini
import com.yuna.launcher.assistant.online.JsonNode
import java.io.DataInputStream
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream

/**
 * Aelira hub protokoli (net/protocol.py bilan ayni mos):
 * har bir xabar = 4 bayt katta-endian uzunlik + UTF-8 JSON.
 * Maksimal freym 32 MiB - undan kattasi rad etiladi.
 *
 * Bu fayl Android'siz (JVM testlarda ServerSocket bilan tekshiriladi).
 */
internal object HubProtocol {

    const val MAX_FRAME_BYTES = 32 * 1024 * 1024

    // Xabar turlari - Python tomondagi KIND_* nomlari bilan bir xil.
    const val HELLO = "HELLO"
    const val HELLO_ACK = "HELLO_ACK"
    const val HEARTBEAT = "HEARTBEAT"
    const val CHAT_REQ = "CHAT_REQ"
    const val CHAT_RESP = "CHAT_RESP"
    const val LAPTOP_CMD = "LAPTOP_CMD"
    const val LAPTOP_CMD_RESP = "LAPTOP_CMD_RESP"
    const val FILE_UPLOAD = "FILE_UPLOAD"
    const val FILE_ACK = "FILE_ACK"
    const val CONFIRM = "CONFIRM"
    const val MEM_PULL = "MEM_PULL"
    const val MEM_PUSH = "MEM_PUSH"
    const val SETTINGS_PULL = "SETTINGS_PULL"
    const val SETTINGS_PUSH = "SETTINGS_PUSH"
    const val SYNC_ACK = "SYNC_ACK"
    const val DEVICE_REVOKED = "DEVICE_REVOKED"

    /** JSON obyektini qo'lda yozadi (kalitlar tertibli, qiymatlar escape qilingan). */
    fun encode(obj: Map<String, Any?>): String = buildString(256) {
        append('{')
        obj.entries.filter { it.value != null }.joinToString(",") { (key, value) ->
            "\"${JsonMini.escape(key)}\":${jsonValue(value)}"
        }.let { append(it) }
        append('}')
    }

    private fun jsonValue(value: Any?): String = when (value) {
        is String -> "\"${JsonMini.escape(value)}\""
        is Number, is Boolean -> value.toString()
        // Nested obyekts (masalan MEM_PUSH'dagi `memories` har bir elementi).
        is Map<*, *> -> encode(value.entries.filter { it.value != null }.associate { (k, v) -> k.toString() to v })
        // JSON massivi - server `for m in mems:` deb o'qiydi, shu sabab real
        // array bo'lishi shart (toString emas).
        is List<*> -> value.joinToString(",", "[", "]") { jsonValue(it) }
        null -> "null"
        else -> "\"${JsonMini.escape(value.toString())}\""
    }

    /** Kichik obyektani JSON satrida yozadi (LAPTOP_CMD.arguments kabi). */
    fun encodeObject(obj: Map<String, Any?>): String = encode(obj)

    /**
     * Python `True/False` va `1/0` qiymatlarini bir xil o'qiydi: JSON'da
     * `ok: true` Bool, ba'zi joylarda `1` Num bo'lib keladi.
     */
    fun truthy(node: JsonNode?): Boolean = when (node) {
        is JsonNode.Bool -> node.value
        is JsonNode.Num -> node.value != 0.0
        is JsonNode.Str -> node.value.equals("true", true) || node.value == "1"
        else -> false
    }

    /** Uzunlik-bilan-jamlangan freymni yozadi va flush qiladi. */
    fun writeFrame(out: OutputStream, json: String) {
        val payload = json.toByteArray(Charsets.UTF_8)
        if (payload.size > MAX_FRAME_BYTES) {
            throw IOException("Xabar juda katta: ${payload.size} bayt (chegara $MAX_FRAME_BYTES)")
        }
        out.write(
            byteArrayOf(
                (payload.size ushr 24 and 0xFF).toByte(),
                (payload.size ushr 16 and 0xFF).toByte(),
                (payload.size ushr 8 and 0xFF).toByte(),
                (payload.size and 0xFF).toByte(),
            )
        )
        out.write(payload)
        out.flush()
    }

    /** Bitta freym o'qiydi; toza EOF bo'lsa null. Yaroqsiz hajm - IOException. */
    fun readFrame(`in`: InputStream): String? {
        val ins = if (`in` is DataInputStream) `in` else DataInputStream(`in`)
        // Bosh qism baytma-bayt o'qiladi: birinchi baytda EOF -> null (uloq yopildi),
        // yarim yolda uzilish -> IOException (truncated).
        val b0 = ins.read()
        if (b0 < 0) return null
        val header = ByteArray(4)
        header[0] = b0.toByte()
        ins.readFully(header, 1, 3)
        val length =
            (header[0].toInt() and 0xFF shl 24) or
                (header[1].toInt() and 0xFF shl 16) or
                (header[2].toInt() and 0xFF shl 8) or
                (header[3].toInt() and 0xFF)
        if (length < 0 || length > MAX_FRAME_BYTES) {
            throw IOException("Freym hajmi ruxsat etilgandan katta: $length")
        }
        val body = ByteArray(length)
        ins.readFully(body)
        return String(body, Charsets.UTF_8)
    }

    /** Xabarni `kind` maydoni bilan yuboradi. */
    fun send(out: OutputStream, kind: String, fields: Map<String, Any?> = emptyMap()) {
        val obj = LinkedHashMap<String, Any?>(fields.size + 1)
        obj["kind"] = kind
        obj.putAll(fields)
        writeFrame(out, encode(obj))
    }

    /** Freymni o'qib JSON daraxtiga aylantiradi; EOF -> null, buzuk JSON -> null. */
    fun recv(`in`: InputStream): JsonNode? {
        val raw = readFrame(`in`) ?: return null
        return JsonMini.parse(raw)
    }
}
