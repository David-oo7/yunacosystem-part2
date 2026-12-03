package com.yuna.launcher.data.local

import androidx.room.ColumnInfo
import androidx.room.Entity
import androidx.room.ForeignKey
import androidx.room.Index
import androidx.room.PrimaryKey
import com.yuna.launcher.domain.model.AssistantSettings
import com.yuna.launcher.domain.model.ChatMessage
import com.yuna.launcher.domain.model.Conversation
import com.yuna.launcher.domain.model.FavoriteApp
import com.yuna.launcher.domain.model.MessageRole
import com.yuna.launcher.domain.model.Note
import com.yuna.launcher.domain.model.ReplySource
import com.yuna.launcher.domain.model.Reminder
import com.yuna.launcher.domain.model.UserPreference

/** Suhbat sessiyasi. */
@Entity(
    tableName = "conversations",
    indices = [Index(value = ["updated_at"])],
)
data class ConversationEntity(
    @PrimaryKey(autoGenerate = true) val id: Long = 0L,
    val title: String,
    @ColumnInfo(name = "created_at") val createdAt: Long,
    @ColumnInfo(name = "updated_at") val updatedAt: Long,
)

/** Bitta suhbat xabati. */
@Entity(
    tableName = "chat_messages",
    foreignKeys = [
        ForeignKey(
            entity = ConversationEntity::class,
            parentColumns = ["id"],
            childColumns = ["conversation_id"],
            onDelete = ForeignKey.CASCADE,
        )
    ],
    indices = [Index(value = ["conversation_id"])],
)
data class ChatMessageEntity(
    @PrimaryKey(autoGenerate = true) val id: Long = 0L,
    @ColumnInfo(name = "conversation_id") val conversationId: Long,
    /** user | assistant | system */
    val role: String,
    val text: String,
    @ColumnInfo(name = "created_at") val createdAt: Long,
    /** online | offline | command | error */
    val source: String = ReplySource.OFFLINE.name.lowercase(),
)

/** Kalit-qiymot prefereansiyalari (faol suhbat, oxirgi qidiruv, h.k.). */
@Entity(tableName = "user_preferences")
data class UserPreferenceEntity(
    @PrimaryKey val key: String,
    val value: String,
    @ColumnInfo(name = "updated_at") val updatedAt: Long,
)

/** Bosh ekrandagi sevimli ilova. */
@Entity(tableName = "favorite_apps")
data class FavoriteAppEntity(
    @PrimaryKey @ColumnInfo(name = "package_name") val packageName: String,
    val label: String,
    val position: Int,
)

/** Bitta qatorli sozlamalar jadvali (id = 1). */
@Entity(tableName = "assistant_settings")
data class AssistantSettingsEntity(
    @PrimaryKey val id: Int = 1,
    @ColumnInfo(name = "ai_base_url") val aiBaseUrl: String,
    @ColumnInfo(name = "ai_model") val aiModel: String,
    @ColumnInfo(name = "timeout_ms") val timeoutMs: Int,
    @ColumnInfo(name = "user_name") val userName: String,
    @ColumnInfo(name = "character_scale") val characterScale: Float,
    @ColumnInfo(name = "animations_enabled") val animationsEnabled: Boolean,
    @ColumnInfo(name = "voice_reply_enabled") val voiceReplyEnabled: Boolean,
    @ColumnInfo(name = "speech_rate") val speechRate: Float,
    @ColumnInfo(name = "speech_pitch") val speechPitch: Float,
    @ColumnInfo(name = "edge_tts_enabled") val edgeTtsEnabled: Boolean = true,
    @ColumnInfo(name = "headset_mic_enabled") val headsetMicEnabled: Boolean = true,
    @ColumnInfo(name = "hands_free_enabled") val handsFreeEnabled: Boolean = false,
    @ColumnInfo(name = "bt_headset_audio_enabled") val btHeadsetAudioEnabled: Boolean = true,
    val background: String,
    @ColumnInfo(name = "character_position") val characterPosition: String =
        AssistantSettings.POSITION_CENTER,
    @ColumnInfo(name = "onboarding_done") val onboardingDone: Boolean,
    @ColumnInfo(name = "privacy_notice_seen") val privacyNoticeSeen: Boolean,
    @ColumnInfo(name = "context_messages") val contextMessages: Int,
    @ColumnInfo(name = "ai_provider") val aiProvider: String = "atria",
    @ColumnInfo(name = "ai_failover_enabled") val aiFailoverEnabled: Boolean = true,
    @ColumnInfo(name = "wake_word_enabled") val wakeWordEnabled: Boolean = false,
    @ColumnInfo(name = "wake_gray_recheck") val wakeGrayRecheck: Boolean = true,
    @ColumnInfo(name = "auth_sensitive_required") val authSensitiveRequired: Boolean = true,
    @ColumnInfo(name = "hub_enabled") val hubEnabled: Boolean = false,
    @ColumnInfo(name = "hub_host") val hubHost: String = "",
    @ColumnInfo(name = "hub_port") val hubPort: Int = 8790,
    @ColumnInfo(name = "hub_user_id") val hubUserId: String = "",
)

/** Mahalliy eslatma (AlarmManager bilan ishlaydi, internet shart emas). */
@Entity(tableName = "reminders")
data class ReminderEntity(
    @PrimaryKey(autoGenerate = true) val id: Long = 0L,
    val text: String,
    @ColumnInfo(name = "time_at") val timeAt: Long,
    @ColumnInfo(name = "repeat_daily") val repeatDaily: Boolean = false,
)

/**
 * Mahalliy xotira (note) - "eslab qol" buyrug'i bilan saqlanadi va Tailscale
 * ulanganda MEM_PUSH orqali laptopga uzatiladi. [syncedAt]=0 -> hali yuborilmagan.
 */
@Entity(tableName = "notes")
data class NoteEntity(
    @PrimaryKey(autoGenerate = true) val id: Long = 0L,
    val text: String,
    @ColumnInfo(name = "created_at") val createdAt: Long,
    @ColumnInfo(name = "synced_at") val syncedAt: Long = 0L,
)

// ---------------------------------------------------------------------------
// Entity <-> domain mapper-lari
// ---------------------------------------------------------------------------

fun ConversationEntity.toDomain() = Conversation(id, title, createdAt, updatedAt)

fun Conversation.toEntity() = ConversationEntity(id, title, createdAt, updatedAt)

fun ChatMessageEntity.toDomain() = ChatMessage(
    id = id,
    conversationId = conversationId,
    role = MessageRole.entries.firstOrNull { it.name.lowercase() == role } ?: MessageRole.USER,
    text = text,
    createdAt = createdAt,
    source = ReplySource.entries.firstOrNull { it.name.lowercase() == source }
        ?: ReplySource.OFFLINE,
)

fun ChatMessage.toEntity() = ChatMessageEntity(
    id = id,
    conversationId = conversationId,
    role = role.name.lowercase(),
    text = text,
    createdAt = createdAt,
    source = source.name.lowercase(),
)

fun UserPreferenceEntity.toDomain() = UserPreference(key, value, updatedAt)

fun ReminderEntity.toDomain() = Reminder(id = id, text = text, timeAt = timeAt, repeatDaily = repeatDaily)

fun Reminder.toEntity() = ReminderEntity(id = id, text = text, timeAt = timeAt, repeatDaily = repeatDaily)

fun NoteEntity.toDomain() = Note(id = id, text = text, createdAt = createdAt, syncedAt = syncedAt)

fun FavoriteAppEntity.toDomain() = FavoriteApp(packageName, label, position)

fun AssistantSettingsEntity.toDomain() = AssistantSettings(
    aiBaseUrl = aiBaseUrl,
    aiModel = aiModel,
    timeoutMs = timeoutMs,
    userName = userName,
    characterScale = characterScale,
    animationsEnabled = animationsEnabled,
    voiceReplyEnabled = voiceReplyEnabled,
    speechRate = speechRate,
    speechPitch = speechPitch,
    edgeTtsEnabled = edgeTtsEnabled,
    headsetMicEnabled = headsetMicEnabled,
    handsFreeEnabled = handsFreeEnabled,
    btHeadsetAudioEnabled = btHeadsetAudioEnabled,
    background = background,
    characterPosition = AssistantSettings.normalizePosition(characterPosition),
    onboardingDone = onboardingDone,
    privacyNoticeSeen = privacyNoticeSeen,
    contextMessages = contextMessages,
    aiProvider = aiProvider,
    aiFailoverEnabled = aiFailoverEnabled,
    wakeWordEnabled = wakeWordEnabled,
    wakeGrayRecheck = wakeGrayRecheck,
    authSensitiveRequired = authSensitiveRequired,
    hubEnabled = hubEnabled,
    hubHost = hubHost,
    hubPort = hubPort,
    hubUserId = hubUserId,
)

fun AssistantSettings.toEntity() = AssistantSettingsEntity(
    id = 1,
    aiBaseUrl = aiBaseUrl,
    aiModel = aiModel,
    timeoutMs = timeoutMs,
    userName = userName,
    characterScale = characterScale,
    animationsEnabled = animationsEnabled,
    voiceReplyEnabled = voiceReplyEnabled,
    speechRate = speechRate,
    speechPitch = speechPitch,
    edgeTtsEnabled = edgeTtsEnabled,
    headsetMicEnabled = headsetMicEnabled,
    handsFreeEnabled = handsFreeEnabled,
    btHeadsetAudioEnabled = btHeadsetAudioEnabled,
    background = background,
    characterPosition = AssistantSettings.normalizePosition(characterPosition),
    onboardingDone = onboardingDone,
    privacyNoticeSeen = privacyNoticeSeen,
    contextMessages = contextMessages,
    aiProvider = aiProvider,
    aiFailoverEnabled = aiFailoverEnabled,
    wakeWordEnabled = wakeWordEnabled,
    wakeGrayRecheck = wakeGrayRecheck,
    authSensitiveRequired = authSensitiveRequired,
    hubEnabled = hubEnabled,
    hubHost = hubHost,
    hubPort = hubPort,
    hubUserId = hubUserId,
)
