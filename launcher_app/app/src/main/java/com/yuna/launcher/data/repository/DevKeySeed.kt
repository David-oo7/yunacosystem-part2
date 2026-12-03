package com.yuna.launcher.data.repository

import android.content.Context
import android.content.pm.ApplicationInfo
import android.util.Log
import com.yuna.launcher.domain.repository.SettingsRepository
import java.io.File

/**
 * FAQAT DEVELOPER yo'li: kompyuterdagi `.env` kalitini telefonga APK'ga
 * KO'MASDAN yetkazib berish.
 *
 * Nima uchun bunday? Prompt 5-bo'lim talabi: API kaliti kodda, resurslarda,
 * APK ichida va loglarda bo'lmasligi kerak. Shuning uchun kalit
 * Gradle/BuildConfig orqali APK'ga "ko'milmaydi" - uni faqat ishga tushirish
 * vaqtida ilovaning o'z xususiy katalogiga (`files/dev_ai_seed.txt`)
 * tashlaymiz (`adb run-as`, bu faqat debuggable ilovalarda ishlaydi).
 *
 * Ilova fayldagi kalitni bir marta o'qib, [SecretStore] orqali shifrlangan
 * xotiraga ko'chiradi, keyin faylni BUTUNLAY O'CHIRADI. Release (nologgable)
 * build'da bu kod umuman ishlamaydi.
 */
class DevKeySeed(private val context: Context) {

    private val appContext = context.applicationContext
    private val seedFile = File(appContext.filesDir, FILE_NAME)

    /**
     * Seed fayli bo'lsa qo'llaydi. @return true - kalit saqlandi.
     *
     * [settingsRepository] orqali base URL/model ham yangilanadi (ular maxfiy
     * emas, lekin bir joyda yozib yuborish qulay).
     */
    suspend fun importIfPresent(settingsRepository: SettingsRepository): Boolean {
        if (!seedFile.isFile) return false

        if (!isDebuggable()) {
            // Xavfsizlik: release build bunday faylni hech qachon o'qimaydi,
            // lekin qolib ketmasa ham yo'q qiladi.
            seedFile.delete()
            Log.w(TAG, "Release build: seed fayli o'qilmay, o'chirildi")
            return false
        }

        val parsed = runCatching { parse(seedFile.readLines()) }.getOrDefault(emptyMap())
        // Maxfiy matn diskda ortiqcha yotib qolmasin - o'qishdan keyin darhol.
        val deleted = seedFile.delete()

        val key = parsed[FIELD_KEY].orEmpty()
        if (key.isBlank()) {
            Log.w(TAG, "Seed faylida $FIELD_KEY yo'q - e'tiborsiz qoldirildi")
            return false
        }
        settingsRepository.saveApiKey(key)

        val baseUrl = parsed[FIELD_BASE_URL].orEmpty()
        val model = parsed[FIELD_MODEL].orEmpty()
        if (baseUrl.isNotBlank() || model.isNotBlank()) {
            settingsRepository.update { s ->
                s.copy(
                    aiBaseUrl = baseUrl.ifBlank { s.aiBaseUrl },
                    aiModel = model.ifBlank { s.aiModel },
                )
            }
        }
        Log.i(
            TAG,
            "Dev seed qo'llanildi: model=${model.ifBlank { "(o'zgarmadi)" }} " +
                "kalit_uzunligi=${key.length} fayl_o'chirildi=$deleted",
        )
        return true
    }

    private fun isDebuggable(): Boolean =
        (appContext.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE) != 0

    private fun parse(lines: List<String>): Map<String, String> =
        lines.mapNotNull { raw ->
            val line = raw.trim()
            val i = line.indexOf('=')
            if (i <= 0 || line.startsWith("#")) null
            else line.substring(0, i).trim().lowercase() to line.substring(i + 1).trim()
        }.toMap()

    internal companion object {
        const val FILE_NAME = "dev_ai_seed.txt"
        const val FIELD_KEY = "api_key"
        const val FIELD_BASE_URL = "base_url"
        const val FIELD_MODEL = "model"
        private const val TAG = "YunaDevSeed"
    }
}
