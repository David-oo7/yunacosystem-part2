package com.yuna.launcher

import com.yuna.launcher.assistant.AssistantState
import com.yuna.launcher.assistant.AssistantRouter
import com.yuna.launcher.assistant.CommandRouter
import com.yuna.launcher.assistant.DefaultAssistantEngine
import com.yuna.launcher.assistant.RequestMode
import com.yuna.launcher.assistant.YunaEffect
import com.yuna.launcher.assistant.offline.OfflineAssistant
import com.yuna.launcher.assistant.online.OnlineAI
import com.yuna.launcher.assistant.online.ProviderConfig
import com.yuna.launcher.assistant.YunaMemory
import com.yuna.launcher.domain.model.AssistantSettings
import com.yuna.launcher.domain.model.MessageRole
import com.yuna.launcher.domain.model.ReplySource
import com.yuna.launcher.domain.model.YunaState
import java.io.IOException
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Yuna Launcher JVM testlari - prompt 13-bo'limdagi 12 ssenariyni qamrab oladi.
 * Qurilmaga muhtoj bo'lgan qismlar (1, 2, 3, 4, 10, 11, 12) androidTest'da.
 */
class AssistantFlowTest {

    private val configured = AssistantSettings(
        // "maxsus": test sun'iy manzilga (api.example.com) urilishi kerak -
        // tayyor provayder zanjiri emas.
        aiProvider = "maxsus",
        aiBaseUrl = "https://api.example.com/v1",
        aiModel = "test-model",
        userName = "David",
    )

    private fun engine(
        transport: FakeTransport,
        settings: AssistantSettings = configured,
        online: Boolean = true,
        scope: kotlinx.coroutines.CoroutineScope =
            kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.Dispatchers.Unconfined),
        apps: List<com.yuna.launcher.domain.model.AppInfo> = listOf(
            app("com.google.android.youtube", "YouTube"),
            app("com.android.settings", "Sozlamalar"),
        ),
    ): Triple<DefaultAssistantEngine, FakeChatRepository, FakeSettingsRepository> {
        val chat = FakeChatRepository()
        val settingsRepo = FakeSettingsRepository(settings)
        settingsRepo.apiKey = "sk-test-123"
        val gateway = FakeGateway(apps = apps)
        val speech = FakeSpeech()
        val offline = OfflineAssistant(clock = { 1_700_000_000_000L })
        val memory = YunaMemory(chat, settingsRepo, FakeAppRepository(apps))
        val router = AssistantRouter(CommandRouter(), offline, memory)
        val onlineAI = OnlineAI(transport = transport, ioDispatcher = kotlinx.coroutines.Dispatchers.Unconfined)
        val engine = DefaultAssistantEngine(
            memory = memory,
            router = router,
            onlineAI = onlineAI,
            offline = offline,
            settingsRepo = settingsRepo,
            gateway = gateway,
            speech = speech,
            scope = scope,
            isOnlineProvider = { online },
            idleAfterMs = 30L,
        )
        return Triple(engine, chat, settingsRepo)
    }

    // ---- 5. Onlayn AI muvaffaqiyatli javobi ----
    @Test
    fun `scenario 5 online ai answer is returned and stored`() = runTest {
        val transport = FakeTransport()
        val (engine, chat, _) = engine(transport)

        val reply = engine.respond("Kecha qanday o'tdi?", RequestMode.AUTO)

        assertEquals(ReplySource.ONLINE, reply.source)
        assertEquals("Salom! Men Yuna.", reply.text)
        assertEquals(1, transport.calls)
        assertTrue(transport.lastUrl.endsWith("/chat/completions"))
        assertEquals("sk-test-123", transport.lastApiKey)
        // So'rov tanasida model va kontekst xabarlari bo'lishi shart.
        assertTrue(transport.lastBody.contains("test-model"))
        assertTrue(transport.lastBody.contains("Kecha qanday o'tdi?"))
        // Javob tarixga yozildi (foydalanuvchi + assistant).
        assertEquals(listOf(MessageRole.USER, MessageRole.ASSISTANT), chat.stored.map { it.role })
        assertEquals(ReplySource.ONLINE, chat.stored.last().source)
    }

    // ---- 6. API xatosini boshqarish ----
    @Test
    fun `scenario 6 api errors are mapped to readable messages`() = runTest {
        val unauthorized = engine(FakeTransport(status = 401, body = """{"error":{"message":"bad key"}}"""))
        val reply401 = unauthorized.first.respond("Bir gap ayt", RequestMode.FORCE_ONLINE)
        assertTrue(reply401.text.contains("401") || reply401.text.contains("kalit", ignoreCase = true))
        assertEquals(ReplySource.ERROR, reply401.source)
        assertTrue(unauthorized.first.state.value is AssistantState.Error)

        val rateLimited = engine(FakeTransport(status = 429, body = "{}"))
        val reply429 = rateLimited.first.respond("Bir gap ayt", RequestMode.FORCE_ONLINE)
        assertTrue(reply429.text.isNotBlank())

        val broken = engine(FakeTransport(failure = IOException("timeout")))
        val replyIo = broken.first.respond("Bir gap ayt", RequestMode.FORCE_ONLINE)
        assertEquals(ReplySource.ERROR, replyIo.source)
        // Kalit hech qachon javob matniga chiqmasligi kerak.
        assertFalse(replyIo.text.contains("sk-test-123"))
    }

    // ---- 7. Internet yo'qligida oflayn rejim ----
    @Test
    fun `scenario 7 offline falls back to local rules without inventing answers`() = runTest {
        val transport = FakeTransport()
        val (engine, _, _) = engine(transport, online = false)

        // Mahalliy qoida javob beradi.
        val greeting = engine.respond("salom", RequestMode.AUTO)
        assertEquals(ReplySource.OFFLINE, greeting.source)
        assertTrue(greeting.text.contains("David") || greeting.text.contains("salom", ignoreCase = true))

        // Qoida javob bera olmasa - halol "bilmayman", AI'ga so'rov ketmaydi.
        val unknown = engine.respond("Kriptobirja narxi qancha bo'ldi?", RequestMode.AUTO)
        assertEquals(0, transport.calls)
        assertTrue(unknown.text.contains("Internet", ignoreCase = true))
        assertFalse(unknown.text.contains("narxi qancha bo'ldi"))
    }

    // ---- 8. Mahalliy suhbat tarixi (JVM qismi) ----
    @Test
    fun `scenario 8 conversation history accumulates and can be cleared`() = runTest {
        val (engine, chat, _) = engine(FakeTransport(), online = false)
        engine.respond("salom", RequestMode.AUTO)
        engine.respond("yordam ber", RequestMode.AUTO)
        assertEquals(4, chat.stored.size)

        val context = chat.recentContext(1L, 2)
        assertEquals(2, context.size)
        assertEquals(MessageRole.ASSISTANT, context.first().role)

        chat.clearAllMessages()
        assertTrue(chat.stored.isEmpty())
    }

    // ---- 9. Sozlamalarni tiklash/saqlash (JVM qismi) ----
    @Test
    fun `scenario 9 settings round trip keeps values and api key separate`() = runTest {
        val repo = FakeSettingsRepository()
        repo.update { it.copy(userName = "Sardor", characterScale = 1.2f, background = "color:#FF112233") }
        repo.saveApiKey("sk-abc")

        assertEquals("Sardor", repo.settings.value.userName)
        assertEquals(1.2f, repo.settings.value.characterScale, 0.001f)
        assertTrue(repo.isApiKeySet())
        // Kalit sozlamalar obyekti ichida yurmaydi (prompt 5-bo'lim).
        assertFalse(repo.settings.value.toString().contains("sk-abc"))
        assertNull(repo.settings.value.let { it.aiBaseUrl.ifBlank { null } })
    }

    // ---- 3/4. Buyruq routing (drawer, ochish, sozlamalar) ----
    @Test
    fun `command router recognises drawer launch settings and time`() {
        val router = CommandRouter()
        val apps = listOf(app("com.google.android.youtube", "YouTube"), app("com.android.settings", "Sozlamalar"))

        assertEquals(CommandRouter.Command.ShowAppDrawer, router.route("ilovalar ro'yxatini ko'rsat", apps))
        assertTrue(router.route("YouTube'ni och", apps) is CommandRouter.Command.LaunchApp)
        assertEquals(CommandRouter.Command.OpenYunaSettings, router.route("Yuna sozlamalarini och", apps))
        assertEquals(CommandRouter.Command.TellTime, router.route("hozir soat nechchi?", apps))
        assertNull(router.route("bugun ob-havo qanday", apps))
        // Qidiruv: nom bo'yicha eng aniq moslik topiladi.
        val found = router.findApp("musiqa ilovasini och", apps + app("spotify", "Spotify Music"))
        assertNotNull(found)
    }

    @Test
    fun `engine executes launch command through gateway and emits effects`() = runTest {
        val (engine, chat, _) = engine(FakeTransport(), online = false)
        val reply = engine.respond("YouTube'ni och", RequestMode.AUTO)

        assertEquals(ReplySource.COMMAND, reply.source)
        assertTrue(reply.text.contains("YouTube"))
        assertEquals(ReplySource.COMMAND, chat.stored.last().source)

        val drawer = engine.respond("ilovalar ro'yxatini ko'rsat", RequestMode.AUTO)
        assertTrue(drawer.effects.contains(YunaEffect.ShowAppDrawer))

        val yunaSettings = engine.respond("Yuna sozlamalarini och", RequestMode.AUTO)
        assertTrue(yunaSettings.effects.contains(YunaEffect.OpenYunaSettings))
    }

    // ---- 12. Holat tiklanadi (JVM qismi: IDLE taymer + qayta so'rov) ----
    @Test
    fun `engine returns to idle after answering and character state matches`() = runTest {
        val (engine, _, _) = engine(FakeTransport(), online = false, scope = backgroundScope)
        engine.respond("salom", RequestMode.AUTO)
        // Javob berilgandan so'ng Speaking holati, keyin IDLE'ga qaytadi.
        assertTrue(engine.state.value is AssistantState.Speaking)
        advanceTimeBy(200)
        assertEquals(YunaState.IDLE, engine.state.value.characterState)

        engine.onListeningChanged(true)
        assertEquals(YunaState.LISTENING, engine.state.value.characterState)
        engine.onListeningChanged(false)
        assertEquals(YunaState.IDLE, engine.state.value.characterState)
    }

    // ---- Provayder konfiguratsiyasi xavfsizligi ----
    @Test
    fun `provider config rejects http except local network`() {
        // To'g'ri HTTPS konfiguratsiya - xato yo'q.
        assertNull(ProviderConfig("https://api.openai.com/v1", "m", "k").validate())
        assertNotNull(ProviderConfig("", "", "").validate())
        assertNotNull(ProviderConfig("https://api.openai.com/v1", "", "k").validate())
        assertNotNull(ProviderConfig("http://example.com/v1", "m", "k").validate())
        assertNotNull(ProviderConfig("ftp://host/v1", "m", "k").validate())
        assertNotNull(ProviderConfig("https://api.openai.com/v1", "m", "k", timeoutMs = 100).validate())
        // Mahalliy tarmoqda http ruxsat etilgan (o'z backend/proxy uchun).
        assertNull(ProviderConfig("http://192.168.1.20:8000/v1", "m", "k").validate())
        assertNull(ProviderConfig("http://localhost:1234/v1", "m", "k").validate())
        assertEquals(
            "http://localhost:1234/v1/chat/completions",
            ProviderConfig("http://localhost:1234/v1", "m", "k").completionsUrl(),
        )
        // Allaqachon /chat/completions bilan tugasa ikki marta qo'shilmaydi.
        assertEquals(
            "https://a.test/v1/chat/completions",
            ProviderConfig("https://a.test/v1/chat/completions", "m", "k").completionsUrl(),
        )
    }
}
