package com.yuna.launcher.voice

/**
 * Ovozni tanish QARORI - kimdir "Yuna" deganda nima bo'lishini belgilaydi.
 *
 * Bu fayl Androidga bog'liq emas: JVM testlarida tekshiriladi.
 *
 * Uch daraja (foydalanuvchi talabi: "ishonchsiz bo'lsa - qayta tekshirish
 * yoki maxsus buyruqlarni bloklash"):
 *   OWNER     - ishonchli moslik, hamma narsa ruxsat etiladi;
 *   UNCERTAIN - "shubhali zona" (grayLow..threshold), qayta tekshiruv so'raladi
 *               va xavfli amallar qo'shimcha tasdiqsiz bajarilmaydi;
 *   REJECT    - begona ovoz, uyg'onish yo'q.
 *
 * KELISHIM (consensus): profilda 3+ namuna bo'lsa, bitta yuqori hisob yetarli
 * emas - kamida 2 namuna bo'sagadan o'tishi kerak. Bu tasodifiy mosliklarni
 * (va qisman replay/taqlid urinishlarini) keskin kamaytiradi.
 */
enum class MatchLevel { OWNER, UNCERTAIN, REJECT, NO_PROFILE }

data class WakeDecision(
    val level: MatchLevel,
    val score: Double,
    val agreement: Int,
    val requiredAgreement: Int,
    val threshold: Double,
    val grayLow: Double,
    /** Haqiqatda nechta namunaga qarshi hisoblangan (log/xabar uchun). */
    val sampleCount: Int,
) {
    /** Qayta tekshiruv kerakmi (shubhali zona, hozircha urinishlar tugagan). */
    val needsRecheck: Boolean get() = level == MatchLevel.UNCERTAIN
    val woke: Boolean get() = level == MatchLevel.OWNER || level == MatchLevel.UNCERTAIN
}

object SpeakerGate {

    /** Profilda shuncha namuna bo'lsa - kelishim talab qilinadi. */
    const val CONSENSUS_SAMPLES = 3

    /** Kelishimda kamida nechta namuna mos kelishi shart. */
    const val CONSENSUS_MIN_MATCH = 2

    /**
     * @param scores har bir profil namunasi uchun combined hisob (bo'sh - profil yo'q).
     * @param grayLow shubhali zona quyi chegarasi ([WakeCalibration.grayLow]).
     */
    fun decide(
        scores: List<Double>,
        threshold: Double,
        grayLow: Double = WakeCalibration.grayLow(threshold),
    ): WakeDecision {
        if (scores.isEmpty()) {
            return WakeDecision(MatchLevel.NO_PROFILE, 0.0, 0, 1, threshold, grayLow, 0)
        }
        val best = scores.max()
        val required = if (scores.size >= CONSENSUS_SAMPLES) CONSENSUS_MIN_MATCH else 1
        val agreement = scores.count { it >= threshold }
        val level = when {
            best >= threshold && agreement >= required -> MatchLevel.OWNER
            best >= grayLow -> MatchLevel.UNCERTAIN
            else -> MatchLevel.REJECT
        }
        return WakeDecision(level, best, agreement, required, threshold, grayLow, scores.size)
    }

    /** Xabarni foydalanuvchi tilida (UI/toast) qaytaradi. */
    fun describe(d: WakeDecision): String = when (d.level) {
        MatchLevel.OWNER -> "Ovoz tanildi: %.0f%% (bo'saga %.0f%%)".format(d.score * 100, d.threshold * 100)
        MatchLevel.UNCERTAIN -> "Ovoz shubhali: %.0f%% - qayta tekshirish kerak".format(d.score * 100)
        MatchLevel.REJECT -> "Ovoz mos kelmadi: %.0f%% (kerakli %.0f%%)".format(d.score * 100, d.threshold * 100)
        MatchLevel.NO_PROFILE -> "Ovoz profili yo'q - avval namuna yozing"
    }
}

/**
 * XAVFLI amallarni saralash - kalit so'z gevristikasi (to'liq NLP emas, bu
 * yerda xavfsizlik siyosati "aniaq tanilmasa = talab qilinmaydi" tamoyiliga
 * qarab ishlaydi: shubha bo'lsa ro'yxatga kiritilgan so'zlarga qarab tekshiriladi).
 *
 * Muhim: ovoz tanish HECH QACHON yagona xavfsizlik vositasi emas - bu ro'yxatdagi
 * amallar OWNER holatida ham biometrik/PIN so'rashi mumkin ([SensitivePolicy.enforce]).
 */
object SensitivePolicy {

    /** O'zbek/rus/ingliz kalit so'zlari - ma'lumot o'chirish, tizim, to'lov, sozlamani buzish. */
    private val KEYS = listOf(
        "o'chir", "uchir", "delete", "ustidan yoz", "format", "tozalab tashla", "sbroshit",
        "blok", "razblochka", "reset", "tiklash", "qayta o'rnat", "uninstall", "o'rnatish",
        "to'lov", "haq to'la", "pultka", "xarid qil", "sim kart", "ekran qulfl",
        "parol", "pin kods", "biometrik", "ovoz profilini o'chir", "namunalarni o'chir",
        "uyg'otishni o'chir", "sozlamalarni o'chir", "barcha ma'lumot",
    )

    fun isSensitive(raw: String): Boolean {
        val text = raw.lowercase().replace('’', '\'')
        return KEYS.any { text.contains(it) }
    }

    /**
     * Qo'shimcha tasdiq kerakmi?
     * @param enforce foydalanuvchi sozlamasi (xavfli amallar doim tasdiq so'rasinmi).
     * @param level oxirgi ovoz tekshiruvi darajasi.
     * @param deviceVerified yaqinda biometrik/PIN tasdiqlanganmi.
     */
    fun requiresAuth(sensitive: Boolean, level: MatchLevel, enforce: Boolean, deviceVerified: Boolean): Boolean {
        if (!sensitive) return false
        if (deviceVerified) return false
        // Xavfli amal: ovoz ishonchli tanilgan bo'lsa ham, enforce yoqilgan bo'lsa
        // baribir tasdiq so'raymiz (ovoz taqlid/replay xavfi).
        return enforce || level != MatchLevel.OWNER
    }
}

/**
 * Joriy "kim gapirayapti" holati - fon tinglagichi yozadi, suhbat/buyruq
 * ijrochi shu yerdan o'qiydi. Jarayon o'lsa boshlang'ich holatga qaytadi
 * (xavfsiz tomon: NO_PROFILE - ya'ni tasdiq so'raladi).
 */
object SpeakerSession {

    @Volatile var level: MatchLevel = MatchLevel.NO_PROFILE
        private set
    @Volatile var score: Double = 0.0
        private set
    @Volatile var verifiedAt: Long = 0L
        private set

    /**
     * Qurilma qulfi (biometrik/PIN) tasdiqlanganmi. Yangi ovoz hodisasi
     * kelganda bu belgi tozalanadi - tasdiq OLDINGI amalga tegishli edi.
     */
    @Volatile var deviceVerified: Boolean = false
        private set

    /** Moslik oynasi: shundan keyin holat "eski" hisoblanadi (tasdiq qayta so'raladi). */
    const val FRESH_MS = 90_000L

    fun mark(d: WakeDecision) {
        level = d.level
        score = d.score
        verifiedAt = System.currentTimeMillis()
        deviceVerified = false
    }

    /** [AuthPrompt] muvaffaqiyatli bo'lsa chaqiriladi. */
    fun markVerifiedByDevice(now: Long = System.currentTimeMillis()) {
        deviceVerified = true
        verifiedAt = now
    }

    /** Tasdiq oynasi ([FRESH_MS]) ichdami? */
    fun isDeviceVerified(now: Long = System.currentTimeMillis()): Boolean =
        deviceVerified && isFresh(now)

    fun clear() {
        level = MatchLevel.NO_PROFILE
        score = 0.0
        verifiedAt = 0L
        deviceVerified = false
    }

    fun isFresh(now: Long = System.currentTimeMillis()): Boolean =
        verifiedAt > 0 && now - verifiedAt <= FRESH_MS

    /**
     * OVOZLI so'rov uchun yakuniy hukm: xavfli matn + hozirgi ovoz holati +
     * foydalanuvchi siyosati asosida "tasdiq kerakmi".
     */
    fun needsAuthForVoice(raw: String, enforce: Boolean, now: Long = System.currentTimeMillis()): Boolean =
        SensitivePolicy.requiresAuth(
            sensitive = SensitivePolicy.isSensitive(raw),
            level = level,
            enforce = enforce,
            deviceVerified = isDeviceVerified(now),
        )
}
