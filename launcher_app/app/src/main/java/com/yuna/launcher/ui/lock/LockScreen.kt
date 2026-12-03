package com.yuna.launcher.ui.lock

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.yuna.launcher.ui.theme.HudScanRing
import com.yuna.launcher.ui.theme.YunaCyan
import com.yuna.launcher.ui.theme.YunaError
import com.yuna.launcher.ui.theme.YunaText
import com.yuna.launcher.ui.theme.YunaTextDim
import com.yuna.launcher.ui.theme.homeBackdrop
import kotlinx.coroutines.delay

/**
 * Qulf ekrani (mockup rasm 2): tepada soat, markazda "Yuz skanerlanmoqda"
 * punktyr halqasi, ostida PIN progress nuqtalari va raqamli klaviatura
 * (Ovoz / 0 / backspace). Yuz skani HAQIQIY: [faceAvailable] bo'lsa ekran
 * ochilganda telefonning o'z yuz-ochish oynasi [onFaceScan] orqali chaqiriladi
 * (halqani bosib qayta urinish mumkin), muvaffaqiyatda [onUnlocked].
 * [verifyPin] kiritilgan PIN'ni tekshiradi - PIN zaxira yo'li.
 */
@Composable
fun LockScreen(
    verifyPin: (String) -> Boolean,
    onUnlocked: () -> Unit,
    onVoice: () -> Unit,
    modifier: Modifier = Modifier,
    faceAvailable: Boolean = false,
    onFaceScan: (onResult: (Boolean) -> Unit) -> Unit = { it(false) },
) {
    var entered by remember { mutableStateOf("") }
    var errorTick by remember { mutableStateOf(0) }
    var faceScanning by remember { mutableStateOf(false) }
    var faceFailed by remember { mutableStateOf(false) }
    val time = rememberLockClock()

    // Yuz skanini boshlash: tizim oynasi ochiladi, natija halqada ko'rsatiladi.
    fun startScan() {
        if (faceScanning) return
        faceScanning = true
        faceFailed = false
        onFaceScan { ok ->
            faceScanning = false
            if (ok) onUnlocked() else faceFailed = true
        }
    }

    // Qulf ekrani ko'rsatilganda skan avtomatik boshlanadi (biometrik bo'lsa).
    LaunchedEffect(faceAvailable) {
        if (faceAvailable) startScan()
    }

    // Muvaffaqiyatsizlik belgisi qisqa vaqt ko'rinadi, keyin halqa tinchlanadi.
    LaunchedEffect(faceFailed) {
        if (faceFailed) {
            delay(2_000L)
            faceFailed = false
        }
    }

    // 4 xonali PIN: to'lganda tekshiriladi - to'g'ri bo'lsa ochiladi, aks
    // holda qisqa xato belgisi ko'rsatib maydon tozalanadi.
    fun append(digit: String) {
        errorTick = 0
        val next = if (entered.length >= 4) digit else entered + digit
        entered = next
        if (next.length == 4) {
            if (verifyPin(next)) onUnlocked() else errorTick++
        }
    }

    // Xato belgisini qisqa vaqt ko'rsatib, maydonni tozalaymiz.
    LaunchedEffect(errorTick) {
        if (errorTick == 0) return@LaunchedEffect
        delay(500L)
        entered = ""
        errorTick = 0
    }

    Box(
        modifier = modifier
            .fillMaxSize()
            .homeBackdrop(),
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .statusBarsPadding()
                .navigationBarsPadding()
                .padding(horizontal = 28.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Spacer(modifier = Modifier.height(36.dp))
            Text(
                text = time,
                color = YunaText,
                fontSize = 56.sp,
                fontWeight = FontWeight.Light,
            )

            // Yuz skanerlash halqasi - haqiqiy biometrik oynani ochadi.
            Box(
                modifier = Modifier
                    .padding(top = 30.dp)
                    .size(170.dp)
                    .clickable(enabled = faceAvailable && !faceScanning) { startScan() },
                contentAlignment = Alignment.Center,
            ) {
                HudScanRing(
                    modifier = Modifier.fillMaxSize(),
                    color = if (faceFailed) YunaError else YunaCyan,
                )
                Text(
                    text = when {
                        !faceAvailable -> "Yuz\nmavjud emas"
                        faceFailed -> "Yuz tanishmadi\nqayta urinish uchun bosing"
                        else -> "Yuz\nskanerlanmoqda"
                    },
                    color = if (faceFailed) YunaError else YunaTextDim,
                    fontSize = 15.sp,
                    textAlign = androidx.compose.ui.text.style.TextAlign.Center,
                    lineHeight = 20.sp,
                )
            }

            // PIN progress nuqtalari (4 ta).
            Row(
                modifier = Modifier.padding(top = 26.dp),
                horizontalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                repeat(4) { i ->
                    val filled = i < entered.length
                    Box(
                        modifier = Modifier
                            .size(12.dp)
                            .clip(CircleShape)
                            .background(
                                if (errorTick > 0) YunaError.copy(alpha = 0.8f)
                                else if (filled) YunaCyan else Color.Transparent,
                            )
                            .border(
                                1.dp,
                                if (errorTick > 0) YunaError else if (filled) YunaCyan else YunaTextDim.copy(alpha = 0.5f),
                                CircleShape,
                            ),
                    )
                }
            }

            Spacer(modifier = Modifier.weight(1f))

            Keypad(
                onDigit = ::append,
                onBackspace = {
                    if (entered.isNotEmpty()) {
                        entered = entered.dropLast(1)
                        errorTick = 0
                    }
                },
                onVoice = onVoice,
            )

            Text(
                text = "Yuz, ovoz yoki PIN bilan oching",
                color = YunaTextDim,
                fontSize = 14.sp,
                modifier = Modifier.padding(top = 26.dp, bottom = 8.dp),
            )
        }
    }
}

/** 3x4 PIN klaviaturasi: 1-9, "Ovoz", 0, backspace. */
@Composable
private fun Keypad(
    onDigit: (String) -> Unit,
    onBackspace: () -> Unit,
    onVoice: () -> Unit,
) {
    val rows = listOf(
        listOf("1", "2", "3"),
        listOf("4", "5", "6"),
        listOf("7", "8", "9"),
    )
    Column(verticalArrangement = Arrangement.spacedBy(16.dp)) {
        rows.forEach { row ->
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceEvenly,
            ) {
                row.forEach { key ->
                    KeyButton(label = key, onClick = { onDigit(key) })
                }
            }
        }
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceEvenly,
        ) {
            KeyButton(label = "Ovoz", onClick = onVoice, textSize = 15.sp)
            KeyButton(label = "0", onClick = { onDigit("0") })
            Box(
                modifier = Modifier
                    .size(74.dp)
                    .clip(CircleShape)
                    .background(YunaCyan.copy(alpha = 0.05f))
                    .border(1.dp, YunaCyan.copy(alpha = 0.18f), CircleShape)
                    .clickable(onClick = onBackspace),
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    Icons.AutoMirrored.Filled.ArrowBack,
                    contentDescription = "O'chirish",
                    tint = YunaText,
                    modifier = Modifier.size(24.dp),
                )
            }
        }
    }
}

@Composable
private fun KeyButton(
    label: String,
    onClick: () -> Unit,
    textSize: androidx.compose.ui.unit.TextUnit = 26.sp,
) {
    Box(
        modifier = Modifier
            .size(74.dp)
            .clip(CircleShape)
            .background(YunaCyan.copy(alpha = 0.05f))
            .border(1.dp, YunaCyan.copy(alpha = 0.18f), CircleShape)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Text(label, color = YunaText, fontSize = textSize, fontWeight = FontWeight.Medium)
    }
}

@Composable
private fun rememberLockClock(): String {
    val holder = remember { mutableStateOf(lockTimeText()) }
    LaunchedEffect(Unit) {
        while (true) {
            holder.value = lockTimeText()
            delay(15_000L - System.currentTimeMillis() % 15_000L)
        }
    }
    return holder.value
}

private fun lockTimeText(): String =
    java.text.SimpleDateFormat("HH:mm", java.util.Locale.getDefault())
        .format(System.currentTimeMillis())
