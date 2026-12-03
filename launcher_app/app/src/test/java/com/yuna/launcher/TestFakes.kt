package com.yuna.launcher

import com.yuna.launcher.assistant.AppGateway
import com.yuna.launcher.assistant.HubGateway
import com.yuna.launcher.assistant.HubResult
import com.yuna.launcher.assistant.SpeechSink
import com.yuna.launcher.assistant.online.HttpResp
import com.yuna.launcher.assistant.online.HttpTransport
import com.yuna.launcher.domain.model.AppInfo
import com.yuna.launcher.domain.model.AssistantSettings
import com.yuna.launcher.domain.model.ChatMessage
import com.yuna.launcher.domain.model.DocFile
import com.yuna.launcher.domain.model.DocKind
import com.yuna.launcher.domain.model.FavoriteApp
import com.yuna.launcher.domain.model.MessageRole
import com.yuna.launcher.domain.model.Note
import com.yuna.launcher.domain.model.ReplySource
import com.yuna.launcher.domain.repository.AppRepository
import com.yuna.launcher.domain.repository.ChatRepository
import com.yuna.launcher.domain.repository.NoteRepository
import com.yuna.launcher.domain.repository.SettingsRepository
import com.yuna.launcher.platform.LaunchResult
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.map

/**
 * JVM unit testlarda ishlatiladigan sun'iy (Android'siz) bog'liqliklar.
 * Maqsad - AssistantEngine/Router mantig'ini qurilmagacha yetmasdan tekshirish.
 */
class FakeChatRepository : ChatRepository {
    val stored = ArrayList<ChatMessage>()
    private val tick = MutableSharedFlow<Unit>(extraBufferCapacity = 4)

    override fun messages(conversationId: Long): Flow<List<ChatMessage>> =
        tick.map { stored.filter { it.conversationId == conversationId } }

    override suspend fun append(
        conversationId: Long,
        role: MessageRole,
        text: String,
        source: ReplySource,
    ): Long {
        stored += ChatMessage(
            id = (stored.size + 1).toLong(),
            conversationId = conversationId,
            role = role,
            text = text,
            createdAt = 1_000L + stored.size,
            source = source,
        )
        tick.tryEmit(Unit)
        return stored.size.toLong()
    }

    override suspend fun ensureActiveConversation(): Long = 1L

    override suspend fun recentContext(conversationId: Long, limit: Int): List<ChatMessage> =
        stored.filter { it.conversationId == conversationId }.takeLast(limit).reversed()

    override suspend fun clearAllMessages() {
        stored.clear()
        tick.tryEmit(Unit)
    }
}

class FakeSettingsRepository(initial: AssistantSettings = AssistantSettings()) : SettingsRepository {
    private val flow = MutableStateFlow(initial)
    override val settings: StateFlow<AssistantSettings> = flow.asStateFlow()
    var apiKey: String = ""
    var hubToken: String = ""
    var prefs: MutableMap<String, String> = mutableMapOf()

    override suspend fun update(transform: (AssistantSettings) -> AssistantSettings) {
        flow.value = transform(flow.value)
    }

    override suspend fun saveApiKey(key: String) {
        apiKey = key
    }

    override suspend fun readApiKey(): String = apiKey

    override fun isApiKeySet(): Boolean = apiKey.isNotBlank()

    override suspend fun saveHubToken(token: String) {
        hubToken = token
    }

    override suspend fun readHubToken(): String = hubToken

    override fun isHubTokenSet(): Boolean = hubToken.isNotBlank()

    override suspend fun setPreference(key: String, value: String) {
        prefs[key] = value
    }

    override suspend fun preference(key: String, default: String): String = prefs[key] ?: default
}

class FakeAppRepository(
    private val apps: List<AppInfo> = emptyList(),
) : AppRepository {
    private val favs = MutableStateFlow<List<FavoriteApp>>(emptyList())

    override suspend fun installedApps(query: String): List<AppInfo> {
        val needle = query.trim().lowercase()
        return if (needle.isEmpty()) apps else apps.filter { it.searchKey.contains(needle) }
    }

    override fun favorites(): Flow<List<FavoriteApp>> = favs.asStateFlow()

    override suspend fun toggleFavorite(app: AppInfo) {
        val current = favs.value
        favs.value = if (current.any { it.packageName == app.packageName }) {
            current.filterNot { it.packageName == app.packageName }
        } else {
            current + FavoriteApp(app.packageName, app.label, current.size)
        }
    }

    override suspend fun favoritePackages(): Set<String> = favs.value.map { it.packageName }.toSet()
}

class FakeGateway(
    var apps: List<AppInfo> = emptyList(),
    var launchResult: LaunchResult = LaunchResult.OK,
    var settingsPkg: String? = "com.android.settings",
    var documents: List<DocFile> = emptyList(),
    var openDocResult: LaunchResult = LaunchResult.OK,
) : AppGateway {
    val launched = ArrayList<String>()
    var systemSettingsOpened = 0
    var homeSettingsOpened = 0

    /** Ovozli eslatma testlari uchun yozib boriladi. */
    data class RecordedReminder(val text: String, val timeAt: Long, val repeatDaily: Boolean)
    val reminders = ArrayList<RecordedReminder>()
    var reminderResult = true

    /** Hujjat (Word/Excel/PDF) testlari uchun. */
    val openedDocs = ArrayList<String>()
    var lastDocKind: DocKind? = null
    var lastDocNameHint: String? = null

    /** Word eksport + kamera (vision) testlari uchun sozlanadigan holat. */
    var wordSaveMessage = "Saqlandi: reja.docx (Documents/Yuna)"
    var lastWordTitle: String? = null
    var lastWordText: String? = null
    var cameraGranted = false
    var photoBytes: ByteArray? = null

    override fun launch(app: AppInfo): LaunchResult {
        launched += app.packageName
        return launchResult
    }

    override fun openSystemSettings(): LaunchResult {
        systemSettingsOpened++
        return launchResult
    }

    override fun openHomeSettings(): LaunchResult {
        homeSettingsOpened++
        return LaunchResult.OK
    }

    override fun settingsPackage(): String? = settingsPkg

    override suspend fun allApps(): List<AppInfo> = apps

    override suspend fun addReminder(text: String, timeAt: Long, repeatDaily: Boolean): Boolean {
        reminders += RecordedReminder(text, timeAt, repeatDaily)
        return reminderResult
    }

    override suspend fun findDocuments(kind: DocKind, nameHint: String?, limit: Int): List<DocFile> {
        lastDocKind = kind
        lastDocNameHint = nameHint
        val byKind = if (kind == DocKind.ALL) documents else documents.filter { it.mime.contains(kind.name.lowercase()) }
        val filtered = if (nameHint.isNullOrBlank()) byKind else byKind.filter { it.name.contains(nameHint, true) }
        return filtered.take(limit)
    }

    override fun openDocument(doc: DocFile): LaunchResult {
        openedDocs += doc.name
        return openDocResult
    }

    override suspend fun createWord(title: String, text: String): String {
        lastWordTitle = title
        lastWordText = text
        return wordSaveMessage
    }

    override fun hasCameraPermission(): Boolean = cameraGranted

    override suspend fun capturePhoto(): ByteArray? = photoBytes
}

class FakeSpeech : SpeechSink {
    val spoken = ArrayList<String>()
    var stopCount = 0
    override fun speak(text: String) {
        spoken += text
    }

    override fun stopSpeaking() {
        stopCount++
    }
}

/** So'rovni tarmoqqa chiqmaydigan transport (test stendi). */
class FakeTransport(
    var status: Int = 200,
    var body: String = OK_BODY,
    var failure: Exception? = null,
) : HttpTransport {
    var lastUrl: String = ""
    var lastBody: String = ""
    var lastApiKey: String = ""
    var calls: Int = 0

    override fun postJson(url: String, jsonBody: String, apiKey: String, timeoutMs: Int): HttpResp {
        calls++
        lastUrl = url
        lastBody = jsonBody
        lastApiKey = apiKey
        failure?.let { throw it }
        return HttpResp(status, body)
    }

    companion object {
        const val OK_BODY =
            """{"choices":[{"message":{"content":"Salom! Men Yuna."}}],"usage":{"total_tokens":9}}"""
    }
}

fun app(pkg: String, label: String, activity: String = "$pkg.MainActivity") =
    AppInfo(packageName = pkg, activityName = activity, label = label)

/** Xotira (notes) repository'ining in-memory fake'i (LaptopDataSync testlari uchun). */
class FakeNoteRepository : NoteRepository {
    private val items = ArrayList<Note>()
    private var nextId = 1L

    override suspend fun add(text: String): Long {
        val id = nextId++
        items += Note(id = id, text = text, createdAt = id, syncedAt = 0L)
        return id
    }

    override suspend fun unsynced(): List<Note> = items.filter { it.syncedAt == 0L }.sortedBy { it.id }

    override suspend fun markSynced(ids: List<Long>) {
        ids.toSet().let { set ->
            items.replaceAll { if (it.id in set) it.copy(syncedAt = 999L) else it }
        }
    }

    override suspend fun countUnsynced(): Int = items.count { it.syncedAt == 0L }

    /** Test tekshiruvi uchun barcha xotiralar. */
    fun all(): List<Note> = items.toList()
}

/** [HubGateway] fake'i - pushMemories natijasini oldindan belgilash mumkin. */
class FakeHubGateway(
    var result: HubResult = HubResult.Synced(0),
) : HubGateway {
    var lastHost: String = ""
    var lastUserId: String = ""
    var lastMemories: List<Map<String, Any?>> = emptyList()
    var pushCalls = 0

    override suspend fun pushMemories(
        host: String,
        port: Int,
        token: String,
        userId: String,
        memories: List<Map<String, Any?>>,
        timeoutMs: Int,
    ): HubResult {
        pushCalls++
        lastHost = host
        lastUserId = userId
        lastMemories = memories
        return if (result is HubResult.Synced) HubResult.Synced(memories.size) else result
    }
}
