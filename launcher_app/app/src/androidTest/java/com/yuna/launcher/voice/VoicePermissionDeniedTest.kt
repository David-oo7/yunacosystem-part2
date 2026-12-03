package com.yuna.launcher.voice

import android.Manifest
import android.content.pm.PackageManager
import androidx.core.content.ContextCompat
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.yuna.launcher.di.AppGraph
import com.yuna.launcher.launcher.YunaApplication
import com.yuna.launcher.ui.YunaViewModel
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith

/**
 * 10-ssenariy: ovozli funksiyalarda ruxsat rad etilishi (prompt 13-bo'lim 10).
 *
 * Mikrofon ruxsati BERILMAGAN holat tekshiriladi. Agar sinov qurilmasida
 * ruxsat oldindan berilgan bo'lsa test avtomatik "skipped" bo'ladi
 * (chiroyli yashirish yo'q - natijada ochiq ko'rinadi).
 */
@RunWith(AndroidJUnit4::class)
class VoicePermissionDeniedTest {

    private val app: YunaApplication = ApplicationProvider.getApplicationContext()
    private val graph: AppGraph = app.graph

    private fun micGranted(): Boolean =
        ContextCompat.checkSelfPermission(app, Manifest.permission.RECORD_AUDIO) ==
            PackageManager.PERMISSION_GRANTED

    @Test
    fun listenOnceReturnsNullWhenMicDenied() = runBlocking {
        assumeTrue("Mikrofon ruxsati allaqachon berilgan", !micGranted())

        val status = graph.voiceManager.status()
        assertFalse(status.micPermissionGranted)
        // Ruxsat yo'qqa tinglash BOSH LANMASLIGI kerak (doimiy mikrofon talab).
        assertNull(graph.voiceManager.listenOnce())
        assertFalse(graph.voiceManager.listening.value)
    }

    @Test
    fun viewModelDoesNotStartListeningWithoutPermission() {
        assumeTrue("Mikrofon ruxsati allaqachon berilgan", !micGranted())
        val vm = YunaViewModel(graph)
        // Ruxsat so'rovi UI'ga uzatiladi (RequestMicPermission effekti),
        // o'zi esa tinglashni ochmaydi.
        vm.listenOnce()
        assertFalse(graph.voiceManager.listening.value)
        assertFalse(vm.busy.value)
    }

    /** Rad etilganda ham TTS/STT holati aniq xabar berishi kerak. */
    @Test
    fun statusReflectsMissingServices() {
        val status = graph.voiceManager.status()
        // status() istisno uloqtirmaydi va ruxsat holatini to'g'ri qaytaradi.
        assumeTrue("Mikrofon ruxsati allaqachon berilgan", !micGranted())
        assertFalse(status.micPermissionGranted)
    }
}
