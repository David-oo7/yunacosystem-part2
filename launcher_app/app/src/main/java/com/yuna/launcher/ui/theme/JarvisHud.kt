package com.yuna.launcher.ui.theme

import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.sin

/**
 * J.A.R.V.I.S uslubidagi HUD primitivlari: nozik texnik panjara, burchak
 * chizig'i, status chip'lari va ovoz to'lqini. Hammasi Canvas bilan chiziladi -
 * rasm resursi talab qilmaydi.
 *
 * Faqat ekranlarda HAQIQATAN ishlatiladigan komponentlar turadi; eski
 * arc-reactor/ark-raydon layout'idan qolgan ishlatilmaydigan qismlar
 * (HudArcReactor, HudArcSpine, HudRailButton, HudCornerBrackets, HudArcGauge)
 * olib tashlangan.
 */

/**
 * HUD elementlari uchun ekran kengligiga qarab siliq masshtab (0.80..1.15).
 * Kichik telefonlarda markaziy blok kichrayadi, katta ekranlarda biroz
 * cho'ziladi - shunda hech narsa ekran chekkasidan chiqib ketmaydi.
 * Faqat GEOMETRIYA masshtabi: matn o'lchami alohida boshqariladi.
 */
val hudResponsiveScale: Float
    @Composable get() {
        val widthDp = LocalConfiguration.current.screenWidthDp.toFloat()
        return (widthDp / 400f).coerceIn(0.80f, 1.15f)
    }

/**
 * Ekran ustidagi nozik texnik panjara. Fon rasmining ustiga juda past
 * alpha bilan qo'yiladi, shuning uchun matn ko'rinishini buzmaydi.
 */
@Composable
fun HudGridOverlay(
    modifier: Modifier = Modifier,
    spacing: Dp = 36.dp,
    alpha: Float = 0.05f,
) {
    Canvas(modifier) {
        val step = spacing.toPx().coerceAtLeast(12f)
        var x = 0f
        while (x <= size.width) {
            drawLine(YunaCyan.copy(alpha = alpha), Offset(x, 0f), Offset(x, size.height), 1f)
            x += step
        }
        var y = 0f
        while (y <= size.height) {
            drawLine(YunaCyan.copy(alpha = alpha), Offset(0f, y), Offset(size.width, y), 1f)
            y += step
        }
    }
}

/**
 * Modifier ko'rinishidagi HUD panjari: qo'shimcha `Box` o'rami talab
 * qilmaydi, shuning uchun mavjud layout'ni buzmaydi.
 */
fun Modifier.hudGrid(
    spacing: Dp = 36.dp,
    alpha: Float = 0.05f,
    color: Color = YunaCyan,
): Modifier = drawBehind {
    val step = spacing.toPx().coerceAtLeast(12f)
    var x = 0f
    while (x <= size.width) {
        drawLine(color.copy(alpha = alpha), Offset(x, 0f), Offset(x, size.height), 1f)
        x += step
    }
    var y = 0f
    while (y <= size.height) {
        drawLine(color.copy(alpha = alpha), Offset(0f, y), Offset(size.width, y), 1f)
        y += step
    }
}

/**
 * Bo'lim sarlavhasi: qisqa sian belgisi + katta harfli yozuv + cho'ziladigan
 * chiziq. Sozlamalar/suhbat ekranlaridagi har bir bo'lim boshida ishlatiladi.
 */
@Composable
fun HudSectionHeader(title: String, modifier: Modifier = Modifier) {
    Row(
        modifier = modifier.fillMaxWidth().padding(top = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            modifier = Modifier
                .size(width = 3.dp, height = 16.dp)
                .background(YunaCyan),
        )
        Text(
            text = title.uppercase(),
            style = MaterialTheme.typography.labelLarge,
            color = YunaCyan.copy(alpha = 0.95f),
            modifier = Modifier.padding(start = 8.dp),
        )
        // Qolgan kenglikni to'ldiradigan yupcha chiziq.
        Box(
            modifier = Modifier
                .weight(1f)
                .height(1.dp)
                .padding(start = 10.dp)
                .background(YunaCyan.copy(alpha = 0.26f)),
        )
    }
}

/**
 * Batareya darajasi (0f..1f). Sticky ACTION_BATTERY_CHANGED so'rovi orqali
 * olinadi - qo'shimcha ruxsat va ro'yxatdan o'tkazuvchi talab qilmaydi.
 * [refreshMillis] davrlilik bilan qayta o'qiladi.
 */
@Composable
fun rememberBatteryLevel(refreshMillis: Long = 60_000L): Float {
    val context = LocalContext.current
    val level = remember { mutableStateOf(readBatteryLevel(context)) }
    LaunchedEffect(refreshMillis) {
        while (true) {
            level.value = readBatteryLevel(context)
            delay(refreshMillis)
        }
    }
    return level.value
}

private fun readBatteryLevel(context: android.content.Context): Float = runCatching {
    val intent: Intent? = context.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
    val scale = intent?.getIntExtra(BatteryManager.EXTRA_SCALE, 100) ?: 100
    val level = intent?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
    if (level < 0 || scale <= 0) 0f else level.toFloat() / scale.toFloat()
}.getOrDefault(0f)

// =========================================================================
//  Ekranlarda qayta ishlatiladigan HUD primitivlari
// =========================================================================

/**
 * HUD status chipi (bosh ekran chip'lari qatori uchun): yumaloq pill, istalgan
 * holda oldida holat nuqtasi (masalan yashil "ulangan"). [onClick] berilsa -
 * bosiladigan bo'ladi.
 */
@Composable
fun HudStatusChip(
    text: String,
    modifier: Modifier = Modifier,
    dotColor: Color? = null,
    onClick: (() -> Unit)? = null,
) {
    val shape = RoundedCornerShape(50)
    Row(
        modifier = modifier
            .clip(shape)
            .background(YunaCyan.copy(alpha = 0.06f))
            .border(1.dp, YunaCyan.copy(alpha = 0.28f), shape)
            .then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier)
            .padding(horizontal = 14.dp, vertical = 9.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (dotColor != null) {
            Box(
                modifier = Modifier
                    .size(8.dp)
                    .clip(CircleShape)
                    .background(dotColor),
            )
            Spacer(modifier = Modifier.width(7.dp))
        }
        Text(
            text = text,
            style = MaterialTheme.typography.labelLarge,
            color = YunaText,
            maxLines = 1,
        )
    }
}

/**
 * Bosh ekrandagi tez-amal plitasi: yumaloq-burchakli kvadrat ikonka ostida
 * label. [content] - ikonka (Icon).
 */
@Composable
fun HudQuickTile(
    label: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    content: @Composable () -> Unit,
) {
    Column(
        modifier = modifier
            .clip(RoundedCornerShape(20.dp))
            .clickable(onClick = onClick)
            .padding(vertical = 2.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Box(
            modifier = Modifier
                .size(64.dp)
                .clip(RoundedCornerShape(20.dp))
                .background(YunaCyan.copy(alpha = 0.06f))
                .border(1.dp, YunaCyan.copy(alpha = 0.22f), RoundedCornerShape(20.dp)),
            contentAlignment = Alignment.Center,
        ) {
            content()
        }
        Spacer(modifier = Modifier.height(8.dp))
        Text(
            text = label,
            style = MaterialTheme.typography.labelLarge,
            color = YunaTextDim,
            maxLines = 1,
        )
    }
}

/**
 * Nutq to'lqini (ovozli yordamchi ekrani): [active] bo'lsa jonli tebranuvchi
 * vertikal chiziqlar, aks holda tinch qisqa chiziqlar. Canvas bilan chiziladi.
 */
@Composable
fun HudWaveform(
    active: Boolean,
    modifier: Modifier = Modifier,
    color: Color = YunaCyan,
    bars: Int = 5,
    animationsEnabled: Boolean = true,
) {
    val transition = rememberInfiniteTransition(label = "wave")
    val phase by transition.animateFloat(
        initialValue = 0f,
        targetValue = (2.0 * PI).toFloat(),
        animationSpec = infiniteRepeatable(tween(900, easing = LinearEasing), RepeatMode.Restart),
        label = "wave_phase",
    )
    Canvas(modifier) {
        val w = size.width
        val h = size.height
        val slot = w / (bars * 2f - 1f)
        val barW = slot
        for (i in 0 until bars) {
            val t = if (active && animationsEnabled) {
                0.35f + 0.65f * abs(sin(phase + i * 0.9f))
            } else if (active) {
                0.7f
            } else {
                0.22f
            }
            val bh = (h * t).coerceAtMost(h)
            val cx = i * 2f * slot + barW / 2f
            drawRoundRect(
                color = color,
                topLeft = Offset(cx - barW / 2f, (h - bh) / 2f),
                size = Size(barW, bh),
                cornerRadius = CornerRadius(barW / 2f, barW / 2f),
            )
        }
    }
}

/**
 * Uzluksiz aylanuvchi punktyr skaner halqasi (qulf ekrani: "Yuz skanerlanmoqda").
 * [spinning]=false bo'lsa halqa qotib turadi.
 */
@Composable
fun HudScanRing(
    modifier: Modifier = Modifier,
    color: Color = YunaCyan,
    spinning: Boolean = true,
) {
    val transition = rememberInfiniteTransition(label = "scan")
    val rot by transition.animateFloat(
        initialValue = 0f,
        targetValue = 360f,
        animationSpec = infiniteRepeatable(tween(6_000, easing = LinearEasing), RepeatMode.Restart),
        label = "scan_rot",
    )
    Canvas(modifier) {
        val stroke = 2.dp.toPx()
        val r = (minOf(size.width, size.height) / 2f) - stroke
        val center = Offset(size.width / 2f, size.height / 2f)
        val dash = 9.dp.toPx()
        val gap = 8.dp.toPx()
        rotate(if (spinning) rot else 0f) {
            drawCircle(
                color = color.copy(alpha = 0.85f),
                radius = r,
                center = center,
                style = Stroke(
                    width = stroke,
                    pathEffect = PathEffect.dashPathEffect(floatArrayOf(dash, gap), 0f),
                ),
            )
        }
    }
}
