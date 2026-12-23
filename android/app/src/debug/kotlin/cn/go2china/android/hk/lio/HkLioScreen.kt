package cn.go2china.android.hk.lio

import androidx.compose.foundation.gestures.scrollBy
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.input.nestedscroll.NestedScrollConnection
import androidx.compose.ui.input.nestedscroll.NestedScrollSource
import androidx.compose.ui.input.nestedscroll.nestedScroll
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.core.HkSessionLost
import cn.go2china.android.hk.lio.LioChat.Notice
import kotlinx.coroutines.*
import java.io.IOException

@Composable
internal fun HkLioScreen(client: HkClient, language: String) {
    key(client) { LioConversation(client, language) }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun LioConversation(client: HkClient, language: String) {
    if (!client.isCurrent()) return
    val dir = LocalContext.current.noBackupFilesDir
    val service = remember { LioChat(client, dir) }
    val jobs = rememberCoroutineScope()
    val list = rememberLazyListState()
    val focus = LocalFocusManager.current
    val keyboard = LocalSoftwareKeyboardController.current
    var busy by remember { mutableStateOf(false) }
    var snapshot by remember { mutableStateOf<LioPage?>(null) }
    var notice by remember { mutableStateOf(Notice.Ready) }
    var draft by remember { mutableStateOf("") }
    var followId by remember { mutableStateOf<String?>(null) }
    var readingHistory by remember { mutableStateOf(false) }
    val userScroll = remember {
        object : NestedScrollConnection {
            override fun onPreScroll(available: Offset, source: NestedScrollSource): Offset {
                if (source == NestedScrollSource.UserInput && available.y != 0f) {
                    readingHistory = true
                    followId = null
                }
                return Offset.Zero
            }
        }
    }
    val page = snapshot
    val pending = page?.messages?.any { it.pending } == true
    fun tr(zh: String, en: String) = if (language == "zh") zh else en

    // The shell restores both bars when IME visibility changes. Its next measure can
    // shrink the list again, even after the keyboard inset has already reached zero.
    val keyboardVisible = WindowInsets.isImeVisible
    LaunchedEffect(page, followId, keyboardVisible) {
        val messages = page?.messages.orEmpty()
        val target = followId ?: return@LaunchedEffect
        if (keyboardVisible || messages.lastOrNull()?.messageId != target) return@LaunchedEffect
        snapshotFlow {
            val layout = list.layoutInfo
            layout.viewportSize.takeIf { layout.totalItemsCount == messages.size && it.height > 0 }
        }.collect { viewport ->
            if (viewport == null || followId != target || snapshot !== page) return@collect
            list.scrollToItem(messages.lastIndex)
            val layout = list.layoutInfo
            val latest = layout.visibleItemsInfo.lastOrNull { it.key == target } ?: return@collect
            val overflow = latest.offset + latest.size - layout.viewportEndOffset
            if (overflow > 0) list.scrollBy(overflow.toFloat())
        }
    }

    fun fetch(older: Boolean = false, sending: Boolean = false, probe: Boolean = false) {
        if (busy || !client.isCurrent()) return
        busy = true
        val text = draft
        val previousTarget = followId
        followId = null
        if (sending) {
            readingHistory = false
            focus.clearFocus()
            keyboard?.hide()
        }
        jobs.launch {
            val result = try {
                withContext(Dispatchers.IO) {
                    when {
                        sending -> service.send(text, language, requireNotNull(page))
                        older && page != null -> {
                            val previous = service.page(page.conversationId, page.nextBefore)
                            val rows = previous.messages + page.messages
                            require(rows.distinctBy { it.messageId }.size == rows.size)
                            LioChat.View(Notice.Ready, LioPage(page.conversationId, rows, previous.nextBefore, client))
                        }
                        probe && page != null -> service.progress(page)
                        else -> service.refresh()
                    }
                }
            } catch (_: HkSessionLost) {
                LioChat.View(Notice.Expired)
            } catch (e: HkFailure) {
                LioChat.View(when {
                    sending -> Notice.Unknown
                    probe && e.status == 404 -> Notice.Disabled
                    e.status == 401 || e.status == 403 -> Notice.Refused
                    else -> Notice.Offline
                })
            } catch (_: IOException) {
                LioChat.View(if (sending) Notice.Unknown else Notice.Offline)
            } catch (_: IllegalArgumentException) {
                LioChat.View(if (sending) Notice.Unknown else Notice.Invalid)
            } finally {
                busy = false
            }
            if (!client.isCurrent()) return@launch
            notice = result.notice
            snapshot = result.page
            // Keep following an asynchronous answer only while the traveler has not scrolled away.
            val rows = result.page?.messages.orEmpty()
            val latest = rows.lastOrNull()?.messageId
            if (!older && !readingHistory && (sending || latest == previousTarget || (page == null && rows.size > 1))) {
                followId = latest
            }
            if (sending && draft == text && result.notice !in setOf(Notice.Refused, Notice.Quota, Notice.InvalidInput)) draft = ""
        }
    }

    Column(Modifier.fillMaxSize().padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text("Lio", Modifier.weight(1f), style = MaterialTheme.typography.headlineSmall)
            TextButton({ fetch() }, enabled = !busy) {
                Text(when {
                    notice != Notice.Ready -> tr("核对", "Check")
                    page == null -> tr("读取对话", "Load chat")
                    else -> tr("刷新", "Refresh")
                })
            }
            if (pending) TextButton({ fetch(probe = true) }, enabled = !busy) { Text(tr("查看进度", "Progress")) }
        }
        if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
        val hint = when (notice) {
            Notice.Ready -> when {
                page == null -> tr("读取当前账号的对话后即可提问。", "Load your conversation to ask Lio.")
                page.messages.isEmpty() -> tr("想了解中国旅行的哪一方面？", "What would you like to know about China?")
                else -> null
            }
            Notice.Accepted -> tr("已收到问题，正在等待记录。", "Question accepted. Check again for the reply.")
            Notice.Unknown -> tr("结果未知。请核对原问题，先别重发。", "Outcome unknown. Check the original question before sending anything else.")
            Notice.Quota -> tr("今天的提问次数已用完。", "You’ve reached today’s question limit.")
            Notice.Refused -> tr("请求未获准。", "Request declined.")
            Notice.Conflict -> tr("原问题与回执不符，已暂停发送。", "Receipt conflict. Sending is paused.")
            Notice.InvalidInput -> tr("请缩短或修改问题后再发送。", "Shorten or edit your question before sending.")
            Notice.Invalid -> tr("无法核实记录，请核对后继续。", "Couldn’t verify this record. Check again.")
            Notice.Offline -> tr("无法读取，请稍后核对。", "Couldn’t load the conversation. Check again later.")
            Notice.Disabled -> tr("暂不支持进度查询，请核对对话。", "Progress unavailable. Check the conversation.")
            Notice.Expired -> tr("请重新登录。", "Please sign in again.")
        }
        if (hint != null) Text(hint)
        if (page?.nextBefore != null && !pending && notice == Notice.Ready) {
            TextButton({ fetch(older = true) }, enabled = !busy) { Text(tr("更早的消息", "Earlier messages")) }
        }
        LazyColumn(
            Modifier.weight(1f).fillMaxWidth().nestedScroll(userScroll),
            state = list,
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            items(page?.messages.orEmpty(), key = { it.messageId }) { message ->
                Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Surface(Modifier.align(Alignment.End).widthIn(max = 300.dp),
                        shape = MaterialTheme.shapes.large, color = MaterialTheme.colorScheme.primaryContainer) {
                        Text(message.text, Modifier.padding(12.dp))
                    }
                    if (message.status != "failed" && message.answer.isNotEmpty()) ReplyBody(message)
                    if (message.pending) Text(message.progress ?: tr("正在回答…", "Working on it…"))
                    if (message.failure != null) Text(if (message.failure == "quota")
                        tr("本次回答已达服务限额。", "Service limit reached for this reply.")
                        else tr("暂时无法确认回答。", "This answer is unavailable."))
                    if (message.status == "completed" && message.sources.isNotEmpty()) {
                        Text(message.sources.joinToString(" · "), style = MaterialTheme.typography.labelMedium)
                    }
                    key(page) {
                        LioReplyActions(service, requireNotNull(page), message, language, enabled = !busy)
                    }
                }
            }
        }
        Row(Modifier.fillMaxWidth().padding(bottom = 8.dp), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(draft, { draft = it; if (notice == Notice.InvalidInput) notice = Notice.Ready }, Modifier.weight(1f), enabled = !busy, maxLines = 4,
                placeholder = { Text(tr("问问 Lio", "Ask Lio")) })
            Button({ fetch(sending = true) }, enabled = page != null && !busy && !pending &&
                notice == Notice.Ready && draft.isNotBlank()) {
                Text(tr("发送", "Send"))
            }
        }
    }
}

@Composable
private fun ReplyBody(message: LioMessage) {
    if (message.sections.isEmpty() || message.pending) {
        Text(message.answer)
        return
    }
    for (section in message.sections) {
        when (section.kind) {
            ReplySection.Kind.Body -> Text(section.text)
            ReplySection.Kind.Emphasis -> Text(section.text, style = MaterialTheme.typography.titleMedium)
            ReplySection.Kind.Notice -> Surface(
                color = MaterialTheme.colorScheme.secondaryContainer, shape = MaterialTheme.shapes.medium,
            ) { Text(section.text, Modifier.padding(12.dp)) }
            ReplySection.Kind.Question -> Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(section.text, style = MaterialTheme.typography.titleSmall)
                for (choice in section.choices) Text("• $choice")
            }
            ReplySection.Kind.Exits -> Text(section.text, style = MaterialTheme.typography.bodyMedium)
        }
    }
}
