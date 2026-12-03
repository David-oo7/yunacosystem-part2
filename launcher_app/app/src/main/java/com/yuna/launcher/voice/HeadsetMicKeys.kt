package com.yuna.launcher.voice

/**
 * Bluetooth quloqchin sensorini (media-tugma) mikrofonga ulash uchun toza
 * (Android'siz, JVM-testlanadigan) yordamchi.
 *
 * [KeyEvent] sinfidagi statik konstantalar qiymatlari bu yerda son ko'rinishida
 * takrorlangan - shunda mantik android.jar'ga bog'liq bo'lmaydi va unit testda
 * bemalol tekshiriladi. Qiymatlar `android.view.KeyEvent` bilan aynan mos:
 *  - ACTION_DOWN = 0
 *  - KEYCODE_HEADSETHOOK = 79        (sensor/bitta bosish ko'p qurilmalarda shu)
 *  - KEYCODE_MEDIA_PLAY_PAUSE = 85   (bitta bosish - play/pause)
 *  - KEYCODE_MEDIA_PLAY = 126        (ayrim quloqchinlar faqat PLAY yuboradi)
 */
object HeadsetMicKeys {

    const val ACTION_DOWN = 0

    const val KEYCODE_HEADSETHOOK = 79
    const val KEYCODE_MEDIA_PLAY_PAUSE = 85
    const val KEYCODE_MEDIA_PLAY = 126

    /** Sensor bosilganda mikrofoni ochadigan tugmalar to'plami. */
    private val TRIGGERS = setOf(KEYCODE_HEADSETHOOK, KEYCODE_MEDIA_PLAY_PAUSE, KEYCODE_MEDIA_PLAY)

    /**
     * Bitta "bosish" hodisasini aniqlaydi: bosilgan (ACTION_DOWN), uzoq bosib
     * turib takrorlanmagan (repeatCount==0) va tugma triggerlar ro'yxatida.
     * [keyCode]/[action]/[repeatCount] bevosita [android.view.KeyEvent]'dan
     * olinadi - shunda bu funksiya toza qoladi.
     */
    fun shouldTriggerMic(keyCode: Int, action: Int, repeatCount: Int): Boolean =
        action == ACTION_DOWN && repeatCount == 0 && keyCode in TRIGGERS
}
