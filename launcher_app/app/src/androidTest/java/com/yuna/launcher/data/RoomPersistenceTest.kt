package com.yuna.launcher.data

import android.content.Context
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.yuna.launcher.data.local.AssistantSettingsEntity
import com.yuna.launcher.data.local.ChatMessageEntity
import com.yuna.launcher.data.local.ConversationEntity
import com.yuna.launcher.data.local.FavoriteAppEntity
import com.yuna.launcher.data.local.ReminderEntity
import com.yuna.launcher.data.local.YunaDatabase
import com.yuna.launcher.data.repository.ChatRepositoryImpl
import com.yuna.launcher.domain.model.MessageRole
import com.yuna.launcher.domain.model.ReplySource
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

/**
 * Room bilan ishlaydigan instrumented testlar (prompt 13-bo'lim 8, 9, 12).
 * Qurilma/emulator talab qilinadi - hozircha CI'da compile qilingan holada.
 */
@RunWith(AndroidJUnit4::class)
class RoomPersistenceTest {

    private lateinit var context: Context
    private lateinit var db: YunaDatabase

    @Before
    fun setUp() {
        context = ApplicationProvider.getApplicationContext()
        db = Room.inMemoryDatabaseBuilder(context, YunaDatabase::class.java)
            .allowMainThreadQueries()
            .build()
    }

    @After
    fun tearDown() {
        db.close()
    }

    /** 8 - suhbat tarixi yoziladi va o'qiladi. */
    @Test
    fun chatHistoryIsStoredAndReadable() = runBlocking {
        val repo = ChatRepositoryImpl(db)
        val conversationId = repo.ensureActiveConversation()
        repo.append(conversationId, MessageRole.USER, "salom", ReplySource.OFFLINE)
        repo.append(conversationId, MessageRole.ASSISTANT, "Salom David!", ReplySource.OFFLINE)

        val messages = repo.messages(conversationId).first()
        assertEquals(2, messages.size)
        assertEquals("salom", messages.first().text)
        assertEquals(ReplySource.OFFLINE, messages.last().source)

        val context2 = repo.recentContext(conversationId, limit = 1)
        assertEquals(1, context2.size)
        assertEquals("Salom David!", context2.first().text)
    }

    /** 8 - tarixni tozalash (Maxfiylik bo'limi). */
    @Test
    fun clearAllMessagesRemovesHistory() = runBlocking {
        val repo = ChatRepositoryImpl(db)
        val id = repo.ensureActiveConversation()
        repo.append(id, MessageRole.USER, "bir", ReplySource.OFFLINE)
        repo.append(id, MessageRole.USER, "ikki", ReplySource.OFFLINE)
        repo.clearAllMessages()
        assertTrue(repo.messages(id).first().isEmpty())
        db.conversationDao().deleteAll()
        assertEquals(0, db.conversationDao().count())
    }

    /** 8 - suhbat o'chirilsa uning xabarlari ham ketadi (FK CASCADE). */
    @Test
    fun deletingConversationCascadesMessages() = runBlocking {
        val conv = ConversationEntity(title = "Test", createdAt = 1L, updatedAt = 1L)
        val id = db.conversationDao().insert(conv)
        db.chatDao().insert(ChatMessageEntity(conversationId = id, role = "user", text = "x", createdAt = 2L))
        assertEquals(1, db.chatDao().recent(id, 5).size)

        db.conversationDao().deleteAll()
        assertTrue(db.chatDao().recent(id, 5).isEmpty())
    }

    /** 9/12 - sozlamalar fayl bazasida saqlanadi va qayta ochilganda tiklanadi. */
    @Test
    fun settingsSurviveDatabaseReopen() = runBlocking {
        val name = "yuna_state_restore_test.db"
        val first = Room.databaseBuilder(context, YunaDatabase::class.java, name)
            .allowMainThreadQueries()
            .build()
        try {
            first.settingsDao().put(
                AssistantSettingsEntity(
                    id = 1,
                    aiBaseUrl = "https://api.test/v1",
                    aiModel = "qwen-mini",
                    timeoutMs = 12_345,
                    userName = "Aziza",
                    characterScale = 1.31f,
                    animationsEnabled = false,
                    voiceReplyEnabled = true,
                    speechRate = 0.9f,
                    speechPitch = 1.1f,
                    background = "color:#FF123456",
                    onboardingDone = true,
                    privacyNoticeSeen = true,
                    contextMessages = 6,
                )
            )
            first.favoriteDao().put(FavoriteAppEntity("com.google.android.youtube", "YouTube", 0))
        } finally {
            first.close()
        }

        // Jarayon qayta ishga tushgandek: baza faylini qayta ochamiz.
        val second = Room.databaseBuilder(context, YunaDatabase::class.java, name)
            .allowMainThreadQueries()
            .build()
        try {
            val restored = second.settingsDao().get()
            assertNotNull(restored)
            assertEquals("Aziza", restored!!.userName)
            assertEquals(12_345, restored.timeoutMs)
            assertEquals(1.31f, restored.characterScale, 0.001f)
            assertTrue(restored.onboardingDone)
            assertTrue(restored.privacyNoticeSeen)
            assertEquals(listOf("com.google.android.youtube"), second.favoriteDao().packages())
        } finally {
            second.close()
            context.deleteDatabase(name)
        }
    }

    /** 12 - onboarding bir marta bajarilgani qayta tiklanadi (salom qayta ko'rsatilmaydi). */
    @Test
    fun onboardingFlagIsPersisted() = runBlocking {
        val dao = db.settingsDao()
        val empty = dao.get()
        assertTrue(empty == null || !empty.onboardingDone)

        dao.put(
            AssistantSettingsEntity(
                id = 1,
                aiBaseUrl = "",
                aiModel = "",
                timeoutMs = 20_000,
                userName = "",
                characterScale = 1f,
                animationsEnabled = true,
                voiceReplyEnabled = false,
                speechRate = 1f,
                speechPitch = 1f,
                background = "system",
                onboardingDone = true,
                privacyNoticeSeen = false,
                contextMessages = 8,
            )
        )
        assertTrue(requireNotNull(dao.get()).onboardingDone)
    }

    /** 13 - mahalliy eslatmalar: qo'shish/o'qish/surish/o'chirish + joylashuv. */
    @Test
    fun remindersCrudAndPositionPersist() = runBlocking {
        val dao = db.reminderDao()
        val id = dao.insert(ReminderEntity(text = "dori ichish", timeAt = 100L, repeatDaily = true))
        assertEquals(1, dao.all().size)

        dao.updateTime(id, 200L)
        val row = requireNotNull(dao.byId(id))
        assertEquals(200L, row.timeAt)
        assertTrue(row.repeatDaily)

        // Joylashuv sozlamasi ham saqlanadi (default - markaz)
        db.settingsDao().put(
            requireNotNull(db.settingsDao().get().let { current ->
                current ?: AssistantSettingsEntity(
                    id = 1, aiBaseUrl = "", aiModel = "", timeoutMs = 20_000, userName = "",
                    characterScale = 1f, animationsEnabled = true, voiceReplyEnabled = false,
                    speechRate = 1f, speechPitch = 1f, background = "system",
                    onboardingDone = true, privacyNoticeSeen = false, contextMessages = 8,
                )
            }).copy(characterPosition = "bottom"),
        )
        assertEquals("bottom", requireNotNull(db.settingsDao().get()).characterPosition)

        dao.deleteById(id)
        assertTrue(dao.all().isEmpty())
    }
}
