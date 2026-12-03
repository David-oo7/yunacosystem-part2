package com.yuna.launcher.ui.chat

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Headset
import androidx.compose.material.icons.filled.Send
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.yuna.launcher.R
import com.yuna.launcher.assistant.RequestMode
import com.yuna.launcher.character.YunaCharacterView
import com.yuna.launcher.domain.model.ChatMessage
import com.yuna.launcher.domain.model.MessageRole
import com.yuna.launcher.domain.model.ReplySource
import com.yuna.launcher.domain.model.YunaState
import com.yuna.launcher.ui.YunaViewModel
import com.yuna.launcher.voice.AuthPrompt
import com.yuna.launcher.voice.SpeakerSession
import com.yuna.launcher.ui.theme.HudSectionHeader
import com.yuna.launcher.ui.theme.YunaCyan
import com.yuna.launcher.ui.theme.YunaRed
import com.yuna.launcher.ui.theme.YunaTextDim
import com.yuna.launcher.ui.theme.glassSurface
import com.yuna.launcher.ui.theme.hudGrid

/**
 * Suhbat ekrani: tarix + kiritish maydoni + ovoz tugmasi + onlayn/oflayn tanlash.
 */
@Composable
fun ChatScreen(
    viewModel: YunaViewModel,
    onBack: () -> Unit,
    onNeedMicPermission: () -> Unit,
) {
    val messages by viewModel.messages.collectAsStateWithLifecycle()
    val busy by viewModel.busy.collectAsStateWithLifecycle()
    val state by viewModel.yunaState.collectAsStateWithLifecycle()
    val partial by viewModel.partialTranscript.collectAsStateWithLifecycle()
    val settings by viewModel.settings.collectAsStateWithLifecycle()
    val handsFree by viewModel.handsFreeActive.collectAsStateWithLifecycle()

    // Ekrandan chiqilganda qo'lsiz suhbat halqasini to'xtatamiz (mikrofon
    // band bo'lib qolmasligi uchun).
    DisposableEffect(Unit) {
        onDispose { viewModel.stopHandsFree() }
    }

    var input by remember { mutableStateOf("") }
    var mode by remember { mutableStateOf(RequestMode.AUTO) }
    val listState = rememberLazyListState()

    LaunchedEffect(messages.size, partial) {
        if (messages.isNotEmpty()) listState.animateScrollToItem(messages.size - 1)
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.background.copy(alpha = 0.92f))
            // Nozik HUD panjari - qo'shimcha o'ramsiz, layout o'zgarmaydi.
            .hudGrid(alpha = 0.035f)
            .statusBarsPadding()
            .navigationBarsPadding()
            .imePadding(),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 4.dp, vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onBack) {
                Icon(Icons.Filled.ArrowBack, contentDescription = "Orqaga", tint = YunaCyan)
            }
            Text(
                "Yuna suhbati",
                fontWeight = FontWeight.SemiBold,
                fontSize = 18.sp,
                color = YunaCyan,
            )
            Box(modifier = Modifier.weight(1f))
            if (handsFree) {
                // Qo'lsiz suhbat halqasi faol - qizil HUD belgisi.
                Text(
                    text = "QO'LSIZ",
                    style = MaterialTheme.typography.labelSmall,
                    color = YunaRed,
                    modifier = Modifier.padding(end = 6.dp),
                )
            }
            IconButton(onClick = viewModel::clearChat) {
                Icon(Icons.Filled.Delete, contentDescription = "Tarixni tozalash")
            }
        }
        // HUD bo'lgich chiziq.
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(1.dp)
                .background(YunaCyan.copy(alpha = 0.22f)),
        )
        HudSectionHeader("Suhbat jurnali")

        Row(
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            modifier = Modifier.padding(start = 12.dp, end = 12.dp, top = 6.dp, bottom = 10.dp),
        ) {
            FilterChip(
                selected = mode == RequestMode.AUTO,
                onClick = { mode = RequestMode.AUTO },
                label = { Text("Avto") },
            )
            FilterChip(
                selected = mode == RequestMode.FORCE_ONLINE,
                onClick = { mode = RequestMode.FORCE_ONLINE },
                label = { Text("Onlayn AI") },
            )
            FilterChip(
                selected = mode == RequestMode.FORCE_OFFLINE,
                onClick = { mode = RequestMode.FORCE_OFFLINE },
                label = { Text("Oflayn") },
            )
        }

        LazyColumn(
            state = listState,
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth()
                .padding(horizontal = 12.dp),
            contentPadding = PaddingValues(vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (messages.isEmpty()) {
                item {
                    Column(horizontalAlignment = Alignment.CenterHorizontally, modifier = Modifier.fillMaxWidth()) {
                        YunaCharacterView(
                            state = state,
                            scale = settings.characterScale * 0.7f,
                            animationsEnabled = settings.animationsEnabled,
                            modifier = Modifier.size(150.dp),
                        )
                        Text(
                            text = "Salom! Men Yuna. Ilovalarni ochish, soatni bilish yoki\n" +
                                "oddiy savollar bo'yicha yordam bera olaman.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = YunaTextDim,
                            textAlign = TextAlign.Center,
                            modifier = Modifier.padding(top = 8.dp, start = 20.dp, end = 20.dp),
                        )
                    }
                }
            }
            items(messages, key = { it.id }) { msg -> MessageBubble(msg) }
            if (busy) {
                item {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                        Text("  O'ylayapman...", color = YunaTextDim, style = MaterialTheme.typography.bodySmall)
                    }
                }
            }
        }

        if (partial.isNotBlank()) {
            Text(
                text = "Eshitilyapti: $partial",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.secondary,
                modifier = Modifier.padding(horizontal = 16.dp),
            )
        }

        Row(
            modifier = Modifier
                .fillMaxWidth()
                .glassSurface(corner = 24, alpha = 0.28f)
                .padding(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            OutlinedTextField(
                value = input,
                onValueChange = { input = it },
                modifier = Modifier.weight(1f),
                placeholder = { Text("Yuna'ga yozing...") },
                maxLines = 4,
                shape = RoundedCornerShape(18.dp),
            )
            IconButton(onClick = {
                if (viewModel.voiceStatus().micPermissionGranted) viewModel.listenOnce() else onNeedMicPermission()
            }) {
                Icon(
                    painter = painterResource(
                        if (state == YunaState.LISTENING) R.drawable.ic_mic_off else R.drawable.ic_mic
                    ),
                    contentDescription = "Mikrofon",
                    tint = if (state == YunaState.LISTENING) Color(0xFFFF5C7A)
                    else MaterialTheme.colorScheme.onSurface,
                )
            }
            // Qo'lsiz ovozli suhbat: bosilganda eshitish => ovozli javob =>
            // qayta eshitish halqasi boshlanadi (ekran yoniq bo'lsa ham).
            IconButton(onClick = {
                if (viewModel.voiceStatus().micPermissionGranted) viewModel.toggleHandsFree()
                else onNeedMicPermission()
            }) {
                Icon(
                    Icons.Filled.Headset,
                    contentDescription = "Qo'lsiz suhbat",
                    tint = if (handsFree) Color(0xFF35C46A)
                    else MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            IconButton(
                // Bo'sh xabar yuborilmaydi - tugma ham o'chiq holda ko'rinadi.
                enabled = input.isNotBlank(),
                onClick = {
                    // Matn terish - qurilma foydalanuvchi qo'lida, shuning uchun
                    // ovoz gate'i bu yo'lda qo'llanilmaydi (to'g'ridan-to'g'ri send).
                    val text = input.trim()
                    if (text.isNotEmpty()) {
                        viewModel.send(text, mode)
                        input = ""
                    }
                },
            ) {
                Icon(
                    Icons.Filled.Send,
                    contentDescription = "Yuborish",
                    tint = if (input.isNotBlank()) MaterialTheme.colorScheme.primary
                    else MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}


@Composable
private fun MessageBubble(msg: ChatMessage) {
    val fromUser = msg.role == MessageRole.USER
    // HUD bubble: foydalanuvchi - sian konteyner, Yuna - metall panel;
    // ikkalasi ham yorug'lik (glow) chegarasi bilan chiziladi.
    val accent = if (fromUser) YunaCyan else YunaRed
    val shape = RoundedCornerShape(
        topStart = 18.dp,
        topEnd = if (fromUser) 4.dp else 18.dp,
        bottomStart = if (fromUser) 18.dp else 4.dp,
        bottomEnd = 18.dp,
    )
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = if (fromUser) Arrangement.End else Arrangement.Start,
    ) {
        Surface(
            color = if (fromUser) MaterialTheme.colorScheme.primaryContainer
            else MaterialTheme.colorScheme.surfaceVariant,
            shape = shape,
            modifier = Modifier
                .widthIn(max = 340.dp)
                .clip(shape)
                .border(width = 1.dp, color = accent.copy(alpha = 0.38f), shape = shape),
        ) {
            Column(modifier = Modifier.padding(12.dp)) {
                Text(msg.text, style = MaterialTheme.typography.bodyMedium)
                if (!fromUser) {
                    Text(
                        text = sourceLabel(msg),
                        style = MaterialTheme.typography.labelSmall,
                        color = accent.copy(alpha = 0.85f),
                        modifier = Modifier.padding(top = 4.dp),
                    )
                }
            }
        }
    }
}

private fun sourceLabel(msg: ChatMessage): String = when (msg.source) {
    ReplySource.ONLINE -> "Onlayn AI"
    ReplySource.OFFLINE -> "Oflayn qoida"
    ReplySource.COMMAND -> "Buyruq bajarildi"
    ReplySource.ERROR -> "Xatolik"
    ReplySource.HUB -> "Laptop (Tailscale)"
}
