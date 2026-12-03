package com.yuna.launcher.voice.edge

import java.io.ByteArrayOutputStream
import java.io.DataInputStream
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.Socket
import java.security.SecureRandom
import java.util.Base64
import javax.net.ssl.SNIHostName
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket
import javax.net.ssl.TrustManagerFactory

/**
 * Juda minimal WebSocket (RFC 6455) mijoji - FAQAT `EdgeTts` uchun kerak.
 *
 * Nima uchun kutubxona emas? Loyiha ixtiyoriy tashqi bog'liqliklarni
 * kamaytirishni maqsad qilgan (README 11-bo'lim, 2-band). Bizga faqat
 * shu kerak: TLS ulanish + HTTP upgrade, masked text/binary frame yuborish,
 * text/binary frame o'qish, ping/pong va close. Permessage-deflate
 * KELISHILMAYDI (server shunisiz ham ishlaydi).
 */
class MiniWebSocket private constructor(private val socket: Socket, stream: InputStream) {

    class ClosedException(message: String) : IOException(message)

    // Diqqat: header o'qishda ishlatilgan SHU bir stream'dan davom etamiz -
    // yangi buffered oqim ochsak keyingi frame baytlari eski buferda qoladi.
    private val input = DataInputStream(stream)
    private val output: OutputStream = socket.getOutputStream()
    private val random = SecureRandom()

    fun sendText(text: String) {
        sendFrame(OP_TEXT, text.toByteArray(Charsets.UTF_8))
    }

    /** Yagona (bo'linmagan) frame yuboradi; klient frame'lari doim masked. */
    private fun sendFrame(opcode: Int, payload: ByteArray) {
        val header = ByteArrayOutputStream(14)
        header.write(0x80 or opcode) // FIN + opcode
        val len = payload.size
        when {
            len < 126 -> header.write(0x80 or len)
            len <= 0xFFFF -> {
                header.write(0x80 or 126)
                header.write((len ushr 8) and 0xFF)
                header.write(len and 0xFF)
            }
            else -> {
                header.write(0x80 or 127)
                for (shift in 56 downTo 0 step 8) {
                    header.write(((len.toLong() ushr shift) and 0xFF).toInt())
                }
            }
        }
        val mask = ByteArray(4)
        random.nextBytes(mask)
        header.write(mask)
        output.write(header.toByteArray())
        for (i in payload.indices) {
            output.write(payload[i].toInt() xor mask[i % 4].toInt())
        }
        output.flush()
    }

    data class Frame(val opcode: Int, val payload: ByteArray)

    /**
     * Keyingi to'liq message'ni o'qiydi (continuation'larni yig'adi).
     * PING'ga avtomatik PONG qaytaradi; CLOSE yoki oqim tugasa [ClosedException].
     */
    fun receive(): Frame {
        var opcode = -1
        val body = ByteArrayOutputStream(64 * 1024)
        while (true) {
            val first = input.read()
            if (first < 0) throw ClosedException("oqim yopildi")
            val fin = first and 0x80 != 0
            val op = first and 0x0F
            val second = input.read()
            if (second < 0) throw ClosedException("oqim yopildi")
            val masked = second and 0x80 != 0
            var len = second and 0x7F
            if (len == 126) {
                len = ((input.read() and 0xFF) shl 8) or (input.read() and 0xFF)
            } else if (len == 127) {
                var long = 0L
                repeat(8) { long = (long shl 8) or (input.read().toLong() and 0xFF) }
                if (long > Int.MAX_VALUE) throw ClosedException("frame juda katta")
                len = long.toInt()
            }
            val maskKey = if (masked) ByteArray(4).also { input.readFully(it) } else null
            val payload = ByteArray(len)
            input.readFully(payload)
            if (maskKey != null) {
                for (i in payload.indices) {
                    payload[i] = (payload[i].toInt() xor maskKey[i % 4].toInt()).toByte()
                }
            }
            when (op) {
                OP_PING -> sendFrame(OP_PONG, payload)
                OP_PONG -> Unit // e'tiborsiz, davom etamiz
                OP_CLOSE -> throw ClosedException("server close yubordi")
                else -> {
                    if (opcode == -1) opcode = op
                    body.write(payload)
                    if (fin) return Frame(opcode, body.toByteArray())
                }
            }
        }
    }

    fun close() {
        runCatching { sendFrame(OP_CLOSE, ByteArray(0)) }
        runCatching { socket.close() }
    }

    companion object {
        const val OP_TEXT = 0x1
        const val OP_BINARY = 0x2
        private const val OP_CLOSE = 0x8
        private const val OP_PING = 0x9
        private const val OP_PONG = 0xA

        /**
         * [host]:443 ga TLS orqali ulanib, WebSocket upgrade qiladi.
         * [extraHeaders] - Microsoft talab qiladigan sarlavhalar (UA, Origin, Cookie).
         * @throws IOException upgrade 101 bo'lmasa yoki tarmoq xatosida.
         */
        fun connect(host: String, path: String, extraHeaders: Map<String, String>): MiniWebSocket {
            val trust = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm())
            trust.init(null as java.security.KeyStore?)
            val ctx = SSLContext.getInstance("TLS")
            ctx.init(null, trust.trustManagers, SecureRandom())
            val ssl: SSLSocket = ctx.socketFactory.createSocket(host, 443) as SSLSocket
            ssl.soTimeout = SOCKET_TIMEOUT_MS
            runCatching {
                ssl.sslParameters = ssl.sslParameters.apply {
                    serverNames = listOf(SNIHostName(host))
                }
            }

            val keyBytes = ByteArray(16).also { SecureRandom().nextBytes(it) }
            val wsKey = Base64.getEncoder().encodeToString(keyBytes)
            val request = buildString {
                append("GET ").append(path).append(" HTTP/1.1\r\n")
                append("Host: ").append(host).append("\r\n")
                append("Upgrade: websocket\r\n")
                append("Connection: Upgrade\r\n")
                append("Sec-WebSocket-Key: ").append(wsKey).append("\r\n")
                append("Sec-WebSocket-Version: 13\r\n")
                extraHeaders.forEach { (k, v) -> append(k).append(": ").append(v).append("\r\n") }
                append("\r\n")
            }
            ssl.outputStream.write(request.toByteArray(Charsets.US_ASCII))
            ssl.outputStream.flush()

            // Upgrade javobi: status line 101 bo'lishi shart, qolgan
            // sarlavhalar bo'sh qatorgacha o'qiladi (keyin frame'lar).
            val stream = ssl.getInputStream().buffered()
            val statusLine = readLine(stream)
            if (!statusLine.startsWith("HTTP/1.1 101") && !statusLine.contains(" 101")) {
                runCatching { ssl.close() }
                throw IOException("WebSocket upgrade rad etildi: $statusLine")
            }
            while (readLine(stream).isNotEmpty()) { /* header'larni utamiz */ }
            return MiniWebSocket(ssl, stream)
        }

        private const val SOCKET_TIMEOUT_MS = 20_000

        private fun readLine(stream: InputStream): String {
            val bytes = ByteArrayOutputStream(160)
            while (true) {
                val b = stream.read()
                if (b == '\n'.code || b < 0) break
                if (b != '\r'.code) bytes.write(b)
            }
            return String(bytes.toByteArray(), Charsets.US_ASCII)
        }
    }
}
