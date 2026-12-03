package com.yuna.launcher.data.repository

import com.yuna.launcher.data.local.ChatMessageEntity
import com.yuna.launcher.data.local.ConversationEntity
import com.yuna.launcher.data.local.FavoriteAppEntity
import com.yuna.launcher.data.local.NoteEntity
import com.yuna.launcher.data.local.UserPreferenceEntity
import com.yuna.launcher.data.local.YunaDatabase
import com.yuna.launcher.data.local.toDomain
import com.yuna.launcher.data.local.toEntity
import com.yuna.launcher.domain.model.AppInfo
import com.yuna.launcher.domain.model.AssistantSettings
import com.yuna.launcher.domain.model.ChatMessage
import com.yuna.launcher.domain.model.FavoriteApp
import com.yuna.launcher.domain.model.MessageRole
import com.yuna.launcher.domain.model.Note
import com.yuna.launcher.domain.model.ReplySource
import com.yuna.launcher.domain.repository.AppRepository
import com.yuna.launcher.domain.repository.ChatRepository
import com.yuna.launcher.domain.repository.NoteRepository
import com.yuna.launcher.domain.repository.SettingsRepository
import com.yuna.launcher.platform.InstalledAppsSource
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/** Room asosidagi suhbat tarixi. */
class ChatRepositoryImpl(
    private val db: YunaDatabase,
    private val clock: () -> Long = System::currentTimeMillis,
) : ChatRepository {

    private val chatDao = db.chatDao()
    private val convDao = db.conversationDao()

    override fun messages(conversationId: Long): Flow<List<ChatMessage>> =
        chatDao.observe(conversationId).map { list -> list.map { it.toDomain() } }

    override suspend fun append(
        conversationId: Long,
        role: MessageRole,
        text: String,
        source: ReplySource,
    ): Long {
        val now = clock()
        val id = chatDao.insert(
            ChatMessageEntity(
                conversationId = conversationId,
                role = role.name.lowercase(),
                text = text,
                createdAt = now,
                source = source.name.lowercase(),
            )
        )
        convDao.touch(conversationId, now)
        return id
    }

    override suspend fun ensureActiveConversation(): Long =
        convDao.newest()?.id ?: run {
            val now = clock()
            convDao.insert(
                ConversationEntity(title = "Yuna suhbati", createdAt = now, updatedAt = now)
            )
        }

    override suspend fun recentContext(conversationId: Long, limit: Int): List<ChatMessage> =
        chatDao.recent(conversationId, limit).asReversed().map { it.toDomain() }

    override suspend fun clearAllMessages() {
        chatDao.deleteAll()
    }
}

/** Sozlamalar: Room (oddiy qiymatlar) + SecretStore (API kaliti). */
class SettingsRepositoryImpl(
    private val db: YunaDatabase,
    private val secrets: SecretStore,
    appScope: CoroutineScope,
) : SettingsRepository {

    private val dao = db.settingsDao()
    private val prefsDao = db.preferenceDao()
    private val writeMutex = Mutex()

    override val settings: StateFlow<AssistantSettings> = dao.observe()
        .map { row -> row?.toDomain() ?: AssistantSettings() }
        .stateIn(appScope, SharingStarted.Eagerly, AssistantSettings())

    override suspend fun update(transform: (AssistantSettings) -> AssistantSettings) =
        writeMutex.withLock {
            val current = dao.get()?.toDomain() ?: settings.value
            dao.put(transform(current).toEntity())
        }

    override suspend fun saveApiKey(key: String) {
        secrets.putString(SecretStore.KEY_AI_API, key.trim())
    }

    override suspend fun readApiKey(): String = secrets.getString(SecretStore.KEY_AI_API)

    override suspend fun saveHubToken(token: String) {
        secrets.putString(SecretStore.KEY_HUB_TOKEN, token.trim())
    }

    override suspend fun readHubToken(): String = secrets.getString(SecretStore.KEY_HUB_TOKEN)

    override fun isHubTokenSet(): Boolean = secrets.getString(SecretStore.KEY_HUB_TOKEN).isNotBlank()

    override suspend fun setPreference(key: String, value: String) {
        prefsDao.put(UserPreferenceEntity(key = key, value = value, updatedAt = System.currentTimeMillis()))
    }

    override suspend fun preference(key: String, default: String): String =
        prefsDao.get(key)?.value ?: default

    /** Kalit UI'da ko'rsatilmaydi: faqat "sozlangan/sozlanmagan" holati. */
    override fun isApiKeySet(): Boolean = secrets.getString(SecretStore.KEY_AI_API).isNotBlank()
}

/**
 * Room asosidagi mahalliy xotira (notes). "eslab qol" bilan qo'shiladi,
 * Tailscale ulanganda LaptopDataSync unsynced() larni yuborib markSynced qiladi.
 */
class NoteRepositoryImpl(
    private val db: YunaDatabase,
    private val clock: () -> Long = System::currentTimeMillis,
) : NoteRepository {

    private val noteDao = db.noteDao()

    override suspend fun add(text: String): Long {
        val clean = text.trim()
        return noteDao.insert(NoteEntity(text = clean, createdAt = clock(), syncedAt = 0L))
    }

    override suspend fun unsynced(): List<Note> = noteDao.unsynced().map { it.toDomain() }

    override suspend fun markSynced(ids: List<Long>) {
        if (ids.isNotEmpty()) noteDao.markSynced(ids, clock())
    }

    override suspend fun countUnsynced(): Int = noteDao.countUnsynced()
}

/** O'rnatilgan ilovalar (PackageManager) + sevimlilar (Room). */
class AppRepositoryImpl(
    private val appsSource: InstalledAppsSource,
    private val db: YunaDatabase,
) : AppRepository {

    private val favDao = db.favoriteDao()

    override suspend fun installedApps(query: String): List<AppInfo> {
        val all = appsSource.load()
        val q = query.trim().lowercase()
        if (q.isEmpty()) return all
        return all.filter { it.searchKey.contains(q) || it.packageName.lowercase().contains(q) }
    }

    override fun favorites(): Flow<List<FavoriteApp>> =
        favDao.observe().map { list -> list.map { FavoriteApp(it.packageName, it.label, it.position) } }

    override suspend fun toggleFavorite(app: AppInfo) {
        val existing = favDao.packages()
        if (existing.contains(app.packageName)) {
            favDao.remove(app.packageName)
        } else {
            favDao.put(
                FavoriteAppEntity(
                    packageName = app.packageName,
                    label = app.label,
                    position = favDao.nextPosition(),
                )
            )
        }
    }

    override suspend fun favoritePackages(): Set<String> = favDao.packages().toSet()
}
