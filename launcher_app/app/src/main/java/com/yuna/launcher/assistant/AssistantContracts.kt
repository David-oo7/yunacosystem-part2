package com.yuna.launcher.assistant

import com.yuna.launcher.domain.model.AppInfo
import com.yuna.launcher.domain.model.AssistantSettings
import com.yuna.launcher.domain.model.ChatMessage
import com.yuna.launcher.domain.model.DocFile
import com.yuna.launcher.domain.model.DocKind
import com.yuna.launcher.domain.model.YunaState
import kotlinx.coroutines.flow.StateFlow

/** Yuna holat mashinasi - qahramon animatsiyasi va UI shu holatga bog'lanadi. */
sealed interface AssistantState {
    val characterState: YunaState

    data object Idle : AssistantState {
        override val characterState = YunaState.IDLE
    }

    /** Mikrofon tinglayapti. */
    data object Listening : AssistantState {
        override val characterState = YunaState.LISTENING
    }

    /** Javob kutilyapti (onlayn yoki oflayn). */
    data object Thinking : AssistantState {
        override val characterState = YunaState.THINKING
    }

    /** Javob ko'rsatilmoqda / o'qilmoqda. */
    data class Speaking(val text: String) : AssistantState {
        override val characterState = YunaState.SPEAKING
    }

    /** Xatolik - transient=true bo'lsa tarmoq uzilishi kabi vaqtinchalik holat. */
    data class Error(val message: String, val transient: Boolean = false) : AssistantState {
        override val characterState = YunaState.SURPRISED
    }

    /** Foydalanuvchi biror narsadan xursand bo'ldi (masalan ilova ochildi). */
    data class Happy(val text: String) : AssistantState {
        override val characterState = YunaState.HAPPY
    }
}

/** UI tomoniga uzatiladigan navigatsiya buyrug'i (launcher o'zi hal qiladi). */
sealed interface YunaEffect {
    data object ShowAppDrawer : YunaEffect
    data object OpenYunaSettings : YunaEffect
    data object OpenHomeChooser : YunaEffect

    /** Mikrofon ruxsati kerak - UI ActivityResultLauncher orqali so'raydi. */
    data object RequestMicPermission : YunaEffect

    /** Kamera ruxsati kerak - UI ActivityResultLauncher orqali so'raydi. */
    data object RequestCameraPermission : YunaEffect
    data class Toast(val message: String) : YunaEffect
}

/** Yuna javobi: matn + manba + UI effektlari. */
data class AssistantReply(
    val text: String,
    val source: com.yuna.launcher.domain.model.ReplySource,
    val effects: List<YunaEffect> = emptyList(),
)

/** So'rov rejimi: AUTO - tarmoq/AI sozlamasiga qarab tanlaydi. */
enum class RequestMode { AUTO, FORCE_ONLINE, FORCE_OFFLINE }

/**
 * Yuna yordamchining asosiy interfeysi (UI shu interfeysga bog'lanadi,
 * konkret AI provayderiga emas - prompt 5-bo'lim "interfeysdan mustaqil").
 */
interface AssistantEngine {
    val state: StateFlow<AssistantState>

    /** Matnli so'rovga javob (tarixni saqlaydi, zarur bo'lsa ovozda o'qiydi). */
    suspend fun respond(userText: String, mode: RequestMode = RequestMode.AUTO): AssistantReply

    /** Ilova buyruqlarini bajarishda ishlatiladi (masalan "YouTube'ni och"). */
    suspend fun runCommand(command: CommandRouter.Command): AssistantReply

    /** Mikrofon holati haqida xabar (UI/voice chaqiradi). */
    fun onListeningChanged(active: Boolean)

    /** Javobni ovozda o'qishni to'xtatish. */
    fun stopSpeaking()
}

/**
 * Platformaga bog'liq amallar uchun yupqa qatlam - AssistantEngine'ni
 * JVM'da test qila olish uchun Android konteksti o'tkazilmaydi.
 */
interface AppGateway {
    fun launch(app: AppInfo): com.yuna.launcher.platform.LaunchResult
    fun openSystemSettings(): com.yuna.launcher.platform.LaunchResult
    fun openHomeSettings(): com.yuna.launcher.platform.LaunchResult
    fun settingsPackage(): String?

    /** Ilovalar ro'yxati IO'da yig'iladi (launcher sekinlemasin). */
    suspend fun allApps(): List<AppInfo>

    /**
     * Ovozli eslatmani Room'ga saqlab, AlarmManager'ga jadvalaydi
     * (butunlay lokal). Muvaffaqiyatli bo'lsa true.
     */
    suspend fun addReminder(text: String, timeAt: Long, repeatDaily: Boolean): Boolean

    /**
     * Telefon xotirasidan (MediaStore) [kind] turidagi hujjatlarni topadi.
     * [nameHint] berilsa nom shu qismga mos kelishi kerak. Eng yangisi birinchi,
     * [limit] tagacha. Topilmasa bo'sh ro'yxat (Android IO'da bajariladi).
     */
    suspend fun findDocuments(kind: DocKind, nameHint: String?, limit: Int = 12): List<DocFile>

    /** Hujjatni tashqi ko'ruvchi/ochuvchi ilovada ochadi (ACTION_VIEW). */
    fun openDocument(doc: DocFile): com.yuna.launcher.platform.LaunchResult

    /**
     * Matnni (.docx) Word fayliga aylantirib `Documents/Yuna` ga saqlaydi.
     * Foydalanuvchiga ko'rsatiladigan natija xabari qaytadi (IO'da bajariladi).
     */
    suspend fun createWord(title: String, text: String): String

    /** Kamera ruxsati berilganmi (vision so'rovi oldidan tekshirish uchun). */
    fun hasCameraPermission(): Boolean

    /**
     * Kameradan bitta kadr oladi va JPEG baytlarini qaytaradi (ruxsat yo'q
     * yoki xato -> null). Blokllovchi kamera operatsiyasi IO'da yashiriladi.
     */
    suspend fun capturePhoto(): ByteArray?
}

/** Ovoz javobni o'qib beruvchi (VoiceManager implementatsiya qiladi). */
interface SpeechSink {
    fun speak(text: String)
    fun stopSpeaking()
}

/**
 * Laptop (Tailscale hub) bilan FAQAT ma'lumot uzatish abstraksii - endi chat
 * uchun emas, xotiralarni (notes) MEM_PUSH orqali yuborish uchun ishlatiladi.
 * Androidga bog'liq emas - JVM testlarda Fake qo'yiladi, ishda
 * [com.yuna.launcher.hub.HubClient] orqali haqiqiy socket ishlatiladi.
 * [pushMemories] blokllovchi IO'ni ichida yashiradi (implementatsiya
 * Dispatchers.IO'da bajaradi).
 */
interface HubGateway {
    /**
     * [memories] har biri {content, category, importance} bo'lgan ro'yxatni
     * laptopdagi Aelira xotira bazasiga yuboradi. Muvaffaqiyatda nechta
     * saqlangani ([HubResult.Synced]) aniq xatoda ([HubResult.Failed]) qaytadi.
     */
    suspend fun pushMemories(
        host: String,
        port: Int,
        token: String,
        userId: String,
        memories: List<Map<String, Any?>>,
        timeoutMs: Int,
    ): HubResult
}

/** Hub ma'lumot uzatish natijasi: muvaffaqiyatli son yoki aniq xabar (soxta javob yo'q). */
sealed interface HubResult {
    data class Synced(val saved: Int) : HubResult
    data class Failed(val message: String) : HubResult
}

/** So'rov parametrlari - AssistantRouter JVM'da testlanishi uchun Android emas, ma'lumot oladi. */
data class RouteRequest(
    val text: String,
    val apps: List<AppInfo>,
    val settings: AssistantSettings,
    val history: List<ChatMessage>,
    val isOnline: Boolean,
    /** EncryptedSharedPreferences'dan o'qilgan kalit (bo'sh = sozlanmagan). */
    val apiKey: String = "",
    /** Tizim sozlamalari paketi ("Sozlamalarni och" buyrug'i uchun). */
    val settingsPackage: String? = null,
)
