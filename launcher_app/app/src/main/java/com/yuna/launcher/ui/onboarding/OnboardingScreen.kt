package com.yuna.launcher.ui.onboarding

import androidx.compose.foundation.background
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.yuna.launcher.character.YunaCharacterView
import com.yuna.launcher.domain.model.YunaState
import com.yuna.launcher.ui.theme.YunaTextDim
import com.yuna.launcher.ui.theme.glassSurface

/**
 * Birinchi ishga tushish qadamlari: tanishuv -> ism -> Home roli -> maxfiylik.
 * Yakunlanganda onboardingDone saqlanadi va qayta ko'rsatilmaydi.
 */
@Composable
fun OnboardingScreen(
    onFinish: (userName: String) -> Unit,
    onRequestHomeRole: () -> Unit,
    isHomeDefault: () -> Boolean,
    onSkip: () -> Unit,
) {
    var step by rememberSaveable { mutableIntStateOf(0) }
    var name by rememberSaveable { mutableStateOf("") }

    val pages = listOf(
        "Tanishuv" to """
            Salom! Men Yuna - Android uchun yengil AI launcher.
            Ilovalarni ochish, qidirish, sevimlilarni saqlash va suhbat qilishda yordam beraman.
            Men doimiy tinglamayman: ovoz faqat tugma bosilganda ochiladi.
        """.trimIndent(),
        "Sizning ismingiz" to "",
        "Standart Home qilish" to """
            Launcher bo'lish uchun tizim sizdan "Default home app" ruxsatini so'raydi.
            Ro'yxatda Yuna Launcher'ni tanlang yoki "Keyingisi" bilan o'tkazib yuboring
            (o'tkazib yuborilsa, Home tugmasi boshqa launcherni ochaveradi).
        """.trimIndent(),
        "Maxfiylik" to """
            Suhbat xabarlari, sevimlilar va sozlamalar faqat shu telefonda (Room bazasida) saqlanadi.
            AI kalitini istasangiz kiritasiz - u shifrlangan holda saqlanadi, APK'ga yozilmaydi.
            Onlayn rejimda so'rov matni siz tanlagan provayderga uzatiladi.
        """.trimIndent(),
    )

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.background.copy(alpha = 0.88f))
            .statusBarsPadding()
            .navigationBarsPadding()
            .padding(20.dp),
    ) {
        // Kontent skrollanadi: kichik ekran yoki katta shrift sozlamasida
        // "Keyingi" tugmasi ekrandan chiqib ketmaydi.
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .verticalScroll(rememberScrollState())
                .align(Alignment.Center),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            YunaCharacterView(
                state = if (step == pages.size - 1) YunaState.THINKING else YunaState.HAPPY,
                modifier = Modifier.size(190.dp),
            )

            Text(
                text = pages[step].first,
                fontWeight = FontWeight.SemiBold,
                fontSize = 22.sp,
            )

            if (step == 1) {
                OutlinedTextField(
                    value = name,
                    onValueChange = { name = it },
                    label = { Text("Ismingiz (ixtiyoriy)") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
            } else {
                Text(
                    text = pages[step].second,
                    style = MaterialTheme.typography.bodyMedium,
                    color = YunaTextDim,
                    textAlign = TextAlign.Start,
                    modifier = Modifier
                        .fillMaxWidth()
                        .glassSurface(corner = 20, alpha = 0.22f)
                        .padding(14.dp),
                )
            }

            Text(
                text = "${step + 1} / ${pages.size}",
                style = MaterialTheme.typography.labelMedium,
                color = YunaTextDim,
            )

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                TextButton(onClick = { if (step == 0) onSkip() else step-- }) {
                    Text(if (step == 0) "O'tkazish" else "Orqaga")
                }
                Button(
                    onClick = {
                        if (step == 2) onRequestHomeRole()
                        if (step == pages.size - 1) {
                            onFinish(name)
                        } else {
                            step++
                        }
                    },
                ) {
                    Text(if (step == pages.size - 1) "Boshladik" else "Keyingi")
                }
            }

            if (step == 2 && isHomeDefault()) {
                Text(
                    "Ajoyib - Yuna hozir standart Home.",
                    color = Color(0xFF7BE495),
                    style = MaterialTheme.typography.bodySmall,
                )
            }
        }
    }
}
