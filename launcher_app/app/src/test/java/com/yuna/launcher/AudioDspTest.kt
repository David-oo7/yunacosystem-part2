package com.yuna.launcher

import com.yuna.launcher.voice.AudioDsp
import com.yuna.launcher.voice.Voiceprint
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * [AudioDsp']ning uch vazifasi (shovqin kamaytirish, sifat bahosi, VAD)
 * sintetik signallar bilan tekshiriladi. Signal ataylab BO'G'INLI
 * (silje tushadigan tovush) - spektral gating shovqin polini jimlik
 * qismlaridan oladi, uzluksiz ohang esa shovqin deb bosilardi.
 */
class AudioDspTest {

    private val rate = AudioDsp.RATE

    /** Deterministik oq shovqin (LCG) - test har safar bir xil natija beradi. */
    private fun noise(n: Int, amplitude: Float, seed: Int): FloatArray {
        var rnd = seed * 1103515245 + 12345L
        return FloatArray(n) {
            rnd = rnd * 6364136223846793005L + 1442695040888903339L
            val u = ((rnd ushr 40).toDouble() / (1L shl 24).toDouble()) * 2 - 1
            amplitude * u.toFloat()
        }
    }

    /** "Yu-na"ga o'xshash, ichki jimliklari bor nutq (shovqinsiz). */
    private fun voice(seconds: Double): FloatArray {
        val n = (rate * seconds).toInt()
        return FloatArray(n) { i ->
            val t = i.toDouble() / rate
            // Bo'g'inlar: ~3.5 dona/sek, orasida nolga tushadi.
            val syl = sin(2 * Math.PI * 1.75 * t)
            val env = max(0.0, syl).let { it * it }
            val tone = 0.55 * sin(2 * Math.PI * 210 * t) +
                0.30 * sin(2 * Math.PI * 980 * t) +
                0.14 * sin(2 * Math.PI * 2450 * t)
            (tone * env).toFloat()
        }
    }

    private fun noisyVoice(seconds: Double, noiseAmp: Float, seed: Int = 7): FloatArray {
        val v = voice(seconds)
        val n = noise(v.size, noiseAmp, seed)
        return FloatArray(v.size) { i -> v[i] + n[i] }
    }

    private fun peak(x: FloatArray): Float {
        var m = 0f
        for (v in x) if (abs(v) > m) m = abs(v)
        return m
    }

    private fun rms(x: FloatArray): Double {
        var s = 0.0
        for (v in x) s += v.toDouble() * v
        return sqrt(s / x.size)
    }

    /**
     * Nutqdan tashqari (5-8 kHz) energiyaning nutq polite (0-4 kHz) nisbati -
     * oq shovqin belgisi. Denoise buni pasaytirishi SHART.
     */
    private fun outOfBandRatio(x: FloatArray): Double {
        val fft = 512
        val bins = fft / 2 + 1
        val real = FloatArray(fft)
        val imag = FloatArray(fft)
        var low = 0.0
        var high = 0.0
        var f = 0
        while (f + fft <= x.size) {
            for (i in 0 until fft) {
                real[i] = x[f + i]
                imag[i] = 0f
            }
            Voiceprint.fft(real, imag)
            for (k in 0 until bins) {
                val e = real[k] * real[k] + imag[k] * imag[k]
                val hz = k.toDouble() * rate / fft
                if (hz < 4_000.0) low += e else if (hz < 8_000.0) high += e
            }
            f += fft
        }
        return high / max(low, 1e-9)
    }

    @Test
    fun denoiseRemovesOutOfBandNoise() {
        // Nutqdan tashqari (5-8 kHz) oq shovqin nisbati kamayishi kerak.
        val x = noisyVoice(2.4, 0.05f)
        val before = outOfBandRatio(x)
        val after = outOfBandRatio(AudioDsp.denoise(AudioDsp.removeDc(x)))
        assertTrue(
            "Shovqin kamayishi kerak: $before -> $after",
            after < before,
        )
    }

    @Test
    fun denoiseImprovesAssessedSnr() {
        val x = noisyVoice(2.4, 0.02f)
        val before = AudioDsp.assess(x, rate)
        val after = AudioDsp.assess(AudioDsp.denoise(AudioDsp.removeDc(x)), rate)
        assertTrue(
            "SNR oshishi kerak: ${before.snrDb} -> ${after.snrDb} dB",
            after.snrDb > before.snrDb,
        )
    }

    @Test
    fun denoiseNeverAmplifiesSignal() {
        // QIRRA XATOSI (topilgan va tuzatilgan): eski holda birinchi ~600
        // namuna 7 barobar kuchayib, signal [-1..1] dan chiqib ketar edi.
        val x = noisyVoice(2.4, 0.05f)
        val out = AudioDsp.denoise(AudioDsp.removeDc(x))
        assertTrue(
            "Chiqma cho'qqisi kirmadan oshmasligi kerak: ${peak(x)} -> ${peak(out)}",
            peak(out) <= peak(x) * 1.05f,
        )
    }

    @Test
    fun denoiseKeepsMostSignalEnergy() {
        // Nutq polite energiyasi ortiqcha yemasligi kerak (formanta buzilishi).
        val clean = voice(2.4)
        val processed = AudioDsp.denoise(AudioDsp.removeDc(clean))
        val ratio = rms(processed) / rms(clean)
        assertTrue("Signal balandligi juda pasaydi: $ratio", ratio > 0.35)
    }

    @Test
    fun removeDcKillsConstantOffset() {
        val withDc = FloatArray(rate) { 0.4f }
        val out = AudioDsp.removeDc(withDc)
        val tail = out.copyOfRange(out.size / 2, out.size)
        assertTrue("DC qoldi: ${abs(rms(tail))}", rms(tail) < 0.05)
    }

    @Test
    fun assessVerdictsInUzbek() {
        assertEquals("bo'sh", AudioDsp.assess(FloatArray(0), rate).verdict)
        assertEquals("juda qisqa", AudioDsp.assess(voice(0.1), rate).verdict)
        assertEquals(
            "juda uzun (butun gap aralashgan)",
            AudioDsp.assess(voice(3.0), rate).verdict,
        )
        val clipped = FloatArray((rate * 0.8).toInt()) { 1f }
        assertEquals("ovoz chekkaga tegdi (klipping)", AudioDsp.assess(clipped, rate).verdict)
        // Juda past balandlik.
        val quiet = FloatArray((rate * 0.8).toInt()) { i -> 0.002f * sin(2 * Math.PI * 300 * i / rate).toFloat() }
        assertEquals("javon past/eshitilmadi", AudioDsp.assess(quiet, rate).verdict)
        // Tinch xonadagi namuna - "yaxshi".
        val good = AudioDsp.assess(noisyVoice(0.9, 0.0015f), rate)
        assertTrue("Yaxshi yozuv bo'ylagidan o'tishi kerak: $good", good.ok)
        // Kuchli shovqin - bo'ylakdan O'TMASLIGI kerak (prompt: qayta yozish
        // tavsiya qilinadi).
        val bad = AudioDsp.assess(noisyVoice(0.9, 0.25f), rate)
        assertTrue("Shovqinli yozuv rad etilishi kerak: $bad", !bad.ok)
    }

    @Test
    fun vadSegmentsSplitSpeech() {
        // Ikki bo'g'in, orasida 400 ms jimlik -> 2 bo'lak.
        val a = voice(0.6)
        val b = voice(0.6)
        val joined = a + FloatArray(rate * 4 / 10) + b
        val segs = AudioDsp.vadSegments(joined, rate)
        assertEquals("Ikkita nutq bo'lagi kutilgandi", 2, segs.size)
        segs.forEach { assertTrue(it.size > rate / 4) }
    }

    @Test
    fun vadIgnoresPureSilence() {
        val silence = FloatArray(rate * 2) { 0.0005f * sin(2 * Math.PI * 100 * it / rate).toFloat() }
        assertTrue(AudioDsp.vadSegments(silence, rate).isEmpty())
    }

    @Test
    fun vadCapsLongSpeech() {
        // Uzun, bo'ginli nutq maxMs bilan kesiladi (bitta bo'lak 1.6 s dan
        // oshmasin). Uzluksis ohangda esa VAD hech narsa topmaydi - signal
        // jimlikka tushmasa, shovqin polisi uning o'zi bo'lib qoladi.
        val segs = AudioDsp.vadSegments(voice(6.0), rate, maxMs = 1_500)
        assertTrue("Bo'laklar topilishi kerak", segs.isNotEmpty())
        segs.forEach { assertTrue("Bo'lak juda uzun: ${it.size}", it.size <= (rate * 1.6).toInt()) }

        val steady = FloatArray(rate * 6) { i -> (0.3f * sin(2 * Math.PI * 220 * i / rate)).toFloat() }
        assertTrue(
            "O'zgarmas ohang - nutq emas (adaptive bo'saga)",
            AudioDsp.vadSegments(steady, rate, maxMs = 1_500).isEmpty(),
        )
    }

    @Test
    fun denoiseShortPassesThrough() {
        val tiny = FloatArray(100) { 0.1f }
        assertEquals(100, AudioDsp.denoise(tiny).size)
    }

    @Test
    fun denoiseSuppressesStableTone() {
        // Shovqinsiz uzluksis ohang: p25 = ohangning o'zi, shuning uchun
        // u ham bosiladi (floor 0.25). Bu xatti-harakat hujjatlashtirilgan.
        val tone = FloatArray((rate * 2.4).toInt()) { i -> (0.4f * sin(2 * Math.PI * 300 * i / rate)).toFloat() }
        val out = AudioDsp.denoise(tone)
        assertTrue("Ohang bosilishi kerak", peak(out) < peak(tone))
        assertTrue("Bosish 0.4 martadan kuchli bo'lmasin", peak(out) > peak(tone) * 0.3f)
    }
}
