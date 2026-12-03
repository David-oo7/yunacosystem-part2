package com.yuna.launcher.data.repository

import android.content.Context
import android.util.Log
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import java.io.File

/**
 * API kaliti kabi maxfiy qiymatlar uchun xavfsiz saqlagich.
 *
 * Siyosat (prompt 5-bo'lim): kalit HECH QANDAY kod, resurs yoki APK ichiga
 * yozilmaydi; faqat foydalanuvchi kiritadi va EncryptedSharedPreferences'da
 * (AES-256-GCM master key bilan) saqlanadi. Qurilma keksiy kalitni buzsa,
 * ma'lumot xavfsizlik uchun o'qilmaydi va qayta kiritish so'raladi.
 */
class SecretStore(context: Context) {

    private val prefsFile = File(context.applicationContext.filesDir, PREFS_NAME)

    private val prefs by lazy {
        try {
            val masterKey = MasterKey.Builder(context.applicationContext)
                .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
                .build()
            EncryptedSharedPreferences.create(
                context.applicationContext,
                PREFS_NAME,
                masterKey,
                EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
                EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
            )
        } catch (exc: Exception) {
            // Xavfsizlik talabi: shifrlash ishlamasa, oddiy matnda saqlamaymiz.
            Log.w(TAG, "EncryptedSharedPreferences yaratib bo'lmadi", exc)
            null
        }
    }

    fun getString(key: String): String = try {
        prefs?.getString(key, "").orEmpty()
    } catch (exc: Exception) {
        Log.w(TAG, "Maxfiy qiymatni o'qib bo'lmadi: $key", exc)
        ""
    }

    /** [value] bo'saq - kalit o'chiriladi. */
    fun putString(key: String, value: String) {
        val p = prefs ?: return
        try {
            if (value.isBlank()) p.edit().remove(key).apply() else p.edit().putString(key, value).apply()
        } catch (exc: Exception) {
            Log.w(TAG, "Maxfiy qiymatni saqlab bo'lmadi: $key", exc)
        }
    }

    fun erase() {
        try {
            prefs?.edit()?.clear()?.apply()
            prefsFile.delete()
        } catch (exc: Exception) {
            Log.w(TAG, "Maxfiylar tozalanmadi", exc)
        }
    }

    internal companion object {
        const val TAG = "YunaSecret"
        const val PREFS_NAME = "yuna_secrets"
        const val KEY_AI_API = "ai_api_key"
        /** Laptop hub'iga ulanish tokeni (AGENT_TOKEN bilan bir xil bo'lishi shart). */
        const val KEY_HUB_TOKEN = "hub_token"
        /** Qulf ekrani PIN'i (bo'sh -> qulf yoqilmagan). Shifrlab saqlanadi. */
        const val KEY_LOCK_PIN = "lock_pin"
    }
}
