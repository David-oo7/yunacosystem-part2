package com.yuna.launcher.ui.theme

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.drawable.Drawable
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.painter.Painter
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.yuna.launcher.domain.model.AssistantSettings

// ---- Palitra: J.A.R.V.I.S HUD - metall qora fon + neon qizil va sian aksent ----
val YunaDeep = Color(0xFF05090E)      // asosiy metall-qora fon
val YunaCyan = Color(0xFF22E1FF)      // birlamchi aksent (arc-reactor siani)
val YunaCyanDeep = Color(0xFF0C2B3A)  // to'qilgan konteyner / chuqur fon
val YunaRed = Color(0xFFFF2E4D)       // neon qizil (ogohlantirish / aksent)
val YunaGlow = Color(0xFFB9F3FF)      // past yorug'lik (chegara / yaltiroq)
val YunaSurface = Color(0xFF0E1620)   // panel metall to'qimasi
val YunaText = Color(0xFFE6F4FF)
val YunaTextDim = Color(0xB3A6BBC9)
val YunaError = Color(0xFFFF2E4D)

// ---- Mockup dizayni uchun qo'shimcha ohanglar ----
// Ilıq (to'q sariq) aksent: xavfli amal tasdiq kartasi (rasm 1).
val YunaAmber = Color(0xFFFF9A5C)
val YunaAmberDeep = Color(0xFFFF7A45)
// Bosh ekran/qulf uchun yumshoq to'q ko'k gradient fon (rasm 2, 3).
val YunaNavyTop = Color(0xFF1B283A)
val YunaNavyBottom = Color(0xFF0A0E15)
// "Ulangan" holat yashili (chip nuqtasi).
val YunaGreen = Color(0xFF35C46A)

// Sozlamalar ekrani uchun TO'LIQ OPAQ metall fon: devor/fon rasmi matn
// ostidan ko'rinib, yozuvlarni o'qib bo'lmas darajaga tushirmaydi.
val YunaSettingsTop = Color(0xFF111C27)
val YunaSettingsBottom = Color(0xFF06090D)

private val YunaColors = darkColorScheme(
    primary = YunaCyan,
    onPrimary = Color(0xFF00222B),
    primaryContainer = YunaCyanDeep,
    onPrimaryContainer = YunaGlow,
    secondary = YunaRed,
    onSecondary = Color.White,
    background = YunaDeep,
    onBackground = YunaText,
    surface = YunaSurface,
    onSurface = YunaText,
    surfaceVariant = Color(0xFF16222E),
    onSurfaceVariant = YunaTextDim,
    error = YunaError,
    onError = Color.White,
    outline = Color(0x662FA8C4),
)

/**
 * HUD tipografiya: sarlavhalarda biroz kengaytirilgan harf orasi - jangovar
 * panel hisobini beradi. Asosiy o'lchamlar Material default'ida qoladi.
 */
private val YunaTypography = Typography(
    titleLarge = TextStyle(fontSize = 24.sp, fontWeight = FontWeight.Medium, letterSpacing = 1.2.sp),
    titleMedium = TextStyle(fontSize = 16.sp, fontWeight = FontWeight.Medium, letterSpacing = 1.0.sp),
    labelLarge = TextStyle(fontSize = 14.sp, fontWeight = FontWeight.Medium, letterSpacing = 1.4.sp),
    labelSmall = TextStyle(fontSize = 11.sp, fontWeight = FontWeight.Medium, letterSpacing = 0.9.sp),
)

/** J.A.R.V.I.S uslubidagi HUD mavzusi (launcher doim qoramtir). */
@Composable
fun YunaTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = YunaColors, typography = YunaTypography, content = content)
}

/**
 * HUD panel: metall-qora shaffof to'ldirish + sian hairline chegara.
 * Eski `glassSurface` imzosi saqlanadi - chaqiruv joylarini o'zgartirish
 * shart emas, faqat to'qima neon-sian panelga o'zgardi.
 */
@Composable
fun Modifier.glassSurface(corner: Int = 26, alpha: Float = 0.30f): Modifier {
    val shape = RoundedCornerShape(corner.dp)
    val brush = remember(alpha) {
        Brush.linearGradient(
            colors = listOf(
                YunaCyan.copy(alpha = alpha * 0.30f),
                YunaSurface.copy(alpha = (alpha + 0.40f).coerceAtMost(0.92f)),
                YunaDeep.copy(alpha = (alpha + 0.48f).coerceAtMost(0.95f)),
            ),
        )
    }
    return this
        .clip(shape)
        .background(brush)
        .border(width = 1.dp, color = YunaCyan.copy(alpha = 0.34f), shape = shape)
}

/**
 * Sozlamalar/boshqaruv ekranlari uchun opaq metall fon (yuqoridan pastga
 * to'qilanadi). Shaffof emas - qanday fon tanlangan bo'lishidan qat'iy
 * nazar, matn aniq o'qiladi.
 */
@Composable
fun Modifier.settingsBackground(): Modifier {
    val brush = remember {
        Brush.verticalGradient(listOf(YunaSettingsTop, YunaSettingsBottom))
    }
    return this.background(brush)
}

/**
 * Bosh ekran va qulf uchun yumshoq to'q ko'k gradient (mockup: rasm 2/3).
 * Tizim devori tanlanganda ([LauncherBackground] hech narsa chizmaydi) aynan
 * shu fon ko'rinadi - dizayndagi kabi bir tek to'q ko'k sirt.
 */
@Composable
fun Modifier.homeBackdrop(): Modifier {
    val brush = remember {
        Brush.verticalGradient(listOf(YunaNavyTop, YunaNavyBottom))
    }
    return this.background(brush)
}

/**
 * Bosh ekran foni.
 *  - AssistantSettings.BACKGROUND_SYSTEM: tizim devori (manifestda
 *    android:windowShowWallpaper=true, shu sabab bu yer bo'sh qoladi);
 *  - "color:#AARRGGBB": tek rangli HUD gradient;
 *  - "image://...": tanlangan rasm (ekran o'lchamiga moslab siqib o'qiladi).
 */
@Composable
fun LauncherBackground(settings: AssistantSettings, modifier: Modifier = Modifier) {
    val value = settings.background
    if (value == AssistantSettings.BACKGROUND_SYSTEM) return

    val context = LocalContext.current
    Box(modifier = modifier.fillMaxSize()) {
        when {
            value.startsWith("color:") -> {
                val color = remember(value) { parseColor(value.removePrefix("color:")) }
                androidx.compose.foundation.Canvas(modifier = Modifier.fillMaxSize()) {
                    drawRect(
                        brush = Brush.verticalGradient(listOf(color.copy(alpha = 0.92f), YunaDeep)),
                        size = size,
                    )
                }
            }

            value.startsWith("image:") -> {
                val targetWidth = LocalView.current.resources.displayMetrics.widthPixels
                val bitmap = remember(value, targetWidth) {
                    decodeScaled(context, android.net.Uri.parse(value.removePrefix("image:")), targetWidth)
                }
                if (bitmap != null) {
                    androidx.compose.foundation.Image(
                        bitmap = bitmap.asImageBitmap(),
                        contentDescription = "Tanlangan fon rasmi",
                        modifier = Modifier.fillMaxSize(),
                        contentScale = androidx.compose.ui.layout.ContentScale.Crop,
                    )
                } else {
                    // Rasm o'qilmadi (masalan ruxsat yo'qoldi) - gradient'ga qaytamiz.
                    ScrimFallback()
                }
            }

            else -> ScrimFallback()
        }
    }
}

@Composable
private fun ScrimFallback() {
    androidx.compose.foundation.Canvas(modifier = Modifier.fillMaxSize()) {
        drawRect(
            brush = Brush.verticalGradient(listOf(YunaCyanDeep.copy(alpha = 0.55f), YunaDeep.copy(alpha = 0.94f))),
            size = size,
        )
    }
}

private fun parseColor(raw: String): Color = runCatching {
    Color(android.graphics.Color.parseColor(if (raw.startsWith("#")) raw else "#$raw"))
}.getOrDefault(YunaCyanDeep)

/** Katta rasm xotirani shishirmasin: ekran kengligiga kadar siqib o'qiydi. */
private fun decodeScaled(context: Context, uri: android.net.Uri, targetWidthPx: Int): Bitmap? =
    runCatching {
        val resolver = context.contentResolver
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
        var sample = 1
        if (targetWidthPx > 0 && bounds.outWidth > targetWidthPx) {
            sample = maxOf(1, bounds.outWidth / targetWidthPx)
        }
        val opts = BitmapFactory.Options().apply { inSampleSize = sample }
        resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, opts) }
    }.getOrNull()

/** Drawable -> Painter (Android ikonkalari Compose'da chizish uchun). */
class DrawablePainter(private val drawable: Drawable) : Painter() {
    override val intrinsicSize: androidx.compose.ui.geometry.Size
        get() = androidx.compose.ui.geometry.Size(
            drawable.intrinsicWidth.toFloat(),
            drawable.intrinsicHeight.toFloat(),
        )

    override fun DrawScope.onDraw() {
        drawable.setBounds(0, 0, size.width.toInt(), size.height.toInt())
        drawable.draw(drawContext.canvas.nativeCanvas)
    }
}
