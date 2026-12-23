package cn.go2china.android

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.trips.AndroidReminderNotificationScheduler
import cn.go2china.android.hk.trips.ReminderContracts
import cn.go2china.android.hk.trips.ReminderFireHandler
import cn.go2china.android.hk.trips.Roadbook
import cn.go2china.android.hk.trips.Trips
import cn.go2china.android.hk.trips.roadbookKey
import java.io.File
import java.lang.ref.WeakReference

internal const val HK_REMINDER_RECEIVER_CLASS = "cn.go2china.android.ReminderNotificationReceiver"
internal const val HK_REMINDER_ACTIVITY_CLASS = "cn.go2china.android.HongKongActivity"

internal fun hkReminderScheduler(context: Context): AndroidReminderNotificationScheduler =
    AndroidReminderNotificationScheduler(
        context = context,
        receiverClassName = HK_REMINDER_RECEIVER_CLASS,
        activityClassName = HK_REMINDER_ACTIVITY_CLASS,
    )

/** Tracks the live authenticated `hk` session without leaking an Activity or Context. */
internal object HkActiveSessionRegistry {
    @Volatile private var activeClient: WeakReference<HkClient>? = null

    fun set(client: HkClient?) {
        activeClient = client?.let(::WeakReference)
    }

    fun current(): HkClient? = activeClient?.get()?.takeIf { it.isCurrent() }

    fun clear() {
        activeClient = null
    }
}

/**
 * `hk`-only alarm receiver that re-validates session liveness and encrypted local alert choices
 * fail-closed before posting any OS notification. Never compiled into `hkProbe`.
 */
class ReminderNotificationReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != ReminderContracts.ACTION_FIRE) return
        val client = HkActiveSessionRegistry.current()
        if (client == null) {
            ReminderFireHandler.onReceive(
                context = context,
                intent = intent,
                currentScope = null,
                mutedKinds = emptySet(),
                dismissedIds = emptyMap(),
                activityClassName = "cn.go2china.android.HongKongActivity",
            )
            return
        }
        val choices = try {
            val api = Trips(client)
            val vault = Roadbook(
                api = api,
                directory = File(context.applicationContext.noBackupFilesDir, "travel-books"),
                key = ::roadbookKey,
            )
            vault.alertChoices()
        } catch (_: Exception) {
            // Fail closed: unreadable mute/dismiss preferences must never allow delivery.
            return
        }
        if (!client.isCurrent()) return
        ReminderFireHandler.onReceive(
            context = context,
            intent = intent,
            currentScope = client.scope,
            mutedKinds = choices.muted,
            dismissedIds = choices.dismissed,
            activityClassName = "cn.go2china.android.HongKongActivity",
        )
    }
}
