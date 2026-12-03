package com.yuna.launcher.data.local

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import kotlinx.coroutines.flow.Flow

@Dao
interface ConversationDao {
    @Insert
    suspend fun insert(entity: ConversationEntity): Long

    @Query("SELECT * FROM conversations WHERE id = :id LIMIT 1")
    suspend fun byId(id: Long): ConversationEntity?

    /** Eng oxirgi faol suhbat. */
    @Query("SELECT * FROM conversations ORDER BY updated_at DESC LIMIT 1")
    suspend fun newest(): ConversationEntity?

    @Query("UPDATE conversations SET updated_at = :ts WHERE id = :id")
    suspend fun touch(id: Long, ts: Long)

    @Query("UPDATE conversations SET title = :title WHERE id = :id")
    suspend fun rename(id: Long, title: String)

    @Query("DELETE FROM conversations")
    suspend fun deleteAll()

    @Query("SELECT COUNT(*) FROM conversations")
    suspend fun count(): Int
}

@Dao
interface ChatDao {
    @Query(
        "SELECT * FROM chat_messages WHERE conversation_id = :conversationId " +
            "ORDER BY created_at ASC"
    )
    fun observe(conversationId: Long): Flow<List<ChatMessageEntity>>

    @Insert
    suspend fun insert(entity: ChatMessageEntity): Long

    @Query(
        "SELECT * FROM chat_messages WHERE conversation_id = :conversationId " +
            "ORDER BY created_at DESC LIMIT :limit"
    )
    suspend fun recent(conversationId: Long, limit: Int): List<ChatMessageEntity>

    @Query("DELETE FROM chat_messages")
    suspend fun deleteAll()
}

@Dao
interface PreferenceDao {
    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun put(entity: UserPreferenceEntity)

    @Query("SELECT * FROM user_preferences WHERE `key` = :key LIMIT 1")
    suspend fun get(key: String): UserPreferenceEntity?

    @Query("SELECT * FROM user_preferences")
    fun observeAll(): Flow<List<UserPreferenceEntity>>

    @Query("DELETE FROM user_preferences")
    suspend fun deleteAll()
}

@Dao
interface FavoriteDao {
    @Query("SELECT * FROM favorite_apps ORDER BY position ASC")
    fun observe(): Flow<List<FavoriteAppEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun put(entity: FavoriteAppEntity)

    @Query("DELETE FROM favorite_apps WHERE package_name = :packageName")
    suspend fun remove(packageName: String)

    @Query("SELECT package_name FROM favorite_apps")
    suspend fun packages(): List<String>

    @Query("SELECT COALESCE(MAX(position) + 1, 0) FROM favorite_apps")
    suspend fun nextPosition(): Int

    @Query("DELETE FROM favorite_apps")
    suspend fun deleteAll()
}

@Dao
interface SettingsDao {
    @Query("SELECT * FROM assistant_settings WHERE id = 1 LIMIT 1")
    fun observe(): Flow<AssistantSettingsEntity?>

    @Query("SELECT * FROM assistant_settings WHERE id = 1 LIMIT 1")
    suspend fun get(): AssistantSettingsEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun put(entity: AssistantSettingsEntity)

    @Query("DELETE FROM assistant_settings")
    suspend fun deleteAll()
}

@Dao
interface ReminderDao {
    @Query("SELECT * FROM reminders ORDER BY time_at ASC")
    fun observeAll(): Flow<List<ReminderEntity>>

    @Query("SELECT * FROM reminders ORDER BY time_at ASC")
    suspend fun all(): List<ReminderEntity>

    @Query("SELECT * FROM reminders WHERE id = :id LIMIT 1")
    suspend fun byId(id: Long): ReminderEntity?

    @Insert
    suspend fun insert(entity: ReminderEntity): Long

    @Query("UPDATE reminders SET time_at = :timeAt WHERE id = :id")
    suspend fun updateTime(id: Long, timeAt: Long)

    @Query("DELETE FROM reminders WHERE id = :id")
    suspend fun deleteById(id: Long)
}

@Dao
interface NoteDao {
    @Insert
    suspend fun insert(entity: NoteEntity): Long

    /** Hali laptopga yuborilmagan xotiralar (eng eski birinchi). */
    @Query("SELECT * FROM notes WHERE synced_at = 0 ORDER BY created_at ASC")
    suspend fun unsynced(): List<NoteEntity>

    @Query("SELECT COUNT(*) FROM notes WHERE synced_at = 0")
    suspend fun countUnsynced(): Int

    @Query("SELECT * FROM notes ORDER BY created_at DESC")
    fun observeAll(): Flow<List<NoteEntity>>

    @Query("UPDATE notes SET synced_at = :ts WHERE id IN (:ids)")
    suspend fun markSynced(ids: List<Long>, ts: Long)
}
