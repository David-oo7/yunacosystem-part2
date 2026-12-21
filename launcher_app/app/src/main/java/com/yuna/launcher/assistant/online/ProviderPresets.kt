package com.yuna.launcher.assistant.online

/**
 * Tayyor AI provayderlari ro'yxati.
 *
 * DIQQAT - kalit siyosati bu yerda FAYDALANUVCHINING ANIQ TALABI bilan
 * o'zgartirildi (2026-10): .env dagi 4 ta kalit ilovaga ko'miladi, chunki
 * ilova faqat egasining shaxsiy telefonida ishlaydi va sozlamalardan
 * tanlash + limiti tugaganda avtomatik almashtirish so'raldi. Kalitlar
 * HECH QACHON logga, xabarga yoki tashqi manzilga (faqat o'z provayderiga)
 * yuborilmaydi. "Maxsus" rejimda esa eski xavfsiz yo'l saqlanadi: kalit
 * foydalanuvchi tomonidan kiritiladi va EncryptedSharedPreferences'da turadi.
 */
enum class ProviderKind(val id: String, val title: String) {
    ATRIA("atria", "Atria"),
    /** Bulutdagi yagona Yuna backend (Render) — Android + Windows uchun bir xil. */
    YUNA("yuna", "Yuna (backend)"),
    /** Qo'lda kiritilgan base URL/model/kalit (eski rejim). */
    CUSTOM("maxsus", "Maxsus"),
}

/** Bitta tayyor provayder: manzil + model + kalit. */
data class ProviderPreset(
    val kind: ProviderKind,
    val baseUrl: String,
    val model: String,
    val apiKey: String,
) {
    fun toConfig(timeoutMs: Int = ProviderConfig.DEFAULT_TIMEOUT_MS) = ProviderConfig(
        baseUrl = baseUrl,
        model = model,
        apiKey = apiKey,
        timeoutMs = timeoutMs,
    )
}

object ProviderPresets {

    /**
     * Kalitlar kompyuterdagi `.env` faylidan olindi (2026-10 holati).
     *
     * DIQQAT (2026-10 test): Groq, OpenRouter va Gemini kalitlari yaroqsiz
     * (401) deb aniqlandi - ular ro'yxatdan OCHIRILDI. Atria kaliti yaroqli,
     * faqat krediti tugagan (429) - kredit to'ldirilganda ishlaydi.
     */
    val ALL: List<ProviderPreset> = listOf(
        ProviderPreset(
            kind = ProviderKind.ATRIA,
            baseUrl = "https://api.atria-asi.ai/v1",
            model = "Atria-Dawn-Preview",
            apiKey = "atr_befU0ACuKibb5Er9hy3JTRr4tqGkMoCh",
        ),
        // Yuna backend (Render): OpenAI-mos /v1 uchi. Kalit backend'dagi
        // BACKEND_API_KEY bilan bir xil (Render Environment secret).
        ProviderPreset(
            kind = ProviderKind.YUNA,
            baseUrl = "https://yuna-backend-suc3.onrender.com/v1",
            model = "yuna",
            apiKey = "yn_8408e1b12a6fb00be6ec77e3d3a7de74d9a14fa9af796b32",
        ),
    )

    fun byId(id: String?): ProviderPreset? =
        ALL.firstOrNull { it.kind.id == id?.lowercase()?.trim() }

    /**
     * [selectedId] tanlangan provayder bilan boshlanadigan zaxira ketma-ketligi:
     * limiti tugasa yoki server xato bersa keyingisiga o'tiladi.
     * "maxsus" -> faqat [custom]; noma'lum/o'chirilgan id (masalan eski "groq")
     * -> hozirgi barcha presetlar (shunda ilova kalitsiz qolmaydi).
     */
    fun failoverChain(selectedId: String?, custom: ProviderConfig?): List<ProviderConfig> {
        val id = selectedId?.lowercase()?.trim()
        val selected = byId(id)
        if (selected != null) {
            val ordered = listOf(selected) + ALL.filter { it != selected }
            return ordered.map { it.toConfig() }
        }
        if (id == ProviderKind.CUSTOM.id) {
            // Maxsus rejim: faqat foydalanuvchi sozlagan bitta manzil.
            return listOfNotNull(custom)
        }
        // Eski/o'chirilgan preset id -> mavjud presetlar zaxirasi.
        return ALL.map { it.toConfig() }
    }
}
