package com.yuna.launcher.voice

import java.io.ByteArrayOutputStream
import java.io.DataInputStream
import java.io.DataOutputStream

/**
 * Ovoz profilining tashiladigan fayli (SOFT Kotlin - JVM testlarda ham
 * o'qiladi/yoziladi). Har namuna ikki qismdan iborat: 192 o'lchamli vektor
 * + 16x12 kadr matritsasi (kadr-kadr qiyos uchun).
 *
 *   featureVersion = 1 -> denoise yo'q (eski namuna),
 *   featureVersion = 2 -> removeDc + denoise + MFCC.
 *
 * Bu muhim: tirik tinglagich namunalarni SHU profil bayrog'iga qarab
 * ishlaydi, aks holda eski/yangi vektorlar solishtirib bo'lmay qolardi.
 */
data class WakeSample(val embed: FloatArray, val frames: FloatArray)

data class WakeProfile(
    val samples: List<WakeSample>,
    val threshold: Double,
    val featureVersion: Int,
    val denoise: Boolean,
) {
    val isEmpty: Boolean get() = samples.isEmpty()
    val count: Int get() = samples.size
    val embeds: List<FloatArray> get() = samples.map { it.embed }

    /** Kadrlari yo'q (eski) profil - unda kadr hisobi ishlamaydi. */
    val hasFrames: Boolean get() = samples.any { it.frames.isNotEmpty() }
}

object WakePrintCodec {

    const val MAGIC = 0x59574B33 // "YWK3" - namuna + kadr + bo'saga
    const val LEGACY_MAGIC = 0x59574B31 // "YWK1" - kadrsiz, denoise'siz eski fayl
    const val FEATURE_DENOISE = 2
    const val FEATURE_PLAIN = 1
    const val DEFAULT_THRESHOLD = 0.70
    const val FRAME_DIM = Voiceprint.NORM_FRAMES * Voiceprint.COEFFS

    fun encode(profile: WakeProfile): ByteArray {
        val buf = ByteArrayOutputStream()
        DataOutputStream(buf).use { out ->
            out.writeInt(MAGIC)
            out.writeInt(profile.samples.size)
            out.writeInt(Voiceprint.EMBED_DIM)
            out.writeInt(FRAME_DIM)
            out.writeInt(profile.featureVersion)
            out.writeInt(if (profile.denoise) 1 else 0)
            out.writeDouble(profile.threshold)
            profile.samples.forEach { s ->
                s.embed.forEach { out.writeFloat(it) }
                // Kadrlari yo'q (eski) namuna: nol bilan to'ldiriladi - o'qish
                // joyida [SpeakerMatcher.framesOf] buni "yo'q" deb taniydi.
                if (s.frames.size == FRAME_DIM) s.frames.forEach { out.writeFloat(it) }
                else repeat(FRAME_DIM) { out.writeFloat(0f) }
            }
        }
        return buf.toByteArray()
    }

    /** Fayl buzilgan/tanish bo'lmasa - bo'sh profil (ilova ishonchli holatda qoladi). */
    fun decode(bytes: ByteArray): WakeProfile = runCatching {
        DataInputStream(bytes.inputStream()).use { input ->
            when (val magic = input.readInt()) {
                MAGIC -> {
                    val count = input.readInt()
                    val dim = input.readInt()
                    val frameDim = input.readInt()
                    val feature = input.readInt()
                    val denoise = input.readInt() == 1
                    val threshold = input.readDouble()
                    val dimsOk = dim == Voiceprint.EMBED_DIM && frameDim == FRAME_DIM
                    if (!dimsOk || count < 0 || count > 64) {
                        return@use WakeProfile(emptyList(), DEFAULT_THRESHOLD, feature, denoise)
                    }
                    val samples = List(count) {
                        val embed = FloatArray(dim) { input.readFloat() }
                        val frames = FloatArray(frameDim) { input.readFloat() }
                        WakeSample(embed, if (frames.any { it != 0f }) frames else FloatArray(0))
                    }
                    WakeProfile(samples, threshold, feature, denoise)
                }
                LEGACY_MAGIC -> {
                    // Eski format: faqat vektorlar (kadr yo'q), bo'sag 0.70.
                    val count = input.readInt()
                    val dim = input.readInt()
                    if (dim != Voiceprint.EMBED_DIM || count < 0 || count > 64) return@use emptyProfile()
                    val samples = List(count) {
                        WakeSample(
                            embed = FloatArray(dim) { input.readFloat() },
                            frames = FloatArray(0),
                        )
                    }
                    WakeProfile(samples, DEFAULT_THRESHOLD, FEATURE_PLAIN, false)
                }
                else -> return@use emptyProfile()
            }
        }
    }.getOrDefault(emptyProfile())

    private fun emptyProfile() = WakeProfile(emptyList(), DEFAULT_THRESHOLD, FEATURE_PLAIN, false)
}

/**
 * Shaxsiy bo'saga - "faqat mening ovozim" talabi shu yerda bajariladi.
 * Foydalanuvchining O'Z namunalari orasidagi eng past combined hisobga
 * +0.04 zaxira qo'shiladi; kalibrlashda o'lchangan begona shifti
 * ([impostorCeiling]) berilsa, undan ham kamida +0.03 yuqori bo'ladi.
 * Natija 0.70 (foydalanuvchi talabi) bilan 0.90 oralig'iga qisqartiriladi.
 */
object WakeCalibration {

    /** Har bir namunani qolganlariga qiyoslab combined hisoblari. */
    fun selfScores(samples: List<WakeSample>): List<Double> {
        if (samples.size < 2) return emptyList()
        return samples.map { target ->
            val rest = samples.filter { it !== target }
            SpeakerMatcher.combinedScores(target.embed, target.frames, rest).max()
        }
    }

    fun threshold(samples: List<WakeSample>, impostorCeiling: Double? = null): Double {
        val fromOwner = selfScores(samples).minOrNull()?.plus(0.04) ?: 0.0
        val fromImpostor = impostorCeiling?.plus(0.03) ?: 0.0
        return maxOf(WakePrintCodec.DEFAULT_THRESHOLD, fromOwner, fromImpostor).coerceIn(0.70, 0.90)
    }

    /** Juftliklar o'rtacha kosinusi (UI'da ko'rsatish uchun qo'shimcha). */
    fun pairwise(embeds: List<FloatArray>): List<Double> {
        val out = ArrayList<Double>()
        for (i in embeds.indices) for (j in i + 1 until embeds.size) {
            out += Voiceprint.similarity(embeds[i], embeds[j])
        }
        return out
    }

    /** "Shubhali" zona quyi chegarasi: bu oralikdagi moslik qayta tekshiruvni talab qiladi. */
    fun grayLow(threshold: Double) = (threshold - 0.05).coerceAtLeast(0.55)
}

/**
 * Namuna olish quvuri - TINGLAGICH, YOZISH va FAYLDAN YUKLASH bir xil
 * zanjirdan o'tishi kerak, shunda o'xshashlik ma'noga ega bo'ladi.
 */
object WakeFeatures {

    fun embed(pcm: FloatArray, rate: Int, denoise: Boolean): FloatArray {
        val cleaned = if (denoise) AudioDsp.denoise(AudioDsp.removeDc(pcm)) else pcm
        return Voiceprint.embed(cleaned, rate)
    }

    /**
     * Profil namunasini yasaydi (vektor + kadrlar). [WakeSample.frames] bo'lmasa
     * (signal juda qisqa) - null qaytadi, bunday bo'lak saqlanmaydi.
     */
    fun sample(pcm: FloatArray, rate: Int, denoise: Boolean): WakeSample? {
        val cleaned = if (denoise) AudioDsp.denoise(AudioDsp.removeDc(pcm)) else pcm
        val frames = Voiceprint.framesNormalized(cleaned, rate) ?: return null
        return WakeSample(Voiceprint.embed(cleaned, rate), SpeakerMatcher.flatten(frames))
    }

    /** Profil bayrog'ini qaytadan hisoblash uchun yordamchi. */
    fun normaliseRate(pcm: FloatArray, rate: Int): FloatArray =
        if (rate == Voiceprint.TARGET_RATE) pcm else Voiceprint.resample(pcm, rate, Voiceprint.TARGET_RATE)
}

/**
 * WAV (PCM16 / format-extensible) o'quvchi - sof Kotlin, testlarda va
 * "fayldan yuklash" funksiyasida ishlatiladi. MP3/OGG uchun Android'da
 * [AndroidAudioDecoder] kerak bo'ladi (MediaCodec).
 */
object WavReader {

    data class Pcm(val samples: FloatArray, val sampleRate: Int)

    fun read(bytes: ByteArray): Pcm? = runCatching {
        if (bytes.size < 44) return null
        if (String(bytes, 0, 4, Charsets.ISO_8859_1) != "RIFF") return null
        if (String(bytes, 8, 4, Charsets.ISO_8859_1) != "WAVE") return null
        val cur = Cursor(bytes)
        cur.pos = 12
        var rate = 16_000
        var channels = 1
        var bits = 16
        var format = 1
        var dataStart = -1
        var dataLen = 0
        while (cur.pos + 8 <= bytes.size) {
            val id = String(bytes, cur.pos, 4, Charsets.ISO_8859_1)
            cur.pos += 4
            val size = cur.u32()
            when (id) {
                "fmt " -> {
                    format = cur.u16()
                    channels = cur.u16()
                    rate = cur.u32()
                    cur.pos += 4 // byteRate
                    cur.pos += 2 // blockAlign
                    bits = cur.u16()
                    cur.pos += (size - 16).coerceAtLeast(0)
                }
                "data" -> {
                    dataStart = cur.pos
                    dataLen = minOf(size, bytes.size - cur.pos)
                    cur.pos += size
                }
                else -> cur.pos += size
            }
        }
        if (dataStart < 0 || bits != 16 || channels <= 0) return null
        if (format != 1 && format != 0xFFFE) return null
        val frames = dataLen / 2 / channels
        val out = FloatArray(frames) { i ->
            var acc = 0
            for (c in 0 until channels) acc += cur.i16(dataStart + (i * channels + c) * 2)
            (acc / channels) / 32768f
        }
        Pcm(out, rate)
    }.getOrNull()

    /** WAV chunk'larini o'qish uchun kichik ko'rsatkich. */
    private class Cursor(val b: ByteArray) {
        var pos = 0
        fun u16(): Int = ((b[pos].toInt() and 0xFF) or ((b[pos + 1].toInt() and 0xFF) shl 8)).also { pos += 2 }
        fun u32(): Int = (i32()).also { pos += 4 }
        fun i16(at: Int): Int =
            ((b[at].toInt() and 0xFF) or ((b[at + 1].toInt() and 0xFF) shl 8)).toShort().toInt()
        private fun i32(): Int =
            (b[pos].toInt() and 0xFF) or ((b[pos + 1].toInt() and 0xFF) shl 8) or
                ((b[pos + 2].toInt() and 0xFF) shl 16) or ((b[pos + 3].toInt()) shl 24)
    }
}
