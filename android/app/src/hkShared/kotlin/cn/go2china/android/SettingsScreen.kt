package cn.go2china.android

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.tools.picks.PickWishlist
import cn.go2china.android.shell.AppDestination
import cn.go2china.android.shell.AppNavigation
import kotlinx.coroutines.launch
import java.io.IOException

@Composable
internal fun SettingsScreen(zh: Boolean, nav: AppNavigation, client: HkClient, probe: String?) {
    val prefs = LocalDisplay.current
    val scope = rememberCoroutineScope()
    var aiDialog by remember { mutableStateOf(false) }
    var saving by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf(false) }
    var wishes by remember { mutableStateOf(false) }
    if (wishes) PickWishlist(prefs.language) { wishes = false }
    var languagePicker by remember { mutableStateOf(false) }
    var deletionDialog by remember { mutableStateOf(false) }
    var about by remember { mutableStateOf(false) }
    BackHandler(saving) {}
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 18.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)) {
        Group {
            Option(zh.copy("我的资料", "My profile")) { nav.open(AppDestination.Me) }
            Option(if (probe == null) zh.copy("管理账号", "Manage account") else zh.copy("切换演示账号与行程", "Switch demo account or trip")) { nav.open(AppDestination.Account) }
            if (probe == null) {
                Option(zh.copy("注销账号与删除数据", "Delete account & data")) { deletionDialog = true }
            }
        }
        Group {
            val activeLocale = cn.go2china.android.i18n.G2CLocale.normalize(prefs.language)
            Option(zh.copy("语言", "Language"), activeLocale.nativeName) { languagePicker = true }
            Text(zh.copy("外观", "Appearance"), Modifier.padding(horizontal = 16.dp, vertical = 8.dp))
            SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth().padding(start = 12.dp, end = 12.dp, bottom = 12.dp)) {
                Appearance.entries.forEachIndexed { index, item ->
                    SegmentedButton(
                        selected = item == prefs.appearance, onClick = { prefs.select(item) },
                        shape = SegmentedButtonDefaults.itemShape(index, Appearance.entries.size), icon = {},
                    ) {
                        Text(when (item) {
                            Appearance.System -> zh.copy("系统", "System")
                            Appearance.Light -> zh.copy("浅色", "Light")
                            Appearance.Dark -> zh.copy("深色", "Dark")
                        })
                    }
                }
            }
        }
        Group {
            Option(zh.copy("隐私与授权", "Privacy and permissions")) { nav.privacy() }
            val title = if (nav.isProbe) zh.copy("模拟问答", "Sample replies") else zh.copy("AI 处理", "AI processing")
            Row(Modifier.fillMaxWidth().clickable(enabled = !saving, role = Role.Switch) { aiDialog = true }
                .padding(horizontal = 16.dp, vertical = 9.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(title, Modifier.weight(1f))
                Switch(checked = nav.canSendToLio, enabled = !saving, onCheckedChange = null)
            }
            if (error) Text(zh.copy("本机未能保存选择，请重试。", "Couldn’t save this choice. Try again."),
                Modifier.padding(16.dp), color = MaterialTheme.colorScheme.error)
        }
        Group {
            Option(zh.copy("我的想去清单", "My wishlist")) { wishes = true }
            Option(zh.copy("离线路书", "Offline roadbook")) { nav.open(AppDestination.Roadbook) }
            Option(zh.copy("行程提醒", "Trip reminders")) { nav.reminders() }
            Option(zh.copy("本地协助", "Local support")) { nav.open(AppDestination.Help) }
            Option(zh.copy("关于 Go2China", "About Go2China"), "Android") { about = true }
        }
        Spacer(Modifier.height(4.dp))
    }
    if (aiDialog) {
        val enable = !nav.canSendToLio
        AlertDialog(
            onDismissRequest = { aiDialog = false },
            title = { Text(if (nav.isProbe) zh.copy("模拟问答", "Sample replies") else zh.copy("AI 处理", "AI processing")) },
            text = {
                Text(when {
                    nav.isProbe -> zh.copy("本次演示只使用本机示例，不会上传信息或改变真实授权。",
                        "This demo uses local examples only. Nothing is uploaded and no account consent changes.")
                    enable -> zh.copy("开启后，你的对话和翻译内容会发到中国大陆北京的阿里云百炼处理；部分聊天回答由中国大陆的 DeepSeek 生成。",
                        "Once on, your chats and translation content are sent to Alibaba Cloud Model Studio in Beijing, mainland China, for processing; some chat replies are generated by DeepSeek in mainland China.")
                    else -> zh.copy("关闭后不能再发起 AI 对话或翻译，已发出的请求无法召回。此选择仅对本机当前账号生效。",
                        "New AI chats and translations will stop. Requests already sent can’t be recalled. This choice applies to this account on this device.")
                })
            },
            confirmButton = {
                TextButton(onClick = {
                    aiDialog = false
                    saving = true
                    scope.launch {
                        try {
                            if (!client.isCurrent()) return@launch
                            if (!nav.isProbe) prefs.saveAI(client.scope, enable)
                            if (client.isCurrent()) nav.canSendToLio = enable
                            error = false
                        } catch (_: IOException) {
                            error = true
                        } finally {
                            saving = false
                        }
                    }
                }) { Text(if (enable) zh.copy("开启", "Turn on") else zh.copy("关闭", "Turn off")) }
            },
            dismissButton = { TextButton(onClick = { aiDialog = false }) { Text(zh.copy("取消", "Cancel")) } },
        )
    }
    if (languagePicker) AlertDialog(
        onDismissRequest = { languagePicker = false },
        title = { Text(zh.copy("选择语言（8 语）", "Select language (8 languages)")) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                cn.go2china.android.i18n.G2CLocale.entries.forEach { entry ->
                    TextButton(
                        onClick = {
                            prefs.selectLanguage(entry.code)
                            languagePicker = false
                        },
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        val suffix = if (entry.code == prefs.language) " ✓" else ""
                        Text("${entry.nativeName} (${entry.code})$suffix")
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = { languagePicker = false }) { Text(zh.copy("完成", "Done")) } },
    )
    if (deletionDialog) AlertDialog(
        onDismissRequest = { deletionDialog = false },
        title = { Text(zh.copy("注销账号与删除数据", "Delete account & data")) },
        text = {
            Text(
                zh.copy(
                    "你可以在「我的 → 隐私与记忆」撤回授权，或通过官方网页入口 go2china.space/account-deletion 发起完整账号与关联数据清除（CLEANUP-API@1）。",
                    "Withdraw consent in Me → Privacy & memory, or initiate full account & data deletion via CLEANUP-API@1 at go2china.space/account-deletion.",
                ),
            )
        },
        confirmButton = {
            TextButton(onClick = {
                deletionDialog = false
                nav.privacy()
            }) { Text(zh.copy("前往隐私与记忆", "Open Privacy & memory")) }
        },
        dismissButton = { TextButton(onClick = { deletionDialog = false }) { Text(zh.copy("关闭", "Close")) } },
    )
    if (about) AlertDialog(onDismissRequest = { about = false }, title = { Text("Go2China") },
        text = { Text(when {
            nav.isProbe -> zh.copy("Android 离线演示版\n\n行程、问答和账号均为本机样例。请勿输入个人资料。",
                "Android offline demo\n\nTrips, replies and accounts are local samples. Please leave out personal details.")
            !cn.go2china.android.BuildConfig.DEBUG -> zh.copy(
                "Go2China Android ${cn.go2china.android.BuildConfig.VERSION_NAME}\n\n您的中国旅行智能助手。登录并验证账号后可使用全部在线服务；AI 生成的出行建议仅供参考，重要规则与预订请以官方渠道核实为准。",
                "Go2China for Android ${cn.go2china.android.BuildConfig.VERSION_NAME}\n\nYour travel companion for China. Sign in to use online services. AI-generated travel suggestions may be inaccurate; verify critical rules and bookings through official channels.",
            )
            else -> zh.copy("Android 内部测试版\n\n请使用测试资料，勿输入真实旅客信息。登录或核实账号后再使用在线服务。",
                "Internal Android build\n\nUse test details only. Sign in and verify your account before using online services.")
        }) },
        confirmButton = { TextButton(onClick = { about = false }) { Text(zh.copy("完成", "Done")) } })
}

@Composable
internal fun Group(content: @Composable ColumnScope.() -> Unit) {
    Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(22.dp),
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant.copy(alpha = .68f)),
        color = MaterialTheme.colorScheme.surface.copy(alpha = .9f)) {
        Column(Modifier.padding(vertical = 4.dp), content = content)
    }
}

@Composable
internal fun Option(title: String, detail: String? = null, click: () -> Unit) {
    Row(Modifier.fillMaxWidth().heightIn(min = 54.dp).clickable(role = Role.Button, onClick = click)
        .padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(title, Modifier.weight(1f))
        if (detail != null) Text(detail, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
