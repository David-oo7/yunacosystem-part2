package com.yuna.launcher

import com.yuna.launcher.voice.AudioDsp
import com.yuna.launcher.voice.MatchLevel
import com.yuna.launcher.voice.SpeakerGate
import com.yuna.launcher.voice.SpeakerMatcher
import com.yuna.launcher.voice.WakeCalibration
import com.yuna.launcher.voice.WakeFeatures
import com.yuna.launcher.voice.WakePrintCodec
import com.yuna.launcher.voice.WakeProfile
import com.yuna.launcher.voice.WakeSample
import com.yuna.launcher.voice.WavReader
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.File

/**
 * Foydalanuvchi beragan OVOZ FAYLINI (WAV, 16 kHz mono) tahlil qiladi va
 * tayyor profil faylini (`wake_yuna.bin`) chiqaradi. Bu test avtomatik
 * ishga tushmaydi - sistem xususiyatlari berilgandagina ishlaydi:
 *
 *   gradlew testDebugUnitTest --tests "*WakeProfileFromWavTest*"
 *       "-Pyuna.wav=C:\path\yuna.wav" "-Pyuna.out=C:\path\wake_yuna.bin"
 *
 * Maqsad: (1) telefonga qayta yozish shart emasligini tasdiqlash,
 * (2) bo'sagani SHAXSIYLASHTIRISH (faqat egasining ovozi), (3) v3 kodek
 * roundtrip - ya'ni ilova o'qiy oladigan fayl chiqishini kafolatlash.
 */
class WakeProfileFromWavTest {

    private val report = StringBuilder()

    private fun say(line: String) {
        println(line)
        report.appendLine(line)
    }

    @Test
    fun analyseUserVoiceFile() {
        val wavPath = System.getProperty("yuna.wav") ?: System.getenv("YUNA_WAV")
        assumeTrue("yuna.wav berilmadi - tahlil o'tkazildi", wavPath != null)
        val wav = File(wavPath!!)
        assumeTrue("fayl topilmadi: $wavPath", wav.isFile)

        val pcm = WavReader.read(wav.readBytes())
        checkNotNull(pcm) { "WAV o'qilmadi (PCM16 bo'lishi kerak)" }
        say("=== XOM SIGNAL (${wav.name}, ${pcm.sampleRate} Hz) ===")
        describe("xom", pcm.samples, pcm.sampleRate)
        val cleaned = AudioDsp.denoise(AudioDsp.removeDc(pcm.samples))
        describe("shovqin kamaytirilgan", cleaned, pcm.sampleRate)

        // Bo'laklar shovqin kamaytirilgan signalga ajratiladi (tirik
        // tinglagich ham xuddi shu zanjirdan o'tadi).
        val segments = AudioDsp.vadSegments(cleaned, pcm.sampleRate)
        say("=== BO'LAKLAR (${segments.size} ta) ===")
        segments.forEachIndexed { i, seg -> say("  #${i + 1}: ${AudioDsp.assess(seg, pcm.sampleRate)}") }
        check(segments.isNotEmpty()) { "Hech qanday nutq bo'lagi topilmadi" }

        val samples = segments.mapNotNull { WakeFeatures.sample(it, pcm.sampleRate, denoise = true) }
        check(samples.isNotEmpty()) { "Namuna yasalmadi (bo'laklar juda qisqa)" }
        samples.forEach { assertEquals(WakePrintCodec.FRAME_DIM, it.frames.size) }

        say("=== O'ZARO MOSLIK (combined, leave-one-out) ===")
        val self = WakeCalibration.selfScores(samples)
        self.forEachIndexed { i, s -> say("  #$i: %.3f".format(s)) }
        val thr = WakeCalibration.threshold(samples)
        say(
            "Shaxsiy bo'saga: %.3f (eng past o'z mosligi %.3f + zaxira), gray zona: %.3f+".format(
                thr, self.minOrNull() ?: 0.0, WakeCalibration.grayLow(thr)
            )
        )

        // Begona ovoz (sintetik, formanta siljigan) OWNER bo'lmasligi kerak.
        val alien = WakeFeatures.sample(syntheticOtherVoice(), AudioDsp.RATE, denoise = true)
        if (alien != null) {
            val alienScores = SpeakerMatcher.combinedScores(alien.embed, alien.frames, samples)
            val decision = SpeakerGate.decide(alienScores, thr)
            say("Begona (sintetik): moslik=%.3f => %s".format(decision.score, decision.level))
            assertNotEquals("Begona ovoz OWNER deb tanildi!", MatchLevel.OWNER, decision.level)
        }

        // v3 kodek roundtrip: yozib o'qilgan profil bilan bir xil bo'lsin.
        val profile = WakeProfile(samples, thr, WakePrintCodec.FEATURE_DENOISE, denoise = true)
        val bytes = WakePrintCodec.encode(profile)
        val decoded = WakePrintCodec.decode(bytes)
        assertEquals(samples.size, decoded.count)
        assertEquals(thr, decoded.threshold, 1e-9)
        check(decoded.hasFrames) { "Roundtrip kadrlarni saqlab qolmadi" }
        // Eski (kadrsiz) profil ham siljimaydi: nol-kadr saqlanib, o'qishda
        // "yo'q" deb taniladi.
        val legacy = WakeProfile(
            samples.map { WakeSample(it.embed, FloatArray(0)) },
            thr, WakePrintCodec.FEATURE_PLAIN, denoise = false,
        )
        val legacyDecoded = WakePrintCodec.decode(WakePrintCodec.encode(legacy))
        assertEquals(samples.size, legacyDecoded.count)
        assertEquals(0, legacyDecoded.samples.first().frames.size)
        say("Kodek roundtrip OK: ${bytes.size} bayt, ${decoded.count} namuna")

        val outPath = System.getProperty("yuna.out") ?: System.getenv("YUNA_OUT")
        if (outPath != null) {
            File(outPath).writeBytes(bytes)
            say("Profil yozildi: $outPath (${bytes.size} bayt)")
            File("$outPath.report.txt").writeText(report.toString())
        }
    }

    private fun describe(label: String, samples: FloatArray, rate: Int) {
        val q = AudioDsp.assess(samples, rate)
        val segs = AudioDsp.vadSegments(samples, rate)
        say(
            """%s: uzunlik=%dms rms=%.4f peak=%.3f shovqin_polisi=%.4f SNR=%.1fdB bo'laklar=%d verdict='%s'"""
                .format(label, q.durationMs, q.rms, q.peak, q.noiseFloor, q.snrDb, segs.size, q.verdict)
        )
    }

    /** "Yu-na"ga umuman o'xshamagan boshqa speaker modeli (formanta siljigan). */
    private fun syntheticOtherVoice(): FloatArray {
        val rate = 16_000
        val n = rate * 6 / 10
        return FloatArray(n) { i ->
            val t = i.toDouble() / rate
            val env = kotlin.math.sin(Math.PI * i / n)
            (0.6 * kotlin.math.sin(2 * Math.PI * 180 * t) +
                0.3 * kotlin.math.sin(2 * Math.PI * 1350 * t) +
                0.18 * kotlin.math.sin(2 * Math.PI * 2900 * t) +
                0.09 * kotlin.math.sin(2 * Math.PI * 3700 * t)).toFloat() * env.toFloat()
        }
    }
}

/** Profil namunasi bo'sh bo'lmasin: [WakeSample] strukturasi tekshiriladi. */
class WakeSampleShapeTest {

    @Test
    fun sampleHasVectorAndFrames() {
        val rate = 16_000
        val seg = FloatArray(rate) { i ->
            val t = i.toDouble() / rate
            (0.5 * kotlin.math.sin(2 * Math.PI * 220 * t) +
                0.3 * kotlin.math.sin(2 * Math.PI * 900 * t)).toFloat()
        }
        val sample = WakeFeatures.sample(seg, rate, denoise = false)
        checkNotNull(sample)
        assertEquals(192, sample.embed.size)
        assertEquals(WakePrintCodec.FRAME_DIM, sample.frames.size)
        // Kadrsiz (eski) namuna bilan ham hisob chiqadi (2 o'lchovga sig'im).
        val legacy = WakeSample(sample.embed, FloatArray(0))
        val score = SpeakerMatcher.combinedScores(sample.embed, sample.frames, listOf(legacy))
        assertEquals(1, score.size)
        val full = SpeakerMatcher.combinedScores(sample.embed, sample.frames, listOf(sample))
        assertNotEquals(0.0, full.first(), 1e-9)
    }
}
