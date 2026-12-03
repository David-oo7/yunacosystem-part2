package com.yuna.launcher.voice

import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.AudioManager
import android.media.MediaPlayer
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.util.Log
import com.yuna.launcher.assistant.SpeechSink
import com.yuna.launcher.domain.model.AssistantSettings
import com.yuna.launcher.voice.edge.EdgeTts
import com.yuna.launcher.voice.voicelab.VoiceLabTts
import java.io.File
import java.util.Locale
import kotlin.math.roundToInt
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import kotlin.coroutines.resume

/** Ovoz xizmatlari holati (UI xabar berish uchun). */
data class VoiceStatus(
    val sttAvailable: Boolean,
    val ttsAvailable: Boolean,
    val uzSupported: Boolean,
    val micPermissionGranted: Boolean,
)

/**
 * Mikrofon (SpeechRecognizer) va nutq (TextToSpeech) boshqaruvi.
 *
 * Talablar (prompt 6-bo'lim):
 *  - mikrofon FAQAT ruxsat berilganda ishlatiladi;
 *  - doimiy fon tinglash YO'Q - tinglash faqat tugma bosilganda boshlanadi;
 *  - o'zbek tilini qurilma qo'llab-quvvatlamasa aniq xabar beriladi;
 *  - tezlik/ohang/balandlik sozlanadi.
 */
class VoiceManager(context: Context) : SpeechSink {

    private val appContext = context.applicationContext
    private val mainHandler = Handler(Looper.getMainLooper())

    private var recognizer: SpeechRecognizer? = null
    private var tts: TextToSpeech? = null
    private var ttsReady = false

    /** TTS tayyor bo'lguncha saqlanadigan navbatdagi matn. */
    private var pendingSpeak: String? = null

    // ---- Edge TTS (onlayn, uz-UZ-MadinaNeural) ----

    private val ioScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var edgeJob: Job? = null
    private var player: MediaPlayer? = null

    @Volatile private var edgeTtsEnabled = true
    @Volatile private var edgeRate = 1.0f
    @Volatile private var edgePitch = 1.0f

    /** Javobni (Edge TTS) Bluetooth quloqchin ulanganda shu quloqchiga chiqarami. */
    @Volatile private var btHeadsetAudioEnabled = true

    private val audioManager: AudioManager?
        get() = appContext.getSystemService(Context.AUDIO_SERVICE) as? AudioManager

    private val _listening = MutableStateFlow(false)
    val listening: StateFlow<Boolean> = _listening.asStateFlow()

    private val _partial = MutableStateFlow("")
    /** Tinglash paytidagi qismiy matn (UI ko'rsatishi uchun). */
    val partialTranscript: StateFlow<String> = _partial.asStateFlow()

    private val _speaking = MutableStateFlow(false)
    val speaking: StateFlow<Boolean> = _speaking.asStateFlow()

    fun sttAvailable(): Boolean = SpeechRecognizer.isRecognitionAvailable(appContext)

    fun status(): VoiceStatus = VoiceStatus(
        sttAvailable = sttAvailable(),
        ttsAvailable = tts != null && ttsReady,
        uzSupported = Locale.forLanguageTag("uz").let { loc ->
            val engine = tts
            engine != null && engine.isLanguageAvailable(loc) >= TextToSpeech.LANG_AVAILABLE
        },
        micPermissionGranted = androidx.core.content.ContextCompat.checkSelfPermission(
            appContext, android.Manifest.permission.RECORD_AUDIO
        ) == android.content.pm.PackageManager.PERMISSION_GRANTED,
    )

    /**
     * Sozlamalarni qo'llaydi: Android TTS tezlik/ohangi + Edge TTS kaliti.
     * (Balandlik tizim media ovozida.)
     */
    fun applySettings(settings: AssistantSettings) {
        edgeTtsEnabled = settings.edgeTtsEnabled
        btHeadsetAudioEnabled = settings.btHeadsetAudioEnabled
        edgeRate = settings.speechRate.coerceIn(0.5f, 2.0f)
        edgePitch = settings.speechPitch.coerceIn(0.5f, 2.0f)
        mainHandler.post {
            val engine = tts ?: return@post
            if (!ttsReady) return@post
            engine.setSpeechRate(settings.speechRate.coerceIn(0.5f, 2.0f))
            engine.setPitch(settings.speechPitch.coerceIn(0.5f, 2.0f))
        }
    }

    // ------------------------------------------------------------------ TTS

    private fun ensureTts(onReady: (() -> Unit)? = null) {
        if (tts != null) {
            if (ttsReady) onReady?.invoke()
            return
        }
        tts = TextToSpeech(appContext) { initStatus ->
            if (initStatus == TextToSpeech.SUCCESS) {
                val locale = Locale.forLanguageTag("uz")
                val result = tts?.setLanguage(locale)
                if (result == TextToSpeech.LANG_MISSING_DATA || result == TextToSpeech.LANG_NOT_SUPPORTED) {
                    // O'zbek yo'q bo'lsa - tizim standart tiliga o'tamiz (xabar beriladi).
                    tts?.setLanguage(Locale.getDefault())
                }
                tts?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                    override fun onStart(utteranceId: String?) {
                        _speaking.value = true
                    }

                    override fun onDone(utteranceId: String?) {
                        _speaking.value = false
                    }

                    @Deprecated("eski API")
                    override fun onError(utteranceId: String?) {
                        _speaking.value = false
                    }
                })
                ttsReady = true
                pendingSpeak?.let { text ->
                    pendingSpeak = null
                    doSpeak(text)
                }
                onReady?.invoke()
            } else {
                Log.w(TAG, "TextToSpeech ishga tushmadi: $initStatus")
                ttsReady = false
            }
        }
    }

    /**
     * Ovozli javob zanjiri:
     *  1. internet bor -> VoiceLab (Windows ilovasidagi BIR XIL ovoz);
     *  2. VoiceLab ishlamasa -> Edge TTS (MadinaNeural, o'zbek);
     *  3. sintez/play xatosi yoki internet yo'q -> Android TTS (mavjud til).
     * Android'da o'zbek TTS yo'qligi sababli (Google TTS `uz` ni qo'llab-
     * quvvatlamaydi) onlayn ovoz ASOSIY yo'l.
     */
    override fun speak(text: String) {
        if (text.isBlank()) return
        if (edgeTtsEnabled && isOnline()) {
            Log.i(TAG, "Onlayn TTS boshlandi: ${text.length} belgi, rate=${edgeRate}, pitch=${edgePitch}")
            edgeJob?.cancel()
            edgeJob = ioScope.launch {
                // 1) VoiceLab — Windows ilovasi bilan bir xil ovoz.
                val voiceLab = runCatching { VoiceLabTts().synthesize(text, speed = edgeRate) }
                if (voiceLab.isSuccess) {
                    Log.i(TAG, "VoiceLab tayyor: ${voiceLab.getOrThrow().size} bayt wav")
                    playAudio(voiceLab.getOrThrow(), "wav", text)
                    return@launch
                }
                Log.w(TAG, "VoiceLab javob bermadi - Edge TTS'ga o'tamiz", voiceLab.exceptionOrNull())

                // 2) Edge TTS — zaxira onlayn ovoz.
                val audio = runCatching {
                    EdgeTts().synthesize(
                        text,
                        rate = prosodyPercent(edgeRate),
                        pitch = prosodyPercent(edgePitch),
                    )
                }
                if (audio.isSuccess) {
                    Log.i(TAG, "Edge TTS tayyor: ${audio.getOrThrow().size} bayt mp3")
                    playAudio(audio.getOrThrow(), "mp3", text)
                } else {
                    Log.w(TAG, "Edge TTS javob bermadi - Android TTS'ga o'tamiz", audio.exceptionOrNull())
                    speakViaSystemTts(text)
                }
            }
        } else {
            speakViaSystemTts(text)
        }
    }

    /** Edge prosody formati: 1.0 -> "+0%", 1.2 -> "+20%", 0.7 -> "-30%". */
    private fun prosodyPercent(value: Float): String =
        "%+d%%".format(((value - 1.0f) * 100).roundToInt())

    private fun isOnline(): Boolean {
        val cm = appContext.getSystemService(Context.CONNECTIVITY_SERVICE)
            as? android.net.ConnectivityManager ?: return false
        val caps = cm.activeNetwork?.let { cm.getNetworkCapabilities(it) } ?: return false
        return caps.hasCapability(android.net.NetworkCapabilities.NET_CAPABILITY_INTERNET)
    }

    /** Bluetooth quloqchin (A2DP/SCO) ayni paytda audio chiqarish uchunfaolmi. */
    private fun headsetOutputActive(): Boolean {
        val am = audioManager ?: return false
        return runCatching { am.isBluetoothA2dpOn || am.isBluetoothScoOn }.getOrDefault(false)
    }

    /**
     * Javob ovozining audio yo'nalishi. Quloqchin ulanganda va funksiya
     * yoqilgan bo'lsa USAGE_ASSISTANT (Android 10+) - ovoz quloqchiga yo'naltiriladi;
     * aks holda USAGE_MEDIA (tinch holatda telefon dinamik/A2DP).
     */
    private fun voiceAudioAttributes(): AudioAttributes {
        val useHeadset = btHeadsetAudioEnabled && headsetOutputActive()
        val usage = if (useHeadset && Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            AudioAttributes.USAGE_ASSISTANT
        } else {
            AudioAttributes.USAGE_MEDIA
        }
        return AudioAttributes.Builder()
            .setUsage(usage)
            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
            .build()
    }

    /**
     * Audio baytlarini (mp3/wav) cache'ga yozib MediaPlayer'da chaladi. Bajarish
     * xatosi yoki tayyorgarlikning o'zi buzilsa - Android TTS zaxirasi
     * ishga tushadi (ovozli javob umuman yo'qolmasin).
     */
    private fun playAudio(bytes: ByteArray, ext: String, fallbackText: String) {
        val file = File(appContext.cacheDir, "tts_${System.currentTimeMillis()}.$ext")
        val written = runCatching { file.writeBytes(bytes) }.isSuccess
        if (!written) {
            runCatching { file.delete() }
            speakViaSystemTts(fallbackText)
            return
        }
        mainHandler.post {
            // Diqqat: bu yerda post-qilingan releasePlayer() chaqirish MUMKIN EMAS -
            // u keyingi runnable'da Ishga tushib, endigina yaratilgan YANGI
            // MediaPlayer'ni prepare holatida stop/release qilib, callback'larni
            // butunlay o'ldirar edi (fayl ham o'chmasdi). Shuning uchun inline.
            releasePlayerNow()
            val mp = MediaPlayer()
            player = mp
            var started = false
            mp.setAudioAttributes(voiceAudioAttributes())
            mp.setOnPreparedListener {
                started = true
                Log.i(TAG, "Onlayn ovoz ijrosi boshlandi")
                _speaking.value = true
                runCatching { it.start() }.onFailure {
                    _speaking.value = false
                    speakViaSystemTts(fallbackText)
                }
            }
            mp.setOnCompletionListener {
                Log.i(TAG, "Onlayn ovoz ijrosi tugadi")
                _speaking.value = false
                runCatching { file.delete() }
                releasePlayerNow()
            }
            mp.setOnErrorListener { _, what, extra ->
                Log.w(TAG, "Onlayn audio playback xatosi: what=$what extra=$extra")
                _speaking.value = false
                runCatching { file.delete() }
                releasePlayerNow()
                if (!started) speakViaSystemTts(fallbackText)
                true
            }
            val prepared = runCatching {
                mp.setDataSource(file.absolutePath)
                mp.prepareAsync()
            }
            if (prepared.isFailure) {
                _speaking.value = false
                runCatching { file.delete() }
                releasePlayerNow()
                speakViaSystemTts(fallbackText)
            }
        }
    }

    private fun releasePlayer() {
        mainHandler.post { releasePlayerNow() }
    }

    /** FAQAT main thread'dan chaqiriladi (yoki keyingi post ichida). */
    private fun releasePlayerNow() {
        player?.let { mp ->
            runCatching { if (mp.isPlaying) mp.stop() }
            runCatching { mp.release() }
        }
        player = null
    }

    /** Eski yo'l: Android TextToSpeech (zaxira). */
    private fun speakViaSystemTts(text: String) {
        if (ttsReady) {
            doSpeak(text)
        } else {
            // Birinchi chaqiruvda dvigatel hali tayyor emas - matnni saqlab,
            // init tugagach o'qiydigan bo'lamiz.
            pendingSpeak = text
            ensureTts()
        }
    }

    override fun stopSpeaking() {
        pendingSpeak = null
        edgeJob?.cancel()
        edgeJob = null
        releasePlayer()
        mainHandler.post { runCatching { tts?.stop() } }
        _speaking.value = false
    }

    private fun doSpeak(text: String) {
        mainHandler.post {
            val engine = tts ?: return@post
            runCatching {
                engine.speak(
                    text,
                    TextToSpeech.QUEUE_FLUSH,
                    null,
                    "yuna-${System.currentTimeMillis()}",
                )
            }.onFailure { Log.w(TAG, "TTS speak xatosi", it) }
        }
    }

    // ------------------------------------------------------------------ STT

    /**
     * Bir martalik tinglash. Matn qaytaradi; rad etilsa/xatoda - null.
     * Mikrofon ruxsati berilmagan bo'lsa darhol null (so'rov UI tomonda).
     *
     * [LISTEN_TIMEOUT_MS] ichunda hech qanday natija/xato kelmasa ham
     * `null` qaytariladi: ba'zi qurilmalarda (masalan Infinix/Transsion
     * STT dvigateli) `onResults`/`onError` umuman chaqirilmasligi mumkin -
     * timeout bo'lmasa `listening=true` abadiy qotib qolardi.
     */
    suspend fun listenOnce(languageTag: String = "uz-UZ"): String? {
        if (!sttAvailable()) return null
        if (!status().micPermissionGranted) return null

        val heard = withTimeoutOrNull(LISTEN_TIMEOUT_MS) {
            suspendCancellableCoroutine { cont ->
            mainHandler.post {
                recognizer?.destroy()
                val rec = SpeechRecognizer.createSpeechRecognizer(appContext)
                recognizer = rec
                _partial.value = ""
                _listening.value = true

                val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                    putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                    putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                    putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
                    if (languageTag.isNotBlank()) putExtra(RecognizerIntent.EXTRA_LANGUAGE, languageTag)
                }

                rec.setRecognitionListener(object : RecognitionListener {
                    override fun onReadyForSpeech(params: Bundle?) {}
                    override fun onBeginningOfSpeech() {}
                    override fun onRmsChanged(rmsdB: Float) {}
                    override fun onBufferReceived(buffer: ByteArray?) {}
                    override fun onEndOfSpeech() {}

                    override fun onError(error: Int) {
                        Log.w(TAG, "STT xato: $error")
                        finish()
                        cont.resume(null)
                    }

                    override fun onResults(bundle: Bundle?) {
                        val texts = bundle
                            ?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                        finish()
                        cont.resume(texts?.firstOrNull()?.trim())
                    }

                    override fun onPartialResults(partialResults: Bundle?) {
                        partialResults
                            ?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                            ?.firstOrNull()?.let { _partial.value = it }
                    }

                    override fun onEvent(eventType: Int, params: Bundle?) {}

                    private fun finish() {
                        _listening.value = false
                        _partial.value = ""
                        mainHandler.post {
                            runCatching { rec.destroy() }
                            if (recognizer === rec) recognizer = null
                        }
                    }
                })
                rec.startListening(intent)
            }
            cont.invokeOnCancellation {
                mainHandler.post {
                    runCatching { recognizer?.cancel() }
                    runCatching { recognizer?.destroy() }
                    recognizer = null
                    _listening.value = false
                }
            }
            }
        }
        if (heard == null) {
            // Timeout yoki xato: har qanday holatda tinglash holatini yopamiz.
            _listening.value = false
            _partial.value = ""
        }
        return heard
    }

    fun release() {
        edgeJob?.cancel()
        ioScope.coroutineContext[kotlinx.coroutines.Job]?.cancel()
        mainHandler.post {
            runCatching { recognizer?.destroy() }
            recognizer = null
            player?.let { mp ->
                runCatching { if (mp.isPlaying) mp.stop() }
                runCatching { mp.release() }
            }
            player = null
            runCatching { tts?.stop() }
            runCatching { tts?.shutdown() }
            tts = null
            ttsReady = false
        }
        _listening.value = false
        _speaking.value = false
    }

    private companion object {
        const val TAG = "YunaVoice"

        /** STT javob bermasa tinglashni shu vaqtdan keyin majburan yopamiz. */
        const val LISTEN_TIMEOUT_MS = 12_000L
    }
}
