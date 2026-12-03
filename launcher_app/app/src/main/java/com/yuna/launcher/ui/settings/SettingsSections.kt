package com.yuna.launcher.ui.settings

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TimePicker
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.yuna.launcher.character.YunaCharacterView
import com.yuna.launcher.domain.model.AssistantSettings
import com.yuna.launcher.domain.model.Reminder
import com.yuna.launcher.domain.model.YunaState
import com.yuna.launcher.voice.AuthPrompt
import com.yuna.launcher.ui.theme.HudSectionHeader
import com.yuna.launcher.ui.theme.YunaTextDim
import com.yuna.launcher.ui.theme.glassSurface
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Locale
import java.util.TimeZone

/** Bo'limlar uchun umumiy skrollabl kolon. */
@Composable
private fun SectionColumn(content: @Composable androidx.compose.foundation.layout.ColumnScope.() -> Unit) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(top = 8.dp, bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
        content = content,
    )
}

@Composable
private fun Hint(text: String) {
    Text(
        text = text,
        style = MaterialTheme.typography.bodySmall,
        color = YunaTextDim,
        modifier = Modifier.fillMaxWidth(),
    )
}

// ============================ 1. QAHRAMON ============================

@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun CharacterSection(viewModel: SettingsViewModel) {
    val settings by viewModel.settings.collectAsStateWithLifecycle()
    var preview by rememberSaveable { mutableStateOf(YunaState.IDLE.name) }

    SectionColumn {
        HudSectionHeader("Qahramon")
        Hint("Yuna 7 ta holatda ko'rsatiladi: IDLE, HAPPY, THINKING, SPEAKING, LISTENING, SLEEPY, SURPRISED.")

        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            YunaState.entries.forEach { st ->
                FilterChip(
                    selected = preview == st.name,
                    onClick = { preview = st.name },
                    label = { Text(st.name.lowercase().replaceFirstChar { it.uppercase() }) },
                )
            }
        }

        YunaCharacterView(
            state = YunaState.fromName(preview),
            scale = settings.characterScale,
            animationsEnabled = settings.animationsEnabled,
            modifier = Modifier
                .size(240.dp)
                .align(Alignment.CenterHorizontally),
        )

        Text("Hajmi: %.2f".format(settings.characterScale))
        Slider(
            value = settings.characterScale,
            onValueChange = { v -> viewModel.update { it.copy(characterScale = v) } },
            valueRange = 0.6f..1.6f,
        )

        Text("Bosh ekrandagi joylashuv")
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            listOf(
                AssistantSettings.POSITION_TOP to "Yuqorida",
                AssistantSettings.POSITION_CENTER to "Markazda",
                AssistantSettings.POSITION_BOTTOM to "Pastda",
            ).forEach { (value, label) ->
                FilterChip(
                    selected = AssistantSettings.normalizePosition(settings.characterPosition) == value,
                    onClick = { viewModel.update { it.copy(characterPosition = value) } },
                    label = { Text(label) },
                )
            }
        }
        Hint("Qahramon soat bilan panel orasidagi joyda yuqorida/markazda/pastda turadi.")

        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Animatsiyalar", modifier = Modifier.weight(1f))
            Switch(
                checked = settings.animationsEnabled,
                onCheckedChange = { v -> viewModel.update { it.copy(animationsEnabled = v) } },
            )
        }
        Hint("Animatsiyalarni o'chirish batareya va sekin qurilmalarda tezlik beradi.")
    }
}

// ============================ 2. FON ============================

private val COLOR_PRESETS = listOf(
    "Tungi binafsha" to "color:#FF3B1E78",
    "Neon moviy" to "color:#FF0A2A4A",
    "Qoramtir kul" to "color:#FF141418",
    "Aybolit" to "color:#FF2A0F33",
)

@Composable
fun WallpaperSection(viewModel: SettingsViewModel, onPickImage: () -> Unit) {
    val settings by viewModel.settings.collectAsStateWithLifecycle()

    SectionColumn {
        HudSectionHeader("Fon / Devor")
        FilterChip(
            selected = settings.background == AssistantSettings.BACKGROUND_SYSTEM,
            onClick = { viewModel.setBackground(AssistantSettings.BACKGROUND_SYSTEM) },
            label = { Text("Tizim devori (standard)", modifier = Modifier.fillMaxWidth()) },
        )
        Hint("Tizim devori launcher orqasida ko'rinadi - eng kam xotira sarfi.")

        Text("Rangli fon", style = MaterialTheme.typography.titleSmall)
        COLOR_PRESETS.forEach { (title, value) ->
            FilterChip(
                selected = settings.background == value,
                onClick = { viewModel.setBackground(value) },
                label = { Text(title, modifier = Modifier.fillMaxWidth()) },
            )
        }

        Text("Rasm tanlash", style = MaterialTheme.typography.titleSmall)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = onPickImage) { Text("Rasm tanla") }
            if (settings.background != AssistantSettings.BACKGROUND_SYSTEM &&
                !settings.background.startsWith("image:")
            ) {
                OutlinedButton(onClick = { viewModel.setBackground(AssistantSettings.BACKGROUND_SYSTEM) }) {
                    Text("Tizim devoriga qaytish")
                }
            }
        }
        if (settings.background.startsWith("image:")) {
            Hint("Hozirgi rasm: ${settings.background.removePrefix("image:").take(60)}…")
        }
        Hint(
            "Android 13+ da ruxsat bekor qilinishi mumkin: rasm o'qilmasa avtomatik " +
                "gradient fonga qaytiladi."
        )
    }
}

// ============================ 3. AI PROVAYDER ============================

@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun AiSection(viewModel: SettingsViewModel) {
    val settings by viewModel.settings.collectAsStateWithLifecycle()
    var baseUrl by remember(settings.aiBaseUrl) { mutableStateOf(settings.aiBaseUrl) }
    var model by remember(settings.aiModel) { mutableStateOf(settings.aiModel) }
    var keyInput by remember { mutableStateOf("") }
    val isCustom = settings.aiProvider.lowercase() == "maxsus"
    // Laptop (Tailscale) maydonlari - "Saqlash" bosilgunicha local holatda.
    var hubHost by remember(settings.hubHost) { mutableStateOf(settings.hubHost) }
    var hubPort by remember(settings.hubPort) { mutableStateOf(settings.hubPort.toString()) }
    var hubUserId by remember(settings.hubUserId) { mutableStateOf(settings.hubUserId) }
    var hubTokenInput by remember { mutableStateOf("") }

    SectionColumn {
        HudSectionHeader("AI provayder")
        Text("Provayderni tanlang", style = MaterialTheme.typography.titleSmall)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            com.yuna.launcher.assistant.online.ProviderPresets.ALL.forEach { preset ->
                FilterChip(
                    selected = settings.aiProvider.lowercase() == preset.kind.id,
                    onClick = { viewModel.update { it.copy(aiProvider = preset.kind.id) } },
                    label = { Text(preset.kind.title) },
                )
            }
            FilterChip(
                selected = isCustom,
                onClick = { viewModel.update { it.copy(aiProvider = "maxsus") } },
                label = { Text("Maxsus") },
            )
        }
        Hint(
            "Tanlangan provayderda limit tugasa yoki server javob bermasa, " +
                "keyingi tayyor provayderga avtomatik o'tiladi (yoqilsa - " +
                "faqat bittasi sinab ko'riladi)."
        )
        Row(
            verticalAlignment = Alignment.CenterVertically,
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text("Avto-almashish", modifier = Modifier.weight(1f))
            Switch(
                checked = settings.aiFailoverEnabled,
                onCheckedChange = { v -> viewModel.update { it.copy(aiFailoverEnabled = v) } },
            )
        }
        if (isCustom) {
            Hint(
                "Maxsus rejimda kalit faqat shifrlangan xotirada " +
                    "(EncryptedSharedPreferences) saqlanadi va loglarga yozilmaydi."
            )
            OutlinedTextField(
                value = baseUrl,
                onValueChange = { baseUrl = it },
                label = { Text("Base URL (masalan https://api.groq.com/openai/v1)") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = model,
                onValueChange = { model = it },
                label = { Text("Model nomi") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = keyInput,
                onValueChange = { keyInput = it },
                label = { Text(if (viewModel.apiKeySet) "Kalit saqlangan - o'zgartirish uchun yozing" else "API kalit") },
                singleLine = true,
                visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                modifier = Modifier.fillMaxWidth(),
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = {
                    viewModel.update { it.copy(aiBaseUrl = baseUrl.trim(), aiModel = model.trim()) }
                }) { Text("Saqlash") }
                OutlinedButton(onClick = { viewModel.saveApiKey(keyInput); keyInput = "" }) { Text("Kalitni saqla") }
            }
        }
        OutlinedButton(onClick = { viewModel.testConnection() }, modifier = Modifier.fillMaxWidth()) {
            Text("Ulanishni sinab ko'rish")
        }
        Text("Timeout: %.1f s".format(settings.timeoutMs / 1000f))
        Slider(
            value = settings.timeoutMs.toFloat(),
            onValueChange = { v -> viewModel.update { it.copy(timeoutMs = v.toInt()) } },
            valueRange = 5_000f..60_000f,
        )
        Text("Kontekst xabarlari: ${settings.contextMessages}")
        Slider(
            value = settings.contextMessages.toFloat(),
            onValueChange = { v -> viewModel.update { it.copy(contextMessages = v.toInt()) } },
            valueRange = 0f..24f,
            steps = 23,
        )
        Hint(
            "Barcha provayderlar javob bermasa yoki tarmoq bo'lmasa Yuna oflayn " +
                "qoidalarga qaytadi va javob uydirmaydi."
        )

        // -------------------- LAPTOP (TAILSCALE) --------------------
        Text("Laptopga uzatish (Tailscale)", style = MaterialTheme.typography.titleSmall)
        Hint(
            "Suhbat ENDI telefoningizning o'z AI provayderidan javob oladi. Bu " +
                "ulanish FAQAT 'eslab qol' deb bergan xotiralaringizni Tailscale " +
                "ulanganida avtomatik laptopdagi Aelira bazasiga uzatadi."
        )
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
            Text("Xotiralarni laptopga uzatish", modifier = Modifier.weight(1f))
            Switch(
                checked = settings.hubEnabled,
                onCheckedChange = { v -> viewModel.update { it.copy(hubEnabled = v) } },
            )
        }
        OutlinedTextField(
            value = hubHost,
            onValueChange = { hubHost = it },
            label = { Text("Laptop manzili (Tailscale IP, masalan 100.101.102.103)") },
            singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
            modifier = Modifier.fillMaxWidth(),
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            OutlinedTextField(
                value = hubPort,
                onValueChange = { hubPort = it.filter { c -> c.isDigit() }.take(5) },
                label = { Text("Port") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.weight(1f),
            )
            OutlinedTextField(
                value = hubUserId,
                onValueChange = { hubUserId = it },
                label = { Text("User ID (Telegram ID)") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.weight(1.5f),
            )
        }
        OutlinedTextField(
            value = hubTokenInput,
            onValueChange = { hubTokenInput = it },
            label = {
                Text(
                    if (viewModel.hubTokenSet) "Token saqlangan - o'zgartirish uchun yozing"
                    else "Hub tokeni (AGENT_TOKEN bilan bir xil)",
                )
            },
            singleLine = true,
            visualTransformation = PasswordVisualTransformation(),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
            modifier = Modifier.fillMaxWidth(),
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = {
                viewModel.update {
                    it.copy(
                        hubHost = hubHost.trim(),
                        hubPort = hubPort.toIntOrNull() ?: 8790,
                        hubUserId = hubUserId.trim(),
                    )
                }
            }) { Text("Saqlash") }
            OutlinedButton(onClick = {
                viewModel.saveHubToken(hubTokenInput); hubTokenInput = ""
            }) { Text("Tokenni saqla") }
        }
        OutlinedButton(
            onClick = { viewModel.testHubConnection() },
            modifier = Modifier.fillMaxWidth(),
        ) { Text("Laptop bilan bog'lanishni sinash") }
        if (settings.hubEnabled && (settings.hubHost.isBlank() || settings.hubUserId.isBlank())) {
            Hint("Diqqat: manzil va User ID to'ldirilsa - xotiralar ulanganda laptopga yuboriladi.")
        }
    }
}

// ============================ 4. OVOZ ============================

@Composable
fun VoiceSection(
    viewModel: SettingsViewModel,
    onRequestMic: () -> Unit,
    onPickAudio: () -> Unit,
) {
    val settings by viewModel.settings.collectAsStateWithLifecycle()
    val status = viewModel.voiceStatus

    SectionColumn {
        HudSectionHeader("Ovoz")
        StatusLine("Nutqni matnga aylantirish (STT) mavjud", status.sttAvailable)
        StatusLine("Mikrofon ruxsati", status.micPermissionGranted)
        StatusLine("O'zbek tilida TTS mavjud", status.uzSupported)
        if (!status.micPermissionGranted) {
            Button(onClick = onRequestMic) { Text("Mikrofon ruxsati so'rash") }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Javobni ovozda o'qib bersin", modifier = Modifier.weight(1f))
            Switch(
                checked = settings.voiceReplyEnabled,
                onCheckedChange = { v -> viewModel.update { it.copy(voiceReplyEnabled = v) } },
            )
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                text = "Onlayn o'zbek ovozi (VoiceLab - Windows bilan bir xil)",
                modifier = Modifier.weight(1f),
            )
            Switch(
                checked = settings.edgeTtsEnabled,
                onCheckedChange = { v -> viewModel.update { it.copy(edgeTtsEnabled = v) } },
            )
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                text = "Quloqchin sensoridan mikrofonni ochish",
                modifier = Modifier.weight(1f),
            )
            Switch(
                checked = settings.headsetMicEnabled,
                onCheckedChange = { v -> viewModel.update { it.copy(headsetMicEnabled = v) } },
            )
        }
        Text(
            "Bluetooth quloqchin sensorini bir marta bosganda Yuna mikrofoni " +
                "ochiladi (bosh ekranda/suhbatda). O'chirsangiz sensor musiqani " +
                "boshqaradi.",
            style = MaterialTheme.typography.bodySmall,
            color = YunaTextDim,
        )
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                text = "Qo'lsiz ovozli suhbat", 
                modifier = Modifier.weight(1f),
            )
            Switch(
                checked = settings.handsFreeEnabled,
                onCheckedChange = { v -> viewModel.update { it.copy(handsFreeEnabled = v) } },
            )
        }
        Text(
            "Sensor/tugma bosilganda suhbat halqasi ishga tushadi: Yuna javobni " +
                "ovozda aytadi, so'ng mikrofon avtomatik qayta ochiladi. Javoblar " +
                "uchun ovozli javob ham yoqiladi. To'xtatish: \"to'xta\".",
            style = MaterialTheme.typography.bodySmall,
            color = YunaTextDim,
        )
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                text = "Javobni Bluetooth quloqchiga chiqarish",
                modifier = Modifier.weight(1f),
            )
            Switch(
                checked = settings.btHeadsetAudioEnabled,
                onCheckedChange = { v -> viewModel.update { it.copy(btHeadsetAudioEnabled = v) } },
            )
        }
        Text(
            "Bluetooth quloqchin ulanganda javob ovozi shu quloqchiga yo'naltiriladi " +
                "(ASSISTANT audio). O'chirsangiz javob telefon dinamikidan chiqadi.",
            style = MaterialTheme.typography.bodySmall,
            color = YunaTextDim,
        )
        Text("Tezlik: %.2f".format(settings.speechRate))
        Slider(
            value = settings.speechRate,
            onValueChange = { v -> viewModel.update { it.copy(speechRate = v) } },
            valueRange = 0.5f..2.0f,
        )
        Text("Ohang: %.2f".format(settings.speechPitch))
        Slider(
            value = settings.speechPitch,
            onValueChange = { v -> viewModel.update { it.copy(speechPitch = v) } },
            valueRange = 0.5f..2.0f,
        )
        Hint(
            "Yuna doimiy tinglamaydi - mikrofon faqat tugma bosilganda bir marta ochiladi. " +
                "Balandlik tizim media ovoz balandligi bilan sozlanadi (Android TTS API'ida " +
                "javob bo'yicha alohida gain yo'q)."
        )
        Hint(
            "Android'da o'zbek tilida TTS yo'q. Onlayn o'zbek ovozi yoqilgan bo'lsa va " +
                "internet bo'lsa javob VoiceLab ovozi (Windows ilovasidagi bilan bir xil) " +
                "bilan o'qiladi; VoiceLab ishlamasa Edge TTS (uz-UZ-MadinaNeural), " +
                "internet bo'lmasa tizim TTS'iga qaytadi."
        )

        VoiceProfileSection(viewModel, onRequestMic, onPickAudio, settings, status.micPermissionGranted)
    }
}

/**
 * "OVOZ PROFILI" bo'limi - topshiriqdagi 8 imkoniyat: yaratish, namuna yozish,
 * yozuv sifatini tekshirish, shovqinni kamaytirish, namunani saqlash (fayldan),
 * profilni yangilash, profilni o'chirish, mikrofonni tekshirish.
 *
 * Maxfiylik: namunalar FAQAT shu telefonning xususiy papkasida (`wake_yuna.bin`),
 * ulardan audio tiklab bo'lmaydi (MFCC belgisi), tarmoqqa chiqmaydi.
 * Xavfli tugmalar (yaratish-eskini almashtirish va o'chirish) biometrik yoki
 * telefon PIN'i bilan tasdiqlanadi - chunki ovoz tanish yagona xavfsizlik
 * vositasi emas.
 */
@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun VoiceProfileSection(
    viewModel: SettingsViewModel,
    onRequestMic: () -> Unit,
    onPickAudio: () -> Unit,
    settings: AssistantSettings,
    micGranted: Boolean,
) {
    val busy by viewModel.wakeBusy.collectAsStateWithLifecycle()
    var summary by remember { mutableStateOf(viewModel.wakeProfileSummary()) }
    val activity = LocalContext.current as? FragmentActivity

    fun refreshSummary() { summary = viewModel.wakeProfileSummary() }

    // Vazifa tugagach (busy false bo'lgach) profil holatini qayta o'qiymiz.
    androidx.compose.runtime.LaunchedEffect(busy) { if (!busy) refreshSummary() }

    /** Tasdiq talab qiluvchi amal: biometrik/PIN bo'lmasa - bajarilmaydi. */
    fun withAuth(action: () -> Unit) {
        val act = activity
        if (act == null || !AuthPrompt.isAvailable(act)) {
            viewModel.wakeInfo(
                "Tasdiq imkoni yo'q: telefonda biometrik yoki PIN qulf sozlanmagan. " +
                    "Xavfli amal bajarilmadi."
            )
            return
        }
        AuthPrompt.authenticate(
            act,
            "Qo'shimcha tasdiq",
            "Bu amal ovoz profilini o'zgartiradi - biometrik yoki PIN kiriting",
        ) { ok ->
            if (ok) action() else viewModel.wakeInfo("Bekor qilindi - profil o'zgarmadi")
        }
    }

    Text(
        "Ovoz profili: \"Yuna\" (faqat sizning ovozingiz)",
        style = MaterialTheme.typography.titleSmall,
        modifier = Modifier.padding(top = 12.dp),
    )
    Hint(summary)

    FlowRow(
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Button(enabled = !busy && micGranted, onClick = {
            if (!micGranted) onRequestMic() else withAuth { viewModel.createVoiceProfile() }
        }) { Text("1. Ovoz profilini yaratish") }
        Button(enabled = !busy && micGranted, onClick = {
            if (!micGranted) onRequestMic() else viewModel.recordProfileSample()
        }) { Text("2. Namuna yozish") }
        OutlinedButton(enabled = !busy && micGranted, onClick = {
            if (!micGranted) onRequestMic() else viewModel.checkRecordingQuality()
        }) { Text("3. Yozuv sifatini tekshirish") }
        OutlinedButton(enabled = !busy && micGranted, onClick = {
            if (!micGranted) onRequestMic() else viewModel.previewDenoise()
        }) { Text("4. Shovqinni kamaytirish") }
        OutlinedButton(enabled = !busy, onClick = onPickAudio) {
            Text("5. Namunani saqlash (fayldan)")
        }
        OutlinedButton(enabled = !busy, onClick = { viewModel.updateVoiceProfile() }) {
            Text("6. Profilni yangilash")
        }
        OutlinedButton(enabled = !busy, onClick = { withAuth { viewModel.deleteVoiceProfile() } }) {
            Text("7. Profilni o'chirish")
        }
        OutlinedButton(enabled = !busy && micGranted, onClick = {
            if (!micGranted) onRequestMic() else viewModel.testMicrophone()
        }) { Text("8. Mikrofonni tekshirish") }
    }

    if (busy) {
        Hint("Yozib bo'lguncha kutang - mikrofon band, ikkinchi tugma ishlamaydi.")
    }

    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 8.dp)) {
        Text(
            text = "Shubhali moslikda qayta tekshirish",
            modifier = Modifier.weight(1f),
        )
        Switch(
            checked = settings.wakeGrayRecheck,
            onCheckedChange = { v -> viewModel.update { it.copy(wakeGrayRecheck = v) } },
        )
    }
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(
            text = "Xavfli amallar uchun biometrik/PIN",
            modifier = Modifier.weight(1f),
        )
        Switch(
            checked = settings.authSensitiveRequired,
            onCheckedChange = { v -> viewModel.update { it.copy(authSensitiveRequired = v) } },
        )
    }
    Hint(
        if (activity != null) AuthPrompt.statusText(activity) else AuthPrompt.NO_ACTIVITY_TEXT
    )

    // -------- Uyg'otish so'zi --------
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 8.dp)) {
        Text(
            text = "Ovoz bilan uyg'otish (doimiy tinglagich)",
            modifier = Modifier.weight(1f),
        )
        Switch(
            checked = settings.wakeWordEnabled,
            onCheckedChange = { v ->
                if (v && !micGranted) onRequestMic()
                viewModel.setWakeWord(v)
            },
        )
    }
    Hint(
        "Uyg'otish yoqilganda telefonda bildirishnoma turadi (mikrofon ochiq ekan " +
            "ko'rinib turadi) - yashirin yozish YO'Q. Xona mutlaqo jim bo'lishi shart " +
            "emas: shovqin kuchli bo'lsa sifat bo'ylagi \"qayta yozing\" deydi va " +
            "yomon yozuv profilga saqlanmaydi. Batareya: tinimaydi, doimiy RMS " +
            "tahlil ishlaydi - kerak bo'lmasa o'chirib qo'ying."
    )
    Hint(
        "Ovozga taqlid yoki oldindan yozib olingan audio xavfi: shu sababli (1) " +
            "kelishim talab qilinadi (3+ namunada kamida 2 moslik), (2) shubhali " +
            "moslik qayta tekshiruvni so'raydi, (3) xavfli amallar biometrik/PIN " +
            "bilan tasdiqlanadi. Ovoz tanish yagona xavfsizlik vositasi emas."
    )
}

@Composable
private fun StatusLine(label: String, ok: Boolean) {
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
        Text(
            text = if (ok) "✓" else "✗",
            color = if (ok) Color(0xFF7BE495) else Color(0xFFFF5C7A),
            fontSize = 18.sp,
        )
        Text("  $label", modifier = Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
    }
}

// ============================ 4b. ESLATMALAR (lokal) ============================

/**
 * Mahalliy eslatmalar: internet shart emas. Vaqt kelganda AlarmManager
 * bildirishnoma ko'rsatadi; telefon o'chsa ham reboot'dan keyin tiklanadi.
 */
@OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)
@Composable
fun RemindersSection(viewModel: SettingsViewModel, onRequestNotifications: () -> Unit) {
    val reminders by viewModel.reminders.collectAsStateWithLifecycle()
    var text by rememberSaveable { mutableStateOf("") }
    var repeatDaily by rememberSaveable { mutableStateOf(false) }
    var showDatePicker by rememberSaveable { mutableStateOf(false) }
    var showTimePicker by rememberSaveable { mutableStateOf(false) }
    // Tanlangan sana+vaqt (ms, sekundilar 0 ga yaxlitlanadi)
    val picked = remember { mutableStateOf(System.currentTimeMillis() + 5 * 60_000L) }
    val formatter = remember { SimpleDateFormat("dd MMM yyyy, HH:mm", Locale.forLanguageTag("uz")) }
    val notificationsOk = viewModel.notificationsEnabled()
    val exactOk = viewModel.exactAlarmsEnabled()
    val ctx = LocalContext.current

    SectionColumn {
        HudSectionHeader("Eslatmalar")
        StatusLine("Bildirishnomalar ruxsati", notificationsOk)
        if (!notificationsOk) {
            Button(onClick = onRequestNotifications) { Text("Bildirishnoma ruxsatini so'rash") }
        }
        // Android 12+: aniq alarm bo'lmasa eslatma Doze'da kechikishi mumkin.
        StatusLine("Aniq alarm ruxsati", exactOk)
        if (!exactOk) {
            Button(onClick = {
                viewModel.exactAlarmSettingsIntent()?.let {
                    runCatching { ctx.startActivity(it) }
                }
            }) { Text("Aniq alarm ruxsatini ochish") }
        }
        Hint(
            "Eslatmalar butunlay lokaldan ishlaydi: internet kerak emas. Telefon " +
                "o'chib-yongilsa ham qayta tiklanadi; kunlik takrorlovchilar avtomatik " +
                "keyingi kunga suriladi."
        )

        Text("Yangi eslatma", style = MaterialTheme.typography.titleSmall)
        OutlinedTextField(
            value = text,
            onValueChange = { text = it },
            label = { Text("Nima eslatay? (masalan: dori ichish)") },
            modifier = Modifier.fillMaxWidth(),
        )
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                text = "Vaqt: ${formatter.format(picked.value)}",
                modifier = Modifier.weight(1f),
                style = MaterialTheme.typography.bodyMedium,
            )
            TextButton(onClick = { showDatePicker = true }) { Text("Sana") }
            TextButton(onClick = { showTimePicker = true }) { Text("Soat") }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Har kuni takrorlansin", modifier = Modifier.weight(1f))
            Switch(checked = repeatDaily, onCheckedChange = { repeatDaily = it })
        }
        Button(onClick = {
            viewModel.addReminder(text, picked.value, repeatDaily)
            text = ""
        }) { Text("Eslatma qo'shish") }

        Text(
            text = if (reminders.isEmpty()) "Hozircha eslatmalar yo'q." else "Rejadagi eslatmalar",
            style = MaterialTheme.typography.titleSmall,
        )
        reminders.forEach { r ->
            ReminderRow(r, formatter, onDelete = { viewModel.deleteReminder(r.id) })
        }
    }

    if (showDatePicker) {
        val dateState = rememberDatePickerState(initialSelectedDateMillis = picked.value)
        DatePickerDialog(
            onDismissRequest = { showDatePicker = false },
            confirmButton = {
                TextButton(onClick = {
                    dateState.selectedDateMillis?.let { utcMillis ->
                        // DatePicker UTC yarim tun qaytaradi: kunni mahalliy
                        // vaqt hissaiga o'tkazamiz, soat/daqiqani saqlaymiz.
                        val utc = Calendar.getInstance(TimeZone.getTimeZone("UTC")).apply {
                            timeInMillis = utcMillis
                        }
                        val local = Calendar.getInstance().apply {
                            timeInMillis = picked.value
                            set(Calendar.YEAR, utc.get(Calendar.YEAR))
                            set(Calendar.MONTH, utc.get(Calendar.MONTH))
                            set(Calendar.DAY_OF_MONTH, utc.get(Calendar.DAY_OF_MONTH))
                        }
                        picked.value = local.timeInMillis
                    }
                    showDatePicker = false
                }) { Text("Tanlash") }
            },
            dismissButton = {
                TextButton(onClick = { showDatePicker = false }) { Text("Bekor") }
            },
        ) {
            DatePicker(state = dateState)
        }
    }

    if (showTimePicker) {
        val timeState = rememberTimePickerState(
            initialHour = Calendar.getInstance().apply { timeInMillis = picked.value }
                .get(Calendar.HOUR_OF_DAY),
            initialMinute = Calendar.getInstance().apply { timeInMillis = picked.value }
                .get(Calendar.MINUTE),
            is24Hour = true,
        )
        AlertDialog(
            onDismissRequest = { showTimePicker = false },
            title = { Text("Vaqt tanlang") },
            text = { TimePicker(state = timeState) },
            confirmButton = {
                TextButton(onClick = {
                    val cal = Calendar.getInstance().apply {
                        timeInMillis = picked.value
                        set(Calendar.HOUR_OF_DAY, timeState.hour)
                        set(Calendar.MINUTE, timeState.minute)
                        set(Calendar.SECOND, 0)
                        set(Calendar.MILLISECOND, 0)
                    }
                    picked.value = cal.timeInMillis
                    showTimePicker = false
                }) { Text("OK") }
            },
            dismissButton = {
                TextButton(onClick = { showTimePicker = false }) { Text("Bekor") }
            },
        )
    }
}

@Composable
private fun ReminderRow(reminder: Reminder, formatter: SimpleDateFormat, onDelete: () -> Unit) {
    Row(
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier
            .fillMaxWidth()
            .glassSurface(corner = 16, alpha = 0.22f)
            .padding(horizontal = 12.dp, vertical = 8.dp),
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(reminder.text, style = MaterialTheme.typography.bodyLarge)
            Text(
                text = formatter.format(reminder.timeAt) +
                    if (reminder.repeatDaily) " · har kuni" else "",
                style = MaterialTheme.typography.bodySmall,
                color = YunaTextDim,
            )
        }
        OutlinedButton(onClick = onDelete) { Text("O'chirish") }
    }
}

// ============================ 5. MAXFIYLIK ============================

@Composable
fun PrivacySection(viewModel: SettingsViewModel, onLockPreview: () -> Unit) {
    val settings by viewModel.settings.collectAsStateWithLifecycle()
    var showWipe by rememberSaveable { mutableStateOf(false) }
    var wiped by rememberSaveable { mutableStateOf(false) }
    var pinInput by rememberSaveable { mutableStateOf("") }
    var lockSet by remember { mutableStateOf(viewModel.lockPinSet()) }

    SectionColumn {
        HudSectionHeader("Maxfiylik")

        // ---- Qulf ekrani PIN'i (mockup rasm 2) ----
        Text("Qulf ekrani PIN'i", style = MaterialTheme.typography.titleSmall)
        Hint(
            "PIN sozlasangiz, launcher qayta ochilganda avval qulf ekrani " +
                "ko'rsatiladi. Ochish: telefonning o'z yuz-biometrikasi " +
                "(avtomatik skan) yoki to'g'ri PIN. PIN faqat shu telefonda " +
                "shifrlab saqlanadi. Ovoz skani hozircha suhbat ekranida."
        )
        Hint(if (lockSet) "Hozir PIN sozlangan (qulf faol)." else "Hozir qulf o'chiq.")
        OutlinedTextField(
            value = pinInput,
            onValueChange = { pinInput = it.filter { c -> c.isDigit() }.take(4) },
            label = { Text(if (lockSet) "Yangi 4 xonali PIN" else "4 xonali PIN") },
            singleLine = true,
            visualTransformation = PasswordVisualTransformation(),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
            modifier = Modifier.fillMaxWidth(),
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = {
                if (pinInput.length == 4) {
                    viewModel.setLockPin(pinInput)
                    pinInput = ""
                    lockSet = true
                }
            }) { Text("PIN saqlash") }
            if (lockSet) {
                OutlinedButton(onClick = {
                    viewModel.setLockPin("")
                    lockSet = false
                }) { Text("Qulfni o'chirish") }
                OutlinedButton(onClick = onLockPreview) { Text("Ko'rish") }
            }
        }

        Text("Qanday ma'lumot saqlanadi?", style = MaterialTheme.typography.titleSmall)
        Hint(
            "Mahalliy: suhbat xabarlari, sevimli ilovalar, sozlamalar (Room bazasida). " +
                "API kaliti shifrlangan faylda. Rasm/ovoz yuborilmaydi, doimiy mikrofoni yo'q."
        )
        Hint(
            "Ovoz profili (wake_yuna.bin fayli) ham FAQAT shu telefonda: u yozilgan " +
                "audio EMAS, shuning uchun undan ovozingizni tiklab bo'lmaydi. " +
                "Ovozni o'chirish - Ovoz bo'limidagi 7-tugma (biometrik/PIN bilan). " +
                "Quyidagi \"Barcha ma'lumotni tozalash\" ovoz profilini ham o'chiradi."
        )
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Suhbatni AI'ga yuborishdan oldin ogohlantirishni ko'rsat", modifier = Modifier.weight(1f))
            Switch(
                checked = !settings.privacyNoticeSeen,
                onCheckedChange = { v -> viewModel.update { it.copy(privacyNoticeSeen = !v) } },
            )
        }
        Button(onClick = { showWipe = true }) { Text("Barcha ma'lumotni tozalash") }
        if (wiped) Hint("Ma'lumotlar o'chirildi. Sozlamalar boshlang'ich holatga qaytdi.")
    }

    if (showWipe) {
        AlertDialog(
            onDismissRequest = { showWipe = false },
            title = { Text("Ma'lumotlarni o'chirish") },
            text = { Text("Suhbat tarixi, sevimlilar, sozlamalar, API kaliti va OVOZ PROFILI o'chiriladi. Bu amalni qaytarib bo'lmaydi.") },
            confirmButton = {
                TextButton(onClick = {
                    showWipe = false
                    viewModel.wipeAll { wiped = true }
                }) { Text("O'chirilsin") }
            },
            dismissButton = {
                TextButton(onClick = { showWipe = false }) { Text("Bekor qilish") }
            },
        )
    }
}

// ============================ 6. HAQIDA ============================

@Composable
fun AboutSection(viewModel: SettingsViewModel, onSetHome: () -> Unit) {
    SectionColumn {
        HudSectionHeader("Haqida")
        Column(modifier = Modifier.fillMaxWidth().glassSurface(corner = 22, alpha = 0.24f).padding(14.dp)) {
            Text("Yuna Launcher 1.3", style = MaterialTheme.typography.titleMedium)
            Text("Android 16 (API 36) uchun AI launcher", style = MaterialTheme.typography.bodySmall, color = YunaTextDim)
        }
        Text(
            "Imkoniyatlar: ilovalarni ochish/qidirish/sevimlilar, soat, fon almashtirish, " +
                "matn va ovozli suhbat, telefon buyruqlari, onlayn AI (sozlangan bo'lsa) va " +
                "oflayn qoida javoblari.",
            style = MaterialTheme.typography.bodyMedium,
        )
        StatusLine("Standart Home sifatida tanlangan", viewModel.isHomeDefault)
        Button(onClick = onSetHome) { Text("Home sifatida tanlash") }
        Hint(
            "Cheklovlar: bu versiyada vidjetlar, ko'p ekranli drag-and-drop, backend-proxy " +
                "va o'zbek STT kafolati yo'q (qurilma xizmatiga bog'liq)."
        )
    }
}
