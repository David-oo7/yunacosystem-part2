package com.yuna.launcher.assistant.offline

import com.yuna.launcher.domain.model.AssistantSettings
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Mahalliy (oflayn) yordamchi: internet bo'lmaganda ham ishlaydigan qoidalar to'plami.
 *
 * MUHIM (prompt 5-bo'lim): bulutli AI javobi SOXTA YARATILMAYDI - agar savol
 * mahalliy qoidalarga mos kelmasa, [respond] null qaytaradi va yordamchi
 * "javob bera olmayman" deb halol bildadi.
 */
class OfflineAssistant(
    private val clock: () -> Long = System::currentTimeMillis,
    private val locale: Locale = Locale.getDefault(),
) {

    private val timeFormat = SimpleDateFormat("HH:mm", locale)
    // Harflar literal sifatida ishlatilmasin - faqat pattern belgilari qoldirilgan.
    private val dateFormat = SimpleDateFormat("yyyy-MM-dd, EEEE", locale)

    /** Qoidaga mos javob topilsa matn, aks holda null. */
    fun respond(text: String, settings: AssistantSettings = AssistantSettings()): String? {
        val t = normalize(text)
        if (t.isEmpty()) return null
        val name = settings.userName.trim()

        return when {
            matches(t, GREETINGS) -> {
                val who = if (name.isNotEmpty()) ", $name" else ""
                randomOf(
                    "Salom$who! Men Yuna - Android launcher yordamchingiman. Ilova ochish, " +
                        "sozlamalar va vaqt bo'yicha yordam bera olaman.",
                    "Assalomu alaykum$who! Yuna tayyor. Buyruq yozing yoki mikrofonni bosing.",
                    "Salom$who! Bosh ekrandan ilovalarni ochishim mumkin. Nima kerak?",
                )
            }

            matches(t, HOW_ARE_YOU) ->
                "Rahmat, men yaxshiman - doimo tayyorman. O'zingiz yaxshimisiz?"

            matches(t, THANKS) ->
                "Arzimaydi! Yana biror narsa kerak bo'lsa, ayting."

            matches(t, TIME_KEYS) || matches(t, DATE_KEYS) -> timeAnswer(t)

            matches(t, HELP_KEYS) -> helpText(settings)

            matches(t, WHO_KEYS) ->
                "Men Yuna - shu telefondagi launcher ichidagi yordamchiman. " +
                    "Ilovalarni ochaman, vaqtni aytaman, sozlamalarga yo'naltiraman. " +
                    "Onlayn bo'lsam, sun'iy intellekt orqali savollarga javob beraman."

            matches(t, SETTINGS_KEYS) ->
                "Sozlamalarni ochish uchun \"sozlamalarni och\" deb yozing yoki " +
                    "bosh ekrandagi tishli belgisini bosing."

            matches(t, WALLPAPER_KEYS) ->
                "Fon rasmini Sozlamalar > \"Fon rasmi\" bo'limidan almashtirasiz."

            matches(t, BYE_KEYS) ->
                "Ko'rishgunicha! Men shu yerda tayturaman."

            matches(t, OFFLINE_ASK_KEYS) ->
                "Internet aloqasi yo'q, shuning uchun bulutli AI savolingizga javob " +
                    "bera olmaydi. Ilova ochish, vaqt, yordam va sozlamalar bo'yicha " +
                    "yordam bera olaman."

            else -> null
        }
    }

    /** Tarmoq yo'qda AI javobi o'rniga halol xabar (soxta javob emas). */
    fun honestNoAnswer(settings: AssistantSettings): String {
        val name = settings.userName.trim()
        val who = if (name.isNotEmpty()) " $name," else ""
        return "Internet yo'q$who va bu savol mahalliy qoidalarga kirmaydi. " +
            "Aloqa tiklangach, AI orqali javob beraman."
    }

    private fun timeAnswer(t: String): String {
        val now = Date(clock())
        val time = timeFormat.format(now)
        val date = dateFormat.format(now)
        return if (t.contains("soat") || t.contains("time") || t.contains("nechchi") || t.contains("nesha")) {
            "Hozir soat $time. Sana: $date."
        } else {
            "Bugun: $date."
        }
    }

    private fun helpText(settings: AssistantSettings): String = buildString {
        appendLine("Men shu Launcher'da quyidagilarni qila olaman:")
        appendLine("• Ilovalarni ochish: \"YouTube'ni och\", \"Musiqa ilovasini och\"")
        appendLine("• Ilovalar ro'yxati: \"ilovalar ro'yxatini ko'rsat\"")
        appendLine("• Sozlamalar: \"sozlamalarni och\", \"Yuna sozlamalarini och\"")
        appendLine("• Vaqt/sana: \"hozir soat nechchi?\"")
        appendLine("• Muhim: sevimli ilovani bosh ekranga uzaytirib qo'yish (icodagi yulduzcha)")
        if (settings.aiConfigured) {
            append("• Internet bor bo'lsa, AI orqali savollarga javob beraman")
        } else {
            append("• AI javoblari uchun Sozlamalar > AI provayder bo'limini to'ldiring")
        }
    }

    private fun matches(text: String, keys: List<String>): Boolean = keys.any { text.contains(it) }

    internal fun normalize(value: String): String = value
        .lowercase(locale)
        .replace('’', '\'')
        .map { if (it.isLetterOrDigit() || it == ' ' || it == '\'' || it == '?') it else ' ' }
        .joinToString("")
        .replace(Regex("\\s+"), " ")
        .trim()

    private fun randomOf(vararg options: String): String =
        options[(clock() % options.size).toInt().coerceAtLeast(0)]

    private companion object {
        val GREETINGS = listOf("salom", "assalomu", "hello", "hey", "hayrli kun", "xush kelibsiz")
        val HOW_ARE_YOU = listOf("qalays", "qalay", "ahvol", "kayfiyat", "yaxshimis")
        val THANKS = listOf("rahmat", "tashakkur", "thanks", "raxmat")
        val TIME_KEYS = listOf("soat", "vaqt", "nechchi", "nesha", "time")
        val DATE_KEYS = listOf("sana", "kun", "bugun", "date", "oyning")
        val HELP_KEYS = listOf("yordam", "help", "nima qila olas", "imkoniyat", "qanday ishlat")
        val WHO_KEYS = listOf("kimsan", "kim san", "yuna kimsan", "o'zing haqida", "ismi")
        val SETTINGS_KEYS = listOf("sozlama", "setting", "parametr")
        val WALLPAPER_KEYS = listOf("fon rasmi", "wallpaper", "devor", "orqa fon")
        val BYE_KEYS = listOf("xayr", "ko'rishguncha", "bye", "goodbye")
        val OFFLINE_ASK_KEYS = listOf("oflayn", "internet yo'q", "aloqa yo'q")
    }
}
