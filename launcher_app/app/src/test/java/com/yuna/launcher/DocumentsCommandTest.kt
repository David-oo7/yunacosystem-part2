package com.yuna.launcher

import com.yuna.launcher.assistant.AssistantRouter
import com.yuna.launcher.assistant.CommandRouter
import com.yuna.launcher.assistant.DefaultAssistantEngine
import com.yuna.launcher.assistant.YunaMemory
import com.yuna.launcher.assistant.offline.OfflineAssistant
import com.yuna.launcher.assistant.online.OnlineAI
import com.yuna.launcher.domain.model.DocFile
import com.yuna.launcher.domain.model.DocKind
import com.yuna.launcher.domain.model.ReplySource
import com.yuna.launcher.platform.LaunchResult
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Hujjat (Word/Excel/PDF/PowerPoint) buyruqlarining JVM testlari:
 *  1) CommandRouter matnni to'g'ri ListDocuments/OpenDocument'ga aylantiradi;
 *  2) DefaultAssistantEngine bu buyruqlarni AppGateway orqali bajaradi.
 * MediaStore/Intent almashtirilgan FakeGateway bilan - Android kerak emas.
 */
class DocumentsCommandTest {

    private val router = CommandRouter()
    private val apps = listOf(
        app("com.google.android.chrome", "Chrome"),
        app("com.android.settings", "Sozlamalar"),
    )

    private fun doc(name: String, mime: String) =
        DocFile(name = name, uri = "content://docs/$name", mime = mime, sizeBytes = 1_000L, lastModified = 0L)

    // ---- 1) Routing ----

    @Test
    fun `list pdf phrase routes to ListDocuments`() {
        val cmd = router.route("pdf fayllarimni top", apps)
        assertEquals(CommandRouter.Command.ListDocuments(DocKind.PDF), cmd)
    }

    @Test
    fun `open named pdf routes to OpenDocument with hint`() {
        val cmd = router.route("hisobot pdf ni och", apps)
        assertEquals(CommandRouter.Command.OpenDocument(DocKind.PDF, "hisobot"), cmd)
    }

    @Test
    fun `open word files routes to OpenDocument no hint`() {
        val cmd = router.route("word fayllarni och", apps)
        assertEquals(CommandRouter.Command.OpenDocument(DocKind.WORD, null), cmd)
    }

    @Test
    fun `excel jadval top routes to ListDocuments excel`() {
        val cmd = router.route("excel jadval top", apps)
        assertEquals(CommandRouter.Command.ListDocuments(DocKind.EXCEL), cmd)
    }

    @Test
    fun `generic hujjat so'roshi ALL turini beradi`() {
        val cmd = router.route("hujjatlarimni top", apps)
        assertEquals(CommandRouter.Command.ListDocuments(DocKind.ALL), cmd)
    }

    @Test
    fun `app open phrase is not treated as document`() {
        val cmd = router.route("chrome ni och", apps)
        assertTrue("ilaova ochish saqlanishi kerak", cmd is CommandRouter.Command.LaunchApp)
    }

    // ---- 2) Engine bajarishi ----

    private fun engine(gateway: FakeGateway): DefaultAssistantEngine {
        val chat = FakeChatRepository()
        val settingsRepo = FakeSettingsRepository()
        val speech = FakeSpeech()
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
            speech = speech,
            scope = CoroutineScope(Dispatchers.Unconfined),
            isOnlineProvider = { false },
            idleAfterMs = 30L,
        )
    }

    @Test
    fun `engine lists found documents`() = runTest {
        val gateway = FakeGateway(
            documents = listOf(doc("hisobot.pdf", "application/pdf"), doc("kvitansiya.pdf", "application/pdf")),
        )
        val reply = engine(gateway).runCommand(CommandRouter.Command.ListDocuments(DocKind.PDF))
        assertEquals(ReplySource.COMMAND, reply.source)
        assertTrue(reply.text.contains("PDF fayllari"))
        assertTrue(reply.text.contains("hisobot.pdf"))
        assertTrue(reply.text.contains("kvitansiya.pdf"))
    }

    @Test
    fun `engine reports honestly when nothing found`() = runTest {
        val gateway = FakeGateway(documents = emptyList())
        val reply = engine(gateway).runCommand(CommandRouter.Command.ListDocuments(DocKind.PDF))
        assertEquals(ReplySource.ERROR, reply.source)
        assertTrue(reply.text.contains("topilmadi"))
    }

    @Test
    fun `engine opens first matching document`() = runTest {
        val gateway = FakeGateway(
            documents = listOf(doc("hisobot.pdf", "application/pdf")),
            openDocResult = LaunchResult.OK,
        )
        val reply = engine(gateway).runCommand(CommandRouter.Command.OpenDocument(DocKind.PDF, "hisobot"))
        assertEquals(ReplySource.COMMAND, reply.source)
        assertTrue(reply.text.contains("hisobot.pdf"))
        assertEquals(listOf("hisobot.pdf"), gateway.openedDocs)
    }

    @Test
    fun `engine suggests installer when no viewer found`() = runTest {
        val gateway = FakeGateway(
            documents = listOf(doc("hisobot.pdf", "application/pdf")),
            openDocResult = LaunchResult.NOT_FOUND,
        )
        val reply = engine(gateway).runCommand(CommandRouter.Command.OpenDocument(DocKind.PDF, "hisobot"))
        assertEquals(ReplySource.ERROR, reply.source)
        assertTrue(reply.text.contains("WPS"))
    }
}
