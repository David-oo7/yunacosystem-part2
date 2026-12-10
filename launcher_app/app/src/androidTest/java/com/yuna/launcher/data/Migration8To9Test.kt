package com.yuna.launcher.data

import android.content.Context
import androidx.room.Room
import androidx.room.testing.MigrationTestHelper
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.yuna.launcher.data.local.YunaDatabase
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/**
 * Room v8 -> v9 migratsiyasi (hub ustunlari olib tashlandi).
 *
 * Test eski (v8) bazani yaratadi, ichiga hub qiymatlari bilan sozlamalar,
 * suhbat tarixi va note yozadi. Keyin v9 ga ko'taradi va:
 *  - Room sxema tekshiruvi o'tishini ([MigrationTestHelper.runMigrationsAndValidate]);
 *  - barcha sozlamalar qiymatlari saqlanib qolganini;
 *  - `hub_*` ustunlari yo'qligini;
 *  - suhbat tarixi va note yo'qolmaganini tekshiradi.
 */
@RunWith(AndroidJUnit4::class)
class Migration8To9Test {

    private val dbName = "yuna_migration_8_9_test.db"
    private val context: Context = ApplicationProvider.getApplicationContext()

    @get:Rule
    val helper = MigrationTestHelper(
        InstrumentationRegistry.getInstrumentation(),
        YunaDatabase::class.java,
    )

    /** Faqat 8 -> 9 qadami sinaladi (boshqa qadamlar bu bazada ishlamaydi). */
    private val migration
        get() = requireNotNull(
            YunaDatabase.MIGRATIONS.firstOrNull {
                it.startVersion == 8 && it.endVersion == 9
            },
        ) { "8 -> 9 migratsiyasi topilmadi" }

    @After
    fun tearDown() {
        context.deleteDatabase(dbName)
    }

    @Test
    fun migrationFrom8KeepsSettingsAndDropsHubColumns() {
        // 1. Eski baza: v8 sxemasi bo'yicha yaratiladi va to'ldiriladi.
        val old = helper.createDatabase(dbName, 8)
        try {
            old.execSQL(
                "INSERT INTO assistant_settings (" +
                    "`id`, `ai_base_url`, `ai_model`, `timeout_ms`, `user_name`, " +
                    "`character_scale`, `animations_enabled`, `voice_reply_enabled`, " +
                    "`speech_rate`, `speech_pitch`, `edge_tts_enabled`, " +
                    "`headset_mic_enabled`, `hands_free_enabled`, " +
                    "`bt_headset_audio_enabled`, `background`, `character_position`, " +
                    "`onboarding_done`, `privacy_notice_seen`, `context_messages`, " +
                    "`ai_provider`, `ai_failover_enabled`, `wake_word_enabled`, " +
                    "`wake_gray_recheck`, `auth_sensitive_required`, " +
                    "`hub_enabled`, `hub_host`, `hub_port`, `hub_user_id`) VALUES (" +
                    "1, 'https://api.test/v1', 'qwen-mini', 12345, 'Aziza', " +
                    "1.31, 0, 1, 0.9, 1.1, 1, 1, 0, 1, 'color:#FF123456', 'bottom', " +
                    "1, 1, 6, 'openrouter', 1, 1, 0, 1, " +
                    "1, '100.64.0.5', 8790, 'david')",
            )
            old.execSQL(
                "INSERT INTO conversations (`id`, `title`, `created_at`, `updated_at`) " +
                    "VALUES (1, 'eski suhbat', 100, 200)",
            )
            old.execSQL(
                "INSERT INTO chat_messages (`conversation_id`, `role`, `text`, " +
                    "`created_at`, `source`) VALUES (1, 'user', 'salom', 150, 'offline')",
            )
            old.execSQL(
                "INSERT INTO notes (`text`, `created_at`, `synced_at`) " +
                    "VALUES ('eslab qol', 300, 0)",
            )
        } finally {
            old.close()
        }

        // 2. Migratsiya + Room sxema tekshiruvi (v9.json bilan mos bo'lishi shart).
        helper.runMigrationsAndValidate(dbName, 9, true, migration)

        // 3. Ochiq bazadan qiymatlarni o'qiymiz (haqiqiy foydalanuvchi yo'li).
        val db = Room.databaseBuilder(context, YunaDatabase::class.java, dbName).build()
        try {
            val settings = runBlocking { db.settingsDao().get() }
            assertTrue("Sozlamalar qatori migratsiyadan keyin yo'q", settings != null)
            settings!!

            assertEquals("Aziza", settings.userName)
            assertEquals("https://api.test/v1", settings.aiBaseUrl)
            assertEquals("qwen-mini", settings.aiModel)
            assertEquals(12_345, settings.timeoutMs)
            assertEquals(1.31f, settings.characterScale, 0.001f)
            assertFalse(settings.animationsEnabled)
            assertTrue(settings.voiceReplyEnabled)
            assertEquals(0.9f, settings.speechRate, 0.001f)
            assertEquals(1.1f, settings.speechPitch, 0.001f)
            assertTrue(settings.edgeTtsEnabled)
            assertTrue(settings.headsetMicEnabled)
            assertFalse(settings.handsFreeEnabled)
            assertTrue(settings.btHeadsetAudioEnabled)
            assertEquals("color:#FF123456", settings.background)
            assertEquals("bottom", settings.characterPosition)
            assertTrue(settings.onboardingDone)
            assertTrue(settings.privacyNoticeSeen)
            assertEquals(6, settings.contextMessages)
            assertEquals("openrouter", settings.aiProvider)
            assertTrue(settings.aiFailoverEnabled)
            assertTrue(settings.wakeWordEnabled)
            assertFalse(settings.wakeGrayRecheck)
            assertTrue(settings.authSensitiveRequired)

            // Hub ustunlari haqiqatan olib tashlangan.
            val columns = mutableListOf<String>()
            db.query("PRAGMA table_info(`assistant_settings`)", null).use { cursor ->
                val nameIndex = cursor.getColumnIndexOrThrow("name")
                while (cursor.moveToNext()) columns.add(cursor.getString(nameIndex))
            }
            assertTrue(columns.contains("user_name"))
            assertEquals(
                "Hub ustunlari qolgan: $columns",
                emptyList<String>(),
                columns.filter { it.startsWith("hub_") },
            )

            // Boshqa jadvallar tegmagan.
            assertEquals(1, runBlocking { db.conversationDao().count() })
            val message = runBlocking { db.chatDao().recent(1, 5) }.single()
            assertEquals("salom", message.text)
            assertEquals("eslab qol", runBlocking { db.noteDao().observeAll().first() }.single().text)
        } finally {
            db.close()
        }
    }
}
