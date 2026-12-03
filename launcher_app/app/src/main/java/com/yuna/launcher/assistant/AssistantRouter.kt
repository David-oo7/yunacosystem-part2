package com.yuna.launcher.assistant

import com.yuna.launcher.assistant.offline.OfflineAssistant
import com.yuna.launcher.assistant.online.ProviderConfig
import com.yuna.launcher.assistant.online.ProviderPresets
import com.yuna.launcher.domain.model.AssistantSettings

/**
 * AssistantRouter - "bu so'rov qaysi yo'l bilan javob oladi?" degan savolga
 * javob beradi. Androidga bog'liq emas, shu sababli JVM testlarida tekshiriladi.
 *
 * Ketma-ketlik (prompt 5-bo'lim):
 *  1) mahalliy buyruq (CommandRouter) - ilova ochish, sozlamalar, vaqt;
 *  2) mahalliy qoidalar (OfflineAssistant) - salom, yordam, oflayn javoblar;
 *  3) onlayn AI - tarmoq bor va provayder to'g'ri sozlangan bo'lsa;
 *  4) halol "javob bera olmayman" - soxta AI javobi yaratilmaydi.
 */
class AssistantRouter(
    private val commands: CommandRouter,
    private val offline: OfflineAssistant,
    private val memory: YunaMemory,
) {

    sealed interface Decision {
        data class RunCommand(val command: CommandRouter.Command) : Decision
        data class LocalAnswer(val text: String) : Decision

        /**
         * [configs] - birinchi element asosiy provayder, qolganlari zaxira
         * (limit/server xatosida ketma-ket almashtiriladi).
         */
        data class AskOnline(val configs: List<ProviderConfig>, val systemPrompt: String) : Decision

        data class NoAnswer(val text: String) : Decision
    }

    suspend fun decide(request: RouteRequest, mode: RequestMode = RequestMode.AUTO): Decision {
        val settings = request.settings

        commands.route(request.text, request.apps, request.settingsPackage)?.let {
            return Decision.RunCommand(it)
        }

        if (mode != RequestMode.FORCE_ONLINE) {
            offline.respond(request.text, settings)?.let { return Decision.LocalAnswer(it) }
        }

        if (mode == RequestMode.FORCE_OFFLINE) {
            return Decision.NoAnswer(offline.honestNoAnswer(settings))
        }

        // DIQQAT: Tailscale/laptop ulanishi ENDI chat uchun ishlatilmaydi - u
        // FAQAT "eslab qol" dingan xotiralarni (notes) laptopga uzatishga xizmat
        // qiladi (qarang: hub.LaptopDataSync). Umumiy savollar doim telefonning
        // o'z onlayn AI / ofline javobidan chiqadi.

        // Tanlangan tayyor provayder + (yoqilgan bo'lsa) qolganlari zaxira.
        val chain = onlineConfigs(settings, request.apiKey)
        val configError = chain.firstOrNull()?.validate()
        return when {
            !request.isOnline -> Decision.NoAnswer(offline.honestNoAnswer(settings))
            chain.isEmpty() || configError != null -> Decision.NoAnswer(
                "AI provayderi to'liq sozlanmagan: ${configError ?: "manzil/model bo'sh"} " +
                    "Sozlamalar > \"AI provayder\" bo'limini to'ldiring."
            )
            else -> Decision.AskOnline(
                configs = chain,
                systemPrompt = memory.systemPrompt(isOnline = true),
            )
        }
    }

    /**
     * Onlayn AI provayder zanjiri: birinchi element asosiy, qolganlari zaxira
     * ([settings.aiFailoverEnabled] yoqilgan bo'lsa). Vision (rasm) so'rovi ham
     * shu zanjirdan foydalanadi - mantik bir joyda qolsin.
     */
    fun onlineConfigs(settings: AssistantSettings, apiKey: String): List<ProviderConfig> {
        val custom = ProviderConfig(
            baseUrl = settings.aiBaseUrl,
            model = settings.aiModel,
            apiKey = apiKey,
            timeoutMs = settings.timeoutMs,
        )
        val chain = if (settings.aiFailoverEnabled) {
            ProviderPresets.failoverChain(settings.aiProvider, custom)
        } else {
            ProviderPresets.failoverChain(settings.aiProvider, custom).take(1)
        }
        return chain.map { it.copy(timeoutMs = settings.timeoutMs) }
    }

    /** Onlayn AI javob bermasa ishlatiladigan zaxira (fallback) matni. */
    fun fallbackFor(request: RouteRequest, aiFailure: String): String {
        val local = offline.respond(request.text, request.settings)
        return if (local != null) {
            "$local\n(AI vaqtinchalik ishlamayapti: $aiFailure)"
        } else {
            "AI javob bermadi: $aiFailure. " + offline.honestNoAnswer(request.settings)
        }
    }
}
