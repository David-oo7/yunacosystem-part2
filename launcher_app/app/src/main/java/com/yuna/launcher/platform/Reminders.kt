package com.yuna.launcher.platform

import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import android.util.Log
import androidx.core.app.NotificationCompat
import com.yuna.launcher.R
import com.yuna.launcher.data.local.toDomain
import com.yuna.launcher.domain.model.Reminder
import com.yuna.launcher.launcher.LauncherActivity
import com.yuna.launcher.launcher.YunaApplication
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

/**
 * Mahalliy eslatmalar jadvali - BUTUNLAY LOKAL ishlaydi (internet shart emas):
 *  - har bir eslatma uchun AlarmManager'da bitta alarm (imkan bo'lsa exact,
 *    Doze rejimida ham deyarli o'z vaqtida);
 *  - [ReminderReceiver] vaqti kelganda bildirishnoma ko'rsatadi, kunlik
 *    takrorlanuvchini keyingi kunga suradi;
 *  - [BootReceiver] telefon o'chgandan keyin alarmlarni qayta tiklaydi
 *    (AlarmManager alarmlari reboot'da o'chib ketadi).
 *
 * Android 12+ (API 31): "soatlar va eslatmalar" ilovalari uchun
 * SCHEDULE_EXACT_ALARM ruxsati so'raladi; berilmasa noexact rejimga
 * tushadi (Doze'da ~15 daqiqagacha kechikishi mumkin) - UI'da ogohlantiriladi.
 */
class ReminderScheduler(private val context: Context) {

    private val alarmManager: AlarmManager? =
        context.applicationContext.getSystemService(AlarmManager::class.java)

    /** Eslatmani belgilangan vaqtga (yoki o'tgan kunlik takrorlovchisini keyingi kunga) qo'yadi. */
    fun schedule(reminder: Reminder) {
        val am = alarmManager ?: return
        var timeAt = reminder.timeAt
        if (timeAt <= System.currentTimeMillis()) {
            if (!reminder.repeatDaily) return // o'tib ketgan bir martalik - alarm sozlamaymiz
            timeAt = Reminder.nextRepeatAfter(timeAt, System.currentTimeMillis())
        }
        runCatching {
            val pi = pendingIntent(reminder, timeAt)
            if (canScheduleExact()) {
                // setAlarmClock - Doze/tejamkor rejimdan ham mustaqil eng ishonchli
                // yo'l (foydalanuvchi eslatmasi aynan shunday alarm hisoblanadi).
                am.setAlarmClock(AlarmManager.AlarmClockInfo(timeAt, pi), pi)
            } else {
                // Aniq alarm ruxsati yo'q - baribir uyg'otadigan noexact alarm
                // (Doze'da ~15 daqiqagacha kechikishi mumkin).
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, timeAt, pi)
            }
        }.onFailure { Log.w(TAG, "Alarm sozlanmadi (id=${reminder.id})", it) }
    }

    fun cancel(id: Long) {
        val am = alarmManager ?: return
        runCatching { am.cancel(pendingIntentForCancel(id)) }
    }

    /** Foydalanuvchi bildirishnomalarni yoqqanmi (Android 13+ POST_NOTIFICATIONS). */
    fun notificationsEnabled(): Boolean {
        val nm = context.applicationContext.getSystemService(NotificationManager::class.java)
        return nm != null && nm.areNotificationsEnabled()
    }

    /** Android 12+: exact alarm ruxsati (berilmasa noexact'ga tushamiz). */
    fun canScheduleExact(): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return true
        val am = alarmManager ?: return false
        return runCatching { am.canScheduleExactAlarms() }.getOrDefault(false)
    }

    /** Sozlamalardagi "app alarms" sahifasi (Android 12+). */
    fun exactAlarmSettingsIntent(): Intent? {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return null
        return Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM)
            .setData(Uri.fromParts("package", context.applicationContext.packageName, null))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }

    private fun pendingIntent(reminder: Reminder, triggerAt: Long): PendingIntent =
        PendingIntent.getBroadcast(
            context.applicationContext,
            reminder.id.toInt(),
            Intent(context.applicationContext, ReminderReceiver::class.java).apply {
                action = ACTION_REMIND
                putExtra(EXTRA_ID, reminder.id)
                putExtra(EXTRA_TEXT, reminder.text)
                putExtra(EXTRA_TIME_AT, triggerAt)
                putExtra(EXTRA_REPEAT, reminder.repeatDaily)
            },
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

    private fun pendingIntentForCancel(id: Long): PendingIntent =
        PendingIntent.getBroadcast(
            context.applicationContext,
            id.toInt(),
            Intent(context.applicationContext, ReminderReceiver::class.java).apply {
                action = ACTION_REMIND
            },
            PendingIntent.FLAG_NO_CREATE or PendingIntent.FLAG_IMMUTABLE,
        ) ?: PendingIntent.getBroadcast(
            context.applicationContext,
            id.toInt(),
            Intent(context.applicationContext, ReminderReceiver::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

    companion object {
        private const val TAG = "YunaReminders"
        const val ACTION_REMIND = "com.yuna.launcher.action.REMIND"
        const val EXTRA_ID = "reminder_id"
        const val EXTRA_TEXT = "reminder_text"
        const val EXTRA_TIME_AT = "reminder_time_at"
        const val EXTRA_REPEAT = "reminder_repeat"
        const val CHANNEL_ID = "yuna_reminders"

        /** Eslatma bildirishnomasini ko'rsatish (receiver va UI-testlardan chaqiriladi). */
        fun notifyNow(context: Context, id: Long, text: String) {
            val app = context.applicationContext
            val nm = app.getSystemService(NotificationManager::class.java) ?: return
            val channel = NotificationChannel(
                CHANNEL_ID,
                "Eslatmalar",
                NotificationManager.IMPORTANCE_HIGH,
            ).apply { description = "Yuna mahalliy eslatmalari" }
            nm.createNotificationChannel(channel)

            val tap = PendingIntent.getActivity(
                app,
                id.toInt(),
                Intent(app, LauncherActivity::class.java)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            val notification = NotificationCompat.Builder(app, CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_notification_bell)
                .setContentTitle("Yuna eslatmasi")
                .setContentText(text)
                .setStyle(NotificationCompat.BigTextStyle().bigText(text))
                .setAutoCancel(true)
                .setContentIntent(tap)
                .build()
            runCatching { nm.notify((1000 + id).toInt(), notification) }
                .onFailure { Log.w(TAG, "Bildirishnoma ko'rsatilmadi (ruxsat yo'qmi?)", it) }
        }
    }
}

/** Alarm vaqti kelganda ishga tushadi: bildirishnoma + (agar kunlik bo'lsa) keyingi kunga surish. */
class ReminderReceiver : BroadcastReceiver() {

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != ReminderScheduler.ACTION_REMIND) return
        val id = intent.getLongExtra(ReminderScheduler.EXTRA_ID, -1L)
        if (id < 0) return
        val text = intent.getStringExtra(ReminderScheduler.EXTRA_TEXT).orEmpty()
        val timeAt = intent.getLongExtra(ReminderScheduler.EXTRA_TIME_AT, 0L)
        val repeat = intent.getBooleanExtra(ReminderScheduler.EXTRA_REPEAT, false)

        ReminderScheduler.notifyNow(context, id, text)

        if (repeat) {
            val pending = goAsync()
            CoroutineScope(SupervisorJob() + Dispatchers.Default).launch {
                runCatching {
                    val graph = (context.applicationContext as? YunaApplication)?.graph
                        ?: return@launch
                    val next = Reminder.nextRepeatAfter(timeAt, System.currentTimeMillis())
                    graph.database.reminderDao().updateTime(id, next)
                    graph.database.reminderDao().byId(id)?.let {
                        graph.reminderScheduler.schedule(it.toDomain())
                    }
                }.onFailure { Log.w("YunaReminders", "Takrorlash surilmadi", it) }
                pending.finish()
            }
        }
    }
}

/**
 * Reboot / ilova yangilanganidan keyin alarmlarni qayta tiklaydi.
 * O'tib ketgan bir martalik eslatmalarni kech bo'lsa ham ko'rsatadi
 * (foydalanuvchi ularni yo'qotib qo'ymasligi uchun).
 */
class BootReceiver : BroadcastReceiver() {

    override fun onReceive(context: Context, intent: Intent) {
        when (intent.action) {
            Intent.ACTION_BOOT_COMPLETED,
            Intent.ACTION_MY_PACKAGE_REPLACED,
            -> Unit
            else -> return
        }
        val pending = goAsync()
        CoroutineScope(SupervisorJob() + Dispatchers.Default).launch {
            runCatching {
                val graph = (context.applicationContext as? YunaApplication)?.graph
                    ?: return@launch
                val dao = graph.database.reminderDao()
                val now = System.currentTimeMillis()
                dao.all().forEach { row ->
                    val reminder = row.toDomain()
                    if (reminder.timeAt <= now) {
                        if (reminder.repeatDaily) {
                            val next = Reminder.nextRepeatAfter(reminder.timeAt, now)
                            dao.updateTime(reminder.id, next)
                            graph.reminderScheduler.schedule(reminder.copy(timeAt = next))
                        } else {
                            // kechikkan eslatmani yig'ib olamiz
                            ReminderScheduler.notifyNow(context, reminder.id, reminder.text)
                        }
                    } else {
                        graph.reminderScheduler.schedule(reminder)
                    }
                }
                // "Yuna" uyg'otish so'zi yoqilgan bo'lsa - tinglagichni ham
                // qayta tiklaymiz (reboot'da fon xizmatlar o'chib ketadi).
                if (graph.settingsRepository.settings.value.wakeWordEnabled) {
                    runCatching { com.yuna.launcher.voice.WakeService.start(context) }
                }
            }.onFailure { Log.w("YunaReminders", "Reboot'da tiklanmadi", it) }
            pending.finish()
        }
    }
}
