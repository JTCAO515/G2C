package cn.go2china.android.hk.lio

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Email
import androidx.compose.material.icons.filled.Info
import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import cn.go2china.android.shell.LocalAppNavigation
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.IOException

private enum class Detail { Support, Status, Progress, Draft, Stop }

@Composable
internal fun LioReplyActions(
    service: LioChat, page: LioPage, message: LioMessage, language: String, enabled: Boolean,
    onInspect: () -> Unit, put: (String) -> Unit, cardActions: LioCardActions = LioCardActions(),
) {
    val client = requireNotNull(page.session)
    val nav = LocalAppNavigation.current
    val locale = G2CLocale.normalize(language)
    fun tr(zh: String, en: String) = if (locale == G2CLocale.ZH) zh else en
    val jobs = rememberCoroutineScope()
    var showing by remember { mutableStateOf<Detail?>(null) }
    var loading by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf(false) }
    var offered by remember { mutableStateOf(false) }
    var run by remember { mutableStateOf<LioRun?>(null) }
    var draft by remember { mutableStateOf<DraftStatus?>(null) }
    var confirmStop by remember { mutableStateOf(false) }
    var showCards by remember { mutableStateOf(false) }

    fun request(detail: Detail) {
        if (loading || !enabled || !client.isCurrent()) return
        onInspect()
        showing = detail
        confirmStop = false
        loading = true
        error = false
        draft = null
        val existing = run
        jobs.launch {
            try {
                when (detail) {
                    Detail.Support -> offered = withContext(Dispatchers.IO) { service.supportOffered(page, message) }
                    Detail.Status -> run = withContext(Dispatchers.IO) {
                        existing?.also { it.refresh() } ?: service.details(page, message)
                    }
                    Detail.Progress -> withContext(Dispatchers.IO) { requireNotNull(existing).progress() }
                    Detail.Draft -> draft = withContext(Dispatchers.IO) { requireNotNull(existing).draft() }
                    Detail.Stop -> withContext(Dispatchers.IO) { requireNotNull(existing).stop() }
                }
            } catch (_: IOException) {
                error = true
            } catch (_: IllegalArgumentException) {
                error = true
            } finally {
                loading = false
                if (!client.isCurrent()) showing = null
            }
        }
    }

    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState())) {
        if (message.status == "completed") {
            TextButton({ request(Detail.Support) }, enabled = enabled && !loading, modifier = Modifier.heightIn(min = 48.dp)) {
                Text(G2CCopy.localSupportTitle(locale))
            }
        }
        TextButton({ request(Detail.Status) }, enabled = enabled && !loading, modifier = Modifier.heightIn(min = 48.dp)) {
            Text(G2CCopy.lioReplyStatus(locale))
        }
        if (message.status == "completed") {
            IconButton({
                if (client.isCurrent() && message in page.messages) {
                    onInspect()
                    showCards = true
                }
            }, enabled = enabled && !loading, modifier = Modifier.size(48.dp)) {
                Icon(Icons.Default.Info, G2CCopy.lioAnswerCards(locale), Modifier.size(20.dp))
            }
            IconButton({
                if (client.isCurrent() && message in page.messages) nav.feedback(message.messageId)
            }, enabled = enabled && !loading, modifier = Modifier.size(48.dp)) {
                Icon(Icons.Default.Email, G2CCopy.lioGiveFeedback(locale), Modifier.size(18.dp))
            }
        }
    }

    if (showCards) AnswerDetails(page, message, language, close = { showCards = false }, put = put, cardActions = cardActions)
    val detail = showing ?: return
    if (!client.isCurrent()) return
    val support = detail == Detail.Support
    val current = run
    fun close() {
        showing = null
        confirmStop = false
    }
    AlertDialog(
        onDismissRequest = ::close,
        title = { Text(if (support) G2CCopy.localSupportTitle(locale) else G2CCopy.lioReplyStatus(locale)) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                when {
                    loading -> LinearProgressIndicator(Modifier.fillMaxWidth())
                    error -> Text(if (detail == Detail.Stop || (!support && current?.checkingStop == true))
                        tr("停止结果未知，请核对原回答。", "Stop not confirmed. Check the original reply.")
                        else tr("暂时无法核实这条回答，请稍后再查。", "Couldn’t verify this reply. Check again later."))
                    support && offered -> {
                        Text(tr("可向身边的人出示这句话", "Show this message to someone nearby"))
                        Text("我需要帮助。请帮我联系这里的工作人员，谢谢。", style = MaterialTheme.typography.titleLarge)
                        Text("I need help. Please help me reach a member of staff. Thank you.")
                    }
                    support -> Text(tr("这条回答没有附带求助卡。", "No help card is attached to this reply."))
                    current != null -> {
                        Text(when (current.status) {
                            "queued" -> tr("正在排队", "Waiting to start")
                            "running" -> tr("正在回答", "Preparing a reply")
                            "completed" -> tr("回答已完成", "Reply complete")
                            "cancelled" -> tr("已停止回答", "Reply stopped")
                            "failed" -> tr("回答失败", "Reply failed")
                            "context_invalid" -> tr("原对话已失效", "Conversation no longer active")
                            else -> tr("回答结果未知", "Reply outcome unknown")
                        })
                        if (current.checkingStop) Text(tr("停止结果待核对。", "Stop not yet confirmed."))
                        draft?.let {
                            Text(tr("本次没有请求行程草稿。", "No trip draft requested."))
                            if (it.budgetStage == "answer") Text(tr("回答已达到服务限额。", "Service limit reached for this reply."))
                        }
                        if (message.pending && !current.active) {
                            Text(tr("关闭后刷新对话，查看最新记录。", "Close and refresh the chat for the latest reply."))
                        }
                        if (detail == Detail.Progress && current.active) {
                            Text(tr("回答仍在进行，刷新对话可查看新内容。", "Refresh the chat to see the latest answer."))
                        }
                        if (confirmStop) {
                            Text(tr("停止这条回答？已产生的用量仍会保留。", "Stop this reply? Usage already incurred still counts."))
                        }
                    }
                }
                if (!support && !loading) {
                    if (confirmStop) {
                        Button({ request(Detail.Stop) }) { Text(tr("确认停止", "Confirm stop")) }
                        TextButton({ confirmStop = false }) { Text(tr("继续回答", "Keep going")) }
                    } else {
                        TextButton({ request(Detail.Status) }) { Text(tr("核对状态", "Check status")) }
                        if (current != null && !error && !current.checkingStop) {
                            TextButton({ request(Detail.Draft) }) { Text(tr("草稿状态", "Draft status")) }
                            if (current.active && message.pending) {
                                TextButton({ request(Detail.Progress) }) { Text(tr("查看回答进度", "Follow progress")) }
                                TextButton({ confirmStop = true }) { Text(tr("停止回答", "Stop reply")) }
                            }
                        }
                    }
                }
            }
        },
        confirmButton = { TextButton(::close) { Text(G2CCopy.closeButton(locale)) } },
    )
}
