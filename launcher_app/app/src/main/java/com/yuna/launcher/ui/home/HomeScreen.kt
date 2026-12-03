package com.yuna.launcher.ui.home

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.displayCutoutPadding
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Chat
import androidx.compose.material.icons.filled.Folder
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material.icons.filled.Mic
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.PhotoCamera
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.minimumInteractiveComponentSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.yuna.launcher.R
import com.yuna.launcher.character.YunaCharacterView
import com.yuna.launcher.domain.model.AppInfo
import com.yuna.launcher.domain.model.YunaState
import com.yuna.launcher.ui.YunaViewModel
import com.yuna.launcher.ui.theme.DrawablePainter
import com.yuna.launcher.ui.theme.HudGridOverlay
import com.yuna.launcher.ui.theme.HudQuickTile
import com.yuna.launcher.ui.theme.HudStatusChip
import com.yuna.launcher.ui.theme.LauncherBackground
import com.yuna.launcher.ui.theme.YunaCyan
import com.yuna.launcher.ui.theme.YunaGreen
import com.yuna.launcher.ui.theme.YunaRed
import com.yuna.launcher.ui.theme.YunaText
import com.yuna.launcher.ui.theme.YunaTextDim
import com.yuna.launcher.ui.theme.glassSurface
import com.yuna.launcher.ui.theme.homeBackdrop
import com.yuna.launcher.ui.theme.hudResponsiveScale
import com.yuna.launcher.ui.theme.rememberBatteryLevel
import kotlinx.coroutines.delay

/**
 * Bosh ekran (mockup rasm 3): yuqorida soat + salom va status chip'lari
 * (Laptop / Batareya / Tailscale), markazda "Qanday yordam beraman?" so'zi
 * ichida Yuna qahramoni doirasi, pastda 4 ta tez-amal plitasi
 * (Suhbat / Eslatma / Fayllar / Kamera) va buyruq kiritish satri + mik FAB.
 *
 * Eski og'ir arc-reactor/ark-raydon layout'i o'rniga toza, mockup'ga mos
 * vertikal struktura ishlatiladi. Barcha o'lchamlar ekran kengligiga qarab
 * [hudResponsiveScale] bilan moslashadi.
 */
@Composable
fun HomeScreen(
    viewModel: YunaViewModel,
    onOpenChat: () -> Unit,
    onOpenSettings: () -> Unit,
    onOpenAppSearch: () -> Unit,
    onOpenReminders: () -> Unit,
    onCamera: () -> Unit,
    onMic: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val settings by viewModel.settings.collectAsStateWithLifecycle()
    val state by viewModel.yunaState.collectAsStateWithLifecycle()
    val status by viewModel.statusText.collectAsStateWithLifecycle()

    var input by remember { mutableStateOf("") }
    val battery = rememberBatteryLevel()
    val scale = hudResponsiveScale

    Box(
        modifier = modifier
            .fillMaxSize()
            .homeBackdrop()
            .pointerInput(Unit) {
                var total = 0f
                detectVerticalDragGestures(
                    onDragEnd = {
                        if (total < -120f) viewModel.setDrawerOpen(true)
                        total = 0f
                    },
                    onVerticalDrag = { _, dy -> total += dy },
                )
            },
    ) {
        // Tanlangan fon (rasm/rang) bo'lsa backdrop ustiga chiziladi;
        // "system" bo'lsa backdrop'ning o'zi (to'q ko'k gradient) qoladi.
        LauncherBackground(settings)
        HudGridOverlay(modifier = Modifier.fillMaxSize(), alpha = 0.03f)

        Column(
            modifier = Modifier
                .fillMaxSize()
                .statusBarsPadding()
                .navigationBarsPadding()
                .displayCutoutPadding()
                .imePadding()
                .padding(horizontal = 20.dp),
            verticalArrangement = Arrangement.SpaceBetween,
        ) {
            HomeHeader(
                userName = settings.userName,
                hubEnabled = settings.hubEnabled,
                hubConfigured = settings.hubConfigured,
                batteryPercent = (battery * 100).toInt(),
                onDrawer = { viewModel.setDrawerOpen(true) },
                onSettings = onOpenSettings,
            )

            // Markaz: so'z chiqish pufakchasi + qahramon doirasi.
            CenterStage(
                state = state,
                characterScale = settings.characterScale,
                animationsEnabled = settings.animationsEnabled,
                scale = scale,
                modifier = Modifier.weight(1f),
            )

            Column {
                if (status.isNotBlank()) {
                    Text(
                        text = status,
                        style = MaterialTheme.typography.bodySmall,
                        color = YunaTextDim,
                        textAlign = TextAlign.Center,
                        maxLines = 2,
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(bottom = 8.dp),
                    )
                }
                QuickActions(
                    scale = scale,
                    onChat = onOpenChat,
                    onReminders = onOpenReminders,
                    onFiles = onOpenAppSearch,
                    onCamera = onCamera,
                )
                Spacer(modifier = Modifier.height(14.dp))
                CommandBar(
                    input = input,
                    onInputChange = { input = it },
                    listening = state == YunaState.LISTENING,
                    onSend = {
                        val text = input.trim()
                        if (text.isNotEmpty()) {
                            viewModel.send(text)
                            input = ""
                        }
                    },
                    onMic = onMic,
                )
                Spacer(modifier = Modifier.height(6.dp))
            }
        }
    }
}

// ---------------------------------------------------------------------------
//  Yuqori blok: soat + salom + status chip'lari + menyu/sozlamalar tugmalari
// ---------------------------------------------------------------------------

@Composable
private fun HomeHeader(
    userName: String,
    hubEnabled: Boolean,
    hubConfigured: Boolean,
    batteryPercent: Int,
    onDrawer: () -> Unit,
    onSettings: () -> Unit,
) {
    val now = rememberClock()
    // Soat - dekorativ katta element. dp -> sp o'girish orqali tizim shrift
    // masshtabi FAQAT BIR MARTA hisobga olinadi: avval `sp * fontScale`
    // ko'rinishida ikki marta qo'llanib, katta shrift sozlamasida soat
    // ekranga sig'may qolardi.
    val clockSize = with(LocalDensity.current) { (58f * hudResponsiveScale).dp.toSp() }
    Column(modifier = Modifier.fillMaxWidth().padding(top = 10.dp)) {
        Row(verticalAlignment = Alignment.Top) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = now.first,
                    fontSize = clockSize,
                    fontWeight = FontWeight.Light,
                    color = YunaText,
                    maxLines = 1,
                )
                Text(
                    text = buildString {
                        append(now.second)
                        if (userName.isNotBlank()) append(" · Salom, ").append(userName)
                    },
                    style = MaterialTheme.typography.bodyMedium,
                    color = YunaTextDim,
                )
            }
            // Menyu (drawer) va sozlamalar - HUD aylanma tugmalari. Test va
            // funksionallik uchun contentDescription'lar saqlangan.
            HeaderIconButton(
                icon = Icons.Filled.Menu,
                contentDescription = "Ilovalar paneli",
                onClick = onDrawer,
            )
            Spacer(modifier = Modifier.width(8.dp))
            HeaderIconButton(
                icon = Icons.Filled.Settings,
                contentDescription = "Sozlamalar",
                onClick = onSettings,
            )
        }
        Spacer(modifier = Modifier.height(14.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            // Hub chip'i faqat laptop ulanishi YOQILGAN bo'lsa ko'rinadi -
            // aks holda sozlanmagan launcher'da ham "ulangan" degan yolg'on
            // holat ko'rsatib turardi.
            if (hubEnabled) {
                HudStatusChip(
                    text = if (hubConfigured) "Laptop ulangan" else "Laptop sozlanmagan",
                    dotColor = if (hubConfigured) YunaGreen else YunaRed,
                )
            }
            HudStatusChip(text = "Batareya $batteryPercent%")
        }
    }
}

@Composable
private fun HeaderIconButton(
    icon: androidx.compose.ui.graphics.vector.ImageVector,
    contentDescription: String,
    onClick: () -> Unit,
) {
    Box(
        modifier = Modifier
            .size(44.dp)
            .minimumInteractiveComponentSize()
            .clip(CircleShape)
            .background(YunaCyan.copy(alpha = 0.07f))
            .border(1.dp, YunaCyan.copy(alpha = 0.28f), CircleShape)
            .clickable(onClick = onClick)
            .testTag("home_$contentDescription"),
        contentAlignment = Alignment.Center,
    ) {
        Icon(icon, contentDescription = contentDescription, tint = YunaCyan, modifier = Modifier.size(20.dp))
    }
}

/** Har 15 soniyada yangilanadigan soat (HH:mm + o'zbekcha sana). */
@Composable
private fun rememberClock(): Pair<String, String> {
    val holder = remember { mutableStateOf(clockText()) }
    LaunchedEffect(Unit) {
        while (true) {
            holder.value = clockText()
            delay(15_000L - System.currentTimeMillis() % 15_000L)
        }
    }
    return holder.value
}

private val UZ_WEEKDAYS = listOf(
    "Yakshanba", "Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba",
)
private val UZ_MONTHS = listOf(
    "yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust",
    "sentabr", "oktabr", "noyabr", "dekabr",
)

private fun clockText(): Pair<String, String> {
    val cal = java.util.Calendar.getInstance()
    val time = java.text.SimpleDateFormat("HH:mm", java.util.Locale.getDefault())
        .format(cal.time)
    val date = "${UZ_WEEKDAYS[cal.get(java.util.Calendar.DAY_OF_WEEK) - 1]}, " +
        "${cal.get(java.util.Calendar.DAY_OF_MONTH)}-${UZ_MONTHS[cal.get(java.util.Calendar.MONTH)]}"
    return time to date
}

// ---------------------------------------------------------------------------
//  Markaz: so'z pufakchasi + qahramon doirasi
// ---------------------------------------------------------------------------

@Composable
private fun CenterStage(
    state: YunaState,
    characterScale: Float,
    animationsEnabled: Boolean,
    scale: Float,
    modifier: Modifier = Modifier,
) {
    Box(modifier = modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy((22f * scale).dp),
        ) {
            // So'z chiqish pufakchasi.
            Box(
                modifier = Modifier
                    .clip(RoundedCornerShape(22.dp))
                    .background(YunaCyan.copy(alpha = 0.06f))
                    .border(1.dp, YunaCyan.copy(alpha = 0.24f), RoundedCornerShape(22.dp))
                    .padding(horizontal = 22.dp, vertical = 12.dp),
            ) {
                Text(
                    text = "Qanday yordam beraman?",
                    style = MaterialTheme.typography.titleMedium,
                    color = YunaText,
                )
            }
            // Qahramon doirasi: radial nur + sian halqa + ichida Yuna.
            val circle = (230f * scale).dp
            Box(
                modifier = Modifier.size(circle),
                contentAlignment = Alignment.Center,
            ) {
                Canvas(modifier = Modifier.fillMaxSize()) {
                    val r = minOf(size.width, size.height) / 2f
                    drawCircle(
                        brush = Brush.radialGradient(
                            colors = listOf(
                                YunaCyan.copy(alpha = 0.16f),
                                Color.Transparent,
                            ),
                            center = Offset(size.width / 2f, size.height / 2f),
                            radius = r,
                        ),
                        radius = r,
                    )
                }
                Box(
                    modifier = Modifier
                        .fillMaxSize()
                        .clip(CircleShape)
                        .background(YunaCyan.copy(alpha = 0.04f))
                        .border(1.5.dp, YunaCyan.copy(alpha = 0.7f), CircleShape),
                    contentAlignment = Alignment.Center,
                ) {
                    YunaCharacterView(
                        state = state,
                        scale = characterScale,
                        animationsEnabled = animationsEnabled,
                        modifier = Modifier.size((circle * 0.82f)),
                    )
                }
            }
        }
    }
}

// ---------------------------------------------------------------------------
//  Tez-amal plitalari: Suhbat / Eslatma / Fayllar / Kamera
// ---------------------------------------------------------------------------

@Composable
private fun QuickActions(
    scale: Float,
    onChat: () -> Unit,
    onReminders: () -> Unit,
    onFiles: () -> Unit,
    onCamera: () -> Unit,
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        HudQuickTile(label = "Suhbat", onClick = onChat, modifier = Modifier.testTag("home_chat")) {
            Icon(Icons.Filled.Chat, contentDescription = "Suhbat", tint = YunaCyan, modifier = Modifier.size(26.dp))
        }
        HudQuickTile(label = "Eslatma", onClick = onReminders) {
            Icon(Icons.Filled.Notifications, contentDescription = "Eslatma", tint = YunaCyan, modifier = Modifier.size(26.dp))
        }
        HudQuickTile(label = "Fayllar", onClick = onFiles) {
            Icon(Icons.Filled.Folder, contentDescription = "Fayllar", tint = YunaCyan, modifier = Modifier.size(26.dp))
        }
        HudQuickTile(label = "Kamera", onClick = onCamera) {
            Icon(Icons.Filled.PhotoCamera, contentDescription = "Kamera", tint = YunaCyan, modifier = Modifier.size(26.dp))
        }
    }
}

// ---------------------------------------------------------------------------
//  Buyruq kiritish satri + mikrofon FAB
// ---------------------------------------------------------------------------

@Composable
private fun CommandBar(
    input: String,
    onInputChange: (String) -> Unit,
    listening: Boolean,
    onSend: () -> Unit,
    onMic: () -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .heightIn(min = 56.dp)
            .glassSurface(corner = 28, alpha = 0.30f)
            .padding(start = 18.dp, end = 6.dp, top = 4.dp, bottom = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(modifier = Modifier.weight(1f), contentAlignment = Alignment.CenterStart) {
            if (input.isEmpty()) {
                Text("Yunaga buyruq yozing...", style = MaterialTheme.typography.bodyLarge, color = YunaTextDim)
            }
            androidx.compose.foundation.text.BasicTextField(
                value = input,
                onValueChange = onInputChange,
                singleLine = true,
                textStyle = MaterialTheme.typography.bodyLarge.copy(color = YunaText),
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                keyboardActions = KeyboardActions(onSend = { onSend() }),
                modifier = Modifier.fillMaxWidth(),
            )
        }
        // Mik FAB - to'liq sian doira.
        Box(
            modifier = Modifier
                .size(48.dp)
                .clip(CircleShape)
                .background(YunaCyan)
                .clickable(onClick = onMic)
                .testTag("home_mic"),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                painter = painterResource(if (listening) R.drawable.ic_mic_off else R.drawable.ic_mic),
                contentDescription = "Mikrofon",
                tint = Color(0xFF052029),
                modifier = Modifier.size(24.dp),
            )
        }
    }
}

/**
 * Ilova ikonasi: PackageManager drawable yoki harfli placeholder.
 * [com.yuna.launcher.ui.apps.AppDrawerPanel] ham shu funksiyani ishlatadi.
 */
@Composable
fun AppIconImage(app: AppInfo, sizeDp: Dp = 48.dp) {
    val drawable = app.icon
    if (drawable != null) {
        androidx.compose.foundation.Image(
            painter = DrawablePainter(drawable.mutate()),
            contentDescription = app.label,
            modifier = Modifier.size(sizeDp),
            contentScale = ContentScale.Fit,
        )
    } else {
        Box(
            modifier = Modifier
                .size(sizeDp)
                .clip(CircleShape)
                .background(YunaCyan.copy(alpha = 0.22f)),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                text = app.label.take(1).uppercase(),
                color = MaterialTheme.colorScheme.onSurface,
                fontWeight = FontWeight.Bold,
                fontSize = with(LocalDensity.current) { (sizeDp / 2).toSp() },
            )
        }
    }
}
