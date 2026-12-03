package com.yuna.launcher

import com.yuna.launcher.voice.MatchLevel
import com.yuna.launcher.voice.SensitivePolicy
import com.yuna.launcher.voice.SpeakerGate
import com.yuna.launcher.voice.SpeakerSession
import com.yuna.launcher.voice.WakeCalibration
import com.yuna.launcher.voice.WakeDecision
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * "Ishonchsiz bo'lsa - qayta tekshirish yoki bloklash" siyosati testi
 * (prompt 4/6-bo'limlar). sof Kotlin, qurilmaga bog'liq emas.
 */
class SpeakerGateTest {

    private val thr = 0.731
    private val gray = WakeCalibration.grayLow(thr)

    @Test
    fun noProfileIsItsOwnLevel() {
        val d = SpeakerGate.decide(emptyList(), thr)
        assertEquals(MatchLevel.NO_PROFILE, d.level)
        assertFalse("Profil bo'lmasa uyg'onish bo'lmaydi", d.woke)
    }

    @Test
    fun ownerAboveThreshold() {
        val d = SpeakerGate.decide(listOf(0.81, 0.62), thr)
        assertEquals(MatchLevel.OWNER, d.level)
        assertTrue(d.woke)
        assertFalse(d.needsRecheck)
    }

    @Test
    fun grayZoneRequiresRecheck() {
        val d = SpeakerGate.decide(listOf(0.70), thr)
        assertEquals(MatchLevel.UNCERTAIN, d.level)
        assertTrue("Shubhali zona qayta tekshiruv so'raydi", d.needsRecheck)
        assertTrue("Shubhali holatda suhbat ochiladi (egasini yoqmaslik uchun)", d.woke)
    }

    @Test
    fun alienIsRejected() {
        val d = SpeakerGate.decide(listOf(0.488, 0.51), thr)
        assertEquals(MatchLevel.REJECT, d.level)
        assertFalse(d.woke)
    }

    @Test
    fun consensusNeedsTwoOfThree() {
        // 3+ namuna: bitta yuqori hisob YETARLI EMAS.
        val oneHit = SpeakerGate.decide(listOf(0.95, 0.60, 0.58), thr)
        assertEquals(MatchLevel.UNCERTAIN, oneHit.level)
        assertEquals(1, oneHit.agreement)
        assertEquals(2, oneHit.requiredAgreement)

        val twoHits = SpeakerGate.decide(listOf(0.95, 0.78, 0.58), thr)
        assertEquals(MatchLevel.OWNER, twoHits.level)
        assertEquals(2, twoHits.agreement)
    }

    @Test
    fun consensusNotRequiredForSmallProfile() {
        val d = SpeakerGate.decide(listOf(0.80, 0.40), thr)
        assertEquals(1, d.requiredAgreement)
        assertEquals(MatchLevel.OWNER, d.level)
    }

    @Test
    fun describeMentionsPercentAndUzbek() {
        val owner = SpeakerGate.decide(listOf(0.80), thr)
        assertTrue(SpeakerGate.describe(owner).contains("80%"))
        assertTrue(SpeakerGate.describe(SpeakerGate.decide(listOf(0.7), thr)).contains("shubhali"))
        assertTrue(SpeakerGate.describe(SpeakerGate.decide(listOf(0.1), thr)).contains("mos kelmadi"))
        assertTrue(SpeakerGate.describe(SpeakerGate.decide(emptyList(), thr)).contains("Ovoz profili yo'q"))
    }

    // ---------------- Xavfli amallar siysati ----------------

    @Test
    fun sensitiveKeywordsDetected() {
        assertTrue(SensitivePolicy.isSensitive("barcha ma'lumotlarni o'chir"))
        assertTrue(SensitivePolicy.isSensitive("Uchir yubor"))
        assertTrue(SensitivePolicy.isSensitive("sozlamalarni reset qil"))
        assertTrue(SensitivePolicy.isSensitive("parolni o'zgartir"))
        // Taqlid/replay xavfi bo'lgan profil amallari ham xavfli.
        assertTrue(SensitivePolicy.isSensitive("ovoz profilini o'chir"))
        assertTrue(SensitivePolicy.isSensitive("uyg'otishni o'chir"))
    }

    @Test
    fun ordinaryCommandsAreNotSensitive() {
        assertFalse(SensitivePolicy.isSensitive("soat necha"))
        assertFalse(SensitivePolicy.isSensitive("telegramni och"))
        assertFalse(SensitivePolicy.isSensitive("YouTube da qo'shiq qo'y"))
        assertFalse(SensitivePolicy.isSensitive("eslatma qo'y 7 da"))
    }

    @Test
    fun authRulesPerLevel() {
        // Xavfli emas -> hech qachon tasdiq yo'q.
        assertFalse(SensitivePolicy.requiresAuth(false, MatchLevel.REJECT, true, false))
        // OWNER + siyosat OFF -> tasdiq yo'q (foydalanuvchi o'chirgan).
        assertFalse(SensitivePolicy.requiresAuth(true, MatchLevel.OWNER, false, false))
        // OWNER + siyosat ON -> baribir tasdiq (ovoz taqlid qilish mumkin).
        assertTrue(SensitivePolicy.requiresAuth(true, MatchLevel.OWNER, true, false))
        // Xavfli + shubhali + siyosat OFF -> tasdiq kerak (level != OWNER).
        assertTrue(SensitivePolicy.requiresAuth(true, MatchLevel.UNCERTAIN, false, false))
        // Yaqinda biometrik/PIN tasdiqlangan -> qo'shimcha so'ralmaydi.
        assertFalse(SensitivePolicy.requiresAuth(true, MatchLevel.UNCERTAIN, true, true))
    }

    @Test
    fun sessionFreshnessAndReset() {
        SpeakerSession.clear()
        assertEquals(MatchLevel.NO_PROFILE, SpeakerSession.level)
        val t0 = System.currentTimeMillis()
        val owner = WakeDecision(
            level = MatchLevel.OWNER, score = 0.82, agreement = 2, requiredAgreement = 2,
            threshold = thr, grayLow = gray, sampleCount = 5,
        )
        SpeakerSession.mark(owner)
        assertEquals(MatchLevel.OWNER, SpeakerSession.level)
        // Qurilma tasdiqi xavfli amaldan oldin ishlatilsa - holat tozalanadi.
        SpeakerSession.markVerifiedByDevice(t0)
        assertTrue(SpeakerSession.isDeviceVerified(t0 + 1_000))
        SpeakerSession.mark(owner)
        assertFalse(
            "Yangi ovoz hodisasi eski qurilma tasdig'ini bekor qilishi kerak",
            SpeakerSession.isDeviceVerified(t0 + 1_000),
        )

        // 90 soniyadan keyin holat "eski" - xavfli amal yana tasdiq so'raydi.
        SpeakerSession.markVerifiedByDevice(t0)
        assertFalse(SpeakerSession.isFresh(t0 + FRESH_PLUS))
        SpeakerSession.clear()
        assertEquals(MatchLevel.NO_PROFILE, SpeakerSession.level)
    }

    @Test
    fun needsAuthForVoiceEndToEnd() {
        SpeakerSession.clear()
        // Profil yo'q (boshlang'ich) + xavfli matn -> tasdiq kerak.
        assertTrue(SpeakerSession.needsAuthForVoice("barcha ma'lumotni o'chir", enforce = true))
        // Oddiy matn -> kerak emas.
        assertFalse(SpeakerSession.needsAuthForVoice("soat necha", enforce = true))
        SpeakerSession.clear()
    }

    private companion object {
        /** [SpeakerSession.FRESH_MS]'dan katta oraliq - "eski" holat testi uchun. */
        const val FRESH_PLUS = SpeakerSession.FRESH_MS + 1_000L
    }
}
