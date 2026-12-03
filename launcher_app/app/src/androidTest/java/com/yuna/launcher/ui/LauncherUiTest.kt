package com.yuna.launcher.ui

import android.view.WindowManager
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextReplacement
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.yuna.launcher.launcher.LauncherActivity
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.FixMethodOrder
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.junit.runners.MethodSorters

/**
 * Bosh ekran / drawer Compose testlari (prompt 13-bo'lim 1, 3, 4, 11).
 *
 * Holat: testlar haqiqiy qurilmada (Infinix X6873, Android 16 / SDK 36)
 * `:app:connectedDebugAndroidTest` orqali BAJARILDI - natijalar README'da.
 */
@RunWith(AndroidJUnit4::class)
@FixMethodOrder(MethodSorters.NAME_ASCENDING)
class LauncherUiTest {

    @get:Rule
    val rule = createAndroidComposeRule<LauncherActivity>()

    /** Onboarding ko'rsatilgan bo'lsa "O'tkazish" tugmasi bilan bosh ekranga chiqamiz. */
    private fun ensureHomeScreen() {
        val skip = rule.onAllNodesWithText(SKIP_LABEL)
        if (skip.fetchSemanticsNodes().isNotEmpty()) {
            skip.onFirst().performClick()
            rule.waitForIdle()
        }
    }

    private fun SemanticsNodeInteraction.exists(): Boolean =
        runCatching { fetchSemanticsNode("text yo'q") }.isSuccess

    /** 1 - launcher bosh ekrani ochiladi (soat + action panel ko'rinadi). */
    @Test
    fun test01_homeScreenOpens() {
        ensureHomeScreen()
        rule.onNodeWithContentDescription(DRAWER_DESC).assertIsDisplayed()
        rule.onNodeWithContentDescription(SETTINGS_DESC).assertIsDisplayed()
        rule.onNodeWithText(CHAT_LABEL).assertIsDisplayed()
        // Bosh ekranda suhbat inputi bo'lmaydi (suhbat alohida ekran).
        assertTrue(rule.onAllNodesWithText(CHAT_LABEL).fetchSemanticsNodes().size == 1)
    }

    /** 3 - ilovalar paneli (drawer) ochiladi va qidiruv maydoni ko'rinadi. */
    @Test
    fun test03_appDrawerOpens() {
        ensureHomeScreen()
        rule.onNodeWithContentDescription(DRAWER_DESC).performClick()
        rule.waitForIdle()
        assertTrue("Drawer ochilganda qidiruv maydoni paydo bo'lishi kerak",
            rule.onAllNodesWithText(CLOSE_DESC).fetchSemanticsNodes().isNotEmpty() ||
                rule.onNode(hasSetTextAction()).exists())
    }

    /** 4 - qidiruv: mos bo'lmas matn "Natija yo'q" holatini beradi. */
    @Test
    fun test04_appSearchFilters() {
        ensureHomeScreen()
        rule.onNodeWithContentDescription(DRAWER_DESC).performClick()
        rule.waitForIdle()

        val field = rule.onNode(hasSetTextAction())
        field.performTextReplacement(NEVER_MATCHING_QUERY)
        rule.waitForIdle()
        rule.onNodeWithText(NO_RESULTS).assertIsDisplayed()

        // So'rov tozalandi -> filtr o'chadi, "Natija yo'q" xabari ketishi kerak.
        field.performTextReplacement("")
        rule.waitForIdle()
        assertTrue(
            "Filtr tozalangach natijalar qaytishi kerak",
            rule.onAllNodesWithText(NO_RESULTS).fetchSemanticsNodes().isEmpty(),
        )
    }

    /** 11 - Android 16 edge-to-edge: kontent tizim panellari ostiga chiziladi. */
    @Test
    fun test11_edgeToEdgeWindow() {
        val window = rule.activity.window
        rule.runOnIdle {
            @Suppress("DEPRECATION")
            assertEquals(
                "Status panel rangi shaffof bo'lishi kerak",
                android.graphics.Color.TRANSPARENT,
                window.statusBarColor,
            )
            @Suppress("DEPRECATION")
            assertEquals(
                "Navigatsiya panel rangi shaffof bo'lishi kerak",
                android.graphics.Color.TRANSPARENT,
                window.navigationBarColor,
            )
            assertEquals(
                "Kontent bolta (cutout) hududiga kirishi kerak",
                WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES,
                window.attributes.layoutInDisplayCutoutMode,
            )
            // edge-to-edge bo'lmasa tizim paneli balandligi kontentga padding
            // bo'lib qo'yiladi (bizda padding=0 - har bir ekran o'zi ishlaydi).
            val content = window.decorView.findViewById<android.view.View>(
                android.R.id.content,
            )
            assertEquals(0, content.paddingTop)
            assertEquals(0, content.paddingBottom)
            assertTrue("Dekor oynasi o'lchamsiz", content.height > 0)
        }
    }

    /**
     * Qo'shimcha (qurilma sinovida topilgan nuqson uchun regressiya testi):
     * Sozlamalar ichida turganda HOME qayta bosilsa, launcher bosh ekrandan
     * ko'rsatishi kerak - ichki ekranida emas.
     *
     * Izoh: haqiqiy CATEGORY_HOME intent yuborish tizim launcher'ni qayta
     * ishga tushiradi va test qoidasining yopilishi (teardown) shu bilan
     * shovullanadi - shuning uchun onNewIntent chaqradigan logika bevosita
     * tekshiriladi.
     */
    @Test
    fun test12_homeIntentReturnsToHomeScreen() {
        ensureHomeScreen()
        rule.onNodeWithContentDescription(SETTINGS_DESC).performClick()
        rule.waitForIdle()
        rule.onNodeWithText(SETTINGS_TITLE).assertIsDisplayed()

        rule.runOnIdle { rule.activity.returnToHomeScreen() }
        rule.waitForIdle()

        assertTrue(
            "HOME bilan qaytilganda sozlama ekrani yopilishi kerak",
            rule.onAllNodesWithText(SETTINGS_TITLE).fetchSemanticsNodes().isEmpty(),
        )
        rule.onNodeWithContentDescription(DRAWER_DESC).assertIsDisplayed()
    }

    companion object {
        private const val SKIP_LABEL = "O'tkazish"
        private const val DRAWER_DESC = "Ilovalar paneli"
        private const val SETTINGS_DESC = "Sozlamalar"
        private const val SETTINGS_TITLE = "Yuna sozlamalari"
        private const val CHAT_LABEL = "Suhbat"
        private const val CLOSE_DESC = "Yopish"
        private const val NO_RESULTS = "Natija yo'q"
        private const val NEVER_MATCHING_QUERY = "zzqqxx9_not_found"
    }
}
