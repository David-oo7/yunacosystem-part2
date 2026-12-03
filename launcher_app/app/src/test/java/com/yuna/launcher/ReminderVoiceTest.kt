package com.yuna.launcher

import com.yuna.launcher.assistant.CommandRouter
import com.yuna.launcher.assistant.ReminderParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Calendar

/**
 * O'zbekcha ovozli eslatma gaplarining JVM testlari (ReminderParser +
 * CommandRouter integratsiyasi). [now] qattiq sanalangan - natijalar barqaror.
 */
class ReminderVoiceTest {

    /** 26-oktabr 2026, dushanba, soat 14:00 (lokal). */
    private fun now(): Long = Calendar.getInstance().apply {
        set(2026, Calendar.OCTOBER, 26, 14, 0, 0)
        set(Calendar.MILLISECOND, 0)
    }.timeInMillis

    private fun at(daysFromNow: Int, hour: Int, minute: Int = 0): Long =
        Calendar.getInstance().apply {
            timeInMillis = now()
            add(Calendar.DAY_OF_YEAR, daysFromNow)
            set(Calendar.HOUR_OF_DAY, hour)
            set(Calendar.MINUTE, minute)
            set(Calendar.SECOND, 0)
            set(Calendar.MILLISECOND, 0)
        }.timeInMillis

    private val parser = ReminderParser()

    @Test
    fun `relative minutes parsed`() {
        val p = parser.parse("20 daqiqadan keyin menga xabar ber", now())
        assertNotNull(p)
        assertEquals(now() + 20 * 60_000L, p!!.timeAt)
        // "xabar ber" trigger hisoblanadi - qolgan bo'sh matn umumiy nom oladi.
        assertEquals("Eslatma", p.text)
    }

    @Test
    fun `word numbers understood`() {
        val p = parser.parse("o'n besh daqiqadan keyin suv ichishni eslat", now())
        assertNotNull(p)
        assertEquals(now() + 15 * 60_000L, p!!.timeAt)
        assertTrue(p.text.contains("suv"))
    }

    @Test
    fun `tomorrow clock time parsed`() {
        val p = parser.parse("ertaga soat 7 da dori ichishni eslat", now())
        assertNotNull(p)
        assertEquals(at(1, 7, 0), p!!.timeAt)
        assertEquals("dori ichishni", p.text)
        assertTrue(!p.repeatDaily)
    }

    @Test
    fun `today clock time in the future`() {
        val p = parser.parse("soat 18:30 da uchrashuvni eslatib qo'y", now())
        assertNotNull(p)
        assertEquals(at(0, 18, 30), p!!.timeAt)
        assertTrue(p.text.contains("uchrashuvni"))
    }

    @Test
    fun `past clock time rolls to tomorrow`() {
        val p = parser.parse("soat 7 da uyga qaytishni eslat", now())
        assertNotNull(p)
        assertEquals(at(1, 7, 0), p!!.timeAt)
    }

    @Test
    fun `pm qualifier shifts hours`() {
        val p = parser.parse("bugun kechqurun soat 6 da sport qilishni eslat", now())
        assertNotNull(p)
        assertEquals(at(0, 18, 0), p!!.timeAt)
    }

    @Test
    fun `weekday name resolved`() {
        // 26-oktabr 2026 = dushanba; payshanba = +3 kun.
        val p = parser.parse("payshanba kuni soat 10 da yig'ilishni eslat", now())
        assertNotNull(p)
        assertEquals(at(3, 10, 0), p!!.timeAt)
    }

    @Test
    fun `daily repeat flagged and future`() {
        val p = parser.parse("har kuni soat 6 da suv ichishni eslat", now())
        assertNotNull(p)
        assertTrue(p!!.repeatDaily)
        assertTrue("kelajakka surilishi kerak", p.timeAt > now())
        assertEquals(at(1, 6, 0), p.timeAt)
    }

    @Test
    fun `soat prefix before relative minutes keeps clean text`() {
        // Jonli testda topilgan xatolik: "soat 20 daqiqadan keyin"da
        // "soat" so'zi matnda qolib ketgandi.
        val p = parser.parse("soat 20 daqiqadan keyin suv ichishni eslat", now())
        assertNotNull(p)
        assertEquals(now() + 20 * 60_000L, p!!.timeAt)
        assertEquals("suv ichishni", p.text)
    }

    @Test
    fun `four digit clock without separator parsed`() {
        // Foydalanuvchi yozish uslubi: "soat 1847" -> 18:47.
        val p = parser.parse("bugun soat 1847 da uchrashuvni eslatma qo'y", now())
        assertNotNull(p)
        assertEquals(at(0, 18, 47), p!!.timeAt)
        assertTrue(p.text.contains("uchrashuvni"))
        assertTrue(!p.text.contains("soat"))
    }

    @Test
    fun `non reminder phrases ignored`() {
        assertNull(parser.parse("YouTube'ni och", now()))
        assertNull(parser.parse("hozir soat nechchi?", now()))
        assertNull(parser.parse("yordam", now()))
        // Trigger bor, lekin vaqt yo'q - eslatma yaratilmaydi (soxta vaqt qo'ymaymiz).
        assertNull(parser.parse("dori ichishni eslat", now()))
    }

    @Test
    fun `router returns SetReminder before other commands`() {
        val router = CommandRouter()
        val apps = listOf(
            app("com.google.android.youtube", "YouTube"),
            app("com.android.settings", "Sozlamalar"),
        )
        val cmd = router.route("ertaga soat 9 da yig'ilishni eslat", apps, now = now())
        assertTrue(cmd is CommandRouter.Command.SetReminder)
        cmd as CommandRouter.Command.SetReminder
        assertEquals(at(1, 9, 0), cmd.timeAt)
        assertTrue(cmd.text.contains("yig'ilishni"))

        // Oddiy so'rovlar eslatma yo'liga tushmaydi.
        assertEquals(
            CommandRouter.Command.TellTime,
            router.route("hozir soat nechchi?", apps, now = now()),
        )
        assertTrue(router.route("YouTube'ni och", apps, now = now()) is CommandRouter.Command.LaunchApp)
    }
}
