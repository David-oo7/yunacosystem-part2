package com.yuna.launcher.domain.repository

import com.yuna.launcher.domain.model.AppInfo
import com.yuna.launcher.domain.model.AssistantSettings
import com.yuna.launcher.domain.model.ChatMessage
import com.yuna.launcher.domain.model.FavoriteApp
import com.yuna.launcher.domain.model.MessageRole
import com.yuna.launcher.domain.model.Note
import com.yuna.launcher.domain.model.ReplySource
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.StateFlow

/** Suhbat tarixi va kontekst (Room implementatsiyasi data/repository'da). */
interface ChatRepository {
    /** Berilgan suhbat xabatlari o'zgarib turadigan ro'yxati. */
    fun messages(conversationId: Long): Flow<List<ChatMessage>>

    /** Xabtni saqlaydi va id qaytaradi. */
    suspend fun append(
        conversationId: Long,
        role: MessageRole,
        text: String,
        source: ReplySource,
    ): Long

    /** Faol suhbat id'sini qaytaradi (bo'lmasa yaratadi). */
    suspend fun ensureActiveConversation(): Long

    /** So'nggi [limit] ta xabar - AI konteksti uchun (eskidan yangiga). */
    suspend fun recentContext(conversationId: Long, limit: Int): List<ChatMessage>

    /** Butun tarixni o'chiradi (Maxfiylik > "Ma'lumotlarni tozalash"). */
    suspend fun clearAllMessages()
}

/** Sozlamalar + maxfiy API kaliti saqlagich. */
interface SettingsRepository {
    val settings: StateFlow<AssistantSettings>

    suspend fun update(transform: (AssistantSettings) -> AssistantSettings)

    /** Kalit EncryptedSharedPreferences'da saqlanadi; bo'saq [key] o'chiriladi. */
    suspend fun saveApiKey(key: String)

    suspend fun readApiKey(): String

    /** Kalit sozlanganmi (UI faqat shu holatni ko'rsatadi, kalitni emas). */
    fun isApiKeySet(): Boolean

    /** Laptop hub tokeni (EncryptedSharedPreferences); bo'saq o'chiriladi. */
    suspend fun saveHubToken(token: String)

    suspend fun readHubToken(): String

    fun isHubTokenSet(): Boolean

    suspend fun setPreference(key: String, value: String)

    suspend fun preference(key: String, default: String = ""): String
}

/** O'rnatilgan ilovalar va sevimlilar. */
interface AppRepository {
    /** Package visibility doirasidagi barcha ochib bo'ladigan ilovalar. */
    suspend fun installedApps(query: String = ""): List<AppInfo>

    fun favorites(): Flow<List<FavoriteApp>>

    /** [packageName] sevimlilar ro'yxatiga qo'shiladi yoki olib tashlanadi. */
    suspend fun toggleFavorite(app: AppInfo)

    suspend fun favoritePackages(): Set<String>
}

/**
 * Mahalliy xotira (notes) - "eslab qol" buyrug'i bilan saqlanadi va Tailscale
 * ulanganda MEM_PUSH orqali laptopga uzatiladi (syncedAt belgisi bilan).
 */
interface NoteRepository {
    /** Yangi xotirani qo'shadi (syncedAt=0 - hali yuborilmagan) va id qaytaradi. */
    suspend fun add(text: String): Long

    /** Hali laptopga yuborilmagan xotiralar (eng eski birinchi). */
    suspend fun unsynced(): List<Note>

    /** Berilgan id'larni "yuborildi" deb belgilaydi. */
    suspend fun markSynced(ids: List<Long>)

    /** Yuborilmagan xotiralar soni (UI/logginq uchun). */
    suspend fun countUnsynced(): Int
}
