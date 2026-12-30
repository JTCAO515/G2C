package cn.go2china.android.hk.me

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.time.Instant

private class PrivacyView(
    val note: String = "", val consent: Consent? = null, val kind: ConsentKind = ConsentKind.MEMORY,
    val page: MemoryPage? = null, val read: MemoryRead = MemoryRead.TITLED, val item: MemoryItem? = null,
    val tags: List<MemoryTag>? = null,
)

@Composable
internal fun PrivacyPanel(
    api: MeApi,
    language: String,
    onConsentWithdrawn: (ConsentKind) -> Unit = {},
) {
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    var view by remember { mutableStateOf(PrivacyView()) }
    var notice by remember { mutableStateOf(false) }
    fun t(en: String,zh: String) = if (language == "zh") zh else en

    fun load(work: () -> PrivacyView) {
        if (busy) return
        busy = true
        view = PrivacyView()
        scope.launch {
            try {
                val next = withContext(Dispatchers.IO) { work() }
                if (api.current()) view = next
            } catch (e: MeFailure) {
                if (api.current()) view = PrivacyView(e.issue.message(language))
            } catch (_: IllegalArgumentException) {
                if (api.current()) view = PrivacyView(Issue.INVALID.message(language))
            } finally {
                busy = false
            }
        }
    }

    fun receipt(status: String) = PrivacyView(when (status) {
        "candidate" -> t("Suggestion saved for review.","已存为待确认建议。")
        "disabled" -> t("Paused. Refresh to see its current status.","已收到停用回执，请刷新核对。")
        "active", "remembered" -> t("Saved. Refresh to see the current record.","已收到保存回执，请刷新核对。")
        "dismissed" -> t("Suggestion dismissed.","已忽略这条建议。")
        else -> throw MeFailure(Issue.INVALID_REPLY)
    })
    fun list(read: MemoryRead, after: String? = null) = load {
        val state = api.consent(ConsentKind.MEMORY)
        PrivacyView(consent = state,read = read,page = if (state.granted) api.memories(read,after) else null)
    }
    fun update(kind: ConsentKind, old: Consent, decision: PrivacyDecision) {
        if (decision == PrivacyDecision.WITHDRAW) {
            notice = false
            onConsentWithdrawn(kind)
        }
        load {
            PrivacyView(kind = kind, consent = api.choose(kind, old, decision))
        }
    }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedButton(enabled = !busy,onClick = { load {
            PrivacyView(consent = api.consent(ConsentKind.MEMORY))
        } }) { Text(t("Memory","记忆")) }
        OutlinedButton(enabled = !busy,onClick = { load {
            PrivacyView(kind = ConsentKind.REVIEW,consent = api.consent(ConsentKind.REVIEW))
        } }) { Text(t("Chat review","对话审阅")) }
    }
    if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
    val shown = view
    if (api.current()) {
        if (shown.note.isNotEmpty()) Text(shown.note)
        shown.consent?.let { state ->
            val kind = shown.kind
            val name = if (kind == ConsentKind.MEMORY) t("Memory suggestions","记忆建议") else t("Chat review","对话审阅")
            Text(name + " · " + when {
                state.outdated -> t("Consent text updated","授权文本已更新")
                state.granted -> t("Allowed","已同意")
                state.recorded -> t("Withdrawn","已撤回")
                else -> t("No consent recorded","暂无同意记录")
            })
            if (state.granted || state.outdated) {
                Text(if (kind == ConsentKind.MEMORY) t("Turning off suggestions does not delete saved memories.",
                    "关闭记忆建议不会删除已保存的记忆。") else t("Withdrawal does not undo previous processing.","撤回不影响此前的处理。"))
                OutlinedButton(onClick = { update(kind,state,PrivacyDecision.WITHDRAW) }) {
                    Text(t("Withdraw consent","撤回同意"))
                }
            }
            if (!state.granted) {
                TextButton(onClick = { notice = true }) { Text(t("Review consent","阅读同意说明")) }
            }
            if (notice) AlertDialog(onDismissRequest = { notice = false },title = { Text(name) },
                text = { Column(Modifier.verticalScroll(rememberScrollState())) {
                    Text(privacyNotice(kind,language))
                    if (kind == ConsentKind.MEMORY) Text(
                        cn.go2china.android.i18n.G2CCopy.privacyPermanentDeletionNote(
                            cn.go2china.android.i18n.G2CLocale.normalize(language),
                        ),
                    )
                } },dismissButton = { TextButton(onClick = { notice = false }) { Text(t("Not now","暂不开启")) } },
                confirmButton = { Button(onClick = {
                    notice = false
                    update(kind,state,PrivacyDecision.AGREE)
                }) { Text(t("Agree","同意")) } })
            if (state.granted && kind == ConsentKind.MEMORY) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    TextButton(onClick = { list(MemoryRead.TITLED) }) { Text(t("Saved","已保存")) }
                    TextButton(onClick = { list(MemoryRead.TYPED) }) { Text(t("Without titles","无标题列表")) }
                }
                TextButton(onClick = { load {
                    api.consent(ConsentKind.MEMORY)
                    val tags = MemoryTag.current(api)
                    PrivacyView(tags = tags)
                } }) { Text(t("Suggestions from recent chats","最近对话的建议")) }
                PaceChoice(language) { text -> load {
                    api.consent(ConsentKind.MEMORY)
                    receipt(MemoryAction.save(api,"self","travel.pace",text,"preference",Instant.now()).submit())
                } }
            }
        }
        shown.page?.let { data ->
            if (data.rows.isEmpty()) Text(t("No memories here.","本页没有记忆。"))
            data.rows.forEach { row ->
                OutlinedButton(onClick = { load {
                    api.consent(ConsentKind.MEMORY)
                    val detail = api.detail(row.id,shown.read) ?: throw MeFailure(Issue.STALE)
                    PrivacyView(item = detail)
                } }) {
                    Text((row.title ?: row.text) + when (row.status) {
                        "disabled" -> t(" · Paused"," · 已停用")
                        "candidate" -> t(" · Suggested"," · 待确认")
                        else -> ""
                    })
                }
            }
            data.next?.let { next -> TextButton(onClick = { list(shown.read,next) }) { Text(t("Next","下一页")) } }
        }
        shown.item?.let { row ->
            Text(row.text)
            Text(row.recorded.toString(),style = MaterialTheme.typography.bodySmall)
            if (row.status == "active" || row.status == "disabled") {
                val pause = row.status == "active"
                OutlinedButton(onClick = { load {
                    api.consent(ConsentKind.MEMORY)
                    receipt(MemoryAction.manage(row,if (pause) Change.PAUSE else Change.RESUME).submit())
                } }) { Text(if (pause) t("Pause this memory","停用这条记忆") else t("Resume this memory","重新启用这条记忆")) }
                if (row.subject == "self" && row.slot == "travel.pace" && row.kind == "preference" && row.context == null) {
                    PaceChoice(language) { text -> load {
                        api.consent(ConsentKind.MEMORY)
                        receipt(MemoryAction.manage(row,Change.EDIT,text).submit())
                    } }
                }
            } else Text(t("Pending review","待确认"))
        }
        shown.tags?.let { tags ->
            if (tags.isEmpty()) Text(t("No suggestions in recent messages.","最近消息中暂无建议。"))
            for (tag in tags) {
                Text(tag.text)
                Row {
                    listOf(TagChoice.REMEMBER,TagChoice.DISMISS).forEach { choice ->
                        TextButton(onClick = { load {
                            api.consent(ConsentKind.MEMORY)
                            receipt(tag.choose(choice).submit())
                        } }) { Text(if (choice == TagChoice.REMEMBER) t("Remember","记住") else t("Dismiss","忽略")) }
                    }
                }
            }
        }
        if (shown.consent != null || shown.item != null || shown.tags != null || shown.note.isNotEmpty())
            TextButton(onClick = { view = PrivacyView() }) { Text(t("Hide details","隐藏详情")) }
    }
    if (api.hasPendingMemory()) TextButton(enabled = !busy,onClick = { load { receipt(api.checkMemoryReceipt()) } }) {
        Text(t("Check pending memory action","核对待确认的记忆操作"))
    }
    OutlinedButton(enabled = !busy,onClick = { load {
        PrivacyView(api.memoryUpdate()?.toString() ?: t("No update time recorded.","暂无更新时间记录。"))
    } }) { Text(t("Last memory update","记忆更新时间")) }
}

// Only offer explicit, non-sensitive values supported by the HK travel.pace policy.
@Composable
private fun PaceChoice(language: String, onSave: (String) -> Unit) {
    val zh = language == "zh"
    var choice by remember { mutableStateOf<String?>(null) }
    Text(if (zh) "我的长期旅行节奏偏好" else "My long-term travel pace")
    for (text in if (zh) listOf("我喜欢慢节奏旅行","我喜欢快节奏旅行") else listOf("I prefer a slow pace","I prefer a fast pace")) {
        TextButton(onClick = { choice = text }) { Text(text) }
    }
    choice?.let { value ->
        AlertDialog(onDismissRequest = { choice = null },
            title = { Text(if (zh) "保存为我的长期偏好？" else "Save as my long-term preference?") },
            text = { Text(value) },
            dismissButton = { TextButton(onClick = { choice = null }) { Text(if (zh) "取消" else "Cancel") } },
            confirmButton = { Button(onClick = { choice = null; onSave(value) }) { Text(if (zh) "保存" else "Save") } })
    }
}
