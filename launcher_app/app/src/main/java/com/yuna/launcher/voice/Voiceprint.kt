package com.yuna.launcher.voice

import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.ln
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

/**
 * Ovoz izi (voiceprint) yadrosi - SOF Kotlin, Androidga bog'liq emas,
 * shu sababli JVM testlarda tekshiriladi.
 *
 * Ishlash zanjiri:
 *   PCM float [-1..1] -> 16 kHz'ga qayta namunalashtirish -> pre-emphasis ->
 *   25 ms kadr / 10 ms surilish -> Hann deraza -> 512 nuqtali FFT ->
 *   mel filtr banki (24) -> log -> DCT-II -> 12 koeffitsient ->
 *   vaqt bo'yicha 16 kadrga normallashtirish -> L2.
 *
 * Ikki namunaning o'xshashligi = vektorlarning kosinus burchagi (0..1).
 * "Yuna" so'zi qisqa bo'lgani uchun so'zlongan kadr SONI o'zgaruvchan -
 * shu sababli vaqt o'lchami qattiq 16 kadrga keltiriladi.
 */
object Voiceprint {

    const val TARGET_RATE = 16_000
    const val FRAME_LEN = 400      // 25 ms @ 16 kHz
    const val FRAME_HOP = 160      // 10 ms
    const val FFT_SIZE = 512
    const val MEL_FILTERS = 24
    const val COEFFS = 12          // c1..c12 (c0 - balandlikka bog'liq, olinmaydi)
    const val NORM_FRAMES = 16     // vaqt bo'yicha qattiq uzunlik
    const val EMBED_DIM = COEFFS * NORM_FRAMES

    /** [samples] - [-1..1] oralig'idagi mono PCM; [sampleRate] - uning chastotasi. */
    fun embed(samples: FloatArray, sampleRate: Int): FloatArray {
        val stretched = framesNormalized(samples, sampleRate) ?: return shortEmbedding()

        // Yassi + o'rtacha ni olib tashlash + L2 norm.
        val out = FloatArray(EMBED_DIM)
        var mean = 0.0
        for (t in 0 until NORM_FRAMES) for (c in 0 until COEFFS) {
            out[t * COEFFS + c] = stretched[t][c]
            mean += stretched[t][c]
        }
        mean /= EMBED_DIM
        for (i in out.indices) out[i] -= mean.toFloat()
        l2normalize(out)
        return out
    }

    /**
     * Vaqt bo'yicha [NORM_FRAMES] kadrga keltirilgan MFCC matritsasi
     * (har kadr [COEFFS] o'lcham). Bu [embed] ning xom ashyosi - ayrim
     * hollarda butun vektorga emas, kadrlab qiyoslash kerak (qisqa
     * "Yu-na" atamasida tezkor siljishlar katta vektorni chalg'itadi).
     * @return null - signal juda qisqa bo'lsa.
     */
    fun framesNormalized(samples: FloatArray, sampleRate: Int): Array<FloatArray>? {
        require(samples.isNotEmpty()) { "Bo'sh signal" }
        val x = resample(samples, sampleRate, TARGET_RATE)
        if (x.size < FRAME_LEN) return null
        return timeStretch(mfccOf(x), frameCountOf(x.size))
    }

    /** Freym MFCC matritsasi (vaqt normallashtirishgacha). */
    private fun mfccOf(x: FloatArray): Array<FloatArray> {
        // Pre-emphasis: o'tkazish funksiyasini tekislaydi.
        val emphasized = FloatArray(x.size)
        emphasized[0] = x[0]
        for (i in 1 until x.size) emphasized[i] = x[i] - 0.97f * x[i - 1]

        val frameCount = frameCountOf(emphasized.size)
        val power = Array(frameCount) { FloatArray(FFT_SIZE / 2 + 1) }
        val real = FloatArray(FFT_SIZE)
        val imag = FloatArray(FFT_SIZE)
        val window = FloatArray(FRAME_LEN) { i ->
            (0.5 - 0.5 * cos(2.0 * Math.PI * i / (FRAME_LEN - 1))).toFloat()
        }
        val mel = melFilterBanks()

        for (f in 0 until frameCount) {
            val offset = f * FRAME_HOP
            real.fill(0f); imag.fill(0f)
            for (i in 0 until FRAME_LEN) real[i] = emphasized[offset + i] * window[i]
            fft(real, imag)
            for (k in 0..FFT_SIZE / 2) {
                power[f][k] = (real[k] * real[k] + imag[k] * imag[k]) / FFT_SIZE
            }
        }

        // Mel log energiyalar + DCT-II.
        val coefs = Array(frameCount) { FloatArray(COEFFS) }
        val melE = FloatArray(MEL_FILTERS)
        for (f in 0 until frameCount) {
            for (m in 0 until MEL_FILTERS) {
                var sum = 0.0
                val (lo, hi, center) = mel[m]
                for (k in lo until hi) {
                    val w = if (k < center) (k - lo).toDouble() / (center - lo).coerceAtLeast(1)
                        else (hi - k).toDouble() / (hi - center).coerceAtLeast(1)
                    sum += w * power[f][k]
                }
                melE[m] = ln(max(sum, 1e-10)).toFloat()
            }
            for (n in 1..COEFFS) {
                var sum = 0.0
                for (m in 0 until MEL_FILTERS) {
                    sum += melE[m] * cos(Math.PI * n * (m + 0.5) / MEL_FILTERS)
                }
                coefs[f][n - 1] = sum.toFloat()
            }
        }

        return coefs
    }

    /** [coefs] freymlarini chiziqli interpolatsiya bilan 16 kadrga keltiradi. */
    private fun timeStretch(coefs: Array<FloatArray>, frameCount: Int): Array<FloatArray> {
        val stretched = Array(NORM_FRAMES) { FloatArray(COEFFS) }
        for (t in 0 until NORM_FRAMES) {
            val src = if (frameCount == 1) 0.0 else t * (frameCount - 1).toDouble() / (NORM_FRAMES - 1)
            val i0 = src.toInt().coerceIn(0, frameCount - 1)
            val i1 = min(i0 + 1, frameCount - 1)
            val frac = (src - i0).toFloat()
            for (c in 0 until COEFFS) {
                stretched[t][c] = coefs[i0][c] * (1f - frac) + coefs[i1][c] * frac
            }
        }
        return stretched
    }

    private fun frameCountOf(len: Int) = max(1, (len - FRAME_LEN) / FRAME_HOP + 1)

    /** Juda qisqa signal - baribir belgi chiqaramiz (xavfsiz tomon: past moslik). */
    private fun shortEmbedding(): FloatArray = FloatArray(EMBED_DIM).also { it[0] = 0.0001f }

    /** Ikkila L2-normalallashtirilgan belgining kosinus o'xshashligi (0..1). */
    fun similarity(a: FloatArray, b: FloatArray): Double {
        if (a.size != b.size || a.isEmpty()) return 0.0
        var dot = 0.0
        for (i in a.indices) dot += a[i] * b[i]
        return (dot / (l2(a) * l2(b)).coerceAtLeast(1e-9)).coerceIn(0.0, 1.0)
    }

    /** [threshold]dan oqqan eng yuqori o'xshashlik (ro'yxat bo'sh - 0). */
    fun bestSimilarity(embedding: FloatArray, enrolled: List<FloatArray>): Double =
        enrolled.maxOfOrNull { similarity(embedding, it) } ?: 0.0

    // ------------------------------------------------------------------
    // Signal yordamchilari
    // ------------------------------------------------------------------

    /** Chiziqli interpolatsiyali qayta namunalashtirish (gap uzunligi kichik). */
    fun resample(x: FloatArray, fromRate: Int, toRate: Int): FloatArray {
        if (fromRate == toRate || x.isEmpty()) return x
        val ratio = toRate.toDouble() / fromRate
        val outLength = max(1, (x.size * ratio).toInt())
        return FloatArray(outLength) { i ->
            val src = i / ratio
            val i0 = src.toInt().coerceAtMost(x.size - 1)
            val i1 = min(i0 + 1, x.size - 1)
            val frac = (src - i0).toFloat()
            x[i0] * (1f - frac) + x[i1] * frac
        }
    }

    /** Joyida (in-place) iterativ radix-2 FFT. */
    internal fun fft(real: FloatArray, imag: FloatArray) {
        val n = real.size
        require(n and (n - 1) == 0) { "FFT o'lchami 2^n bo'lishi kerak" }
        // Bit-reversal almashtirish.
        var j = 0
        for (i in 1 until n) {
            var bit = n shr 1
            while (j and bit != 0) {
                j = j xor bit
                bit = bit shr 1
            }
            j = j or bit
            if (i < j) {
                val tr = real[i]; real[i] = real[j]; real[j] = tr
                val ti = imag[i]; imag[i] = imag[j]; imag[j] = ti
            }
        }
        var len = 2
        while (len <= n) {
            val ang = -2.0 * Math.PI / len
            val wrStep = cos(ang).toFloat()
            val wiStep = sin(ang).toFloat()
            var i = 0
            while (i < n) {
                var wr = 1f; var wi = 0f
                for (k in 0 until len / 2) {
                    val even = i + k
                    val odd = even + len / 2
                    val vr = real[odd] * wr - imag[odd] * wi
                    val vi = real[odd] * wi + imag[odd] * wr
                    real[odd] = real[even] - vr
                    imag[odd] = imag[even] - vi
                    real[even] += vr
                    imag[even] += vi
                    val nwr = wr * wrStep - wi * wiStep
                    wi = wr * wiStep + wi * wrStep
                    wr = nwr
                }
                i += len
            }
            len = len shl 1
        }
    }

    /** [MEL_FILTERS] uchun (lowBin, highBin, centerBin) - FFT bin chegaralari. */
    internal fun melFilterBanks(): List<Triple<Int, Int, Int>> {
        fun hzToMel(hz: Double) = 2595.0 * log10p(1.0 + hz / 700.0)
        fun melToHz(mel: Double) = 700.0 * (10.0.pow10(mel / 2595.0) - 1.0)
        val lo = hzToMel(80.0)
        val hi = hzToMel(TARGET_RATE / 2.0)
        val bins = FFT_SIZE / 2 + 1
        val edges = DoubleArray(MEL_FILTERS + 2) { i -> lo + (hi - lo) * i / (MEL_FILTERS + 1) }
        val hz = edges.map { (melToHz(it) / TARGET_RATE * FFT_SIZE).toInt().coerceIn(0, bins - 1) }
        return (0 until MEL_FILTERS).map { m ->
            Triple(hz[m], max(hz[m + 2], hz[m] + 2), hz[m + 1].coerceIn(hz[m] + 1, max(hz[m + 2] - 1, hz[m] + 1)))
        }
    }

    private fun log10p(v: Double) = Math.log10(v)
    private fun Double.pow10(v: Double) = Math.pow(this, v)

    private fun l2(v: FloatArray): Double {
        var sum = 0.0
        for (f in v) sum += f * f
        return Math.sqrt(sum)
    }

    private fun l2normalize(v: FloatArray) {
        val norm = l2(v)
        if (norm > 1e-9) for (i in v.indices) v[i] = (v[i] / norm).toFloat()
    }
}
