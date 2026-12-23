package cn.go2china.android.hk.trips

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

/** Separate lookups never replace the active Journey. */
@Composable
internal fun AllTrips(
    api: Trips, language: String, busy: Boolean, timeline: ((Int) -> TripTimeline)?,
    runTask: (() -> String) -> Unit, confirm: (Prompt) -> Unit,
) {
    val client = api.client
    fun t(zh: String, en: String) = if (language == "zh") zh else en
    @Composable fun action(label: String, click: () -> Unit) {
        OutlinedButton(click, Modifier.fillMaxWidth().heightIn(min = 48.dp), enabled = !busy) { Text(label) }
    }
    var page by remember { mutableStateOf<Page<SavedTrip>?>(null) }
    var detail by remember { mutableStateOf<SavedTrip?>(null) }
    var history by remember { mutableStateOf<History?>(null) }
    var reminders by remember { mutableStateOf<List<Reminder>?>(null) }
    SectionTitle(t("已保存的计划", "Saved plans"))
    Hint(t("查看其他计划不会切换当前出行。", "Viewing these plans keeps your current journey unchanged."))
    fun load(after: String?) {
        page = null
        detail = null
        reminders = null
        runTask {
            val result = api.listSaved(Edition.Rich, after)
            if (client.isCurrent()) page = result
            if (result.rows.isEmpty()) t("本页没有已保存的行程", "No saved trips on this page") else ""
        }
    }
    action(t("查看已保存行程", "Saved trips")) { load(null) }
    page?.let { list ->
        list.rows.forEach { row ->
            action("${row.title} · v${row.revision.version}") {
                detail = null
                reminders = null
                runTask {
                    val found = api.detail(row)
                    if (client.isCurrent()) detail = found
                    if (found == null) t("行程不可用", "Itinerary unavailable") else ""
                }
            }
        }
        list.next?.let { after -> action(t("下一页", "Next page")) { load(after) } }
    }
    detail?.let { saved ->
        Text(saved.title, style = MaterialTheme.typography.titleLarge)
        saved.items.forEach { Text(it) }
        PlacePanel(saved, language == "zh", busy, runTask) { api.placeChecks(saved).forItems(saved.labels) }
        action(t("查看闭馆和放票提醒", "Check closures and ticket releases")) {
            reminders = null
            runTask {
                val records = api.reminders(saved, setOf(Kind.closed_day, Kind.booking_release), language)
                if (client.isCurrent()) reminders = records
                ""
            }
        }
        reminders?.let { records ->
            if (records.isEmpty()) Text(t("暂无相关提醒", "No matching reminders"))
            records.forEach {
                Text(it.title ?: if (it.kind == Kind.closed_day) t("闭馆提醒", "Closure") else t("放票提醒", "Ticket release"))
                Text(it.body ?: it.day.toString())
            }
        }
    }
    HorizontalDivider()
    action(t("默认会话的历史行程", "Default conversation history")) {
        history = null
        runTask {
            val found = api.history(1)
            if (client.isCurrent()) history = found
            if (found.current == null) t("此会话暂无行程", "No trip in this conversation") else ""
        }
    }
    history?.let { result ->
        (listOfNotNull(result.current) + result.prior).forEach {
            Text(it.title, style = MaterialTheme.typography.titleMedium)
            it.days.forEach { day -> Text(day.joinToString(" · ")) }
        }
    }
    HorizontalDivider()
    SectionTitle(t("会话与需求", "Conversations and requirements"))
    if (timeline != null) ConversationPanel(api, timeline, language == "zh", busy, runTask)
    ManualNeedsPanel(api, language == "zh", busy, runTask, confirm)
}
