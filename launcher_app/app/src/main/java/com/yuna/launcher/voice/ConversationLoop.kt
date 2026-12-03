package com.yuna.launcher.voice

/**
 * Qo'lsiz ovozli suhbat halqasi uchun toza (Android'siz, JVM-testlanadigan)
 * mantik: halqani davom ettirish yoki to'xtatish qarorlari shu yerda.
 *
 * Maqsad: assistant javobni ovozda aytib bo'lgach mikrofon avtomatik qayta
 * ochiladi; foydalanuvchi "to'xta" desa yoki eshitilmagan bo'lsa halqa yopiladi.
 */
object ConversationLoop {

    /** Suhbatni tugatuvchi qisqa iboralar (normalize qilingan holda tekshiriladi). */
    private val STOP_PHRASES = setOf(
        "to'xta", "toxta", "to'xtating", "toxtating", "to'xtat", "toxtat",
        "yop", "yam", "yopil", "chiq", "shiq", "exit", "stop", "bekor",
    )

    /** Matnni kichik harf + asosiy belgilargacha soddalashtiradi. */
    private fun normalize(value: String): String = value
        .lowercase()
        .replace('’', '\'')
        .map { if (it.isLetterOrDigit() || it == ' ' || it == '\'') it else ' ' }
        .joinToString("")
        .replace(Regex("\\s+"), " ")
        .trim()

    /**
     * Butun so'rov shunchaki "to'xta/tugatish" emirmi? Uzoq gap ichida
     * (masalan "meni ertaga 7 da to'xtatma eslatmasi") noto'g'ri to'xtatmasin
     * uchun faqat qisqa (3 so'zdan ortiq bo'lmagan) iborani hisobga olamiz.
     */
    fun isStopCommand(text: String): Boolean {
        val norm = normalize(text)
        if (norm.isBlank()) return false
        val words = norm.split(" ")
        if (words.size > 3) return false
        return words.any { it in STOP_PHRASES }
    }

    /**
     * Keyingi eshitishga o'tamizmi: rejim faol bo'lsa, biror narsa eshitilgan
     * bo'lsa va bu to'xtatish buyrug'i bo'lmasa davom etamiz.
     */
    fun shouldContinue(heard: String?, handsFreeActive: Boolean): Boolean =
        handsFreeActive && !heard.isNullOrBlank() && !isStopCommand(heard)
}
