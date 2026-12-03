package com.yuna.launcher

import com.yuna.launcher.voice.Voiceprint
import kotlin.math.PI
import kotlin.math.sin
import kotlin.math.sqrt
import kotlin.random.Random
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Ovoz izi (MFCC + kosinus) yadrosining JVM testi - "Yuna" uyg'otish
 * so'zining 70% moslik talabini shu yadro bajaradi.
 *
 * Sun'iy signal: "yu" (F1~300Hz F2~800Hz) + "na" (F1~800Hz F2~1300Hz)
 * formantalari, 110 Hz asosiy ohang bilan.
 */
class VoiceprintTest {

    private val rate = 16_000

    /** Ikki bo'g'inli formanta signali (harmoniklar bilan). */
    private fun yunaLike(
        pitch: Double,
        gain: Double,
        durMs: Int,
        noiseSeed: Int? = null,
    ): FloatArray {
        val n = rate * durMs / 1000
        val out = FloatArray(n)
        val rnd = noiseSeed?.let { Random(it) }
        val half = n / 2
        for (i in 0 until n) {
            val t = i / rate.toDouble()
            // Bo'g'in 1: "yu" - past F1/F2; bo'g'in 2: "na" - balandroq.
            val (f1, f2) = if (i < half) 300.0 to 800.0 else 800.0 to 1300.0
            var v = 0.0
            for (h in 1..15) {
                val freq = pitch * h
                val amp = 1.0 / (1.0 + ((freq - f1) / 120.0) * ((freq - f1) / 120.0)) +
                    0.7 / (1.0 + ((freq - f2) / 180.0) * ((freq - f2) / 180.0))
                v += amp * sin(2 * PI * freq * t + h)
            }
            // Bo'g'in chegarasida amplituda pasayishi (siljish).
            val edge = minOf(i, n - 1 - i).toDouble().coerceAtMost(rate * 0.03) / (rate * 0.03)
            out[i] = (gain * v * edge.coerceIn(0.15, 1.0) / 10.0).toFloat()
            if (rnd != null) out[i] += (rnd.nextFloat() - 0.5f) * 0.004f
        }
        return out
    }

    @Test
    fun `embedding has expected dimension and unit length`() {
        val emb = Voiceprint.embed(yunaLike(110.0, 1.0, 500), rate)
        assertEquals(Voiceprint.EMBED_DIM, emb.size)
        var sum = 0.0
        for (v in emb) sum += v * v
        assertEquals(1.0, sqrt(sum), 0.01)
    }

    @Test
    fun `same speaker variations match above threshold`() {
        val enrolled = Voiceprint.embed(yunaLike(110.0, 1.0, 500), rate)
        // Balandlik o'zgarsa (masofa/ovoz) - moslik saqlanadi.
        val quieter = Voiceprint.embed(yunaLike(110.0, 0.4, 500), rate)
        assertTrue(
            "gain o'zgarishida moslik past: ${Voiceprint.similarity(enrolled, quieter)}",
            Voiceprint.similarity(enrolled, quieter) >= 0.70,
        )
        // Ozgina ohang farqi + yengil shovqin (tabiiy takrorlanish).
        val pitchy = Voiceprint.embed(yunaLike(116.0, 0.8, 520, noiseSeed = 7), rate)
        assertTrue(
            "ohang/shovqin farqida moslik past: ${Voiceprint.similarity(enrolled, pitchy)}",
            Voiceprint.similarity(enrolled, pitchy) >= 0.70,
        )
    }

    @Test
    fun `different words score below wake threshold`() {
        val yuna = Voiceprint.embed(yunaLike(110.0, 1.0, 500), rate)
        // Butunlay boshqa tovushlar: "tish-shu" kabi yuqori formantalilar +
        // shovqinsiz fragmentalar - MFCC spektri sezilarli farq qiladi.
        val other = Voiceprint.embed(highFrontLike(120.0, 1.0, 500), rate)
        assertTrue(
            "farqli signal moslik bo'sag'asidan o'tib ketdi: ${Voiceprint.similarity(yuna, other)}",
            Voiceprint.similarity(yuna, other) < 0.70,
        )
        // Oq shovqin ham uyg'otmasligi kerak.
        val noise = FloatArray(rate / 2) { (Random(3).nextFloat() - 0.5f) * 0.6f }
        assertTrue(Voiceprint.similarity(yuna, Voiceprint.embed(noise, rate)) < 0.70)
    }

    /** "i/u"-simon yuqori F2 (2-3 kHz) + qisqa shovqinli "sh" bo'g'inlari. */
    private fun highFrontLike(pitch: Double, gain: Double, durMs: Int): FloatArray {
        val n = rate * durMs / 1000
        val out = FloatArray(n)
        val rnd = Random(11)
        val third = n / 3
        for (i in 0 until n) {
            val t = i / rate.toDouble()
            var v = 0.0
            when {
                i < third -> for (h in 1..20) { // "i": F2 ~2600 Hz kuchli
                    val freq = pitch * h
                    v += (1.0 / (1.0 + ((freq - 300.0) / 100.0) * ((freq - 300.0) / 100.0)) +
                        1.4 / (1.0 + ((freq - 2600.0) / 200.0) * ((freq - 2600.0) / 200.0))) * sin(2 * PI * freq * t + h)
                }
                i < 2 * third -> for (k in 0 until 8) { // "sh": o'tkazilgan shovqin
                    v += 0.12 * (rnd.nextFloat() - 0.5f)
                }
                else -> for (h in 1..20) { // "u": F1 ~350, F2 ~2200
                    val freq = pitch * h
                    v += (1.0 / (1.0 + ((freq - 350.0) / 100.0) * ((freq - 350.0) / 100.0)) +
                        1.2 / (1.0 + ((freq - 2200.0) / 200.0) * ((freq - 2200.0) / 200.0))) * sin(2 * PI * freq * t + h)
                }
            }
            out[i] = (gain * v / 12.0).toFloat()
        }
        return out
    }

    @Test
    fun `best similarity picks the closest enrolled sample`() {
        val a = Voiceprint.embed(yunaLike(110.0, 1.0, 500), rate)
        val b = Voiceprint.embed(yunaLike(110.0, 0.5, 500), rate)
        val probe = Voiceprint.embed(yunaLike(110.0, 0.9, 500), rate)
        val best = Voiceprint.bestSimilarity(probe, listOf(b, a))
        assertEquals(Voiceprint.similarity(probe, a), best, 1e-9)
        assertEquals(0.0, Voiceprint.bestSimilarity(probe, emptyList()), 1e-9)
    }

    @Test
    fun `fft puts peak energy at the sine bin`() {
        val re = FloatArray(512)
        val im = FloatArray(512)
        val bin = 32 // 32 * 16000/512 = 1000 Hz
        for (i in re.indices) re[i] = sin(2 * PI * bin * i / 512.0).toFloat()
        Voiceprint.fft(re, im)
        var peak = 0
        var peakMag = 0.0
        for (k in 0..256) {
            val mag = (re[k] * re[k] + im[k] * im[k]).toDouble()
            if (mag > peakMag) { peakMag = mag; peak = k }
        }
        assertEquals(bin, peak)
    }

    @Test
    fun `resample changes length by rate ratio`() {
        val x = FloatArray(16_000) { 0.1f }
        val down = Voiceprint.resample(x, 32_000, 16_000)
        assertEquals(8_000, down.size)
        val same = Voiceprint.resample(x, 16_000, 16_000)
        assertEquals(16_000, same.size)
    }
}
