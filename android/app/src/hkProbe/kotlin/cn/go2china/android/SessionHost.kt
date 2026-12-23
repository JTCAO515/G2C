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
import com.google.gson.JsonObject

internal fun protectSession(@Suppress("UNUSED_PARAMETER") window: Window) = Unit

private enum class Preview { Scenes, Intro, Welcome, Setup }

@Composable
internal fun SessionHost(language: String, changeLanguage: () -> Unit) {
    val zh = language == "zh"
    val context = LocalContext.current
    val prefs = remember { context.getSharedPreferences("offline-examples", 0) }
    var mode by remember {
        mutableStateOf(ProbeMode.entries.firstOrNull { it.name == prefs.getString("scene", "Today") })
    }
    val client = remember(mode) { mode?.let { ProbeClient(it, "tf105-offline-" + it.name) } }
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
        null -> ""
    }
    val label = zh.copy("离线演示", "Offline demo") + if (account.isEmpty()) "" else " · $account"
    HkShell(client, label, language, changeLanguage, { select(null) }, ::probeCatalogId) { done ->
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
                Group {
                    for (sample in ProbeMode.entries) {
                        val name = ('A' + sample.ordinal).toString() + "   " + zh.copy(sample.zh, sample.en)
                        Option(name, if (sample == mode) "✓" else null) {
                            if (sample == mode) done() else select(sample)
                        }
                    }
                }
                Group {
                    Option(zh.copy("查看登录页", "Preview sign-in")) { preview = Preview.Intro }
                    if (client != null) {
                        Option(zh.copy("初次设置", "First-time setup")) { preview = Preview.Setup }
                        Option(zh.copy("退出当前演示", "Leave this demo")) { select(null) }
                    }
                }
                Text(zh.copy("每个情境的路书和草稿相互独立。模拟回复和资料更改只保留到切换情境。",
                    "Each scene has its own roadbook and drafts. Sample replies and profile edits reset when you switch."),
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
}

// Only the offline fixture generator emits these catalog references. A provider POI ID
// is not a Picks catalog ID, and a city or display name cannot establish identity.
internal fun probeCatalogId(item: JsonObject): String? {
    val source = item["place"]?.takeIf { it.isJsonObject }?.asJsonObject?.get("source")
    if (source == null || !source.isJsonObject) return null
    val reference = source.asJsonObject.get("reference")?.takeIf { it.isJsonPrimitive }?.asString ?: return null
    return reference.takeIf { it.startsWith("synthetic:catalog:pl_") }?.removePrefix("synthetic:catalog:")
}
