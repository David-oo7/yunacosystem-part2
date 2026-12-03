package com.yuna.launcher.assistant

import java.util.Calendar
import java.util.Locale

/**
 * O'zbekcha ovozli/matnli eslatma gapini ajratadi:
 *   "ertaga soat 7 da dori ichishni eslat"  ->  ertasi kuni 07:00, "dori ichishni"
 *   "20 daqiqadan keyin xabar ber"          ->  hozir + 20 daqiqa
 *   "har kuni soat 6 da suv ichishni eslat" ->  kunlik takrorlanuvchi, 06:00
 *
 * SOF Kotlin (Androidga bog'liq emas) - [now] millisekundlari tashqaridan
 * beriladi, shu sababli JVM unit testlarda aniq tekshiriladi.
 * Eslatma gapiga o'xshamasa yoki vaqt tanilmasa null qaytaradi
 * (soxta eslatma yaratilmaydi - so'rov AI'ga yoki boshqa yo'lga o'tadi).
 */
class ReminderParser {

    /** Tahlil natijasi: qachon, nima haqida, kunlik takrorlanadimi. */
    data class Parsed(val timeAt: Long, val text: String, val repeatDaily: Boolean)

    fun parse(raw: String, now: Long): Parsed? {
        val original = normalize(raw)
        if (!TRIGGERS.any { original.contains(it) }) return null
        val t = digitsFromWords(original)

        val repeat = REPEAT_KEYS.any { t.contains(it) }
        // Vaqt ifodasi qoplangan oraliqlar - matndan chiqarib tashlash uchun.
        val spans = ArrayList<IntRange>()

        var timeAt = parseRelativeMinutes(t, now, spans)
            ?: parseRelativeHours(t, now, spans)
            ?: parseClock(t, now, repeat, spans)
            ?: return null

        if (repeat && timeAt <= now) timeAt = advanceToFuture(timeAt, now)

        val content = stripContent(original, spans)
        return Parsed(timeAt, content.ifBlank { "Eslatma" }, repeat)
    }

    // ------------------------------------------------------------------
    // Vaqt tahlili
    // ------------------------------------------------------------------

    /** "20 daqiqadan keyin", "hozirdan 5 daqiqa so'ng", "10 minutdan o'tib". */
    private fun parseRelativeMinutes(t: String, now: Long, spans: MutableList<IntRange>): Long? {
        val m = REL_MIN.find(t) ?: return null
        val n = m.groupValues[1].toIntOrNull() ?: return null
        if (n !in 1..600) return null
        spans += m.range
        return now + n * 60_000L
    }

    /** "2 soatdan keyin", "bir soatdan so'ng" (so'zli son raqamga aylangan). */
    private fun parseRelativeHours(t: String, now: Long, spans: MutableList<IntRange>): Long? {
        val m = REL_HOUR.find(t) ?: return null
        val n = m.groupValues[1].toIntOrNull() ?: return null
        if (n !in 1..72) return null
        spans += m.range
        return now + n * 3_600_000L
    }

    /**
     * Soatli vaqt: "soat 7 da", "soat 18:30 da", "ertaga soat 9 da",
     * "payshanba kuni soat 6 da", "26 oktabr soat 10 da".
     * Kunduzi/kechqurun/ertalab qo'shimchalari AM/PM ni hal qiladi.
     */
    private fun parseClock(t: String, now: Long, repeat: Boolean, spans: MutableList<IntRange>): Long? {
        val m = CLOCK.find(t) ?: return null
        val hourTok = m.groupValues[1]
        val minute = m.groupValues[2].toIntOrNull() ?: 0
        // "soat 1847" - ajratgichsiz 4 xonali HHMM yozuvi ham tushuniladi.
        val hhmm = hourTok.length == 4 && minute == 0
        val hour = (if (hhmm) hourTok.substring(0, 2) else hourTok).toIntOrNull() ?: return null
        if (hour !in 0..23) return null
        val fullMinute = if (hhmm) hourTok.substring(2).toIntOrNull() ?: return null else minute
        if (fullMinute !in 0..59) return null
        spans += m.range

        var h = hour
        val pm = containsAny(t, "kechqurun", "kechasi", "tunda", "tonggacha", "ohirida", "afternoon")
        val am = containsAny(t, "ertalab", "tongda", "er ertalab")
        if (pm && h in 1..11) h += 12
        if (am && h == 12) h = 0

        val cal = Calendar.getInstance(Locale.getDefault())
        cal.timeInMillis = now
        cal.set(Calendar.SECOND, 0)
        cal.set(Calendar.MILLISECOND, 0)

        when {
            t.contains("ertaga") || t.contains("ersiga") -> {
                cal.add(Calendar.DAY_OF_YEAR, 1)
                spans += intRangeOf(t, "ertaga")
                spans += intRangeOf(t, "ersiga")
            }
            t.contains("bugun") || t.contains("butun") -> spans += intRangeOf(t, "bugun")
            else -> {
                val weekday = nextWeekdayOrNull(t, cal)
                val date = nextDateOrNull(t, cal)
                if (!weekday && !date) {
                    // Kun ko'rsatilmagan: bugun soat h:mm o'tib bo'lsa - ertaga.
                    val today = cal.clone() as Calendar
                    today.set(Calendar.HOUR_OF_DAY, h)
                    today.set(Calendar.MINUTE, minute)
                    if (today.timeInMillis <= now && !repeat) cal.add(Calendar.DAY_OF_YEAR, 1)
                }
            }
        }
        cal.set(Calendar.HOUR_OF_DAY, h)
        cal.set(Calendar.MINUTE, fullMinute)
        return cal.timeInMillis
    }

    /** "payshanba kuni" -> keyingi payshanba (bugun bo'lsa keyingi hafta). */
    private fun nextWeekdayOrNull(t: String, cal: Calendar): Boolean {
        val idx = WEEKDAYS.indexOfFirst { t.contains(it) }
        if (idx < 0) return false
        spans0(cal, idx)
        return true
    }

    private fun spans0(cal: Calendar, weekdayIndex: Int) {
        // WEEKDAYS[0]=dushanba ... Calendar: MONDAY=2
        val target = ((weekdayIndex + 1) % 7) + 1 // 1=Sun..7=Sat ga aylantirish
        val calDay = cal.get(Calendar.DAY_OF_WEEK)
        var delta = (target - calDay + 7) % 7
        if (delta == 0) delta = 7
        cal.add(Calendar.DAY_OF_YEAR, delta)
    }

    /** "26 oktabr" -> shu yilgi sana (o'tib bo'lingan bo'lsa keyingi yil). */
    private fun nextDateOrNull(t: String, cal: Calendar): Boolean {
        val m = DATE.find(t) ?: return false
        val day = m.groupValues[1].toIntOrNull() ?: return false
        val monthIdx = MONTHS.indexOf(m.groupValues[2])
        if (monthIdx < 0 || day !in 1..31) return false
        cal.set(Calendar.MONTH, monthIdx)
        cal.set(Calendar.DAY_OF_MONTH, day)
        if (cal.timeInMillis < System.currentTimeMillis() - 31L * 86_400_000L) {
            cal.add(Calendar.YEAR, 1)
        }
        return true
    }

    private fun advanceToFuture(timeAt: Long, now: Long): Long {
        var next = timeAt
        while (next <= now) next += DAY_MS
        return next
    }

    // ------------------------------------------------------------------
    // Matnni tozalash
    // ------------------------------------------------------------------

    /** Vaqt oraliqlari + trigger so'zlarni chiqarib, eslatma matnini qoldiradi. */
    private fun stripContent(text: String, spans: List<IntRange>): String {
        val removed = BooleanArray(text.length)
        // Vaqt tahlili raqamga aylangan matn ustida bo'lgan - shu sababli
        // oraliqlar originalga taxminan qo'llanadi; qolib ketgan vaqt
        // so'zlari pastdagi stop-token ro'yxati bilan ham tozalanadi.
        spans.forEach { r ->
            for (i in r.first until minOf(r.last + 1, text.length)) removed[i] = true
        }
        val out = StringBuilder()
        for (i in text.indices) if (!removed[i]) out.append(text[i])
        var cleaned = out.toString()
        STRIP_WORDS.forEach { w -> cleaned = cleaned.replace(w, " ") }
        // Yolg'iz qolgan yordamchi so'zlarni ham chiqaramiz.
        cleaned = cleaned.split(" ")
            .filter { it.isNotBlank() && it !in STOP_TOKENS }
            .joinToString(" ")
        return cleaned
            .replace(Regex("\\s+"), " ")
            .trim('.', ',', ' ', ':')
            .trim()
    }

    internal fun normalize(value: String): String = value
        .lowercase(Locale.ROOT)
        .replace('’', '\'')
        .replace(Regex("[,!?]"), " ")
        .replace(Regex("\\s+"), " ")
        .trim()

    /** So'zli sonlarni raqamga aylantiradi (STT ba'zan "o'n besh" deb yozadi). */
    internal fun digitsFromWords(t: String): String {
        var out = t
        NUMBER_WORDS.forEach { (word, num) ->
            out = out.replace(Regex("(^| )$word( |$)"), " $num ")
        }
        return out.replace(Regex("\\s+"), " ").trim()
    }

    private fun intRangeOf(t: String, key: String): IntRange {
        val i = t.indexOf(key)
        return if (i < 0) 0..-1 else i until i + key.length
    }

    private fun containsAny(text: String, vararg keys: String): Boolean =
        keys.any { text.contains(it) }

    companion object {
        private const val DAY_MS = 24L * 60L * 60L * 1000L

        private val TRIGGERS = listOf(
            "eslat", "eslatma", "yodga ol", "esga ol", "esginga sol", "esiga sol",
            "xabar ber", "eslatib qo'y", "unutma",
        )
        private val REPEAT_KEYS = listOf("har kuni", "har kun", "har kungi")

        private val REL_MIN = Regex("(\\d{1,3}) ?(?:daqiqa|minut)(?:dan)? ?(?:keyin|so'ng|son'g|o'tib|otib|kayin)")
        private val REL_HOUR = Regex("(\\d{1,2}) ?soat(?:dan)? ?(?:keyin|so'ng|son'g|o'tib|otib|kayin)")
        // "soat 20 daqiqadan keyin" - bu soatli vaqt EMAS: keyin daqiqa
        // so'zi kelsa, butun ifoda REL_MIN ga qoldiriladi (lookahead).
        private val CLOCK = Regex("soat ?(\\d{1,4})(?:[:.](\\d{2}))?(?!\\s*\\d{1,3} ?(?:daqiqa|minut))")
        private val DATE = Regex("(\\d{1,2}) (yanvar|fevral|mart|aprel|may|iyun|iyul|avgust|sentabr|oktabr|noyabr|dekabr)")

        private val WEEKDAYS = listOf(
            "dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba",
        )
        private val MONTHS = listOf(
            "yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust",
            "sentabr", "oktabr", "noyabr", "dekabr",
        )

        /** So'z -> raqam (eng uzun birikmalar avval almashtiriladi). */
        private val NUMBER_WORDS = linkedMapOf(
            "o'n besh" to "15", "o'n to'rt" to "14", "o'n uch" to "13", "o'n ikki" to "12",
            "o'n bir" to "11", "o'n" to "10", "yigirma" to "20", "o'ttiz" to "30",
            "qirq" to "40", "ellik" to "50", "olti" to "6", "yetti" to "7", "sakkiz" to "8",
            "to'qqiz" to "9", "besh" to "5", "to'rt" to "4", "uch" to "3", "ikki" to "2",
            "bir" to "1",
        )

        /** Eslatma matnidan olib tashlanadigan yordamchi so'zlar. */
        private val STRIP_WORDS = listOf(
            "eslatib qo'y", "eslatib qoy", "eslatib qo'l", "eslatib qol",
            "eslatma qo'y", "eslatma qoy", "eslatma", "eslatgin", "eslat", "eslatgile",
            "yodga ol", "esga ol", "esginga sol", "esiga sol", "xabar ber", "unutma",
            "iltimos", "menga", "esimga", "eshimga",
        )

        /** Yolg'iz qolganda o'chiriladigan bog'liq so'zlar. */
        private val STOP_TOKENS = setOf(
            "da", "de", "ida", "kuni", "keyin", "so'ng", "son'g", "o'tib", "otib",
            "va", "ni", "ga", "daqiqa", "daqiqadan", "minut", "minutdan", "soatdan",
            "soat", "esa", "qo'", "qoy", "ham", "keyingi",
            "ertaga", "ersiga", "bugun", "har", "kun", "kechqurun", "ertalab",
            "tongda", "kechasi", "tunda", "hozirdan",
        )
    }
}
