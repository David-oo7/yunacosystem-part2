package com.yuna.launcher

import com.yuna.launcher.assistant.AssistantRouter
import com.yuna.launcher.assistant.CommandRouter
import com.yuna.launcher.assistant.DefaultAssistantEngine
import com.yuna.launcher.assistant.YunaMemory
import com.yuna.launcher.assistant.YunaEffect
import com.yuna.launcher.assistant.offline.OfflineAssistant
import com.yuna.launcher.assistant.online.AiResult
import com.yuna.launcher.assistant.online.OnlineAI
import com.yuna.launcher.assistant.online.ProviderConfig
import com.yuna.launcher.domain.model.MessageRole
import com.yuna.launcher.domain.model.ReplySource
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Word eksport va kamera (vision) imkoniyatlarining JVM testlari:
 *  1) CommandRouter gaplarni CreateWord/DescribePhoto'ga to'g'ri aylantiradi;
 *  2) DefaultAssistantEngine ularni AppGateway + OnlineAI orqali bajaradi.
 * Android kerak emas - FakeGateway/FakeTransport ishlatiladi.
 */
class WordCameraCommandTest {

    private val router = CommandRouter()
    private val apps = listOf(
        app("com.google.android.chrome", "Chrome"),
        app("org.mozilla.firefox", "Kamera"),
    )

    // ---- 1) Routing ----

    @Test
    fun `word qilib ber routes to CreateWord`() {
        assertEquals(CommandRouter.Command.CreateWord(""), router.route("shuni word qilib ber", apps))
    }

    @Test
    fun `word fayl korinishida tayyorlab ber routes to CreateWord`() {
        val cmd = router.route("reja word fayl korinishida tayyorlab ber", apps)
        assertTrue("CreateWord kutilgandi: $cmd", cmd is CommandRouter.Command.CreateWord)
    }

    @Test
    fun `open word files stays OpenDocument not CreateWord`() {
        // "och" fe'li bor -> eksport EMAS, ochish.
        assertEquals(
            CommandRouter.Command.OpenDocument(com.yuna.launcher.domain.model.DocKind.WORD, null),
            router.route("word fayllarni och", apps),
        )
    }

    @Test
    fun `rasmga olib tushuntir routes to DescribePhoto`() {
        val cmd = router.route("rasmga olib tushuntir", apps)
        assertTrue("DescribePhoto kutilgandi: $cmd", cmd is CommandRouter.Command.DescribePhoto)
    }

    @Test
    fun `kamera bu nima routes to DescribePhoto`() {
        val cmd = router.route("kamera bilan bu nima", apps)
        assertTrue("DescribePhoto kutilgandi: $cmd", cmd is CommandRouter.Command.DescribePhoto)
    }

    @Test
    fun `pure open camera is not DescribePhoto`() {
        // "kamerani och" - ilova ochish, vision emas.
        val cmd = router.route("kamerani och", apps)
        assertTrue("DescribePhoto bo'lmasligi kerak: $cmd", cmd !is CommandRouter.Command.DescribePhoto)
    }

    // ---- 2) Engine bajarishi ----

    private fun engine(
        gateway: FakeGateway,
        chat: FakeChatRepository,
    ): DefaultAssistantEngine {
        val settingsRepo = FakeSettingsRepository()
        val offline = OfflineAssistant(clock = { 1_700_000_000_000L })
        val memory = YunaMemory(chat, settingsRepo, FakeAppRepository(apps))
        val onlineAI = OnlineAI(transport = FakeTransport(), ioDispatcher = Dispatchers.Unconfined)
        return DefaultAssistantEngine(
            memory = memory,
            router = AssistantRouter(CommandRouter(), offline, memory),
            onlineAI = onlineAI,
            offline = offline,
            settingsRepo = settingsRepo,
            gateway = gateway,
            speech = FakeSpeech(),
            scope = CoroutineScope(Dispatchers.Unconfined),
            isOnlineProvider = { false },
            idleAfterMs = 30L,
        )
    }

    @Test
    fun `createWord exports last assistant answer via gateway`() = runTest {
        val gateway = FakeGateway()
        val chat = FakeChatRepository()
        chat.append(1L, MessageRole.ASSISTANT, "Bugungi reja: 1) suv ichish 2) yugurish", ReplySource.ONLINE)
        val reply = engine(gateway, chat).runCommand(CommandRouter.Command.CreateWord("reja"))
        assertEquals(ReplySource.COMMAND, reply.source)
        assertEquals("reja", gateway.lastWordTitle)
        assertTrue(gateway.lastWordText.orEmpty().contains("yugurish"))
        assertTrue(reply.text.contains("reja.docx"))
    }

    @Test
    fun `createWord without prior answer honestly asks for content`() = runTest {
        val gateway = FakeGateway()
        val reply = engine(gateway, FakeChatRepository()).runCommand(CommandRouter.Command.CreateWord(""))
        assertEquals(ReplySource.ERROR, reply.source)
        assertTrue(reply.text.contains("Avval"))
        assertNull(gateway.lastWordText)
    }

    @Test
    fun `describePhoto requests camera permission when not granted`() = runTest {
        val gateway = FakeGateway() // cameraGranted default false
        val reply = engine(gateway, FakeChatRepository()).runCommand(CommandRouter.Command.DescribePhoto("Bu nima?"))
        assertEquals(ReplySource.ERROR, reply.source)
        assertTrue(reply.effects.contains(YunaEffect.RequestCameraPermission))
    }

    // ---- 3) OnlineAI vision so'rov tanasi ----

    @Test
    fun `completeWithImage builds image_url content body`() = runTest {
        val transport = FakeTransport()
        val ai = OnlineAI(transport, ioDispatcher = Dispatchers.Unconfined)
        val config = ProviderConfig("https://api.groq.com/openai/v1", "llama-vision", "k", 5_000)
        val result = ai.completeWithImage(config, "sys prompt", "Bu nima?", "QUJDRA==")
        assertTrue(result is AiResult.Ok)
        assertTrue(transport.lastBody.contains("\"type\":\"image_url\""))
        assertTrue(transport.lastBody.contains("data:image/jpeg;base64,QUJDRA=="))
        assertTrue(transport.lastBody.contains("Bu nima?"))
    }
}
