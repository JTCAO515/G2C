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
                    ToolPage(Tool.Translate, mapOf(Source to language))
                    Entry(t("朗读文字", "Read aloud")) { request(Tool.Speak, Source to language) }
                    Entry(t("离线常用语", "Offline phrases")) { open(Page.Cards) }
                }
                1 -> {
                    ToolPage(Tool.Layout, mapOf(Source to if (zh) "en" else "zh"))
                    Entry(t("普通图片翻译", "Translate without layout")) { request(Tool.Image) }
                }
                2 -> ToolPage(Tool.Speech, mapOf(Source to language))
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
                }
                1 -> Hub(Page.Lookup)
                else -> Guide(Page.Hubs)
            }
            Page.Lookup -> when (mode) {
                0 -> ToolPage(Tool.Flight)
                1 -> {
                    Note(t("列车时刻与余票请到铁路官方页面核对。", "Check train times and availability with China Railway."))
                    LinkButton(Link("12306", "https://www.12306.cn/en/index.html"))
                }
                else -> ToolPage(Tool.Airports)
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
    val other = if (zh) "en" else "zh"
    var side by remember { mutableStateOf(language) }
    var flipped by remember { mutableStateOf(true) }
    var busy by remember { mutableStateOf(false) }
    var failure by remember { mutableStateOf<Receipt?>(null) }
    var transcript by remember { mutableStateOf(false) }
    var draft by remember { mutableStateOf("") }
    var audio by remember { mutableStateOf(false) }
    var clip by remember { mutableStateOf<Media?>(null) }
    var consent by remember { mutableStateOf(false) }
    DemoNotice()
    for (lang in listOf(other, language)) {
        val last = history.lastOrNull()
        val text = last?.let { if (it.first == lang) it.second.original else it.second.translated }
        val title = if (lang == "zh") "中文" else "English"
        Surface(onClick = {
            if (!busy && side != lang) {
                side = lang
                draft = ""
                consent = false
                clip = null
                failure = null
            }
        }, enabled = !busy, color = if (side == lang) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceContainerLow,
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
        if (!busy && audio != (it == 1)) {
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
            draft = it.fields.getValue(Words)
            failure = null
            consent = false
            focus.clearFocus()
        }
        OutlinedTextField(draft, { draft = it; consent = false; failure = null }, Modifier.fillMaxWidth(), enabled = !busy,
            label = { Text(title) }, shape = RoundedCornerShape(16.dp))
    }
    Row(verticalAlignment = Alignment.CenterVertically) {
        Checkbox(consent, { consent = it }, enabled = !busy)
        Note(if (nav.isProbe) t("仅在本机演示本轮翻译", "Translate this example on device only")
            else t("本次发到香港翻译服务及供应商，可能计次。", "Send this turn to HK and translation providers. May use quota."))
    }
    Button(onClick = {
        if (client.isCurrent() && nav.canSendToLio && consent && !busy && (!audio || clip != null)) {
            focus.clearFocus()
            busy = true
            consent = false
            failure = null
            val input = clip
            scope.launch {
                val result = perform(if (audio) Tool.Speech else Tool.Translate, mapOf(Source to side, Words to draft), input)
                if (audio) clip = null
                if (client.isCurrent() && nav.canSendToLio) {
                    val line = result.report?.cards?.singleOrNull()?.translation
                    if (line == null) failure = result else {
                        if (history.size == 30) history.removeAt(0)
                        history.add(side to line)
                        side = if (side == "zh") "en" else "zh"
                        draft = ""
                        clip = null
                    }
                }
                busy = false
            }
        }
    }, modifier = Modifier.fillMaxWidth(), enabled = !busy && consent && (if (audio) !nav.isProbe && clip != null else draft.isNotBlank())) {
        Text(if (busy) t("翻译中…", "Translating…") else if (audio) t("发送语音并翻译", "Send audio to translate") else t("翻译", "Translate") + " · $title")
    }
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

@Composable
internal fun Toolkit.ShopNote() {
    var photo by remember { mutableStateOf<Media?>(null) }
    var quoted by remember { mutableStateOf("") }
    var note by remember { mutableStateOf("") }
    Note(t("照片、报价和备注仅在本页使用。没有实时比价，离开即清空。",
        "Photo, quote and notes stay on this page. No live price lookup. Cleared when you leave."))
    val samples = if (nav.isProbe) LocalToolSamples.current else null
    MediaPicker(true, true, photo, example = samples?.let { it::shopLabel }) {
        photo = it
        quoted = ""
        note = ""
    }
    photo?.preview?.let { bitmap ->
        key(bitmap) {
            var result by remember { mutableStateOf<String?>(null) }
            LaunchedEffect(bitmap) {
                result = withContext(Dispatchers.Default) {
                    val row = IntArray(bitmap.width)
                    val hits = mutableMapOf<String, Int>()
                    for (step in 1..39) {
                        ensureActive()
                        bitmap.getPixels(row, 0, row.size, 0, step * bitmap.height / 40, row.size, 1)
                        for (i in row.indices) {
                            val pixel = row[i]
                            row[i] = ((pixel shr 16 and 255) + 2 * (pixel shr 8 and 255) + (pixel and 255)) / 4
                        }
                        val code = ShopBarcode.readRow(row) ?: continue
                        hits[code] = hits.getOrDefault(code, 0) + 1
                    }
                    hits.filterValues { it >= 2 }.keys.singleOrNull() ?: ""
                }
            }
            when (result) {
                null -> LinearProgressIndicator(Modifier.fillMaxWidth())
                "" -> Note(t("未读到清晰的 EAN-13 条码，请横向对齐后重拍。", "No clear EAN-13 code. Try a straight, horizontal photo."))
                else -> Text(t("本机识别，请核对条码 ", "Verify barcode · ") + result)
            }
        }
    }
    OutlinedTextField(quoted, { if (it.matches(Regex("""\d{0,8}(\.\d{0,2})?"""))) quoted = it },
        label = { Text(t("商家报价（人民币）", "Quoted price (CNY)")) }, modifier = Modifier.fillMaxWidth(), singleLine = true)
    OutlinedTextField(note, { note = it.take(280) }, label = { Text(t("商品备注", "Item notes")) }, modifier = Modifier.fillMaxWidth())
    Surface(shape = RoundedCornerShape(20.dp), color = MaterialTheme.colorScheme.primaryContainer) {
        Column(Modifier.fillMaxWidth().padding(18.dp)) {
            val amount = quoted.toBigDecimalOrNull()
            Text(if (amount == null) "请问这个多少钱？" else "请问这件是 ¥${amount.toPlainString()} 吗？",
                style = MaterialTheme.typography.headlineSmall)
            Note(if (amount == null) "How much is this?" else "Is this ¥${amount.toPlainString()}?")
        }
    }
    Entry(t("面对面问价", "Ask face to face")) { open(Page.Face) }
    Entry(t("汇率换算", "Currency Converter")) {
        request(Tool.Currency, Field.From to "CNY", Field.To to "USD", Field.Amount to quoted)
    }
}
