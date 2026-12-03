package com.yuna.launcher

import com.yuna.launcher.assistant.CommandRouter
import com.yuna.launcher.assistant.HubResult
import com.yuna.launcher.domain.model.AssistantSettings
import com.yuna.launcher.hub.LaptopDataSync
import com.yuna.launcher.hub.SyncOutcome
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * "Eslab qol" buyrug'ining toza JVM testlari:
 *  1) CommandRouter gapdan [CommandRouter.Command.SaveNote] ni to'g'ri ajratadi;
 *  2) boshqa buyruqlar ("eslat...", ilova ochish) bilan chalkashmaydi.
 */
class SaveNoteRoutingTest {

    private val router = CommandRouter()
    private val apps = listOf(
        app("com.google.android.chrome", "Chrome"),
        app("org.mozilla.firefox", "Kamera"),
    )

    @Test
    fun `eslab qol with content routes to SaveNote`() {
        val cmd = router.route("eslab qol: sho'rliq suv ichish", apps)
        assertEquals(CommandRouter.Command.SaveNote("sho'rliq suv ichish"), cmd)
    }

    @Test
    fun `yodda saqla phrase routes to SaveNote`() {
        val cmd = router.route("yodda saqla dorilarni ichishni", apps)
        assertTrue("SaveNote kutilgandi: $cmd", cmd is CommandRouter.Command.SaveNote)
        assertEquals("dorilarni ichishni", (cmd as CommandRouter.Command.SaveNote).content)
    }

    @Test
    fun `remember english phrase routes to SaveNote`() {
        val cmd = router.route("remember buy sut", apps)
        assertTrue("SaveNote kutilgandi: $cmd", cmd is CommandRouter.Command.SaveNote)
    }

    @Test
    fun `bare trigger without content is not SaveNote`() {
        // Trigger bor, lekin qoldiq matn yo'q -> buyruq emas (suhbatga qaytadi).
        val cmd = router.route("eslab qol", apps)
        assertTrue("SaveNote bo'lmasligi kerak edi: $cmd", cmd !is CommandRouter.Command.SaveNote)
    }

    @Test
    fun `timed reminder eslat is not SaveNote`() {
        // "eslat" (vaqtli eslatma) "eslab qol"dan farq qiladi.
        val cmd = router.route("5 daqiqada meni eslat", apps)
        assertTrue("SaveNote bo'lmasligi kerak edi: $cmd", cmd !is CommandRouter.Command.SaveNote)
    }

    @Test
    fun `open app phrase is not SaveNote`() {
        val cmd = router.route("Chrome ni och", apps)
        assertTrue("SaveNote bo'lmasligi kerak edi: $cmd", cmd !is CommandRouter.Command.SaveNote)
    }
}

/**
 * [LaptopDataSync] orkestrining JVM testlari - qachon xotira laptopga uzatilishini
 * va qachon navbatda qolishini tekshiradi (FakeNoteRepository/FakeHubGateway).
 */
class LaptopDataSyncTest {

    private fun hubSettings() = AssistantSettings(
        hubEnabled = true,
        hubHost = "100.1.2.3",
        hubUserId = "42",
    )

    @Test
    fun `offline save stays queued`() = runTest {
        val notes = FakeNoteRepository()
        val settings = FakeSettingsRepository(hubSettings()).apply { hubToken = "t0ken" }
        val gateway = FakeHubGateway(HubResult.Synced(0))
        val sync = LaptopDataSync(notes, settings, gateway, isOnline = { false })

        val outcome = sync.saveAndAttempt("sho'rliq suv ichish")

        assertEquals(SyncOutcome.Queued, outcome)
        assertEquals(1, notes.countUnsynced())
        assertEquals(0, gateway.pushCalls) // ulanish yo'q - gateway chaqirilmaydi
    }

    @Test
    fun `online save pushes and marks synced`() = runTest {
        val notes = FakeNoteRepository()
        val settings = FakeSettingsRepository(hubSettings()).apply { hubToken = "t0ken" }
        val gateway = FakeHubGateway(HubResult.Synced(0))
        val sync = LaptopDataSync(notes, settings, gateway, isOnline = { true })

        val outcome = sync.saveAndAttempt("sut olish")

        assertTrue("Pushed kutilgandi: $outcome", outcome is SyncOutcome.Pushed)
        assertEquals(1, (outcome as SyncOutcome.Pushed).saved)
        assertEquals(0, notes.countUnsynced())
        assertEquals(1, gateway.pushCalls)
        assertEquals("100.1.2.3", gateway.lastHost)
        assertEquals("42", gateway.lastUserId)
        assertEquals("sut olish", gateway.lastMemories.single()["content"])
        assertEquals("mobile", gateway.lastMemories.single()["category"])
    }

    @Test
    fun `gateway failure keeps note queued for retry`() = runTest {
        val notes = FakeNoteRepository()
        val settings = FakeSettingsRepository(hubSettings()).apply { hubToken = "t0ken" }
        val gateway = FakeHubGateway(HubResult.Failed("ulana olmadi"))
        val sync = LaptopDataSync(notes, settings, gateway, isOnline = { true })

        val outcome = sync.saveAndAttempt("namuna xotira")

        assertEquals(SyncOutcome.Queued, outcome)
        assertEquals(1, notes.countUnsynced()) // navbat saqlanib qoladi
        assertEquals(1, gateway.pushCalls)
    }

    @Test
    fun `missing token never pushes`() = runTest {
        val notes = FakeNoteRepository()
        val settings = FakeSettingsRepository(hubSettings()).apply { hubToken = "" }
        val gateway = FakeHubGateway(HubResult.Synced(0))
        val sync = LaptopDataSync(notes, settings, gateway, isOnline = { true })

        val flushed = sync.flushPending()

        assertEquals(0, flushed)
        assertEquals(0, gateway.pushCalls)
    }

    @Test
    fun `flushPending sends backlog when connection restored`() = runTest {
        val notes = FakeNoteRepository()
        val settings = FakeSettingsRepository(hubSettings()).apply { hubToken = "t0ken" }
        val gateway = FakeHubGateway(HubResult.Synced(0))
        // Avval offline holbatta 2 ta xotira saqlanadi.
        val offline = LaptopDataSync(notes, settings, gateway, isOnline = { false })
        offline.saveAndAttempt("birinchi")
        offline.saveAndAttempt("ikkinchi")
        assertEquals(2, notes.countUnsynced())

        // Tarmoq tiklanganda barcha navbat yuboriladi.
        val online = LaptopDataSync(notes, settings, gateway, isOnline = { true })
        val flushed = online.flushPending()

        assertEquals(2, flushed)
        assertEquals(0, notes.countUnsynced())
        assertEquals(2, gateway.lastMemories.size)
    }
}
