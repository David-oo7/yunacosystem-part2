package com.yuna.launcher.ui.apps

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.displayCutoutPadding
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Star
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.yuna.launcher.domain.model.AppInfo
import com.yuna.launcher.ui.YunaViewModel
import com.yuna.launcher.ui.home.AppIconImage
import com.yuna.launcher.ui.theme.HudGridOverlay
import com.yuna.launcher.ui.theme.YunaCyan
import com.yuna.launcher.ui.theme.YunaDeep
import com.yuna.launcher.ui.theme.YunaTextDim

/** Ong tomondan ochiladigan panelning egilgan qirrasi (J.A.R.V.I.S ko'rinishi). */
private val DrawerShape = RoundedCornerShape(
    topStart = 48.dp,
    bottomStart = 48.dp,
    topEnd = 0.dp,
    bottomEnd = 0.dp,
)

/**
 * Ilovalar paneli - ekran ONG tomonidan siljib ochiladigan yon drawer.
 * Uzoq bosish sevimlilarga qo'shadi/oladi; o'ngga tortib yoki skrim bosib
 * yopiladi (ortga tugmasi LauncherActivity'da allaqachon ushlanadi).
 *
 * Eski `ModalBottomSheet` versiyasidan farqi: kontent ham, animatsiya ham
 * bosh ekran ustida qatlam (overlay) sifatida chiziladi.
 */
@Composable
fun AppDrawerPanel(
    visible: Boolean,
    viewModel: YunaViewModel,
    onDismiss: () -> Unit,
) {
    val apps by viewModel.visibleApps.collectAsStateWithLifecycle()
    val query by viewModel.query.collectAsStateWithLifecycle()
    val favorites by viewModel.favorites.collectAsStateWithLifecycle()
    val favPackages = favorites.map { it.packageName }.toSet()

    Box(modifier = Modifier.fillMaxSize()) {
        // 1) Skrim - orqadagi bosh ekranni xiraydi, bosilsa panel yopiladi.
        AnimatedVisibility(
            visible = visible,
            enter = fadeIn(tween(180)),
            exit = fadeOut(tween(140)),
        ) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(Color.Black.copy(alpha = 0.55f))
                    .clickable(onClick = onDismiss),
            )
        }

        // 2) Panel - ongdan chapga siljib kiradi.
        AnimatedVisibility(
            visible = visible,
            enter = slideInHorizontally(tween(240)) { it } + fadeIn(tween(160)),
            exit = slideOutHorizontally(tween(200)) { it } + fadeOut(tween(120)),
            modifier = Modifier.align(Alignment.CenterEnd),
        ) {
            Column(
                modifier = Modifier
                    .fillMaxHeight()
                    .fillMaxWidth(0.84f)
                    .clip(DrawerShape)
                    .background(YunaDeep)
                    .border(1.dp, YunaCyan.copy(alpha = 0.32f), DrawerShape)
                    .pointerInput(Unit) {
                        // O'ngga tortish - panelni yopish (tabiiy "iterib yopish").
                        var total = 0f
                        detectHorizontalDragGestures(
                            onDragEnd = {
                                if (total > 110f) onDismiss()
                                total = 0f
                            },
                            onHorizontalDrag = { _, dx -> total += dx },
                        )
                    }
                    .statusBarsPadding()
                    .navigationBarsPadding()
                    .displayCutoutPadding()
                    .padding(horizontal = 14.dp, vertical = 8.dp),
            ) {
                DrawerHeader(query, viewModel, onDismiss)
                DrawerList(apps, query, favPackages, viewModel, onDismiss)
            }
        }
    }
}

/** Qidiruv + sarlavha + yopish tugmasi (HUD shapkasida). */
@Composable
private fun DrawerHeader(
    query: String,
    viewModel: YunaViewModel,
    onDismiss: () -> Unit,
) {
    Column(modifier = Modifier.fillMaxWidth()) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(
                modifier = Modifier
                    .size(width = 3.dp, height = 18.dp)
                    .background(YunaCyan),
            )
            Text(
                text = "ILOVALAR PANELI",
                style = MaterialTheme.typography.labelLarge,
                color = YunaCyan.copy(alpha = 0.9f),
                modifier = Modifier.padding(start = 8.dp),
            )
            Box(modifier = Modifier.weight(1f))
            IconButton(onClick = onDismiss) {
                Icon(Icons.Filled.Close, contentDescription = "Yopish", tint = YunaCyan)
            }
        }
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(1.dp)
                .background(YunaCyan.copy(alpha = 0.26f)),
        )
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 10.dp)) {
            Icon(
                Icons.Filled.Search,
                contentDescription = null,
                tint = YunaCyan.copy(alpha = 0.8f),
            )
            OutlinedTextField(
                value = query,
                onValueChange = viewModel::setQuery,
                modifier = Modifier
                    .weight(1f)
                    .padding(start = 8.dp),
                placeholder = { Text("Ilova qidirish") },
                singleLine = true,
            )
        }
    }
}

/** Ilovalar gridi + HUD panjarasi. */
@Composable
private fun DrawerList(
    apps: List<AppInfo>,
    query: String,
    favPackages: Set<String>,
    viewModel: YunaViewModel,
    onDismiss: () -> Unit,
) {
    Box(modifier = Modifier.fillMaxSize()) {
        HudGridOverlay(modifier = Modifier.fillMaxSize(), alpha = 0.035f)

        Column(modifier = Modifier.fillMaxSize()) {
            Text(
                text = if (apps.isEmpty()) {
                    if (query.isBlank()) {
                        "Ilova topilmadi (ruxsatlar cheklangan bo'lishi mumkin)"
                    } else {
                        "Natija yo'q"
                    }
                } else {
                    "${apps.size} ta ilova"
                },
                style = MaterialTheme.typography.bodySmall,
                color = YunaTextDim,
                modifier = Modifier.padding(vertical = 6.dp),
            )

            LazyVerticalGrid(
                columns = GridCells.Adaptive(minSize = 82.dp),
                modifier = Modifier.fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(10.dp),
                horizontalArrangement = Arrangement.spacedBy(6.dp, Alignment.CenterHorizontally),
                contentPadding = PaddingValues(bottom = 24.dp),
                userScrollEnabled = true,
            ) {
                items(apps, key = { "${it.packageName}/${it.activityName}" }) { app ->
                    DrawerItem(
                        app = app,
                        isFavorite = app.packageName in favPackages,
                        onClick = { viewModel.launch(app); onDismiss() },
                        onLongPress = { viewModel.toggleFavorite(app) },
                    )
                }
            }
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun DrawerItem(
    app: AppInfo,
    isFavorite: Boolean,
    onClick: () -> Unit,
    onLongPress: () -> Unit,
) {
    Box(contentAlignment = Alignment.TopEnd) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .combinedClickable(onClick = onClick, onLongClick = onLongPress)
                .padding(vertical = 6.dp, horizontal = 2.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            // Gologramma halqasi: sevimli ilovalar ikonasi sian rangida yoradi.
            val iconShape = RoundedCornerShape(16.dp)
            Box(
                modifier = Modifier
                    .clip(iconShape)
                    .then(
                        if (isFavorite) {
                            Modifier.border(1.dp, YunaCyan.copy(alpha = 0.45f), iconShape)
                        } else {
                            Modifier
                        }
                    )
                    .padding(3.dp),
            ) {
                AppIconImage(app, sizeDp = 52.dp)
            }
            Text(
                text = app.label,
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.onSurface,
                maxLines = 2,
                textAlign = TextAlign.Center,
                overflow = TextOverflow.Ellipsis,
            )
        }
        if (isFavorite) {
            Icon(
                imageVector = Icons.Filled.Star,
                contentDescription = "Sevimli",
                tint = MaterialTheme.colorScheme.primary,
                modifier = Modifier
                    .size(16.dp)
                    .padding(top = 2.dp, end = 2.dp),
            )
        }
    }
}
