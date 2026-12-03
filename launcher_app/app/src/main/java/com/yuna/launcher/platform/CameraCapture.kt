package com.yuna.launcher.platform

import android.content.Context
import android.content.pm.PackageManager
import android.graphics.ImageFormat
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.media.ImageReader
import android.os.Handler
import android.os.HandlerThread
import android.util.Log
import androidx.core.content.ContextCompat
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * OFLAYN, previewsiz bitta rasm olish (Camera2 still capture). Yordamchi
 * (ovoz/chat) orqali "rasmga olib tushuntir" deyilganda ishlatiladi - Activity
 * yoki tashqi kamera ilovasi shart emas. CAMERA ruxsati talab qilinadi
 * (bo'lmasa [capture] null qaytaradi).
 *
 * Bloklovchi - faqat IO/worker thread'dan chaqiring (ichida latch bilan kutadi).
 */
object CameraCapture {

    private const val TAG = "YunaCamera"
    private const val TIMEOUT_SEC = 8L

    fun hasPermission(context: Context): Boolean =
        ContextCompat.checkSelfPermission(context, android.Manifest.permission.CAMERA) ==
            PackageManager.PERMISSION_GRANTED

    /**
     * Orqa kameradan bitta JPEG tushiradi va fayl manzilini qaytaradi
     * (yoki xato/ruxsat yo'q bo'lsa null). Fayl cache/images/ ichida saqlanadi.
     */
    fun capture(ctx: Context): File? {
        val app = ctx.applicationContext
        if (!hasPermission(app)) return null

        val cm = app.getSystemService(Context.CAMERA_SERVICE) as CameraManager
        val camId = runCatching {
            cm.cameraIdList.firstOrNull { id ->
                cm.getCameraCharacteristics(id)
                    .get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_BACK
            } ?: cm.cameraIdList.firstOrNull()
        }.getOrNull() ?: return null

        val thread = HandlerThread("yuna-cam").apply { start() }
        val handler = Handler(thread.looper)
        val out = File(
            File(app.cacheDir, "images").apply { mkdirs() },
            "assistant_${System.currentTimeMillis()}.jpg",
        )
        val latch = CountDownLatch(1)
        var result: ByteArray? = null
        var device: CameraDevice? = null
        var reader: ImageReader? = null

        try {
            reader = ImageReader.newInstance(1280, 960, ImageFormat.JPEG, 1)
            reader.setOnImageAvailableListener({ r ->
                val image = r.acquireLatestImage() ?: return@setOnImageAvailableListener
                val buf = image.planes[0].buffer
                val bytes = ByteArray(buf.remaining())
                buf.get(bytes)
                image.close()
                result = bytes
                latch.countDown()
            }, handler)

            cm.openCamera(camId, object : CameraDevice.StateCallback() {
                override fun onOpened(cam: CameraDevice) {
                    device = cam
                    try {
                        val surface = reader!!.surface
                        val req = cam.createCaptureRequest(CameraDevice.TEMPLATE_STILL_CAPTURE)
                            .apply { addTarget(surface) }
                            .build()
                        @Suppress("DEPRECATION")
                        cam.createCaptureSession(listOf(surface), object : CameraCaptureSession.StateCallback() {
                            override fun onConfigured(session: CameraCaptureSession) {
                                try {
                                    session.capture(req, null, handler)
                                } catch (e: Exception) {
                                    Log.w(TAG, "capture", e); latch.countDown()
                                }
                            }

                            override fun onConfigureFailed(session: CameraCaptureSession) {
                                Log.w(TAG, "session fail"); latch.countDown()
                            }
                        }, handler)
                    } catch (e: Exception) {
                        Log.w(TAG, "open flow", e); latch.countDown()
                    }
                }

                override fun onDisconnected(cam: CameraDevice) { cam.close() }
                override fun onError(cam: CameraDevice, error: Int) {
                    cam.close(); latch.countDown()
                }
            }, handler)

            if (!latch.await(TIMEOUT_SEC, TimeUnit.SECONDS)) return null
            val bytes = result ?: return null
            out.writeBytes(bytes)
            return out
        } catch (se: SecurityException) {
            Log.w(TAG, "camera permission", se)
            return null
        } catch (e: Exception) {
            Log.w(TAG, "capture xato", e)
            return null
        } finally {
            runCatching { reader?.close() }
            runCatching { device?.close() }
            runCatching { thread.quitSafely() }
        }
    }
}
