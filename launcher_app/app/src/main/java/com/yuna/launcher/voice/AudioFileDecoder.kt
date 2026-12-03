package com.yuna.launcher.voice

import android.content.Context
import android.media.MediaCodec
import android.media.MediaExtractor
import android.media.MediaFormat
import android.net.Uri
import android.util.Log
import java.nio.ByteOrder

/**
 * FAYLDAN OVOZ O'QISH (`.ogg`/`.mp3`/`.m4a`...) - MediaExtractor + MediaCodec.
 * Natija: 16 kHz mono [-1..1] float PCM, ya'ni [WavReader.Pcm] bilan bir xil
 * shaklda - shundan keyin [AudioDsp] va [WakeFeatures] zanjiri mikrofondan
 * kelgan yozuv bilan AYNI XIL ishlaydi.
 *
 * Cheklov (halol): dekodlagich PCM16 chiqishini kutadi. Android'ning o'zi
 * o'rnatilgan decoder'lari (vorbis/mp3/aac/opus) shunday chiqaradi; 24/32-bit
 * manba uchun ham 16-bit'ga tushiradi. Agar qurilma boshqa format bersa -
 * null qaytadi va UI "fayl o'qilmadi" deydi (taxmin qilib noto'g'ri profil
 * YASAMAYMIZ).
 */
object AudioFileDecoder {

    private const val TAG = "YunaAudioDecode"
    private const val TIMEOUT_US = 10_000L

    /** Profil uchun 60 s'dan uzun fayl o'qilmaydi (xotira/urg'u cheki). */
    private const val MAX_SECONDS = 60

    /** BUTUN dekodlashga maksimal sarflangan vaqt (ilova qotib qolmasligi uchun). */
    private const val WALL_CLOCK_MS = 30_000L

    fun decodePcm(context: Context, uri: Uri): WavReader.Pcm? {
        val extractor = MediaExtractor()
        val decoded = runCatching {
            extractor.setDataSource(context, uri, null)
            val track = (0 until extractor.trackCount).firstOrNull { i ->
                runCatching { extractor.getTrackFormat(i).getString(MediaFormat.KEY_MIME) }
                    .getOrNull()?.startsWith("audio/") == true
            } ?: return@runCatching null
            extractor.selectTrack(track)
            val format = extractor.getTrackFormat(track)
            val mime = format.getString(MediaFormat.KEY_MIME) ?: return@runCatching null
            var channels = format.integerOr(MediaFormat.KEY_CHANNEL_COUNT, 1)
            val inRate = format.integerOr(MediaFormat.KEY_SAMPLE_RATE, Voiceprint.TARGET_RATE)

            val codec = MediaCodec.createDecoderByType(mime)
            codec.configure(format, null, null, 0)
            codec.start()
            try {
                val pcm = ArrayList<Short>(inRate * 4)
                val info = MediaCodec.BufferInfo()
                val startedAt = System.currentTimeMillis()
                var inputDone = false
                var eos = false
                while (!eos) {
                    if (System.currentTimeMillis() - startedAt > WALL_CLOCK_MS) break
                    if (pcm.size > inRate * MAX_SECONDS) break
                    if (!inputDone) {
                        val inIndex = codec.dequeueInputBuffer(TIMEOUT_US)
                        if (inIndex >= 0) {
                            val buffer = codec.getInputBuffer(inIndex) ?: return@runCatching null
                            val size = extractor.readSampleData(buffer, 0)
                            if (size < 0) {
                                codec.queueInputBuffer(
                                    inIndex, 0, 0, 0L, MediaCodec.BUFFER_FLAG_END_OF_STREAM,
                                )
                                inputDone = true
                            } else {
                                codec.queueInputBuffer(inIndex, 0, size, extractor.sampleTime, 0)
                                extractor.advance()
                            }
                        }
                    }
                    when (val outIndex = codec.dequeueOutputBuffer(info, TIMEOUT_US)) {
                        MediaCodec.INFO_OUTPUT_FORMAT_CHANGED -> {
                            val out = codec.outputFormat
                            channels = out.integerOr(MediaFormat.KEY_CHANNEL_COUNT, channels)
                        }
                        else -> if (outIndex >= 0) {
                            val buffer = codec.getOutputBuffer(outIndex)
                            if (buffer != null && info.size > 0 &&
                                info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG == 0
                            ) {
                                appendSamples(buffer, info, channels, pcm)
                            }
                            codec.releaseOutputBuffer(outIndex, false)
                            if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) eos = true
                        }
                    }
                }
                if (pcm.isEmpty()) return@runCatching null
                val float = FloatArray(pcm.size) { i -> pcm[i] / 32768f }
                val samples = if (inRate == Voiceprint.TARGET_RATE) float
                else Voiceprint.resample(float, inRate, Voiceprint.TARGET_RATE)
                WavReader.Pcm(samples, Voiceprint.TARGET_RATE)
            } finally {
                runCatching { codec.stop() }
                runCatching { codec.release() }
            }
        }.onFailure { Log.w(TAG, "Fayl dekodi muvaffiqiyatsiz: $uri", it) }.getOrNull()
        runCatching { extractor.release() }
        return decoded
    }

    /**
     * ByteBuffer'dan absolyut o'qish ([ByteBuffer.get.Int,index]) - MediaCodec
     * bufferlari odatda direct, shu sababli .array() null beradi. Kanallar
     * bo'yicha o'rtacha olib mono'ga keltiramiz (stereo "Yuna" ham bir xil signal).
     */
    private fun appendSamples(
        buffer: java.nio.ByteBuffer,
        info: MediaCodec.BufferInfo,
        channels: Int,
        out: ArrayList<Short>,
    ) {
        val little = ByteOrder.nativeOrder() == java.nio.ByteOrder.LITTLE_ENDIAN
        val frames = info.size / (2 * channels).coerceAtLeast(1)
        var at = info.offset
        for (f in 0 until frames) {
            var acc = 0
            for (c in 0 until channels) {
                if (at + 1 >= buffer.limit()) break
                val lo = buffer.get(at).toInt() and 0xFF
                val hi = buffer.get(at + 1).toInt()
                acc += (if (little) (lo or (hi shl 8)) else (hi or (lo shl 8))).toShort().toInt()
                at += 2
            }
            out.add((acc / channels).toShort())
        }
    }

    private fun MediaFormat.integerOr(key: String, fallback: Int): Int =
        runCatching { if (containsKey(key)) getInteger(key) else fallback }.getOrDefault(fallback)
}
