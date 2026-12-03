package com.yuna.launcher.assistant.online

/**
 * Mini JSON o'quvchi (faqat API javoblarini parse qilish uchun yetarli).
 *
 * Nima uchun kutubxona emas: (1) qo'shimcha dependency kerak emas,
 * (2) Android'siz JVM unit testlarida ham ishlaydi (org.json stub bo'ladi).
 */
internal sealed class JsonNode {
    data class Obj(val members: Map<String, JsonNode>) : JsonNode()
    data class Arr(val items: List<JsonNode>) : JsonNode()
    data class Str(val value: String) : JsonNode()
    data class Num(val value: Double) : JsonNode()
    data class Bool(val value: Boolean) : JsonNode()
    data object NullValue : JsonNode()

    operator fun get(key: String): JsonNode? = (this as? Obj)?.members?.get(key)

    fun at(index: Int): JsonNode? = (this as? Arr)?.items?.getOrNull(index)

    fun asText(): String? = (this as? Str)?.value

    /** "choices" -> 0 -> "message" -> "content" kabi yo'lni o'qiydi. */
    fun dig(vararg segments: Any): JsonNode? {
        var current: JsonNode? = this
        for (s in segments) {
            current = when (s) {
                is Int -> current?.at(s)
                else -> current?.get(s.toString())
            } ?: return null
        }
        return current
    }
}

internal object JsonMini {

    fun escape(value: String): String = buildString(value.length + 8) {
        for (ch in value) {
            when (ch) {
                '"' -> append("\\\"")
                '\\' -> append("\\\\")
                '\n' -> append("\\n")
                '\r' -> append("\\r")
                '\t' -> append("\\t")
                else -> if (ch.code < 0x20) append("\\u").append(ch.code.toString(16).padStart(4, '0'))
                else append(ch)
            }
        }
    }

    /** noto'g'ri JSON bo'lsa null (fallback'da xabar beriladi). */
    fun parse(raw: String): JsonNode? = runCatching { Parser(raw).parseRoot() }.getOrNull()

    private class Parser(private val src: String) {
        private var i = 0

        fun parseRoot(): JsonNode {
            val node = parseValue()
            skipWs()
            return node
        }

        private fun parseValue(): JsonNode {
            skipWs()
            return when (peek()) {
                '{' -> parseObject()
                '[' -> parseArray()
                '"' -> JsonNode.Str(parseString())
                't' -> readLiteral("true") { JsonNode.Bool(true) }
                'f' -> readLiteral("false") { JsonNode.Bool(false) }
                'n' -> readLiteral("null") { JsonNode.NullValue }
                else -> parseNumber()
            }
        }

        private fun parseObject(): JsonNode {
            expect('{')
            val members = LinkedHashMap<String, JsonNode>()
            skipWs()
            if (peek() == '}') {
                i++
                return JsonNode.Obj(members)
            }
            while (true) {
                skipWs()
                val key = parseString()
                skipWs()
                expect(':')
                members[key] = parseValue()
                skipWs()
                when (peek()) {
                    ',' -> i++
                    '}' -> {
                        i++
                        return JsonNode.Obj(members)
                    }
                    else -> throw IllegalArgumentException("JSON object kutilmagan belgi: ${peek()}")
                }
            }
        }

        private fun parseArray(): JsonNode {
            expect('[')
            val items = ArrayList<JsonNode>()
            skipWs()
            if (peek() == ']') {
                i++
                return JsonNode.Arr(items)
            }
            while (true) {
                items += parseValue()
                skipWs()
                when (peek()) {
                    ',' -> i++
                    ']' -> {
                        i++
                        return JsonNode.Arr(items)
                    }
                    else -> throw IllegalArgumentException("JSON array kutilmagan belgi: ${peek()}")
                }
            }
        }

        private fun parseString(): String {
            skipWs()
            expect('"')
            val sb = StringBuilder()
            while (i < src.length) {
                val ch = src[i++]
                if (ch == '"') return sb.toString()
                if (ch != '\\') {
                    sb.append(ch)
                    continue
                }
                if (i >= src.length) break
                when (val esc = src[i++]) {
                    '"' -> sb.append('"')
                    '\\' -> sb.append('\\')
                    '/' -> sb.append('/')
                    'b' -> sb.append('\b')
                    'f' -> sb.append('\u000C')
                    'n' -> sb.append('\n')
                    'r' -> sb.append('\r')
                    't' -> sb.append('\t')
                    'u' -> {
                        val hex = src.substring(i, minOf(i + 4, src.length))
                        i += hex.length
                        sb.append(hex.toIntOrNull(16)?.toChar() ?: ' ')
                    }
                    else -> sb.append(esc)
                }
            }
            throw IllegalArgumentException("Tugallanmagan satr")
        }

        private fun parseNumber(): JsonNode {
            val start = i
            if (peek() == '-') i++
            while (i < src.length && (src[i].isDigit() || src[i] == '.' || src[i] == 'e' ||
                src[i] == 'E' || src[i] == '+' || src[i] == '-')
            ) {
                i++
            }
            val token = src.substring(start, i)
            return JsonNode.Num(token.toDoubleOrNull() ?: throw IllegalArgumentException("Son emas: $token"))
        }

        private inline fun readLiteral(word: String, block: () -> JsonNode): JsonNode {
            if (!src.startsWith(word, i)) throw IllegalArgumentException("Kutilmagan token: $word")
            i += word.length
            return block()
        }

        private fun peek(): Char? = src.getOrNull(i)

        private fun expect(ch: Char) {
            if (peek() != ch) throw IllegalArgumentException("JSON'da '$ch' kutilgan, topildi: ${peek()}")
            i++
        }

        private fun skipWs() {
            while (i < src.length && src[i].isWhitespace()) i++
        }
    }
}
