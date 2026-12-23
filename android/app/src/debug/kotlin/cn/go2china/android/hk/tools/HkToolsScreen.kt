package cn.go2china.android.hk.tools

import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.core.HkClient
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.IOException
import java.time.DateTimeException

@Composable
internal fun HkToolsScreen(client: HkClient, language: String) = key(client, language) {
    val zh = language == "zh"
    var selected by remember { mutableStateOf<Tool?>(null) }
    val taxi = remember { mutableStateMapOf<Field, String>() }
    val tool = selected
    if (tool == null) {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(if (zh) "旅行工具" else "Toolkit", style = MaterialTheme.typography.headlineMedium)
            Text(if (zh) "服务按账号开放。请勿输入个人资料。" else "Access depends on your account. Avoid personal data.")
            Tool.entries.chunked(2).forEach { pair ->
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    pair.forEach { entry ->
                        OutlinedButton(onClick = { selected = entry }, modifier = Modifier.weight(1f)) {
                            Text(if (zh) entry.zh else entry.en)
                        }
                    }
                }
            }
            Text(if (zh) "精选和签名内容尚未向 Android 开放。" else "Picks and signed content are unavailable on Android.")
        }
    } else key(tool) {
        BackHandler { selected = null }
        ToolPage(client, language, tool, taxi) { selected = null }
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
private fun ToolPage(
    client: HkClient, language: String, tool: Tool, taxi: MutableMap<Field, String>, back: () -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val zh = language == "zh"
    fun say(a: String, b: String) = if (zh) a else b
    val values = remember { tool.fields.map { it to (taxi[it] ?: it.default()) }.toMutableStateMap() }
    var media by remember { mutableStateOf<Uri?>(null) }
    var consent by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var receipt by remember { mutableStateOf<Receipt?>(null) }
    fun reset() {
        receipt = null
        consent = false
    }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) {
        if (client.isCurrent()) {
            reset()
            media = it
        }
    }
    val fileNeeded = tool.usesPhoto || tool == Tool.Speech
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)) {
        TextButton(onClick = back) { Text(say("‹ 工具箱", "‹ Toolkit")) }
        Text(say(tool.zh, tool.en), style = MaterialTheme.typography.headlineSmall)
        Text(tool.notice(zh))
        for (field in tool.fields) {
            if (field == Field.Period && values[Field.Modes] == "flight") continue
            val label = say(field.zh, field.en)
            fun edit(value: String) {
                reset()
                values[field] = value
                if (field == Field.Pickup || field == Field.Drop) taxi[field] = value
            }
            if (field.options.isEmpty()) {
                OutlinedTextField(value = values.getValue(field), onValueChange = { edit(it) },
                    label = { Text(label) }, enabled = !busy, modifier = Modifier.fillMaxWidth(),
                    singleLine = field != Field.Words)
            } else {
                var expanded by remember(field) { mutableStateOf(false) }
                Box {
                    OutlinedButton(onClick = { expanded = true }, enabled = !busy) {
                        Text("$label · ${values[field]} ▾")
                    }
                    DropdownMenu(expanded, { expanded = false }) {
                        val choices = if (tool == Tool.Metro && field == Field.Category) field.options.take(4)
                            else field.options.toList()
                        for (option in choices) DropdownMenuItem(text = { Text(option) }, onClick = {
                            expanded = false
                            edit(option)
                        })
                    }
                }
            }
        }
        if (fileNeeded) {
            Text(if (tool.usesPhoto) say("仅 JPEG / PNG，最多 12 MiB，发送前去除元数据。", "JPEG / PNG up to 12 MiB. Metadata removed.")
                else say("16 kHz 单声道 PCM16 WAV，最多 60 秒。", "16 kHz mono PCM16 WAV, up to 60 s."))
            OutlinedButton(enabled = !busy, onClick = {
                try {
                    picker.launch(if (tool.usesPhoto) "image/*" else "audio/*")
                } catch (_: ActivityNotFoundException) {
                    receipt = Receipt(null, null, error = "file_unavailable")
                }
            }) { Text(if (media == null) say("选择文件", "Choose file") else say("已选文件，重新选择", "File selected · Change")) }
        }
        Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
            Checkbox(checked = consent, enabled = !busy, onCheckedChange = { consent = it })
            Text(say("同意本次发送到香港服务及相关供应商，可能占用额度。", "Send once to HK and relevant providers. This may use quota."))
        }
        Button(enabled = consent && !busy && (!fileNeeded || media != null), onClick = {
            if (!busy && consent && client.isCurrent()) {
                busy = true
                reset()
                val snapshot = values.toMap()
                val uri = media
                scope.launch {
                    val result = withContext(Dispatchers.IO) {
                        val call = try {
                            ToolCall.prepare(client, readForm(context.contentResolver, tool, language, snapshot, uri))
                        } catch (_: IllegalArgumentException) {
                            return@withContext Receipt(null, null, error = "invalid_input")
                        } catch (_: DateTimeException) {
                            return@withContext Receipt(null, null, error = "invalid_input")
                        } catch (_: IOException) {
                            return@withContext Receipt(null, null, error = "file_unavailable")
                        } catch (_: SecurityException) {
                            return@withContext Receipt(null, null, error = "file_unavailable")
                        }
                        ensureActive()
                        call.execute()
                    }
                    if (client.isCurrent()) receipt = result
                    busy = false
                }
            }
        }) { Text(if (busy) say("查询中…", "Working…") else say("查询", "Run")) }
        if (busy) Text(say("离开不会撤销已发送的请求。", "Leaving will not undo a sent request."))
        receipt?.let {
            val laterTrain = tool == Tool.Transport && values[Field.Modes] != "flight" && values[Field.Period] != "morning"
            if (client.isCurrent()) ReceiptView(client, it, zh, laterTrain, taxi)
        }
    }
}

@Composable
private fun ReceiptView(
    client: HkClient, receipt: Receipt, zh: Boolean, laterTrain: Boolean, taxi: MutableMap<Field, String>,
) {
    fun say(a: String, b: String) = if (zh) a else b
    val context = LocalContext.current
    receipt.error?.let { code ->
        val message = when (code) {
            "invalid_input", "invalid_request" -> if (laterTrain && receipt.status == 400)
                say("暂时只能查早上的火车。", "Only morning train searches are available right now.")
                else say("请检查输入格式、日期和文件。", "Check fields, dates and file format.")
            "out_of_service_area", "coordinate_unverified" -> say("位置无法核实或超出范围。", "Location unverified or outside service area.")
            "content_too_complex", "request_too_large" -> say("内容过多或文件过大。", "Too much content or file too large.")
            "file_unavailable" -> say("无法读取文件。", "Cannot read file.")
            "not_enabled" -> say("此服务未开放。", "Service unavailable for this account.")
            "quota_exceeded", "rate_limited" -> say("已达额度或触发限流。", "Quota or rate limit reached.")
            "request_already_used", "already_sent" -> say("此请求已使用，未重发。", "Request already used. No replay.")
            "sign_in_required", "session_changed" -> say("请重新登录。", "Please sign in again.")
            "place_not_found", "station_not_found" -> say("找不到地点或车站。", "Place or station not found.")
            else -> say("未能确认结果，可能已计次。未自动重发。", "Result unconfirmed. Quota may have been used. No retry.")
        }
        Text("$message · $code", color = MaterialTheme.colorScheme.error)
    }
    receipt.report?.let { report ->
        report.pcm?.let { PlaySpeech(client, it, zh) }
        if (report.cards.isEmpty() && report.pcm == null) Text(say("没有结果", "No results"))
        report.cards.forEach { card ->
            HorizontalDivider()
            Text(card.text)
            card.taxiPoint?.let { point ->
                Row {
                    for (field in listOf(Field.Pickup, Field.Drop)) {
                        val label = if (field == Field.Pickup) say("设为起点", "Pickup") else say("设为终点", "Drop-off")
                        TextButton(onClick = { if (client.isCurrent()) taxi[field] = point }) {
                            Text(if (taxi[field] == point) "✓ $label" else label)
                        }
                    }
                }
                Text(say("返回工具箱查看估价或获取滴滴链接。", "Return to Toolkit for an estimate or DiDi link."))
            }
            card.link?.let { link ->
                var failed by remember(link) { mutableStateOf(false) }
                OutlinedButton(onClick = {
                    if (client.isCurrent()) {
                        try {
                            context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(link.url)).addCategory(Intent.CATEGORY_BROWSABLE))
                        } catch (_: ActivityNotFoundException) {
                            failed = true
                        } catch (_: SecurityException) {
                            failed = true
                        }
                    }
                }) { Text(say("在外部打开 ", "Open externally · ") + link.label) }
                if (failed) Text(say("无法打开链接", "Unable to open link"))
            }
        }
    }
    receipt.requestId?.let { Text("ID · $it", style = MaterialTheme.typography.bodySmall) }
    receipt.trace?.let { Text("HK · $it", style = MaterialTheme.typography.bodySmall) }
}
