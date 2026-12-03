package com.yuna.launcher

import com.yuna.launcher.assistant.AssistantRouter
import com.yuna.launcher.assistant.CommandRouter
import com.yuna.launcher.assistant.YunaMemory
import com.yuna.launcher.assistant.RouteRequest
import com.yuna.launcher.assistant.RequestMode
import com.yuna.launcher.assistant.offline.OfflineAssistant
import com.yuna.launcher.assistant.online.JsonNode
import com.yuna.launcher.domain.model.AssistantSettings
import com.yuna.launcher.hub.HubClient
import com.yuna.launcher.hub.HubProtocol
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.ServerSocket
import kotlin.concurrent.thread
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Tailscale laptop-hub funksiyasining JVM testlari (endi FAQAT ma'lumot uzatish):
 *  1) freym kodek (length-prefixed JSON) - net/protocol.py bilan mos;
 *  2) nested `memories` ro'yxati valid JSON massiviga aylanadi;
 *  3) AssistantRouter umumiy chatni ENDI laptopga yubormaydi (AskHub o'chirildi);
 *  4) HubClient haqiqiy ServerSocket "fake hub" bilan HELLO=>MEM_PUSH=>SYNC_ACK.
 */
class HubFeatureTest {

    // ---------------- 1. Freym kodek ----------------

    @Test
    fun `frame round trips utf8 json`() {
        val out = ByteArrayOutputStream()
        val payload = """{"kind":"CHAT_REQ","text":"Salom, Yuna! ①"}"""
        HubProtocol.writeFrame(out, payload)

        val bytes = out.toByteArray()
        val body = payload.toByteArray(Charsets.UTF_8)
        assertEquals(body.size, bytes.size - 4)
        val len = ((bytes[0].toInt() and 0xFF) shl 24) or
            ((bytes[1].toInt() and 0xFF) shl 16) or
            ((bytes[2].toInt() and 0xFF) shl 8) or
            (bytes[3].toInt() and 0xFF)
        assertEquals(body.size, len)

        val back = HubProtocol.readFrame(ByteArrayInputStream(bytes))
        assertEquals(payload, back)
    }

    @Test
    fun `readFrame returns null on clean eof`() {
        assertNull(HubProtocol.readFrame(ByteArrayInputStream(ByteArray(0))))
    }

    @Test
    fun `send prefixes kind and encodes numbers booleans`() {
        val out = ByteArrayOutputStream()
        HubProtocol.send(
            out,
            HubProtocol.HELLO,
            mapOf("token" to "t", "port" to 8790, "ok" to true, "skip" to null),
        )
        val node = HubProtocol.recv(ByteArrayInputStream(out.toByteArray()))
        assertNotNull(node)
        assertEquals("HELLO", node?.get("kind")?.asText())
        assertEquals("t", node?.get("token")?.asText())
        assertEquals(
            8790.0,
            node?.get("port")?.let { (it as JsonNode.Num).value } ?: 0.0,
            0.001,
        )
        assertTrue(HubProtocol.truthy(node?.get("ok")))
        assertNull(node?.get("skip"))
    }

    // ---------------- 2. Nested memories array ----------------

    @Test
    fun `memories list is encoded as json array and parsed back`() {
        val memories = listOf(
            mapOf("content" to "suv ichish", "category" to "mobile", "importance" to 3),
            mapOf("content" to "dori: 2 dona", "category" to "mobile", "importance" to 5),
        )
        val out = ByteArrayOutputStream()
        HubProtocol.send(
            out,
            HubProtocol.MEM_PUSH,
            mapOf("req_id" to "r1", "user_id" to "42", "memories" to memories),
        )
        val node = HubProtocol.recv(ByteArrayInputStream(out.toByteArray()))
        val arr = node?.get("memories") as? JsonNode.Arr
        assertNotNull("memories massivga aylani sharti edi", arr)
        assertEquals(2, arr?.items?.size)
        assertEquals("suv ichish", arr?.at(0)?.get("content")?.asText())
        assertEquals(3.0, (arr?.at(0)?.get("importance") as? JsonNode.Num)?.value ?: 0.0, 0.001)
        assertEquals("dori: 2 dona", arr?.at(1)?.get("content")?.asText())
    }

    // ---------------- 3. Chat endi laptopga bormaydi ----------------

    private fun router(offline: OfflineAssistant): AssistantRouter {
        val chat = FakeChatRepository()
        val settingsRepo = FakeSettingsRepository()
        val memory = YunaMemory(chat, settingsRepo, FakeAppRepository(emptyList()))
        return AssistantRouter(CommandRouter(), offline, memory)
    }

    private val hubSettings = AssistantSettings(
        aiProvider = "groq",
        aiFailoverEnabled = true,
        hubEnabled = true,
        hubHost = "100.101.102.103",
        hubPort = 8790,
        hubUserId = "42",
    )

    private fun request(settings: AssistantSettings, online: Boolean) = RouteRequest(
        text = "Kriptobirja narxi qancha bo'ldi?",
        apps = emptyList(),
        settings = settings,
        history = emptyList(),
        isOnline = online,
        apiKey = "sk-x",
    )

    @Test
    fun `general chat goes to online ai even when hub configured`() = runTest {
        val offline = OfflineAssistant(clock = { 1_700_000_000_000L })
        // Hub sozlangan + tarmoq bor - baribir AskHub YO'Q, AskOnline keladi.
        val decision = router(offline).decide(request(hubSettings, online = true), RequestMode.AUTO)
        assertTrue("AskHub o'chirilgan, onlayn AI kutilgandi: $decision",
            decision is AssistantRouter.Decision.AskOnline)
    }

    @Test
    fun `no network still honest no-answer regardless of hub`() = runTest {
        val offline = OfflineAssistant(clock = { 1_700_000_000_000L })
        val decision = router(offline).decide(request(hubSettings, online = false), RequestMode.AUTO)
        assertTrue(decision is AssistantRouter.Decision.NoAnswer)
    }

    // ---------------- 4. HubClient <-> fake hub (ServerSocket) ----------------

    @Test
    fun `hub client hello then mem push over socket`() {
        ServerSocket(0).use { server ->
            val port = server.localPort
            val srv = thread(isDaemon = true) {
                while (!server.isClosed) {
                    val sock = try {
                        server.accept()
                    } catch (_: IOException) {
                        break
                    }
                    sock.use {
                        try {
                            val input = it.getInputStream()
                            val output = it.getOutputStream()
                            val hello = HubProtocol.recv(input)
                            val ok = hello?.get("token")?.asText() == "good" &&
                                hello?.get("role")?.asText() == "mobile"
                            HubProtocol.send(
                                output, HubProtocol.HELLO_ACK,
                                mapOf("ok" to ok, "reason" to if (ok) "" else "token xato"),
                            )
                            if (!ok) return@use
                            val req = HubProtocol.recv(input)
                            val arr = req?.get("memories") as? JsonNode.Arr
                            val count = arr?.items?.size ?: 0
                            HubProtocol.send(
                                output, HubProtocol.SYNC_ACK,
                                mapOf(
                                    "req_id" to req?.get("req_id")?.asText(),
                                    "op" to "MEM_PUSH",
                                    "ok" to true,
                                    "saved" to count,
                                ),
                            )
                        } catch (_: IOException) {
                            // mijoz yopdi
                        }
                    }
                }
            }

            val client = HubClient(deviceId = "dev-1", deviceName = "Test phone")
            // Noto'g'ri token rad etiladi.
            val bad = client.open("127.0.0.1", port, "bad")
            assertTrue(bad.isFailure)

            val memories = listOf(mapOf("content" to "test note", "category" to "mobile", "importance" to 3))
            val result = client.pushMemoriesCached("127.0.0.1", port, "good", "42", memories, timeoutMs = 5_000)
            assertTrue("pushMemoriesCached failed: ${result.exceptionOrNull()}", result.isSuccess)
            assertEquals(1, result.getOrNull())
            client.closeCachedSession()
            srv.join(2_000)
        }
    }
}
