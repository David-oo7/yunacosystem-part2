package com.yuna.launcher

import com.yuna.launcher.voice.AudioDsp
import com.yuna.launcher.voice.Voiceprint
import com.yuna.launcher.voice.SpeakerMatcher
import com.yuna.launcher.voice.WavReader
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.File

/**
 * Solishtiruvchi OG'IRLIKLARINI va bo'sagani kalibrlash testi. Ma'lumot:
 *   -Pyuna.wav=<egasining fayli.wav>   (5 ta "Yu-na" bo'lagi bor)
 *   -Pyuna.imp=<begona wavlar papkasi> (impostor1..N.wav)
 *
 * Hech narsani taxmin qilmaydi: har bir o'lchov juftlikda hisoblanadi va
 * egalik/begona taqsimotlari chop etiladi.
 */
class WakeMatcherCalibrationTest {

    private data class Feat(val embed: FloatArray, val frames: Array<FloatArray>)

    private val report = StringBuilder()

    private fun say(line: String) {
        println(line)
        report.appendLine(line)
    }

    @Test
    fun calibrateWeights() {
        val ownerPath = System.getProperty("yuna.wav") ?: return
        val owner = File(ownerPath)
        assumeTrue("owner wav yo'q", owner.isFile)
        val ownerFeats = loadFeatures(owner, maxSegments = 8)
        assumeTrue("egada bo'lak yo'q", ownerFeats.isNotEmpty())

        val impDirPath = System.getProperty("yuna.imp")
        val impostors = ArrayList<Feat>()
        if (impDirPath != null) {
            File(impDirPath).listFiles { f -> f.extension == "wav" }?.forEach { f ->
                impostors += loadFeatures(f, maxSegments = 2)
            }
        }
        say("Ega bo'laklari: ${ownerFeats.size}, begona bo'laklar: ${impostors.size}")

        val weights = listOf(
            SpeakerMatcher.Weights(1.0, 0.0, 0.0),
            SpeakerMatcher.Weights(0.0, 1.0, 0.0),
            SpeakerMatcher.Weights(0.0, 0.15, 0.85),
            SpeakerMatcher.Weights(0.25, 0.35, 0.40),
            SpeakerMatcher.Weights(0.34, 0.33, 0.33),
            SpeakerMatcher.Weights(0.20, 0.20, 0.60),
        )

        // --- EGA: "leave-one-out" (har bo'lak qolganlariga solishtiriladi) ---
        val ownerRows = ArrayList<List<Double>>()
        say("=== EGA (leave-one-out) ===")
        ownerFeats.forEachIndexed { i, target ->
            val rest = ownerFeats.filterIndexed { j, _ -> j != i }
            val s = scoreOf(target, rest)
            ownerRows += weights.map { s.combine(it) }
            say(
                "#${i + 1}: global=%.3f template=%.3f frame=%.3f"
                    .format(s.global, s.template, s.frame)
            )
        }

        // --- BEGONA: barcha ega namunalariga qarshi ---
        val impRows = ArrayList<List<Double>>()
        if (impostors.isNotEmpty()) {
            say("=== BEGONA ===")
            impostors.forEachIndexed { i, target ->
                val s = scoreOf(target, ownerFeats)
                impRows += weights.map { s.combine(it) }
                say(
                    "#${i + 1}: global=%.3f template=%.3f frame=%.3f"
                        .format(s.global, s.template, s.frame)
                )
            }
        }

        say("=== OG'IRLIK TANLOVI (har biri uchun: bo'saga + eganing o'tish %) ===")
        weights.forEachIndexed { wIndex, w ->
            val own = ownerRows.map { it[wIndex] }
            val imp = impRows.map { it[wIndex] }
            val line = StringBuilder(
                "w=${w.global}/${w.template}/${w.frame}: ega min=%.3f o'rt=%.3f".format(
                    own.min(), own.average()
                )
            )
            if (imp.isNotEmpty()) {
                // Bo'saga: begona eng yuqori natijasi +0.03, lekin 0.70-0.90 oralig'ida.
                val thr = (imp.max() + 0.03).coerceIn(0.70, 0.90)
                val pass = own.count { it >= thr } * 100.0 / own.size
                val far = imp.count { it >= thr } * 100.0 / imp.size
                line.append(" | begona max=%.3f o'rt=%.3f".format(imp.max(), imp.average()))
                line.append(" | bo'saga=%.3f => ega o'tadi=%.0f%%, begona o'tadi=%.0f%%".format(thr, pass, far))
            }
            say(line.toString())
        }
        // Natijani faylga ham yozamiz (Gradle test stdout'nii ko'rsatmaydi).
        File("build/reports").mkdirs()
        File("build/reports/wake_calibration.txt").writeText(report.toString())
    }

    private fun scoreOf(target: Feat, pool: List<Feat>): SpeakerMatcher.Scores {
        val globals = pool.map { Voiceprint.similarity(target.embed, it.embed) }
        val tmpl = SpeakerMatcher.template(pool.map { it.embed })
        val frame = pool.maxOf { SpeakerMatcher.frameScore(target.frames, it.frames) }
        return SpeakerMatcher.Scores(
            global = globals.max(),
            template = Voiceprint.similarity(target.embed, tmpl),
            frame = frame,
        )
    }

    private fun loadFeatures(file: File, maxSegments: Int): List<Feat> {
        val pcm = WavReader.read(file.readBytes()) ?: return emptyList()
        val cleaned = AudioDsp.denoise(AudioDsp.removeDc(pcm.samples))
        return AudioDsp.vadSegments(cleaned, pcm.sampleRate)
            .filter { AudioDsp.assess(it, pcm.sampleRate).let { q -> q.verdict == "yaxshi" || q.durationMs in 250..2000 } }
            .take(maxSegments)
            .map { Feat(Voiceprint.embed(it, pcm.sampleRate), Voiceprint.framesNormalized(it, pcm.sampleRate)!!) }
    }
}
