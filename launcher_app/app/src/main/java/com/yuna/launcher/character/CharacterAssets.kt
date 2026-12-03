package com.yuna.launcher.character

import android.content.res.AssetManager
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import android.graphics.BitmapFactory
import com.yuna.launcher.domain.model.YunaState

/**
 * 2D Yuna qahramoni rasm aktivlari bilan ishlash: papka tuzilishi,
 * nomlash qoidasi va mavjud bo'lmagan fayl uchun Canvas o'rinbosari.
 *
 * AKTIVLAR NOMLASH QOIDASI (assets/characters/ ichiga joylanadi):
 *   <holat>_<kadr raqami>.png   masalan:  idle_01.png, happy_02.png
 *   Holatlar: idle, happy, thinking, speaking, listening, sleepy, surprised
 *   Kaдрlar 1..8 (ketma-ket raqam, animatsiya shu tartibda aylanadi).
 *   Yagona static rasm ham ishlaydi: idle_01.png bo'lsa, bitta kadr ishlatiladi.
 *
 * Rasm bo'lmasa [YunaCharacterView] Canvas'da chizilgan vaqtinchalik
 * vizual o'rinbosarni ko'rsatadi (hech qachon "rasm bor" deb aldamaydi).
 */
object CharacterAssets {

    const val DIR = "characters"
    const val MAX_FRAMES = 8

    /** Holat -> fayl nomlari ro'yxati (mavjudlari qaytariladi). */
    fun framesFor(assets: AssetManager, state: YunaState): List<String> {
        val prefix = state.name.lowercase()
        val found = ArrayList<String>(MAX_FRAMES)
        for (index in 1..MAX_FRAMES) {
            val name = "$DIR/${prefix}_%02d.png".format(index)
            if (exists(assets, name)) found += name else if (found.isEmpty()) break
        }
        return found
    }

    fun exists(assets: AssetManager, path: String): Boolean = runCatching {
        assets.open(path).use { it.available() >= 0 }
        true
    }.getOrDefault(false)

    /** PNG -> ImageBitmap (xatoda null). */
    fun decode(assets: AssetManager, path: String): ImageBitmap? = runCatching {
        assets.open(path).use { input ->
            BitmapFactory.decodeStream(input)?.asImageBitmap()
        }
    }.getOrNull()

    /** Holat aksent rangi (UI glow/aura ranglari). */
    fun accentOf(state: YunaState): Long = when (state) {
        YunaState.IDLE -> 0xFF7C4DFF
        YunaState.HAPPY -> 0xFFFFC400
        YunaState.THINKING -> 0xFF40C4FF
        YunaState.SPEAKING -> 0xFF00E5A0
        YunaState.LISTENING -> 0xFF00B0FF
        YunaState.SLEEPY -> 0xFF5C6BC0
        YunaState.SURPRISED -> 0xFFFF4081
    }
}
