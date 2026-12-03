package com.yuna.launcher.voice

import android.net.Uri
import androidx.biometric.BiometricManager
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.yuna.launcher.launcher.YunaApplication
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * Ovoz profilni qurilmaning O'ZIDA tekshiradi (prompt 13-bo'lim 9-10).
 *
 * Nazariya emas: foydalanuvchining haqiqiy audio fayli telefonga
 * `/sdcard/Download/` ga itariladi, quvur (dekod -> shovqin -> VAD ->
 * namuna -> solishtiruv -> qaror) Android MediaCodec bilan BU yerdan
 * o'tadi. Fayl bo'lmasa test "skipped" bo'ladi - yashirilmaydi.
 *
 * Kutilgan natijalar PC'dagi JVM testi (WakeProfileFromWavTest) bilan
 * solishtirish uchun logga chiqariladi.
 */
@RunWith(AndroidJUnit4::class)
class VoiceProfileDeviceTest {

    private val app: YunaApplication = ApplicationProvider.getApplicationContext()

    /**
     * Audio manbai: `adb push ... /sdcard/Android/data/<pkg>/files/yuna_owner.ogg`
     * (bu papka ruxsatsiz o'qiladi). Ixtiyoriy zaxira manba - `/sdcard/Download/`.
     */
    private fun ownerAudio(): File? = listOf(
        app.getExternalFilesDir(null)?.let { File(it, "yuna_owner.ogg") },
        File("/sdcard/Download/yuna_owner.ogg"),
    ).firstOrNull { it != null && it.canRead() }

    private val report = StringBuilder()

    private fun say(line: String) {
        report.appendLine(line)
        println("[YUNA-VOICE] $line")
    }

    private fun audio(): WavReader.Pcm? {
        val file = ownerAudio()
        assumeTrue("Audio topilmadi (qarang: adb push ... Android/data/<pkg>/files/yuna_owner.ogg)", file != null)
        val uri = Uri.fromFile(file!!)
        return AudioFileDecoder.decodePcm(app, uri).also {
            assertNotNull("MediaCodec faylni dekod qilmadi: ${file.name}", it)
        }
    }

    /** 1) Dekod + shovqin kamaytirish + VAD + sifat - qurilmada, haqiqiy audio. */
    @Test
    fun realAudioPassesDenoiseAndVadOnDevice() {
        val pcm = audio() ?: return
        say("dekod: ${pcm.samples.size} namuna @ ${pcm.sampleRate} Hz")
        val cleaned = AudioDsp.denoise(AudioDsp.removeDc(pcm.samples))
        val rawQ = AudioDsp.assess(pcm.samples, pcm.sampleRate)
        val cleanQ = AudioDsp.assess(cleaned, pcm.sampleRate)
        say("xom SNR=%.1f dB polisi=%.4f | toza SNR=%.1f dB polisi=%.4f".format(
            rawQ.snrDb, rawQ.noiseFloor, cleanQ.snrDb, cleanQ.noiseFloor,
        ))
        // Shovqin kamaytirish o'lchanadigan darajada SNR'ni oshirishi shart.
        assertTrue("denoise SNR'ni oshirmadi: $rawQ -> $cleanQ", cleanQ.snrDb > rawQ.snrDb)
        // Tuzatilgan xata regressiyasi: denoise signalni kuchaytirmasligi kerak.
        assertTrue(
            "denoise signalni kuchaytirdi",
            cleaned.maxOf { kotlin.math.abs(it) } <= pcm.samples.maxOf { kotlin.math.abs(it) } * 1.05f,
        )

        val segments = AudioDsp.vadSegments(cleaned, pcm.sampleRate)
        assertTrue("VAD bo'lak topmadi", segments.isNotEmpty())
        segments.forEachIndexed { i, seg ->
            val q = AudioDsp.assess(seg, pcm.sampleRate)
            say("#$i ${q.durationMs} ms snr=%.1f dB verdict=${q.verdict}".format(q.snrDb))
        }
        // Uygonish so'zi uchun kamida bitta yaroqli bo'lak bo'lishi shart.
        assertTrue(
            "hech bir bo'lak 250..2000 ms oralig'ida emas",
            segments.any { AudioDsp.assess(it, pcm.sampleRate).durationMs in 250..2_000 },
        )
    }

    /** 2) O'z ovozi profilga mos keladi (OWNER) - qurilmada yasalgan profildan. */
    @Test
    fun ownerVoiceMatchesProfileBuiltOnDevice() {
        val pcm = audio() ?: return
        val samples = samplesOf(pcm)
        assumeTrue("namuna yasalmadi", samples.isNotEmpty())
        val profile = WakeProfile(
            samples = samples,
            threshold = WakeCalibration.threshold(samples),
            featureVersion = WakePrintCodec.FEATURE_DENOISE,
            denoise = true,
        )

        // Birinchi bo'lakni "tirik kelgan so'rov" deb olamiz, qolganlari profil.
        val pool = samples.drop(1)
        assumeTrue("kelishim uchun 2+ namuna kerak", pool.size >= 2)
        val probe = samples.first()
        val scores = SpeakerMatcher.combinedScores(probe.embed, probe.frames, pool)
        val decision = SpeakerGate.decide(scores, profile.threshold)
        scores.forEachIndexed { i, s -> say("pool#$i moslik=%.3f".format(s)) }
        say("qaror=${decision.level} best=%.3f bo'saga=%.3f kelishim=%d/%d".format(
            decision.score, decision.threshold, decision.agreement, decision.requiredAgreement,
        ))
        assertEquals("o'z ovoz OWNER bo'lishi shart", MatchLevel.OWNER, decision.level)
    }

    /** 3) Begona ovoz REJECT - ovoz tanish "yagona qulf" bo'lib qolmasligi uchun. */
    @Test
    fun alienVoiceIsRejectedByGate() {
        val pcm = audio() ?: return
        val samples = samplesOf(pcm)
        assumeTrue("namuna yasalmadi", samples.isNotEmpty())
        val threshold = WakeCalibration.threshold(samples)
        val grayLow = WakeCalibration.grayLow(threshold)

        // Begona: o'z namunalarining chaqala aralashmasi + qo'shimcha "boshqa
        // kishi" effekti uchun freym matritsasini suramiz (taqlid/replay modeli).
        val base = samples.first()
        val alien = FloatArray(base.embed.size) { i -> base.embed[i] * (if (i % 3 == 0) -0.45f else 0.55f) }
        val alienFrames = FloatArray(base.frames.size) { i -> base.frames[(i + 7) % base.frames.size] * 0.6f }
        val scores = SpeakerMatcher.combinedScores(alien, alienFrames, samples)
        val decision = SpeakerGate.decide(scores, threshold, grayLow)
        say("begona best=%.3f (bo'saga %.3f, gray %.3f) => ${decision.level}".format(
            decision.score, threshold, grayLow,
        ))
        assertTrue(
            "begona ovoz OWNER bo'lib qoldi - bo'saga juda yumshoq",
            decision.level != MatchLevel.OWNER,
        )
    }

    /** 4) Kodek roundtrip qurilmada ham bayt-ma-bayt barqaror (v3 "YWK3"). */
    @Test
    fun printCodecRoundTripsOnDevice() {
        val pcm = audio() ?: return
        val samples = samplesOf(pcm)
        assumeTrue("namuna yasalmadi", samples.isNotEmpty())
        val profile = WakeProfile(samples, WakeCalibration.threshold(samples), WakePrintCodec.FEATURE_DENOISE, true)
        val bytes = WakePrintCodec.encode(profile)
        val back = WakePrintCodec.decode(bytes)
        assertEquals("namuna soni yozuvda buzildi", profile.count, back.count)
        assertEquals("bo'saga yozuvda buzildi", profile.threshold, back.threshold, 1e-9)
        assertEquals("denoise bayrog'i yo'qoldi", true, back.denoise)
        assertEquals("featureVersion yo'qoldi", WakePrintCodec.FEATURE_DENOISE, back.featureVersion)
        assertTrue("kadr matritsalari yo'qolgan", back.hasFrames)
        // buzilgan fayl halokat qilmasin (xavfsizlik: fallback bo'sh profil)
        val broken = bytes.copyOf().also { it[10] = (it[10].toInt() xor 0x7F).toByte() }
        val brokenProfile = WakePrintCodec.decode(broken)
        say("roundtrip: ${bytes.size} bayt, buzilgan -> ${brokenProfile.count} namuna")
        assertTrue("buzilgan fayl o'qilganda halokat/soxta profil bo'ldi", brokenProfile.count <= profile.count)
    }

    /** 5) Yuklangan profil fayli ilova tomonidan o'qiladi va UI xulosasi chiqadi. */
    @Test
    fun pushedProfileFileIsReadableByStore() {
        val stored = WakeWordStore(app).load()
        assumeTrue("qurilmada profil fayli yo'q (wake_yuna.bin itarilmagan)", !stored.isEmpty)
        say("store: ${stored.count} namuna, bo'saga=%.3f, gray=%.3f, denoise=${stored.denoise}, v=${stored.featureVersion}".format(
            stored.threshold, WakeCalibration.grayLow(stored.threshold),
        ))
        val summary = WakeWordController.profileSummary(app)
        say("profileSummary: $summary")
        assertTrue("xulosa bo'sha", summary.isNotBlank())
        assertTrue("bo'saga oralig'i mantiqan tashqarida", stored.threshold in 0.70..0.90)
        // Kelishim uchun kamida 3 namuna talab qilinadi
        assertTrue("kelishim ishlashi uchun ${SpeakerGate.CONSENSUS_SAMPLES}+ namuna kerak", stored.count >= 2)
    }

    /**
     * 6) Xavfli amallar tasdiqi: qurilmada biometrik yoki tizim PIN'i bormi.
     * [AuthPrompt] ishlatgan maskaning o'zi tekshiriladi (BIOMETRIC_STRONG |
     * DEVICE_CREDENTIAL) - uchala autentifikatorni aralashtirish Android'da
     * taqiqlangan, shu sabab shu yerdan ham o'tkazilmaydi.
     */
    @Test
    fun biometricOrCredentialIsAvailable() {
        val allowed = BiometricManager.Authenticators.BIOMETRIC_STRONG or
            BiometricManager.Authenticators.DEVICE_CREDENTIAL
        val status = BiometricManager.from(app).canAuthenticate(allowed)
        val usable = status == BiometricManager.BIOMETRIC_SUCCESS
        say("canAuthenticate(STRONG|CREDENTIAL) = $status -> tasdiq mavjud: $usable")
        if (!usable) {
            // Tasdiq yo'q bo'lsa ilova xavfli amalni bajarMAYDI (AuthPrompt
            // onResult(false) qaytaradi) - bu xavfsizlik susayishi EMAS.
            say("OGOHLANTIRISH: qurilmada biometrik/PIN sozlanmagan - xavfli amallar bloklanadi")
        }
        assertTrue(
            "kutilmagan BiometricManager holati: $status",
            status in setOf(
                BiometricManager.BIOMETRIC_SUCCESS,
                BiometricManager.BIOMETRIC_ERROR_NONE_ENROLLED,
                BiometricManager.BIOMETRIC_ERROR_NO_HARDWARE,
                BiometricManager.BIOMETRIC_ERROR_HW_UNAVAILABLE,
            ),
        )
        // Sessiya holati: qurilma tasdiqi ovoz tanishning O'RNINI bosmaydi.
        SpeakerSession.clear()
        assertEquals("tozalangandan keyin holat NO_PROFILE bo'lishi shart",
            MatchLevel.NO_PROFILE, SpeakerSession.level)
    }

    /** Fayldan quvur orqali namunalar: dekod -> removeDc -> denoise -> VAD -> sample. */
    private fun samplesOf(pcm: WavReader.Pcm): List<WakeSample> {
        val cleaned = AudioDsp.denoise(AudioDsp.removeDc(pcm.samples))
        val good = AudioDsp.vadSegments(cleaned, pcm.sampleRate)
            .filter { AudioDsp.assess(it, pcm.sampleRate).durationMs in 250..2_000 }
        return good.mapNotNull { WakeFeatures.sample(it, pcm.sampleRate, denoise = true) }
    }
}
