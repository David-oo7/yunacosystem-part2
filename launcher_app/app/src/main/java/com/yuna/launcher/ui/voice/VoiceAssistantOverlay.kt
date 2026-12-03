package com.yuna.launcher.ui.voice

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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.yuna.launcher.ui.theme.HudWaveform
import com.yuna.launcher.ui.theme.YunaAmber
import com.yuna.launcher.ui.theme.YunaAmberDeep
import com.yuna.launcher.ui.theme.YunaCyan
import com.yuna.launcher.ui.theme.YunaText
import com.yuna.launcher.ui.theme.YunaTextDim
import com.yuna.launcher.ui.theme.homeBackdrop

/**
 * Ovozli yordamchi to'liq ekrani (mockup rasm 1): tepada "TINGLAYAPMAN",
 * markazda to'lqin halqasi, ostida eshitilgan gap, pastda esa xavfli amal
 * uchun to'q sariq TASDIQ kartasi (Bekor qilish / Tasdiqlash).
 *
 * Faqat [visible] = true bo'lganda ko'rsatiladi - Activity NavHost ustiga
 * qatlam sifatida qo'yadi. [pendingConfirm] to'ldirilganda tasdiq kartasi
 * chiqadi; aks holda faqat tinglash holati ko'rinadi.
 */
@Composable
fun VoiceAssistantOverlay(
    visible: Boolean,
    listening: Boolean,
    transcript: String,
    pendingConfirm: String?,
    animationsEnabled: Boolean,
    onConfirm: () -> Unit,
    onCancel: () -> Unit,
) {
    if (!visible) return
    Box(
        modifier = Modifier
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
            Spacer(modifier = Modifier.height(48.dp))
            Text(
                text = if (pendingConfirm != null) "TASDIQLASH" else "TINGLAYAPMAN",
                color = YunaCyan,
                fontSize = 15.sp,
                fontWeight = FontWeight.Medium,
                letterSpacing = 5.sp,
            )

            // To'lqin halqasi.
            Box(
                modifier = Modifier
                    .padding(top = 40.dp)
                    .size(230.dp)
                    .clip(CircleShape)
                    .background(YunaCyan.copy(alpha = 0.05f))
                    .border(1.5.dp, YunaCyan.copy(alpha = 0.7f), CircleShape),
                contentAlignment = Alignment.Center,
            ) {
                HudWaveform(
                    active = listening,
                    animationsEnabled = animationsEnabled,
                    modifier = Modifier.size(width = 120.dp, height = 90.dp),
                )
            }

            // Eshitilgan gap.
            if (transcript.isNotBlank()) {
                Text(
                    text = "\u201C$transcript\u201D",
                    color = YunaText,
                    fontSize = 26.sp,
                    fontWeight = FontWeight.Normal,
                    textAlign = TextAlign.Center,
                    lineHeight = 34.sp,
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(top = 36.dp),
                )
            }

            Spacer(modifier = Modifier.weight(1f))

            if (pendingConfirm != null) {
                ConfirmCard(
                    phrase = pendingConfirm,
                    onConfirm = onConfirm,
                    onCancel = onCancel,
                )
                Spacer(modifier = Modifier.height(28.dp))
            }
        }
    }
}

/**
 * Xavfli amal uchun to'q sariq tasdiq kartasi (rasm 1 pastdagi blok).
 */
@Composable
private fun ConfirmCard(
    phrase: String,
    onConfirm: () -> Unit,
    onCancel: () -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(24.dp))
            .background(Color(0xFF1A1614))
            .border(1.dp, YunaAmber.copy(alpha = 0.8f), RoundedCornerShape(24.dp))
            .padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Text(
            text = "Tasdiqlash kerak",
            color = YunaAmberDeep,
            fontSize = 18.sp,
            fontWeight = FontWeight.SemiBold,
        )
        Text(
            text = "$phrase. Bu amalni qaytarib bo'lmaydi.",
            color = YunaTextDim,
            fontSize = 15.sp,
            lineHeight = 22.sp,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            // Bekor qilish - kontur tugma.
            Box(
                modifier = Modifier
                    .weight(1f)
                    .height(56.dp)
                    .clip(RoundedCornerShape(16.dp))
                    .background(Color(0xFF16202B))
                    .border(1.dp, YunaCyan.copy(alpha = 0.28f), RoundedCornerShape(16.dp))
                    .clickable(onClick = onCancel),
                contentAlignment = Alignment.Center,
            ) {
                Text("Bekor qilish", color = YunaText, fontSize = 16.sp)
            }
            // Tasdiqlash - to'q sariq to'ldirilgan tugma.
            Box(
                modifier = Modifier
                    .weight(1f)
                    .height(56.dp)
                    .clip(RoundedCornerShape(16.dp))
                    .background(YunaAmber)
                    .clickable(onClick = onConfirm),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    "Tasdiqlash",
                    color = Color(0xFF2A1206),
                    fontSize = 16.sp,
                    fontWeight = FontWeight.SemiBold,
                )
            }
        }
    }
}
