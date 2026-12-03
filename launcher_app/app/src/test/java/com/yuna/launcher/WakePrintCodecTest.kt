package com.yuna.launcher

import com.yuna.launcher.voice.SpeakerMatcher
import com.yuna.launcher.voice.Voiceprint
import com.yuna.launcher.voice.WakeCalibration
import com.yuna.launcher.voice.WakePrintCodec
import com.yuna.launcher.voice.WakeProfile
import com.yuna.launcher.voice.WakeSample
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Profil faylining (v3 "YWK3") yozish/o'qish testi. Buzilgan fayl ILOVANI
 * yoqmasligi kerak - xavfsiz tomon: bo'sh profil (tasdiq so'raladi).
 */
class WakePrintCodecTest {

    private fun vector(seed: Int): FloatArray =
        FloatArray(Voiceprint.EMBED_DIM) { i -> ((seed * 31 + i * 17) % 97) / 97f - 0.5f }

    private fun frames(seed: Int): FloatArray =
        FloatArray(WakePrintCodec.FRAME_DIM) { i -> ((seed * 7 + i) % 53) / 53f - 0.5f }

    @Test
    fun roundtripKeepsEverything() {
        val profile = WakeProfile(
            samples = listOf(WakeSample(vector(1), frames(1)), WakeSample(vector(2), frames(2))),
            threshold = 0.731,
            featureVersion = WakePrintCodec.FEATURE_DENOISE,
            denoise = true,
        )
        val decoded = WakePrintCodec.decode(WakePrintCodec.encode(profile))
        assertEquals(2, decoded.count)
        assertEquals(0.731, decoded.threshold, 1e-9)
        assertEquals(WakePrintCodec.FEATURE_DENOISE, decoded.featureVersion)
        assertTrue("Shovqin bayrog'i saqlanmadi", decoded.denoise)
        assertTrue("Kadrlar saqlanmadi", decoded.hasFrames)
        // Hisob bir xil chiqishi shart (fayl orqali o'tgach siljimasin).
        val a = SpeakerMatcher.combinedScores(profile.samples[0].embed, profile.samples[0].frames, decoded.samples)
        val b = SpeakerMatcher.combinedScores(profile.samples[0].embed, profile.samples[0].frames, profile.samples)
        assertEquals(b.first(), a.first(), 1e-5)
    }

    @Test
    fun legacyFrameslessSampleStaysFramesless() {
        // Eski namuna (kadrsiz): encode nol bilan to'ldiradi, decode "yo'q"
        // deb taniydi - aks holda oqim siljib, profil buzilardi.
        val legacy = WakeProfile(
            samples = listOf(WakeSample(vector(3), FloatArray(0)), WakeSample(vector(4), frames(4))),
            threshold = 0.70,
            featureVersion = WakePrintCodec.FEATURE_DENOISE,
            denoise = true,
        )
        val decoded = WakePrintCodec.decode(WakePrintCodec.encode(legacy))
        assertEquals(2, decoded.count)
        assertEquals(0, decoded.samples[0].frames.size)
        assertEquals(WakePrintCodec.FRAME_DIM, decoded.samples[1].frames.size)
        assertEquals(vector(3).toList(), decoded.samples[0].embed.toList())
    }

    @Test
    fun oldMagicFileStillReadable() {
        // "YWK1": kadrsiz eski fayl - bo'saga 0.70, denoise yo'q deb o'qiladi.
        val embeds = listOf(vector(5), vector(6))
        val bytes = java.io.ByteArrayOutputStream().also { bos ->
            java.io.DataOutputStream(bos).use { out ->
                out.writeInt(WakePrintCodec.LEGACY_MAGIC)
                out.writeInt(embeds.size)
                out.writeInt(Voiceprint.EMBED_DIM)
                embeds.forEach { e -> e.forEach { out.writeFloat(it) } }
            }
        }.toByteArray()
        val decoded = WakePrintCodec.decode(bytes)
        assertEquals(2, decoded.count)
        assertFalse("Eski profil denoise'siz hisoblanadi", decoded.denoise)
        assertFalse(decoded.hasFrames)
        assertEquals(WakePrintCodec.DEFAULT_THRESHOLD, decoded.threshold, 1e-9)
    }

    @Test
    fun corruptedFileFallsBackToEmpty() {
        val garbage = ByteArray(4096) { (it % 251).toByte() }
        val decoded = WakePrintCodec.decode(garbage)
        assertTrue("Buzilgan fayl xavfsiz tomonda: bo'sh profil", decoded.isEmpty)
        // Bo'sh massiv ham, truncatel ham yiqilmaydi.
        assertTrue(WakePrintCodec.decode(ByteArray(0)).isEmpty)
        val valid = WakePrintCodec.encode(
            WakeProfile(listOf(WakeSample(vector(1), frames(1))), 0.7, 2, true)
        )
        assertTrue(WakePrintCodec.decode(valid.copyOfRange(0, valid.size / 2)).isEmpty)
    }

    @Test
    fun emptyProfileRoundtrip() {
        val decoded = WakePrintCodec.decode(WakePrintCodec.encode(WakeProfile(emptyList(), 0.70, 2, true)))
        assertTrue(decoded.isEmpty)
        assertFalse("Bo'sh profilda qalqma bo'lmasligi kerak", decoded.hasFrames)
    }

    // ---------------- Shaxsiy bo'saga ----------------

    @Test
    fun thresholdNeverBelowUserFloor() {
        // Bitta namunada o'zaro hisob yo'q -> foydalanuvchi talabi 0.70 qoladi.
        val t = WakeCalibration.threshold(listOf(WakeSample(vector(1), frames(1))))
        assertEquals(0.70, t, 1e-9)
    }

    @Test
    fun thresholdRaisedByOwnerWorstSelfScore() {
        // Ikkala namuna bir-biriga juda yaqin - bo'saga 0.70 dan yuqorilaydi,
        // lekin 0.90 shiftidan ham oshmaydi (aks holda ego o'zi kiravermas).
        val base = vector(10)
        val near = FloatArray(base.size) { i -> base[i] + 0.02f }
        val samples = listOf(
            WakeSample(base, frames(10)),
            WakeSample(near, frames(10)),
        )
        val self = WakeCalibration.selfScores(samples)
        val t = WakeCalibration.threshold(samples)
        assertTrue("Mos namunalar bo'sagani ko'tarishi kerak: $t", t > 0.70)
        assertTrue("Bo'saga 0.90 dan oshmasligi kerak: $t", t <= 0.90)
        assertTrue(self.isNotEmpty())
    }

    @Test
    fun impostorCeilingLiftsThreshold() {
        val samples = listOf(WakeSample(vector(1), frames(1)), WakeSample(vector(2), frames(2)))
        val plain = WakeCalibration.threshold(samples)
        val guarded = WakeCalibration.threshold(samples, impostorCeiling = 0.86)
        assertTrue(
            "Begona shifti 0.86 bo'lsa bo'saga kamida 0.89 bo'lishi kerak: $guarded",
            guarded >= 0.89,
        )
        assertTrue("Bo'saga 0.90 dan oshmaydi: $guarded", guarded <= 0.90)
        assertTrue(guarded >= plain)
    }

    @Test
    fun grayLowIsBelowThreshold() {
        val gray = WakeCalibration.grayLow(0.731)
        assertTrue(gray < 0.731)
        assertEquals(0.55, WakeCalibration.grayLow(0.58), 1e-9)
    }
}
