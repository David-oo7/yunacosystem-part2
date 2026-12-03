package com.yuna.launcher.domain.model

/**
 * O'rnatilgan ilova haqida ma'lumot (launcher kontenti).
 * [icon] platformaga bog'liq qulaylik: null bo'lsa UI own vector dan foydalanadi.
 */
data class AppInfo(
    val packageName: String,
    val activityName: String,
    val label: String,
    val icon: android.graphics.drawable.Drawable? = null,
) {
    /** Qidiruv uchun oddiylashtirilgan kalit (toast/URL-safe belgilarsiz). */
    val searchKey: String get() = label.lowercase().trim()
}

/** Suhbat xabati roli. */
enum class MessageRole { USER, ASSISTANT, SYSTEM }

/** Javob manbai - UI'da belgilash va offline/onlayn tahlili uchun. */
enum class ReplySource { ONLINE, OFFLINE, COMMAND, ERROR, HUB }

/** Saqlangan suhbat xabati. */
data class ChatMessage(
    val id: Long = 0L,
    val conversationId: Long,
    val role: MessageRole,
    val text: String,
    val createdAt: Long,
    val source: ReplySource = ReplySource.OFFLINE,
)

/** Suhbat sessiyasi (tarixni guruhlaydi). */
data class Conversation(
    val id: Long = 0L,
    val title: String,
    val createdAt: Long,
    val updatedAt: Long,
)

/** Ilova saqlaydigan oddiy kalit-qiymot prefereansiyasi. */
data class UserPreference(
    val key: String,
    val value: String,
    val updatedAt: Long,
)

/** Bosh ekranga qo'yilgan sevimli ilova. */
data class FavoriteApp(
    val packageName: String,
    val label: String,
    val position: Int,
)

/**
 * Yuna qahramoni holati (prompt 4-bo'lim: 7 ta holat).
 */
enum class YunaState {
    IDLE,
    HAPPY,
    THINKING,
    SPEAKING,
    LISTENING,
    SLEEPY,
    SURPRISED;

    companion object {
        fun fromName(name: String?): YunaState =
            entries.firstOrNull { it.name.equals(name, ignoreCase = true) } ?: IDLE
    }
}

/**
 * Ilova sozlamalari yig'masi (bitta qatorda saqlanadi).
 * API kaliti bu yerda YO'Q - u faqat EncryptedSharedPreferences'da turadi.
 */
data class AssistantSettings(
    /** OpenAI-mos chat/completions base URL (faqat "maxsus" rejimda ishlatiladi). */
    val aiBaseUrl: String = "",
    val aiModel: String = "",
    /**
     * Tanlangan tayyor provayder: "yuna" (bulutdagi Yuna backend) | "atria" |
     * "maxsus" (qo'lda kiritilgan manzil + shifrlangan kalit). Groq/OpenRouter/
     * Gemini kalitlari yaroqsiz bo'lgani uchun olib tashlandi (2026-10 test).
     *
     * Standart qiymat - "yuna": Android ilova bulutdagi yagona backend'ga
     * ulangan holda keladi (Windows ilova ham xuddi shu backend'da).
     */
    val aiProvider: String = "yuna",
    /** Limit/server xatosida keyingi tayyor provayderga avtomatik o'tishmi. */
    val aiFailoverEnabled: Boolean = true,
    /** "Yuna" uyg'otish so'zi tingiladimi (fon mikrofon xizmati). */
    val wakeWordEnabled: Boolean = false,
    /**
     * Ovoz mosligi "shubhali zona"da chiqsa - bitta qo'shimcha bo'lak
     * so'rab qayta tekshirilsinmi (aks holda shubhali uyg'onish bo'lmaydi).
     */
    val wakeGrayRecheck: Boolean = true,
    /**
     * Xavfli amallar (o'chirish/to'lov/tizim sozlamasi) har doim biometrik
     * yoki tizim PIN'i bilan tasdiqlanishi shartmi. Ovoz tanish buni
     * BEKOR qilmaydi - ovoz yagona xavfsizlik vositasi emas.
     */
    val authSensitiveRequired: Boolean = true,
    /** So'rov taym-auti, ms. */
    val timeoutMs: Int = 20_000,
    /** Foydalanuvchi ismi - offline/onlayn salomlashishda ishlatiladi. */
    val userName: String = "",
    /** Qahramon hajmi (0.6..1.6). */
    val characterScale: Float = 1.0f,
    /** Animatsiyalar yoqilgan/o'chiq (batareya/tezlik uchun). */
    val animationsEnabled: Boolean = true,
    /** Yuna javobini ovozda o'qib berisinmi. */
    val voiceReplyEnabled: Boolean = false,
    /** Nutq tezligi (0.5..2.0). */
    val speechRate: Float = 1.0f,
    /** Nutq ohangi (0.5..2.0). */
    val speechPitch: Float = 1.0f,
    /**
     * Onlayn o'zbek ovozi: internet bor bo'lsa javob avval VoiceLab (Windows
     * ilovasidagi bilan bir xil ovoz), u ishlamasa Edge TTS
     * (`uz-UZ-MadinaNeural`) da o'qiladi; bo'lmasa Android TTS'ga qaytadi.
     * Android'da o'zbek TTS yo'q, shuning uchun bu asosiy yo'l.
     */
    val edgeTtsEnabled: Boolean = true,
    /**
     * Bluetooth quloqchin sensorini (media-tugma) bitta bosganda launcher
     * mikrofoni ochilsinmi. O'chirilsa sensor odatdagidek musiqani boshqaradi.
     */
    val headsetMicEnabled: Boolean = true,
    /**
     * Qo'lsiz ovozli suhbat rejimi: yoqilganda assistant har bir savolga
     * ovozda javob beradi va javob tugagach mikrofoni avtomatik qayta ochadi
     * ( "to'xta" deyilguncha yoki tugma bosilguncha). Ekrani yoniq bo'lsa ham
     * ishlaydi - quloqchin/phone mikrofoni orqali suhbat davom etadi.
     */
    val handsFreeEnabled: Boolean = false,
    /**
     * Ovozli javobni Bluetooth quloqchin ulanganda shu quloqchiga chiqarish
     * (yoqilganda assistant ovozi quloqchidan eshitiladi).
     */
    val btHeadsetAudioEnabled: Boolean = true,
    // Izoh: Android TTS API'ida alohida "output gain" sozlagichi YO'Q
    // (faqat tezlik va ohang boshqariladi). Shu sababli balandlik tizim
    // media ovoz balandligi bilan sozlanadi - README cheklovlar bo'limida qayd etilgan.
    /** Bosh ekran foni: "system" (tizim devori) yoki "color:<ARGB>" / "image:<uri>". */
    val background: String = BACKGROUND_SYSTEM,
    /**
     * Qahramonning bosh ekrandagi vertikal joylashuvi:
     * "top" | "center" | "bottom" (Sozlamalar > Qahramon).
     */
    val characterPosition: String = POSITION_CENTER,
    /** Onboarding yakunlanganmi (qayta ishga tushishda saqlanadi). */
    val onboardingDone: Boolean = false,
    /** So'rovlar matnini AI'ga yuborishdan oldin maslahat ko'rsatish kerakmi. */
    val privacyNoticeSeen: Boolean = false,
    /** Tarixni suhbat kontekstiga olish uzunligi (xabarlar soni). */
    val contextMessages: Int = 8,
    // ---- Laptop assistant (Tailscale hub) ----
    /** So'rovlar laptopdagi Aelira hub'iga yuboriladimi (yoqilgan - AI bu yurtda). */
    val hubEnabled: Boolean = false,
    /** Hub manzili: Tailscale IP (100.x.y.z) yoki Tailnet hostname. */
    val hubHost: String = "",
    /** Hub TCP porti (Aelira default 8790). */
    val hubPort: Int = 8790,
    /** Foydalanuvchi identifikatori - hub allowed_user_ids ro'yxatidagi Telegram ID. */
    val hubUserId: String = "",
) {
    /** AI provayderi to'la sozlanganmi (online rejim shartlaridan biri). */
    val aiConfigured: Boolean
        get() = aiProvider.lowercase() != "maxsus" ||
            (aiBaseUrl.isNotBlank() && aiModel.isNotBlank())

    /** Laptop hub'iga ulanish uchun manzil to'la qo'yilganmi (token alohida tekshiriladi). */
    val hubConfigured: Boolean
        get() = hubEnabled && hubHost.isNotBlank() && hubUserId.isNotBlank()

    companion object {
        const val BACKGROUND_SYSTEM = "system"
        const val POSITION_TOP = "top"
        const val POSITION_CENTER = "center"
        const val POSITION_BOTTOM = "bottom"

        /** Noma'lum qiymat "center"ga tushadi (eski bazalardan ham). */
        fun normalizePosition(value: String?): String =
            if (value == POSITION_TOP || value == POSITION_BOTTOM) value else POSITION_CENTER
    }
}

/**
 * Mahalliy xotira (note) - foydalanuvchi "eslab qol" deb bergan ma'lumot.
 * [syncedAt] = 0 bo'lsa hali laptopga (Tailscale orqali) yuborilmagan
 * degani; muvaffaqiyatli MEM_PUSH'dan keyin vaqt belgisi qo'yiladi.
 */
data class Note(
    val id: Long = 0L,
    val text: String,
    val createdAt: Long,
    val syncedAt: Long = 0L,
) {
    /** Laptopga uzatilishi kerakmi (hali yuborilmagan). */
    val needsSync: Boolean get() = syncedAt == 0L
}

/**
 * Mahalliy eslatma (reminder) - internet siz ham ishlaydi:
 * AlarmManager belgilangan vaqtda uyg'otadi, bildirishnoma ko'rsatiladi.
 */
data class Reminder(
    val id: Long = 0L,
    val text: String,
    /** Keyingi ishga tushish vaqti (epoch ms). Repeat'da bu yangilanib boradi. */
    val timeAt: Long,
    val repeatDaily: Boolean = false,
) {
    companion object {
        const val DAY_MS = 24L * 60L * 60L * 1000L

        /**
         * [timeAt] [now]dan kech bo'lsa, [timeAt]dan keyingi birinchi
         * kunlik takror vaqtini qaytaradi (aynan [now] paytida ham keyingi
         * kunni oladi - bildirishnoma "hozir"ga tushib qolmasin).
         */
        fun nextRepeatAfter(timeAt: Long, now: Long): Long {
            if (timeAt > now) return timeAt
            val steps = (now - timeAt) / DAY_MS + 1
            return timeAt + steps * DAY_MS
        }
    }
}
