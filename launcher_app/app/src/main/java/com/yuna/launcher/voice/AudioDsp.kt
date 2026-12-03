package com.yuna.launcher.voice

import kotlin.math.cos
import kotlin.math.ln
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sqrt

/**
 * Ovoz tayyorlash yadrosi - SOF Kotlin (Androidga bog'liq emas), shu sababli
 * JVM testlarida tekshiriladi. Uch vazifa:
 *
 *  1) [denoise] - spektral gating (shovqin profilini o'lab, uni nutqdan
 *     ayiradi). Mikrofon yoki fayldan kelgan signal bir xil ishlanadi,
 *     aks holda namuna va tirik qiyos mos kelmas edi.
 *  2) [assess] - yozuv SIFATI: uzunlik, balandlik, klipping, shovqin polis,
 *     taxminiy SNR. Foydalanuvchiga "qayta yozing" deyish uchun.
 *  3) [vadSegments] - bitta fayl/nutq ichidagi alohida gap bo'laklari.
 *
 * Barcha bo'laglar [-1..1] oralig'idagi float PCM, mono.
 */
object AudioDsp {

    const val RATE = 16_000
    private const val FFT_SIZE = 512
    private const val HOP = 256

    // ------------------------------------------------------------------
    // 1. Shovqinni kamaytirish
    // ------------------------------------------------------------------

    /**
     * Spektral gating: har bir chastota binining "shovqin profili"ni butun
     * bo'lak bo'yicha past foizli kvantil deb olamiz va Nyuansiz qismini
     * bosamiz. [strength] - 0..1 (1 = aggressive). Signal 2-3 marta qayta
     * ishlanmaydi - ortiqcha bosish formantalarni buzadi.
     */
    fun denoise(samples: FloatArray, strength: Float = 0.6f): FloatArray {
        if (samples.size < FFT_SIZE * 2) return samples
        val alpha = 1.0f + strength * 2.5f      // shovqin erish koeffitsienti
        val floor = (0.35f - 0.25f * strength)  // qoldiq energiya (silence bo'lmasin)
        val frames = (samples.size - FFT_SIZE) / HOP + 1
        val bins = FFT_SIZE / 2 + 1

        // 1-qadam: har freymning spektri (magnituda).
        val mags = Array(frames) { FloatArray(bins) }
        val real = FloatArray(FFT_SIZE)
        val imag = FloatArray(FFT_SIZE)
        for (f in 0 until frames) {
            val off = f * HOP
            real.fill(0f); imag.fill(0f)
            for (i in 0 until FFT_SIZE) {
                real[i] = samples[off + i] * hann(i, FFT_SIZE)
            }
            Voiceprint.fft(real, imag)
            for (k in 0 until bins) mags[f][k] = sqrt(real[k] * real[k] + imag[k] * imag[k])
        }

        // 2-qadam: shovqin profili - har bin bo'yicha 25-persentil.
        val noise = FloatArray(bins)
        val sorted = FloatArray(frames)
        for (k in 0 until bins) {
            for (f in 0 until frames) sorted[f] = mags[f][k]
            sorted.sort()
            noise[k] = sorted[(frames * 0.25f).toInt().coerceIn(0, frames - 1)]
        }

        // 3-qadam: gating + overlap-add tiklash.
        val out = FloatArray(samples.size)
        val norm = FloatArray(samples.size)
        for (f in 0 until frames) {
            val off = f * HOP
            real.fill(0f); imag.fill(0f)
            for (i in 0 until FFT_SIZE) {
                real[i] = samples[off + i] * hann(i, FFT_SIZE)
            }
            Voiceprint.fft(real, imag)
            for (k in 0 until bins) {
                val m = mags[f][k]
                val limit = noise[k] * alpha
                val gain = when {
                    m <= limit -> floor
                    else -> 1f
                }
                real[k] *= gain
                imag[k] *= gain
            }
            inverseFft(real, imag)
            for (i in 0 until FFT_SIZE) {
                val idx = off + i
                if (idx >= out.size) break
                val w = hann(i, FFT_SIZE)
                out[idx] += real[i] * w
                norm[idx] += w * w
            }
        }
        for (i in out.indices) {
            // Hann(50% overlap) uchun norm ichki qismda 0.5..1.0 oralig'ida.
            // Qirralarda (birinchi/oxirgi ~512 namuna) yagona freym qoplagani
            // uchun norm kichik: ulga bo'lish signalni 7 barobargacha
            // kuchaytirib yuborardi (o'lchangan: 0.06 -> 0.44). Shuning uchun
            // max(0.5) bilan bo'lamiz - kuchayish YO'Q, chetda yengil
            // so'nish (silish) bo'ladi, MFCC uchun zararsiz.
            val n = maxOf(norm[i], MIN_NORM)
            out[i] = out[i] / n
        }
        return out
    }

    /** [denoise]'ning ichki qismdagi eng kichik deraza yig'indisi. */
    private const val MIN_NORM = 0.5f

    private fun inverseFft(real: FloatArray, imag: FloatArray) {
        for (i in imag.indices) imag[i] = -imag[i]
        Voiceprint.fft(real, imag)
        val n = real.size
        for (i in 0 until n) {
            real[i] = real[i] / n
            imag[i] = -imag[i] / n
        }
    }

    private fun hann(i: Int, len: Int) =
        (0.5 - 0.5 * cos(2.0 * Math.PI * i / (len - 1))).toFloat()

    /** DC va past chastotadagi g'uvillashni oladi (100 Hz'ga yaqin high-pass). */
    fun removeDc(samples: FloatArray): FloatArray {
        if (samples.size < 2) return samples
        var prevIn = 0f
        var prevOut = 0f
        val r = 0.995f // ~80 Hz @ 16 kHz
        return FloatArray(samples.size) { i ->
            val x = samples[i]
            val y = r * (prevOut + x - prevIn)
            prevIn = x
            prevOut = y
            y
        }
    }

    // ------------------------------------------------------------------
    // 2. Yozuv sifati
    // ------------------------------------------------------------------

    /**
     * [snrDb] - taxminiy signal/shovqin nisbati; [verdict] - UI uchun qisqa
     * hukm ("yaxshi" bo'lmasa foydalanuvchiga qayta yozish tavsiya qilinadi).
     */
    data class Quality(
        val durationMs: Int,
        val rms: Float,
        val peak: Float,
        val clipRatio: Float,
        val noiseFloor: Float,
        val snrDb: Double,
        val verdict: String,
    ) {
        val ok: Boolean get() = verdict == "yaxshi"
    }

    fun assess(samples: FloatArray, rate: Int = RATE): Quality {
        val durationMs = (samples.size * 1000L / rate).toInt()
        if (samples.isEmpty()) return Quality(0, 0f, 0f, 0f, 0f, 0.0, "bo'sh")

        var sum = 0.0
        var peak = 0f
        var clipped = 0
        for (s in samples) {
            val a = kotlin.math.abs(s)
            sum += s.toDouble() * s
            if (a > peak) peak = a
            if (a >= 0.985f) clipped++
        }
        val rms = sqrt(sum / samples.size).toFloat()
        val clipRatio = clipped.toFloat() / samples.size

        // Freym RMS'lari: eng past kvantil = shovqin polisi.
        val fl = max(1, rate / 50)          // 20 ms
        val frameCount = max(1, samples.size / fl)
        val frameRms = FloatArray(frameCount)
        for (f in 0 until frameCount) {
            var acc = 0.0
            val off = f * fl
            val end = min(off + fl, samples.size)
            for (i in off until end) acc += samples[i].toDouble() * samples[i]
            frameRms[f] = sqrt(acc / (end - off).coerceAtLeast(1)).toFloat()
        }
        val sorted = frameRms.sorted()
        val noiseFloor = sorted[max(0, (sorted.size * 0.10f).toInt() - 1)]
        val voiced = sorted[max(0, (sorted.size * 0.65f).toInt())]
        val snrDb = if (noiseFloor > 1e-7f) 20.0 * ln((voiced / noiseFloor).toDouble()) / ln(10.0) else 0.0

        val verdict = when {
            durationMs < 220 -> "juda qisqa"
            durationMs > 2200 -> "juda uzun (butun gap aralashgan)"
            rms < 0.010f -> "javon past/eshitilmadi"
            clipRatio > 0.02f -> "ovoz chekkaga tegdi (klipping)"
            snrDb < 7.0 -> "shovqin ko'p - yaqinroq yozing"
            else -> "yaxshi"
        }
        return Quality(durationMs, rms, peak, clipRatio, noiseFloor, snrDb, verdict)
    }

    // ------------------------------------------------------------------
    // 3. VAD bo'laklari
    // ------------------------------------------------------------------

    /**
     * Signal ichidagi gap bo'laklarini ajratadi (shovqin poliga moslashgan
     * ikki bo'sagali GVD). [maxMs] va [minMs] - "Yu-na" kabi qisqa atamalar
     * uchun mos oralik; bittadan ko'p bo'lak chiqsa, har biri alohida namuna.
     */
    fun vadSegments(
        samples: FloatArray,
        rate: Int = RATE,
        minMs: Int = 250,
        maxMs: Int = 1600,
    ): List<FloatArray> {
        if (samples.isEmpty()) return emptyList()
        val fl = max(1, rate / 50) // 20 ms
        val frameCount = samples.size / fl
        if (frameCount < 2) return emptyList()
        val frameRms = FloatArray(frameCount) { f ->
            var acc = 0.0
            for (i in 0 until fl) {
                val v = samples[f * fl + i]
                acc += v.toDouble() * v
            }
            sqrt(acc / fl).toFloat()
        }
        val sorted = frameRms.sorted()
        val floor = sorted[max(0, (sorted.size * 0.15f).toInt() - 1)]
        val startTh = max(0.012f, floor * 2.6f)
        val stopTh = max(0.006f, floor * 1.6f).coerceAtMost(startTh * 0.9f)
        val maxFrames = maxMs * 50 / 1000      // 20 ms freym = 50/s
        val minFrames = minMs * 50 / 1000
        val hangover = 10                       // ~200 ms

        val out = ArrayList<FloatArray>()
        var begin = -1
        var quiet = 0
        for (f in 0 until frameCount) {
            val rms = frameRms[f]
            if (begin < 0) {
                if (rms >= startTh) begin = f
            } else {
                if (rms < stopTh) quiet++ else quiet = 0
                val len = f - begin
                if (quiet >= hangover || len >= maxFrames) {
                    if (len >= minFrames) {
                        val from = begin * fl
                        val to = min(f * fl, samples.size)
                        out += samples.copyOfRange(from, to)
                    }
                    begin = -1
                    quiet = 0
                }
            }
        }
        // Oxirgi ochiq bo'lak (fayl nutq bilan tugagan bo'lsa).
        if (begin >= 0) {
            val len = frameCount - begin
            if (len >= minFrames) {
                val to = min((begin + maxFrames) * fl, samples.size)
                out += samples.copyOfRange(begin * fl, to)
            }
        }
        return out
    }
}
