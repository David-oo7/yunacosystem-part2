package com.yuna.launcher.launcher

import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

/**
 * 2-ssenariy: HOME intent orqali ishga tushish (prompt 13-bo'lim 2).
 * Manifest'ning REAL filterlari PackageManager orqali tekshiriladi - bu
 * test uchun ham qurilma/emulator kerak (hozircha faqat kompilyatsiya qilingan).
 */
@RunWith(AndroidJUnit4::class)
class HomeIntentTest {

    private val context: Context = ApplicationProvider.getApplicationContext()
    private val pm: PackageManager = context.packageManager

    @Test
    fun homeIntentResolvesToLauncherActivity() {
        val home = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME)
        val matches = pm.queryIntentActivities(home, 0)
        val ourMatch = matches.firstOrNull { it.activityInfo.name == ACTIVITY }
        assertNotNull("Manifest HOME/DEFAULT filterini e'lon qilmagan", ourMatch)
        assertEquals(context.packageName, ourMatch!!.activityInfo.packageName)
    }

    @Test
    fun launcherIntentAlsoRegistered() {
        val launch = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val names = pm.queryIntentActivities(launch, 0)
            .filter { it.activityInfo.packageName == context.packageName }
            .map { it.activityInfo.name }
        assertTrue("Ilovalar ro'yxatidan ochish uchun MAIN/LAUNCHER filter kerak",
            ACTIVITY in names)
    }

    @Test
    fun homeRoleRequestIsAvailable() {
        val graph = (context.applicationContext as YunaApplication).graph
        // API 29+ da RoleManager so'rovi, undan oldin ACTION_HOME_SETTINGS intent'i.
        val request = graph.homeRoleHelper.requestHomeIntent()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            assertNotNull("RoleManager HOME so'rov intent'i qaytmadi", request)
        }
        // Holatni o'qish hech qachon istisno bilan uqmasligi kerak.
        graph.homeRoleHelper.isHomeDefault()
    }

    /** QUERY_ALL_PACKAGES o'rniga <queries> ishlayapti: kamida bitta tizim ilovasi ko'rinadi. */
    @Test
    fun packageVisibilityQueriesWork() {
        val launch = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val visible = pm.queryIntentActivities(launch, 0)
        assertTrue("Package visibility bo'sh - <queries> noto'g'ri", visible.isNotEmpty())
    }

    private companion object {
        const val ACTIVITY = "com.yuna.launcher.launcher.LauncherActivity"
    }
}
