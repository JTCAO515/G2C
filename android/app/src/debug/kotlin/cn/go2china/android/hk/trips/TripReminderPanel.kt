package cn.go2china.android.hk.trips

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import java.time.Duration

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

@Composable
internal fun TripReminderPanel(
    api: Trips, journey: Journey, vault: Roadbook, guide: TripGuide?, language: String, busy: Boolean,
    read: (() -> String) -> Unit, refresh: () -> Unit, confirm: (Prompt) -> Unit,
    jump: (ReminderTarget) -> Unit,
) {
    val zh = language == "zh"
    fun title(kind: Kind) = if (kind == Kind.closed_day) {
        if (zh) "闭馆提醒" else "Closures"
    } else if (zh) "放票提醒" else "Ticket releases"

    val board = remember(api, guide, language) { TripAlerts(journey, vault) }
    var choices by remember(api) { mutableStateOf<AlertChoices?>(null) }
    var records by remember(board) { mutableStateOf<List<Reminder>?>(null) }
    fun settings() = read {
        choices = vault.alertChoices()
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
            if (zh) "本机上的当前账号将不再显示这类提醒。可在此恢复。" else
                "Hide this category for this account on this device. You can turn it back on here."
        } else if (zh) "下次读取提醒时会包含此类别。" else "Include this category the next time you check."
        confirm(Prompt(label, body, if (mute) (if (zh) "静音" else "Mute") else if (zh) "恢复" else "Unmute",
            updateJourney = false) {
            val updated = board.setMuted(kind, mute, record)
            choices = updated
            records = if (mute) records?.filter { it.kind != kind } else null
            if (mute) (if (zh) "已静音 · $label" else "Muted · $label")
            else if (zh) "已恢复 · $label" else "Unmuted · $label"
        })
    }

    if (guide != null) SectionTitle(guide.title)
    Hint(if (zh) "只在应用内显示，不会发送系统通知。静音设置仅保存在本机当前账号。" else
        "In-app only. No system notifications. Mute settings apply to this account on this device.")
    val state = choices
    if (state == null) {
        if (!busy) PlumButton(if (zh) "读取本机设置" else "Read local settings", click = ::settings)
    } else {
        if (guide == null) {
            PlumButton(if (zh) "读取当前出行" else "Read current journey", !busy, refresh)
        } else if (state.enabled.isNotEmpty()) {
            PlumButton(if (zh) "查看闭馆和放票提醒" else "Check closures and ticket releases", !busy) {
                records = null
                read {
                    val found = board.load(guide, language)
                    api.active()
                    records = found
                    ""
                }
            }
            records?.let { batch ->
                val rows = visibleReminders(api, batch)
                if (rows.isEmpty()) Hint(if (zh) "暂无有效提醒" else "No active reminders")
                for (record in rows) {
                    val target = guide.reminderTarget(record) ?: continue
                    val day = target.day.number
                    Paper {
                        SectionTitle(record.title ?: title(record.kind))
                        Hint("${record.day} · ${target.stop.name(zh)}")
                        record.body?.let { Text(it) }
                        TextButton({
                            read {
                                jump(board.target(record))
                                ""
                            }
                        }, enabled = !busy) {
                            Text(if (zh) "查看第 $day 天 · ${target.stop.zh}" else "View day $day · ${target.stop.en}")
                        }
                        if (record.canMute || record.canDismiss) Row(Modifier.fillMaxWidth()) {
                            if (record.canMute) TextButton({ change(record.kind, true, record) },
                                Modifier.weight(1f), enabled = !busy) { Text(if (zh) "静音此类别" else "Mute category") }
                            if (record.canDismiss) TextButton({
                                read {
                                    choices = board.dismiss(record)
                                    records = batch - record
                                    if (zh) "已收起这条提醒" else "Reminder dismissed"
                                }
                            }, Modifier.weight(1f), enabled = !busy) { Text(if (zh) "收起" else "Dismiss") }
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
                        Hint(if (muted) (if (zh) "已静音" else "Muted") else if (zh) "应用内" else "In app")
                    }
                    TextButton({ change(kind, !muted) }, enabled = !busy) {
                        Text(if (muted) (if (zh) "恢复" else "Unmute") else if (zh) "静音" else "Mute")
                    }
                }
            }
        }
    }
}
