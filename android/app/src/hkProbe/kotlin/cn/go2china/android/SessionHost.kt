package cn.go2china.android

import android.view.Window
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.auth.HkFirstUse
import cn.go2china.android.hk.auth.HkWelcome
import cn.go2china.android.hk.me.LocalProfilePractice
import com.google.gson.JsonObject

internal fun protectSession(@Suppress("UNUSED_PARAMETER") window: Window) = Unit

private val ProbeMode.sampleScope get() = "tf105-offline-$name"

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
    val client = remember(mode) { mode?.let {
        ProbeClient(it, it.sampleScope, context.noBackupFilesDir,
            if (it == ProbeMode.History) history else null)
    } }
    DisposableEffect(client) { onDispose { client?.close() } }
    fun select(next: ProbeMode?) {
        if (next == mode) return
        client?.close()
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
        null -> ""
    }
    val label = zh.copy("离线演示", "Offline demo") + if (account.isEmpty()) "" else " · $account"
    val accountContent: @Composable (() -> Unit) -> Unit = { done ->
        var preview by remember { mutableStateOf(Preview.Scenes) }
        var notice by remember { mutableStateOf(false) }
        BackHandler(preview != Preview.Scenes) { preview = Preview.Scenes }
        when (preview) {
            Preview.Intro -> WelcomeIntro(zh) { preview = Preview.Welcome }
            Preview.Welcome -> HkWelcome(language, { notice = true }, { notice = true })
            Preview.Setup -> HkFirstUse(checkNotNull(client), language) { preview = Preview.Scenes }
            Preview.Scenes -> Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())
                .padding(18.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                Text(zh.copy("旅行情境", "Travel scenarios"), style = MaterialTheme.typography.titleLarge)
                Text(zh.copy("仅使用本机示例。请勿输入个人信息。", "Local samples only. Please keep personal details out."),
                    style = MaterialTheme.typography.bodyMedium)
                if (client?.practice != null) {
                    Text(zh.copy("L 只用虚构选项，换账号或重启后清空。模拟时间为 2026 年 12 月，2007-01 用于演练暂不可用。",
                        "L uses fictional choices and resets on account change or restart. The sample month is Dec 2026. Pick 2007-01 for a temporary error."),
                        style = MaterialTheme.typography.bodySmall)
                    Group { Option(zh.copy("初次设置", "First-time setup")) { preview = Preview.Setup } }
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
        if (notice) AlertDialog(
            onDismissRequest = { notice = false },
            text = { Text(zh.copy("这是离线预览，不会登录或发送验证码。",
                "Offline preview. Sign-in and code delivery are unavailable.")) },
            confirmButton = { TextButton(onClick = { notice = false }) { Text(zh.copy("知道了", "OK")) } },
        )
    }
    CompositionLocalProvider(LocalProfilePractice provides client?.practice) {
        HkShell(client, label, language, changeLanguage, { select(null) }, ::probeCatalogId,
            arrivalForTrip = { id -> client?.arrival(id) },
            extraHeader = {
                client?.recovery?.let { ReceiptHeader(it, zh) }
                if (client?.mode == ProbeMode.Recap) RecapSampleHeader(client, zh)
            }, account = accountContent)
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
