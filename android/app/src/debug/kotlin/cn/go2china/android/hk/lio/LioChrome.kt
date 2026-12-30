package cn.go2china.android.hk.lio

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import cn.go2china.android.shell.AppDestination
import cn.go2china.android.shell.LocalAppNavigation
import kotlinx.coroutines.launch

@Composable
internal fun LioHeader(
    language: String, state: Portrait, active: Boolean, compact: Boolean,
    canBrowse: Boolean, canRefresh: Boolean, history: () -> Unit, refresh: () -> Unit,
) {
    val locale = G2CLocale.normalize(language)
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        IconButton(history, enabled = canBrowse, modifier = Modifier.size(48.dp)) {
            Icon(Icons.AutoMirrored.Filled.List, G2CCopy.lioChatHistory(locale))
        }
        Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
            LioPortrait(state, active, Modifier.size(if (compact) 40.dp else 64.dp))
            Text("Lio", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
        }
        IconButton(refresh, enabled = canRefresh, modifier = Modifier.size(48.dp)) {
            Icon(Icons.Default.Refresh, G2CCopy.refreshButton(locale))
        }
    }
}

@Composable
internal fun HistoryList(
    page: LioPage,
    language: String,
    canLoadOlder: Boolean,
    dismiss: () -> Unit,
    earlier: () -> Unit,
    openArchive: (() -> Unit)? = null,
    jump: (Int) -> Unit,
) {
    var search by remember { mutableStateOf("") }
    val results = page.messages.withIndex().filter {
        search.isBlank() || it.value.text.contains(search, true) || it.value.answer.contains(search, true)
    }.asReversed()
    AlertDialog(
        onDismissRequest = dismiss,
        title = {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(language.t("历史消息", "Chat history"), Modifier.weight(1f))
                if (openArchive != null) {
                    TextButton({
                        dismiss()
                        openArchive()
                    }) { Text(language.t("全部对话", "Past chats")) }
                }
            }
        },
        text = {
            Column {
                OutlinedTextField(search, { search = it }, singleLine = true, modifier = Modifier.fillMaxWidth(),
                    placeholder = { Text(language.t("搜索已加载的消息", "Search loaded messages")) })
                LazyColumn(Modifier.heightIn(max = 330.dp)) {
                    if (results.isEmpty()) item { Text(language.t("没有匹配消息", "No matches"), Modifier.padding(vertical = 16.dp)) }
                    itemsIndexed(results, key = { _, entry -> entry.value.messageId }) { _, entry ->
                        Column(Modifier.fillMaxWidth().clickable { jump(entry.index) }.padding(vertical = 12.dp)) {
                            Text(entry.value.text, maxLines = 2, overflow = TextOverflow.Ellipsis, fontWeight = FontWeight.Medium)
                            if (entry.value.status == "completed") Text(
                                remember(entry.value.answer) { renderReplyMarkdown(entry.value.answer) },
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                    }
                }
            }
        },
        dismissButton = { if (canLoadOlder && page.nextBefore != null) TextButton(earlier) { Text(language.t("更早的消息", "Earlier messages")) } },
        confirmButton = { TextButton(dismiss) { Text(language.t("关闭", "Close")) } },
    )
}

@Composable
internal fun LioComposer(
    language: String, draft: ChatDraft, focus: FocusRequester, canSend: Boolean, canRead: Boolean,
    send: () -> Unit, open: () -> Unit, needsRead: Boolean,
) {
    val nav = LocalAppNavigation.current
    val palette = MaterialTheme.colorScheme
    val locale = G2CLocale.normalize(language)
    val hint = G2CCopy.lioAskPlaceholder(locale)
    var tools by remember { mutableStateOf(false) }
    val jobs = rememberCoroutineScope()
    if (draft.failed) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(if (draft.ready) language.t("草稿未能保存", "Draft not saved") else
                language.t("无法读取本机草稿", "Couldn’t open the draft on this device"),
                Modifier.weight(1f), color = palette.error, style = MaterialTheme.typography.bodySmall)
            TextButton({ if (draft.ready) draft.flush() else jobs.launch { draft.restore() } }, modifier = Modifier.heightIn(min = 48.dp)) {
                Text(G2CCopy.retryButton(locale))
            }
        }
    }
    if (!nav.canSendToLio) {
        TextButton({ nav.open(AppDestination.Settings) }, modifier = Modifier.heightIn(min = 48.dp)) {
            Text(G2CCopy.lioAiOffSettings(locale))
        }
    }
    Surface(shape = RoundedCornerShape(27.dp), shadowElevation = 3.dp, color = palette.surface,
        border = BorderStroke(1.dp, palette.outlineVariant), modifier = Modifier.padding(bottom = 6.dp)) {
        Row(Modifier.fillMaxWidth().heightIn(min = 52.dp), verticalAlignment = Alignment.CenterVertically) {
            Box {
                IconButton({ tools = true }, modifier = Modifier.size(48.dp)) { Icon(Icons.Default.Add, G2CCopy.lioTravelTools(locale)) }
                DropdownMenu(expanded = tools, onDismissRequest = { tools = false }) {
                    for ((destination, title) in listOf(
                        AppDestination.Trips to G2CCopy.tabTrips(locale),
                        AppDestination.Translate to G2CCopy.toolLabel("translation", locale),
                        AppDestination.Scan to G2CCopy.toolLabel("scan", locale),
                        AppDestination.Ride to G2CCopy.toolLabel("taxi", locale),
                        AppDestination.Transport to G2CCopy.toolLabel("transport", locale),
                        AppDestination.Nearby to G2CCopy.toolLabel("nearby", locale),
                        AppDestination.Roadbook to G2CCopy.toolLabel("roadbook", locale),
                    )) {
                        DropdownMenuItem(text = { Text(title) }, onClick = { tools = false; nav.open(destination) })
                    }
                }
            }
            BasicTextField(
                value = draft.text, onValueChange = draft::change,
                modifier = Modifier.weight(1f).focusRequester(focus).padding(vertical = 10.dp)
                    .semantics { contentDescription = hint },
                enabled = draft.ready, maxLines = 3,
                keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
                textStyle = MaterialTheme.typography.bodyLarge.copy(color = palette.onSurface),
                cursorBrush = SolidColor(palette.primary),
                decorationBox = { field ->
                    Box { if (draft.text.isEmpty()) Text(hint, color = palette.onSurfaceVariant); field() }
                },
            )
            val filled = draft.text.isNotBlank()
            val available = canSend && nav.canSendToLio
            if (needsRead && filled) {
                TextButton(open, enabled = canRead, modifier = Modifier.heightIn(min = 48.dp)) { Text(G2CCopy.lioOpenChat(locale)) }
            } else {
                IconButton(onClick = { if (filled) send() else focus.requestFocus() },
                    enabled = if (filled) available else draft.ready,
                    modifier = Modifier.size(48.dp)) {
                    Box(Modifier.size(36.dp).background(if (filled && available) palette.primary else palette.surfaceContainerLow,
                        CircleShape), contentAlignment = Alignment.Center) {
                        if (filled) Icon(Icons.AutoMirrored.Filled.ArrowForward, G2CCopy.lioSendButton(locale), Modifier.rotate(-90f),
                            tint = if (available) palette.onPrimary else palette.onSurfaceVariant)
                        else Icon(Icons.Default.Edit, hint, Modifier.size(18.dp))
                    }
                }
            }
        }
    }
}
