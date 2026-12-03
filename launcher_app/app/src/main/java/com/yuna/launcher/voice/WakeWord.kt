package com.yuna.launcher.voice

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.net.Uri
import android.os.IBinder
import android.os.PowerManager
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import com.yuna.launcher.R
import com.yuna.launcher.di.AppGraph
import java.io.File
import kotlin.concurrent.thread
import kotlin.math.sqrt
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.launch

/**
 * "YUNA" UYG'OTISH SO'ZI - Continuous SpeechRecognizer EMAS.
 *
 * Avvalgi tajriba (android_app/WakeWord tarixi): uzluksiz SpeechRecognizer
 * mikrofonni "biip"-latadi, RECOGNIZER_BUSY thrash va batareya sarfini
 * keltirib chiqardi. Shu sababli bu yerda PAST DARAJALI yo'l: xom AudioRecord
 * + RMS VAD + [Voiceprint] ovoz izi taqqoslash. Foydalanuvchi "Yuna" deb
 * aytganda ovozlanish namunasi bilan 70% moslik bo'lsa uyg'onadi.
 *
 * Xotira: [WakeWordStore] (ilova xususiy fayli, kalit emas - oddiy MFCC
 * vektori, o'qib bo'lmaydigan ma'lumot).
 */

/** Uyg'onish hodisalar kanali - LauncherActivity obuna bo'ladi. */
object WakeBus {
    val events = MutableSharedFlow<WakeDecision>(extraBufferCapacity = 1)

    fun emitWake(decision: WakeDecision) {
        SpeakerSession.mark(decision)
        events.tryEmit(decision)
    }
}

/**
 * Ovoz profili fayli - ilovaning XUSUSIY papkasida (`files/wake_yuna.bin`).
 * Tarmoqqa hech qachon chiqmaydi, tashqi saqlagichga yozilmaydi.
 * Saqlanadigan ma'lumot - MFCC belgi vektorlari (tiklab bo'lmaydigan, qayta
 * shimlab bo'lmaydigan xulosa), audio EMAS.
 */
class WakeWordStore(context: Context) {

    private val file = File(context.applicationContext.filesDir, FILE_NAME)

    fun load(): WakeProfile = runCatching {
        if (!file.exists()) EMPTY else WakePrintCodec.decode(file.readBytes())
    }.getOrDefault(EMPTY)

    fun save(profile: WakeProfile): Boolean = runCatching {
        file.writeBytes(WakePrintCodec.encode(profile))
        true
    }.getOrDefault(false)

    fun count(): Int = load().count

    fun clear(): Boolean = runCatching { !file.exists() || file.delete() }.getOrDefault(false)

    /**
     * Yangi namunalar qo'shadi ([replace]=true - eski hammasi almashtiriladi),
     * keyin shaxsiy bo'sagani O'Z namunalardan qayta kalibrlaydi va saqlaydi.
     * @return saqlangan profil (muvaffiqiyatsiz - eski profil). 
     */
    fun addSamples(
        newSamples: List<WakeSample>,
        denoise: Boolean,
        replace: Boolean = false,
        maxSamples: Int = MAX_SAMPLES,
    ): WakeProfile {
        if (newSamples.isEmpty()) return load()
        val current = if (replace) EMPTY else load()
        val all = ArrayList(current.samples)
        all += newSamples
        while (all.size > maxSamples) all.removeAt(0)
        val profile = WakeProfile(
            samples = all,
            threshold = WakeCalibration.threshold(all),
            featureVersion = if (denoise) WakePrintCodec.FEATURE_DENOISE else WakePrintCodec.FEATURE_PLAIN,
            denoise = denoise,
        )
        return if (save(profile)) profile else current
    }

    /** "Ovoz profilini yangilash": audio qayta yozilmaydi, bo'saga yangilanadi. */
    fun recalibrate(): WakeProfile {
        val current = load()
        if (current.isEmpty) return current
        val updated = current.copy(threshold = WakeCalibration.threshold(current.samples))
        return if (save(updated)) updated else current
    }

    private companion object {
        const val FILE_NAME = "wake_yuna.bin"
        const val MAX_SAMPLES = 8
        val EMPTY = WakeProfile(
            emptyList(), WakePrintCodec.DEFAULT_THRESHOLD, WakePrintCodec.FEATURE_PLAIN, false,
        )
    }
}

/**
 * Xom mikrofon oqimi + RMS VAD: gap segmentini ajratib, ovoz profili bo'yicha
 * egani tekshiradi. [paused] - suhbat mikrofoni band bo'lganda to'xtatish.
 *
 * Profil qanday ishlangan bo'lsa ([WakeProfile.denoise]) tirik bo'lak ham
 * SHU zanjirdan o'tadi - aksi holda o'xshashlik ma'noga ega bo'lmas edi.
 */
class WakeListener(
    private val profileProvider: () -> WakeProfile,
    private val onWake: (WakeDecision) -> Unit,
    private val recheckProvider: () -> Boolean = { true },
) {

    @Volatile var paused: Boolean = false
        private set
    /** Pauza sabablari alohida: bitasi qolsa ham tinglagich pauzada qoladi. */
    private var pauseListen = false
    private var pauseSpeak = false
    fun setPauseListen(v: Boolean) { pauseListen = v; paused = pauseListen || pauseSpeak }
    fun setPauseSpeak(v: Boolean) { pauseSpeak = v; paused = pauseListen || pauseSpeak }
    @Volatile private var running = false
    private var worker: Thread? = null
    private var lastWakeAt = 0L

    /** Shubhali bo'lak vaqti - qayta tekshiruv oynasi ([RECHECK_WINDOW_MS]). */
    private var pendingGrayAt = 0L

    fun start() {
        if (running) return
        running = true
        worker = thread(isDaemon = true, name = "yuna-wake") { loop() }
    }

    fun stop() {
        running = false
        worker?.interrupt()
        worker = null
    }

    private fun loop() {
        while (running) {
            if (paused) {
                // Pauza: mikrofonni BUTUNLAY bo'shatamiz - Transsion'da
                // AudioRecord ochiq turganda SpeechRecognizer/TTS o'z vaqtida
                // mikrofonga kira olmaydi (suhbat buyruqlari eshitilmay qolardi).
                Thread.sleep(150)
                continue
            }
            if (!runSession()) return
        }
    }

    /** Bitta mikrofon sessiyasi; false - mikrofonni ochib bo'lmadi (thread tugaydi). */
    private fun runSession(): Boolean {
        val minBuf = AudioRecord.getMinBufferSize(
            RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT,
        ).coerceAtLeast(FRAME_SAMPLES * 4)
        val record = runCatching {
            AudioRecord(
                MediaRecorder.AudioSource.VOICE_RECOGNITION,
                RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT,
                minBuf * 2,
            )
        }.onFailure { Log.w(TAG, "AudioRecord yaratilmadi", it) }.getOrNull()
            ?: return false
        val pcm = ShortArray(FRAME_SAMPLES)
        val frame = FloatArray(FRAME_SAMPLES)
        val speech = ArrayList<Float>(RATE * 2) // maks ~1.5 s
        var quietFrames = 0
        var noiseFloor = 0f

        runCatching { record.startRecording() }.onFailure {
            Log.w(TAG, "AudioRecord ishga tushmadi", it)
            runCatching { record.release() }
            return false
        }
        try {
            while (running && !paused) {
                val read = record.read(pcm, 0, pcm.size)
                if (read <= 0) continue
                if (read < pcm.size) continue // qisman kadr - keyingisini kutamiz
                for (i in 0 until read) frame[i] = pcm[i] / 32768f
                val rms = rms(frame)
                val inSpeech = speech.isNotEmpty()
                // Shovqin poliga moslashamiz: xona shovqini STOP_RMS'dan yuqori
                // bo'lsa ham segment hech qachon yopilmas edi.
                if (!inSpeech) {
                    noiseFloor = if (noiseFloor <= 0f) rms else noiseFloor * 0.95f + rms * 0.05f
                }
                val startTh = maxOf(START_RMS, noiseFloor * 2.2f)
                val stopTh = maxOf(STOP_RMS, noiseFloor * 1.45f).coerceAtMost(startTh * 0.9f)

                when {
                    !inSpeech && rms >= startTh -> {
                        speech.addAll(frame.toList())
                    }

                    inSpeech -> {
                        speech.addAll(frame.toList())
                        if (rms < stopTh) quietFrames++ else quietFrames = 0
                        val segmentMax = MAX_SPEECH + STOP_FRAMES * FRAME_SAMPLES
                        // ~240 ms uzliksiz jimlik yoki uzunlik chegarasi - segment tugadi.
                        if (quietFrames >= STOP_FRAMES || speech.size >= segmentMax) {
                            // Segment tugadi - tahlil qil.
                            val seg = trimTrailing(speech)
                            speech.clear()
                            quietFrames = 0
                            if (seg.size < MIN_SPEECH) continue
                            if (System.currentTimeMillis() - lastWakeAt < COOLDOWN_MS) continue
                            analyse(seg)
                        }
                    }
                }
            }
        } finally {
            runCatching { record.stop() }
            runCatching { record.release() }
        }
        return true
    }

    /**
     * Bitta bo'lakni profilga qiyoslab QAROR chiqaradi ([SpeakerGate]):
     * OWNER - uyg'onish; UNCERTAIN - bir marta qayta tekshirish; REJECT - jim.
     */
    private fun analyse(seg: FloatArray) {
        val profile = profileProvider()
        if (profile.isEmpty) return
        val cleaned = if (profile.denoise) AudioDsp.denoise(AudioDsp.removeDc(seg)) else seg
        val embed = Voiceprint.embed(cleaned, RATE)
        val frames = Voiceprint.framesNormalized(cleaned, RATE)
            ?.let { SpeakerMatcher.flatten(it) } ?: FloatArray(0)
        val scores = SpeakerMatcher.combinedScores(embed, frames, profile.samples)
        val decision = SpeakerGate.decide(scores, profile.threshold)
        Log.i(
            TAG, "Segment: %d ms, moslik=%.3f (bo'saga=%.3f, %d/%d kelishim) => %s".format(
                seg.size * 1000 / RATE, decision.score, decision.threshold,
                decision.agreement, decision.requiredAgreement, decision.level,
            )
        )
        val now = System.currentTimeMillis()
        when (decision.level) {
            MatchLevel.OWNER -> {
                pendingGrayAt = 0L
                lastWakeAt = now
                Log.i(TAG, "UYG'ONISH (ega): o'xshashlik=%.3f".format(decision.score))
                onWake(decision)
            }
            MatchLevel.UNCERTAIN -> {
                val pending = pendingGrayAt != 0L && now - pendingGrayAt <= RECHECK_WINDOW_MS
                pendingGrayAt = 0L
                if (pending) {
                    // Ikkinchi bo'lak ham kamida shubhali - xavfsiz holatda
                    // uyg'onamiz, lekin daraja UNCERTAIN (xavfli amal tasdiq so'raydi).
                    lastWakeAt = now
                    Log.i(TAG, "UYG'ONISH (shubhali, qayta tekshirilgan): %.3f".format(decision.score))
                    onWake(decision)
                } else if (recheckProvider()) {
                    pendingGrayAt = now
                    Log.i(TAG, "Qayta tekshiruv kutilyapti...")
                }
            }
            else -> pendingGrayAt = 0L
        }
    }

    /** Dumidagi jimlik kadrlarini qirqib tashlaydi. */
    private fun trimTrailing(buf: ArrayList<Float>): FloatArray {
        var end = buf.size
        val stopFrames = STOP_FRAMES * FRAME_SAMPLES
        while (end > MIN_SPEECH && end - stopFrames >= MIN_SPEECH) {
            var sum = 0.0
            for (i in end - stopFrames until end) sum += buf[i] * buf[i]
            val r = sqrt(sum / stopFrames)
            if (r < STOP_RMS) end -= stopFrames / 2 else break
        }
        return FloatArray(end) { buf[it] }
    }

    private fun rms(frame: FloatArray): Float {
        var sum = 0.0
        for (f in frame) sum += f * f
        return sqrt(sum / frame.size).toFloat()
    }

    companion object {
        const val RATE = 16_000
        const val FRAME_SAMPLES = 320          // 20 ms
        const val START_RMS = 0.020f           // desktop VOICE_LOCK_START_RMS
        const val STOP_RMS = 0.007f
        const val MIN_SPEECH = RATE * 25 / 100 // >= 250 ms
        const val MAX_SPEECH = RATE * 15 / 10  // 1.5 s nutq ("Yu-na" qisqa)
        const val STOP_FRAMES = 12             // ~240 ms hangover
        const val COOLDOWN_MS = 2_000L
        /** Shubhali moslikdan keyin qayta aytishga beriladigan vaqt. */
        const val RECHECK_WINDOW_MS = 8_000L
        private const val TAG = "YunaWake"
    }
}

/**
 * Bir martalik xom yozuvlar (ro'yxatga olish/sifat/mikrofon testi uchun).
 * Faqat sozlamalar ekrani ochiq - ya'ni foydalanuvchi tugma bosganda - ishlaydi.
 * Mikrofon ochilishidan oldin fon tinglagichi pauza qilinadi ([withMicFree]).
 */
object WakeRecorder {

    /** [block] davomida fon tinglagichini pauza qiladi (mikrofon uchun kurashmaslik). */
    fun <T> withMicFree(block: () -> T): T {
        val previous = WakeService.activeListener?.paused ?: false
        WakeService.activeListener?.setPauseListen(true)
        return try {
            block()
        } finally {
            WakeService.activeListener?.setPauseListen(previous)
        }
    }

    fun hasPermission(context: Context): Boolean =
        ContextCompat.checkSelfPermission(context, android.Manifest.permission.RECORD_AUDIO) ==
            PackageManager.PERMISSION_GRANTED

    private fun openRecord(context: Context): AudioRecord? {
        if (!hasPermission(context)) return null
        val minBuf = AudioRecord.getMinBufferSize(
            WakeListener.RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT,
        ).coerceAtLeast(WakeListener.FRAME_SAMPLES * 4)
        return runCatching {
            AudioRecord(
                MediaRecorder.AudioSource.VOICE_RECOGNITION,
                WakeListener.RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT,
                minBuf * 2,
            )
        }.getOrNull()?.takeIf { it.state == AudioRecord.STATE_INITIALIZED }
    }

    /** Mikrofondan bitta "Yuna" segmentini yozadi (5 s oynada, maks ~1.5 s nutq). */
    fun recordSegment(context: Context): FloatArray? {
        val record = openRecord(context) ?: return null
        val pcm = ShortArray(WakeListener.FRAME_SAMPLES)
        val out = ArrayList<Float>(WakeListener.RATE * 2)
        var silenceFrames = 0
        var speechFrames = 0
        var noiseFloor = 0f
        val startedAt = System.currentTimeMillis()
        return runCatching {
            record.startRecording()
            while (System.currentTimeMillis() - startedAt < 5_000) {
                val read = record.read(pcm, 0, pcm.size)
                if (read != pcm.size) continue
                val frame = FloatArray(read) { pcm[it] / 32768f }
                var sum = 0.0
                for (f in frame) sum += f * f
                val rms = sqrt(sum / frame.size)
                if (speechFrames == 0) {
                    noiseFloor = if (noiseFloor <= 0f) rms.toFloat() else noiseFloor * 0.95f + rms.toFloat() * 0.05f
                }
                val startTh = maxOf(WakeListener.START_RMS, noiseFloor * 2.2f)
                val stopTh = maxOf(WakeListener.STOP_RMS, noiseFloor * 1.45f).coerceAtMost(startTh * 0.9f)
                if (rms >= startTh) {
                    speechFrames++
                    silenceFrames = 0
                } else if (speechFrames > 0 && rms < stopTh) {
                    silenceFrames++
                }
                if (speechFrames > 0) out.addAll(frame.toList())
                // Boshlangan va ~480 ms jimlik - segment tugadi.
                if (speechFrames > 0 && silenceFrames >= 24) break
                if (out.size > WakeListener.RATE * 15 / 10) break
            }
            if (out.size < WakeListener.MIN_SPEECH) null else FloatArray(out.size) { out[it] }
        }.getOrNull().also { close(record) }
    }

    /**
     * Mikrofonni [ms] davomida uzluksiz yozadi - "Mikrofonni tekshirish" va
     * shovqin/sifat o'lchovi uchun (VAD bilan qirqilmaydi, hammasi qaytadi).
     */
    fun recordWindow(context: Context, ms: Int = 2_000): FloatArray? {
        val record = openRecord(context) ?: return null
        val pcm = ShortArray(WakeListener.FRAME_SAMPLES)
        val out = ArrayList<Float>(WakeListener.RATE * ms / 1000 + WakeListener.FRAME_SAMPLES)
        val startedAt = System.currentTimeMillis()
        return runCatching {
            record.startRecording()
            while (System.currentTimeMillis() - startedAt < ms) {
                val read = record.read(pcm, 0, pcm.size)
                if (read <= 0) continue
                for (i in 0 until read) out.add(pcm[i] / 32768f)
            }
            if (out.isEmpty()) null else FloatArray(out.size) { out[it] }
        }.getOrNull().also { close(record) }
    }

    private fun close(record: AudioRecord) {
        runCatching { record.stop() }
        runCatching { record.release() }
    }
}

/**
 * Doimiy fon xizmati. Android 14+: foregroundServiceType="microphone" +
 * FOREGROUND_SERVICE_MICROPHONE ruxsati SHART. START_NOT_STICKY - jarayon
 * o'lsa tizim uni fonda qayta ochmasin (eski ForegroundServiceStartNotAllowed
 * crash halqasi xotirasi bilan).
 */
class WakeService : Service() {

    private var listener: WakeListener? = null
    private var wakeLock: PowerManager.WakeLock? = null
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopEverything()
            return START_NOT_STICKY
        }
        val ok = runCatching {
            createChannel()
            startForeground(NOTIF_ID, buildNotification())
        }.isSuccess
        if (!ok) {
            // Xavfsizlik: FGS ruxsat berilmasa (masalan fonda start) - crash
            // emas, jimgina to'xtaymiz.
            stopEverything()
            return START_NOT_STICKY
        }
        if (listener == null) startListening()
        // START_NOT_STICKY: jarayon o'lsa tizim fonda qayta ochmasin -
        // Android 12+ fonda startForeground()ni taqiqlaydi va crash
        // halqasi hosil bo'lardi (eski tajriba xotirasi).
        return START_NOT_STICKY
    }

    private fun startListening() {
        val graph = (application as? com.yuna.launcher.launcher.YunaApplication)?.graph
        val store = WakeWordStore(this)
        val l = WakeListener(
            profileProvider = { store.load() },
            onWake = { WakeBus.emitWake(it) },
            recheckProvider = {
                graph?.settingsRepository?.settings?.value?.wakeGrayRecheck ?: true
            },
        )
        activeListener = l
        // Suhbat mikrofoni yoki TTS javob paytida uyg'onish tinglagichi
        // pauza bo'ladi (mikrofon band + o'z ovozimizga uyg'onmaslik uchun).
        if (graph != null) {
            scope.launch {
                graph.voiceManager.listening.collect { l.setPauseListen(it) }
            }
            scope.launch {
                graph.voiceManager.speaking.collect { l.setPauseSpeak(it) }
            }
        }
        // Ekran o'chganda CPU uxlab qolmasin (aks holda aniqlash to'xtaydi).
        val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
        wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "yuna:wake").apply {
            setReferenceCounted(false)
            runCatching { acquire(10 * 60 * 60 * 1000L) } // 10 soat likx oldini olish
        }
        l.start()
        listener = l
    }

    private fun stopEverything() {
        listener?.stop()
        listener = null
        if (activeListener === listener || listener == null) activeListener = null
        runCatching { wakeLock?.takeIf { it.isHeld }?.release() }
        wakeLock = null
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    private fun createChannel() {
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        nm.createNotificationChannel(
            NotificationChannel(
                CHANNEL_ID,
                "Uyg'otish tinglagichi",
                NotificationManager.IMPORTANCE_LOW,
            ).apply { description = "\"Yuna\" so'zini kutish" },
        )
    }

    private fun buildNotification(): Notification {
        val pi = packageManager.getLaunchIntentForPackage(packageName)?.let {
            PendingIntent.getActivity(this, 0, it, PendingIntent.FLAG_IMMUTABLE)
        }
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentTitle("Yuna tinglayapti")
            .setContentText("\"Yuna\" desangiz uyg'onadi")
            .setOngoing(true)
            .setContentIntent(pi)
            .build()
    }

    override fun onDestroy() {
        stopEverything()
        scope.cancel()
        super.onDestroy()
    }

    companion object {
        const val ACTION_STOP = "com.yuna.launcher.action.WAKE_STOP"
        private const val CHANNEL_ID = "yuna_wake"
        private const val NOTIF_ID = 1001

        /** Ro'yxatga olish mikrofonni tortib olganda fon tinglagichini pauza qilish uchun. */
        @Volatile var activeListener: WakeListener? = null
            private set

        fun start(context: Context) {
            val intent = Intent(context, WakeService::class.java)
            ContextCompat.startForegroundService(context, intent)
        }

        fun stop(context: Context) {
            context.startService(
                Intent(context, WakeService::class.java).setAction(ACTION_STOP),
            )
        }
    }
}

/**
 * Kompozitsiya yordamchisi - "Ovoz profili" bo'limidagi barcha tugmalar shu
 * yerdan o'tadi. Vazifalarni ATALISHI bo'yicha ajratamiz:
 *   mikrofon yozish / sifatni tekshirish / shovqinni kamaytirish / fayldan
 *   yuklash / saqlash / yangilash / o'chirish / mikrofon testi.
 * Bularning barchasi bloklashchi (mikrofon kutadi) - chaqiruvchi ViewModel
 * ularni Dispatchers.IO ichida yuboradi.
 */
object WakeWordController {

    /** [enabled] holatiga qarab xizmatni boshqaradi; namuna yo'q bo'lsa yoqmaydi. */
    fun applyEnabled(context: Context, enabled: Boolean): String {
        if (!enabled) {
            WakeService.stop(context)
            SpeakerSession.clear()
            return "Uyg'otish so'zi o'chirildi"
        }
        if (WakeWordStore(context).count() == 0) {
            return "Avval \"Yuna\" talaffuzini 3 marta yozib bering"
        }
        if (!WakeRecorder.hasPermission(context)) {
            return "Mikrofon ruxsati kerak"
        }
        WakeService.start(context)
        return "Uyg'otish yoqildi - \"Yuna\" deb ayting"
    }

    /** Profil holati (UI'da ko'rsatib turish uchun). */
    fun profileSummary(context: Context): String {
        val p = WakeWordStore(context).load()
        if (p.isEmpty) return "Ovoz profili yo'q - kamida 3 ta \"Yuna\" namunasi kerak"
        val frames = if (p.hasFrames) "kadr bilan" else "eski format (kadrsiz)"
        return "${p.count} namuna ($frames), bo'saga ${pct(p.threshold)}, " +
            "shubhali zona ${pct(WakeCalibration.grayLow(p.threshold))}+, " +
            "zanjir: ${if (p.denoise) "shovqin kamaytirilgan" else "xom signal"}"
    }

    /**
     * "Namuna yozish" + sifat bo'ylagi: yomon yozuv SAQLANMAYDI (aks holda
     * profil butunlay buzilardi) - foydalanuvchiga sabab bilan qayta
     * yozish tavsiya qilinadi.
     */
    fun enrollSample(context: Context, onProgress: (String) -> Unit = {}): String {
        if (!WakeRecorder.hasPermission(context)) return "Mikrofon ruxsati berilmadi"
        return WakeRecorder.withMicFree {
            onProgress("\"Yuna\" deb ayting...")
            val segment = WakeRecorder.recordSegment(context)
                ?: return@withMicFree "Eshitilmadi - qayta urinib ko'ring"
            val quality = AudioDsp.assess(segment, WakeListener.RATE)
            if (!quality.ok) {
                return@withMicFree "Sifat: ${quality.verdict} (${quality.durationMs} ms, " +
                    "SNR ${"%.1f".format(quality.snrDb)} dB) - saqlanmadi, qayta yozing"
            }
            val store = WakeWordStore(context)
            val current = store.load()
            // Profil BUTUNLAY bitta zanjirdan o'tishi shart: eski profil xom
            // bo'lsa, yangi namuna ham xom hisoblanadi (aks holda solishtirib
            // bo'lmaydi). Bo'sh profilga birinchi marta denoise tanlanadi.
            val denoise = if (current.isEmpty) true else current.denoise
            val sample = WakeFeatures.sample(segment, WakeListener.RATE, denoise)
                ?: return@withMicFree "Bo'lak juda qisqa - namuna yasalmadi"
            val againstOld = if (current.isEmpty) 0.0 else
                SpeakerMatcher.combinedScores(sample.embed, sample.frames, current.samples).max()
            val saved = store.addSamples(listOf(sample), denoise = denoise)
            "Namuna #${saved.count} saqlandi (${quality.verdict}, SNR ${"%.1f".format(quality.snrDb)} dB). " +
                "Oldingilar bilan moslik ${pct(againstOld)}. Bo'saga ${pct(saved.threshold)}. " +
                if (saved.count < SpeakerGate.CONSENSUS_SAMPLES) {
                    "Yana ${SpeakerGate.CONSENSUS_SAMPLES - saved.count} marta yozing - kelishim uchun."
                } else {
                    "Profil tayyor - \"Uyg'otish so'zi\"ni yoqing."
                }
        }
    }

    /**
     * "Ovoz profilini yaratish": eski profil BUTUNLAY o'chiriladi, so'ng
     * yangi zanjir (shovqin kamaytirish yoqilgan) bilan birinchi namuna
     * yoziladi. Eski namunalarni saqlab qolish xavfli - ular boshqa
     * (denoise'siz) belgi bilan yasalgan bo'lishi mumkin.
     */
    fun startFreshProfile(context: Context, onProgress: (String) -> Unit): String {
        WakeService.stop(context)
        SpeakerSession.clear()
        WakeWordStore(context).clear()
        return "Eski profil tozalandi - \"Yuna\" deb ayting.\n" + enrollSample(context, onProgress)
    }

    /** "Yozuv sifatini tekshirish": o'lchaydi, HECH NARSA saqlamaydi. */
    fun checkQuality(context: Context): String {
        if (!WakeRecorder.hasPermission(context)) return "Mikrofon ruxsati berilmadi"
        return WakeRecorder.withMicFree {
            val segment = WakeRecorder.recordSegment(context)
                ?: return@withMicFree "Eshitilmadi - qayta urinib ko'ring"
            val q = AudioDsp.assess(segment, WakeListener.RATE)
            "Sifat: ${q.verdict} | ${q.durationMs} ms, balandlik rms=${"%.3f".format(q.rms)}, " +
                "cho'qqi ${"%.2f".format(q.peak)}, klipping ${"%.1f".format(q.clipRatio * 100)}%, " +
                "shovqin polisi ${"%.4f".format(q.noiseFloor)}, SNR ${"%.1f".format(q.snrDb)} dB" +
                if (q.ok) " (saqlash mumkin)" else " - qayta yozish tavsiya etiladi"
        }
    }

    /**
     * "Shovqinni kamaytirish": 2 s yozib, denoise GACHA/KEYIN SNR'ni
     * ko'rsatadi. Profilga tegmaydi - foydalanuvchi qanchalik shovqinli
     * joyda ekanini ko'rsatish uchun.
     */
    fun denoisePreview(context: Context): String {
        if (!WakeRecorder.hasPermission(context)) return "Mikrofon ruxsati berilmadi"
        return WakeRecorder.withMicFree {
            val raw = WakeRecorder.recordWindow(context, 2_000)
                ?: return@withMicFree "Mikrofon o'qilmadi"
            val before = AudioDsp.assess(raw, WakeListener.RATE)
            val cleaned = AudioDsp.denoise(AudioDsp.removeDc(raw))
            val after = AudioDsp.assess(cleaned, WakeListener.RATE)
            val gain = after.snrDb - before.snrDb
            "Shovqin kamaytirildi: SNR ${"%.1f".format(before.snrDb)} -> ${"%.1f".format(after.snrDb)} dB " +
                "(+${"%.1f".format(gain)} dB), shovqin polisi ${"%.4f".format(before.noiseFloor)} -> " +
                "${"%.4f".format(after.noiseFloor)}. " +
                if (after.snrDb < 12.0) "Hali ham shovqinli - yaqinroq yoki jimroq joyda yozing."
                else "Yozuv uchun yetarli."
        }
    }

    /** "Mikrofonni tekshirish": signal bormi + ruxsat/balandlik bo'yicha maslahat. */
    fun micTest(context: Context): String {
        if (!WakeRecorder.hasPermission(context)) return "Mikrofon ruxsati berilmadi"
        return WakeRecorder.withMicFree {
            val window = WakeRecorder.recordWindow(context, 1_500)
                ?: return@withMicFree "Mikrofon ochilmadi (ruxsat yoki band holat)"
            val q = AudioDsp.assess(window, WakeListener.RATE)
            when {
                q.rms < 0.0015f -> "Mikrofon JIM (rms=${"%.4f".format(q.rms)}) - ovoz balandligini yoki " +
                    "mikrofon tanlovini tekshiring"
                q.clipRatio > 0.02f -> "Signal chekkaga tegmoqda - yaqin emas, uzoqroq gapiring"
                else -> "Mikrofon ishlayapti: rms=${"%.3f".format(q.rms)}, cho'qqi ${"%.2f".format(q.peak)}, " +
                    "shovqin polisi ${"%.4f".format(q.noiseFloor)}"
            }
        }
    }

    /**
     * "Namunani saqlash" fayldan (.wav / .ogg / .mp3). Fayldagi butun nutq
     * bo'laklarga ajratiladi, har biri sifat bo'yilagidan o'tadi va profilga
     * qo'shiladi. Eski (denoise'siz) profil bilan zanjir tortishsa - BUTUNLAY
     * almashtiriladi, chunki bir profilda ikki xil belgi bo'lishi mumkin emas.
     */
    fun enrollFromFile(context: Context, uri: Uri): String {
        val pcm = loadAudio(context, uri) ?: return "Fayl o'qilmadi (wav/ogg/mp3 bo'lsin)"
        val cleaned = AudioDsp.denoise(AudioDsp.removeDc(pcm.samples))
        val segments = AudioDsp.vadSegments(cleaned, pcm.sampleRate)
        if (segments.isEmpty()) return "Fayldan nutq bo'lak topilmadi"
        val good = segments.filter { AudioDsp.assess(it, pcm.sampleRate).durationMs in 250..2_000 }
        if (good.isEmpty()) return "Bo'laklar juda qisqa/uzun - boshqa fayl bilan urinib ko'ring"
        val samples = good.take(MAX_IMPORT).mapNotNull {
            WakeFeatures.sample(it, pcm.sampleRate, denoise = true)
        }
        if (samples.isEmpty()) return "Namuna yasalmadi (fayl juda qisqa)"
        val store = WakeWordStore(context)
        val current = store.load()
        val replace = current.isEmpty || !current.denoise
        val saved = store.addSamples(samples, denoise = true, replace = replace)
        val snr = "%.1f".format(AudioDsp.assess(cleaned, pcm.sampleRate).snrDb)
        val head = "Fayldan ${saved.count} namuna saqlandi ($snr dB SNR, ${good.size} bo'lak)."
        val note = if (replace && !current.isEmpty) {
            " Eski zanjir (shovqinsiz) bilan mos kelmasligi uchun butun profil almashtirildi."
        } else {
            ""
        }
        return "$head$note Bo'saga ${pct(saved.threshold)}. ${profileSummary(context)}"
    }

    private const val MAX_IMPORT = 8

    /** "Ovoz profilini yangilash": bo'sagani mavjud namunalar bilan qayta kalibrlash. */
    fun updateProfile(context: Context): String {
        val store = WakeWordStore(context)
        val current = store.load()
        if (current.isEmpty) return "Ovoz profili bo'sh - avval namuna yozing"
        val updated = store.recalibrate()
        val self = WakeCalibration.selfScores(updated.samples)
        return if (self.isEmpty()) {
            "Profil bitta namunadan iborat - bo'saga ${pct(updated.threshold)}. " +
                "Kelishim uchun kamida ${SpeakerGate.CONSENSUS_SAMPLES} namuna yozing."
        } else {
            "Profil yangilandi: ${updated.count} namuna, bo'saga ${pct(updated.threshold)} " +
                "(o'zaro eng past moslik ${pct(self.min())}, o'rtacha ${pct(self.average())})."
        }
    }

    /** "Ovoz profilini o'chirish": fayl o'chiriladi, sessiya holati tozalanadi. */
    fun deleteProfile(context: Context): String {
        WakeService.stop(context)
        SpeakerSession.clear()
        return if (WakeWordStore(context).clear()) {
            "Ovoz profili o'chirildi - telefonning o'zidagi fayl ham yo'q qilindi"
        } else {
            "Profil o'chirilmadi (fayl qulflangan bo'lishi mumkin)"
        }
    }

    fun resetSamples(context: Context): String = deleteProfile(context)

    fun sampleCount(context: Context): Int = WakeWordStore(context).count()

    /**
     * fayldan PCM olish: .wav - sof Kotlin ([WavReader]), qolgan formatlar -
     * Android MediaExtractor/MediaCodec ([AudioFileDecoder]) orqali.
     */
    private fun loadAudio(context: Context, uri: Uri): WavReader.Pcm? {
        val name = uri.lastPathSegment?.lowercase() ?: uri.toString().lowercase()
        if (name.endsWith(".wav")) {
            val bytes = runCatching {
                context.contentResolver.openInputStream(uri)?.use { it.readBytes() }
            }.getOrNull() ?: return null
            return WavReader.read(bytes)
        }
        return AudioFileDecoder.decodePcm(context, uri)
    }

    private fun pct(value: Double): String = "${"%.0f".format(value * 100)}%"
}
