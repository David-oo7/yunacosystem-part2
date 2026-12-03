package com.yuna.launcher.character

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.yuna.launcher.domain.model.YunaState

/**
 * Yuna qahramonini chizadi.
 *
 * 1) Agar `assets/characters/<holat>_NN.png` fayllari mavjud bo'lsa - ular
 *    (sprite ketma-ketligi) ishlatiladi;
 * 2) bolmasa Canvas'da chizilgan vaqtinchalik 2D o'rinbosar ko'rsatiladi.
 *    Ya'ni hech qanday "rasm bor" deb soxta holat ko'rsatilmaydi.
 *
 * @param scale hajm koeffitsiyenti (0.6..1.6, Sozlamalar > Yuna qahramoni)
 * @param animationsEnabled false bo'lsa hech qanday animatsiya ishlatilmaydi
 */
@Composable
fun YunaCharacterView(
    state: YunaState,
    modifier: Modifier = Modifier,
    scale: Float = 1f,
    animationsEnabled: Boolean = true,
) {
    val assets = LocalContext.current.assets
    val frames = remember(state) { CharacterAssets.framesFor(assets, state) }
    val bitmaps = remember(frames) { frames.mapNotNull { CharacterAssets.decode(assets, it) } }

    Box(modifier = modifier) {
        if (bitmaps.isNotEmpty()) {
            val index = if (animationsEnabled) frameIndex(bitmaps.size, state) else 0
            // Silliq harakat: graphicsLayer har kadrda (vsync - qurilmada
            // 90/120 Hz) qayta hisoblanadi. PNG kadrlar statik - tananing
            // nafas oshi/tebranishi/siquvlanishi Compose transformatsiyasi.
            val t = if (animationsEnabled) motionClock() else 0f
            val density = LocalDensity.current
            val scaleF = scale.coerceIn(0.6f, 1.6f)
            Image(
                bitmap = bitmaps[index.coerceIn(bitmaps.indices)],
                contentDescription = "Yuna - ${state.name.lowercase()}",
                contentScale = ContentScale.Fit,
                modifier = Modifier
                    .fillMaxSize()
                    .graphicsLayer {
                        val w = (2.0 * Math.PI).toFloat()
                        val dyAmp: Float
                        val freq: Float
                        var rot = 0f
                        var squash = 0f
                        when (state) {
                            YunaState.HAPPY -> { dyAmp = 9f; freq = 3f; squash = 0.030f }
                            YunaState.SPEAKING -> { dyAmp = 3f; freq = 4f; rot = 1.2f; squash = 0.022f }
                            YunaState.LISTENING -> { dyAmp = 3.5f; freq = 2f; rot = 2.0f }
                            YunaState.THINKING -> { dyAmp = 2.5f; freq = 1f; rot = 2.6f }
                            YunaState.SLEEPY -> { dyAmp = 2f; freq = 0.5f; squash = 0.012f }
                            YunaState.SURPRISED -> { dyAmp = 6f; freq = 2f; squash = 0.040f }
                            else -> { dyAmp = 4f; freq = 1f; rot = 1.0f; squash = 0.010f }
                        }
                        // Sikl tutashuvida uzlukslik: barcha freq-lar shunday
                        // tanlangan (0.5 ham) - sin(0)=sin(n*2π)=0, |cos| emas.
                        val breath = kotlin.math.sin(w * freq * t)
                        translationY = with(density) { dyAmp.dp.toPx() } * breath
                        rotationZ = rot * kotlin.math.sin(w * t + 0.7f)
                        val sq = squash * kotlin.math.sin(2f * w * freq * t)
                        scaleX = scaleF * (1f + sq)   // hajm saqlangan siqilish
                        scaleY = scaleF * (1f - sq)
                    },
            )
        } else {
            DrawnYuna(state = state, animationsEnabled = animationsEnabled, scale = scale)
        }
    }
}

/**
 * Har vsync'da 0..1 (4 sekundlik sikl) bo'yicha oqim soatini qaytaradi.
 * InfiniteTransition chiziqli animatsiyasi Compose kadr soatiga bog'langan -
 * ekranning yangilanish tezligida (90/120 Hz) yangilanadi.
 */
@Composable
private fun motionClock(): Float {
    val transition = rememberInfiniteTransition(label = "yuna-motion")
    val phase by transition.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 4000, easing = LinearEasing),
            repeatMode = RepeatMode.Restart,
        ),
        label = "yuna-motion-phase",
    )
    return phase
}

/** Sprite kadr raqami (holatga qarab tezlik bilan aylanadi). */
@Composable
private fun frameIndex(frameCount: Int, state: YunaState): Int {
    if (frameCount <= 1) return 0
    val perFrame = when (state) {
        YunaState.SPEAKING, YunaState.LISTENING -> 110
        YunaState.THINKING, YunaState.SURPRISED -> 220
        YunaState.SLEEPY -> 500
        else -> 320
    }
    val transition = rememberInfiniteTransition(label = "yuna-frame")
    val progress by transition.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = perFrame * frameCount, easing = LinearEasing),
            repeatMode = RepeatMode.Restart,
        ),
        label = "yuna-frame-progress",
    )
    return (progress * frameCount).toInt().coerceIn(0, frameCount - 1)
}

/** Canvas o'rinbosari: cyberpunk 2D Yuna (binafsha soch, neon aura). */
@Composable
private fun DrawnYuna(
    state: YunaState,
    animationsEnabled: Boolean,
    scale: Float,
) {
    val accent = Color(CharacterAssets.accentOf(state))
    val hair = Color(0xFF5B2A9E)
    val hairLight = Color(0xFF8A5BFF)
    val skin = Color(0xFFF4DCCB)
    val skinShadow = Color(0xFFE0BFA8)
    val line = Color(0xFF241338)

    val bob = if (animationsEnabled) breatheAnimation(state) else 0f
    val pulse = if (animationsEnabled) pulseAnimation(state) else 0.5f
    val blink = if (animationsEnabled) blinkAnimation() else 0f

    Canvas(modifier = Modifier.fillMaxSize()) {
        val unit = minOf(size.width, size.height) * 0.46f * scale.coerceIn(0.6f, 1.6f)
        val cx = size.width / 2f
        val cy = size.height / 2f + unit * 0.06f - bob * unit * 0.03f

        // Neon aura halqasi
        drawCircle(
            brush = Brush.radialGradient(
                colors = listOf(accent.copy(alpha = 0.30f + pulse * 0.18f), Color.Transparent),
                center = Offset(cx, cy),
                radius = unit * 1.25f,
            ),
            radius = unit * 1.25f,
            center = Offset(cx, cy),
        )
        drawArc(
            color = accent.copy(alpha = 0.55f),
            startAngle = -60f + pulse * 30f,
            sweepAngle = 200f,
            useCenter = false,
            topLeft = Offset(cx - unit * 1.08f, cy - unit * 1.08f),
            size = Size(unit * 2.16f, unit * 2.16f),
            style = Stroke(width = unit * 0.02f, cap = StrokeCap.Round),
        )

        // Soch (orqa qism) - binafsha doira
        drawCircle(color = hair, radius = unit * 0.92f, center = Offset(cx, cy - unit * 0.06f))

        // Yuz
        drawRoundRect(
            color = skin,
            topLeft = Offset(cx - unit * 0.62f, cy - unit * 0.72f),
            size = Size(unit * 1.24f, unit * 1.42f),
            cornerRadius = CornerRadius(unit * 0.58f, unit * 0.62f),
        )
        // Yuzning soya tomoni
        drawRoundRect(
            color = skinShadow.copy(alpha = 0.5f),
            topLeft = Offset(cx + unit * 0.28f, cy - unit * 0.5f),
            size = Size(unit * 0.34f, unit * 0.95f),
            cornerRadius = CornerRadius(unit * 0.3f, unit * 0.4f),
        )

        // Olka / soch oldi
        val fringe = Path().apply {
            moveTo(cx - unit * 0.66f, cy - unit * 0.3f)
            quadraticBezierTo(cx - unit * 0.45f, cy - unit * 0.95f, cx, cy - unit * 0.85f)
            quadraticBezierTo(cx + unit * 0.5f, cy - unit * 0.95f, cx + unit * 0.66f, cy - unit * 0.28f)
            lineTo(cx + unit * 0.42f, cy - unit * 0.5f)
            quadraticBezierTo(cx, cy - unit * 0.25f, cx - unit * 0.44f, cy - unit * 0.5f)
            close()
        }
        drawPath(fringe, hairLight)

        // Quloq-cheki (two ponytail)
        drawCircle(color = hair, radius = unit * 0.2f, center = Offset(cx - unit * 0.78f, cy + unit * 0.1f))
        drawCircle(color = hair, radius = unit * 0.2f, center = Offset(cx + unit * 0.78f, cy + unit * 0.1f))

        // Ko'zlar
        val eyeY = cy + unit * 0.02f
        val eyeDx = unit * 0.28f
        val eyeR = unit * 0.14f
        drawEyes(state, Offset(cx - eyeDx, eyeY), Offset(cx + eyeDx, eyeY), eyeR, blink, line, accent)

        // Qosh
        val browY = eyeY - unit * 0.26f
        val browTilt = when (state) {
            YunaState.SURPRISED -> -unit * 0.06f
            YunaState.SLEEPY -> unit * 0.03f
            else -> 0f
        }
        drawLine(
            color = line.copy(alpha = 0.8f),
            start = Offset(cx - eyeDx - unit * 0.12f, browY + browTilt),
            end = Offset(cx - eyeDx + unit * 0.12f, browY),
            strokeWidth = unit * 0.035f,
            cap = StrokeCap.Round,
        )
        drawLine(
            color = line.copy(alpha = 0.8f),
            start = Offset(cx + eyeDx - unit * 0.12f, browY),
            end = Offset(cx + eyeDx + unit * 0.12f, browY + browTilt),
            strokeWidth = unit * 0.035f,
            cap = StrokeCap.Round,
        )

        // Og'iz
        drawMouth(state, Offset(cx, cy + unit * 0.34f), unit, pulse, accent, line)

        // Yonoq (shoxlik)
        if (state == YunaState.HAPPY || state == YunaState.SPEAKING) {
            drawCircle(
                color = Color(0xFFFF9E9E).copy(alpha = 0.45f),
                radius = unit * 0.1f,
                center = Offset(cx - eyeDx - unit * 0.04f, cy + unit * 0.24f),
            )
            drawCircle(
                color = Color(0xFFFF9E9E).copy(alpha = 0.45f),
                radius = unit * 0.1f,
                center = Offset(cx + eyeDx + unit * 0.04f, cy + unit * 0.24f),
            )
        }

        // Holat belgilari: "..." va "z z"
        when (state) {
            YunaState.THINKING -> {
                for (i in 0 until 3) {
                    drawCircle(
                        color = accent.copy(alpha = 0.4f + 0.2f * i),
                        radius = unit * 0.045f,
                        center = Offset(cx + unit * 0.72f, cy - unit * (0.5f - i * 0.14f)),
                    )
                }
            }
            YunaState.SLEEPY -> {
                // "z z" belgisi matn API'siz: uchta chiziqdan yig'ilgan Z fignasi.
                drawZMark(accent, cx + unit * 0.60f, cy - unit * 0.66f, unit * 0.16f)
                drawZMark(accent.copy(alpha = 0.7f), cx + unit * 0.82f, cy - unit * 0.88f, unit * 0.11f)
            }
            YunaState.LISTENING -> {
                rotate(degrees = 8f, pivot = Offset(cx + unit * 0.86f, cy)) {
                    drawLine(
                        color = accent,
                        start = Offset(cx + unit * 0.86f, cy - unit * 0.12f),
                        end = Offset(cx + unit * 0.86f, cy + unit * 0.12f),
                        strokeWidth = unit * 0.03f,
                        cap = StrokeCap.Round,
                    )
                }
            }
            else -> Unit
        }

        // Iyla/belgi nuqtasi (surprised)
        if (state == YunaState.SURPRISED) {
            drawCircle(
                color = accent,
                radius = unit * 0.06f,
                center = Offset(cx + unit * 0.72f, cy - unit * 0.72f),
            )
        }
    }
}

private fun DrawScope.drawEyes(
    state: YunaState,
    left: Offset,
    right: Offset,
    radius: Float,
    blink: Float,
    line: Color,
    accent: Color,
) {
    val closed = state == YunaState.SLEEPY || blink > 0.85f
    if (closed) {
        listOf(left, right).forEach { center ->
            drawLine(
                color = line,
                start = Offset(center.x - radius, center.y),
                end = Offset(center.x + radius, center.y),
                strokeWidth = radius * 0.28f,
                cap = StrokeCap.Round,
            )
        }
        return
    }
    if (state == YunaState.HAPPY) {
        // "^ ^" quvnoq ko'zlar
        listOf(left, right).forEach { center ->
            drawArc(
                color = line,
                startAngle = 180f,
                sweepAngle = 180f,
                useCenter = false,
                topLeft = Offset(center.x - radius, center.y - radius * 0.4f),
                size = Size(radius * 2f, radius * 1.2f),
                style = Stroke(width = radius * 0.3f, cap = StrokeCap.Round, join = StrokeJoin.Round),
            )
        }
        return
    }
    val tall = if (state == YunaState.SURPRISED) 1.35f else 1f
    listOf(left, right).forEach { center ->
        drawRoundRect(
            color = Color.White,
            topLeft = Offset(center.x - radius * 0.8f, center.y - radius * tall),
            size = Size(radius * 1.6f, radius * 2.2f * tall),
            cornerRadius = CornerRadius(radius, radius),
        )
        drawRoundRect(
            color = accent,
            topLeft = Offset(center.x - radius * 0.55f, center.y - radius * 0.85f * tall),
            size = Size(radius * 1.1f, radius * 1.7f * tall),
            cornerRadius = CornerRadius(radius * 0.8f, radius * 0.9f),
        )
        drawCircle(color = line, radius = radius * 0.42f, center = Offset(center.x, center.y + radius * 0.1f))
        drawCircle(
            color = Color.White.copy(alpha = 0.9f),
            radius = radius * 0.16f,
            center = Offset(center.x - radius * 0.28f, center.y - radius * 0.35f),
        )
    }
}

private fun DrawScope.drawMouth(
    state: YunaState,
    center: Offset,
    unit: Float,
    pulse: Float,
    accent: Color,
    line: Color,
) {
    val w = unit * 0.18f
    when (state) {
        YunaState.SPEAKING -> {
            val openness = 0.4f + pulse * 0.6f
            drawRoundRect(
                color = line,
                topLeft = Offset(center.x - w * 0.7f, center.y - w * openness),
                size = Size(w * 1.4f, w * 1.5f * openness),
                cornerRadius = CornerRadius(w * 0.6f, w * 0.6f),
            )
        }
        YunaState.SURPRISED -> drawCircle(color = line, radius = w * 0.55f, center = center)
        YunaState.HAPPY -> drawArc(
            color = line,
            startAngle = 20f,
            sweepAngle = 140f,
            useCenter = false,
            topLeft = Offset(center.x - w, center.y - w * 0.6f),
            size = Size(w * 2f, w * 1.4f),
            style = Stroke(width = w * 0.22f, cap = StrokeCap.Round),
        )
        YunaState.SLEEPY -> drawArc(
            color = line,
            startAngle = 200f,
            sweepAngle = 140f,
            useCenter = false,
            topLeft = Offset(center.x - w * 0.7f, center.y - w * 0.2f),
            size = Size(w * 1.4f, w * 0.9f),
            style = Stroke(width = w * 0.2f, cap = StrokeCap.Round),
        )
        YunaState.THINKING -> drawLine(
            color = line,
            start = Offset(center.x - w * 0.6f, center.y),
            end = Offset(center.x + w * 0.8f, center.y - w * 0.15f),
            strokeWidth = w * 0.2f,
            cap = StrokeCap.Round,
        )
        else -> drawArc(
            color = line,
            startAngle = 30f,
            sweepAngle = 120f,
            useCenter = false,
            topLeft = Offset(center.x - w * 0.8f, center.y - w * 0.5f),
            size = Size(w * 1.6f, w * 1f),
            style = Stroke(width = w * 0.2f, cap = StrokeCap.Round),
        )
    }
}

/** Nafas olish (yuqoriga-pastga) animatsiyasi. */
@Composable
private fun breatheAnimation(state: YunaState): Float {
    val speed = if (state == YunaState.SLEEPY) 2600 else 1500
    val transition = rememberInfiniteTransition(label = "yuna-breathe")
    val value by transition.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(
            animation = tween(speed),
            repeatMode = RepeatMode.Reverse,
        ),
        label = "yuna-breathe-value",
    )
    return value
}

@Composable
private fun pulseAnimation(state: YunaState): Float {
    val speed = when (state) {
        YunaState.SPEAKING -> 260
        YunaState.LISTENING -> 420
        else -> 900
    }
    val transition = rememberInfiniteTransition(label = "yuna-pulse")
    val value by transition.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(animation = tween(speed), repeatMode = RepeatMode.Reverse),
        label = "yuna-pulse-value",
    )
    return value
}

/** Ko'z pirpiratish: asosan IDLE/HAPPY holatda. */
@Composable
private fun blinkAnimation(): Float {
    val transition = rememberInfiniteTransition(label = "yuna-blink")
    val value by transition.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(
            animation = tween(4200, easing = LinearEasing),
            repeatMode = RepeatMode.Restart,
        ),
        label = "yuna-blink-value",
    )
    // 4.2 soniyada faqat oxirgi ~8% vaqtda pirpiraydi
    return if (value > 0.92f) 1f else 0f
}

/** Uchta chiziqdan "Z" harfini chizadi (uyqu belgisi, matn API talab qilmaydi). */
private fun androidx.compose.ui.graphics.drawscope.DrawScope.drawZMark(
    color: Color,
    left: Float,
    top: Float,
    size: Float,
) {
    val stroke = size * 0.22f
    drawLine(color, Offset(left, top), Offset(left + size, top), stroke)
    drawLine(color, Offset(left + size, top), Offset(left, top + size), stroke)
    drawLine(color, Offset(left, top + size), Offset(left + size, top + size), stroke)
}
