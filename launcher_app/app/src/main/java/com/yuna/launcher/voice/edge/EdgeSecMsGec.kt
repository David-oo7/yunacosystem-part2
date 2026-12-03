package com.yuna.launcher.voice.edge

import java.math.BigDecimal

/**
 * Microsoft Edge TTS xizmatining `Sec-MS-GEC` (v2) tokenini hisoblaydi.
 *
 * Bu token so'rov vaqtni (5 daqiqalik deraja bilan) shifrlashsiz "dalolat"
 * ko'rinishida uzatadi - Microsoft serveri eskirgan/yolg'on tokenli
 * ulanishlarni 403 bilan rad etadi. Algoritm `edge-tts 7.3.1` (Python)
 * kutubxonasidagi `drm.py` MODALLANUSSIY ko'chirmasi:
 *
 *  1. `ticks = floor_to_300s(unix + WIN_EPOCH) * 1e7` (Windows 100ns tiki);
 *  2. matn = `ticks` + TRUSTED_CLIENT_TOKEN (ASCII);
 *  3. maxsus o'zgartirilgan SHA-256 (boshlang'ich holati va 14-sonli
 *     doimiylari standartdan farq qiladi) => 64 belgili `sha256` qismi;
 *  4. CS64 aralashmasi => 16 belgili old qism.
 *
 * To'g'riligi `EdgeSecMsGecTest` OLTIN VEKTORLARI bilan tasdiqlangan -
 * vektorlar shu kompyuterda haqiqiy `edge_tts` kutubxonasidan olingan.
 *
 * FAOLAT: toza Kotlin/JVM (Android'siz) - unit testda bajariladi.
 */
object EdgeSecMsGec {

    const val TRUSTED_CLIENT_TOKEN = "6A5AA1D4EAFF4E9FB37E23D68491D6F4"

    /** edge-tts 7.3.1'dagi Chromium versiyasi - server eski versiyani rad etadi. */
    const val SEC_MS_GEC_VERSION = "2-143.0.3650.75"

    private const val WIN_EPOCH = 11644473600.0 // 1601-01-01 -> 1970-01-01 sekundlari

    /**
     * [unixTimestampSec] uchun token qaytaradi ("<16 hex>-<64 hex>").
     * Testlarda qo'lda vaqt berish mumakin; production [System.currentTimeMillis]/1000.
     */
    fun generate(unixTimestampSec: Double): String {
        var ticks = unixTimestampSec + WIN_EPOCH
        ticks -= ticks % 300.0
        ticks *= 1.0e7
        // Python "{ticks:.0f}" - float aniqligida butun songa aylantiriladi.
        val digits = BigDecimal.valueOf(ticks).toBigInteger().toString()
        val data = (digits + TRUSTED_CLIENT_TOKEN).toByteArray(Charsets.US_ASCII)

        val digest = sha256Custom(data) // 32 bayt
        val (csA, csB) = cs64(data, digest)
        val cs64Hex = leHex(csA) + leHex(csB)
        val shaHex = digest.joinToString("") { "%02X".format(it) }
        return "$cs64Hex-$shaHex"
    }

    fun generateNow(): String = generate(System.currentTimeMillis() / 1000.0)

    // ------------------------------------------------------------------
    // Maxsus SHA-256 (edge_tts/drm.py: _sha256_digest/_sha256_init)
    // ------------------------------------------------------------------

    private const val MASK = 0xFFFFFFFFL

    private fun rotr(x: Long, n: Int): Long =
        ((x ushr n) or (x shl (32 - n))) and MASK

    // Sigma funksiyalari - standart SHA-256 kichik sigma-lari (32-bit).
    private fun sigma0(x: Long): Long = (rotr(x, 7) xor rotr(x, 18) xor (x ushr 3)) and MASK
    private fun sigma1(x: Long): Long = (rotr(x, 17) xor rotr(x, 19) xor (x ushr 10)) and MASK

    // Standart SHA-256 katta sigma-lari (yuqoriga surilishlar 32 bitga siqadi).
    private fun bigSigma0(x: Long): Long = (rotr(x, 2) xor rotr(x, 13) xor rotr(x, 22)) and MASK
    private fun bigSigma1(x: Long): Long = (rotr(x, 6) xor rotr(x, 11) xor rotr(x, 25)) and MASK

    /** Standart SHA-256 K doimiylari (edge-tts ularni o'zgartirmaydi, faqat [14] ni almashtiradi). */
    private val K: List<Long> = longArrayOf(
        0x428A2F98, 0x71374491, 0xB5C0FBCF, 0xE9B5DBA5, 0x3956C25B, 0x59F111F1,
        0x923F82A4, 0xAB1C5ED5, 0xD807AA98, 0x12835B01, 0x243185BE, 0x550C7DC3,
        0x72BE5D74, 0x80DEB1FE, 0x9BDC06A7, 0xC19BF174, 0xE49B69C1, 0xEFBE4786,
        0x0FC19DC6, 0x240CA1CC, 0x2DE92C6F, 0x4A7484AA, 0x5CB0A9DC, 0x76F988DA,
        0x983E5152, 0xA831C66D, 0xB00327C8, 0xBF597FC7, 0xC6E00BF3, 0xD5A79147,
        0x06CA6351, 0x14292967, 0x27B70A85, 0x2E1B2138, 0x4D2C6DFC, 0x53380D13,
        0x650A7354, 0x766A0ABB, 0x81C2C92E, 0x92722C85, 0xA2BFE8A1, 0xA81A664B,
        0xC24B8B70, 0xC76C51A3, 0xD192E819, 0xD6990624, 0xF40E3585, 0x106AA070,
        0x19A4C116, 0x1E376C08, 0x2748774C, 0x34B0BCB5, 0x391C0CB3, 0x4ED8AA4A,
        0x5B9CCA4F, 0x682E6FF3, 0x748F82EE, 0x78A5636F, 0x84C87814, 0x8CC70208,
        0x90BEFFFA, 0xA4506CEB, 0xBEF9A3F7, 0xC67178F2,
    ).map { it and MASK }

    private const val K_ADJUSTMENT = 0xC9DC06A7L
    private const val SIGMA0_ADJUSTMENT = 0x059C0B80L
    private const val SIGMA1_ADJUSTMENT = 0x000B92C0L

    /** [K] jadvalining 14-qiymati maxsus songa almashtirilgan holati. */
    private val kBlock = K.toMutableList().also { it[14] = K_ADJUSTMENT }

    /** edge-tts'dagi _SHA256_SCHEDULE (14 ta maxsus so'z). */
    private val SCHEDULE: List<Long> = longArrayOf(
        0xEB24BF9E, 0x1558691F, 0xA0C09EE2, 0x0CFA32BA, 0xA622EE8C, 0xD1DD9491,
        0xC0DD25A0, 0xF9E70AB6, 0xF0C31573, 0x7058CE4E, 0x7188E606, 0x00E5AB33,
        0xD258B060, 0x72766564,
    ).map { it and MASK }

    /** edge-tts'dagi _SHA256_STATE - o'zgartirilgan boshlang'ich holat. */
    private val CUSTOM_STATE: LongArray = longArrayOf(
        0xFD9FBEA2, 0x91243CE7, 0xBE499094, 0xCD2E1E0A,
        0x6C006F49, 0x04BD35AB, 0xFEB0A7E4, 0x03EFFBD2,
    )

    /** Standart SHA-256 H0 (edge-tts natijani shunga qo'shib chiqaradi). */
    private val INITIAL: LongArray = longArrayOf(
        0x6A09E667, 0xBB67AE85, 0x3C6EF372, 0xA54FF53A,
        0x510E527F, 0x9B05688C, 0x1F83D9AB, 0x5BE0CD19,
    )

    /** 64 davriy SHA-256 aylanasi (edge-tts'ning "unrolled" versiyasi bilan teng). */
    private fun rounds(state: LongArray, words: LongArray, firstRound: Int, constants: List<Long>): LongArray {
        var a = state[0]
        var b = state[1]
        var c = state[2]
        var d = state[3]
        var e = state[4]
        var f = state[5]
        var g = state[6]
        var h = state[7]
        for (i in firstRound until 64) {
            val t1 = (h + bigSigma1(e) + (g xor (e and (f xor g))) + constants[i] + words[i]) and MASK
            val t2 = (bigSigma0(a) + ((a and b) or (c and (a or b)))) and MASK
            d = (d + t1) and MASK
            val na = (t1 + t2) and MASK
            h = g; g = f; f = e; e = d; d = c; c = b; b = a; a = na
        }
        return longArrayOf(a, b, c, d, e, f, g, h)
    }

    private fun expandSchedule(words: LongArray, firstWord: Int = 16) {
        for (i in firstWord until 64) {
            words[i] = (sigma1(words[i - 2]) + words[i - 7] + sigma0(words[i - 15]) + words[i - 16]) and MASK
        }
    }

    private fun be(b: ByteArray, off: Int, len: Int): Long {
        var v = 0L
        for (i in 0 until len) v = (v shl 8) or (b[off + i].toLong() and 0xFF)
        return v and MASK
    }

    private fun le(b: ByteArray, off: Int): Long =
        (b[off].toLong() and 0xFF) or
            ((b[off + 1].toLong() and 0xFF) shl 8) or
            ((b[off + 2].toLong() and 0xFF) shl 16) or
            ((b[off + 3].toLong() and 0xFF) shl 24)

    /** edge-tts `_sha256_init`: birinchi 7 bayt uchun maxsus holat. */
    private fun sha256Init(d: ByteArray): LongArray {
        val w = LongArray(64)
        w[14] = be(d, 0, 3) // 3 baytli katta-endian so'z
        w[15] = be(d, 3, 4) // 4 baytli katta-endian so'z
        for (index in 16..29) {
            var value = SCHEDULE[index - 16]
            if (index - 2 >= 14) {
                val s = sigma1(w[index - 2])
                value += if (index == 16) (s xor SIGMA1_ADJUSTMENT) else s
            }
            if (index - 7 >= 14) value += w[index - 7]
            if (index - 15 >= 14) {
                val s = sigma0(w[index - 15])
                value += if (index == 29) (s xor SIGMA0_ADJUSTMENT) else s
            }
            w[index] = value and MASK
        }
        w[30] = (sigma1(w[28]) + w[23] + sigma0(w[15]) + w[14] + K_ADJUSTMENT - K[14]) and MASK
        expandSchedule(w, 31)
        val working = rounds(CUSTOM_STATE, w, 14, kBlock)
        return LongArray(8) { (INITIAL[it] + working[it]) and MASK }
    }

    /** edge-tts `_sha256_digest`: qadamlash uzunligi/80 bayti standart EMAS. */
    private fun sha256Custom(data: ByteArray): ByteArray {
        require(data.size >= 7) { "Token salt kamida 7 bayt bo'lishi kerak" }
        val length = 57 + data.size
        val body = data.copyOfRange(7, data.size)
        val pad = Math.floorMod(55 - length, 64)
        val tail = ByteArray(8)
        var bits = length.toLong() * 8
        for (i in 7 downTo 0) { tail[i] = (bits and 0xFF).toByte(); bits = bits ushr 8 }
        val padded = body + byteArrayOf(0x80.toByte()) + ByteArray(pad) + tail

        var state = sha256Init(data.copyOfRange(0, 7))
        var off = 0
        while (off < padded.size) {
            // Har 64 baytli blok = 16 katta-endian so'z, qolgan 48 tasi kengaytiriladi.
            val w = LongArray(64)
            for (j in 0 until 16) w[j] = be(padded, off + j * 4, 4)
            expandSchedule(w, 16)
            val working = rounds(state, w, 0, K)
            state = LongArray(8) { (state[it] + working[it]) and MASK }
            off += 64
        }
        val out = ByteArray(32)
        state.forEachIndexed { i, v ->
            out[i * 4] = (v ushr 24).toByte()
            out[i * 4 + 1] = (v ushr 16).toByte()
            out[i * 4 + 2] = (v ushr 8).toByte()
            out[i * 4 + 3] = v.toByte()
        }
        return out
    }

    // ------------------------------------------------------------------
    // CS64 aralashmasi (edge-tts `_cs64_digest`)
    // ------------------------------------------------------------------

    private val CS64_COEFFICIENTS = arrayOf(
        longArrayOf(0xE82E91B1, 0xB32700D0), longArrayOf(0x44DE24C6, 0x88DFF51D),
        longArrayOf(0x3BEB65BC, 0x29514038), longArrayOf(0xC89C5933, 0xB328CBDF),
        longArrayOf(0x8D1EC211, 0xD405B4D5), longArrayOf(0x314EF5D5, 0x26E55F3C),
        longArrayOf(0xE92491B1, 0x607801C6), longArrayOf(0xF0A5B9D5, 0x82B2C1FB),
        longArrayOf(0x06064CF3, 0xFA51A3DA), longArrayOf(0xDA79FA60, 0x207CC464),
        longArrayOf(0xBED20560, 0x3C3C74F3), longArrayOf(0x89F9C9F8, 0xD2D14B61),
        longArrayOf(0x35FA38C6, 0xBB04A2C1), longArrayOf(0xCB49E3C6, 0xC5626167),
    ).map { row -> (row[0] and MASK) to (row[1] and MASK) }

    private const val CS64_FACTOR = 0x82893933L
    private const val CS64_ADJUSTMENT0 = 0xF2F90B1AL
    private const val CS64_ADJUSTMENT1 = 0x0B1A0000L

    private fun rol16(value: Long): Long = ((value shl 16) or (value ushr 16)) and MASK

    /** 4 baytli kich-endian so'zlar; soni juft bo'lishi uchun 0 qo'shiladi. */
    private fun wordsLe4Even(data: ByteArray): List<Long> {
        val pad = (4 - data.size % 4) % 4
        val padded = data + ByteArray(pad)
        val words = ArrayList<Long>(padded.size / 4 + 1)
        var off = 0
        while (off < padded.size) {
            words += le(padded, off)
            off += 4
        }
        if (words.size % 2 != 0) words += 0L
        return words
    }

    private fun cs64(data: ByteArray, digest: ByteArray): Pair<Long, Long> {
        val keyA = le(digest, 0) or 1L
        val keyB = le(digest, 4) or 1L
        val factors = longArrayOf(
            (keyA * CS64_FACTOR) and MASK,
            (keyB * CS64_FACTOR) and MASK,
        )
        val terms = ArrayList<Long>()
        val offsets = ArrayList<Long>()
        CS64_COEFFICIENTS.forEachIndexed { index, (coefficient, offset) ->
            terms += (coefficient * factors[index % 2]) and MASK
            offsets += offset
        }
        wordsLe4Even(byteArrayOf(0) + data).forEachIndexed { index, word ->
            var term = word * (if (index % 2 == 0) keyA else keyB)
            var offset = rol16(word) * (if (index % 2 == 0) 0xEF0569FBL else 0xC31713DBL)
            if (index == 0) {
                term += CS64_ADJUSTMENT0 * factors[0]
                offset += CS64_ADJUSTMENT1
            }
            terms += term and MASK
            offsets += offset and MASK
        }
        var swapAcc = 0L
        var swapLast = 0L
        var state = 0L
        var acc = 0L
        var i = 0
        while (i < terms.size) {
            val x = terms[i]
            val y = terms[i + 1]
            var t = rol16((offsets[i] + x) and MASK)
            var q = (t * 0x76F50F34L) and MASK
            swapAcc = (swapAcc + ((rol16(q) * 0xC3EFEA97L + q) and MASK)) and MASK
            t = rol16((offsets[i + 1] + y) and MASK)
            q = (t * 0x1881CE3CL) and MASK
            swapLast = ((rol16(q) * 0x35BD1EC9L + q) and MASK)
            swapAcc = (swapAcc + swapLast) and MASK

            state = (state * keyA + x) and MASK
            state = (rol16(state) * 0xCF98B111L) and MASK
            state = (rol16(state) * 0x87085B9FL) and MASK
            state = (rol16(state) * 0x12CEB96DL) and MASK
            state = (rol16(state) * 0x257E1D83L) and MASK
            acc += state
            t = (state * keyB + y) and MASK
            t = (rol16(t) * 0xA27416F5L) and MASK
            t = (rol16(t) * 0xD38396FFL) and MASK
            state = (rol16((rol16(t) * 0x7C932B89L) and MASK) * 0xBFA49F69L) and MASK
            acc = (acc + state) and MASK
            i += 2
        }
        return (swapLast xor state) to (swapAcc xor acc)
    }

    private fun leHex(value: Long): String {
        val b = ByteArray(4)
        for (i in 0..3) b[i] = ((value ushr (8 * i)) and 0xFF).toByte()
        return b.joinToString("") { "%02X".format(it) }
    }
}
