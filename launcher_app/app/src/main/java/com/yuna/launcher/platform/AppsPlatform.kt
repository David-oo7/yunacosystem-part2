package com.yuna.launcher.platform

import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.drawable.Drawable
import android.os.Build
import com.yuna.launcher.domain.model.AppInfo
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * PackageManager orqali ochib bo'ladigan ilovalarni yig'adi.
 *
 * Android 16 package visibility: manifestdagi `<queries>` (MAIN/LAUNCHER)
 * hisobiga QUERY_ALL_PACKAGES ruxsatisiz to'liq ro'yxat ko'rinadi.
 * Natija [CACHE_TTL_MS] davomida keshlanadi (drawer ochilishida sekinlik bo'lmasin).
 */
class InstalledAppsSource(context: Context) {

    private val appContext = context.applicationContext
    private val pm: PackageManager = appContext.packageManager

    @Volatile
    private var cache: List<AppInfo> = emptyList()

    @Volatile
    private var cachedAt: Long = 0L

    /** [force] = true bilan cache buziladi (yangi ilova o'rnatilganda). */
    suspend fun load(force: Boolean = false): List<AppInfo> = withContext(Dispatchers.IO) {
        val now = System.currentTimeMillis()
        if (!force && cache.isNotEmpty() && now - cachedAt < CACHE_TTL_MS) return@withContext cache
        val items = readLaunchables()
        cache = items
        cachedAt = now
        items
    }

    @Suppress("DEPRECATION")
    private fun readLaunchables(): List<AppInfo> {
        val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val resolved = pm.queryIntentActivities(intent, 0)
        val seen = HashSet<String>()
        val out = ArrayList<AppInfo>(resolved.size)
        for (ri in resolved) {
            val pkg = ri.activityInfo?.packageName ?: continue
            val activity = ri.activityInfo?.name ?: continue
            val key = "$pkg/$activity"
            if (!seen.add(key)) continue
            val label = ri.loadLabel(pm)?.toString()?.takeIf { it.isNotBlank() } ?: pkg
            out += AppInfo(
                packageName = pkg,
                activityName = activity,
                label = label,
                icon = runCatching { ri.loadIcon(pm) }.getOrNull(),
            )
        }
        return out.sortedBy { it.searchKey }
    }

    /** Ilova o'rnatildi/uninstall bo'ldi - keyingi ochilishda qayta yig'ilsin. */
    fun invalidate() {
        cachedAt = 0L
    }

    private companion object {
        const val CACHE_TTL_MS = 60_000L
    }
}

/** Ilovani ochish natijalari (foydalanuvchiga tushunarli xabar uchun). */
enum class LaunchResult { OK, NOT_FOUND, BLOCKED }

/**
 * Ilovalarni ochish va tizim ekranlariga o'tish.
 * Faqat Android ruxsat etgan intentlar ishlatiladi (prompt 7-bo'lim).
 */
class AppLauncher(private val context: Context) {

    private val pm: PackageManager = context.packageManager

    fun launch(app: AppInfo): LaunchResult =
        launchActivity(app.packageName, app.activityName)

    private fun launchActivity(pkg: String, activity: String): LaunchResult {
        val intent = Intent(Intent.ACTION_MAIN)
            .addCategory(Intent.CATEGORY_LAUNCHER)
            .setClassName(pkg, activity)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED)
        return start(intent)
    }

    private fun start(intent: Intent): LaunchResult = try {
        context.startActivity(intent)
        LaunchResult.OK
    } catch (exc: SecurityException) {
        LaunchResult.BLOCKED
    } catch (exc: Exception) {
        LaunchResult.NOT_FOUND
    }

    /** Tizim sozlamalari (App info boshqasida ham ishlatiladi). */
    fun openSystemSettings(): LaunchResult =
        startSafely(Intent(android.provider.Settings.ACTION_SETTINGS))

    /** "Default home app" tanlash ekrani (HOME bo'yicha tanlov). */
    fun openHomeSettings(): LaunchResult = startSafely(Intent(android.provider.Settings.ACTION_HOME_SETTINGS))

    /** Tizim sozlamalari ilovasining o'zi (Android 16'da ham mavjud intent). */
    private fun startSafely(intent: Intent): LaunchResult {
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        return start(intent)
    }

    /** Sozlamalar ilovasi (Settings) qaysi paketda ekanini topish (buyruq testlari uchun). */
    fun settingsPackage(): String? = try {
        val i = Intent(android.provider.Settings.ACTION_SETTINGS)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        val ri = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            pm.resolveActivity(i, PackageManager.ResolveInfoFlags.of(0L))
        } else {
            @Suppress("DEPRECATION")
            pm.resolveActivity(i, 0)
        }
        ri?.activityInfo?.packageName
    } catch (exc: Exception) {
        null
    }
}
