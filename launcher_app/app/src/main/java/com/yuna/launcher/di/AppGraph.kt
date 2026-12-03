package com.yuna.launcher.di

import android.app.Application
import com.yuna.launcher.assistant.AppGateway
import com.yuna.launcher.assistant.AssistantEngine
import com.yuna.launcher.assistant.AssistantRouter
import com.yuna.launcher.assistant.HubGateway
import com.yuna.launcher.assistant.CommandRouter
import com.yuna.launcher.assistant.DefaultAssistantEngine
import com.yuna.launcher.assistant.YunaMemory
import com.yuna.launcher.assistant.offline.OfflineAssistant
import com.yuna.launcher.assistant.online.OnlineAI
import com.yuna.launcher.data.local.YunaDatabase
import com.yuna.launcher.data.local.toDomain
import com.yuna.launcher.data.local.toEntity
import com.yuna.launcher.data.repository.AppRepositoryImpl
import com.yuna.launcher.data.repository.ChatRepositoryImpl
import com.yuna.launcher.data.repository.DevKeySeed
import com.yuna.launcher.data.repository.SecretStore
import com.yuna.launcher.data.repository.SettingsRepositoryImpl
import com.yuna.launcher.data.repository.NoteRepositoryImpl
import com.yuna.launcher.domain.model.AppInfo
import com.yuna.launcher.domain.model.DocFile
import com.yuna.launcher.domain.model.DocKind
import com.yuna.launcher.domain.model.Reminder
import com.yuna.launcher.domain.repository.AppRepository
import com.yuna.launcher.domain.repository.ChatRepository
import com.yuna.launcher.domain.repository.SettingsRepository
import com.yuna.launcher.domain.repository.NoteRepository
import com.yuna.launcher.hub.HubClient
import com.yuna.launcher.hub.LaptopDataSync
import com.yuna.launcher.hub.SocketHubGateway
import com.yuna.launcher.platform.AppLauncher
import com.yuna.launcher.platform.DocumentsSource
import com.yuna.launcher.platform.HomeRoleHelper
import com.yuna.launcher.platform.InstalledAppsSource
import com.yuna.launcher.platform.LaunchResult
import com.yuna.launcher.platform.NetworkMonitor
import com.yuna.launcher.platform.ReminderScheduler
import com.yuna.launcher.platform.WallpaperSource
import com.yuna.launcher.voice.VoiceManager
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.filter
import kotlinx.coroutines.launch

/**
 * Qo'l bilan yig'iladigan DI grafi (Hilt/Koin ishlatilmagan - prompt 10-bo'lim:
 * "keraksiz murakkablik qo'shma"). Bitta application-scoped obyekt barcha
 * yordamchilarni bir marta yaratadi va lazy holda ulaydi.
 */
class AppGraph(val app: Application) {

    val scope: CoroutineScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    val database: YunaDatabase by lazy { YunaDatabase.create(app) }
    val secrets: SecretStore by lazy { SecretStore(app) }

    val settingsRepository: SettingsRepository by lazy {
        SettingsRepositoryImpl(database, secrets, scope)
    }
    val chatRepository: ChatRepository by lazy { ChatRepositoryImpl(database) }
    val noteRepository: NoteRepository by lazy { NoteRepositoryImpl(database) }

    val installedAppsSource: InstalledAppsSource by lazy { InstalledAppsSource(app) }
    val appRepository: AppRepository by lazy {
        AppRepositoryImpl(installedAppsSource, database)
    }

    /**
     * Developer seed (faqat debug build): `.env` kaliti APK'siz yetkaziladi -
     * yozuv `scripts/seed_dev_key.ps1` orqali qilinadi.
     */
    val devKeySeed: DevKeySeed by lazy { DevKeySeed(app) }
    private var devSeedChecked = false

    val appLauncher: AppLauncher by lazy { AppLauncher(app) }
    val networkMonitor: NetworkMonitor by lazy { NetworkMonitor(app) }
    val wallpaperSource: WallpaperSource by lazy { WallpaperSource(app) }
    val homeRoleHelper: HomeRoleHelper by lazy { HomeRoleHelper(app) }
    val voiceManager: VoiceManager by lazy { VoiceManager(app) }
    val reminderScheduler: ReminderScheduler by lazy { ReminderScheduler(app) }
    val documentsSource: DocumentsSource by lazy { DocumentsSource(app) }

    // ---- AI yordamchi qatlami ----
    val commandRouter: CommandRouter by lazy { CommandRouter() }
    val offlineAssistant: OfflineAssistant by lazy { OfflineAssistant() }
    val onlineAI: OnlineAI by lazy { OnlineAI() }
    val yunaMemory: YunaMemory by lazy {
        YunaMemory(chatRepository, settingsRepository, appRepository)
    }
    val assistantRouter: AssistantRouter by lazy {
        AssistantRouter(commandRouter, offlineAssistant, yunaMemory)
    }
    val gateway: AppGateway by lazy {
        PlatformGateway(installedAppsSource, appLauncher, database, reminderScheduler, documentsSource, app)
    }
    /** Laptop assistant (Tailscale hub) gateway - socket mijozni IO'da boshqaradi. */
    val hubClient: HubClient by lazy {
        HubClient(SocketHubGateway.deviceId(app), android.os.Build.MODEL ?: "Yuna telefon")
    }
    val hubGateway: HubGateway by lazy { SocketHubGateway(hubClient) }

    /**
     * Tailscale orqali FAQAT xotira (notes) uzatish orkestri. Chat bu yerdan
     * o'tmaydi; "eslab qol" dinganlar Room'ga yozilib, ulanganda MEM_PUSH
     * bilan laptopga uzatiladi.
     */
    val laptopDataSync: LaptopDataSync by lazy {
        LaptopDataSync(noteRepository, settingsRepository, hubGateway, isOnline = { networkMonitor.isOnlineNow() })
    }
    val assistantEngine: AssistantEngine by lazy {
        DefaultAssistantEngine(
            memory = yunaMemory,
            router = assistantRouter,
            onlineAI = onlineAI,
            offline = offlineAssistant,
            settingsRepo = settingsRepository,
            gateway = gateway,
            speech = voiceManager,
            scope = scope,
            isOnlineProvider = { networkMonitor.isOnlineNow() },
            dataSync = laptopDataSync,
        )
    }

    /** Activity onStart'da: tarmoq kuzatuvi (ovoza sync bir marta ochiladi). */
    fun onStart() {
        networkMonitor.start()
        if (!voiceSyncStarted) {
            voiceSyncStarted = true
            scope.launch {
                settingsRepository.settings.collect { s -> voiceManager.applySettings(s) }
            }
        }
        // Xotira (notes) uzatish: bir marta navbatni tekshir + tarmoq qayta
        // tiklanganda (Tailscale ulanganda) yuborilmaganlarni yubor.
        if (!dataSyncStarted) {
            dataSyncStarted = true
            scope.launch { runCatching { laptopDataSync.flushPending() } }
            scope.launch {
                // StateFlow allaqachon qiymat o'zgargandagina qaytaradi -
                // distinctUntilChanged shart emas (StateFlow'da no-effect).
                networkMonitor.online
                    .filter { it }
                    .collect { runCatching { laptopDataSync.flushPending() } }
            }
        }
        if (!devSeedChecked) {
            devSeedChecked = true
            scope.launch { runCatching { devKeySeed.importIfPresent(settingsRepository) } }
        }
        if (!remindersResynced) {
            remindersResynced = true
            // Jarayon qayta tiklanib alarmlar yo'qolgan bo'lishi mumkin -
            // barcha kelgusi eslatmalarni qayta jadvalaymiz (idempotent).
            scope.launch {
                runCatching {
                    val now = System.currentTimeMillis()
                    database.reminderDao().all()
                        .map { it.toDomain() }
                        .filter { it.timeAt > now || it.repeatDaily }
                        .forEach { reminderScheduler.schedule(it) }
                }
            }
        }
    }

    fun onStop() {
        networkMonitor.stop()
    }

    private var remindersResynced = false

    /**
     * Maxfiylik > "Ma'lumotlarni tozalash": barcha mahalliy ma'lumot va
     * shifrlangan kalitlar o'chiriladi (prompt 8-bo'lim).
     */
    fun wipeAll(onDone: () -> Unit) {
        scope.launch {
            runCatching { database.clearAllTables() }
            secrets.erase()
            voiceManager.stopSpeaking()
            // Ovoz profili ham butunlay o'chirilsin (maxfiylik talabi):
            // fon tinglagichi to'xtaydi, sessiya holati va namuna fayli
            // (wake_yuna.bin) yo'q qiladi - aks holda "tozalash"dan keyin
            // ham ovozingiz telefonda qolib ketar edi.
            runCatching {
                com.yuna.launcher.voice.WakeService.stop(app)
                com.yuna.launcher.voice.SpeakerSession.clear()
                com.yuna.launcher.voice.WakeWordStore(app).clear()
            }
            onDone()
        }
    }

    /** Yangi ilova o'rnatilganda keshni yangilash. */
    fun refreshApps() {
        installedAppsSource.invalidate()
    }

    private var voiceSyncStarted = false

    /** Xotira (notes) uzatish kuzatuvi bir marta ochilsin deb. */
    private var dataSyncStarted = false
}

/** [AppGateway] implementatsiyasi - PackageManager + Intent'lar. */
class PlatformGateway(
    private val appsSource: InstalledAppsSource,
    private val launcher: AppLauncher,
    private val database: YunaDatabase,
    private val reminderScheduler: ReminderScheduler,
    private val documentsSource: DocumentsSource,
    private val context: android.content.Context,
) : AppGateway {

    override fun launch(app: AppInfo): LaunchResult = launcher.launch(app)

    override fun openSystemSettings(): LaunchResult = launcher.openSystemSettings()

    override fun openHomeSettings(): LaunchResult = launcher.openHomeSettings()

    override fun settingsPackage(): String? = launcher.settingsPackage()

    override suspend fun allApps(): List<AppInfo> = appsSource.load()

    /**
     * Ovozli eslatma: Room'ga yozib, AlarmManager'ga jadvalaydi. UI'dagi
     * "Eslatmalar" ro'yxati shu jadvalni kuzatadi (observeAll).
     */
    override suspend fun addReminder(text: String, timeAt: Long, repeatDaily: Boolean): Boolean =
        runCatching {
            val dao = database.reminderDao()
            val id = dao.insert(
                Reminder(text = text, timeAt = timeAt, repeatDaily = repeatDaily).toEntity(),
            )
            dao.byId(id)?.let { reminderScheduler.schedule(it.toDomain()) }
            true
        }.getOrDefault(false)

    /** Telefon xotirasidagi hujjatlarni MediaStore orqali topadi. */
    override suspend fun findDocuments(kind: DocKind, nameHint: String?, limit: Int): List<DocFile> =
        documentsSource.find(kind, nameHint, limit)

    /** Hujjatni tashqi ko'ruvchi ilovada ochadi. */
    override fun openDocument(doc: DocFile): LaunchResult = documentsSource.open(doc)

    /** Matnni .docx qilib `Documents/Yuna` ga saqlaydi (WordDoc - sof Kotlin). */
    override suspend fun createWord(title: String, text: String): String {
        val safeTitle = title.ifBlank { "Yuna_reja" }.sanitizeName()
        val docName = if (safeTitle.endsWith(".docx")) safeTitle else "$safeTitle.docx"
        val bytes = com.yuna.launcher.platform.doc.WordDoc.build("# $safeTitle\n\n${text.trim()}")
        return documentsSource.saveDocx(docName, bytes)
    }

    override fun hasCameraPermission(): Boolean =
        com.yuna.launcher.platform.CameraCapture.hasPermission(context)

    /** Kameradan kadr olib, 1024px gacha kichraytirilgan JPEG baytlarini qaytaradi. */
    override suspend fun capturePhoto(): ByteArray? =
        kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
            val file = com.yuna.launcher.platform.CameraCapture.capture(context) ?: return@withContext null
            runCatching {
                val raw = android.graphics.BitmapFactory.decodeFile(file.absolutePath)
                    ?: return@withContext file.readBytes()
                val longSide = maxOf(raw.width, raw.height)
                val scaled = if (longSide <= 1024) raw else {
                    val f = 1024f / longSide
                    android.graphics.Bitmap.createScaledBitmap(
                        raw, (raw.width * f).toInt().coerceAtLeast(1),
                        (raw.height * f).toInt().coerceAtLeast(1), true,
                    )
                }
                val bos = java.io.ByteArrayOutputStream()
                scaled.compress(android.graphics.Bitmap.CompressFormat.JPEG, 78, bos)
                bos.toByteArray()
            }.getOrElse { runCatching { file.readBytes() }.getOrNull() }
        }

    /** Fayl nomidagi xavfsiz bo'lmagan belgilarni tashlab yuboradi. */
    private fun String.sanitizeName(): String = this
        .replace(Regex("[^A-Za-z0-9 _.\\-]"), "")
        .trim()
        .ifBlank { "Yuna_reja" }
}
