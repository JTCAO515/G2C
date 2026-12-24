package cn.go2china.android.hk.trips

import android.Manifest
import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import cn.go2china.android.shell.LocalAppNavigation
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import java.time.Duration
import java.time.Instant
import java.time.ZoneId

/**
 * Android local notification adapter for the `hk` variant.
 * Never requests permissions itself and never schedules exact alarms (uses setAndAllowWhileIdle).
 * `hkProbe` must never instantiate this adapter — it uses ProbeReminderRegistry instead.
 */
internal class AndroidReminderNotificationScheduler(
    private val context: Context,
    private val receiverClassName: String? = null,
    private val activityClassName: String? = null,
) : ReminderNotificationScheduler {
    private val appContext = context.applicationContext
    private val manager get() = appContext.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager
    private val alarmManager get() = appContext.getSystemService(Context.ALARM_SERVICE) as? AlarmManager
    private val prefs get() = appContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    fun ensureChannel(zh: Boolean = true) {
        val nm = manager ?: return
        val existing = nm.getNotificationChannel(ReminderContracts.CHANNEL_ID)
        if (existing != null) return
        val name = if (zh) ReminderContracts.CHANNEL_NAME_ZH else ReminderContracts.CHANNEL_NAME_EN
        val channel = NotificationChannel(
            ReminderContracts.CHANNEL_ID,
            name,
            NotificationManager.IMPORTANCE_DEFAULT,
        ).apply {
            description = if (zh) "本机行程与景点放票提醒" else "Local trip and ticket release reminders"
        }
        nm.createNotificationChannel(channel)
    }

    override fun permissionState(): NotificationPermissionState {
        val nm = manager ?: return NotificationPermissionState.Unavailable
        if (Build.VERSION.SDK_INT >= 33 &&
            appContext.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            return NotificationPermissionState.Denied
        }
        if (!nm.areNotificationsEnabled()) return NotificationPermissionState.Denied
        val channel = nm.getNotificationChannel(ReminderContracts.CHANNEL_ID)
        if (channel != null && channel.importance == NotificationManager.IMPORTANCE_NONE) {
            return NotificationPermissionState.ChannelDisabled
        }
        return NotificationPermissionState.Granted
    }

    @Synchronized
    override fun schedule(item: ScheduledReminder, now: Instant, zone: ZoneId): ScheduleOutcome {
        val permission = permissionState()
        if (permission != NotificationPermissionState.Granted) {
            return ScheduleOutcome.Denied(permission)
        }
        if (item.deepLink.isExpired(now) || item.deepLink.isStaleDay(now, zone) || !item.expiresAt.isAfter(now)) {
            return ScheduleOutcome.Expired
        }
        val current = loadAccount(item.accountScopeHash)
        if (current.none { it.id == item.id } && current.size >= ReminderContracts.MAX_PENDING_PER_ACCOUNT) {
            return ScheduleOutcome.LimitReached
        }
        ensureChannel()
        val updated = current.filterNot { it.id == item.id } + item
        if (!saveAccount(item.accountScopeHash, updated)) {
            return ScheduleOutcome.Failed("persist_failed")
        }
        val fireIntent = buildFireIntent(item)
        val pendingIntent = PendingIntent.getBroadcast(
            appContext,
            item.notificationIntId,
            fireIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        return try {
            val triggerMillis = maxOf(now.toEpochMilli(), item.triggerAt.toEpochMilli())
            val am = alarmManager
            if (am != null) {
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerMillis, pendingIntent)
            }
            ScheduleOutcome.Scheduled(item.id, item.deepLink)
        } catch (_: SecurityException) {
            ScheduleOutcome.Denied(NotificationPermissionState.Denied)
        }
    }

    @Synchronized
    override fun cancel(id: String, accountScope: String): Boolean {
        if (accountScope.isBlank()) return false
        val hash = ReminderIds.accountHash(accountScope)
        val current = loadAccount(hash)
        val target = current.singleOrNull { it.id == id } ?: return false
        cancelSystem(target)
        saveAccount(hash, current.filterNot { it.id == id })
        return true
    }

    @Synchronized
    override fun cancelForKind(kind: Kind, accountScope: String): Int {
        if (accountScope.isBlank()) return 0
        val hash = ReminderIds.accountHash(accountScope)
        val current = loadAccount(hash)
        val (matched, remaining) = current.partition { it.kind == kind }
        matched.forEach(::cancelSystem)
        saveAccount(hash, remaining)
        return matched.size
    }

    @Synchronized
    override fun cancelAllForAccount(accountScope: String): Int {
        if (accountScope.isBlank()) return 0
        val hash = ReminderIds.accountHash(accountScope)
        val current = loadAccount(hash)
        current.forEach(::cancelSystem)
        prefs.edit().remove(hash).apply()
        return current.size
    }

    @Synchronized
    override fun pending(accountScope: String): List<ScheduledReminder> {
        if (accountScope.isBlank()) return emptyList()
        return loadAccount(ReminderIds.accountHash(accountScope))
    }

    override fun deliver(id: String, accountScope: String, now: Instant, zone: ZoneId): Boolean {
        if (permissionState() != NotificationPermissionState.Granted || accountScope.isBlank()) return false
        val hash = ReminderIds.accountHash(accountScope)
        val item = loadAccount(hash).singleOrNull { it.id == id } ?: return false
        if (item.deepLink.isExpired(now) || item.deepLink.isStaleDay(now, zone) || !item.expiresAt.isAfter(now)) {
            cancel(id, accountScope)
            return false
        }
        return postNotification(item)
    }

    private fun buildFireIntent(item: ScheduledReminder): Intent = Intent(ReminderContracts.ACTION_FIRE).apply {
        setPackage(appContext.packageName)
        if (!receiverClassName.isNullOrBlank()) setClassName(appContext.packageName, receiverClassName)
        putExtra(ReminderContracts.EXTRA_PAYLOAD, item.deepLink.encode())
        putExtra(ReminderContracts.EXTRA_NOTIFICATION_ID, item.notificationIntId)
    }

    private fun postNotification(item: ScheduledReminder): Boolean {
        val nm = manager ?: return false
        ensureChannel()
        val openIntent = Intent(ReminderContracts.ACTION_OPEN).apply {
            setPackage(appContext.packageName)
            if (!activityClassName.isNullOrBlank()) setClassName(appContext.packageName, activityClassName)
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            putExtra(ReminderContracts.EXTRA_PAYLOAD, item.deepLink.encode())
        }
        val contentIntent = PendingIntent.getActivity(
            appContext,
            item.notificationIntId,
            openIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val notification = Notification.Builder(appContext, ReminderContracts.CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_popup_reminder)
            .setContentTitle(item.title)
            .setContentText(item.body)
            .setAutoCancel(true)
            .setContentIntent(contentIntent)
            .build()
        return try {
            nm.notify(item.notificationIntId, notification)
            true
        } catch (_: SecurityException) {
            false
        }
    }

    private fun cancelSystem(item: ScheduledReminder) {
        manager?.cancel(item.notificationIntId)
        val pendingIntent = PendingIntent.getBroadcast(
            appContext,
            item.notificationIntId,
            buildFireIntent(item),
            PendingIntent.FLAG_NO_CREATE or PendingIntent.FLAG_IMMUTABLE,
        )
        if (pendingIntent != null) {
            alarmManager?.cancel(pendingIntent)
            pendingIntent.cancel()
        }
    }

    private fun loadAccount(accountHash: String): List<ScheduledReminder> {
        val raw = prefs.getString(accountHash, null) ?: return emptyList()
        return try {
            val array = JSONArray(raw)
            buildList {
                for (i in 0 until array.length()) {
                    ScheduledReminder.decode(array.getString(i))?.let(::add)
                }
            }
        } catch (_: Exception) {
            emptyList()
        }
    }

    private fun saveAccount(accountHash: String, items: List<ScheduledReminder>): Boolean {
        val array = JSONArray()
        items.forEach { array.put(it.encode()) }
        return prefs.edit().putString(accountHash, array.toString()).commit()
    }

    companion object {
        private const val PREFS_NAME = "g2c_trip_reminder_schedule"
    }
}

/**
 * Entry point for Wave 2's `hk`-only BroadcastReceiver to safely validate and deliver fired alarms.
 */
internal object ReminderFireHandler {
    fun onReceive(
        context: Context,
        intent: Intent,
        currentScope: String?,
        mutedKinds: Set<Kind>,
        dismissedIds: Map<String, Instant>,
        activityClassName: String? = null,
        now: Instant = Instant.now(),
        zone: ZoneId = REMINDER_CHINA_ZONE,
    ): Boolean {
        if (intent.action != ReminderContracts.ACTION_FIRE) return false
        val scope = currentScope?.takeIf { it.isNotBlank() } ?: return false
        val payload = intent.getStringExtra(ReminderContracts.EXTRA_PAYLOAD) ?: return false
        val link = ReminderDeepLink.decode(payload) ?: return false
        if (!link.matchesAccount(scope)) return false
        if (link.kind in mutedKinds) return false
        if (dismissedIds[link.reminderId]?.isAfter(now) == true) return false
        if (link.isExpired(now) || link.isStaleDay(now, zone)) return false
        val scheduler = AndroidReminderNotificationScheduler(context, activityClassName = activityClassName)
        val id = if (link.targetType == ReminderTargetType.SightBooking) {
            ReminderIds.forSightBooking(scope, link.stopId, link.scheduledDay)
        } else {
            ReminderIds.forTripReminder(scope, link.reminderId)
        }
        return scheduler.deliver(id, scope, now, zone)
    }
}

/** Host-registered scheduler factory so shared `debug` code never references `hk`-only component names. */
internal object ReminderSchedulerHost {
    @Volatile var factory: ((Context) -> ReminderNotificationScheduler)? = null
}

@Composable
internal fun rememberReminderScheduler(isProbe: Boolean): ReminderNotificationScheduler {
    val context = LocalContext.current
    val useProbe = isProbe || context.packageName.endsWith(".hkprobe")
    return remember(useProbe, context) {
        if (useProbe) ProbeReminderRegistry.scheduler
        else ReminderSchedulerHost.factory?.invoke(context)
            ?: AndroidReminderNotificationScheduler(context)
    }
}

internal fun NotificationPermissionState.statusText(zh: Boolean, isProbe: Boolean): String = when (this) {
    NotificationPermissionState.Granted ->
        if (isProbe) { if (zh) "模拟已授权（hkProbe 零权限）" else "Simulated granted (hkProbe zero permission)" }
        else { if (zh) "已允许系统通知" else "Notifications allowed" }
    NotificationPermissionState.Denied ->
        if (zh) "通知权限未开启" else "Notifications denied"
    NotificationPermissionState.ChannelDisabled ->
        if (zh) "通知渠道已关闭" else "Notification channel disabled"
    NotificationPermissionState.Unavailable ->
        if (zh) "当前设备通知不可用" else "Notifications unavailable"
}

internal fun ScheduleOutcome.messageText(zh: Boolean): String = when (this) {
    is ScheduleOutcome.Scheduled -> if (zh) "已在本机调度提醒通知" else "Local reminder notification scheduled"
    is ScheduleOutcome.Denied -> if (zh) "未开启通知权限，仅在应用内显示" else "Notifications denied. In-app card only."
    ScheduleOutcome.Muted -> if (zh) "该类别已静音，未调度通知" else "Category muted. Notification not scheduled."
    ScheduleOutcome.Expired -> if (zh) "提醒已过期或跨日失效，未调度" else "Reminder expired or past its date."
    ScheduleOutcome.InvalidSession -> if (zh) "会话已变化，未调度" else "Session changed. Not scheduled."
    ScheduleOutcome.LimitReached -> if (zh) "已达本机提醒上限（60 条）" else "Local reminder limit reached (60)."
    is ScheduleOutcome.Failed -> if (zh) "调度失败，请重试" else "Could not schedule reminder. Try again."
}

@Composable
internal fun visibleReminders(api: Trips, rows: List<Reminder>): List<Reminder> {
    var visible by remember(rows) { mutableStateOf(rows.filter { it.expires > api.clock() }) }
    LaunchedEffect(rows) {
        while (visible.isNotEmpty()) {
            val wait = Duration.between(api.clock(), visible.minOf { it.expires }).toMillis()
            delay(wait.coerceIn(1L, 30_000L))
            visible = visible.filter { it.expires > api.clock() }
        }
    }
    return visible
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
internal fun TripReminderPanel(
    api: Trips, journey: Journey, vault: Roadbook, guide: TripGuide?, language: String, busy: Boolean,
    read: (() -> String) -> Unit, refresh: () -> Unit, confirm: (Prompt) -> Unit,
    jump: (ReminderTarget) -> Unit,
    scheduler: ReminderNotificationScheduler? = null,
    pendingDeepLink: String? = null,
    onConsumeDeepLink: () -> Unit = {},
) {
    val zh = language == "zh"
    val context = LocalContext.current
    val nav = LocalAppNavigation.current
    val isProbe = nav.isProbe || context.packageName.endsWith(".hkprobe")
    val uiScope = rememberCoroutineScope()
    val defaultScheduler = rememberReminderScheduler(isProbe)
    val activeScheduler = scheduler ?: defaultScheduler
    val cardsViewport = remember { BringIntoViewRequester() }
    val bannerViewport = remember { BringIntoViewRequester() }
    LaunchedEffect(api.scope, isProbe) {
        if (isProbe) ProbeReminderRegistry.syncAccount(api.scope)
    }

    fun onMain(update: () -> Unit) {
        uiScope.launch {
            withContext(Dispatchers.Main) { update() }
        }
    }

    fun title(kind: Kind) = if (kind == Kind.closed_day) {
        if (zh) "闭馆提醒" else "Closures"
    } else if (zh) "放票提醒" else "Ticket releases"

    val board = remember(api, guide, language, activeScheduler) { TripAlerts(journey, vault, activeScheduler) }
    var choices by remember(api) { mutableStateOf<AlertChoices?>(null) }
    var records by remember(board) { mutableStateOf<List<Reminder>?>(null) }
    var notice by remember(api, guide) { mutableStateOf<String?>(null) }
    var cardNotice by remember(api, guide) { mutableStateOf<Triple<String, String, Boolean>?>(null) }
    var scheduleTick by remember(api, guide) { mutableIntStateOf(0) }
    var permissionState by remember(activeScheduler, scheduleTick) {
        mutableStateOf(activeScheduler.permissionState())
    }

    LaunchedEffect(records) {
        if (!records.isNullOrEmpty()) {
            cardsViewport.bringIntoView()
        }
    }
    LaunchedEffect(cardNotice) {
        if (cardNotice != null) {
            bannerViewport.bringIntoView()
        }
    }

    fun handleDeepLink(rawPayload: String, sourceReminderId: String? = null) {
        val currentGuide = guide
        if (currentGuide == null) {
            val msg = if (zh) "请先读取当前出行后再核对提醒跳转。" else "Load the current trip before opening a reminder link."
            notice = msg
            if (sourceReminderId != null) cardNotice = Triple(sourceReminderId, msg, true)
            return
        }
        read {
            when (val result = board.resolveDeepLink(rawPayload, currentGuide)) {
                is ReminderRouteResult.Navigate -> onMain {
                    notice = null
                    cardNotice = null
                    runCatching { jump(result.target) }
                }
                is ReminderRouteResult.OpenSightBooking -> onMain {
                    val msg = ReminderRouteRejection.UnsupportedKind.let { if (zh) it.zh else it.en }
                    notice = msg
                    if (sourceReminderId != null) cardNotice = Triple(sourceReminderId, msg, true)
                }
                is ReminderRouteResult.Rejected -> onMain {
                    val msg = if (zh) result.detailZh else result.detailEn
                    notice = msg
                    if (sourceReminderId != null) cardNotice = Triple(sourceReminderId, msg, true)
                }
            }
            ""
        }
    }

    LaunchedEffect(pendingDeepLink, guide) {
        val raw = pendingDeepLink ?: return@LaunchedEffect
        if (guide != null) {
            handleDeepLink(raw)
            onConsumeDeepLink()
        }
    }

    fun settings() = read {
        val loadedChoices = vault.alertChoices()
        val loadedPermission = activeScheduler.permissionState()
        onMain {
            choices = loadedChoices
            permissionState = loadedPermission
        }
        ""
    }
    var attempted by remember(api) { mutableStateOf(false) }
    LaunchedEffect(api, busy) {
        if (!attempted && !busy) {
            attempted = true
            settings()
        }
    }

    fun change(kind: Kind, mute: Boolean, record: Reminder? = null) {
        val label = title(kind)
        val body = if (mute) {
            if (zh) "本机上的当前账号将不再显示这类提醒，并取消已调度的本机通知。可在此恢复。" else
                "Hide this category and cancel its scheduled notifications for this account on this device. You can turn it back on here."
        } else if (zh) "下次读取提醒时会包含此类别。" else "Include this category the next time you check."
        confirm(Prompt(label, body, if (mute) (if (zh) "静音" else "Mute") else if (zh) "恢复" else "Unmute",
            updateJourney = false) {
            val updated = board.setMuted(kind, mute, record)
            onMain {
                choices = updated
                records = if (mute) records?.filter { it.kind != kind } else null
                cardNotice = null
                scheduleTick++
            }
            if (mute) (if (zh) "已静音并取消通知 · $label" else "Muted & cancelled · $label")
            else if (zh) "已恢复 · $label" else "Unmuted · $label"
        })
    }

    if (guide != null) SectionTitle(guide.title)
    Hint(if (isProbe) {
        if (zh) "hkProbe 零权限演示：使用内存模拟通知调度与回跳校验，不会申请或发送系统通知。"
        else "hkProbe zero-permission demo: uses in-memory scheduling and deep-link checks without OS notifications."
    } else {
        if (zh) "静音与调度仅保存在本机当前账号，不会上传。系统通知需授权后才投递。"
        else "Mute and schedule state stays on this device for this account only. OS alerts require permission."
    })
    Paper {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(if (zh) "通知权限状态" else "Notification permission")
                Hint(permissionState.statusText(zh, isProbe))
            }
            if (isProbe && activeScheduler is InMemoryReminderScheduler) {
                TextButton({
                    activeScheduler.simulatedPermission =
                        if (activeScheduler.simulatedPermission == NotificationPermissionState.Granted)
                            NotificationPermissionState.Denied else NotificationPermissionState.Granted
                    scheduleTick++
                    permissionState = activeScheduler.permissionState()
                }) {
                    Text(if (permissionState == NotificationPermissionState.Granted)
                        (if (zh) "模拟拒绝" else "Simulate denied") else if (zh) "模拟允许" else "Simulate granted")
                }
            }
        }
    }
    notice?.let { msg ->
        Text(msg, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
    }
    val state = choices
    if (state == null) {
        if (!busy) PlumButton(if (zh) "读取本机设置" else "Read local settings", click = ::settings)
    } else {
        if (guide == null) {
            PlumButton(if (zh) "读取当前出行" else "Read current journey", !busy, refresh)
        } else if (state.enabled.isNotEmpty()) {
            PlumButton(if (zh) "查看闭馆和放票提醒" else "Check closures and ticket releases", !busy) {
                records = null
                notice = null
                cardNotice = null
                read {
                    val found = board.load(guide, language)
                    api.active()
                    onMain {
                        records = found
                        scheduleTick++
                    }
                    ""
                }
            }
            records?.let { batch ->
                val rows = visibleReminders(api, batch)
                if (rows.isEmpty()) Hint(if (zh) "暂无有效提醒" else "No active reminders")
                Column(Modifier.fillMaxWidth().bringIntoViewRequester(cardsViewport),
                    verticalArrangement = Arrangement.spacedBy(12.dp)) {
                for (record in rows) {
                    val target = guide.reminderTarget(record) ?: continue
                    val day = target.day.number
                    val scheduled = remember(record, scheduleTick) { board.isNotificationScheduled(record) }
                    Paper {
                        SectionTitle(record.title ?: title(record.kind))
                        Hint("${record.day} · ${target.stop.name(zh)}")
                        record.body?.let { Text(it) }
                        Hint(if (scheduled) (if (zh) "状态：已调度本机通知" else "Status: local notification scheduled")
                            else if (zh) "状态：仅应用内卡片" else "Status: in-app card only")
                        Row(Modifier.fillMaxWidth()) {
                            TextButton({
                                read {
                                    if (scheduled) {
                                        board.cancelNotification(record)
                                        val msg = if (zh) "已取消本机通知" else "Local notification cancelled"
                                        onMain {
                                            scheduleTick++
                                            notice = msg
                                            cardNotice = Triple(record.dismissKey, msg, false)
                                        }
                                    } else {
                                        val outcome = board.scheduleNotification(record, language)
                                        val msg = outcome.messageText(zh)
                                        onMain {
                                            scheduleTick++
                                            notice = msg
                                            cardNotice = Triple(record.dismissKey, msg, outcome !is ScheduleOutcome.Scheduled)
                                        }
                                    }
                                    ""
                                }
                            }, Modifier.weight(1f), enabled = !busy) {
                                Text(
                                    if (scheduled) (if (zh) "取消通知" else "Cancel alert")
                                    else if (zh) "设为通知" else "Schedule alert",
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                            TextButton({
                                read {
                                    val resolvedTarget = board.target(record)
                                    onMain { runCatching { jump(resolvedTarget) } }
                                    ""
                                }
                            }, Modifier.weight(1f), enabled = !busy) {
                                Text(
                                    if (zh) "第 $day 天 · ${target.stop.zh}" else "Day $day · ${target.stop.en}",
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                        }
                        if (isProbe) {
                            Row(Modifier.fillMaxWidth()) {
                                TextButton({
                                    val payload = runCatching { board.buildDeepLink(record).encode() }.getOrNull()
                                    if (payload != null) handleDeepLink(payload, record.dismissKey)
                                }, Modifier.weight(1f), enabled = !busy) {
                                    Text(
                                        if (zh) "模拟通知回跳" else "Simulate tap",
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                }
                                TextButton({
                                    val wrongAccount = ReminderDeepLink.create(
                                        accountScope = "other-account-probe",
                                        tripId = guide.revision.tripId,
                                        dayIndex = target.day.number,
                                        stopId = target.stop.id,
                                        reminderId = record.dismissKey,
                                        kind = record.kind,
                                        scheduledDay = record.day,
                                        expiresAt = record.expires,
                                        tripVersion = guide.revision.version,
                                    ).encode()
                                    handleDeepLink(wrongAccount, record.dismissKey)
                                }, Modifier.weight(1f), enabled = !busy) {
                                    Text(
                                        if (zh) "模拟跨号拒跳" else "Wrong account",
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                }
                            }
                            Row(Modifier.fillMaxWidth()) {
                                TextButton({
                                    val expired = ReminderDeepLink.create(
                                        accountScope = guide.owner.scope,
                                        tripId = guide.revision.tripId,
                                        dayIndex = target.day.number,
                                        stopId = target.stop.id,
                                        reminderId = record.dismissKey,
                                        kind = record.kind,
                                        scheduledDay = record.day.minusDays(1),
                                        expiresAt = api.clock().minusSeconds(60),
                                        tripVersion = guide.revision.version,
                                    ).encode()
                                    handleDeepLink(expired, record.dismissKey)
                                }, Modifier.weight(1f), enabled = !busy) {
                                    Text(
                                        if (zh) "模拟过期拒跳" else "Expired link",
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                }
                                TextButton({
                                    val staleLink = ReminderDeepLink.create(
                                        accountScope = guide.owner.scope,
                                        tripId = guide.revision.tripId,
                                        dayIndex = target.day.number,
                                        stopId = target.stop.id,
                                        reminderId = record.dismissKey,
                                        kind = record.kind,
                                        scheduledDay = api.clock().atZone(REMINDER_CHINA_ZONE).toLocalDate().minusDays(1),
                                        expiresAt = record.expires,
                                        tripVersion = guide.revision.version,
                                    ).encode()
                                    handleDeepLink(staleLink, record.dismissKey)
                                }, Modifier.weight(1f), enabled = !busy) {
                                    Text(
                                        if (zh) "模拟跨日拒跳" else "Stale day",
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                }
                            }
                        }
                        cardNotice?.takeIf { it.first == record.dismissKey }?.let { (_, msg, isError) ->
                            Surface(
                                modifier = Modifier.fillMaxWidth().padding(top = 4.dp).bringIntoViewRequester(bannerViewport),
                                shape = RoundedCornerShape(10.dp),
                                color = if (isError) MaterialTheme.colorScheme.errorContainer
                                else MaterialTheme.colorScheme.secondaryContainer,
                            ) {
                                Text(
                                    msg,
                                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
                                    style = MaterialTheme.typography.bodySmall,
                                    color = if (isError) MaterialTheme.colorScheme.onErrorContainer
                                    else MaterialTheme.colorScheme.onSecondaryContainer,
                                )
                            }
                        }
                        if (record.canMute || record.canDismiss) Row(Modifier.fillMaxWidth()) {
                            if (record.canMute) TextButton({ change(record.kind, true, record) },
                                Modifier.weight(1f), enabled = !busy) {
                                Text(
                                    if (zh) "静音此类别" else "Mute category",
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                            if (record.canDismiss) TextButton({
                                read {
                                    val updated = board.dismiss(record)
                                    onMain {
                                        choices = updated
                                        records = batch - record
                                        cardNotice = null
                                        scheduleTick++
                                    }
                                    if (zh) "已收起这条提醒并取消通知" else "Reminder dismissed & alert cancelled"
                                }
                            }, Modifier.weight(1f), enabled = !busy) {
                                Text(
                                    if (zh) "收起" else "Dismiss",
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                        }
                    }
                }
                }
            }
        } else Hint(if (zh) "已静音所有类别" else "All categories muted")
        Paper {
            SectionTitle(if (zh) "提醒类别" else "Categories")
            for (kind in tripKinds) {
                val muted = kind in state.muted
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(title(kind))
                        Hint(if (muted) (if (zh) "已静音" else "Muted") else if (zh) "应用内 / 可设通知" else "In app / alertable")
                    }
                    TextButton({ change(kind, !muted) }, enabled = !busy) {
                        Text(if (muted) (if (zh) "恢复" else "Unmute") else if (zh) "静音" else "Mute")
                    }
                }
            }
        }
    }
}
