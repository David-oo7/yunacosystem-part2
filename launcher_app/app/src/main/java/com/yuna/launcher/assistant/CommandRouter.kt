package com.yuna.launcher.assistant

import com.yuna.launcher.domain.model.AppInfo
import com.yuna.launcher.domain.model.DocKind

/**
 * Matnli/ovozli so'rovni ANDROID ruxsat etgan mahalliy buyruqqa aylantiradi.
 *
 * Bu sinf Androidga BOGLIQ EMAS - shu sababli JVM unit testlarida tekshiriladi.
 * Agar buyruq aniq tanilmasa null qaytaradi va AssistantRouter AI'ga o'tadi
 * (ya'ni "ilmagan narsani buyruq deb bajarish" holati yo'q).
 */
class CommandRouter {

    /** Bajariladigan ish. */
    sealed interface Command {
        data class LaunchApp(val app: AppInfo) : Command
        data object OpenSystemSettings : Command
        data object OpenYunaSettings : Command
        data object ShowAppDrawer : Command
        data object TellTime : Command
        data object TellHelp : Command

        /** Ovozli eslatma: "ertaga soat 7 da dori ichishni eslat". */
        data class SetReminder(
            val timeAt: Long,
            val text: String,
            val repeatDaily: Boolean,
        ) : Command

        /** Hujjatlarni ro'yxat qilish (Word/Excel/PDF): "pdf fayllarimni top". */
        data class ListDocuments(val kind: DocKind) : Command

        /** Hujjatni ochish: "hisobot pdf ni och" (nameHint=null -> eng yangi). */
        data class OpenDocument(val kind: DocKind, val nameHint: String?) : Command

        /**
         * Chatdagi oxirgi assistant javobini Word (.docx) fayliga eksport: "shuni
         * word qilib ber". [title] bo'sh bo'lsa avtomatik nom tanlanadi.
         */
        data class CreateWord(val title: String) : Command

        /** Kameradan bitta kadr olib, vision AI bilan tushuntirish. */
        data class DescribePhoto(val question: String) : Command

        /**
         * Xotirani (note) saqlash: "eslab qol: <matn>". [content] trigger
         * iborasi siyrilgan toza matn. Keyin Tailscale ulanganda laptopga
         * avtomatik uzatiladi (hub.LaptopDataSync).
         */
        data class SaveNote(val content: String) : Command
    }

    fun route(
        raw: String,
        apps: List<AppInfo>,
        settingsPackage: String? = null,
        now: Long = System.currentTimeMillis(),
    ): Command? {
        val text = normalize(raw)
        if (text.isBlank()) return null

        // 0) Eslatma gaplari - boshqa buyruqlardan avval tekshiriladi,
        //    chunki ularning ichida "soat", "och", "qo'y" ham uchraydi.
        reminderParser.parse(raw, now)?.let {
            return Command.SetReminder(it.timeAt, it.text, it.repeatDaily)
        }

        // 1) Yuna'ning o'z sozlamalari ("Yuna sozlamalarini och").
        if (text.contains("yuna") && containsAny(text, "sozlama", "sozlan", "setting", "parametr")) {
            return Command.OpenYunaSettings
        }

        // 2) Vaqt/sana savollari ("hozir soat nechchi?").
        if (containsAny(text, "soat nechchi", "soat nesha", "nechchi", "nesha", "sana necha", "vaqt nechchi") ||
            (text.contains("soat") && text.contains("?"))
        ) {
            return Command.TellTime
        }

        // 3) Yordam so'rovi.
        if (containsAny(text, "yordam", "help", "nima qila olas", "nimaga qodirs", "imkoniyatlaring")) {
            return Command.TellHelp
        }

        // 4) Ilovalar ro'yxati ("ilovalar ro'yxatini ko'rsat").
        if (containsAny(text, "ilova ro'yxat", "ilovalar ro'yxat", "app ro'yxat", "barcha ilova", "ilovalarni ko'rsat", "apps list") ||
            (containsAny(text, "royxat", "ko'rsat", "korsat") && containsAny(text, "ilova", "app"))
        ) {
            return Command.ShowAppDrawer
        }

        // 4.0a) Xotirani (note) saqlash - eslatma (reminder) parser'idan KEYIN,
        //       chunki "eslab qol" bilan "eslat" farq qiladi, ammo ikkalasi ham
        //       "esla" bilan boshlanadi. Ilova-ochishdan OLDIN tekshiriladi.
        detectSaveNote(raw)?.let { return Command.SaveNote(it) }

        // 4.0a) Matnni Word fayliga eksport ("shuni word qilib ber") - oddiy
        //       hujjat ochish/topishdan OLDIN, chunki "word" so'zi ikkasida uchraydi.
        if (detectCreateWord(text)) return Command.CreateWord("")

        // 4.0b) Kameradan rasmga olib tushuntirish (vision).
        detectDescribePhoto(text)?.let { return Command.DescribePhoto(it) }

        // 4.5) Hujjat (Word/Excel/PDF/PowerPoint) fayllari bilan ishlash.
        //      Ilova ochish (5-qadam) oldidan tekshiriladi - "word och" deganda
        //      MS Word ilovasi emas, so'ralgan HUJJAT ochilishi kutiladi.
        detectDocuments(text)?.let { return it }

        // 5) Ilovani ochish - avval alias ("musiqa", "youtube"), keyin nom bo'yicha.
        val wantsOpen = containsAny(
            text, "och", "oç", "open", "ishga tushir", "ishga tushiring",
            "qoshib yubor", "yoqib yubor", "launch", "start", "play"
        )
        if (wantsOpen) {
            findApp(text, apps, settingsPackage)?.let { return Command.LaunchApp(it) }
        }

        // 6) Sozlamalarni ochish ("Sozlamalarni och", "settings").
        if (containsAny(text, "sozlamalar", "sozlama", "setting", "parametr")) {
            return Command.OpenSystemSettings
        }

        return null
    }

    /**
     * Matndagi nom/alias bo'yicha ilova topadi. Eng uzun (eng aniq) moslik tanlanadi.
     */
    fun findApp(text: String, apps: List<AppInfo>, settingsPackage: String? = null): AppInfo? {
        val candidates = apps.filter { !it.packageName.contains("launcher", ignoreCase = true) }

        // Alias'lar: o'zbekcha/ruscha/inglizcha nomlar.
        ALIASES.forEach { (alias, keys) ->
            if (!containsAny(text, alias)) return@forEach
            val hit = candidates.firstOrNull { app ->
                keys.any { k -> app.searchKey.contains(k) || app.packageName.contains(k) }
            } ?: settingsPackage?.let { pkg -> candidates.firstOrNull { it.packageName == pkg } }
            if (hit != null) return hit
        }

        // To'g'ridan-to'g'ri ilova nomi bo'yicha (eng uzun nom ustun beriladi).
        val byLabelLength = candidates.sortedByDescending { it.label.length }
        for (app in byLabelLength) {
            val label = normalize(app.label)
            if (label.length < 3) continue
            if (text.contains(label)) return app
            // Bir so'zli nomlar ham yetarli ("chrome", "telegram").
            val firstWord = label.substringBefore(" ")
            if (firstWord.length >= 4 && text.contains(firstWord)) return app
        }
        return null
    }

    internal fun normalize(value: String): String = value
        .lowercase()
        .replace('’', '\'')
        .replace("‘", "'")
        .map { if (it.isLetterOrDigit() || it == ' ' || it == '\'' || it == '?' || it == '-') it else ' ' }
        .joinToString("")
        .replace(Regex("\\s+"), " ")
        .trim()

    private fun containsAny(text: String, vararg keys: String): Boolean =
        keys.any { text.contains(it) }

    // ---- Hujjat (Word/Excel/PDF) buyruqlari ----

    /**
     * Matndan hujjat amali aniqlaydi. Turi topilmasa yoki "top/och" fe'l bo'lmasa
     * null qaytaradi (oddiy ilova ochish/suhbatga xalaqit bermaydi).
     */
    private fun detectDocuments(text: String): Command? {
        val kind = docKind(text) ?: return null
        val wantsOpen = containsAny(text, "och", "ochib", "oching", "oç", "open", "ishga tushir", "ko'rsatib")
        val wantsList = containsAny(
            text, "top", "qidir", "kor", "royxat", "bor", "qaysi", "find", "list",
        )
        if (!wantsOpen && !wantsList) return null
        val hint = docNameHint(text)
        return if (wantsOpen) Command.OpenDocument(kind, hint) else Command.ListDocuments(kind)
    }

    /** So'zdan hujjat turini ajratadi; aniq tur bo'lmasa faqat umumiy "fayl/hujjat"da ALL. */
    private fun docKind(text: String): DocKind? {
        val pdf = text.contains("pdf")
        val excel = containsAny(text, "excel", "xlsx", "jadval")
        val word = containsAny(text, "word", "docx", "matn fayl")
        val ppt = containsAny(text, "powerpoint", "pptx", "prezentatsiya", "slayd")
        val generic = containsAny(text, "hujjat", "fayl", "document")
        return when {
            pdf -> DocKind.PDF
            excel -> DocKind.EXCEL
            word -> DocKind.WORD
            ppt -> DocKind.PRESENTATION
            generic -> DocKind.ALL
            else -> null
        }
    }

    /**
     * Fayl nomiga oid qoldiq so'zni ajratadi (xizmat so'zlari tashlab yuboriladi).
     * Hech narsa qolmasa null - bu "eng yangi/most recent" degani.
     */
    private fun docNameHint(text: String): String? {
        val words = text.split(" ").filter {
            it.length >= 3 &&
                it !in DOC_STOPWORDS &&
                !it.contains("fayl") &&
                !it.contains("hujjat") &&
                !it.contains("document") &&
                !it.contains("?")
        }
        return words.joinToString(" ").takeIf { it.length >= 3 }
    }

    // ---- Xotira (note) saqlashni aniqlash ----

    /**
     * "Eslab qol / yodda saqla / xotirga ol / remember" ma'nosidagi gapdan
     * saqlanadigan [content] ni ajratadi; mos kelmasa yoki qoldiq bo'sh bo'lsa
     * null. Oddiy suhbatga ("eslab qolmen..." kabi) xalaqit qilmasligi uchun
     * aniq trigger iborasi talab qilinadi.
     */
    private fun detectSaveNote(raw: String): String? {
        val text = normalize(raw)
        val trigger = NOTE_TRIGGERS.firstOrNull { text.contains(it) } ?: return null
        // Trigger iborasini (va bo'lak/: belgilarini) siyrib, qolgan matnni olamiz.
        val content = text.replace(trigger, " ")
            .replace(":", " ")
            .replace(Regex("\\s+"), " ")
            .trim()
        return content.takeIf { it.length >= 3 }
    }

    // ---- Word eksport va kamera (vision) aniqlash ----

    /**
     * "Shu matn/rejani Word (.docx) fayliga aylantirib ber" ma'nosidagi gapni
     * aniqlaydi. "word/docx" + yaratish fe'li bo'lsa va ochish fe'li BO'LMA-SA
     * true (ochish oldin [detectDocuments]ga qoldiriladi).
     */
    private fun detectCreateWord(text: String): Boolean {
        val word = containsAny(text, "word", "docx")
        val create = containsAny(
            text, "ber", "qil", "tayyor", "saqla", "yasay", "yarata", "aylantir",
            "chiqar", "tuz", "yoz", "kirit", "tax", "taj",
        )
        val open = containsAny(text, "och", "oç", "open")
        return word && create && !open
    }

    /**
     * Kameradan rasm olib tushuntirish so'rovini aniqlaydi; [Command.DescribePhoto]
     * yoki null. Savol sifatida kerakli qoldiq matn qaytariladi (bo'lsa).
     */
    private fun detectDescribePhoto(text: String): String? {
        val media = containsAny(
            text, "rasmga", "suratga", "rasmni", "suratni", "rasm", "surat", "foto", "kamera", "video",
        )
        if (!media) return null
        val action = containsAny(
            text, "ol", "tushuntir", "nima", "o'qib", "yozib", "kor", "ko'rsat", "korsat", "ayt",
        )
        if (!action) return null
        // Faqat "kamera/surat ilovasini ochish" bo'lsa - bu vision EMAS (app ochish).
        val onlyOpen = containsAny(text, "och", "open", "ishga tushir") &&
            !containsAny(text, "tushuntir", "nima", "o'qib", "yozib")
        if (onlyOpen) return null
        val q = stripPhotoWords(text)
        return if (q.length >= 4) q else "Bu rasmda nima bor? O'zbek tilida qisqa tushuntir."
    }

    /** Rasm/vision xizmat so'zlarini olib tashlab, haqiqiy savolni qoldiradi. */
    private fun stripPhotoWords(text: String): String {
        val drop = setOf(
            "rasmga", "suratga", "rasmni", "suratni", "rasm", "surat", "foto", "kamera", "video",
            "ol", "olib", "olgin", "tushuntir", "tushuntirib", "kor", "ko'rsat", "korsat", "ayt",
            "aytib", "menga", "men", "bu", "shu", "uni", "va", "bilan", "deb", "nima", "oladigan",
        )
        return text.split(" ").filter { it.isNotBlank() && it !in drop }.joinToString(" ").trim()
    }

    private companion object {
        /** Xotira (note) saqlash gaplarini tanlovchi trigger iboralari (normalize qilingan). */
        val NOTE_TRIGGERS = listOf(
            "eslab qol", "eslab qolish", "yodda saqla", "xotirga ol", "xotiraga ol",
            "remember", "yozib qo'y", "yozib qoy", "saqlab qol", "esida tutsin",
        )

        /** O'zbekcha eslatma gaplarini ajratuvchi sof-mantiqiy tahlilchi. */
        val reminderParser = ReminderParser()

        /** Hujjat qoldiq-nomini topishda tashlab yuboriladigan xizmat so'zlari. */
        val DOC_STOPWORDS = setOf(
            "och", "ochib", "oching", "open", "ishga", "tushir", "tushiring",
            "top", "topch", "qidir", "qidirib", "kor", "korsat", "royxat", "royxati",
            "word", "excel", "pdf", "docx", "xlsx", "ppt", "pptx", "jadval", "matn",
            "so'nggi", "songgi", "yangi", "eng", "bitta", "menga", "meni", "menda",
            "bor", "qaysi", "bilan", "ham", "uchun", "deb", "start", "launch", "play",
            "powerpoint", "prezentatsiya", "slayd", "ko'rsatib",
        )

        /** So'z -> qidiriladigan nom/qism paket kalitlari. */
        val ALIASES: List<Pair<String, List<String>>> = listOf(
            "musiqa" to listOf("music", "musiqa", "spotify", "player", "mp3"),
            "music" to listOf("music", "spotify", "player"),
            "qo'shiq" to listOf("music", "spotify", "player"),
            "youtube" to listOf("youtube"),
            "kamera" to listOf("camera", "foto", "galaxy camera"),
            "surat" to listOf("gallery", "photos", "rasm", "foto"),
            "galereya" to listOf("gallery", "photos"),
            "sozlamalar" to listOf("settings", "sozlamalar", "com.android.settings"),
            "brauzer" to listOf("chrome", "browser", "internet"),
            "internet" to listOf("chrome", "browser"),
            "xabar" to listOf("messenger", "telegram", "whatsapp", "sms", "messages"),
            "telefon" to listOf("dialer", "phone", "telefon"),
            "qo'ng'iroq" to listOf("dialer", "phone"),
            "kalendar" to listOf("calendar"),
            "kalkulyator" to listOf("calculator", "hisob"),
            "soat" to listOf("clock", "watch", "soat"),
            "xarid" to listOf("aliexpress", "amazon", "uzum", "market"),
        )
    }
}
