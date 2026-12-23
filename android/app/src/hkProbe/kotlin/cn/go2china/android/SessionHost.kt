package cn.go2china.android

import android.view.Window
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

// A separate, screenshot-capable APK with no network permission and no real transport.
internal fun protectSession(@Suppress("UNUSED_PARAMETER") window: Window) = Unit

@Composable
internal fun SessionHost(language: String, changeLanguage: () -> Unit) {
    val zh = language == "zh"
    var client by remember { mutableStateOf<ProbeClient?>(null) }
    val signOut = {
        client?.close()
        client = null
    }
    HkShell(client, if (zh) "香港 · 离线模拟" else "HK · Offline test", language, changeLanguage, signOut) { done ->
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(22.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp)) {
            Text(if (zh) "离线验收" else "Offline session", style = MaterialTheme.typography.headlineMedium)
            Text(if (zh) "使用独立的合成会话，无需账号。仅返回本地测试样例。请勿输入个人信息。"
                else "Synthetic session with local replies only. No credentials needed. Keep personal details out of this test.")
            if (client == null) {
                Button(onClick = { client = ProbeClient(); done() }) {
                    Text(if (zh) "进入模拟会话" else "Enter offline session")
                }
                OutlinedButton(onClick = { client = ProbeClient(ProbeMode.Beijing); done() }) {
                    Text(if (zh) "北京行程与消息" else "Beijing trip & messages")
                }
                OutlinedButton(onClick = { client = ProbeClient(ProbeMode.Legacy); done() }) {
                    Text(if (zh) "旧版行程预览 · v2" else "Legacy itinerary · v2")
                }
                Text(if (zh) "手动需求编号为 manual-trip。首次修改会模拟丢回执。退出后清空样例。"
                    else "Use manual-trip for the manual record. Its first edit simulates a lost reply. Samples reset on sign-out.")
            } else {
                Button(onClick = signOut) { Text(if (zh) "退出模拟会话" else "End offline session") }
            }
        }
    }
}
