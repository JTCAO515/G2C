package cn.go2china.android.hk.trips

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import cn.go2china.android.journey.Current

@Composable
private fun PanelAction(label: String, enabled: Boolean, onClick: () -> Unit) {
    OutlinedButton(onClick, Modifier.fillMaxWidth(), enabled = enabled) { Text(label) }
}

@Composable
private fun CountField(value: String, label: String, enabled: Boolean, change: (String) -> Unit) {
    OutlinedTextField(value, change, Modifier.fillMaxWidth(), enabled = enabled, singleLine = true,
        label = { Text(label) }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
        isError = value.isNotEmpty() && partyCount(value) == null)
}

@Composable
internal fun PlacePanel(
    shown: Any, zh: Boolean, busy: Boolean, read: (() -> String) -> Unit,
    load: () -> List<Pair<String, String?>>,
) {
    var places by remember(shown) { mutableStateOf<List<Pair<String, String?>>?>(null) }
    PanelAction(if (zh) "核对行程地点" else "Check trip places", !busy) {
        places = null
        read { places = load(); "" }
    }
    places?.let { rows ->
        if (rows.isEmpty()) Text(if (zh) "此版本暂无地点核对记录" else "No place checks for this revision")
        for ((label, name) in rows) {
            Text(label + " · " + (name ?: if (zh) "未核实" else "Unverified"))
        }
    }
}

@Composable
internal fun JourneyExtras(
    journey: Journey, shown: Current, zh: Boolean, busy: Boolean,
    read: (() -> String) -> Unit, confirm: (Prompt) -> Unit,
) {
    shown.trip?.let { trip ->
        PlacePanel(trip, zh, busy, read) { journey.placeChecks(trip) }
    }
    journey.partySize?.let { Text(if (zh) "同行人数 $it" else "Party size · $it") }
    if (journey.canImport) {
        var editing by remember(shown) { mutableStateOf(false) }
        var input by remember(shown) { mutableStateOf("") }
        var draft by remember(shown) { mutableStateOf<LocalParty?>(null) }
        PanelAction(if (zh) "从本机导入人数" else "Import party size", !busy) {
            editing = !editing
            input = ""
            draft = null
        }
        if (editing) {
            Text(if (zh) "人数只暂存在此页，确认导入后才会上传。" else
                "Your entry stays on this screen until you agree to upload it.")
            CountField(input, if (zh) "同行总人数" else "Total travelers", !busy) {
                input = it
                draft = null
            }
            val saved = draft
            if (saved == null) {
                PanelAction(if (zh) "仅在本机暂存" else "Keep on this device", !busy && partyCount(input) != null) {
                    draft = journey.draftParty(shown, input)
                }
            } else {
                PanelAction(if (zh) "查看导入内容" else "Review import", !busy) {
                    val title = shown.trip?.title ?: if (zh) "当前出行" else "Current journey"
                    confirm(Prompt(
                        if (zh) "同意导入人数？" else "Allow this import?",
                        if (zh) "将本机暂存的 ${saved.size} 人上传至“$title”。每趟出行只能导入一次，同意记录将保存在账号中。" else
                            "Upload the saved count of ${saved.size} to “$title”. Import is allowed once per journey. Your consent is recorded in your account.",
                        accept = if (zh) "同意并导入" else "Agree and import",
                    ) {
                        journey.importDraft(saved, consent = true)
                        if (zh) "已收到导入回执，请重新读取出行。" else "Import confirmed. Read your journey again."
                    })
                }
            }
        }
    }
}

@Composable
internal fun ManualNeedsPanel(
    api: Trips, zh: Boolean, busy: Boolean, read: (() -> String) -> Unit, confirm: (Prompt) -> Unit,
) {
    val editor = remember(api) { ManualNeeds(api) }
    var open by remember { mutableStateOf(false) }
    var key by remember { mutableStateOf("") }
    var record by remember { mutableStateOf<Needs?>(null) }
    var revision by remember { mutableStateOf<Needs?>(null) }
    var entered by remember { mutableStateOf("") }
    var saved by remember { mutableStateOf<Long?>(null) }
    var receipt by remember { mutableStateOf<Long?>(null) }
    fun clear() {
        record = null
        revision = null
        entered = ""
        saved = null
        receipt = null
    }
    PanelAction(if (zh) "手动需求记录" else "Manual travel requirements", !busy) { open = !open }
    if (!open) return
    Text(if (zh) "仅适用于已有的独立需求记录。请使用你自己的记录号。" else
        "Enter your own record number for an existing manual plan.")
    OutlinedTextField(key, { clear(); key = it }, Modifier.fillMaxWidth(), singleLine = true, enabled = !busy,
        label = { Text(if (zh) "需求记录号" else "Record number") })
    PanelAction(if (zh) "读取需求" else "Read requirements", !busy && key.isNotBlank()) {
        clear()
        val original = key
        read {
            val found = editor.open(original)
            record = found
            if (found != null) "" else if (zh) "未找到你的记录。" else "No record found."
        }
    }
    record?.let { shown ->
        val count = shown.party()?.toString() ?: if (zh) "未确定" else "Unknown"
        Text(if (zh) "第 ${shown.version} 版 · 同行人数 $count" else "Version ${shown.version} · Party size $count")
        PanelAction(if (zh) "核对原始修订" else "Check original revision", !busy) {
            revision = null
            entered = ""
            read {
                revision = editor.revision(shown)
                ""
            }
        }
        revision?.let { verified ->
            Text(if (zh) "已核对第 ${verified.version} 版" else "Revision ${verified.version} verified")
            CountField(entered, if (zh) "修改同行人数" else "Change party size", !busy) { entered = it }
            val next = partyCount(entered)
            PanelAction(if (zh) "核对修改" else "Review edit", !busy && next != null && next != shown.party()) {
                val value = entered
                confirm(Prompt(
                    if (zh) "保存人数修改？" else "Save party size?",
                    if (zh) "需求 $key · 第 ${shown.version} 版\n同行人数 $count → $value" else
                        "Record $key · v${shown.version}\nParty size $count → $value",
                    accept = if (zh) "确认保存" else "Confirm save", updateJourney = false,
                ) {
                    clear()
                    saved = editor.save(shown, value)
                    ""
                })
            }
        }
    }
    saved?.let { version ->
        Text(if (zh) "已保存为第 $version 版" else "Saved as version $version")
        PanelAction(if (zh) "读取原回执" else "Check original receipt", !busy) {
            receipt = null
            read { receipt = editor.receipt(); "" }
        }
    }
    receipt?.let { Text(if (zh) "原回执已核对 · 第 $it 版" else "Receipt verified · v$it") }
}

@Composable
internal fun ConversationPanel(
    api: Trips, timeline: (Int) -> TripTimeline, zh: Boolean, busy: Boolean, read: (() -> String) -> Unit,
) {
    val source by rememberUpdatedState(timeline)
    val trips = remember(api) { ConversationTrips(api) { source(it) } }
    var history by remember { mutableStateOf<History?>(null) }
    var legacy by remember { mutableStateOf<TripTimeline?>(null) }
    var preview by remember { mutableStateOf<List<List<String>>?>(null) }
    fun reset() { history = null; legacy = null; preview = null }
    PanelAction(if (zh) "当前 Lio 会话的行程" else "Trips in current Lio chat", !busy) {
        reset()
        read {
            val found = trips.current()
            api.active()
            history = found
            if (found != null) "" else if (zh) "当前没有可核对的会话。" else "No current conversation."
        }
    }
    history?.let { result ->
        if (result.current == null) Text(if (zh) "当前会话暂无行程" else "No trip in this conversation")
        for (card in listOfNotNull(result.current) + result.prior) {
            val label = if (card === result.current) {
                if (zh) "当前版本" else "Current"
            } else if (zh) "历史版本" else "Earlier"
            Text("$label · v${card.revision!!.version} · ${card.title}", style = MaterialTheme.typography.titleMedium)
            card.days.forEach { day -> Text(day.joinToString(" · ")) }
            if (card === result.current) PlacePanel(card, zh, busy, read) { trips.places(card) }
        }
        if (result.before != null) PanelAction(if (zh) "加载更早版本" else "Load earlier versions", !busy) {
            read {
                val next = trips.earlier(result)
                if (history === result) history = next
                ""
            }
        } else if (result.prior.isNotEmpty()) Hint(if (zh) "已到最早版本" else "First version reached")
    }
    PanelAction(if (zh) "旧版消息的行程预览" else "Itinerary previews from older chats", !busy) {
        reset()
        read {
            legacy = trips.previous()
            ""
        }
    }
    legacy?.let { original ->
        if (original.completed.isEmpty()) Text(if (zh) "没有可用的旧版消息" else "No eligible older messages")
        original.completed.forEachIndexed { index, (_, label) ->
            PanelAction((if (zh) "预览 · " else "Preview · ") + label.take(70), !busy) {
                preview = null
                read {
                    val days = trips.preview(original, index)
                    preview = days
                    if (days != null) "" else if (zh) "这条消息没有预览。" else "No preview for this message."
                }
            }
        }
    }
    preview?.let { days ->
        Text(if (zh) "仅预览，未保存" else "Preview only · Not saved", style = MaterialTheme.typography.titleMedium)
        days.forEachIndexed { i, day ->
            Text((if (zh) "第 ${i + 1} 天 · " else "Day ${i + 1} · ") + day.joinToString(" · "))
        }
    }
}
