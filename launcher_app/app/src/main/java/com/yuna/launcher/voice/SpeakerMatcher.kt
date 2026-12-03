package com.yuna.launcher.voice

import kotlin.math.sqrt

/**
 * Speaker-solishtiruvchi - uch xil o'lchovni aralashtiradi:
 *
 *  1) [globalScore] - butun 192 o'lchamli vektorning kosinusi (tez, lekin
 *     qisqa "Yu-na"da tebranadi: bir xil ovoz 0.50-0.78 oralig'ida chiqdi).
 *  2) [templateScore] - namunalar o'rtacha (template) vektori bilan kosinus.
 *     O'rtacha olish tasodifiy shovqinni bosadi - barqarorroq.
 *  3) [frameScore] - kadr-kadr qiyos (+-window siljitish bilan). Bu
 *     talaffuz/tezlik farqlariga chidamli va speaker uchun eng xos.
 *
 * Og'irliklar [WakeMatcherCalibrationTest]da haqiqiy ovoz + begona ovozlarda
 * tanlangan (nazariy taxmin emas).
 */
object SpeakerMatcher {

    /**
     * Kalibrlashdan olingan og'irliklar (WakeMatcherCalibrationTest:
     * eganing eng yamoni 0.676, begonalarning eng yaxshisi 0.682):
     * global 0.25 + template 0.35 + kadr 0.40.
     */
    val WEIGHTS = Weights(0.25, 0.35, 0.40)

    data class Scores(val global: Double, val template: Double, val frame: Double) {
        fun combine(w: Weights = WEIGHTS) = w.global * global + w.template * template + w.frame * frame

        /**
         * Kadr ma'lumoti yo'q (eski profil) holat: og'irliklar global+template
         * bo'yicha qayta normallanadi - aks holda hisob sun'iy pasayib,
         * egani o'z ovozi bilan tanolmas edi.
         */
        fun combineNoFrames(w: Weights = WEIGHTS): Double {
            val rest = w.global + w.template
            return if (rest <= 0.0) 0.0 else (w.global * global + w.template * template) / rest
        }
    }

    data class Weights(val global: Double, val template: Double, val frame: Double) {
        val sum get() = global + template + frame
    }

    /**
     * Yangi bo'lakni profil namunalariga qiyoslab, har bir namuna uchun
     * umumiy hisob qaytaradi ([combined] - [WEIGHTS] aralashtirilgan).
     * @param framesFlat - [Voiceprint.NORM_FRAMES]*[Voiceprint.COEFFS] yassi kadr matritsasi.
     */
    fun combinedScores(
        embed: FloatArray,
        framesFlat: FloatArray,
        pool: List<WakeSample>,
    ): List<Double> {
        if (pool.isEmpty()) return emptyList()
        val tmpl = template(pool.map { it.embed })
        val templateScore = Voiceprint.similarity(embed, tmpl)
        val targetFrames = framesOf(framesFlat)
        return pool.map { sample -> scoreOf(embed, targetFrames, sample, templateScore) }
    }

    /**
     * Bitta namunaga qarshi combined hisob. [targetFrames] bo'lmasa yoki
     * namunada kadrlar bo'lmasa (eski v1 fayl) - [Scores.combineNoFrames].
     */
    fun scoreOf(
        embed: FloatArray,
        targetFrames: Array<FloatArray>?,
        sample: WakeSample,
        templateScore: Double = Voiceprint.similarity(embed, sample.embed),
    ): Double {
        val global = Voiceprint.similarity(embed, sample.embed)
        val sampleFrames = framesOf(sample.frames)
        val s = Scores(
            global = global,
            template = templateScore,
            frame = if (targetFrames != null && sampleFrames != null) frameScore(targetFrames, sampleFrames) else 0.0,
        )
        return if (targetFrames != null && sampleFrames != null) s.combine() else s.combineNoFrames()
    }

    /** Yassi kadrlarni matritsaga; o'lcham mos emas yoki hammasi nol - null. */
    fun framesOf(flat: FloatArray): Array<FloatArray>? {
        if (flat.size != WakePrintCodec.FRAME_DIM) return null
        var energy = 0f
        for (x in flat) energy += x * x
        if (energy <= 1e-12f) return null
        return Array(Voiceprint.NORM_FRAMES) { t ->
            FloatArray(Voiceprint.COEFFS) { c -> flat[t * Voiceprint.COEFFS + c] }
        }
    }

    /** 16x12 kadr matritsasini yassi massifga. */
    fun flatten(frames: Array<FloatArray>): FloatArray {
        val out = FloatArray(Voiceprint.NORM_FRAMES * Voiceprint.COEFFS)
        for (t in frames.indices) for (c in 0 until Voiceprint.COEFFS) {
            out[t * Voiceprint.COEFFS + c] = frames[t][c]
        }
        return out
    }

    /** Nomunalar o'rtacha vektori (L2-normalallashtirilgan). */
    fun template(samples: List<FloatArray>): FloatArray {
        if (samples.isEmpty()) return FloatArray(Voiceprint.EMBED_DIM)
        val out = FloatArray(Voiceprint.EMBED_DIM)
        samples.forEach { vec -> for (i in out.indices) out[i] += vec[i] }
        val norm = l2(out)
        if (norm > 1e-9) for (i in out.indices) out[i] = (out[i] / norm).toFloat()
        return out
    }

    /**
     * Ikkala tomondan ham eng yaxshi mos keluvchi kadr o'rtacha kosinusi.
     * Har kadr avval 12 koeffitsienti bo'yicha markazlashtiriladi va
     * uzunligi 1 ga keltiriladi - shunda balandlik/energy farqi ta'sirsiz.
     */
    fun frameScore(a: Array<FloatArray>, b: Array<FloatArray>, window: Int = 4): Double {
        if (a.isEmpty() || b.isEmpty()) return 0.0
        val na = a.map(::shapeFrame)
        val nb = b.map(::shapeFrame)
        val ab = averageBest(na, nb, window)
        val ba = averageBest(nb, na, window)
        return minOf(ab, ba)
    }

    private fun averageBest(from: List<FloatArray>, to: List<FloatArray>, window: Int): Double {
        var sum = 0.0
        val spread = window.coerceIn(0, to.size - 1)
        for (i in from.indices) {
            // Ikkinchi tomondagi mos kadr: nisbiy pozitsiya + siljitish oynasi.
            val centre = (i.toDouble() * (to.size - 1) / (from.size - 1).coerceAtLeast(1)).toInt()
            val lo = (centre - spread).coerceIn(0, to.size - 1)
            val hi = (centre + spread).coerceIn(0, to.size - 1)
            var best = -1.0
            for (j in lo..hi) {
                val s = dot(from[i], to[j])
                if (s > best) best = s
            }
            sum += best.coerceIn(0.0, 1.0)
        }
        return sum / from.size
    }

    /** Kadr vektorini "shakl"ga keltiradi: markaz + L2. */
    private fun shapeFrame(v: FloatArray): FloatArray {
        var mean = 0.0
        for (x in v) mean += x
        mean /= v.size
        var sq = 0.0
        val centred = DoubleArray(v.size) { i ->
            val d = v[i] - mean
            sq += d * d
            d
        }
        val norm = sqrt(sq).coerceAtLeast(1e-9)
        return FloatArray(v.size) { (centred[it] / norm).toFloat() }
    }

    private fun dot(a: FloatArray, b: FloatArray): Double {
        var sum = 0.0
        for (i in a.indices) sum += a[i] * b[i]
        return sum
    }

    private fun l2(v: FloatArray): Double {
        var sum = 0.0
        for (x in v) sum += x.toDouble() * x
        return sqrt(sum)
    }
}
