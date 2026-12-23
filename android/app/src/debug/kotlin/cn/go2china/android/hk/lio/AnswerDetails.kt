package cn.go2china.android.hk.lio

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.currentStateAsState
import cn.go2china.android.hk.me.MeApi
import cn.go2china.android.hk.me.WalletPage
import cn.go2china.android.hk.me.WalletStore
import cn.go2china.android.hk.me.walletKey
import cn.go2china.android.hk.tools.Field
import cn.go2china.android.hk.tools.RidePoint
import cn.go2china.android.hk.tools.Tool
import cn.go2china.android.hk.tools.Toolkit
import cn.go2china.android.hk.tools.ToolPage
import cn.go2china.android.hk.tools.cityLabel
import cn.go2china.android.hk.tools.picks.*
import cn.go2china.android.hk.trips.DriverDialog
import cn.go2china.android.hk.trips.DriverPlace
import cn.go2china.android.hk.trips.GuideStop
import cn.go2china.android.hk.trips.containsHan
import cn.go2china.android.shell.*
import kotlinx.coroutines.*
import java.io.IOException
import java.time.DateTimeException

@Composable
internal fun AnswerDetails(
    page: LioPage, message: LioMessage, language: String, close: () -> Unit, put: (String) -> Unit,
) {
    val session = requireNotNull(page.session)
    val active = LocalLifecycleOwner.current.lifecycle.currentStateAsState().value == Lifecycle.State.RESUMED
    if (!active || !session.isCurrent()) {
        LaunchedEffect(Unit) { close() }
        return
    }
    val nav = LocalAppNavigation.current
    val origin = remember(page, message) { ReplyOrigin(session, page, message) }
    val zh = language == "zh"
    val plan = message.itinerary
    val placeLookup = plan?.contentVersion == "structured.4"
    val scope = rememberCoroutineScope()
    val kit = remember(session, language) { Toolkit(session, language, nav) }
    var reading by remember { mutableStateOf(false) }
    var loaded by remember { mutableStateOf(false) }
    var failed by remember { mutableStateOf(false) }
    var cards by remember { mutableStateOf<AnswerEvidence?>(null) }
    var places by remember { mutableStateOf<Map<String, GuideStop>?>(null) }
    var driver by remember { mutableStateOf<DriverPlace?>(null) }
    var phrase by remember { mutableStateOf<String?>(null) }
    var wallet by remember { mutableStateOf(false) }
    var pick by remember { mutableStateOf<Pick?>(null) }
    fun t(c: String, e: String) = language.t(c, e)
    fun ask(text: String) {
        close()
        if (session.isCurrent()) put(text)
    }
    fun read() {
        if (reading || !session.isCurrent()) return
        reading = true
        loaded = false
        failed = false
        cards = null
        places = null
        scope.launch {
            try {
                if (placeLookup) places = withContext(Dispatchers.IO) { origin.trip() }
                else cards = withContext(Dispatchers.IO) { origin.cards() }
                loaded = true
            } catch (_: IOException) {
                failed = true
            } catch (_: IllegalArgumentException) {
                failed = true
            } catch (_: DateTimeException) {
                failed = true
            } finally {
                reading = false
                if (!session.isCurrent()) close()
            }
        }
    }

    val route = kit.path.lastOrNull()
    if (route != null) {
        val tool = requireNotNull(route.tool)
        PicksPage(if (zh) tool.zh else tool.en, zh, kit::back) {
            Column(Modifier.fillMaxSize().verticalScroll(route.scroll).padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)) {
                kit.ToolPage(tool, route.initial)
            }
        }
        return
    }
    val selected = pick
    if (selected != null) {
        PicksPage(selected.name(zh), zh, { pick = null }) {
            PlaceDetails(selected, zh, null) { ask(selected.question(zh)) }
        }
        return
    }
    if (wallet) {
        val directory = LocalContext.current.noBackupFilesDir
        val api = remember(session) { MeApi(session) }
        val store = remember(session) { WalletStore(session, directory, ::walletKey) }
        // WalletPage owns its header, editor and back stack. Keep only the modal boundary here.
        Dialog(onDismissRequest = { wallet = false },
            properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
            Surface(Modifier.fillMaxSize()) {
                Column(Modifier.safeDrawingPadding().imePadding()) {
                    if (nav.isProbe) Text(t("离线演示", "Offline demo"),
                        Modifier.align(Alignment.CenterHorizontally).padding(top = 6.dp),
                        style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
                    WalletPage(api, language, store, {}, { wallet = false })
                }
            }
        }
        return
    }

    PicksPage(t("回答卡片", "Answer cards"), zh, close) {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(message.text, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            Text(t("回答来源", "Sources"), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
            if (message.citations.isEmpty()) {
                Text(t("这条回答没有附带公开来源。", "No public sources were attached to this reply."))
            }
            message.citations.forEach { Citation(it, language) }
            HorizontalDivider()
            if (plan != null) {
                Text(plan.title, style = MaterialTheme.typography.titleLarge)
                Text(t("回答中的行程 · 第 ${plan.revision.version} 版", "Itinerary in this reply · Version ${plan.revision.version}"))
                Text(t("仅为对话摘要，不代表预订或保存回执。", "A chat summary, not a booking or save receipt."))
                if (placeLookup) {
                    OutlinedButton(::read, enabled = !reading) { Text(t("核对行程原件", "Check original itinerary")) }
                } else {
                    Text(t("这版摘要没有可核对的地点原件。", "No place references for this version."))
                    OutlinedButton(::read, enabled = !reading) { Text(t("核对行程偏好来源", "Check trip preference sources")) }
                }
            } else {
                Text(t("查看原会话附带的地点、工具和出示卡。仅部分早期回答提供。", "Look up places, tools and show cards attached to earlier replies."))
                OutlinedButton(::read, enabled = !reading) { Text(t("查看原回答卡片", "Read original cards")) }
            }
            if (reading) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (failed) Text(t("无法核实这条回答的原件。请稍后再试。", "Couldn’t verify the original. Try again later."),
                color = MaterialTheme.colorScheme.error)
            if (loaded && placeLookup) {
                val verified = places
                if (verified == null) Text(t("未找到同一版行程。", "No matching itinerary found."))
                else {
                    Text(t("已匹配原行程版本和内容", "Itinerary version and content match"), color = MaterialTheme.colorScheme.tertiary)
                    plan.days.forEachIndexed { i, stops ->
                        Text(t("第 ${i + 1} 天", "Day ${i + 1}"), fontWeight = FontWeight.Bold)
                        for (stop in stops) {
                            val item = verified.getValue(stop.id)
                            Text(item.name(zh))
                            if (item.point != null && item.zh.containsHan()) {
                                item.address?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
                                OutlinedButton({ driver = DriverPlace(item.zh, item.address, true) }) {
                                    Text(t("出示中文地点", "Show destination in Chinese"))
                                }
                            } else Text(t("地点未核实", "Place not verified"), style = MaterialTheme.typography.bodySmall)
                        }
                    }
                }
                Button({ close(); nav.open(AppDestination.Trips) }) { Text(t("查看我的行程", "View my trips")) }
            }
            if (loaded && !placeLookup) {
                val evidence = cards
                if (evidence == null || (evidence.cards.isEmpty() && evidence.places.isEmpty() &&
                        evidence.preferences.isEmpty() && !evidence.hiddenMemory && !evidence.memoryPrompt)) {
                    Text(t("没有可用的原回答卡片。", "No original cards available."))
                }
                if (evidence != null) {
                    if (evidence.places.isNotEmpty()) WithCatalog(zh) { catalog ->
                        Text(t("回答中的地点", "Places in this reply"), fontWeight = FontWeight.Bold)
                        for (span in evidence.places) {
                            val place = catalog.singleOrNull { it.id == span.id }
                            if (place == null) Text(t("${span.name} · 暂无随包详情", "${span.name} · No bundled details"))
                            else OutlinedButton({ pick = place }, Modifier.fillMaxWidth()) { Text(place.name(zh)) }
                        }
                    }
                    for (card in evidence.cards) {
                        when (card) {
                            is AnswerCard.Metro -> {
                                Text(card.city)
                                Button({ close(); nav.openToday(TodayTool.Metro) }) { Text(t("看地铁线路", "Metro map")) }
                            }
                            is AnswerCard.Driver -> {
                                Text(card.destination)
                                card.drop?.let { point ->
                                    OutlinedButton({
                                        kit.selectStop(Field.Drop, RidePoint(point, listOfNotNull(card.destination, card.address).joinToString("\n")))
                                        kit.request(Tool.Estimate, Field.Drop to point)
                                    }) { Text(t("核对打车路线", "Review taxi route")) }
                                }
                                Button({ driver = DriverPlace(card.destination, card.address, false) }) {
                                    Text(t("出示给司机", "Show to driver"))
                                }
                            }
                            is AnswerCard.Transport -> {
                                Text(card.from.cityLabel(zh) + " → " + card.to.cityLabel(zh))
                                Button({ kit.request(Tool.Transport, Field.Start to card.from, Field.End to card.to) }) {
                                    Text(t("查火车和航班", "Trains & flights"))
                                }
                            }
                            is AnswerCard.Currency -> Button({
                                if (card.quote == null) kit.request(Tool.Currency)
                                else kit.request(Tool.Currency, Field.From to card.quote, Field.To to "CNY")
                            }) { Text(t("汇率换算", "Convert currency")) }
                            is AnswerCard.Phrase -> {
                                Text(card.gloss)
                                Button({ phrase = card.zh }) { Text(t("出示中文", "Show in Chinese")) }
                            }
                            is AnswerCard.Source -> Citation(card.source, language)
                            is AnswerCard.Steps -> card.lines.forEachIndexed { index, text -> Text("${index + 1}. $text") }
                            is AnswerCard.Allergy -> {
                                Text(t("核对过敏原", "Review possible allergens"), fontWeight = FontWeight.Bold)
                                if (card.options.isNotEmpty()) Text(card.options.joinToString(" · ") { if (zh) it.zh else it.en })
                                Text(t("这些只是待核对的选项。没有确认或保存任何过敏信息。", "These are suggestions only. No allergy has been confirmed or saved."))
                                Button({ wallet = true }) { Text(t("到我的卡包自行核对", "Review in My cards")) }
                            }
                        }
                    }
                    if (evidence.hiddenMemory || evidence.memoryPrompt || evidence.preferences.isNotEmpty()) {
                        if (evidence.preferences.isNotEmpty()) {
                            Text(t("回答参考了已记住的偏好", "Saved preferences used in this reply"))
                            Text(evidence.preferences.joinToString(" · ") { it.title })
                        } else Text(t("未核实记忆授权或偏好，未展示记忆内容。", "No verified memory permission or preference to display."))
                        TextButton({ close(); nav.privacy() }) { Text(t("查看隐私设置", "Review privacy settings")) }
                    }
                }
            }
        }
    }
    driver?.let { DriverDialog(it, zh) { driver = null } }
    phrase?.let { line ->
        AlertDialog(onDismissRequest = { phrase = null }, confirmButton = {
            TextButton({ phrase = null }) { Text(t("完成", "Done")) }
        }, text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                if (nav.isProbe) Text(t("离线演示", "Offline demo"), style = MaterialTheme.typography.labelMedium)
                Text(line, style = MaterialTheme.typography.headlineMedium)
            }
        })
    }
}

@Composable
private fun Citation(source: AnswerSource, language: String) {
    Column {
        Text(source.title, fontWeight = FontWeight.Medium)
        Text(listOfNotNull(source.host ?: language.t("没有可核对的公开网址", "No verifiable public URL"), source.day?.toString())
            .joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
