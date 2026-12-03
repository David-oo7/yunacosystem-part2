package com.yuna.launcher.voice

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * [HeadsetMicKeys] toza JVM testi - quloqchin sensorini mikrofonga ulash
 * qoidasi: faqat bosilgan (ACTION_DOWN), takrorlanmagan trigger tugmalar.
 * android.view.KeyEvent konstantalari son qiymati bilan mos kelishi kerak.
 */
class HeadsetMicKeysTest {

    // android.view.KeyEvent bilan mosligi (qayta o'rnatilgan konstantalar).
    @Test
    fun `constants match android view keyevent`() {
        assertTrue(HeadsetMicKeys.KEYCODE_HEADSETHOOK == 79)
        assertTrue(HeadsetMicKeys.KEYCODE_MEDIA_PLAY_PAUSE == 85)
        assertTrue(HeadsetMicKeys.KEYCODE_MEDIA_PLAY == 126)
        assertTrue(HeadsetMicKeys.ACTION_DOWN == 0)
    }

    @Test
    fun `headset hook down triggers mic`() {
        assertTrue(HeadsetMicKeys.shouldTriggerMic(HeadsetMicKeys.KEYCODE_HEADSETHOOK, HeadsetMicKeys.ACTION_DOWN, 0))
    }

    @Test
    fun `play pause down triggers mic`() {
        assertTrue(HeadsetMicKeys.shouldTriggerMic(HeadsetMicKeys.KEYCODE_MEDIA_PLAY_PAUSE, HeadsetMicKeys.ACTION_DOWN, 0))
    }

    @Test
    fun `play down triggers mic`() {
        assertTrue(HeadsetMicKeys.shouldTriggerMic(HeadsetMicKeys.KEYCODE_MEDIA_PLAY, HeadsetMicKeys.ACTION_DOWN, 0))
    }

    @Test
    fun `action up does not trigger`() {
        // ACTION_UP = 1 (android) - ikkinchi marta ochmasligi uchun rad etiladi.
        assertFalse(HeadsetMicKeys.shouldTriggerMic(HeadsetMicKeys.KEYCODE_HEADSETHOOK, 1, 0))
    }

    @Test
    fun `long press repeat does not trigger`() {
        assertFalse(HeadsetMicKeys.shouldTriggerMic(HeadsetMicKeys.KEYCODE_MEDIA_PLAY_PAUSE, HeadsetMicKeys.ACTION_DOWN, 1))
    }

    @Test
    fun `unrelated key does not trigger`() {
        // KEYCODE_VOLUME_UP = 24 - mikrofonga ulanmasligi kerak.
        assertFalse(HeadsetMicKeys.shouldTriggerMic(24, HeadsetMicKeys.ACTION_DOWN, 0))
    }

    @Test
    fun `media next does not trigger`() {
        // KEYCODE_MEDIA_NEXT = 87 (ikki bosish) - bu yerda mikrofoni ochmaydi.
        assertFalse(HeadsetMicKeys.shouldTriggerMic(87, HeadsetMicKeys.ACTION_DOWN, 0))
    }
}
