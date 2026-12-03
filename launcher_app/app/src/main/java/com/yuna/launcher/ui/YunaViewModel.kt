package com.yuna.launcher.ui

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import com.yuna.launcher.assistant.RequestMode
import com.yuna.launcher.assistant.YunaEffect
import com.yuna.launcher.di.AppGraph
import com.yuna.launcher.domain.model.AppInfo
import com.yuna.launcher.domain.model.AssistantSettings
import com.yuna.launcher.domain.model.ChatMessage
import com.yuna.launcher.domain.model.FavoriteApp
import com.yuna.launcher.domain.model.YunaState
import com.yuna.launcher.platform.LaunchResult
import com.yuna.launcher.voice.ConversationLoop
import com.yuna.launcher.voice.MatchLevel
import com.yuna.launcher.voice.SpeakerSession
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull

/**
 * Bosh ekran + suhbat uchun umumiy (activity-scoped) ViewModel.
 * UI holatini saqlaydi, biznes mantig'i AssistantEngine/Repository'larda.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class YunaViewModel(private val graph: AppGraph) : ViewModel() {

    val settings: StateFlow<AssistantSettings> = graph.settingsRepository.settings

    /** Yuna qahramoni holati (engine holat mashinasidan + mikrofon ustidan yozadi). */
    val yunaState: StateFlow<YunaState> =
        graph.assistantEngine.state
            .combine(graph.voiceManager.listening) { state, listening ->
                if (listening) YunaState.LISTENING else state.characterState
            }
            .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), YunaState.IDLE)

    /** UI holat matnlari (xatolik/xursandlik xabari) engine state'dan olinadi. */
    val statusText: StateFlow<String> = graph.assistantEngine.state
        .combine(graph.voiceManager.speaking) { state, speaking ->
            when {
                state is com.yuna.launcher.assistant.AssistantState.Error -> state.message
                state is com.yuna.launcher.assistant.AssistantState.Happy -> state.text
                state is com.yuna.launcher.assistant.AssistantState.Speaking && speaking -> "Yuna gapiryapti..."
                state is com.yuna.launcher.assistant.AssistantState.Thinking -> "O'ylayapman..."
                else -> ""
            }
        }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), "")

    val partialTranscript: StateFlow<String> = graph.voiceManager.partialTranscript

    /** Ovoz xizmatlari holati (ruxsat bergandan keyin ham yangi o'qilishi uchun fun). */
    fun voiceStatus() = graph.voiceManager.status()

    /** Bluetooth quloqchin sensorini mikrofonga ulash yoqilganimi (Sozlamalar > Ovoz). */
    fun headsetMicEnabled(): Boolean =
        graph.settingsRepository.settings.value.headsetMicEnabled

    /** Sensor/tugma qo'lsiz suhbat halqasini ishga tushiradimi (Sozlamalar > Ovoz). */
    fun handsFreeEnabled(): Boolean =
        graph.settingsRepository.settings.value.handsFreeEnabled

    private val _apps = MutableStateFlow<List<AppInfo>>(emptyList())
    val apps: StateFlow<List<AppInfo>> = _apps.asStateFlow()

    private val _query = MutableStateFlow("")
    val query: StateFlow<String> = _query.asStateFlow()

    val visibleApps: StateFlow<List<AppInfo>> = combine(_apps, _query) { list, q ->
        val needle = q.trim().lowercase()
        if (needle.isEmpty()) list else list.filter {
            it.searchKey.contains(needle) || it.packageName.lowercase().contains(needle)
        }
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())

    val favorites: StateFlow<List<FavoriteApp>> = graph.appRepository.favorites()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())

    private val _drawerOpen = MutableStateFlow(false)
    val drawerOpen: StateFlow<Boolean> = _drawerOpen.asStateFlow()

    private val _busy = MutableStateFlow(false)
    val busy: StateFlow<Boolean> = _busy.asStateFlow()

    private val _conversationId = MutableStateFlow(0L)

    /** Faol suhbat xabarlari (yon oqim - conversationId o'zarganda qayta ulanadi). */
    val messages: StateFlow<List<ChatMessage>> = _conversationId
        .flatMapLatest { id ->
            if (id == 0L) MutableStateFlow(emptyList()) else graph.chatRepository.messages(id)
        }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), emptyList())

    /** UI navigatsiya effektlari (drawer/settings ochish, toast). */
    private val _effects = MutableSharedFlow<YunaEffect>(extraBufferCapacity = 8)
    val effects: SharedFlow<YunaEffect> = _effects.asSharedFlow()

    /** Qisqa xabarlar (SnackbarHost). */
    private val _notices = MutableSharedFlow<String>(extraBufferCapacity = 8)
    val notices: SharedFlow<String> = _notices.asSharedFlow()

    /**
     * Tasdiq kutayotgan ovozli so'rov (xavfli amal + shubhali/g'ovak moslik).
     * UI buni AlertDialog ko'rsatadi - foydalanuvchi TAN OLMASTAN bajarilmaydi.
     */
    private val _pendingVoiceConfirm = MutableStateFlow<String?>(null)
    val pendingVoiceConfirm: StateFlow<String?> = _pendingVoiceConfirm.asStateFlow()

    init {
        refreshApps()
        viewModelScope.launch {
            _conversationId.value = graph.chatRepository.ensureActiveConversation()
        }
    }

    // ---- Ilovalar ----

    fun refreshApps(force: Boolean = false) {
        viewModelScope.launch {
            runCatching { graph.installedAppsSource.load(force) }
                .onSuccess { _apps.value = it }
                .onFailure { _notices.emit("Ilovalar ro'yxatini yig'ib bo'lmadi") }
        }
    }

    fun setQuery(value: String) {
        _query.value = value
    }

    fun setDrawerOpen(open: Boolean) {
        _drawerOpen.value = open
    }

    fun launch(app: AppInfo) {
        when (graph.gateway.launch(app)) {
            LaunchResult.OK -> _drawerOpen.value = false
            LaunchResult.BLOCKED -> _notices.tryEmit("${app.label} ochib bo'lmadi (ruxsat yo'q)")
            LaunchResult.NOT_FOUND -> _notices.tryEmit("${app.label} topilmadi")
        }
    }

    fun toggleFavorite(app: AppInfo) {
        viewModelScope.launch {
            runCatching { graph.appRepository.toggleFavorite(app) }
                .onFailure { _notices.emit("Sevimlilarni saqlab bo'lmadi") }
        }
    }

    fun favoritePackages(): Set<String> = favorites.value.map { it.packageName }.toSet()

    // ---- Yordamchi ----

    /** Matnli yoki ovozli so'rovni Yuna'ga yuboradi. */
    fun send(text: String, mode: RequestMode = RequestMode.AUTO) {
        val trimmed = text.trim()
        if (trimmed.isEmpty()) {
            _notices.tryEmit("Bo'sh so'rov")
            return
        }
        viewModelScope.launch {
            _busy.value = true
            try {
                val reply = graph.assistantEngine.respond(trimmed, mode)
                reply.effects.forEach { _effects.tryEmit(it) }
                // Suhbat yozib ketilgani uchun messages flow'i o'zi yangilanadi;
                // bu yerda faqat yangi sessiya id'sini qayta tekshiramiz.
                _conversationId.value = graph.chatRepository.ensureActiveConversation()
            } catch (exc: Exception) {
                _notices.tryEmit("Xato: ${exc.message ?: exc.javaClass.simpleName}")
            } finally {
                _busy.value = false
            }
        }
    }

    /** Mikrofonni bir martalik tinglash - ruxsat bo'lmasa UI'dan so'raymiz. */
    fun listenOnce(fromWake: Boolean = false) {
        if (!graph.voiceManager.status().micPermissionGranted) {
            _effects.tryEmit(YunaEffect.RequestMicPermission)
            return
        }
        graph.assistantEngine.onListeningChanged(true)
        viewModelScope.launch {
            try {
                val heard = graph.voiceManager.listenOnce()
                if (heard.isNullOrBlank()) {
                    _notices.tryEmit(
                        when {
                            !graph.voiceManager.sttAvailable() ->
                                "Qurilmada nutqni matnga aylantirish xizmati yo'q"
                            else -> "Eshitilmadi - qayta urinib ko'ring"
                        }
                    )
                } else {
                    sendHeard(heard, fromWake)
                }
            } finally {
                graph.assistantEngine.onListeningChanged(false)
            }
        }
    }

    // ---- Qo'lsiz ovozli suhbat (hands-free) ----

    private val _handsFreeActive = MutableStateFlow(false)
    /** Qo'lsiz suhbat halqasi ayni paytda faolmi (UI tugma holati uchun). */
    val handsFreeActive: StateFlow<Boolean> = _handsFreeActive.asStateFlow()
    private var handsFreeJob: Job? = null

    /** Tugma/sensor: qo'lsiz suhbatni yoqadi yoki o'chiradi. */
    fun toggleHandsFree() {
        if (_handsFreeActive.value) stopHandsFree("Suhbat to'xtatildi") else startHandsFree()
    }

    /** Suhbat halqasini boshlaydi: eshitish => ovozli javob => qayta eshitish. */
    fun startHandsFree() {
        if (_handsFreeActive.value) return
        if (!graph.voiceManager.status().micPermissionGranted) {
            _effects.tryEmit(YunaEffect.RequestMicPermission)
            return
        }
        _handsFreeActive.value = true
        // Halqa javoblarni ovozda o'qishi uchun voice reply'ni majburiy yoqamiz.
        if (!settings.value.voiceReplyEnabled) {
            viewModelScope.launch {
                graph.settingsRepository.update { it.copy(voiceReplyEnabled = true) }
            }
        }
        notice("Qo'lsiz suhbat boshlandi - savolang. To'xtatish: \"to'xta\".")
        handsFreeJob?.cancel()
        handsFreeJob = viewModelScope.launch { runHandsFreeLoop() }
    }

    /** Halqani to'xtatadi: eshitish yoqilgan bo'lsa ovozni ham bosadi. */
    fun stopHandsFree(reason: String? = null) {
        _handsFreeActive.value = false
        handsFreeJob?.cancel()
        handsFreeJob = null
        graph.assistantEngine.onListeningChanged(false)
        runCatching { graph.voiceManager.stopSpeaking() }
        if (reason != null) notice(reason)
    }

    private suspend fun runHandsFreeLoop() {
        while (_handsFreeActive.value) {
            graph.assistantEngine.onListeningChanged(true)
            val heard = graph.voiceManager.listenOnce()
            graph.assistantEngine.onListeningChanged(false)
            if (!ConversationLoop.shouldContinue(heard, _handsFreeActive.value)) {
                stopHandsFree(
                    if (heard.isNullOrBlank()) "Eshitilmadi - suhbat tugadi"
                    else "Suhbat to'xtatildi",
                )
                return
            }
            val phrase = heard!!.trim()
            // Xavfli ovozli buyruq - halqadan chiqib, tasdiq oqimiga topshiramiz
            // (ovoz tanish yagona xavfsizlik vositasi emas).
            val enforce = settings.value.authSensitiveRequired
            if (SpeakerSession.needsAuthForVoice(phrase, enforce, System.currentTimeMillis())) {
                stopHandsFree("Xavfli buyruq - tasdiq talab qilinadi")
                sendHeard(phrase, fromWake = true)
                return
            }
            try {
                val reply = graph.assistantEngine.respond(phrase, RequestMode.AUTO)
                reply.effects.forEach { _effects.tryEmit(it) }
                _conversationId.value = graph.chatRepository.ensureActiveConversation()
            } catch (exc: Exception) {
                notice("Xato: ${exc.message ?: exc.javaClass.simpleName}")
            }
            // Javob ovozini kutamiz, shundan keyin qayta eshitamiz.
            awaitSpeechIdle()
        }
    }

    /** Edge/Android TTS javobi tugaguncha kutsada (ovozni o'zimiz yozib olmaslik uchun). */
    private suspend fun awaitSpeechIdle() {
        // Avval ovoz boshlanishiga oz vaqt beramiz, so'ng tugishini kutsada.
        withTimeoutOrNull(SPEECH_START_WAIT_MS) { graph.voiceManager.speaking.first { it } }
        withTimeoutOrNull(SPEECH_MAX_WAIT_MS) { graph.voiceManager.speaking.first { !it } }
    }

    /**
     * Ovozdan tushgan matnni tekshirib yuborish. Qoida (prompt 6-bo'lim):
     * ovoz tanish yagona xavfsizlik vositasi EMAS - shuning uchun xavfli
     * amalda (1) profil kelishimi buzilgan/NO_PROFILE bo'lsa yoki (2)
     * sessiya yangilanmagan bo'lsa so'rov TASDIQ OYNASIGA tushadi va
     * biometrik/PIN yoki "Ha, bajarish" tanlanmaguncha bajarilmaydi.
     * Matn terish orqali yuborilgan so'rovlar (send) - qurilma qo'lda,
     * tasdiq talab qilinmaydi.
     */
    fun sendHeard(text: String, fromWake: Boolean = true) {
        val trimmed = text.trim()
        if (trimmed.isEmpty()) {
            _notices.tryEmit("Bo'sh so'rov")
            return
        }
        val enforce = settings.value.authSensitiveRequired
        val weakIdentity = SpeakerSession.level != MatchLevel.OWNER
        val needAuth = SpeakerSession.needsAuthForVoice(trimmed, enforce, System.currentTimeMillis())
        when {
            // Doimiy tinglagich orqali kelgan xavfli amal va identifikatsiya
            // zaif bo'lsa - bloklash (tasdiq oynasi ham ishonchsiz holatda
            // faqat foydalanuvchi tanlovi bilan ochiladi).
            fromWake && needAuth && weakIdentity && enforce -> {
                _notices.tryEmit(
                    "Ovoz holati: ${SpeakerSession.level} (${"%.0f".format(SpeakerSession.score * 100)}%)" +
                        " - xavfli amal bloklandi (ovoz tanish ishonchsiz)",
                )
            }
            needAuth -> _pendingVoiceConfirm.value = trimmed
            else -> send(trimmed)
        }
    }

    /** Tasdiq oynasida "Ha, bajarish" - amal bajariladi. */
    fun confirmPendingVoice() {
        val pending = _pendingVoiceConfirm.value ?: return
        _pendingVoiceConfirm.value = null
        send(pending)
    }

    /** Tasdiq oynasida "Yo'q" - so'rov BAJARILMAYDI (tarixga ham ketmaydi). */
    fun cancelPendingVoice() {
        _pendingVoiceConfirm.value = null
        _notices.tryEmit("Buyruq bekor qilindi")
    }

    fun stopSpeaking() {
        graph.assistantEngine.stopSpeaking()
    }

    fun clearChat() {
        viewModelScope.launch {
            graph.chatRepository.clearAllMessages()
            _conversationId.value = graph.chatRepository.ensureActiveConversation()
            _notices.emit("Suhbat tarixi tozalandi")
        }
    }

    /** Engine tomonidan uzatilgan effektni UI'ga chiqarish (Activity chaqiradi). */
    fun emitEffect(effect: YunaEffect) {
        _effects.tryEmit(effect)
    }

    fun notice(message: String) {
        _notices.tryEmit(message)
    }

    // ---- Qulf ekrani (PIN) ----

    /** PIN sozlanganmi (qulf ekrani ko'rsatilishi kerakmi). */
    fun lockEnabled(): Boolean =
        graph.secrets.getString(com.yuna.launcher.data.repository.SecretStore.KEY_LOCK_PIN).isNotBlank()

    /** Kiritilgan PIN to'g'rimi (bo'sh PIN -> hech qachon mos kelmaydi). */
    fun verifyLockPin(input: String): Boolean {
        val pin = graph.secrets.getString(com.yuna.launcher.data.repository.SecretStore.KEY_LOCK_PIN)
        return pin.isNotBlank() && pin == input
    }

    // ---- Sozlamalar bo'limiga o'tish (tez-amal plitalari uchun) ----

    private val _pendingSettingsTab = MutableStateFlow<String?>(null)
    /** Sozlamalar ochilganda ko'rsatiladigan bo'lim (null -> standart). */
    val pendingSettingsTab: StateFlow<String?> = _pendingSettingsTab.asStateFlow()

    /** Berilgan bo'limni sozlamalarda ochish (masalan Eslatma plitasi). */
    fun openSettingsTab(tab: String) {
        _pendingSettingsTab.value = tab
        _effects.tryEmit(YunaEffect.OpenYunaSettings)
    }

    fun consumeSettingsTab() {
        _pendingSettingsTab.value = null
    }

    override fun onCleared() {
        // ViewModel yo'qolsa suhbat halqasi va eshitish qolmasin.
        handsFreeJob?.cancel()
        _handsFreeActive.value = false
        super.onCleared()
    }

    companion object {
        /** Javob ovozining boshlanishini kutish (ms) - shdan keyin tugashini kutamiz. */
        private const val SPEECH_START_WAIT_MS = 1_500L

        /** Bitta javob ovozini maksimal kutish (ms) - qotib qolmaslik uchun. */
        private const val SPEECH_MAX_WAIT_MS = 30_000L

        fun factory(graph: AppGraph): ViewModelProvider.Factory =
            object : ViewModelProvider.Factory {
                @Suppress("UNCHECKED_CAST")
                override fun <T : ViewModel> create(modelClass: Class<T>): T =
                    YunaViewModel(graph) as T
            }
    }
}
