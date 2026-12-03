package com.yuna.launcher

import com.yuna.launcher.domain.model.AssistantSettings
import com.yuna.launcher.domain.model.Reminder
import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * Eslatmalar/joylashuv mantig'ining toza JVM testlari (qurilma kerak emas).
 */
class ReminderLogicTest {

    @Test
    fun futureTimeIsKeptAsIs() {
        val now = 1_000_000L
        assertEquals(now + 5_000L, Reminder.nextRepeatAfter(now + 5_000L, now))
    }

    @Test
    fun pastDailyRepeatsAdvanceToNextDay() {
        val base = 10L * Reminder.DAY_MS + 8L * 3_600_000L // soat 08:00 kun 10
        val now = base + (Reminder.DAY_MS / 2)             // o'sha kun 20:00
        val next = Reminder.nextRepeatAfter(base, now)
        assertEquals(base + Reminder.DAY_MS, next)
    }

    @Test
    fun manyMissedDaysJumpStraightToFuture() {
        val base = 5L * Reminder.DAY_MS
        val now = base + 10L * Reminder.DAY_MS + 60_000L
        val next = Reminder.nextRepeatAfter(base, now)
        assertEquals(base + 11L * Reminder.DAY_MS, next)
        // Natija har doim now'dan keyin bo'lishi shart
        assertEquals(true, next > now)
    }

    @Test
    fun exactNowTakesFollowingDay() {
        val base = 7L * Reminder.DAY_MS
        val next = Reminder.nextRepeatAfter(base, base)
        assertEquals(base + Reminder.DAY_MS, next)
    }

    @Test
    fun positionDefaultsToCenterAndNormalizesUnknown() {
        assertEquals(AssistantSettings.POSITION_CENTER, AssistantSettings().characterPosition)
        assertEquals("top", AssistantSettings.normalizePosition("top"))
        assertEquals("bottom", AssistantSettings.normalizePosition("bottom"))
        assertEquals("center", AssistantSettings.normalizePosition("noma'lum"))
        assertEquals("center", AssistantSettings.normalizePosition(null))
    }
}
