package com.yuna.launcher

import com.yuna.launcher.assistant.online.OnlineAI
import com.yuna.launcher.assistant.online.ProviderConfig
import com.yuna.launcher.assistant.online.ProviderKind
import com.yuna.launcher.assistant.online.ProviderPresets
import com.yuna.launcher.assistant.AssistantRouter
import com.yuna.launcher.assistant.CommandRouter
import com.yuna.launcher.assistant.DefaultAssistantEngine
import com.yuna.launcher.assistant.RequestMode
import com.yuna.launcher.assistant.YunaMemory
import com.yuna.launcher.assistant.offline.OfflineAssistant
import com.yuna.launcher.domain.model.AssistantSettings
import com.yuna.launcher.domain.model.ReplySource
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Har bir qo'ng'iroqqa turlicha javob beradigan test transporti. */
class ScriptedTransport(private val responses: List<Pair<Int, String>>) :
    com.yuna.launcher.assistant.online.HttpTransport {

    val urls = ArrayList<String>()
    val keys = ArrayList<String>()
    var calls = 0

    override fun postJson(
        url: String,
        jsonBody: String,
        apiKey: String,
        timeoutMs: Int,
    ): com.yuna.launcher.assistant.online.HttpResp {
        urls += url
        keys += apiKey
        val (status, body) = responses[calls.coerceAtMost(responses.size - 1)]
        calls++
        return com.yuna.launcher.assistant.online.HttpResp(status, body)
    }
}

/**
 * Provayder tanlash + limiti tugaganda avto-almashish (failover) testi.
 * Foydalanuvchi talabi: "4 ta kalit bo'lsin, limiti tugaganda og'ish".
 */
class ProviderFailoverTest {

    private fun engine(
        transport: com.yuna.launcher.assistant.online.HttpTransport,
        settings: AssistantSettings,
    ): DefaultAssistantEngine {
        val chat = FakeChatRepository()
        val settingsRepo = FakeSettingsRepository(settings)
        settingsRepo.apiKey = "sk-user-custom"
        val apps = listOf(app("com.android.settings", "Sozlamalar"))
        val gateway = FakeGateway(apps = apps)
        val speech = FakeSpeech()
        val offline = OfflineAssistant(clock = { 1_700_000_000_000L })
        val memory = YunaMemory(chat, settingsRepo, FakeAppRepository(apps))
        val router = AssistantRouter(CommandRouter(), offline, memory)
        val onlineAI = OnlineAI(transport = transport, ioDispatcher = kotlinx.coroutines.Dispatchers.Unconfined)
        return DefaultAssistantEngine(
            memory = memory,
            router = router,
            onlineAI = onlineAI,
            offline = offline,
            settingsRepo = settingsRepo,
            gateway = gateway,
            speech = speech,
            scope = kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.Dispatchers.Unconfined),
            isOnlineProvider = { true },
            idleAfterMs = 30L,
        )
    }

    @Test
    fun `failover chain starts with the selected provider`() {
        // Tanlangan preset zanjirning BOSHIDA turadi, qolganlari zaxira.
        val chain = ProviderPresets.failoverChain(ProviderKind.ATRIA.id, null)
        assertEquals(ProviderPresets.ALL.size, chain.size)
        assertEquals(ProviderPresets.ALL.first().baseUrl, chain[0].baseUrl)
        // Tanlanmagan provayderlar zaxira sifatida qolgan ketma-ketlikda.
        assertTrue(chain.none { it.baseUrl == chain[0].baseUrl && it !== chain[0] })
        // Eski/o'chirilgan id (masalan "openrouter") mavjud presetlarga tushadi -
        // ilova kalitsiz qolmasligi kerak.
        assertEquals(
            ProviderPresets.ALL.map { it.toConfig() },
            ProviderPresets.failoverChain("openrouter", null),
        )
        // Maxsus rejimda faqat foydalanuvchi manzili qaytadi.
        val custom = ProviderConfig("https://my.local/v1", "m", "k")
        assertEquals(listOf(custom), ProviderPresets.failoverChain("maxsus", custom))
        assertEquals(emptyList<ProviderConfig>(), ProviderPresets.failoverChain("maxsus", null))
    }

    @Test
    fun `429 on the only provider yields honest limit error`() = kotlinx.coroutines.test.runTest {
        val transport = ScriptedTransport(
            listOf(429 to """{"error":{"message":"rate limit"}}"""),
        )
        // "groq" endi mavjud emas -> zanjir mavjud presetlarga tushadi.
        val settings = AssistantSettings(aiProvider = "groq", aiFailoverEnabled = true)
        val engine = engine(transport, settings)

        val reply = engine.respond("Kriptobirja narxi qancha?", RequestMode.FORCE_ONLINE)

        // Faqat bitta provayder bor - zaxira yo'q, shuning uchun bitta urinish.
        assertEquals(ProviderPresets.ALL.size, transport.calls)
        assertTrue(transport.urls[0].contains("api.atria-asi.ai"))
        // Kalit ko'milgan presetdan olinadi - foydalanuvchi maxsus kaliti emas.
        assertEquals(ProviderPresets.ALL.first().apiKey, transport.keys[0])
        // Muvaffaqiyatsizlik YASHIRILMAYDI: manba ERROR va sabab aytiladi.
        assertEquals(ReplySource.ERROR, reply.source)
        assertTrue("javob: ${reply.text}", reply.text.contains("limit", ignoreCase = true))
    }

    @Test
    fun `failover disabled tries only the selected provider`() = kotlinx.coroutines.test.runTest {
        val transport = ScriptedTransport(
            listOf(429 to """{"error":{"message":"quota exceeded"}}"""),
        )
        val settings = AssistantSettings(aiProvider = "groq", aiFailoverEnabled = false)
        val engine = engine(transport, settings)

        val reply = engine.respond("Kriptobirja narxi qancha?", RequestMode.FORCE_ONLINE)

        assertEquals(1, transport.calls)
        assertEquals(ReplySource.ERROR, reply.source)
        // Xabar kalitni ochiq ko'rsatmasligi kerak.
        assertTrue(!reply.text.contains("gsk_"))
    }

    @Test
    fun `custom provider never mixes with presets`() = kotlinx.coroutines.test.runTest {
        val transport = ScriptedTransport(
            listOf(401 to """{"error":{"message":"bad key"}}"""),
        )
        val settings = AssistantSettings(
            aiProvider = "maxsus",
            aiBaseUrl = "https://api.example.com/v1",
            aiModel = "test-model",
            aiFailoverEnabled = true,
        )
        val engine = engine(transport, settings)

        engine.respond("Bir gap ayt", RequestMode.FORCE_ONLINE)

        assertEquals(1, transport.calls)
        assertTrue(transport.urls[0].contains("api.example.com"))
        // Maxsus rejimda foydalanuvchi kiritgan kalit ishlatiladi.
        assertEquals("sk-user-custom", transport.keys[0])
    }

    @Test
    fun `all providers failing yields honest error without keys`() = kotlinx.coroutines.test.runTest {
        val transport = ScriptedTransport(
            listOf(503 to """{"error":{"message":"server overloaded"}}"""),
        )
        val settings = AssistantSettings(aiProvider = "groq", aiFailoverEnabled = true)
        val engine = engine(transport, settings)

        val reply = engine.respond("Kriptobirja narxi qancha?", RequestMode.FORCE_ONLINE)

        // Zanjirdagi har bir provayder roppa-rosa bir marta uriladi.
        assertEquals(ProviderPresets.ALL.size, transport.calls)
        assertEquals(ReplySource.ERROR, reply.source)
        // Javobda hech qanday API kalit oshkor bo'lmaydi.
        assertTrue(
            ProviderPresets.ALL.none { reply.text.contains(it.apiKey) },
        )
    }
}
