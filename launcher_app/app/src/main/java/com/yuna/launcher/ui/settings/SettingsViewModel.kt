package com.yuna.launcher.ui.settings

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import com.yuna.launcher.data.local.toDomain
import com.yuna.launcher.data.local.toEntity
import com.yuna.launcher.di.AppGraph
import com.yuna.launcher.domain.model.AssistantSettings
import com.yuna.launcher.domain.model.Reminder
import com.yuna.launcher.voice.VoiceStatus
import com.yuna.launcher.voice.WakeWordController
import com.yuna.launcher.voice.WakeService
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Sozlamalar ekrani uchun ViewModel. Barcha yozuvlar SettingsRepository orqali
 * (Room + EncryptedSharedPreferences), UI kalit matnini hech qachon ko'rmaydi.
 */
class SettingsViewModel(private val graph: AppGraph) : ViewModel() {

    val settings: StateFlow<AssistantSettings> = graph.settingsRepository.settings

    /** Kalit saqlanganmi - faqat boolean holat (prompt 5-bo'lim). */
    val apiKeySet: Boolean get() = graph.settingsRepository.isApiKeySet()

    /** Laptop hub tokeni sozlanganmi (matn ko'rsatilmaydi). */
    val hubTokenSet: Boolean get() = graph.settingsRepository.isHubTokenSet()

    val voiceStatus: VoiceStatus get() = graph.voiceManager.status()

    val isHomeDefault: Boolean get() = graph.homeRoleHelper.isHomeDefault()

    private val _messages = MutableSharedFlow<String>(extraBufferCapacity = 6)
    val messages: SharedFlow<String> = _messages.asSharedFlow()

    // ---------------- Mahalliy eslatmalar ----------------

    private val _reminders = MutableStateFlow<List<Reminder>>(emptyList())
    val reminders: StateFlow<List<Reminder>> = _reminders.asStateFlow()

    init {
        viewModelScope.launch {
            graph.database.reminderDao().observeAll().collect { rows ->
                _reminders.value = rows.map { it.toDomain() }
            }
        }
    }

    /** Bildirishnoma ruxsati holati (Android 13+ POST_NOTIFICATIONS). */
    fun notificationsEnabled(): Boolean = graph.reminderScheduler.notificationsEnabled()

    /** Android 12+ aniq alarm ruxsati (setAlarmClock uchun; yo'qqa noexact tushadi). */
    fun exactAlarmsEnabled(): Boolean = graph.reminderScheduler.canScheduleExact()

    /** Tizim sozlamalaridagi "Aniq alarmlar" sahifasi (Android 12+). */
    fun exactAlarmSettingsIntent(): android.content.Intent? =
        graph.reminderScheduler.exactAlarmSettingsIntent()

    /** Eslatma qo'shish va lokaldan AlarmManager'ga jadvalash. */
    fun addReminder(text: String, timeAt: Long, repeatDaily: Boolean) {
        val clean = text.trim()
        if (clean.isEmpty()) {
            _messages.tryEmit("Eslatma matnini yozing")
            return
        }
        if (timeAt <= System.currentTimeMillis()) {
            _messages.tryEmit("Vaqt o'tib ketgan - kelajak vaqt tanlang")
            return
        }
        viewModelScope.launch {
            runCatching {
                val dao = graph.database.reminderDao()
                val id = dao.insert(Reminder(text = clean, timeAt = timeAt, repeatDaily = repeatDaily).toEntity())
                dao.byId(id)?.let { graph.reminderScheduler.schedule(it.toDomain()) }
                _messages.tryEmit("Eslatma qo'yildi (lokaldan ishlaydi)")
            }.onFailure { _messages.tryEmit("Eslatma saqlanmadi: ${it.message}") }
        }
    }

    fun deleteReminder(id: Long) {
        viewModelScope.launch {
            runCatching {
                graph.reminderScheduler.cancel(id)
                graph.database.reminderDao().deleteById(id)
            }.onFailure { _messages.tryEmit("O'chirib bo'lmadi") }
        }
    }

    fun update(transform: (AssistantSettings) -> AssistantSettings) {
        viewModelScope.launch {
            runCatching { graph.settingsRepository.update(transform) }
                .onFailure { _messages.tryEmit("Sozlamani saqlab bo'lmadi") }
        }
    }

    /** API kalitini shifrlab saqlash; bo'sh satr kalitni o'chiradi. */
    fun saveApiKey(key: String) {
        viewModelScope.launch {
            runCatching { graph.settingsRepository.saveApiKey(key.trim()) }
                .onSuccess { _messages.tryEmit(if (key.isBlank()) "Kalit o'chirildi" else "Kalit shifrlab saqlandi") }
                .onFailure { _messages.tryEmit("Kalitni saqlab bo'lmadi: ${it.message}") }
        }
    }

    /** Hub tokenini shifrlab saqlash; bo'sh satr o'chiradi. */
    fun saveHubToken(token: String) {
        viewModelScope.launch {
            runCatching { graph.settingsRepository.saveHubToken(token.trim()) }
                .onSuccess {
                    // Manzil o'zgargan bo'lishi mumkin - eski ochiq session bekor.
                    graph.hubClient.closeCachedSession()
                    _messages.tryEmit(if (token.isBlank()) "Hub tokeni o'chirildi" else "Hub tokeni shifrlab saqlandi")
                }
                .onFailure { _messages.tryEmit("Tokenni saqlab bo'lmadi: ${it.message}") }
        }
    }

    /**
     * "Laptop (Tailscale)" ulanish sinovi: sal (HELLO) yuborib, token/to'siq
     * tekshiriladi (katta AI so'rovi qilinmaydi - tez va bepul). IO'da bajariladi.
     */
    fun testHubConnection() {
        viewModelScope.launch {
            val s = graph.settingsRepository.settings.value
            val token = graph.settingsRepository.readHubToken()
            if (s.hubHost.isBlank()) {
                _messages.tryEmit("Xato: hub manzili (Tailscale IP) kiritilmagan")
                return@launch
            }
            if (token.isBlank()) {
                _messages.tryEmit("Xato: hub tokeni kiritilmagan")
                return@launch
            }
            _messages.tryEmit("Laptopga ulanish tekshirilmoqda (${s.hubHost}:${s.hubPort})...")
            val result = withContext(Dispatchers.IO) {
                graph.hubClient.open(s.hubHost.trim(), s.hubPort, token)
            }
            result.fold(
                onSuccess = { session ->
                    runCatching { session.close() }
                    _messages.tryEmit("Bog'landi: laptop hub HELLO'ni qabul qildi (token to'g'ri)")
                },
                onFailure = { err ->
                    _messages.tryEmit("Xato: ${err.message ?: err.javaClass.simpleName}")
                },
            )
        }
    }

    /** Fon variantini saqlash: "system" | "color:#.." | "image:<uri>". */
    fun setBackground(value: String) = update { it.copy(background = value) }

    // ---- Qulf ekrani PIN'i (EncryptedSharedPreferences'da saqlanadi) ----

    /** PIN sozlanganmi (UI'da "sozlangan/sozlanmagan" holati, matn ko'rsatilmaydi). */
    fun lockPinSet(): Boolean =
        graph.secrets.getString(com.yuna.launcher.data.repository.SecretStore.KEY_LOCK_PIN).isNotBlank()

    /**
     * Qulf PIN'ini saqlash: faqat raqamlar, 4 xona. Bo'sh satr - qulfni
     * o'chiradi (SecretStore.putString blank bo'lsa yozuvni remove qiladi).
     */
    fun setLockPin(pin: String) {
        val clean = pin.filter { it.isDigit() }.take(4)
        viewModelScope.launch {
            runCatching { graph.secrets.putString(com.yuna.launcher.data.repository.SecretStore.KEY_LOCK_PIN, clean) }
                .onSuccess {
                    _messages.tryEmit(if (clean.isBlank()) "Qulf PIN'i o'chirildi" else "Qulf PIN'i saqlandi")
                }
                .onFailure { _messages.tryEmit("PIN saqlanmadi: ${it.message}") }
        }
    }

    /** Rasmi tanlab fonga qo'yish: persistable ruxsat + xotira. */
    fun applyPickedWallpaper(uri: android.net.Uri, asSystemWallpaper: Boolean) {
        viewModelScope.launch {
            val persisted = graph.wallpaperSource.persistReadPermission(uri)
            if (asSystemWallpaper) {
                val ok = graph.wallpaperSource.setSystemWallpaper(uri)
                _messages.tryEmit(if (ok) "Tizim devori yangilandi" else "Devorni o'rnatib bo'lmadi (ruxsat yo'q)")
                if (ok) setBackground(AssistantSettings.BACKGROUND_SYSTEM)
                return@launch
            }
            if (!persisted) {
                _messages.tryEmit("Rasmga doimiy ruxsat olib bo'lmadi - fon qayta o'chadi")
            }
            setBackground("image:$uri")
        }
    }

    /** Onboarding/hudud xabarlarini "ko'rdim" deb belgilash. */
    fun completeOnboarding(userName: String) {
        update {
            it.copy(
                userName = userName.trim().ifBlank { it.userName },
                onboardingDone = true,
                privacyNoticeSeen = true,
            )
        }
    }

    /** Ma'lumotlarni tozalash (suhbat, sevimlilar, sozlama, kalitlar). */
    fun wipeAll(onDone: () -> Unit) = graph.wipeAll(onDone)

    /** Tanlangan provayder (kerak bo'lsa zaxira zanjiri) bilan sinov so'rovi. */
    fun testConnection() {
        viewModelScope.launch {
            val s = graph.settingsRepository.settings.value
            val key = graph.settingsRepository.readApiKey()
            val custom = com.yuna.launcher.assistant.online.ProviderConfig(
                baseUrl = s.aiBaseUrl,
                model = s.aiModel,
                apiKey = key,
                timeoutMs = s.timeoutMs,
            )
            val chain = com.yuna.launcher.assistant.online.ProviderPresets
                .failoverChain(s.aiProvider, custom)
                .map { it.copy(timeoutMs = s.timeoutMs) }
            if (chain.isEmpty()) {
                _messages.tryEmit("Xato: provayder manzili/modeli kiritilmagan")
                return@launch
            }
            _messages.tryEmit("Sinov so'rovi yuborilmoqda...")
            android.util.Log.i("YunaTest", "chain=${chain.map { it.baseUrl }}")
            var lastError = ""
            chain.forEachIndexed { index, config ->
                android.util.Log.i("YunaTest", "urinish #$index ${config.baseUrl}")
                val result = graph.onlineAI.complete(
                    config = config,
                    systemPrompt = "Sen Yunasansan. Faqat 'OK' deb javob ber.",
                    history = emptyList(),
                    userText = "ping",
                )
                when (result) {
                    is com.yuna.launcher.assistant.online.AiResult.Ok -> {
                        android.util.Log.i("YunaTest", "OK #$index: ${result.text.take(40)}")
                        val label = if (index == 0) "tanlangan provayder" else "zaxira #${index + 1}"
                        _messages.tryEmit("Bog'landi ($label): ${result.text.take(80)}")
                        return@launch
                    }
                    is com.yuna.launcher.assistant.online.AiResult.Failed -> {
                        android.util.Log.w("YunaTest", "FAIL #$index: ${result.message}")
                        lastError = result.message
                    }
                }
            }
            _messages.tryEmit("Xato: $lastError (barcha provayderlar urib ko'rildi)")
        }
    }

    // ---------------- Uyg'otish so'zi "Yuna" ----------------

    /** Hosil bo'lgan xabarlar (sozlanma toast'lari bir kanaldan). */
    private val _wakeMessages = MutableSharedFlow<String>(extraBufferCapacity = 4)
    val wakeMessages: SharedFlow<String> = _wakeMessages.asSharedFlow()

    /** Yozilgan namunalar soni (UI holat qatori uchun, IO'dan o'qilmaydi - kichik fayl). */
    fun wakeSampleCount(): Int = WakeWordController.sampleCount(graph.app)

    /** Yoqish/o'chirish: xizmatni boshqaradi + wakeWordEnabled saqlaydi. */
    fun setWakeWord(enabled: Boolean) {
        val message = WakeWordController.applyEnabled(graph.app, enabled)
        // applyEnabled faqat muvaffiqiyatda "yoqildi"/"o'chirildi" deb javob beradi;
        // aks holda (namuna/ruxsat yo'q) holat o'zgarmaydi.
        val applied = message.startsWith("Uyg'otish yoqildi") ||
            message.contains("o'chirildi")
        if (applied) {
            update { it.copy(wakeWordEnabled = enabled) }
        }
        _wakeMessages.tryEmit(message)
    }

    /** Bitta yozuv/vazifa aynan paytida true (tugmalarni o'chirish uchun). */
    private val _wakeBusy = MutableStateFlow(false)
    val wakeBusy: StateFlow<Boolean> = _wakeBusy.asStateFlow()

    /** UI'dan ko'rsatiladigan qo'shimcha izoh (AuthPrompt mavjud emasligi kabi). */
    fun wakeInfo(message: String) {
        _wakeMessages.tryEmit(message)
    }

    /** Profil holati matni (bo'saga/gray zona/numunalar soni). */
    fun wakeProfileSummary(): String = WakeWordController.profileSummary(graph.app)

    /**
     * Bloklovchi mikrofon/fayl vazifasini IO'da bajaradi: tugma "kutmoqda"
     * holatida qoladi, natija wakeMessages orqali tepadagi xabr paneliga chiqadi.
     */
    private fun runWakeTask(startLabel: String, action: () -> String) {
        if (_wakeBusy.value) {
            _wakeMessages.tryEmit("Bir amal bajarilyapti - tugaguncha kuting")
            return
        }
        viewModelScope.launch {
            _wakeBusy.value = true
            _wakeMessages.tryEmit(startLabel)
            val result = withContext(Dispatchers.IO) {
                runCatching(action).getOrElse { error -> "Xato: ${error.message ?: error.javaClass.simpleName}" }
            }
            _wakeBusy.value = false
            _wakeMessages.tryEmit(result)
            // Profil o'chirilsa - xizmat + sozlama ham o'chirib qoyiladi.
            if (result.contains("profil o'chirildi") && settings.value.wakeWordEnabled) {
                WakeService.stop(graph.app)
                update { it.copy(wakeWordEnabled = false) }
            }
        }
    }

    /**
     * "Ovoz profilini yaratish": eski profil o'chiriladi (UI tomonda
     * biometrik/PIN tasdig'idan so'ng) va yangi zanjir bilan birinchi
     * namuna yoziladi.
     */
    fun createVoiceProfile() = runWakeTask("Yangi profil - \"Yuna\" deb ayting") {
        WakeWordController.startFreshProfile(graph.app) { _wakeMessages.tryEmit(it) }
    }

    /** "Namuna yozish": bitta "Yuna" namunasi (sifat bo'ylagidan o'tsa saqlanadi). */
    fun recordProfileSample() = runWakeTask("\"Yuna\" deb ayting...") {
        WakeWordController.enrollSample(graph.app) { _wakeMessages.tryEmit(it) }
    }

    /** "Yozuv sifatini tekshirish": o'lchaydi, saqlamaydi. */
    fun checkRecordingQuality() = runWakeTask("Sifat tekshirilmoqda - \"Yuna\" deb ayting") {
        WakeWordController.checkQuality(graph.app)
    }

    /** "Shovqinni kamaytirish": denoise GACHA/KEYIN SNR taqqoslash. */
    fun previewDenoise() = runWakeTask("Shovqin o'lchanmoqda (2 s) - gapirmasligingiz mumkin") {
        WakeWordController.denoisePreview(graph.app)
    }

    /** "Mikrofonni tekshirish": signal bormi, ruxsat berilganmi. */
    fun testMicrophone() = runWakeTask("Mikrofon testi (1.5 s)...") {
        WakeWordController.micTest(graph.app)
    }

    /** "Namunani saqlash" fayldan (.wav/.ogg/.mp3) - bo'laklarga ajratib qo'shadi. */
    fun importProfileFromFile(uri: android.net.Uri) = runWakeTask("Fayl o'qilmoqda...") {
        WakeWordController.enrollFromFile(graph.app, uri)
    }

    /** "Ovoz profilini yangilash": bo'sagani qayta kalibrlash. */
    fun updateVoiceProfile() = runWakeTask("Profil yangilanmoqda...") {
        WakeWordController.updateProfile(graph.app)
    }

    /** "Ovoz profilini o'chirish" (xavfli amal - UI tomonda tasdiq so'raladi). */
    fun deleteVoiceProfile() = runWakeTask("O'chirilmoqda...") {
        WakeWordController.deleteProfile(graph.app)
    }

    fun resetWakeSamples() = deleteVoiceProfile()

    fun requestHomeRole(): android.content.Intent? = graph.homeRoleHelper.requestHomeIntent()

    fun openHomeChooser() {
        when (graph.appLauncher.openHomeSettings()) {
            com.yuna.launcher.platform.LaunchResult.OK -> Unit
            else -> _messages.tryEmit("Standart Home tanlash ekrani ochilmadi")
        }
    }

    companion object {
        fun factory(graph: AppGraph): ViewModelProvider.Factory =
            object : ViewModelProvider.Factory {
                @Suppress("UNCHECKED_CAST")
                override fun <T : ViewModel> create(modelClass: Class<T>): T =
                    SettingsViewModel(graph) as T
            }
    }
}
