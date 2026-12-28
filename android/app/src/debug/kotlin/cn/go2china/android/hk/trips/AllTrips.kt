package cn.go2china.android.hk.trips

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

internal fun SavedTrip.hasMappedStops(zh: Boolean): Boolean =
    guide?.mapPoints(zh)?.any { it.coordinate?.position != null } == true

/** Separate lookups never replace the active Journey. */
@Composable
internal fun AllTrips(
    api: Trips, vault: Roadbook, language: String, busy: Boolean, timeline: ((Int) -> TripTimeline)?,
    runTask: (() -> String) -> Unit, confirm: (Prompt) -> Unit,
    onOpenMap: (TripGuide) -> Unit = {},
) {
    val client = api.client
    fun t(zh: String, en: String) = if (language == "zh") zh else en
    @Composable fun action(label: String, click: () -> Unit) {
        OutlinedButton(click, Modifier.fillMaxWidth().heightIn(min = 48.dp), enabled = !busy) { Text(label) }
    }
    var page by remember { mutableStateOf<Page<SavedTrip>?>(null) }
    var detail by remember { mutableStateOf<SavedTrip?>(null) }
    var history by remember { mutableStateOf<History?>(null) }
    var pastJourneyId by remember { mutableStateOf("") }
    var pastJourney by remember { mutableStateOf<HistoricalJourneySnapshot?>(null) }
    var reminders by remember { mutableStateOf<List<Reminder>?>(null) }
    SectionTitle(t("已保存的计划", "Saved plans"))
    Hint(t("查看其他计划不会切换当前出行。", "Viewing these plans keeps your current journey unchanged."))
    fun load(after: String?) {
        val shown = page
        if (after == null) page = null
        detail = null
        reminders = null
        runTask {
            val result = api.listSaved(Edition.Rich, after)
            api.active()
            if (after == null) page = result
            else if (page === shown && shown?.next == after) page = Page(shown.rows + result.rows, result.next)
            if (result.rows.isEmpty()) t("本页没有已保存的行程", "No saved trips on this page") else ""
        }
    }
    action(t("查看已保存行程", "Saved trips")) { load(null) }
    detail?.let { saved ->
        val detailAnchor = remember(saved.revision) { BringIntoViewRequester() }
        LaunchedEffect(saved.revision) {
            withFrameNanos { }
            detailAnchor.bringIntoView()
        }
        Column(Modifier.fillMaxWidth().bringIntoViewRequester(detailAnchor)) {
            Paper {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text(saved.title, Modifier.weight(1f), style = MaterialTheme.typography.titleLarge)
                    TextButton(
                        { detail = null; reminders = null },
                        modifier = Modifier.heightIn(min = 48.dp),
                        enabled = !busy,
                    ) { Text(t("收起详情", "Close details")) }
                }
                val savedGuide = saved.guide
                val hasMappedStops = remember(savedGuide, language) {
                    saved.hasMappedStops(language == "zh")
                }
                if (savedGuide != null && hasMappedStops) {
                    PlumButton(t("在地图查看", "View on map"), enabled = !busy) {
                        if (client.isCurrent()) onOpenMap(savedGuide)
                    }
                } else {
                    Hint(t("该已保存计划暂无可用地图坐标。", "This saved plan has no mapped stops yet."))
                }
                saved.items.forEach { Text(it) }
                PlacePanel(saved, language == "zh", busy, runTask) { api.placeChecks(saved).forItems(saved.labels) }
                action(t("查看闭馆和放票提醒", "Check closures and ticket releases")) {
                    reminders = null
                    runTask {
                        val enabled = vault.alertChoices().enabled
                        val records = api.reminders(saved, enabled, language)
                        val choices = vault.alertChoices()
                        if (client.isCurrent()) reminders = records.filter {
                            it.itemId in saved.labels && choices.includes(it, api.clock())
                        }
                        if (enabled.isEmpty()) t("已静音所有类别", "All categories muted") else ""
                    }
                }
                reminders?.let { batch ->
                    val records = visibleReminders(api, batch)
                    if (records.isEmpty()) Text(t("暂无相关提醒", "No matching reminders"))
                    records.forEach {
                        Text(it.title ?: if (it.kind == Kind.closed_day) t("闭馆提醒", "Closure") else t("放票提醒", "Ticket release"))
                        Text(it.body ?: it.day.toString())
                    }
                }
            }
        }
        if (page != null) HorizontalDivider()
    }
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
        if (result.before != null) action(t("加载更早版本", "Load earlier versions")) {
            runTask {
                val next = result.earlier(api)
                if (history === result) history = next
                ""
            }
        } else if (result.prior.isNotEmpty()) Hint(t("已到最早版本", "First version reached"))
    }
    HorizontalDivider()
    SectionTitle(cn.go2china.android.i18n.G2CCopy.tripHistoryReadOnlyBadge(cn.go2china.android.i18n.G2CLocale.normalize(language)))
    OutlinedTextField(
        value = pastJourneyId,
        onValueChange = { pastJourneyId = it },
        modifier = Modifier.fillMaxWidth(),
        enabled = !busy,
        singleLine = true,
        label = { Text(t("过往行程编号（如 j-...）", "Past journey ID (j-...)")) },
    )
    action(t("只读查看历史行程", "View archived journey (read-only)")) {
        val candidate = pastJourneyId.trim()
        if (JourneyHistoryRead.isValidHistoryJourneyId(candidate)) {
            pastJourney = null
            runTask {
                val found = JourneyHistoryRead.fetch(api, candidate)
                if (client.isCurrent()) pastJourney = found
                ""
            }
        }
    }
    pastJourney?.let { archived ->
        Paper {
            Text(
                cn.go2china.android.i18n.G2CCopy.tripHistoryReadOnlyBadge(cn.go2china.android.i18n.G2CLocale.normalize(language)),
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.primary,
            )
            Text(archived.guide?.title ?: archived.journeyId, style = MaterialTheme.typography.titleMedium)
            archived.guide?.days?.forEach { day ->
                Text(t("第 ${day.number} 天", "Day ${day.number}") + " · " + day.stops.joinToString(" · ") { it.name(language == "zh") })
            }
            if (archived.wishes.isNotEmpty()) {
                Hint(archived.wishes.joinToString(" · ") { it.text })
            }
            TextButton({ pastJourney = null }, enabled = !busy) { Text(t("关闭", "Close")) }
        }
    }
    HorizontalDivider()
    SectionTitle(t("会话与需求", "Conversations and requirements"))
    if (timeline != null) ConversationPanel(api, timeline, language == "zh", busy, runTask)
    ManualNeedsPanel(api, language == "zh", busy, runTask, confirm)
}
