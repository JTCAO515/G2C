package cn.go2china.android.hk.tools

import android.app.DatePickerDialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.tools.Field.*
import cn.go2china.android.hk.trips.map.LocationConsentFeature
import cn.go2china.android.hk.trips.map.TripMapPoint
import cn.go2china.android.hk.trips.map.TripMapScreen
import cn.go2china.android.shell.AppDestination
import kotlinx.coroutines.*
import java.io.IOException
import java.time.DateTimeException
import java.time.LocalDate

@Composable
internal fun Choice(label: String, value: String, choices: List<String>, enabled: Boolean = true,
    title: (String) -> String = { it }, onChange: (String) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    Box {
        Surface(onClick = { expanded = true }, enabled = enabled, shape = RoundedCornerShape(16.dp),
            color = MaterialTheme.colorScheme.surfaceContainerLow) {
            Row(Modifier.fillMaxWidth().heightIn(min = 56.dp).padding(horizontal = 14.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Note(label)
                    Text(title(value), fontWeight = FontWeight.SemiBold)
                }
                Text("▾")
            }
        }
        DropdownMenu(expanded, { expanded = false }, modifier = Modifier.heightIn(max = 320.dp)) {
            for (option in choices) DropdownMenuItem(text = { Text(title(option)) }, onClick = {
                expanded = false
                onChange(option)
            })
        }
    }
}

private fun Toolkit.option(code: String) = toolLabel(code, zh)

@Composable
private fun Toolkit.Input(field: Field, tool: Tool, value: String, enabled: Boolean, change: (String) -> Unit) {
    val label = when (field) {
        Start -> t("出发城市", "From")
        End -> t("到达城市", "To")
        Source -> if (tool == Tool.Speak) t("朗读语言", "Voice language") else t("原文语言", "Translate from")
        Day -> if (tool == Tool.Hotel) t("入住日期", "Check in") else t("出发日期", "Departure date")
        Checkout -> t("离店日期", "Check out")
        else -> t(field.zh, field.en)
    }
    val options = when (field) {
        Start, End -> cityNames.keys.toList()
        Category -> if (tool == Tool.Metro) field.options.take(4)
            else if (path.lastOrNull()?.page == Page.Essentials) field.options.drop(4) else field.options.toList()
        else -> field.options.toList()
    }
    when {
        field == Day || field == Checkout -> DateField(label, value, enabled, change)
        field == Source && tool != Tool.Speak -> OutlinedButton(
            onClick = { change(if (value == "zh") "en" else "zh") }, enabled = enabled,
            modifier = Modifier.fillMaxWidth().heightIn(min = 50.dp)) {
            Text(option(value) + "   ⇄   " + option(if (value == "zh") "en" else "zh"))
        }
        options.isNotEmpty() -> Choice(label, value, options, enabled, { option(it) }, change)
        else -> {
            val hint = when (field) {
                Center, Pickup, Drop -> "39.901, 116.407"
                Field.Number -> "MU5102"
                Departure -> "SHA"
                Arrival -> "PEK"
                City -> "北京"
                Place -> "故宫博物院"
                else -> null
            }
            OutlinedTextField(value, change, Modifier.fillMaxWidth(), enabled = enabled,
                label = { Text(label) }, singleLine = field != Words, minLines = if (field == Words) 3 else 1,
                shape = RoundedCornerShape(16.dp), placeholder = { if (hint != null) Text(hint) },
                keyboardOptions = KeyboardOptions(keyboardType = when (field) {
                    Amount -> KeyboardType.Decimal
                    Guests -> KeyboardType.Number
                    else -> KeyboardType.Text
                }))
        }
    }
}

internal fun Toolkit.allowed(tool: Tool) = when (tool) {
    Tool.Translate, Tool.Image, Tool.Layout, Tool.Speech, Tool.Speak, Tool.Menu, Tool.Roadbook -> nav.canSendToLio
    Tool.TaxiSearch, Tool.Hotel, Tool.Metro -> zh || nav.canSendToLio // English names may call the translation provider.
    else -> true
}

@Composable
internal fun Toolkit.AiNotice() {
    Entry(t("打开 AI 处理设置", "AI processing settings"),
        t("请先允许处理本次需要翻译或解读的内容。", "Allow AI processing before translating or interpreting content.")) {
        nav.open(AppDestination.Settings)
    }
}

internal suspend fun Toolkit.perform(tool: Tool, values: Map<Field, String>, media: Media?): Receipt = withContext(Dispatchers.IO) {
    if (media != null && media.example != nav.isProbe) {
        return@withContext Receipt(null, null, error = "unsupported_media")
    }
    val call = try {
        ToolCall.prepare(client, Form(tool, wireLanguage, values, media?.bytes, media?.dimensions))
    } catch (_: IllegalArgumentException) {
        return@withContext Receipt(null, null, error = "invalid_input")
    } catch (_: DateTimeException) {
        return@withContext Receipt(null, null, error = "invalid_input")
    } catch (_: IOException) {
        return@withContext Receipt(null, null, error = "invalid_input")
    }
    ensureActive()
    if (allowed(tool)) call.execute() else Receipt(null, null, error = "ai_disabled")
}

@Composable
internal fun Toolkit.ToolPage(tool: Tool, initial: Map<Field, String> = emptyMap(), askPhoto: Boolean = false) {
    val scope = rememberCoroutineScope()
    val focus = LocalFocusManager.current
    val route = path.last()
    val diet = if (tool == Tool.Menu) remember(client,route) { MenuDiet(client) } else null
    val values = remember {
        tool.fields.map { it to (route.nearbyFilters[it] ?: initial[it] ?: taxi[it]?.coordinates ?: it.default()) }.toMutableStateMap()
    }
    val requestTicket = remember { Selection() }
    var media by remember { mutableStateOf<Media?>(null) }
    var receipt by remember { mutableStateOf<Receipt?>(null) }
    var consent by remember { mutableStateOf(false) }
    var sending by remember { mutableStateOf<Job?>(null) }
    val busy = sending != null
    fun cancelPending() {
        requestTicket.replace()
        sending?.cancel()
        sending = null
    }
    fun reset() {
        cancelPending()
        receipt = null
        consent = false
    }
    DisposableEffect(tool, client) {
        onDispose { cancelPending() }
    }
    Examples(tool, values[Source], !busy) { option ->
        reset()
        values.putAll(option.fields)
        if (tool == Tool.Nearby) route.nearbyFilters = mapOf(Category to values.getValue(Category), Radius to values.getValue(Radius))
        focus.clearFocus()
    }
    for (field in tool.fields) {
        if (field == Period && values[Modes] == "flight") continue
        if (tool == Tool.Metro && field in initial) {
            if (field == Station) Text(route.stationName ?: initial.getValue(field), style = MaterialTheme.typography.titleMedium)
            continue
        }
        key(field) {
            if ((field == Pickup || field == Drop) && route.rideChoices.isNotEmpty()) {
                val points = route.rideChoices
                val current = taxi[field]
                val label = if (field == Pickup) t("更换起点", "Change pickup") else t("更换终点", "Change destination")
                Choice(label, points.indexOf(current).toString(), points.indices.map { it.toString() }, !busy,
                    title = { index -> points.getOrNull(index.toInt())?.label ?: t("手动输入", "Manual entry") }) {
                    val point = points[it.toInt()]
                    reset()
                    selectStop(field, point)
                    values[field] = point.coordinates
                }
            }
            Input(field, tool, values.getValue(field), !busy) {
                reset()
                if (field == Source && it != values[field]) {
                    diet?.clear()
                    if (tool == Tool.Speech || media?.example == true) media = null
                }
                values[field] = it
                if (field == Pickup || field == Drop) selectStop(field, RidePoint(it))
                if (tool == Tool.Nearby && (field == Category || field == Radius)) {
                    route.nearbyFilters = mapOf(Category to values.getValue(Category), Radius to values.getValue(Radius))
                }
            }
        }
    }
    if (tool == Tool.Currency) TextButton(onClick = {
        reset()
        val previous = values.getValue(From)
        values[From] = values.getValue(To)
        values[To] = previous
    }, enabled = !busy) { Text(t("⇄ 互换币种", "⇄ Swap currencies")) }
    val needsMedia = tool.usesPhoto || tool == Tool.Speech
    if (tool == Tool.Speech) {
        VoiceInput(values.getValue(Source), !busy, media) { reset(); media = it }
    } else if (tool.usesPhoto) {
        val samples = if (nav.isProbe) LocalToolSamples.current else null
        val source = values[Source]
        key(source) {
            MediaPicker(
                photo = true,
                enabled = true,
                picked = media,
                example = samples?.let { { it.photo(tool, source) } },
                extraExamples = samples?.extraPhotos(tool, source, zh).orEmpty(),
            ) {
                cancelPending()
                if (media != null || it == null) diet?.clear()
                reset()
                media = it
            }
        }
    }
    if (askPhoto) Note(t("先翻译图片文字。可以再把译文带到 Lio 提问，不会自动发送。",
        "Translate visible text first. You can take the result to Lio as a draft."))
    if (nav.isProbe) DemoNotice() else Note(tool.notice(zh))
    if (!allowed(tool)) AiNotice()
    Row(
        Modifier
            .fillMaxWidth()
            .heightIn(min = 48.dp)
            .toggleable(
                value = consent,
                enabled = !busy,
                role = Role.Checkbox,
                onValueChange = { consent = it },
            ),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Checkbox(checked = consent, onCheckedChange = null, enabled = !busy)
        Spacer(Modifier.width(8.dp))
        Text(
            if (nav.isProbe) t("仅在本机运行本次演示", "Run this example on device only")
            else t("同意本次发送至香港服务及相关供应商，可能占用额度。",
                "Send once to HK and relevant providers. This may use quota."),
            style = MaterialTheme.typography.bodyMedium,
        )
    }
    val action = when (tool) {
        Tool.Speech -> t("发送语音并翻译", "Send audio to translate")
        Tool.Image, Tool.Layout, Tool.Translate -> t("翻译", "Translate")
        Tool.Menu -> t("读菜单", "Read menu")
        Tool.TaxiLink -> t("获取滴滴链接", "Get DiDi link")
        Tool.Estimate -> t("查看估价", "Get estimate")
        Tool.Currency -> t("查询汇率", "Get rates")
        Tool.Speak -> t("生成语音", "Create audio")
        else -> t("查询", "Search")
    }
    val blankInput = isBlankToolInput(tool, values)
    val ready = !busy && consent && allowed(tool) && (!needsMedia || media != null) &&
        !blankInput &&
        (!nav.isProbe || !needsMedia || media?.example == true)
    if (blankInput) Note(t("请输入文字后再翻译或朗读（空白字符不会提交）。", "Enter text before translating or reading aloud (whitespace is not sent)."))
    if (tool in setOf(Tool.Transport, Tool.Flight, Tool.Airports) && receipt == null && !busy) {
        Note(t("当前状态：", "Status: ") + travelStatusLabel(null, zh))
    }
    Button(onClick = {
        if (ready && sending == null && consent && client.isCurrent() && allowed(tool)) {
            focus.clearFocus()
            reset()
            val snapshot = values.toMap()
            val selected = media
            val ticket = requestTicket.replace()
            sending = scope.launch {
                val result = perform(tool, snapshot, selected)
                if (!requestTicket.accepts(ticket)) return@launch
                if (tool == Tool.Speech) media = null
                if (client.isCurrent() && allowed(tool)) receipt = result
                sending = null
            }
        }
    }, modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp),
        enabled = ready) {
        Text(if (busy) t("处理中…", "Working…") else action)
    }
    if (busy) {
        LinearProgressIndicator(Modifier.fillMaxWidth())
        TextButton(onClick = ::cancelPending) {
            Text(t("取消当前任务", "Cancel current task"))
        }
        if (!nav.isProbe) Note(t("离开或取消不会撤销已发送的请求。", "Leaving or cancelling will not undo a sent request."))
    }
    if (diet != null) MenuDietPanel(diet,enabled = !busy)
    if (tool == Tool.Estimate || tool == Tool.TaxiLink) {
        taxi[Drop]?.takeIf { it.coordinates == values[Drop] }?.address?.let { DriverCard(it) }
    }
    receipt?.let { result ->
        if (client.isCurrent() && allowed(tool)) key(result) {
            val later = tool == Tool.Transport && values[Modes] != "flight" && values[Period] != "morning"
            ReceiptView(result, later, diet)
            val cards = result.report?.cards.orEmpty()
            val lines = cards.mapNotNull { it.translation }.joinToString("\n") { it.translated }
            if (askPhoto && lines.isNotBlank()) Button(onClick = {
                if (client.isCurrent() && nav.canSendToLio) nav.ask(t("请解释图片里的这些文字", "Please explain the text in this image") + "\n" + lines.take(1200))
            }) { Text(t("带译文问 Lio", "Ask Lio about this text")) }
            if (lines.isNotBlank() && lines.length <= 280) TextButton(onClick = {
                request(Tool.Speak, Source to if (values[Source] == "zh") "en" else "zh", Words to lines)
            }) { Text(t("朗读译文", "Read translation aloud")) }
        }
    }
}
private fun Tool.notice(zh: Boolean): String {
    fun say(a: String, b: String) = if (zh) a else b
    return when (this) {
        Tool.Currency -> say("仅获取 ECB 汇率，金额留在本机。", "Only ECB rates are requested. The amount stays on device.")
        Tool.Reverse, Tool.Nearby -> say("只提交手填坐标，保留三位小数。", "Manual coordinates rounded to three decimals.")
        Tool.Estimate, Tool.TaxiLink -> say("提交高德坐标，保留六位小数。不会叫车。", "Sends GCJ-02 points to six decimals. No ride is ordered.")
        Tool.TaxiSearch -> say("仅输入公开地点和中文城市名。", "Use public places and Chinese city names only.")
        Tool.Roadbook -> say("只填中文城市和公开景点，不要填私人地址、行程或备注。", "Enter only a public place and city in Chinese. No personal addresses or notes.")
        Tool.Menu -> say("仅选菜单，切勿包含人脸、订单或过敏资料。识别和解释分别计次。", "Use a menu without faces, orders or allergy data. OCR and explanations count separately.")
        Tool.Translate, Tool.Image, Tool.Layout, Tool.Speech -> say("中英互译。请先去除个人信息。媒体识别和逐行翻译均可能计次。", "Chinese ↔ English. Remove personal data. Recognition and each translated line may count.")
        Tool.Transport -> say("上海时间今天起 60 天内。查询两种方式会分别计次。", "Within 60 days from today in China. Each travel mode can use quota.")
        Tool.Hotel -> say("仅查酒店，住 1–30 晚。不订房或付款。", "Search only, 1–30 nights. No booking or payment.")
        Tool.Metro -> say("按车站编号查周边 800 米。", "Search within 800 m using the station ID.")
        Tool.Speak -> say("最多 280 字，文字会发送给语音服务。", "Up to 280 characters will be sent for speech synthesis.")
        else -> say("只提交本页查询条件。", "Only the search criteria on this page will be sent.")
    }
}

@Composable
internal fun Toolkit.LinkButton(link: Link) {
    val context = LocalContext.current
    var failed by remember(link.url) { mutableStateOf(false) }
    OutlinedButton(onClick = {
        if (client.isCurrent()) {
            val official = runCatching {
                cn.go2china.android.hk.commerce.CustomTabsL1Router.matchOfficialExclusive(
                    venueName = link.label,
                    destinationUrl = link.url,
                )
            }.getOrNull()
            val targetUrl = official?.officialUrl ?: link.url
            val safeHost = cn.go2china.android.hk.lio.verifiedPublicHttpsHost(targetUrl)
            if (safeHost == null) {
                failed = true
            } else {
                val launched = CustomTabsLauncher.launch(
                    context,
                    cn.go2china.android.hk.commerce.L1LinkResolution.OpenCustomTab(
                        url = targetUrl,
                        host = safeHost,
                        partnerId = null,
                        officialOnly = official != null,
                        affiliateActive = false,
                        disclosureRequired = false,
                    ),
                )
                if (!launched) failed = true
            }
        }
    }, enabled = !nav.isProbe, modifier = Modifier.heightIn(min = 48.dp)) {
        Text(t("外部打开 ", "Open externally · ") + link.label)
    }
    if (nav.isProbe) Note(t("离线演示不打开外部链接。", "External links are off in the offline preview."))
    if (failed) Text(t("无法打开链接", "Unable to open link"))
}

@Composable
internal fun Toolkit.ReceiptView(receipt: Receipt, laterTrain: Boolean = false, diet: MenuDiet? = null) {
    receipt.error?.let { code ->
        val message = if (nav.isProbe && (receipt.status == 404 || code == "not_enabled" || code == "unsupported_media"))
            t("没有匹配的离线示例，请选用本页样例。", "No matching offline example. Choose a sample on this page.")
        else when (code) {
            "invalid_input", "invalid_request" -> if (laterTrain && receipt.status == 400)
                t("暂时只能查早上的火车。", "Only morning train searches are available right now.")
                else t("请检查输入格式、日期和文件。", "Check fields, dates and file format.")
            "out_of_service_area", "coordinate_unverified" -> t("位置无法核实或超出范围。", "Location unverified or outside service area.")
            "content_too_complex", "request_too_large" -> t("内容过多或文件过大。", "Too much content or file too large.")
            "file_unavailable" -> t("无法读取文件。", "Cannot read file.")
            "supplier_unavailable", "provider_unavailable", "unavailable", "supplier_timeout" ->
                t("暂时无法取得结果，未自动重试。", "Results unavailable. No automatic retry.")
            "not_enabled" -> t("当前账号暂时不能使用这项服务。", "This service is unavailable for this account.")
            "quota_exceeded", "rate_limited" -> t("已达额度或触发限流。", "Quota or rate limit reached.")
            "request_already_used", "already_sent" -> t("此请求已使用，未重发。", "Request already used. No replay.")
            "sign_in_required", "session_changed" -> t("请重新登录。", "Please sign in again.")
            "place_not_found", "station_not_found" -> t("找不到地点或车站。", "Place or station not found.")
            else -> t("未能确认结果，可能已计次。未自动重发。", "Result unconfirmed. Quota may have been used. No retry.")
        }
        Text(message, color = MaterialTheme.colorScheme.error)
    }
    receipt.report?.let { report ->
        DemoNotice()
        report.pcm?.let { PlaySpeech(client, it, zh) }
        if (report.cards.isEmpty() && report.pcm == null) Text(t("没有结果", "No results"))
        var order by remember(report) { mutableStateOf(MenuOrder()) }
        var mapPoint by remember(client, report) { mutableStateOf<TripMapPoint?>(null) }
        fun adjust(dish: Dish,delta: Int) {
            diet?.cancel()
            order = order.adjust(dish,delta)
        }
        val rideOptions = remember(report) {
            report.cards.mapNotNull { card -> card.taxiPoint?.let { RidePoint(it, card.driverAddress) } }
        }
        report.cards.forEachIndexed { index, card ->
            Surface(color = MaterialTheme.colorScheme.surfaceContainerLow, shape = RoundedCornerShape(18.dp)) {
                Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    SelectionContainer {
                        if (card.travelStatus != null) {
                            val status = travelStatusLabel(card.travelStatus, zh)
                            Text(card.text.replaceFirst(card.travelStatus, status))
                        } else if (card.translation == null) Text(card.text) else Column {
                            Note(card.translation.original)
                            Text(card.translation.translated, style = MaterialTheme.typography.titleLarge)
                        }
                    }
                    card.dish?.let { dish ->
                        Note(dish.spiceLabel(zh))
                        if (diet != null) DishDietCheck(diet,dish)
                        val count = order.quantity(dish)
                        if (count == 0) TextButton({ adjust(dish,1) }) {
                            Text(t("加入点单卡", "Add to order card"))
                        } else Row(verticalAlignment = Alignment.CenterVertically) {
                            TextButton({ adjust(dish,-1) }) { Text("−") }
                            Text("× $count")
                            TextButton({ adjust(dish,1) }, enabled = count < 20) { Text("+") }
                        }
                    }
                    card.driverAddress?.let { DriverCard(it) }
                    card.taxiPoint?.let { point ->
                        val verifiedMapPoint = remember(card, index) { card.toVerifiedTripMapPoint(index) }
                        val search = path.last()
                        val parent = path.getOrNull(path.size - 2)?.page
                        if (parent == Page.Nearby || parent == Page.Essentials) {
                            TextButton(onClick = { chooseCentre(search, point) }) {
                                Text(t("以此为中心搜索", "Search around here"))
                            }
                        } else Row {
                            for (field in listOf(Pickup, Drop)) {
                                val label = if (field == Pickup) t("设为起点", "Pickup") else t("设为终点", "Drop-off")
                                val stop = rideOptions.first { it.coordinates == point && it.address == card.driverAddress }
                                TextButton(onClick = { selectStop(field, stop) }) {
                                    Text(if (taxi[field] === stop) "✓ $label" else label)
                                }
                            }
                        }
                        if (verifiedMapPoint != null) {
                            OutlinedButton(
                                onClick = { if (client.isCurrent()) mapPoint = verifiedMapPoint },
                                modifier = Modifier.heightIn(min = 48.dp),
                            ) {
                                Text(t("在地图查看", "View on map"))
                            }
                        }
                    }
                    card.link?.let { LinkButton(it) }
                }
            }
        }
        val activePoint = mapPoint
        if (activePoint != null && client.isCurrent()) key(client, activePoint.id, activePoint.coordinate) {
            TripMapScreen(
                points = listOf(activePoint),
                language = language,
                onBack = { mapPoint = null },
                initialDay = 1,
                accountScope = client.scope,
                isSessionCurrent = client::isCurrent,
                consentFeatureEnabled = LocationConsentFeature.DEFAULT_ENABLED,
            )
        }
        if (rideOptions.isNotEmpty() &&
            path.getOrNull(path.size - 2)?.page !in listOf(Page.Nearby, Page.Essentials)) RideActions(rideOptions)
        if (!order.empty) {
            Section(t("点单卡", "Order card"))
            Text(order.chinese, style = MaterialTheme.typography.headlineSmall)
            order.subtotal?.let { Text(t("可核对小计", "Subtotal for priced dishes") + " ¥" + it.toPlainString()) }
            val count = order.unpriced
            if (count > 0) Note(t("另有 ${count} 项价格待确认，未计入小计。", "Prices still to confirm · $count excluded from subtotal."))
            Note(t("请与店员确认过敏原和总价，尚未下单。", "Confirm allergens and the total with staff. Nothing has been ordered."))
            if (diet != null && !diet.choices.empty) {
                MenuDietStaff(diet,order)
            } else {
                ShowChinese(t("向店员出示", "Show staff"), "请帮我确认这些菜和价格，谢谢。", order.chinese,
                    "请确认配料、做法及交叉接触风险。此卡不保证食品安全，也没有下单或付款。")
            }
        }
    }
    if (!nav.isProbe && (receipt.requestId != null || receipt.trace != null)) {
        var expanded by remember(receipt) { mutableStateOf(false) }
        TextButton(onClick = { expanded = !expanded }) { Text(t("查询凭据", "Request details")) }
        if (expanded) {
            receipt.requestId?.let { Note("ID · $it") }
            receipt.trace?.let { Note("HK · $it") }
        }
    }
}

@Composable
private fun Toolkit.DriverCard(address: String) {
    ShowChinese(t("向司机出示", "Show driver"), "请送我到这里，谢谢。", address,
        "请先核对终点。没有自动叫车。")
}

@Composable
private fun Toolkit.ShowChinese(action: String, title: String, detail: String, note: String) {
    var open by remember(detail) { mutableStateOf(false) }
    OutlinedButton(onClick = { if (client.isCurrent()) open = true }) { Text(action) }
    if (open && client.isCurrent()) AlertDialog(
        onDismissRequest = { open = false },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                if (nav.isProbe) Text("离线演示 · SAMPLE", color = MaterialTheme.colorScheme.error)
                Text(title, style = MaterialTheme.typography.titleMedium)
                Text(detail, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
                Note(note)
            }
        },
        confirmButton = { TextButton({ open = false }) { Text(t("完成", "Done")) } },
    )
}

@Composable
internal fun DateField(label: String, value: String, enabled: Boolean = true, change: (String) -> Unit) {
    val context = LocalContext.current
    var selecting by remember { mutableStateOf(false) }
    if (selecting) DisposableEffect(Unit) {
        val date = LocalDate.parse(value)
        val dialog = DatePickerDialog(context, { _, y, m, d ->
            change(LocalDate.of(y, m + 1, d).toString())
        }, date.year, date.monthValue - 1, date.dayOfMonth)
        dialog.setOnDismissListener { selecting = false }
        dialog.show()
        onDispose { dialog.dismiss() }
    }
    OutlinedButton({ selecting = true }, Modifier.fillMaxWidth(), enabled = enabled) { Text("$label   ·   $value") }
}
