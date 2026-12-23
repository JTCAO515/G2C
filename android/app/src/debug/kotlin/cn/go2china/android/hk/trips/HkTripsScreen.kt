package cn.go2china.android.hk.trips

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.core.*
import cn.go2china.android.journey.*
import kotlinx.coroutines.*
import java.io.IOException
import java.time.DateTimeException

internal class Prompt(
    val title: String, val description: String, val accept: String? = null,
    val updateJourney: Boolean = true, val apply: () -> String,
)

@Composable
internal fun HkTripsScreen(
    client: HkClient, language: String, timeline: ((Int) -> TripTimeline)? = null,
) = key(client) {
    val api = remember { Trips(client) }
    val journey = remember { Journey(api) }
    val scope = rememberCoroutineScope()
    fun t(zh: String, en: String) = if (language == "zh") zh else en
    val unknown = t("结果未知，请查原动作。不要重新提交。", "Result unknown. Check the original action before doing anything else.")
    val updated = t("已收到保存回执，请重新读取出行。", "Saved. Read the journey again for the latest details.")
    val invalid = t("无法核实版本或内容，请重新读取。", "Could not verify this version. Read again.")
    var message by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var prompt by remember { mutableStateOf<Prompt?>(null) }
    var current by remember { mutableStateOf<Current?>(null) }
    var selected by remember { mutableStateOf<Offer?>(null) }
    var review by remember { mutableStateOf<Review?>(null) }
    var page by remember { mutableStateOf<Page<SavedTrip>?>(null) }
    var detail by remember { mutableStateOf<SavedTrip?>(null) }
    var history by remember { mutableStateOf<History?>(null) }
    var reminders by remember { mutableStateOf<List<Reminder>?>(null) }
    var title by remember { mutableStateOf("") }
    var unresolved by remember { mutableStateOf(api.scope in api.journal.pending.keys || api.scope in api.journal.journeys.keys) }

    fun status(outcome: Outcome): String = when (outcome) {
        Outcome.Loaded -> t("已读取当前出行", "Journey loaded")
        Outcome.ReviewReady -> t("请核对重新计算的改动", "Review the recalculated change")
        Outcome.ReadCurrent -> t("已收到回执，请核对最新版本。", "Receipt received. Check the latest version.")
        Outcome.Verified -> t("已核对保存后的行程", "Saved itinerary verified")
        Outcome.Superseded -> t("当前行程已有更新", "The itinerary has changed since this action.")
        Outcome.CheckOriginal -> unknown
        is Outcome.Rejected -> t("未保存，请重新读取。", "Not saved. Read the journey again.")
        Outcome.Invalid, Outcome.Ignored, Outcome.Denied -> invalid
        // A's integrated protocol also exposes a definite busy outcome. Never resend from here.
        else -> t("请稍后重新核对。", "Check again later.")
    }

    fun runTask(updateJourney: Boolean = false, block: () -> String) {
        if (busy || !client.isCurrent()) return
        busy = true
        prompt = null
        message = t("正在核对…", "Checking…")
        if (updateJourney) { current = null; review = null; title = "" }
        scope.launch {
            try {
                val result = withContext(Dispatchers.IO) { block() }
                if (client.isCurrent()) {
                    if (updateJourney) { current = journey.view; review = journey.review }
                    message = result
                }
            } catch (error: CancellationException) {
                throw error
            } catch (error: TripFailure) {
                message = when (error.status) {
                    401, 403 -> t("当前账号无法访问。", "Access denied.")
                    404 -> t("此功能未开放或未找到记录。", "Feature unavailable or record not found.")
                    409 -> if (error.alreadyImported)
                        t("这趟出行已导入过，请重新读取。", "Already imported for this journey. Read again.")
                    else t("版本冲突，请重新读取。", "Conflict. Read again.")
                    else -> t("暂时无法核对。", "Unable to check right now.") + " HTTP ${error.status}"
                }
            } catch (error: NotSaved) {
                message = when (error.reason) {
                    "busy" -> t("服务繁忙，未保存。", "Busy. Not saved.")
                    else -> t("未保存，请重新读取。", "Not saved. Read again.")
                }
            } catch (error: Unresolved) {
                message = unknown
            } catch (error: IOException) {
                message = t("连接中断，未能核实结果。", "Connection lost. Result unverified.")
            } catch (error: IllegalArgumentException) {
                message = invalid
            } catch (error: IllegalStateException) {
                message = invalid
            } catch (error: DateTimeException) {
                message = invalid
            } finally {
                unresolved = api.scope in api.journal.pending.keys || api.scope in api.journal.journeys.keys
                busy = false
            }
        }
    }

    fun read(block: () -> String) = runTask(block = block)
    @Composable fun action(label: String, click: () -> Unit) {
        OutlinedButton(click, Modifier.fillMaxWidth(), enabled = !busy) { Text(label) }
    }
    fun location(value: Location) = t("第 ${value.day} 天", "Day ${value.day}") + " · " +
        (value.time ?: t("时间待定", "Time TBD")) + "\n" + value.name

    TripPage(message, busy) {
        Text(t("行程", "Trips"), style = MaterialTheme.typography.headlineMedium)
        if (unresolved) {
            Text(t("有一笔操作待核对，不会自动重发。", "An action needs verification. It will not be resent."))
            action(t("核对原动作和当前版本", "Check original action and current version")) {
                runTask(true) {
                    if (api.scope in api.journal.pending.keys) {
                        val recovered = api.recover()
                        if (recovered is Long) t("已核对原回执 · 第 $recovered 版", "Original receipt verified · v$recovered")
                        else t("原操作已核对，请重新读取。", "Original action verified. Read again.")
                    } else status(journey.refresh())
                }
            }
        } else {
            action(t("读取当前出行", "Read current journey")) { runTask(true) { status(journey.refresh()) } }
            current?.let { shown ->
                if (shown.journeyId == null) {
                    Text(t("暂无进行中的出行", "No active journey"))
                    action(t("新建出行", "Start a journey")) {
                        prompt = Prompt(t("新建出行", "Start a journey"),
                            t("将创建当前出行，可能会复制默认会话中的行程。", "This may copy the itinerary from your default conversation.")) {
                            journey.ensure().confirm()
                            updated
                        }
                    }
                } else {
                    val trip = shown.trip
                    if (trip == null) Text(t("尚无已保存行程", "No itinerary saved yet"))
                    else {
                        Text("${trip.title} · v${trip.revision.version}", style = MaterialTheme.typography.titleLarge)
                        trip.stops.forEach { Text(location(it.location)) }
                    }
                    val card = review
                    if (card != null) {
                        val change = card.change
                        val summary = buildString {
                            appendLine(location(change.before))
                            appendLine("↓")
                            appendLine(location(change.after))
                            if (change.timeCleared) appendLine(t("原时间将清除", "The time will be cleared"))
                            if ("user" in change.marks) appendLine(t("将改动你定下的地点", "Changes a stop you chose"))
                            if ("tombstone" in change.marks) appendLine(t("会加回你删过的地点", "Restores a removed stop"))
                        }
                        Card { Text(summary, Modifier.padding(16.dp)) }
                        action(t("确认这次替换", "Confirm replacement")) { runTask(true) { status(journey.accept(card)) } }
                        selected?.let { offer ->
                            action(t("拒绝提议", "Decline suggestion")) {
                                prompt = Prompt(t("拒绝提议", "Decline suggestion"), summary) {
                                    journey.decline(offer).confirm()
                                    t("已拒绝提议，请重新读取。", "Declined. Read the journey again.")
                                }
                            }
                        }
                        action(t("取消", "Cancel")) { review = null; selected = null }
                    } else {
                        shown.offers.forEachIndexed { index, offer ->
                            action(t("重新核对提议", "Review suggestion") + " ${index + 1}") {
                                selected = offer
                                runTask(true) { status(journey.preview(offer)) }
                            }
                        }
                        JourneyExtras(journey, shown, language == "zh", busy, ::read) { prompt = it }
                        if (trip != null) {
                            OutlinedTextField(title, { title = it }, Modifier.fillMaxWidth(), enabled = !busy,
                                label = { Text(t("新行程名称", "New title")) }, singleLine = true)
                            if (title.isNotBlank() && title != trip.title) action(t("修改名称", "Rename")) {
                                val next = title
                                prompt = Prompt(t("修改名称", "Rename"), "${trip.title} → $next") {
                                    journey.rename(next).confirm()
                                    updated
                                }
                            }
                            if (trip.revision.version > 1) action(t("撤销最新版本", "Undo latest revision")) {
                                prompt = Prompt(t("撤销最新版本", "Undo latest revision"),
                                    trip.title + t(" · 将上个版本的内容另存为新版本", " · Restore the previous contents as a new version")) {
                                    journey.undo().confirm()
                                    updated
                                }
                            }
                        }
                        action(t("结束这趟出行", "End journey")) {
                            prompt = Prompt(t("结束这趟出行", "End journey"),
                                t("此出行将不再是当前出行。", "This journey will no longer be active.")) {
                                journey.end().confirm()
                                updated
                            }
                        }
                    }
                }
            }
        }
        if (!unresolved && review == null) {
            HorizontalDivider()
            ManualNeedsPanel(api, language == "zh", busy, ::read) { prompt = it }
            if (timeline != null) ConversationPanel(api, timeline, language == "zh", busy, ::read)
        }
        HorizontalDivider()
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
            PlacePanel(saved, language == "zh", busy, ::read) { api.placeChecks(saved).forItems(saved.labels) }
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
    }
    prompt?.let { decision ->
        AlertDialog(onDismissRequest = { prompt = null }, title = { Text(decision.title) },
            text = { Text(decision.description) },
            confirmButton = { Button({ runTask(decision.updateJourney, decision.apply) }) { Text(decision.accept ?: t("确认", "Confirm")) } },
            dismissButton = { TextButton({ prompt = null }) { Text(t("取消", "Cancel")) } })
    }
}

@Composable
private fun TripPage(message: String, busy: Boolean, content: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxSize()) {
        if (message.isNotEmpty()) Text(message, Modifier.padding(horizontal = 16.dp, vertical = 6.dp),
            color = MaterialTheme.colorScheme.primary)
        if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp), content = content)
    }
}
