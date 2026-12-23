package cn.go2china.android.hk.lio

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.currentStateAsState
import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.core.HkSessionLost
import cn.go2china.android.hk.tools.picks.PicksPage
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.IOException

/** Integration seam for Wave 2 to plug in a custom archive source or scoped send handler. */
internal data class LioArchiveConfig(
    val source: LioArchiveSource? = null,
    val onSendToArchived: ((conversationId: String, text: String) -> Boolean)? = null,
)

@Composable
internal fun LioChatArchiveSheet(
    client: HkClient,
    store: LioArchiveStore,
    language: String,
    close: () -> Unit,
    onResume: (ResumeSelection) -> Unit,
) {
    val active = LocalLifecycleOwner.current.lifecycle.currentStateAsState().value == Lifecycle.State.RESUMED
    if (!active || !client.isCurrent() || !store.isCurrent()) {
        LaunchedEffect(Unit) { close() }
        return
    }
    val zh = language == "zh"
    fun t(c: String, e: String) = language.t(c, e)
    val jobs = rememberCoroutineScope()
    var state by remember(store) { mutableStateOf(store.snapshot()) }

    fun refreshList(append: Boolean = false) {
        val (ticket, cursor) = store.beginList(append) ?: run {
            state = store.snapshot()
            return
        }
        state = store.snapshot()
        jobs.launch {
            try {
                val result = withContext(Dispatchers.IO) {
                    val page = store.source.listConversations(cursor, store.revision)
                    val drafts = if (append) store.snapshot().drafts else store.source.unsentDrafts()
                    page to drafts
                }
                store.commitList(ticket, result.first, result.second)
                state = store.snapshot()
            } catch (_: HkSessionLost) {
                store.failList(ticket, ArchiveNotice.Expired)
                state = store.snapshot()
            } catch (failure: HkFailure) {
                val notice = when (failure.status) {
                    401, 403 -> ArchiveNotice.Refused
                    404 -> ArchiveNotice.Unavailable
                    else -> ArchiveNotice.Offline
                }
                store.failList(ticket, notice)
                state = store.snapshot()
            } catch (_: IOException) {
                store.failList(ticket, ArchiveNotice.Offline)
                state = store.snapshot()
            } catch (_: IllegalArgumentException) {
                store.failList(ticket, ArchiveNotice.Invalid)
                state = store.snapshot()
            }
        }
    }

    fun openDetail(entry: ArchiveEntry, earlier: Boolean = false) {
        val (ticket, before) = store.beginDetail(entry, earlier) ?: run {
            state = store.snapshot()
            return
        }
        state = store.snapshot()
        jobs.launch {
            try {
                val page = withContext(Dispatchers.IO) {
                    store.source.readTimeline(entry.conversationId, before, entry.timelineVersion)
                }
                store.commitDetail(ticket, page)
                state = store.snapshot()
            } catch (_: HkSessionLost) {
                store.failDetail(ticket, ArchiveNotice.Expired)
                state = store.snapshot()
            } catch (failure: HkFailure) {
                val notice = when (failure.status) {
                    401, 403 -> ArchiveNotice.Refused
                    404 -> ArchiveNotice.Unavailable
                    else -> ArchiveNotice.Offline
                }
                store.failDetail(ticket, notice)
                state = store.snapshot()
            } catch (_: IOException) {
                store.failDetail(ticket, ArchiveNotice.Offline)
                state = store.snapshot()
            } catch (_: IllegalArgumentException) {
                store.failDetail(ticket, ArchiveNotice.Invalid)
                state = store.snapshot()
            }
        }
    }

    LaunchedEffect(store) {
        if (state.entries.isEmpty() && !state.listLoading && !state.listFailed) {
            refreshList(append = false)
        }
    }

    val selected = state.selectedEntry
    if (selected != null) {
        PicksPage(
            title = if (selected.isOriginal) t("最早的对话", "Original chat")
            else selected.title ?: t("未命名对话", "Untitled chat"),
            zh = zh,
            close = {
                store.closeDetail()
                state = store.snapshot()
            },
        ) {
            Column(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(
                    t("只读预览 · 仅当前账号可查。恢复后会回到原对话，不会新建重复会话。",
                        "Read-only preview · Scoped to this account. Resuming reopens this exact chat without creating a duplicate."),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Button(
                    onClick = {
                        store.resume(selected)?.let { target ->
                            state = store.snapshot()
                            onResume(target)
                        }
                    },
                    enabled = !state.detailLoading && !state.sessionRevoked && client.isCurrent(),
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                ) {
                    Text(
                        if (selected.isOriginal) t("返回并继续主对话", "Return to main chat")
                        else t("恢复并继续此对话", "Resume this chat"),
                    )
                }
                if (state.detailLoading) LinearProgressIndicator(Modifier.fillMaxWidth())
                if (state.detailFailed) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(
                            archiveNoticeText(state.detailNotice, language, isDetail = true),
                            Modifier.weight(1f),
                            color = MaterialTheme.colorScheme.error,
                            style = MaterialTheme.typography.bodySmall,
                        )
                        TextButton({ openDetail(selected, earlier = state.detailPage != null) }) {
                            Text(t("重试", "Retry"))
                        }
                    }
                }
                val page = state.detailPage
                if (!state.detailLoading && page != null && page.nextBefore != null) {
                    OutlinedButton(
                        { openDetail(selected, earlier = true) },
                        Modifier.fillMaxWidth().heightIn(min = 48.dp),
                    ) {
                        Text(t("更早的消息", "Earlier messages"))
                    }
                }
                LazyColumn(
                    Modifier.weight(1f).fillMaxWidth(),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    if (page != null && page.messages.isEmpty()) {
                        item {
                            Text(
                                t("这段对话没有消息。", "No messages in this chat."),
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                    items(page?.messages.orEmpty(), key = { it.messageId }) { row ->
                        Surface(
                            shape = RoundedCornerShape(14.dp),
                            color = MaterialTheme.colorScheme.surfaceContainerLow,
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                Text(t("你", "You"), style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold)
                                Text(row.text, style = MaterialTheme.typography.bodyMedium)
                                Text("Lio", style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold,
                                    color = MaterialTheme.colorScheme.primary)
                                if (row.answer.isNotEmpty()) {
                                    ReplyMarkdown(row.answer)
                                }
                                when (row.status) {
                                    "completed" -> if (row.answer.isEmpty()) {
                                        Text(t("没有文字回复。", "No text reply."),
                                            style = MaterialTheme.typography.bodySmall,
                                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                                    }
                                    "sending", "answering" -> Text(
                                        t("回复尚未完成。", "Reply incomplete."),
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                    else -> Text(
                                        t("未能取得回复。", "Reply unavailable."),
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.error,
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }
        return
    }

    PicksPage(t("全部对话", "Past chats"), zh, close) {
        Column(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (state.listLoading) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (state.listFailed) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(
                        archiveNoticeText(state.listNotice, language, isDetail = false),
                        Modifier.weight(1f),
                        color = MaterialTheme.colorScheme.error,
                        style = MaterialTheme.typography.bodySmall,
                    )
                    TextButton({ refreshList(append = state.entries.isNotEmpty() && state.nextCursor != null) }) {
                        Text(t("重试", "Retry"))
                    }
                }
            }
            LazyColumn(Modifier.weight(1f).fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (state.drafts.isNotEmpty()) {
                    item {
                        Text(
                            t("本机未发送的草稿", "Unsent drafts on this device"),
                            style = MaterialTheme.typography.labelLarge,
                            color = MaterialTheme.colorScheme.primary,
                            modifier = Modifier.padding(top = 4.dp),
                        )
                    }
                    items(state.drafts, key = { "draft-${it.conversationId ?: "default"}" }) { draft ->
                        Surface(
                            shape = RoundedCornerShape(12.dp),
                            color = MaterialTheme.colorScheme.secondaryContainer,
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Text(draft.text, Modifier.padding(12.dp), maxLines = 3, overflow = TextOverflow.Ellipsis)
                        }
                    }
                }
                if (!state.listLoading && !state.listFailed && state.entries.isEmpty() && state.drafts.isEmpty()) {
                    item {
                        Text(
                            t("本机没有找到其他对话。", "No past chats found for this account."),
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.padding(vertical = 24.dp),
                        )
                    }
                }
                items(state.entries, key = { it.conversationId }) { entry ->
                    val isCurrent = (entry.isOriginal && state.activeConversationId == null) ||
                        entry.conversationId == state.activeConversationId
                    Surface(
                        shape = RoundedCornerShape(14.dp),
                        color = if (isCurrent) MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.45f)
                        else MaterialTheme.colorScheme.surfaceContainerLow,
                        modifier = Modifier.fillMaxWidth().clickable { openDetail(entry, earlier = false) },
                    ) {
                        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text(
                                    when {
                                        entry.isOriginal -> t("最早的对话（主会话）", "Original chat (main)")
                                        else -> entry.title ?: t("未命名对话", "Untitled chat")
                                    },
                                    Modifier.weight(1f),
                                    style = MaterialTheme.typography.titleSmall,
                                    fontWeight = FontWeight.SemiBold,
                                    maxLines = 2,
                                    overflow = TextOverflow.Ellipsis,
                                )
                                if (isCurrent) {
                                    Text(
                                        t("当前", "Active"),
                                        style = MaterialTheme.typography.labelSmall,
                                        color = MaterialTheme.colorScheme.primary,
                                    )
                                }
                            }
                            entry.summary?.let {
                                Text(it, maxLines = 2, overflow = TextOverflow.Ellipsis,
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                            val meta = listOfNotNull(
                                entry.updatedAt?.take(16)?.replace('T', ' '),
                                t("${entry.messageCount} 条消息", "${entry.messageCount} messages"),
                            ).joinToString(" · ")
                            Text(meta, style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
                if (state.nextCursor != null && !state.listLoading) {
                    item {
                        OutlinedButton(
                            { refreshList(append = true) },
                            Modifier.fillMaxWidth().heightIn(min = 48.dp),
                        ) {
                            Text(t("加载更多对话", "Load more chats"))
                        }
                    }
                }
            }
            Text(
                t("这里只列出当前账号在本机可查的历史对话。切号或退出时会立即清空。",
                    "Only past chats available to this account are listed. Everything clears on account switch or sign-out."),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

private fun archiveNoticeText(notice: ArchiveNotice?, language: String, isDetail: Boolean): String = when (notice) {
    ArchiveNotice.Expired -> language.t("会话已失效，请重新登录。", "Session unavailable. Please sign in again.")
    ArchiveNotice.Refused -> language.t("没有权限读取这些对话。", "Not authorized to read these chats.")
    ArchiveNotice.Unavailable -> language.t("当前环境暂未提供多会话归档接口。", "Conversation archive is unavailable in this environment.")
    ArchiveNotice.Invalid -> language.t("返回的数据格式无法核实。", "Couldn’t verify this archive response.")
    else -> if (isDetail) {
        language.t("暂时看不到这部分消息。", "Couldn’t load these messages.")
    } else {
        language.t("暂时打不开旧对话列表。", "Couldn’t load the chat list.")
    }
}
