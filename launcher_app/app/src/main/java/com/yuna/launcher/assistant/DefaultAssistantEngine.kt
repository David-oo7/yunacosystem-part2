package com.yuna.launcher.assistant

import com.yuna.launcher.assistant.offline.OfflineAssistant
import com.yuna.launcher.assistant.online.AiResult
import com.yuna.launcher.assistant.online.OnlineAI
import com.yuna.launcher.domain.model.ReplySource
import com.yuna.launcher.domain.repository.SettingsRepository
import com.yuna.launcher.platform.LaunchResult
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/**
 * AssistantEngine implementatsiyasi: holat mashinasi, buyruq bajarish,
 * tarixni saqlash va ovozli javobni boshqaradi.
 *
 * UI faqat [respond] / [runCommand] chaqiradi - qaysi AI ishlashi, oflayn
 * zaxira va qanday xabar berish shu yerda hal bo'ladi.
 */
class DefaultAssistantEngine(
    private val memory: YunaMemory,
    private val router: AssistantRouter,
    private val onlineAI: OnlineAI,
    private val offline: OfflineAssistant,
    private val settingsRepo: SettingsRepository,
    private val gateway: AppGateway,
    private val speech: SpeechSink,
    private val scope: CoroutineScope,
    /** Tarmoq holati (labda orqali - testlarda qo'yib tekshirish uchun). */
    private val isOnlineProvider: () -> Boolean = { true },
    private val idleAfterMs: Long = 6_000,
    /**
     * Tailscale orqali xotira (notes) uzatish orkestri (null = mavjud emas).
     * Chat uchun ishlatilmaydi - FAQAT "eslab qol" dingan ma'lumotlarni
     * laptopga yuborish ([CommandRouter.Command.SaveNote]).
     */
    private val dataSync: com.yuna.launcher.hub.LaptopDataSync? = null,
) : AssistantEngine {

    private val _state = MutableStateFlow<AssistantState>(AssistantState.Idle)
    override val state: StateFlow<AssistantState> = _state.asStateFlow()

    override suspend fun respond(userText: String, mode: RequestMode): AssistantReply {
        val text = userText.trim()
        if (text.isEmpty()) {
            return AssistantReply("Bo'sh so'rov yubora olmayman.", ReplySource.ERROR)
        }
        _state.value = AssistantState.Thinking

        val settings = settingsRepo.settings.value
        val conversationId = memory.activeConversationId()
        val request = RouteRequest(
            text = text,
            apps = gateway.allApps(),
            settings = settings,
            history = memory.contextFor(conversationId),
            isOnline = isOnlineProvider(),
            apiKey = settingsRepo.readApiKey(),
            settingsPackage = gateway.settingsPackage(),
        )

        val reply = when (val decision = router.decide(request, mode)) {
            is AssistantRouter.Decision.RunCommand -> runCommandInternal(decision.command)

            is AssistantRouter.Decision.LocalAnswer -> AssistantReply(
                decision.text,
                ReplySource.OFFLINE,
            )

            is AssistantRouter.Decision.NoAnswer -> AssistantReply(decision.text, ReplySource.OFFLINE)

            is AssistantRouter.Decision.AskOnline -> askOnline(decision, request, text)
        }

        finish(text, conversationId, reply, keepError = reply.source == ReplySource.ERROR)
        return reply
    }

    override suspend fun runCommand(command: CommandRouter.Command): AssistantReply {
        _state.value = AssistantState.Thinking
        val reply = runCommandInternal(command)
        val conversationId = memory.activeConversationId()
        finish(null, conversationId, reply, keepError = reply.source == ReplySource.ERROR)
        return reply
    }

    override fun onListeningChanged(active: Boolean) {
        _state.value = if (active) AssistantState.Listening else AssistantState.Idle
    }

    override fun stopSpeaking() {
        speech.stopSpeaking()
        _state.value = AssistantState.Idle
    }

    // ------------------------------------------------------------------

    private suspend fun askOnline(
        decision: AssistantRouter.Decision.AskOnline,
        request: RouteRequest,
        userText: String,
    ): AssistantReply {
        // Birinchi element asosiy; limit/server xatosida zaxira provayderlarga
        // o'tiladi (foydalanuvchi talabi: "limiti tugaganida almashtiradigan").
        var lastMessage = ""
        for ((index, config) in decision.configs.withIndex()) {
            when (val result = onlineAI.complete(
                config = config,
                systemPrompt = decision.systemPrompt,
                history = request.history,
                userText = userText,
            )) {
                is AiResult.Ok -> {
                    val note = if (index > 0) " (zaxira provayder orqali)" else ""
                    return AssistantReply(result.text + note, ReplySource.ONLINE)
                }
                is AiResult.Failed -> {
                    // Kalit yaroqsiz/model topilmagan bo'lsa ham keyingiga
                    // o'tamiz - bu xatolar shu provayderga xos.
                    lastMessage = result.message
                }
            }
        }
        _state.value = AssistantState.Error(lastMessage, transient = true)
        return AssistantReply(router.fallbackFor(request, lastMessage), ReplySource.ERROR)
    }

    private suspend fun runCommandInternal(command: CommandRouter.Command): AssistantReply = when (command) {
        is CommandRouter.Command.LaunchApp -> {
            when (val result = gateway.launch(command.app)) {
                LaunchResult.OK -> AssistantReply(
                    "${command.app.label} ilovasini ochdim.",
                    ReplySource.COMMAND,
                )
                LaunchResult.BLOCKED -> AssistantReply(
                    "${command.app.label} ruxsat bo'lmagani uchun ochilmadi.",
                    ReplySource.ERROR,
                )
                LaunchResult.NOT_FOUND -> AssistantReply(
                    "${command.app.label} topilmadi. Ilovalar ro'yxatini ko'rsataymi?",
                    ReplySource.ERROR,
                    listOf(YunaEffect.ShowAppDrawer),
                )
            }
        }

        CommandRouter.Command.OpenSystemSettings ->
            when (gateway.openSystemSettings()) {
                LaunchResult.OK -> AssistantReply("Sozlamalarni ochdim.", ReplySource.COMMAND)
                else -> AssistantReply(
                    "Sozlamalar ochilmadi - qo'lda ochish kerak.",
                    ReplySource.ERROR,
                )
            }

        CommandRouter.Command.OpenYunaSettings -> AssistantReply(
            "Yuna sozlamalari ochilmoqda.",
            ReplySource.COMMAND,
            listOf(YunaEffect.OpenYunaSettings),
        )

        CommandRouter.Command.ShowAppDrawer -> AssistantReply(
            "Barcha ilovalar ro'yxatini ochaman.",
            ReplySource.COMMAND,
            listOf(YunaEffect.ShowAppDrawer),
        )

        CommandRouter.Command.TellTime -> AssistantReply(
            offline.respond("hozir soat nechchi?", settingsRepo.settings.value)
                ?: "Hozirgi vaqtni aytib bo'lmadi.",
            ReplySource.OFFLINE,
        )

        CommandRouter.Command.TellHelp -> AssistantReply(
            offline.respond("yordam", settingsRepo.settings.value)
                ?: "Yordam bo'limi hozircha mavjud emas.",
            ReplySource.OFFLINE,
        )

        is CommandRouter.Command.SetReminder -> {
            val ok = runCatching {
                gateway.addReminder(command.text, command.timeAt, command.repeatDaily)
            }.getOrDefault(false)
            if (ok) {
                val when_ = TIME_FORMAT.format(java.util.Date(command.timeAt))
                val daily = if (command.repeatDaily) " har kuni" else ""
                AssistantReply(
                    "Eslatma qo'yildi: ${command.text} — $when_$daily. Lokaldan ishlaydi.",
                    ReplySource.COMMAND,
                )
            } else {
                AssistantReply("Eslatma saqlanmadi - qayta urinib ko'ring.", ReplySource.ERROR)
            }
        }

        is CommandRouter.Command.ListDocuments -> {
            val docs = gateway.findDocuments(command.kind, null, 12)
            if (docs.isEmpty()) {
                AssistantReply(
                    "Telefon xotirasida ${kindLabel(command.kind)} topilmadi.",
                    ReplySource.ERROR,
                )
            } else {
                val list = docs.take(8).mapIndexed { i, d -> "${i + 1}. ${d.name}" }.joinToString("\n")
                AssistantReply(
                    "${kindLabel(command.kind)} (${docs.size} ta):\n$list\nNomini aytsang, ochib beraman.",
                    ReplySource.COMMAND,
                )
            }
        }

        is CommandRouter.Command.OpenDocument -> {
            val docs = gateway.findDocuments(command.kind, command.nameHint, 6)
            if (docs.isEmpty()) {
                val what = command.nameHint?.let { "$it nomli" } ?: kindLabel(command.kind)
                AssistantReply(
                    "Telefon xotirasida $what hujjat topilmadi.",
                    ReplySource.ERROR,
                )
            } else {
                val doc = docs.first()
                when (gateway.openDocument(doc)) {
                    LaunchResult.OK -> AssistantReply(
                        "${doc.name} faylini ochdim.",
                        ReplySource.COMMAND,
                    )
                    LaunchResult.BLOCKED -> AssistantReply(
                        "${doc.name} ochishga ruxsat yo'q.",
                        ReplySource.ERROR,
                    )
                    LaunchResult.NOT_FOUND -> AssistantReply(
                        "${doc.name} uchun ochish ilovasi topilmadi - WPS Office yoki " +
                            "PDF ko'ruvchi o'rnatish kerak.",
                        ReplySource.ERROR,
                    )
                }
            }
        }

        is CommandRouter.Command.CreateWord -> {
            val convId = memory.activeConversationId()
            val content = memory.lastAssistantText(convId)
            if (content.isNullOrBlank()) {
                AssistantReply(
                    "Avval menga biror reja yoki matn tuzib berin, keyin \"word qilib ber\" deb ayting.",
                    ReplySource.ERROR,
                )
            } else {
                AssistantReply(gateway.createWord(command.title, content), ReplySource.COMMAND)
            }
        }

        is CommandRouter.Command.DescribePhoto -> describePhoto(command.question)

        is CommandRouter.Command.SaveNote -> saveNote(command.content)
    }

    /**
     * "Eslab qol ..." xotirasini lokalga saqlaydi va Tailscale ulanganda
     * laptopga uzatadi (dataSync). dataSync bo'lmasa - xotira saqlanmaydi,
     * halol xabar qaytamiz.
     */
    private suspend fun saveNote(content: String): AssistantReply {
        val sync = dataSync
            ?: return AssistantReply(
                "Xotira saqlash faol emas - laptop (Tailscale) ulanishini " +
                    "Sozlamalar'dan yoqing.",
                ReplySource.ERROR,
            )
        return when (val outcome = sync.saveAndAttempt(content)) {
            is com.yuna.launcher.hub.SyncOutcome.Pushed -> AssistantReply(
                "Eslab qoldim va laptopga yubordim (${outcome.saved} ta).",
                ReplySource.COMMAND,
            )
            com.yuna.launcher.hub.SyncOutcome.Queued -> {
                val ready = runCatching { sync.isReady() }.getOrDefault(false)
                AssistantReply(
                    if (ready) "Eslab qoldim - laptopga yuborishda muammo chiqdi, " +
                        "keyingi ulanganda avtomatik yuboriladi."
                    else "Eslab qoldim (lokalda) - Tailscale ulanganda avtomatik " +
                        "laptopga yuboriladi.",
                    ReplySource.COMMAND,
                )
            }
        }
    }

    /**
     * Kameradan bitta kadr olib, vision-capable AI zanjiri bo'ylab tushuntirishni
     * oladi. Ruxsat bo'lmasa - [YunaEffect.RequestCameraPermission] effekti bilan
     * qaytamiz (UI ActivityResultLauncher orqali so'raydi).
     */
    private suspend fun describePhoto(question: String): AssistantReply {
        if (!gateway.hasCameraPermission()) {
            return AssistantReply(
                "Kamera ruxsati kerak - so'rovnomani tasdiqlang, keyin qayta ayting.",
                ReplySource.ERROR,
                listOf(YunaEffect.RequestCameraPermission),
            )
        }
        val bytes = gateway.capturePhoto()
            ?: return AssistantReply(
                "Kameradan rasm olina olmadi (kamera band yoki xato) - qayta urinib ko'ring.",
                ReplySource.ERROR,
            )
        val b64 = java.util.Base64.getEncoder().encodeToString(bytes)
        val settings = settingsRepo.settings.value
        val configs = router.onlineConfigs(settings, settingsRepo.readApiKey())
        val configError = configs.firstOrNull()?.validate()
        if (configs.isEmpty() || configError != null) {
            return AssistantReply(
                "AI provayder vision uchun sozlanmagan: ${configError ?: "manzil/model bo'sh"}. " +
                    "Sozlamalar > \"AI provayder\" bo'limini to'ldiring.",
                ReplySource.ERROR,
            )
        }
        val system = "Sen rasmni tavsiflovchi yordamchisiz. O'zbek tilida qisqa va aniq javob ber."
        var lastMessage = ""
        for (config in configs) {
            when (val result = onlineAI.completeWithImage(config, system, question, b64)) {
                is AiResult.Ok -> return AssistantReply(result.text, ReplySource.ONLINE)
                is AiResult.Failed -> lastMessage = result.message
            }
        }
        _state.value = AssistantState.Error(lastMessage, transient = true)
        return AssistantReply("Rasmni tushuntirib bo'lmadi: $lastMessage", ReplySource.ERROR)
    }

    /** Hujjat turini foydalanuvchiga tushunarli nom bilan qaytaradi. */
    private fun kindLabel(kind: com.yuna.launcher.domain.model.DocKind): String = when (kind) {
        com.yuna.launcher.domain.model.DocKind.WORD -> "Word fayllari"
        com.yuna.launcher.domain.model.DocKind.EXCEL -> "Excel fayllari"
        com.yuna.launcher.domain.model.DocKind.PDF -> "PDF fayllari"
        com.yuna.launcher.domain.model.DocKind.PRESENTATION -> "PowerPoint fayllari"
        com.yuna.launcher.domain.model.DocKind.ALL -> "hujjat fayllari"
    }

    /** Javobni saqlaydi, ovozda o'qiydi va birozdan keyin IDLE holatga qaytadi. */
    private suspend fun finish(
        userText: String?,
        conversationId: Long,
        reply: AssistantReply,
        keepError: Boolean = false,
    ) {
        if (userText != null) memory.rememberUser(conversationId, userText)
        memory.rememberAnswer(conversationId, reply.text, reply.source)

        // Xatolik holati bosilib ketmasin - foydalanuvchi Surprised/Yuna xatosini ko'radi.
        if (!keepError) _state.value = AssistantState.Speaking(reply.text)
        if (settingsRepo.settings.value.voiceReplyEnabled) speech.speak(reply.text)

        scope.launch {
            delay(idleAfterMs)
            val current = _state.value
            if (current is AssistantState.Speaking || current is AssistantState.Happy ||
                (current is AssistantState.Error && current.transient)
            ) {
                _state.value = AssistantState.Idle
            }
        }
    }

    companion object {
        /** Javobda ko'rsatiladigan vaqt formati. */
        private val TIME_FORMAT = java.text.SimpleDateFormat(
            "dd MMM, HH:mm",
            java.util.Locale.forLanguageTag("uz"),
        )
    }
}
