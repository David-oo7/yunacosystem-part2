package com.yuna.launcher.hub

import com.yuna.launcher.assistant.HubGateway
import com.yuna.launcher.assistant.HubResult
import com.yuna.launcher.domain.repository.NoteRepository
import com.yuna.launcher.domain.repository.SettingsRepository

/**
 * [LaptopDataSync] natijasi: xotira faqat lokalga saqlandi (navbatda) yoki
 * laptopga uzatildi.
 */
sealed interface SyncOutcome {
    /** Muvaffaqiyatli [saved] ta xotira laptopga yuborildi va belgilandi. */
    data class Pushed(val saved: Int) : SyncOutcome

    /** Lokalga saqlandi; hub sozlanmagan/uloq emas - Tailscale ulanganda yuboriladi. */
    data object Queued : SyncOutcome
}

/**
 * Tailscale orqali FAQAT ma'lumot uzatish orkestri: "eslab qol" buyrug'i bilan
 * tuzilgan xotiralarni (notes) mahalliy Room'da saqlaydi va ulanish bor
 * bo'lsa MEM_PUSH bilan laptopga uzatadi. Ulanish bo'lmasa navbatda qoladi -
 * keyingi safar (onStart / tarmoq tiklanganda) [flushPending] yuboradi.
 *
 * Chat bu yerga UMUMAN kirmaydi - laptop endi faqat qabul qiluvchi.
 */
class LaptopDataSync(
    private val notes: NoteRepository,
    private val settingsRepo: SettingsRepository,
    private val gateway: HubGateway?,
    /** Tarmoq/hub ulanish holati - false bo'lsa faqat navbatga qo'shiladi. */
    private val isOnline: () -> Boolean = { true },
) {

    /** Xotirani saqlaydi va imkon bo'lsa darhol laptopga yuborishga urinadi. */
    suspend fun saveAndAttempt(text: String): SyncOutcome {
        if (text.isBlank()) return SyncOutcome.Queued
        notes.add(text)
        val saved = flushPending()
        return if (saved > 0) SyncOutcome.Pushed(saved) else SyncOutcome.Queued
    }

    /**
     * Barcha yuborilmagan xotiralarni MEM_PUSH bilan yuboradi; muvaffaqiyatda
     * ularni synced deb belgilaydi va nechta saqlanganini qaytaradi. Hub
     * sozlanmagan/uloq bo'lmasa yoki xato bo'lsa 0 (navbat saqlanib qoladi).
     */
    suspend fun flushPending(): Int {
        val hub = gateway ?: return 0
        val settings = settingsRepo.settings.value
        val token = settingsRepo.readHubToken()
        if (!(settings.hubConfigured && token.isNotBlank() && isOnline())) return 0

        val unsynced = notes.unsynced()
        if (unsynced.isEmpty()) return 0

        val payload = unsynced.map {
            mapOf<String, Any?>(
                "content" to it.text,
                "category" to "mobile",
                "importance" to 3,
            )
        }
        return when (
            val result = hub.pushMemories(
                host = settings.hubHost.trim(),
                port = settings.hubPort,
                token = token,
                userId = settings.hubUserId.trim(),
                memories = payload,
                timeoutMs = settings.timeoutMs,
            )
        ) {
            is HubResult.Synced -> {
                notes.markSynced(unsynced.map { it.id })
                result.saved.coerceAtLeast(unsynced.size)
            }
            // Xatoda navbat saqlanadi - keyingi ulanganda qayta sinab ko'riladi.
            is HubResult.Failed -> 0
        }
    }

    /** Hub ma'lumot uzatishga tayyirmi (sozlangan + token + tarmoq). */
    suspend fun isReady(): Boolean {
        gateway ?: return false
        val settings = settingsRepo.settings.value
        val token = settingsRepo.readHubToken()
        return settings.hubConfigured && token.isNotBlank() && isOnline()
    }
}
