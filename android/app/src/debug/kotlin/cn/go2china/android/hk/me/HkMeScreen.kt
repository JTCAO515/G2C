package cn.go2china.android.hk.me

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.core.HkClient
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@Composable
internal fun HkMeScreen(client: HkClient, language: String, onSignedOut: () -> Unit) {
    key(client, language) {
        val api = remember { MeApi(client) }
        val scope = rememberCoroutineScope()
        fun t(en: String, zh: String) = if (language == "zh") zh else en
        var result by remember { mutableStateOf("") }
        var busy by remember { mutableStateOf(false) }
        var error by remember { mutableStateOf<Issue?>(null) }
        var page by remember { mutableStateOf<MemoryPage?>(null) }
        var editing by remember { mutableStateOf<Editor?>(null) }
        var attempt by remember { mutableStateOf("") }

        fun load(editor: Editor? = null, block: () -> Pair<String,MemoryPage?>) {
            if (busy) return
            editing = null
            busy = true
            result = ""
            page = null
            error = null
            scope.launch {
                try {
                    val (answer, rows) = withContext(Dispatchers.IO) { block() }
                    if (api.current()) {
                        editing = editor
                        result = answer
                        page = rows
                    } else error = Issue.SESSION
                } catch (e: MeFailure) {
                    error = e.issue
                } finally {
                    busy = false
                }
            }
        }
        fun show(block: () -> String) = load { block() to null }
        fun consentText(state: Consent) = when {
            state.outdated -> t("Review the updated consent before use.", "同意文本已更新，需重新确认。")
            state.granted -> t("Allowed", "已同意")
            state.recorded -> t("Withdrawn", "已撤回")
            else -> t("No consent recorded", "暂无同意记录")
        }
        fun memories(after: String? = null) = load {
            val consent = api.consent(ConsentKind.MEMORY)
            val list = if (consent.granted) api.memories(after = after) else null
            val heading = t("Lio memory · ", "Lio 记忆 · ") + consentText(consent)
            (if (list?.rows?.isEmpty() == true) heading + t("\nNo entries here.", "\n本页没有记忆。") else heading) to list
        }

        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(t("Me","我的"), style = MaterialTheme.typography.headlineLarge)
            Text(t("Manage your profile and review your privacy choices.",
                "管理个人资料，查看隐私设置。"), style = MaterialTheme.typography.bodyMedium)
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Button(enabled = !busy, onClick = { load(Editor.NAME) {
                    val p = api.profile()
                    val none = t("Not set","未设置")
                    listOf(p.name ?: none, t("Birth month","出生年月") + " · " + (p.birth ?: none),
                        t("Help with","需要帮助") + " · " + p.help.joinToString().ifEmpty { none },
                        t("Travel needs","旅行需求") + " · " + (p.needs + listOfNotNull(p.other)).joinToString().ifEmpty { none })
                        .joinToString("\n") to null
                } }) { Text(t("Profile","个人资料")) }
                OutlinedButton(enabled = !busy,onClick = { load(Editor.AVATAR) {
                    (t("Avatar · ","头像 · ") + (api.avatar() ?: t("None","无"))) to null
                } }) { Text(t("Avatar","头像")) }
            }
            if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (!api.current()) {
                Text(t("Session ended. Sign in again.","会话已结束，请重新登录。"))
            } else {
                error?.let { Text(it.message(language), color = MaterialTheme.colorScheme.error) }
                if (result.isNotEmpty()) {
                    Surface(Modifier.fillMaxWidth(),shape = MaterialTheme.shapes.large,
                        color = MaterialTheme.colorScheme.secondaryContainer) {
                        Text(result,Modifier.padding(16.dp))
                    }
                    editing?.let { editor ->
                        EditPanel(editor,api,language) { result = it }
                    }
                    page?.let { data ->
                        data.rows.forEach { row ->
                            OutlinedButton(onClick = { show {
                                api.consent(ConsentKind.MEMORY)
                                val detail = api.detail(row.id) ?: throw MeFailure(Issue.STALE)
                                detail.text + "\n" + detail.recorded
                            } },modifier = Modifier.fillMaxWidth()) {
                                Text((row.title ?: row.text) + when (row.status) {
                                    "disabled" -> t(" · Paused"," · 已停用")
                                    "candidate" -> t(" · Suggested"," · 待确认")
                                    else -> ""
                                })
                            }
                        }
                        data.next?.let { next -> TextButton(onClick = { memories(next) }) { Text(t("Next","下一页")) } }
                    }
                    TextButton(onClick = { result = ""; page = null; editing = null }) { Text(t("Hide details","隐藏详情")) }
                }
            }
            HorizontalDivider()
            Text(t("Privacy","隐私"),style = MaterialTheme.typography.titleMedium)
            OutlinedButton(enabled = !busy,onClick = { memories() }) { Text(t("Memory","记忆")) }
            OutlinedButton(enabled = !busy,onClick = { show {
                api.memoryUpdate()?.toString() ?: t("No update time recorded.","暂无更新时间记录。")
            } }) { Text(t("Last memory update","记忆更新时间")) }
            OutlinedButton(enabled = !busy,onClick = { show {
                t("Chat review · ","对话审阅 · ") + consentText(api.consent(ConsentKind.REVIEW))
            } }) { Text(t("Chat review","对话审阅")) }
            HorizontalDivider()
            Text(t("Usage","用量"),style = MaterialTheme.typography.titleMedium)
            Text(t("Look up one request. This won’t show your remaining allowance.","仅查询单次请求，不显示剩余额度。"))
            OutlinedTextField(value = attempt, onValueChange = { if (it.length <= 200 && '\u0000' !in it) attempt = it },
                label = { Text(t("Original attempt ID","原请求尝试编号")) },singleLine = true,enabled = !busy)
            OutlinedButton(enabled = !busy && attempt.isNotBlank(),onClick = {
                val original = attempt
                show {
                    val usage = api.usage(original)
                    listOfNotNull(usage.status, t("Reserved","预留") + " · " + usage.reserved + " " + usage.unit,
                        usage.confirmed?.let { t("Confirmed","已确认") + " · $it " + usage.unit },
                        if (usage.exceeded) t("Limit exceeded","已超限") else null,
                        if (usage.cancelled) t("Cancelled","已取消") else null).joinToString("\n")
                }
            }) { Text(t("Check usage","查询用量")) }
            HorizontalDivider()
            Text(t("Feedback","反馈"),style = MaterialTheme.typography.titleMedium)
            EditPanel(Editor.FEEDBACK,api,language)
            Text(t("Consent changes, device cleanup and account deletion are unavailable here.",
                "此处未开放修改同意设置、设备清理和注销账号。"),style = MaterialTheme.typography.bodySmall)
            TextButton(onClick = onSignedOut, enabled = !busy) { Text(t("Sign out on this device","退出本机登录")) }
        }
    }
}

internal fun Issue.message(language: String): String {
    fun t(en: String, zh: String) = if (language == "zh") zh else en
    return when (this) {
        Issue.SESSION -> t("Sign in again.","请重新登录。")
        Issue.NOT_OPEN, Issue.ISOLATED_ONLY -> t("Unavailable in this build.","当前版本未开放。")
        Issue.INVALID, Issue.UNDER_AGE -> t("The request was rejected.","请求未通过。")
        Issue.DENIED -> t("This account doesn’t have access.","当前账号无权查看。")
        Issue.CONSENT -> t("Memory is off.","记忆未启用。")
        Issue.CONFLICT, Issue.STALE -> t("The record changed. Refresh first.","记录已变化，请重新查看。")
        Issue.LIMIT -> t("Limit reached. Try later.","已达限额，请稍后再试。")
        Issue.INVALID_REPLY -> t("Couldn’t verify the response.","无法验证返回内容。")
        Issue.UNKNOWN, Issue.PENDING -> t("Outcome unknown. Check the original request.","结果未确认，请核对原请求。")
        Issue.UNAVAILABLE -> t("Couldn’t load this information.","暂时无法读取。")
    }
}
