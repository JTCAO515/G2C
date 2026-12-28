package cn.go2china.android.hk.tools

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.tools.Field.*
import cn.go2china.android.shell.AppDestination
import kotlinx.coroutines.*

@Composable
internal fun Entry(title: String, subtitle: String = "", onClick: () -> Unit) {
    Surface(onClick = onClick, shape = RoundedCornerShape(18.dp),
        color = MaterialTheme.colorScheme.surfaceContainerLow, modifier = Modifier.fillMaxWidth()) {
        Row(Modifier.heightIn(min = 56.dp).padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                if (subtitle.isNotEmpty()) Note(subtitle)
            }
            Text("›", style = MaterialTheme.typography.titleLarge, color = MaterialTheme.colorScheme.primary)
        }
    }
}

@Composable
internal fun Tabs(labels: List<String>, index: Int, change: (Int) -> Unit) {
    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        labels.forEachIndexed { i, label ->
            FilterChip(i == index, { change(i) }, { Text(label) }, Modifier.heightIn(min = 48.dp),
                colors = FilterChipDefaults.filterChipColors(selectedContainerColor = MaterialTheme.colorScheme.primaryContainer))
        }
    }
}

@Composable
internal fun Toolkit.RideActions(choices: List<RidePoint> = emptyList()) {
    for (field in listOf(Pickup, Drop)) {
        taxi[field]?.takeIf { it.coordinates.isNotBlank() }?.let { point ->
            Note((if (field == Pickup) t("起点", "Pickup") else t("终点", "Destination")) + " · " + point.label)
        }
    }
    Entry(t("查看估价", "Fare estimate"), t("核对起终点后再询价", "Review both stops before requesting a quote")) {
        farePage(Tool.Estimate, choices)
    }
    Entry(t("用滴滴打车", "Open DiDi"), t("获取路线链接，去滴滴确认", "Get a route link and confirm in DiDi")) {
        farePage(Tool.TaxiLink, choices)
    }
}

@Composable
internal fun Toolkit.Hub(page: Page) {
    var mode by remember { mutableIntStateOf(0) }
    val tabs = when (page) {
        Page.Scan -> listOf(t("问 Lio", "Ask Lio"), t("菜单", "Menu"), t("购物", "Shop"))
        Page.Translate -> listOf(t("文字", "Text"), t("相片", "Photo"), t("语音", "Audio"), t("面对面", "Face to Face"))
        Page.Transport -> listOf(t("城际对比", "Compare"), t("航班车次", "Flight / Train"), t("机场车站", "Airports & Stations"))
        Page.Lookup -> listOf(t("航班号", "Flight number"), t("车次", "Train"), t("机场", "By airport"))
        else -> emptyList()
    }
    if (tabs.isNotEmpty()) Tabs(tabs, mode) { mode = it }
    key(mode) {
        when (page) {
            Page.Scan -> when (mode) {
                0 -> {
                    Note(t("拍路牌、商品或中文界面。请避开密码、付款码和证件。", "Photograph a sign, product or screen. Keep passwords, payment codes and IDs out of frame."))
                    ToolPage(Tool.Image, mapOf(Source to if (zh) "en" else "zh"), askPhoto = true)
                }
                1 -> ToolPage(Tool.Menu)
                else -> ShopNote()
            }
            Page.Translate -> when (mode) {
                0 -> {
                    ToolPage(Tool.Translate, mapOf(Source to wireLanguage))
                    Entry(t("朗读文字", "Read aloud")) { request(Tool.Speak, Source to wireLanguage) }
                    Entry(t("离线常用语", "Offline phrases")) { open(Page.Cards) }
                }
                1 -> {
                    ToolPage(Tool.Layout, mapOf(Source to if (zh) "en" else "zh"))
                    Entry(t("普通图片翻译", "Translate without layout")) { request(Tool.Image) }
                }
                2 -> ToolPage(Tool.Speech, mapOf(Source to wireLanguage))
                else -> FaceToFace()
            }
            Page.Ride -> {
                Entry(t("搜索起点或终点", "Find a pickup or destination"),
                    t("选择地点后可向司机出示中文地址", "Choose a place to show the driver its Chinese address")) { request(Tool.TaxiSearch) }
                RideActions()
                Entry(t("打车常用语", "Taxi phrases")) { open(Page.TaxiCards) }
            }
            Page.Nearby -> {
                Entry(t("按地铁站查附近", "Search near a metro station"), t("在离线地图上选择车站", "Choose a station on an offline map")) { open(Page.Metro) }
                Entry(t("搜地点确定中心", "Find a search centre"), t("按城市和地名查询", "Search by city and name")) { request(Tool.TaxiSearch) }
                ToolPage(Tool.Nearby)
                Entry(t("中文地址", "Find a Chinese address")) { request(Tool.Reverse) }
                Entry(t("附近便利", "Nearby Essentials")) { open(Page.Essentials) }
            }
            Page.Roadbook -> {
                Entry(t("我的行程", "My trips"), t("查看按天安排与本人的离线路书", "See daily plans and your offline roadbook")) { nav.open(AppDestination.Roadbook) }
                Entry(t("景点介绍", "Place guide"), t("查开放时间、门票和周边交通", "Hours, tickets and getting there")) { request(Tool.Roadbook) }
                Entry(t("天气与预警", "Weather and alerts")) { request(Tool.Weather) }
                Entry(t("按日期找酒店", "Find hotels by date")) { request(Tool.Hotel) }
            }
            Page.Transport -> when (mode) {
                0 -> {
                    Entry(t("地铁线路图", "Metro maps"), t("可离线查看", "Available offline")) { open(Page.Metro) }
                    ToolPage(Tool.Transport)
                    Section(t("大巴与多城换乘", "Coach & multi-city transfers"))
                    Note(t("状态：暂不可用（未接入实时长途大巴与多城联程接口，并非“无班次”）。如需跨多城出行，请按路段分别查询火车/航班，或前往汽车站官方渠道核对。",
                        "Status: unavailable (live coach & multi-city routing is not connected; this does not mean no departures). Search rail/flights leg by leg or check official bus stations."))
                }
                1 -> Hub(Page.Lookup)
                else -> Guide(Page.Hubs)
            }
            Page.Lookup -> when (mode) {
                0 -> ToolPage(Tool.Flight)
                1 -> {
                    var trainInput by remember { mutableStateOf("") }
                    var checked by remember { mutableStateOf(false) }
                    val validTrain = validateTrainNumber(trainInput)
                    OutlinedTextField(
                        trainInput,
                        { trainInput = it; checked = false },
                        Modifier.fillMaxWidth(),
                        singleLine = true,
                        shape = RoundedCornerShape(16.dp),
                        label = { Text(t("车次号（如 G6101）", "Train number (e.g. G6101)")) },
                    )
                    OutlinedButton(onClick = { checked = true }, enabled = trainInput.isNotBlank()) {
                        Text(t("核对车次格式", "Check train number"))
                    }
                    when {
                        !checked -> Note(t("状态：", "Status: ") + travelStatusLabel(null, zh))
                        validTrain == null -> Text(
                            t("车次格式无效。请输入如 G6101、D321 或 1461。", "Invalid train number format. Use e.g. G6101, D321 or 1461."),
                            color = MaterialTheme.colorScheme.error,
                        )
                        else -> Note(t(
                            "格式有效（$validTrain）。状态：不可用 — 本端未接入直连车次时刻与余票接口（非无班次），请到 12306 官方核对。",
                            "Valid format ($validTrain). Status: unavailable — live train schedules and seats are not connected here (not \"no matches\"). Check 12306.",
                        ))
                    }
                    LinkButton(Link("12306", "https://www.12306.cn/en/index.html"))
                }
                else -> {
                    Note(t("按出发与到达机场三字码（如 PEK → SHA）筛选航班。", "Filter flights by 3-letter IATA airport codes (e.g. PEK → SHA)."))
                    Entry(t("查找机场三字码", "Browse airport codes"), t("在机场车站名录中按「机场」筛选", "Filter Airports & Stations by Airport")) { open(Page.Hubs) }
                    ToolPage(Tool.Airports)
                }
            }
            else -> Unit
        }
    }
}

@Composable
internal fun Toolkit.FaceToFace() {
    if (!nav.canSendToLio) {
        AiNotice()
        Entry(t("离线出示卡", "Offline cards")) { open(Page.Cards) }
        return
    }
    val scope = rememberCoroutineScope()
    val focus = LocalFocusManager.current
    val history = remember { mutableStateListOf<Pair<String, Translation>>() }
    val turnTicket = remember { Selection() }
    val mine = wireLanguage
    val other = if (zh) "en" else "zh"
    var side by remember(mine) { mutableStateOf(mine) }
    var flipped by remember { mutableStateOf(true) }
    var activeJob by remember { mutableStateOf<Job?>(null) }
    val busy = activeJob != null
    var failure by remember { mutableStateOf<Receipt?>(null) }
    var transcript by remember { mutableStateOf(false) }
    var draft by remember { mutableStateOf("") }
    var audio by remember { mutableStateOf(false) }
    var clip by remember { mutableStateOf<Media?>(null) }
    var consent by remember { mutableStateOf(false) }
    fun cancelTurn() {
        turnTicket.replace()
        activeJob?.cancel()
        activeJob = null
    }
    DisposableEffect(Unit) {
        onDispose { cancelTurn() }
    }
    DemoNotice()
    for (lang in listOf(other, mine)) {
        val last = history.lastOrNull()
        val text = last?.let { if (it.first == lang) it.second.original else it.second.translated }
        val title = if (lang == "zh") "中文" else "English"
        Surface(onClick = {
            if (side != lang) {
                cancelTurn()
                side = lang
                draft = ""
                consent = false
                clip = null
                failure = null
            }
        }, enabled = true, color = if (side == lang) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceContainerLow,
            shape = RoundedCornerShape(22.dp), modifier = Modifier.fillMaxWidth().rotate(if (lang == other && flipped) 180f else 0f)) {
            Column(Modifier.heightIn(min = 104.dp).padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Note(title)
                Text(text ?: if (lang == "zh") "轻点这里，轮到我了" else "Tap here for my turn", style = MaterialTheme.typography.titleLarge)
            }
        }
        if (lang == other) Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            TextButton({ flipped = !flipped }) { Text(t("旋转上半屏", "Rotate top")) }
            TextButton({ transcript = !transcript }) { Text(t("对话记录", "Transcript")) }
        }
    }
    val title = if (side == "zh") "中文" else "English"
    Tabs(listOf(t("打字", "Type"), t("语音", "Voice")), if (audio) 1 else 0) {
        if (audio != (it == 1)) {
            cancelTurn()
            audio = it == 1
            clip = null
            consent = false
            failure = null
        }
    }
    if (audio) key(side) {
        VoiceInput(side, !busy, clip) { clip = it; consent = false; failure = null }
    }
    else {
        Examples(Tool.Translate, side, !busy) {
            cancelTurn()
            draft = it.fields.getValue(Words)
            failure = null
            consent = false
            focus.clearFocus()
        }
        OutlinedTextField(draft, { cancelTurn(); draft = it; consent = false; failure = null }, Modifier.fillMaxWidth(), enabled = !busy,
            label = { Text(title) }, shape = RoundedCornerShape(16.dp))
        if (draft.isBlank()) Note(t("请输入文字后再发送。", "Enter text before translating."))
    }
    Row(verticalAlignment = Alignment.CenterVertically) {
        Checkbox(consent, { consent = it }, enabled = !busy)
        Note(if (nav.isProbe) t("仅在本机演示本轮翻译", "Translate this example on device only")
            else t("本次发到香港翻译服务及供应商，可能计次。", "Send this turn to HK and translation providers. May use quota."))
    }
    Button(onClick = {
        if (client.isCurrent() && nav.canSendToLio && consent && !busy && (!audio || clip != null) && (audio || draft.isNotBlank())) {
            focus.clearFocus()
            consent = false
            failure = null
            val input = clip
            val currentSide = side
            val currentDraft = draft
            val isAudio = audio
            val ticket = turnTicket.replace()
            activeJob = scope.launch {
                val result = perform(if (isAudio) Tool.Speech else Tool.Translate, mapOf(Source to currentSide, Words to currentDraft), input)
                if (!turnTicket.accepts(ticket)) return@launch
                if (isAudio) clip = null
                if (client.isCurrent() && nav.canSendToLio) {
                    val line = result.report?.cards?.singleOrNull()?.translation
                    if (line == null) failure = result else {
                        if (history.size == 30) history.removeAt(0)
                        history.add(currentSide to line)
                        side = if (currentSide == "zh") "en" else "zh"
                        draft = ""
                        clip = null
                    }
                }
                activeJob = null
            }
        }
    }, modifier = Modifier.fillMaxWidth(), enabled = !busy && consent && (if (audio) !nav.isProbe && clip != null else draft.isNotBlank())) {
        Text(if (busy) t("翻译中…", "Translating…") else if (audio) t("发送语音并翻译", "Send audio to translate") else t("翻译", "Translate") + " · $title")
    }
    if (busy) TextButton(onClick = ::cancelTurn) { Text(t("取消本轮翻译", "Cancel turn")) }
    failure?.let { ReceiptView(it) }
    history.lastOrNull()?.let { last ->
        if (last.second.translated.length <= 280) TextButton(onClick = {
            request(Tool.Speak, Source to (if (last.first == "zh") "en" else "zh"), Words to last.second.translated)
        }, enabled = !busy) { Text(t("朗读译文", "Read translation aloud")) }
    }
    if (transcript) {
        Note(t("仅保留本页最近 30 轮，离开后清空。", "Up to 30 turns, cleared on leaving this page."))
        history.asReversed().forEach { Text(it.second.original + "\n" + it.second.translated) }
    }
}
