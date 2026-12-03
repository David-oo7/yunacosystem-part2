package com.yuna.launcher.platform

import android.app.WallpaperManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.Build
import android.util.Log
import androidx.annotation.RequiresApi
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * Tarmoq holati - onlayn/oflayn almashinuvi uchun (prompt 5-bo'lim).
 * SO'rov yuborishdan oldin ham [isOnlineNow] tekshiriladi.
 */
class NetworkMonitor(context: Context) {

    private val cm: ConnectivityManager? =
        context.applicationContext.getSystemService(ConnectivityManager::class.java)

    private val _online = MutableStateFlow(isOnlineNow())
    val online: StateFlow<Boolean> = _online.asStateFlow()

    private val callback = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) {
            _online.value = true
        }

        override fun onLost(network: Network) {
            _online.value = isOnlineNow()
        }

        override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) {
            _online.value = caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) &&
                caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
        }
    }

    /** Activity/Service boshlanganda chaqiriladi. */
    fun start() {
        val manager = cm ?: return
        runCatching {
            manager.registerNetworkCallback(
                NetworkRequest.Builder()
                    .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                    .build(),
                callback,
            )
        }.onFailure { Log.w(TAG, "Network callback ulanmadi", it) }
        _online.value = isOnlineNow()
    }

    fun stop() {
        runCatching { cm?.unregisterNetworkCallback(callback) }
    }

    fun isOnlineNow(): Boolean {
        val caps = cm?.activeNetwork?.let { cm.getNetworkCapabilities(it) } ?: return false
        return caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
    }

    private companion object {
        const val TAG = "YunaNetwork"
    }
}

/**
 * Fon rasmi (wallpaper) bilan ishlash:
 *  - [setSystemWallpaper] - tanlangan rasmni tizim devori qilish (SET_WALLPAPER);
 *  - [pickImageIntent] - galereyadan rasm tanlash (ruxsat talab qilmaydi).
 *
 * DIQQAT: tizim devorini O'QISH (`WallpaperManager.drawable`) uchun
 * READ_WALLPAPER_INTERNAL/MANAGE_EXTERNAL_STORAGE kerak - launcher bunday
 * keng ruxsat SO'RAMAYDI. Bosh ekran ostidagi tizim devori allaqachon
 * `android:windowShowWallpaper="true"` (themes.xml) orqali ko'rinadi, shuning
 * uchun rasmni o'qishga hojat yo'q.
 */
class WallpaperSource(context: Context) {

    private val appContext = context.applicationContext

    @Suppress("DEPRECATION")
    fun setSystemWallpaper(uri: Uri): Boolean = runCatching {
        appContext.contentResolver.openInputStream(uri)?.use { stream ->
            WallpaperManager.getInstance(appContext).setStream(stream)
        }
        true
    }.getOrDefault(false)

    /** Rasm tanlash uchun standard picker (READ_EXTERNAL_STORAGE talab qilinmaydi). */
    fun pickImageIntent(): Intent = Intent(Intent.ACTION_GET_CONTENT).apply {
        type = "image/*"
        addCategory(Intent.CATEGORY_OPENABLE)
        putExtra(Intent.EXTRA_ALLOW_MULTIPLE, false)
    }

    /** Tanlangan rasmni uzoq vaqt o'qish huquqini saqlaydi. */
    fun persistReadPermission(uri: Uri): Boolean {
        val flags = Intent.FLAG_GRANT_READ_URI_PERMISSION
        return runCatching {
            appContext.contentResolver.takePersistableUriPermission(uri, flags)
            true
        }.getOrDefault(false)
    }
}

/**
 * "Standart Home ilovasi" holatini tekshirish va tanlash.
 * Android 16: RoleManager (API 29+) orqali so'raymiz, eski versiyalarda
 * HOME intent resolve qilinadi.
 */
class HomeRoleHelper(private val context: Context) {

    private val pm: PackageManager = context.packageManager

    /** Yuna hozir standart home mi? */
    fun isHomeDefault(): Boolean {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val rm = roleManager()
            if (rm != null && rm.isRoleAvailable(android.app.role.RoleManager.ROLE_HOME)) {
                return rm.isRoleHeld(android.app.role.RoleManager.ROLE_HOME)
            }
        }
        // Eski versiyalar / rol mavjud bo'lmasa: HOME kimda ekanini solishtiramiz.
        val resolved = homeResolverPackage()
        return resolved != null && resolved == context.packageName
    }

    /** Home rolini so'rash uchun Intent (UI ActivityResultLauncher bilan ochadi). */
    fun requestHomeIntent(): Intent? {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return null
        return requestHomeIntentQ()
    }

    @RequiresApi(Build.VERSION_CODES.Q)
    private fun requestHomeIntentQ(): Intent? {
        val rm = roleManager() ?: return null
        if (!rm.isRoleAvailable(android.app.role.RoleManager.ROLE_HOME)) return null
        return runCatching { rm.createRequestRoleIntent(android.app.role.RoleManager.ROLE_HOME) }.getOrNull()
    }

    @RequiresApi(Build.VERSION_CODES.Q)
    private fun roleManager(): android.app.role.RoleManager? =
        context.getSystemService(android.app.role.RoleManager::class.java)

    /** Hozir HOME bo'yicha kim javob berayotgan (sinash uchun foydali). */
    fun homeResolverPackage(): String? = try {
        val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME)
        val ri = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            pm.resolveActivity(intent, PackageManager.ResolveInfoFlags.of(0L))
        } else {
            @Suppress("DEPRECATION")
            pm.resolveActivity(intent, 0)
        }
        ri?.activityInfo?.packageName
    } catch (exc: Exception) {
        null
    }
}
