package com.yuna.launcher

import com.yuna.launcher.assistant.CommandRouter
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
