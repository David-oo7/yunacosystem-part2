package com.yuna.launcher.assistant

import com.yuna.launcher.domain.model.ChatMessage
import com.yuna.launcher.domain.model.MessageRole
import com.yuna.launcher.domain.model.ReplySource
import com.yuna.launcher.domain.repository.AppRepository
import com.yuna.launcher.domain.repository.ChatRepository
import com.yuna.launcher.domain.repository.SettingsRepository
import kotlinx.coroutines.flow.first
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * YunaMemory - yordamchining xotirasi: suhbat tarixi + foydalanuvchi
 * preferensiyalari + tizim promptini yig'adi.
 *
 * Maxfiylik (prompt 12-bo'lim): kontekstga faqat foydalanuvchi o'zi kiritgan
 * ism va sevimli ilovalar nomi qo'shiladi; parol/token kabi ma'lumotlar
 * hech qachon AI'ga yuborilmaydi.
 */
class YunaMemory(
    private val chat: ChatRepository,
    private val settingsRepo: SettingsRepository,
    private val apps: AppRepository,
    private val clock: () -> Long = System::currentTimeMillis,
) {

    private val timeFormat = SimpleDateFormat("HH:mm", Locale.getDefault())
    private val dateFormat = SimpleDateFormat("EEEE, yyyy-MM-dd", Locale.getDefault())

    /** Faol suhbat (bo'lmasa yaratiladi). */
    suspend fun activeConversationId(): Long = chat.ensureActiveConversation()

    /** AI kontekstiga olinadigan so'nggi xabarlar. */
    suspend fun contextFor(conversationId: Long): List<ChatMessage> =
        chat.recentContext(conversationId, settingsRepo.settings.value.contextMessages)

    suspend fun rememberUser(conversationId: Long, text: String) {
        chat.append(conversationId, MessageRole.USER, text, ReplySource.OFFLINE)
    }

    suspend fun rememberAnswer(
        conversationId: Long,
        text: String,
        source: ReplySource,
    ): Long = chat.append(conversationId, MessageRole.ASSISTANT, text, source)

    suspend fun messages(conversationId: Long) = chat.messages(conversationId)

    /**
     * So'nggi ASSISTANT javobi matni (Word eksport uchun: "shuni word qilib ber"
     * deganda reja/Oxirgi javob faylga tushadi). Tarixda assistant bo'lmasa null.
     */
    suspend fun lastAssistantText(conversationId: Long): String? =
        chat.recentContext(conversationId, LAST_SCAN)
            .lastOrNull { it.role == MessageRole.ASSISTANT && it.text.isNotBlank() }
            ?.text

    suspend fun clearHistory() = chat.clearAllMessages()

    /**
     * Tizim prompti: persona + hozirgi vaqt + foydalanuvchi konteksti.
     * AI faqat matn javobi yozadi - amallarni CommandRouter bajaradi, shu sabab
     * funksiyani-chaqirish (tool call) so'ralmaydi.
     */
    suspend fun systemPrompt(isOnline: Boolean): String {
        val settings = settingsRepo.settings.value
        val favorites = favoriteNames()
        val namePart = settings.userName.trim().let { if (it.isEmpty()) "" else "Foydalanuvchi ismi: $it." }
        val now = Date(clock())
        return buildString {
            appendLine("Sen Yunas - Android Launcher ichidagi yordamchisan.")
            appendLine("Karakter: mezbon, o'zbek tilida, qisqa va aniq javob berasan (2-4 gap).")
            appendLine(
                "Rollar: ilovalarni ochish va tizim amallarini mahalliy buyruq routeri bajaradi; " +
                    "sen faqat matnli javob yozasan va bajara olmaganingni va'da qilmaysan."
            )
            appendLine("Hozirgi vaqt: ${dateFormat.format(now)} ${timeFormat.format(now)}.")
            if (namePart.isNotEmpty()) appendLine(namePart)
            if (favorites.isNotEmpty()) appendLine("Sevimli ilovalar: ${favorites.joinToString(", ")}.")
            if (!isOnline) appendLine("Internet aloqasi yo'q - buni javobingda hisobga ol.")
            append("Agar savolga ishonchingiz komil bo'lmasa, buni aytib, aniqroq so'rashni maslahat ber.")
        }
    }

    private companion object {
        /** lastAssistantText tarixdan ko'rib chiqadigan oxirgi xabarlar soni. */
        const val LAST_SCAN = 16
    }

    /** Sevimli ilova nomlari (promptga qo'shish uchun, flow'dan bir marta o'qiladi). */
    private suspend fun favoriteNames(): List<String> =
        runCatching { apps.favorites().first().map { it.label } }.getOrDefault(emptyList())
}
