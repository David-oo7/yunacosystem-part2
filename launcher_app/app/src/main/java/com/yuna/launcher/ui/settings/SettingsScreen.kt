package com.yuna.launcher.ui.settings

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ScrollableTabRow
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import com.yuna.launcher.ui.Routes
import com.yuna.launcher.ui.theme.HudGridOverlay
import com.yuna.launcher.ui.theme.YunaCyan
import com.yuna.launcher.ui.theme.YunaTextDim
import com.yuna.launcher.ui.theme.settingsBackground

/**
 * Sozlamalar sirtqi ekrani: 7 bo'lim (Qahramon, Fon, AI provayder, Ovoz,
 * Eslatmalar, Maxfiylik, Haqida) - har biri alohida sahifa sifatida ochiladi.
 *
 * Foni - opaq metall gradient ([settingsBackground]) + nozik HUD panjari:
 * tanlangan fon rasmi/matn ostidan ko'rinmaydi, hamma yozuv o'qiladi.
 */
@Composable
fun SettingsScreen(
    viewModel: SettingsViewModel,
    section: String,
    onSectionChange: (String) -> Unit,
    onBack: () -> Unit,
    onPickImage: () -> Unit,
    onPickAudio: () -> Unit,
    onRequestMic: () -> Unit,
    onRequestNotifications: () -> Unit,
    onSetHome: () -> Unit,
    onLockPreview: () -> Unit = {},
) {
    val tabs = Routes.SETTINGS_TABS
    val selectedIndex = tabs.indexOfFirst { it.first == section }.coerceAtLeast(0)

    Box(
        modifier = Modifier
            .fillMaxSize()
            .settingsBackground(),
    ) {
        HudGridOverlay(modifier = Modifier.fillMaxSize(), alpha = 0.035f)

        Column(
            modifier = Modifier
                .fillMaxSize()
                .statusBarsPadding()
                .navigationBarsPadding()
                .imePadding()
                .padding(horizontal = 12.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = onBack) {
                    Icon(
                        Icons.AutoMirrored.Filled.ArrowBack,
                        contentDescription = "Orqaga",
                        tint = YunaCyan,
                    )
                }
                Text(
                    "Yuna sozlamalari",
                    style = MaterialTheme.typography.titleMedium,
                    color = YunaCyan.copy(alpha = 0.95f),
                )
            }

            ScrollableTabRow(
                selectedTabIndex = selectedIndex,
                edgePadding = 0.dp,
                containerColor = Color.Transparent,
                // contentColor = indicator rangi: HUD siani.
                contentColor = YunaCyan,
                divider = {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(1.dp)
                            .background(YunaCyan.copy(alpha = 0.22f)),
                    )
                },
                modifier = Modifier.fillMaxWidth(),
            ) {
                tabs.forEachIndexed { index, (route, title) ->
                    Tab(
                        selected = index == selectedIndex,
                        onClick = { onSectionChange(route) },
                        selectedContentColor = YunaCyan,
                        unselectedContentColor = YunaTextDim,
                        text = { Text(title) },
                    )
                }
            }

            // Ichki bo'limning o'zi (SectionColumn) skrollanadi - shuning uchun
            // bu yerda qo'shimcha verticalScroll YO'Q (ichma-ich skroll ishlamaydi).
            Column(modifier = Modifier.fillMaxSize()) {
                when (section) {
                    Routes.SET_WALLPAPER -> WallpaperSection(viewModel, onPickImage)
                    Routes.SET_AI -> AiSection(viewModel)
                    Routes.SET_VOICE -> VoiceSection(viewModel, onRequestMic, onPickAudio)
                    Routes.SET_REMINDERS -> RemindersSection(viewModel, onRequestNotifications)
                    Routes.SET_PRIVACY -> PrivacySection(viewModel, onLockPreview)
                    Routes.SET_ABOUT -> AboutSection(viewModel, onSetHome)
                    else -> CharacterSection(viewModel)
                }
            }
        }
    }
}
