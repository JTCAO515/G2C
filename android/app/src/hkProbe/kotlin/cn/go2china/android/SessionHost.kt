package cn.go2china.android

import android.view.Window
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import cn.go2china.android.hk.auth.HkFirstUse
import cn.go2china.android.hk.auth.HkProbeWelcome
import cn.go2china.android.hk.auth.HkRecoveryPractice
import cn.go2china.android.hk.lio.CardActionState
import cn.go2china.android.hk.lio.ReplyMarkdown
import cn.go2china.android.hk.lio.decodeEvidence
import cn.go2china.android.hk.lio.evaluateCardAction
import cn.go2china.android.hk.me.LocalProfilePractice
import cn.go2china.android.hk.tools.LocalToolSamples
import cn.go2china.android.hk.trips.ProbeReminderRegistry
import cn.go2china.android.hk.trips.ReminderRouteQueue
import cn.go2china.android.shell.AppDestination
import cn.go2china.android.shell.LocalAppNavigation
import com.google.gson.JsonObject

internal fun protectSession(@Suppress("UNUSED_PARAMETER") window: Window) = Unit

private val ProbeMode.sampleScope get() = "tf105-offline-$name"

// Only L survives Activity recreation. No Activity, draft, saved state or profile goes to disk.
internal class PracticeSession : ViewModel() {
    private var current: ProbeClient? = null

    fun enter(): ProbeClient = current?.takeIf { it.isCurrent() }
        ?: ProbeClient(ProbeMode.FirstUse, ProbeMode.FirstUse.sampleScope).also { current = it }

    fun leave(client: ProbeClient) {
        if (current !== client) return
        current = null
        client.close()
    }

    override fun onCleared() { current?.let(::leave) }
}

private enum class Preview { Scenes, Intro, Welcome, Setup }

@Composable
internal fun SessionHost(language: String, changeLanguage: () -> Unit) {
    val zh = language == "zh"
    val context = LocalContext.current
    val prefs = remember { context.getSharedPreferences("offline-examples", 0) }
    var mode by remember {
        mutableStateOf(ProbeMode.entries.firstOrNull { it.name == prefs.getString("scene", "Today") })
    }
    val history = remember { HistorySample(ProbeMode.History.sampleScope) }
    val activity = LocalActivity.current as ComponentActivity
    val session = remember(activity) { ViewModelProvider(activity)[PracticeSession::class.java] }
    val client = remember(mode, session) {
        when (val scene = mode) {
            null -> null
            ProbeMode.FirstUse -> session.enter()
            else -> ProbeClient(scene, scene.sampleScope, context.noBackupFilesDir,
                if (scene == ProbeMode.History) history else null)
        }
    }
    val consumeAppLink = LocalConsumeAppLink.current
    fun clearProbeReminders(oldScope: String?) {
        ReminderRouteQueue.shared.clear()
        consumeAppLink()
        if (!oldScope.isNullOrBlank()) {
            ProbeReminderRegistry.scheduler.cancelAllForAccount(oldScope)
        }
    }
    fun leave() {
        clearProbeReminders(client?.scope)
        if (client?.practice != null) session.leave(client) else client?.close()
    }
    DisposableEffect(client, activity) {
        onDispose {
            if (client?.practice == null || !activity.isChangingConfigurations) {
                leave()
            }
        }
    }
    fun select(next: ProbeMode?) {
        if (next == mode) return
        leave()
        if (next != null) {
            ProbeReminderRegistry.syncAccount(next.sampleScope)
        }
        prefs.edit().putString("scene", next?.name ?: "SignedOut").apply()
        mode = next
    }
    val account = when (mode) {
        ProbeMode.Today -> "A"
        ProbeMode.Empty -> "B"
        ProbeMode.Upcoming -> "C"
        ProbeMode.Completed -> "D"
        ProbeMode.Beijing -> "E"
        ProbeMode.Legacy -> "F"
        ProbeMode.Receipt -> "G"
        ProbeMode.Arrived -> "H"
        ProbeMode.PreArrival -> "I"
        ProbeMode.History -> "J"
        ProbeMode.Recap -> "K"
        ProbeMode.FirstUse -> "L"
        ProbeMode.Conflict -> "M"
        ProbeMode.Answers -> "N"
        ProbeMode.Progress -> "O"
        ProbeMode.Recovery -> "P"
        null -> ""
    }
    val label = zh.copy("离线演示", "Offline demo") + if (account.isEmpty()) "" else " · $account"
    var help by remember(client) { mutableStateOf(false) }
    val accountContent: @Composable (() -> Unit) -> Unit = { done ->
        var preview by remember { mutableStateOf(Preview.Scenes) }
        BackHandler(preview != Preview.Scenes) { preview = Preview.Scenes }
        when (preview) {
            Preview.Intro -> WelcomeIntro(zh) { preview = Preview.Welcome }
            Preview.Welcome -> HkProbeWelcome(language, onHelp = { help = true }) { preview = Preview.Scenes }
            Preview.Setup -> HkFirstUse(checkNotNull(client), language) { preview = Preview.Scenes }
            Preview.Scenes -> Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())
                .padding(18.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                Text(zh.copy("旅行情境", "Travel scenarios"), style = MaterialTheme.typography.titleLarge)
                Text(zh.copy("仅使用本机示例。请勿输入个人信息。", "Local samples only. Please keep personal details out."),
                    style = MaterialTheme.typography.bodyMedium)
                if (client?.practice != null) {
                    Text(zh.copy("L 只用虚构选项。调整屏幕大小会保留已确认的资料。切换账号、退出演示或重启应用后清空。演练月份为 2026 年 12 月，选 2007-01 可模拟暂不可用。",
                        "L uses fictional choices. Confirmed details survive resizing. Switching accounts, leaving the demo or restarting the app clears them. The sample month is Dec 2026. Pick 2007-01 for a temporary error."),
                        style = MaterialTheme.typography.bodySmall)
                    Group { Option(zh.copy("初次设置", "First-time setup")) { preview = Preview.Setup } }
                }
                if (client?.mode == ProbeMode.Conflict) {
                    Text(zh.copy("在行程里核对并确认替换，演练另一端已改计划。重读查看新版，切换情境后重置。",
                        "Review and confirm the change in Trips. Another device will have changed the plan. Read it again to see the new version. Switch scenes to reset."))
                }
                if (client?.mode == ProbeMode.History) Group {
                    Option(zh.copy("J · 仅下次加载更早消息失败", "J · Fail the next earlier page once"),
                        if (client.failEarlier) "✓" else null) { client.toggleEarlierFailure() }
                }
                Group {
                    for (sample in ProbeMode.entries) {
                        val name = ('A' + sample.ordinal).toString() + "   " + zh.copy(sample.zh, sample.en)
                        Option(name, if (sample == mode) "✓" else null) {
                            if (sample == mode) done() else select(sample)
                        }
                    }
                }
                Text(zh.copy("N 和 O 只读示例。N 点回答卡片核对来源。O 首次查看进度会失败，再查可继续。P 只模拟登录和恢复，不需要输入账号信息。",
                    "N and O are read-only. In N, open Answer cards. In O, check Progress again after the first failure. P simulates sign-in and recovery without credentials."),
                    style = MaterialTheme.typography.bodySmall)
                Text(zh.copy("J 的 45 条示例可逐页查看，追加的对话仅在本次应用中保留。K 需要你确认后才添加模拟到访。",
                    "J has 45 sample messages. New replies last for this app session. K adds a sample visit only after you confirm."),
                    style = MaterialTheme.typography.bodySmall)
                Group {
                    Option(zh.copy("查看登录页", "Preview sign-in")) { preview = Preview.Intro }
                    if (client != null) {
                        if (client.practice == null) Option(zh.copy("初次设置", "First-time setup")) { preview = Preview.Setup }
                        Option(zh.copy("退出当前演示", "Leave this demo")) { select(null) }
                    }
                }
                Text(zh.copy("各情境相互独立。G 仅接收 dinner、help、晚餐或求助，模拟回执可跨重启查回。H 和 I 先在行程读取当前出行，再看工具箱。",
                    "G keeps receipts across restarts for dinner, help, 晚餐 or 求助 only. In H and I, load Trips before opening Toolkit."),
                    style = MaterialTheme.typography.bodySmall)
            }
        }
    }
    var recovery by remember(client) { mutableStateOf(client?.mode == ProbeMode.Recovery) }
    CompositionLocalProvider(
        LocalProfilePractice provides client?.practice,
        LocalToolSamples provides ProbeToolSamples,
    ) {
        if (client?.mode == ProbeMode.Recovery && (recovery || !client.isCurrent())) {
            // No account tabs are mounted during handoff, including after simulated expiry.
            HkShell(null, label, language, changeLanguage, { select(null) }, accountHelp = { help = true }) {
                HkRecoveryPractice(client, language,
                    onExpire = {
                        clearProbeReminders(client.scope)
                        client.close()
                        prefs.edit().putString("scene", "SignedOut").apply()
                    },
                    onExit = { select(null) },
                    onReturnToDemo = { if (client.isCurrent()) recovery = false })
            }
        } else {
            HkShell(client, label, language, changeLanguage, { select(null) }, ::probeCatalogId,
                arrivalForTrip = { id -> client?.arrival(id) },
                extraHeader = {
                    client?.recovery?.let { ReceiptHeader(it, zh) }
                    if (client?.mode == ProbeMode.Recovery) {
                        TextButton({ recovery = true }, Modifier.fillMaxWidth()) {
                            Text(zh.copy("登录与恢复演练", "Sign-in and recovery"))
                        }
                    }
                    if (client?.mode == ProbeMode.Answers) RichSamplesHeader(zh)
                    if (client?.mode == ProbeMode.Recap) RecapSampleHeader(client, zh)
                    if (client?.mode == ProbeMode.Conflict) {
                        val nav = LocalAppNavigation.current
                        TextButton({ nav.open(AppDestination.Trips) }, Modifier.fillMaxWidth()) {
                            Text(zh.copy("演练另一端先修改 · 查看行程", "Simulate a conflicting edit · View trips"))
                        }
                    }
                },
                accountHelp = if (client?.practice != null) ({ help = true }) else null,
                account = accountContent)
        }
        if (help) SupportOverlay(zh, label, language = language) { help = false }
    }
}

// Only the offline fixture generator emits these catalog references. A provider POI ID
// is not a Picks catalog ID, and a city or display name cannot establish identity.
internal fun probeCatalogId(item: JsonObject): String? {
    val source = item["place"]?.takeIf { it.isJsonObject }?.asJsonObject?.get("source")
    if (source == null || !source.isJsonObject) return null
    val reference = source.asJsonObject.get("reference")?.takeIf { it.isJsonPrimitive }?.asString ?: return null
    return reference.takeIf { it.startsWith("synthetic:catalog:pl_") }?.removePrefix("synthetic:catalog:")
}

@Composable
private fun ReceiptHeader(service: ReceiptScenario, zh: Boolean) {
    var opened by remember { mutableStateOf(false) }
    val evidence = service.evidence
    TextButton(onClick = { opened = true }, modifier = Modifier.fillMaxWidth().heightIn(min = 44.dp)) {
        val count = evidence?.reads
        Text(when (count) {
            null -> zh.copy("试发 dinner 或 help · 查看说明", "Send dinner or help · Details")
            else -> zh.copy("回执演练 · 已核对 $count/3 次", "Receipt demo · Checked $count/3")
        })
    }
    if (opened) AlertDialog(
        onDismissRequest = { opened = false },
        title = { Text(zh.copy("本机回执演练", "Offline receipt demo")) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(zh.copy("只发 dinner、help、晚餐或求助。发出后模拟丢回执。第一次查询失败，第二次尚不可见，第三次返回原回执。重新进入也会查询一次。",
                    "Send dinner, help, 晚餐 or 求助. The reply is lost. The first check fails, the second finds no receipt and the third returns the original. Reopening also checks once."))
                if (evidence != null) {
                    Text("ID  " + evidence.id)
                    Text("SHA-256  " + evidence.hash, style = MaterialTheme.typography.bodySmall)
                    Text(zh.copy("模拟服务端保留的不同消息数", "Distinct messages in this demo") + " · " + evidence.accepted)
                }
            }
        },
        confirmButton = { TextButton(onClick = { opened = false }) { Text(zh.copy("关闭", "Close")) } },
    )
}

internal enum class NegativeSampleOutcome { Rejected, Degraded, UnexpectedlyAccepted }

/**
 * Classifies an offline negative fixture by inspecting both decode exceptions and
 * dropped/degraded cards (`AnswerEvidence.optionalCard` intentionally swallows invalid cards).
 */
internal fun evaluateNegativeSample(
    json: JsonObject,
    knownPlaceIds: Set<String> = emptySet(),
): NegativeSampleOutcome {
    val evidence = runCatching { decodeEvidence(json, "") }.getOrNull()
        ?: return NegativeSampleOutcome.Rejected
    if (evidence.cards.isEmpty()) return NegativeSampleOutcome.Rejected
    return if (evidence.cards.all { evaluateCardAction(it, knownPlaceIds = knownPlaceIds) is CardActionState.Degraded }) {
        NegativeSampleOutcome.Degraded
    } else {
        NegativeSampleOutcome.UnexpectedlyAccepted
    }
}

internal fun NegativeSampleOutcome.displayLabel(zh: Boolean): String = when (this) {
    NegativeSampleOutcome.Rejected -> if (zh) "已拦截" else "rejected"
    NegativeSampleOutcome.Degraded -> if (zh) "已降级（原件缺失）" else "degraded (missing original)"
    NegativeSampleOutcome.UnexpectedlyAccepted -> if (zh) "未拦截" else "accepted"
}

@Composable
private fun RichSamplesHeader(zh: Boolean) {
    var opened by remember { mutableStateOf(false) }
    TextButton(onClick = { opened = true }, modifier = Modifier.fillMaxWidth().heightIn(min = 44.dp)) {
        Text(zh.copy("R9 · 富文本 Markdown 与全量目录工具卡样例", "R9 · Rich Markdown & full catalog cards"))
    }
    if (!opened) return
    val groups = remember {
        listOf(
            "工具卡 A (metro/taxi/transport)" to RichMarkdownAndCatalogSamples.toolCardsGroupA(),
            "工具卡 B (currency)" to RichMarkdownAndCatalogSamples.toolCardsGroupB(),
            "目录卡 A (ask/driver/source/steps)" to RichMarkdownAndCatalogSamples.catalogCardsGroupA(),
            "目录卡 B (local_help/allergy/pick/save_phrase)" to RichMarkdownAndCatalogSamples.catalogCardsGroupB(),
            "目录卡 C (shop_assist)" to RichMarkdownAndCatalogSamples.shopAssistCard(),
        ).map { (label, json) ->
            label to runCatching { decodeEvidence(json, "") }
        }
    }
    val negatives = remember {
        RichMarkdownAndCatalogSamples.negativeSamples().mapValues { (_, json) ->
            evaluateNegativeSample(json)
        }
    }
    Dialog(
        onDismissRequest = { opened = false },
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Surface(Modifier.fillMaxSize().safeDrawingPadding()) {
            Column(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(
                    zh.copy("R9 富文本 Markdown 与目录工具卡（离线只读）", "R9 Rich Markdown & catalog cards (offline)"),
                    style = MaterialTheme.typography.titleMedium,
                )
                Column(
                    Modifier.weight(1f).verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Surface(tonalElevation = 1.dp, shape = MaterialTheme.shapes.medium) {
                        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            Text(zh.copy("Markdown 安全渲染", "Safe Markdown rendering"),
                                style = MaterialTheme.typography.labelLarge)
                            ReplyMarkdown(RichMarkdownAndCatalogSamples.RICH_MARKDOWN_ANSWER)
                        }
                    }
                    for ((label, decoded) in groups) {
                        Surface(tonalElevation = 1.dp, shape = MaterialTheme.shapes.medium) {
                            Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                Text(label, style = MaterialTheme.typography.labelLarge)
                                val evidence = decoded.getOrNull()
                                if (evidence == null) {
                                    Text("decode_error", color = MaterialTheme.colorScheme.error)
                                } else {
                                    for (card in evidence.cards) {
                                        val state = evaluateCardAction(card)
                                        Text("${card::class.simpleName} · ${state::class.simpleName}",
                                            style = MaterialTheme.typography.bodySmall)
                                    }
                                }
                            }
                        }
                    }
                    Surface(tonalElevation = 1.dp, shape = MaterialTheme.shapes.medium) {
                        Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Text(zh.copy("负例严格拦截结果", "Negative sample rejection checks"),
                                style = MaterialTheme.typography.labelLarge)
                            for ((name, outcome) in negatives) {
                                Text(
                                    "$name → ${outcome.displayLabel(zh)}",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = if (outcome == NegativeSampleOutcome.UnexpectedlyAccepted) {
                                        MaterialTheme.colorScheme.error
                                    } else {
                                        LocalContentColor.current
                                    },
                                )
                            }
                        }
                    }
                }
                TextButton(onClick = { opened = false }, modifier = Modifier.fillMaxWidth()) {
                    Text(zh.copy("关闭", "Close"))
                }
            }
        }
    }
}
