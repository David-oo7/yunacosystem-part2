package com.yuna.launcher.launcher

import android.Manifest
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.view.KeyEvent
import android.view.WindowManager
import androidx.annotation.VisibleForTesting
import androidx.activity.OnBackPressedCallback
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.compose.foundation.layout.Box
import androidx.core.content.ContextCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import com.yuna.launcher.assistant.YunaEffect
import com.yuna.launcher.di.AppGraph
import com.yuna.launcher.domain.model.YunaState
import com.yuna.launcher.ui.Routes
import com.yuna.launcher.ui.YunaViewModel
import com.yuna.launcher.ui.apps.AppDrawerPanel
import com.yuna.launcher.ui.chat.ChatScreen
import com.yuna.launcher.ui.home.HomeScreen
import com.yuna.launcher.ui.lock.LockScreen
import com.yuna.launcher.ui.onboarding.OnboardingScreen
import com.yuna.launcher.ui.settings.SettingsScreen
import com.yuna.launcher.ui.settings.SettingsViewModel
import com.yuna.launcher.ui.voice.VoiceAssistantOverlay
import com.yuna.launcher.ui.theme.YunaTheme
import com.yuna.launcher.voice.AuthPrompt
import com.yuna.launcher.voice.HeadsetMicKeys

/**
 * Haqiqiy HOME launcher oynasi.
 *  - edge-to-edge (Android 16): status/nav panel ostidan o'tadi, har bir ekran
 *    inset padding bilan ishlaydi;
 *  - orqaga tugma bosh ekranda hechnima qilmaydi (launcher xususiyati);
 *  - navigatsiya holati NavHost'da saqlanadi (jarayon qayta tiklanadi);
 *  - HOME bilan qayta kirilganda bosh ekranga qaytiladi (onNewIntent).
 */
class LauncherActivity : AppCompatActivity() {

    private lateinit var graph: AppGraph
    private lateinit var vm: YunaViewModel
    private lateinit var settingsVm: SettingsViewModel

    private var navController: NavHostController? = null

    private val micPermission = registerForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { granted ->
        if (granted) vm.listenOnce()
        else vm.notice("Mikrofon ruxsati berilmadi - ovozli buyruq ishlamaydi")
    }

    private val notificationsPermission = registerForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { /* holat Eslatmalar bo'limi qayta ochilganda yana o'qiladi */ }

    // "Rasmga olib tushuntir": kamera ruxsati (grant'dan keyin foydalanuvchi
    // so'rovni qayta aytadi - yordamchi kadrdan vision so'rovini yuboradi).
    private val cameraPermission = registerForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { granted ->
        if (!granted) vm.notice("Kamera ruxsati berilmadi - rasmga olib bo'lmadi")
    }

    private val pickImage = registerForActivityResult(
        ActivityResultContracts.OpenDocument(),
    ) { uri ->
        if (uri != null) settingsVm.applyPickedWallpaper(uri, asSystemWallpaper = false)
    }

    // "Namunani saqlash (fayldan)": .wav/.ogg/.mp3 tanlash - profilga qo'shiladi.
    private val pickVoiceFile = registerForActivityResult(
        ActivityResultContracts.OpenDocument(),
    ) { uri ->
        if (uri != null) settingsVm.importProfileFromFile(uri)
    }

    private val homeRole = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult(),
    ) { /* natijani ekranni qayta ko'rsatganda tekshiramiz */ }

    // Quvvat tugmasi bilan ekran o'chganda qulf QAYTA talab qilinadi:
    // launcher jarayoni tirik qoladi, shuning uchun startDestination o'zi
    // qayta ishlamaydi - flag'ni saqlab, onStart'da LOCK ekraniga o'tamiz.
    private var requireLockOnResume = false

    // Qulf ochilganmi: false bo'lganda HOME/chiqish amallari LOCK'dan
    // o'tkazmaydi (bypass yuqori - faqat yuz yoki PIN bilan ochiladi).
    private var authenticated = false

    private val screenOffReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            if (intent?.action == Intent.ACTION_SCREEN_OFF && vm.lockEnabled()) {
                requireLockOnResume = true
                authenticated = false
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        graph = (application as YunaApplication).graph
        vm = ViewModelProvider(this, YunaViewModel.factory(graph))[YunaViewModel::class.java]
        settingsVm = ViewModelProvider(this, SettingsViewModel.factory(graph))[SettingsViewModel::class.java]
        // Qulf sozlangan bo'lsa - ochilmagan holatda boshlaymiz.
        authenticated = !vm.lockEnabled()

        enableEdgeToEdge()
        applyCutoutMode()
        // To'liq ekran: status/navigatsiya panellari yashiriladi, launcher
        // butun 1224x2720 oynani egallaydi.
        applyImmersiveFullscreen()

        setContent { LauncherContent() }

        // Tizim ekrani o'chishi haqidagi xabar (faqat system broadcast).
        ContextCompat.registerReceiver(
            this,
            screenOffReceiver,
            IntentFilter(Intent.ACTION_SCREEN_OFF),
            ContextCompat.RECEIVER_NOT_EXPORTED,
        )

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                // Ilovalar paneli ochiq bo'lsa - avval uni yopamiz.
                if (vm.drawerOpen.value) {
                    vm.setDrawerOpen(false)
                    return
                }
                val controller = navController ?: return
                val route = controller.currentDestination?.route
                // Bosh ekranda/qulfda orqaga bosish launcher'dan chiqmaydi.
                if (route == Routes.HOME || route == Routes.ONBOARDING || route == Routes.LOCK) return
                controller.popBackStack()
            }
        })
    }

    @Composable
    private fun LauncherContent() {
        val controller = rememberNavController().also { navController = it }
        val settings by vm.settings.collectAsStateWithLifecycle()
        val drawerOpen by vm.drawerOpen.collectAsStateWithLifecycle()
        val yunaState by vm.yunaState.collectAsStateWithLifecycle()
        val pendingVoice by vm.pendingVoiceConfirm.collectAsStateWithLifecycle()
        val partial by vm.partialTranscript.collectAsStateWithLifecycle()
        val snackbar = remember { SnackbarHostState() }

        LaunchedEffect(controller) {
            vm.effects.collect { applyEffect(it, controller) }
        }
        LaunchedEffect(snackbar) {
            vm.notices.collect { message -> if (message.isNotBlank()) snackbar.showSnackbar(message) }
        }
        LaunchedEffect(snackbar) {
            settingsVm.messages.collect { message -> if (message.isNotBlank()) snackbar.showSnackbar(message) }
        }
        // Uyg'otish so'zi amallarining javob xabarlari (yozish/yoqish/o'chirish).
        LaunchedEffect(snackbar) {
            settingsVm.wakeMessages.collect { message -> if (message.isNotBlank()) snackbar.showSnackbar(message) }
        }
        // "Yuna" uyg'otish so'zi topildi - suhbatni ochib mikrofonni bosamiz.
        // UNCERTAIN (shubhali zona) bo'lsa xabar ham qilinadi: qayta tekshiruv
        // talab qilinadi, xavfli amallar esa tasdiqsiz bajarilmaydi.
        LaunchedEffect(controller) {
            com.yuna.launcher.voice.WakeBus.events.collect { decision ->
                if (controller.currentDestination?.route != Routes.CHAT) {
                    controller.navigate(Routes.CHAT)
                }
                if (decision.level == com.yuna.launcher.voice.MatchLevel.UNCERTAIN) {
                    vm.notice(
                        "Ovoz shubhali mos keldi - qayta tekshirilmoqda, " +
                            "xavfli amallar tasdiqsiz bajarilmaydi",
                    )
                }
                vm.listenOnce(fromWake = true)
            }
        }

        YunaTheme {
            Surface(modifier = Modifier.fillMaxSize(), color = Color.Transparent) {
                Scaffold(
                    modifier = Modifier.fillMaxSize(),
                    containerColor = Color.Transparent,
                ) { inner ->
                    // Xabarlar tepada ko'rsatiladi: klaviatura/panel pastni
                    // qoplaydi va foydalanuvchi javobni ko'ra olmas edi.
                    Box(modifier = Modifier.fillMaxSize()) {
                        NavHost(
                            navController = controller,
                            startDestination = when {
                                !settings.onboardingDone -> Routes.ONBOARDING
                                vm.lockEnabled() -> Routes.LOCK
                                else -> Routes.HOME
                            },
                            modifier = Modifier.fillMaxSize(),
                        ) {
                            composable(Routes.ONBOARDING) {
                                OnboardingScreen(
                                    onFinish = { name -> finishOnboarding(name, controller) },
                                    onRequestHomeRole = { requestHomeRole() },
                                    isHomeDefault = { graph.homeRoleHelper.isHomeDefault() },
                                    onSkip = { finishOnboarding("", controller) },
                                )
                            }

                            composable(Routes.LOCK) {
                                LockScreen(
                                    verifyPin = vm::verifyLockPin,
                                    onUnlocked = {
                                        authenticated = true
                                        controller.navigate(Routes.HOME) {
                                            // Toza bosh ekran: qulf ostidagi
                                            // eski CHAT/SETTINGS qatlamlari ham
                                            // tozalanadi (qayta ochilganda faqat
                                            // HOME ko'rinsin).
                                            popUpTo(controller.graph.startDestinationId) {
                                                inclusive = true
                                            }
                                            launchSingleTop = true
                                        }
                                    },
                                    onVoice = {
                                        // Ovoz bilan ochish hali ishlamaydi - CHAT'ga
                                        // o'tish qulfni aylanib o'tish yo'li edi.
                                        vm.notice(
                                            "Ovoz bilan ochish hozircha ishlamaydi - " +
                                                "yuz ko'rsating yoki PIN kiriting",
                                        )
                                    },
                                    // Yuz skani - telefonning o'z yuz-ochish oynasi:
                                    faceAvailable = AuthPrompt.hasBiometric(this@LauncherActivity),
                                    onFaceScan = { onResult ->
                                        AuthPrompt.authenticateBiometric(
                                            this@LauncherActivity,
                                            "Yuz bilan ochish",
                                            "Telefoningiz yuz qulfini ishlating",
                                            "PIN kod",
                                        ) { ok -> onResult(ok) }
                                    },
                                )
                            }

                            composable(Routes.HOME) {
                                // Drawer endi alohida oyna (sheet) emas - bosh
                                // ekran ustidagi qatlam. Shuning uchun ikkalasi
                                // bitta Box ichida chiziladi va panel ochilish/
                                // yopilish animatsiyasini to'liq o'ynaydi.
                                Box(modifier = Modifier.fillMaxSize()) {
                                    HomeScreen(
                                        viewModel = vm,
                                        modifier = Modifier.padding(inner),
                                        onOpenChat = { controller.navigate(Routes.CHAT) },
                                        onOpenSettings = { controller.navigate(Routes.SETTINGS) },
                                        onOpenAppSearch = { vm.setDrawerOpen(true) },
                                        onOpenReminders = { vm.openSettingsTab(Routes.SET_REMINDERS) },
                                        onCamera = { requestCamera() },
                                        onMic = { requestMic() },
                                    )
                                    AppDrawerPanel(
                                        visible = drawerOpen,
                                        viewModel = vm,
                                        onDismiss = { vm.setDrawerOpen(false) },
                                    )
                                }
                            }

                            composable(Routes.CHAT) {
                                ChatScreen(
                                    viewModel = vm,
                                    onBack = { controller.popBackStack() },
                                    onNeedMicPermission = { requestMic() },
                                )
                            }

                            composable(Routes.SETTINGS) {
                                SettingsHost(controller)
                            }
                        }
                        // Tepadagi xabar qatlami (oldi pastda edi, ko'rinmasdi).
                        SnackbarHost(
                            hostState = snackbar,
                            modifier = Modifier
                                .align(Alignment.TopCenter)
                                .statusBarsPadding()
                                .padding(horizontal = 12.dp, vertical = 6.dp),
                        )

                        // Ovozli yordamchi to'liq ekrani (mockup rasm 1):
                        // mikrofon ochiq bo'lganda yoki xavfli amal tasdiq
                        // kutayotganda butun interfeys ustidan chiziladi.
                        VoiceAssistantOverlay(
                            visible = pendingVoice != null || yunaState == YunaState.LISTENING,
                            listening = yunaState == YunaState.LISTENING,
                            transcript = partial,
                            pendingConfirm = pendingVoice,
                            animationsEnabled = settings.animationsEnabled,
                            onConfirm = {
                                if (AuthPrompt.isAvailable(this@LauncherActivity)) {
                                    AuthPrompt.authenticate(
                                        this@LauncherActivity,
                                        "Xavfli amalni tasdiqlash",
                                        "Biometrik yoki telefon PIN'ingizni kiriting",
                                    ) { ok ->
                                        if (ok) vm.confirmPendingVoice() else vm.cancelPendingVoice()
                                    }
                                } else {
                                    vm.confirmPendingVoice()
                                }
                            },
                            onCancel = { vm.cancelPendingVoice() },
                        )
                    }
                }
            }
        }
    }

    /** Sozlama bo'limlari (7 tab) - tanlangan bo'lim holati saqlanadi. */
    @Composable
    private fun SettingsHost(controller: NavHostController) {
        var section by rememberSaveable { mutableStateOf(Routes.SET_CHARACTER) }
        // Tez-amal plitalari (masalan "Eslatma") sozlamani muayyan bo'limda
        // ochadi: pendingSettingsTab kelgach bo'limni almashtiramiz va tozalaymiz.
        val pendingTab by vm.pendingSettingsTab.collectAsStateWithLifecycle()
        LaunchedEffect(pendingTab) {
            pendingTab?.let {
                section = it
                vm.consumeSettingsTab()
            }
        }
        SettingsScreen(
            viewModel = settingsVm,
            section = section,
            onSectionChange = { section = it },
            onBack = { controller.popBackStack() },
            onPickImage = { pickImage.launch(arrayOf("image/*")) },
            // Filtr YO'q (bo'sh massiv): ba'zi MediaStore'larda .ogg fayl
            // "application/ogg" deb belgilanadi - audio/* filtri uni yashirardi.
            onPickAudio = { pickVoiceFile.launch(arrayOf()) },
            onRequestMic = { requestMic() },
            onRequestNotifications = { requestNotifications() },
            onSetHome = { requestHomeRole() },
        )
    }

    private fun finishOnboarding(name: String, controller: NavHostController) {
        settingsVm.completeOnboarding(name)
        controller.navigate(Routes.HOME) {
            popUpTo(Routes.ONBOARDING) { inclusive = true }
        }
    }

    private fun applyEffect(effect: YunaEffect, controller: NavHostController) {
        when (effect) {
            YunaEffect.ShowAppDrawer -> vm.setDrawerOpen(true)
            YunaEffect.OpenYunaSettings -> controller.navigate(Routes.SETTINGS)
            YunaEffect.OpenHomeChooser -> requestHomeRole()
            YunaEffect.RequestMicPermission -> micPermission.launch(Manifest.permission.RECORD_AUDIO)
            YunaEffect.RequestCameraPermission -> cameraPermission.launch(Manifest.permission.CAMERA)
            is YunaEffect.Toast -> vm.notice(effect.message)
        }
    }

    private fun requestMic() {
        val granted = checkSelfPermission(Manifest.permission.RECORD_AUDIO) ==
            PackageManager.PERMISSION_GRANTED
        if (granted) vm.listenOnce() else micPermission.launch(Manifest.permission.RECORD_AUDIO)
    }

    /** Kamera ruxsatini so'raydi (grant bo'lsa foydalanuvchi so'rovni qayta aytadi). */
    private fun requestCamera() {
        val granted = checkSelfPermission(Manifest.permission.CAMERA) ==
            PackageManager.PERMISSION_GRANTED
        if (!granted) cameraPermission.launch(Manifest.permission.CAMERA)
    }

    /** Eslatmalar bildirishnomalari uchun ruxsat (Android 13+; undan oldin sozlamaga). */
    private fun requestNotifications() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            notificationsPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
        } else {
            runCatching {
                startActivity(
                    Intent(android.provider.Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                        .putExtra(
                            android.provider.Settings.EXTRA_APP_PACKAGE,
                            packageName,
                        ),
                )
            }
        }
    }

    private fun requestHomeRole() {
        val intent = graph.homeRoleHelper.requestHomeIntent()
        if (intent != null) {
            runCatching { homeRole.launch(intent) }.onFailure { graph.appLauncher.openHomeSettings() }
        } else {
            graph.appLauncher.openHomeSettings()
        }
    }

    /**
     * Immersive to'liq ekran: status va navigatsiya panellari yashiriladi.
     * Foydalanuvchi ekran chetidan sursa - panellar vaqtincha ko'rinadi
     * (BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE) va avtomatik yana yashiriladi.
     */
    private fun applyImmersiveFullscreen() {
        WindowCompat.setDecorFitsSystemWindows(window, false)
        val controller = WindowInsetsControllerCompat(window, window.decorView)
        controller.systemBarsBehavior =
            WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        controller.hide(WindowInsetsCompat.Type.systemBars())
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        // Boshqa ilovadan/dialogdan qaytganda panellar yana chiqib ketmasin.
        if (hasFocus) applyImmersiveFullscreen()
    }

    /** Android 16: kontent cutout (bolta) hududiga ham kira oladi. */
    private fun applyCutoutMode() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            window.attributes = window.attributes.apply {
                layoutInDisplayCutoutMode =
                    WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
            }
        }
    }

    /**
     * HOME qayta bosilganda (singleTask -> onNewIntent) doim BOSH EKRANDAN
     * ko'rsatamiz: sozlama yoki suhbat ichida qolib ketmaysiz. Buni qurilma
     * sinovida topdik - Home'ga qaytish oldingi ichki ekranda qaytarar edi.
     */
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        returnToHomeScreen()
    }

    /**
     * Ichki ekranlarni (sozlama/suhbat) yopib, bosh ekrandan qaytaradi.
     * Alohida funksiya: qurilma testida HOME intent'ini haqiqatan yuborish
     * tizim launcher'ni qayta ishga tushirgani uchun bu logika bevosita
     * tekshiriladi.
     */
    @VisibleForTesting
    fun returnToHomeScreen() {
        vm.setDrawerOpen(false)
        val controller = navController ?: return
        val route = controller.currentDestination?.route
        // Qulf sozlangan va OCHILMAGAN bo'lsa: HOME/chiqish amali bosh
        // ekranga o'tkazmaydi - aksincha, LOCK ekranini qayta ko'rsatadi.
        if (vm.lockEnabled() && !authenticated) {
            if (route != Routes.LOCK && route != Routes.ONBOARDING) {
                controller.navigate(Routes.LOCK) {
                    popUpTo(Routes.LOCK) { inclusive = true }
                    launchSingleTop = true
                }
            }
            return
        }
        if (route != null && route != Routes.HOME && route != Routes.ONBOARDING) {
            controller.popBackStack(Routes.HOME, inclusive = false)
        }
    }

    /**
     * Bluetooth quloqchin sensorini (media-tugma) mikrofonga ulaydi.
     * Launcher HOME sifatida deyarli har doim fokusli oynaga ega, shuning uchun
     * sensor yuborgan KEYCODE_HEADSETHOOK / MEDIA_PLAY_PAUSE / MEDIA_PLAY eventlari
     * shu yerga keladi. Yoqilgan bo'lsa: suhbatni ochib mikrofonni boshlaymiz va
     * event'ni iste'mol qilamiz (musiqaga aralashmasin). Boshqa ilova ochiq
     * bo'lsa event bu oynaga kelmaydi - o'sha ilovaning o'zi boshqaradi.
     */
    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
        if (vm.headsetMicEnabled() &&
            HeadsetMicKeys.shouldTriggerMic(event.keyCode, event.action, event.repeatCount)
        ) {
            openMicFromHeadset()
            return true
        }
        return super.dispatchKeyEvent(event)
    }

    /** Sensor bosilganda: suhbat ekranini ochib, mikrofonni bir martalik eshitishga olamiz. */
    private fun openMicFromHeadset() {
        navController?.let { controller ->
            if (controller.currentDestination?.route != Routes.CHAT) {
                controller.navigate(Routes.CHAT)
            }
        }
        // Qo'lsiz suhbat rejimi yoqilgan bo'lsa: sensor suhbat halqasini
        // boshlaydi/to'xtatadi (ovozli javob + avtomatik qayta eshitish).
        if (vm.handsFreeEnabled()) vm.toggleHandsFree() else requestMic()
    }

    override fun onStart() {
        super.onStart()
        graph.onStart()
        // Ekran qayta yonganda qulfni tiklaymiz (quvvat tugmasi ssenariysi).
        if (requireLockOnResume) {
            requireLockOnResume = false
            lockNow()
        }
    }

    override fun onStop() {
        super.onStop()
        graph.onStop()
    }

    override fun onDestroy() {
        runCatching { unregisterReceiver(screenOffReceiver) }
        super.onDestroy()
    }

    /** Qulf yoqilgan bo'lsa va hozir qulf/onboarding'da bo'lmasa - LOCK'ga o'tadi. */
    private fun lockNow() {
        val controller = navController ?: return
        if (!vm.lockEnabled()) return
        authenticated = false
        val route = controller.currentDestination?.route ?: return
        if (route == Routes.LOCK || route == Routes.ONBOARDING) return
        controller.navigate(Routes.LOCK) {
            popUpTo(Routes.LOCK) { inclusive = true }
            launchSingleTop = true
        }
    }
}
