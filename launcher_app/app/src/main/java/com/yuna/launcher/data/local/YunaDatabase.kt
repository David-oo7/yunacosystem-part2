package com.yuna.launcher.data.local

import android.content.Context
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase
import androidx.room.migration.Migration
import androidx.sqlite.db.SupportSQLiteDatabase

/**
 * Yuna Launcher mahalliy bazasi (Room).
 *
 * Migratsiya siyosati (prompt 8-bo'lim):
 *  - [VERSION] oshirilganda bu yerga [Migration] obyekti qo'shiladi;
 *  - sxema JSONlari `app/schemas/` papkasida export qilinadi (KSP kaliti),
 *    shu fayllar orqali migratsiya SQL'i tekshiriladi;
 *  - destructive migration YO'Q - foydalanuvchi suhbat tarixi yo'qolmasligi kerak.
 */
@Database(
    entities = [
        ConversationEntity::class,
        ChatMessageEntity::class,
        UserPreferenceEntity::class,
        FavoriteAppEntity::class,
        AssistantSettingsEntity::class,
        ReminderEntity::class,
        NoteEntity::class,
    ],
    version = YunaDatabase.VERSION,
    exportSchema = true,
)
abstract class YunaDatabase : RoomDatabase() {
    abstract fun conversationDao(): ConversationDao
    abstract fun chatDao(): ChatDao
    abstract fun preferenceDao(): PreferenceDao
    abstract fun favoriteDao(): FavoriteDao
    abstract fun settingsDao(): SettingsDao
    abstract fun reminderDao(): ReminderDao
    abstract fun noteDao(): NoteDao

    companion object {
        const val VERSION = 9
        const val NAME = "yuna_launcher.db"

        /**
         * v1 -> v2: `assistant_settings` ga `edge_tts_enabled` qo'shiladi
         * (onlayn Edge TTS MadinaNeural kaliti). Default 1 (yoqilgan) -
         * eski foydalanuvchilar uchun xatti-harakat o'zgarmaydi: internet
         * bor bo'lsa endi o'zbek tilida o'qib beradi.
         */
        private val MIGRATION_1_2 = object : Migration(1, 2) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL(
                    "ALTER TABLE assistant_settings " +
                        "ADD COLUMN edge_tts_enabled INTEGER NOT NULL DEFAULT 1",
                )
            }
        }

        /**
         * v2 -> v3:
         *  - `assistant_settings.character_position` - qahramon joylashuvi
         *    ("top"/"center"/"bottom"), default 'center' - eski xatti-harakat
         *    o'zgarmaydi;
         *  - `reminders` jadvali - mahalliy eslatmalar (AlarmManager).
         */
        private val MIGRATION_2_3 = object : Migration(2, 3) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL(
                    "ALTER TABLE assistant_settings " +
                        "ADD COLUMN character_position TEXT NOT NULL DEFAULT 'center'",
                )
                db.execSQL(
                    "CREATE TABLE IF NOT EXISTS `reminders` (" +
                        "`id` INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, " +
                        "`text` TEXT NOT NULL, " +
                        "`time_at` INTEGER NOT NULL, " +
                        "`repeat_daily` INTEGER NOT NULL DEFAULT 0)",
                )
            }
        }

        /**
         * v3 -> v4:
         *  - `ai_provider` - tayyor provayder tanlovi ("groq"/"openrouter"/
         *    "gemini"/"atria"/"maxsus"), default 'groq';
         *  - `ai_failover_enabled` - limit tugasa keyingi provayderga o'tish;
         *  - `wake_word_enabled` - "Yuna" uyg'otish so'zi tinglanadimi.
         */
        private val MIGRATION_3_4 = object : Migration(3, 4) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL(
                    "ALTER TABLE assistant_settings " +
                        "ADD COLUMN ai_provider TEXT NOT NULL DEFAULT 'groq'",
                )
                db.execSQL(
                    "ALTER TABLE assistant_settings " +
                        "ADD COLUMN ai_failover_enabled INTEGER NOT NULL DEFAULT 1",
                )
                db.execSQL(
                    "ALTER TABLE assistant_settings " +
                        "ADD COLUMN wake_word_enabled INTEGER NOT NULL DEFAULT 0",
                )
            }
        }

        /**
         * v4 -> v5: ovoz profili/xavfsizlik sozlamalari:
         *  - `wake_gray_recheck` - shubhali moslikda qayta tekshirish (default 1);
         *  - `auth_sensitive_required` - xavfli amallarda biometrik/PIN (default 1).
         * Ikkalasi ham OLDIN YOQILGAN holatda - xavfsizlik susaymaydi.
         */
        private val MIGRATION_4_5 = object : Migration(4, 5) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL(
                    "ALTER TABLE assistant_settings " +
                        "ADD COLUMN wake_gray_recheck INTEGER NOT NULL DEFAULT 1",
                )
                db.execSQL(
                    "ALTER TABLE assistant_settings " +
                        "ADD COLUMN auth_sensitive_required INTEGER NOT NULL DEFAULT 1",
                )
            }
        }

        /**
         * v5 -> v6: laptop assistant (Tailscale hub) ulanish sozlamalari:
         *  - `hub_enabled` - so'rovlar laptopga yuboriladimi (default 0 - yopiq,
         *    xavfsizlik susaymaydi, foydalanuvchi yoqgacha hamma AI'da qoladi);
         *  - `hub_host` / `hub_port` / `hub_user_id` - manzil va foydalanuvchi.
         * Token bu jadvalda EMAS - EncryptedSharedPreferences'da saqlanadi.
         */
        private val MIGRATION_5_6 = object : Migration(5, 6) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL(
                    "ALTER TABLE assistant_settings " +
                        "ADD COLUMN hub_enabled INTEGER NOT NULL DEFAULT 0",
                )
                db.execSQL(
                    "ALTER TABLE assistant_settings " +
                        "ADD COLUMN hub_host TEXT NOT NULL DEFAULT ''",
                )
                db.execSQL(
                    "ALTER TABLE assistant_settings " +
                        "ADD COLUMN hub_port INTEGER NOT NULL DEFAULT 8790",
                )
                db.execSQL(
                    "ALTER TABLE assistant_settings " +
                        "ADD COLUMN hub_user_id TEXT NOT NULL DEFAULT ''",
                )
            }
        }

        /**
         * v6 -> v7: `notes` jadvali - "eslab qol" buyrug'i bilan saqlanadigan
         * xotiralar. `synced_at = 0` -> hali laptopga (Tailscale MEM_PUSH)
         * yuborilmagan; ulanganda navbatdan uzatiladi.
         */
        private val MIGRATION_6_7 = object : Migration(6, 7) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL(
                    "CREATE TABLE IF NOT EXISTS `notes` (" +
                        "`id` INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, " +
                        "`text` TEXT NOT NULL, " +
                        "`created_at` INTEGER NOT NULL, " +
                        "`synced_at` INTEGER NOT NULL DEFAULT 0)",
                )
            }
        }

        /**
         * v7 -> v8: ovoz/quloqchin sozlamalari (`assistant_settings` ustunlari):
         *  - `headset_mic_enabled` - quloqchin sensoridan mikrofonga ulash (default 1);
         *  - `hands_free_enabled` - qo'lsiz ovozli suhbat halqasi (default 0);
         *  - `bt_headset_audio_enabled` - javobni BT quloqchiga chiqarish (default 1).
         */
        private val MIGRATION_7_8 = object : Migration(7, 8) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL(
                    "ALTER TABLE assistant_settings " +
                        "ADD COLUMN headset_mic_enabled INTEGER NOT NULL DEFAULT 1",
                )
                db.execSQL(
                    "ALTER TABLE assistant_settings " +
                        "ADD COLUMN hands_free_enabled INTEGER NOT NULL DEFAULT 0",
                )
                db.execSQL(
                    "ALTER TABLE assistant_settings " +
                        "ADD COLUMN bt_headset_audio_enabled INTEGER NOT NULL DEFAULT 1",
                )
            }
        }

        /**
         * v8 -> v9: laptop (Tailscale hub) ulanishi olib tashlandi, shuning uchun
         * `assistant_settings` dan `hub_enabled`, `hub_host`, `hub_port`,
         * `hub_user_id` ustunlari chiqariladi. SQLite DROP COLUMN eski Android'da
         * yo'q (minSdk 26), shu sabab jadval qayta quriladi - boshqa sozlamalar
         * (jumladan suhbat tarixi boshqa jadvallarda) saqlanib qoladi.
         */
        private val MIGRATION_8_9 = object : Migration(8, 9) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL(
                    "CREATE TABLE IF NOT EXISTS `assistant_settings_new` (" +
                        "`id` INTEGER NOT NULL, `ai_base_url` TEXT NOT NULL, " +
                        "`ai_model` TEXT NOT NULL, `timeout_ms` INTEGER NOT NULL, " +
                        "`user_name` TEXT NOT NULL, `character_scale` REAL NOT NULL, " +
                        "`animations_enabled` INTEGER NOT NULL, " +
                        "`voice_reply_enabled` INTEGER NOT NULL, " +
                        "`speech_rate` REAL NOT NULL, `speech_pitch` REAL NOT NULL, " +
                        "`edge_tts_enabled` INTEGER NOT NULL, " +
                        "`headset_mic_enabled` INTEGER NOT NULL, " +
                        "`hands_free_enabled` INTEGER NOT NULL, " +
                        "`bt_headset_audio_enabled` INTEGER NOT NULL, " +
                        "`background` TEXT NOT NULL, " +
                        "`character_position` TEXT NOT NULL, " +
                        "`onboarding_done` INTEGER NOT NULL, " +
                        "`privacy_notice_seen` INTEGER NOT NULL, " +
                        "`context_messages` INTEGER NOT NULL, " +
                        "`ai_provider` TEXT NOT NULL, " +
                        "`ai_failover_enabled` INTEGER NOT NULL, " +
                        "`wake_word_enabled` INTEGER NOT NULL, " +
                        "`wake_gray_recheck` INTEGER NOT NULL, " +
                        "`auth_sensitive_required` INTEGER NOT NULL, " +
                        "PRIMARY KEY(`id`))",
                )
                db.execSQL(
                    "INSERT INTO `assistant_settings_new` (" +
                        "`id`, `ai_base_url`, `ai_model`, `timeout_ms`, `user_name`, " +
                        "`character_scale`, `animations_enabled`, `voice_reply_enabled`, " +
                        "`speech_rate`, `speech_pitch`, `edge_tts_enabled`, " +
                        "`headset_mic_enabled`, `hands_free_enabled`, " +
                        "`bt_headset_audio_enabled`, `background`, " +
                        "`character_position`, `onboarding_done`, `privacy_notice_seen`, " +
                        "`context_messages`, `ai_provider`, `ai_failover_enabled`, " +
                        "`wake_word_enabled`, `wake_gray_recheck`, " +
                        "`auth_sensitive_required`) SELECT `id`, `ai_base_url`, " +
                        "`ai_model`, `timeout_ms`, `user_name`, `character_scale`, " +
                        "`animations_enabled`, `voice_reply_enabled`, `speech_rate`, " +
                        "`speech_pitch`, `edge_tts_enabled`, `headset_mic_enabled`, " +
                        "`hands_free_enabled`, `bt_headset_audio_enabled`, `background`, " +
                        "`character_position`, `onboarding_done`, `privacy_notice_seen`, " +
                        "`context_messages`, `ai_provider`, `ai_failover_enabled`, " +
                        "`wake_word_enabled`, `wake_gray_recheck`, " +
                        "`auth_sensitive_required` FROM `assistant_settings`",
                )
                db.execSQL("DROP TABLE `assistant_settings`")
                db.execSQL(
                    "ALTER TABLE `assistant_settings_new` RENAME TO `assistant_settings`",
                )
            }
        }

        // Migratsiya siyosati: `fallbackToDestructiveMigration()` ATAYIN
        // ishlatilmagan - tarix yo'qolmasin.
        val MIGRATIONS: Array<Migration> =
            arrayOf(
                MIGRATION_1_2, MIGRATION_2_3, MIGRATION_3_4, MIGRATION_4_5,
                MIGRATION_5_6, MIGRATION_6_7, MIGRATION_7_8, MIGRATION_8_9,
            )

        fun create(context: Context): YunaDatabase =
            Room.databaseBuilder(context.applicationContext, YunaDatabase::class.java, NAME)
                .addMigrations(*MIGRATIONS)
                .build()
    }
}
