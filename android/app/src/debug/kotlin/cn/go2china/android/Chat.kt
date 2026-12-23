package cn.go2china.android

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

@Composable
fun Chat(account: Account, l: Language, draft: String, type: (String) -> Unit, busy: Boolean,
         typing: Boolean, edit: Edit, navigate: (Page) -> Unit,
         missing: Boolean, submit: (String) -> Unit, check: (String) -> Unit) {
    val j = account.journey
    val focus = LocalFocusManager.current
    fun send(question: String) {
        if (busy || question.isBlank()) return
        focus.clearFocus()
        if (question == draft) type("")
        submit(question)
    }
    val list = rememberLazyListState()
    val compact = LocalConfiguration.current.screenHeightDp < 640
    val pending = account.message
    val hasAction = pending != null || j?.proposal != null || j?.unknown != null
    val latestFirst = account.turns.isNotEmpty() || hasAction || typing
    var scenario by remember(j?.proposal?.ref) { mutableStateOf(Scenario.Normal) }
    // An action card sits below the latest answer. Keep that answer above the IME.
    LaunchedEffect(account.turns, j?.proposal, j?.unknown, typing, pending?.id) {
        list.scrollToItem(if (typing && hasAction) 1 else 0)
    }
    Column {
        LazyColumn(
            state = list, reverseLayout = latestFirst, modifier = Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(horizontal = 20.dp, vertical = if (compact) 6.dp else 12.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp, Alignment.Top),
        ) {
            if (pending != null) item {
                Column(Modifier.fillMaxWidth().background(Tint, RoundedCornerShape(18.dp)).padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(7.dp)) {
                    Text(l("消息回执未知 · 不会重发", "Receipt unknown · no resend"), fontWeight = FontWeight.Bold)
                    Text("ID  " + pending.id, style = MaterialTheme.typography.bodySmall)
                    Text("SHA-256  " + pending.digest, style = MaterialTheme.typography.bodySmall)
                    if (missing) Text(l("未查到回执，结果仍未知。", "No receipt yet. Result still unknown."))
                    Button(onClick = { check(pending.id) }, enabled = !busy) {
                        Text(l("核对原消息", "Check original message"))
                    }
                }
            } else {
                if (j?.unknown != null) item { Unknown(j.unknown, l, edit) }
                if (j?.proposal != null) item { Change(j.proposal, l, busy, edit, scenario) { scenario = it } }
            }
            items(account.turns.asReversed()) { turn ->
                Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    if (turn.question.isNotEmpty()) Text(turn.question, Modifier.align(Alignment.End)
                        .padding(start = 36.dp).background(Tint, RoundedCornerShape(19.dp, 19.dp, 4.dp, 19.dp))
                        .padding(horizontal = 15.dp, vertical = 10.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        Lion()
                        Text(turn.answer, Modifier.padding(top = 4.dp), lineHeight = 23.sp)
                    }
                }
            }
            item {
                Column(verticalArrangement = Arrangement.spacedBy(if (compact) 8.dp else 16.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(13.dp)) {
                        Lion(if (compact) 40 else 62)
                        Column {
                            Text(l("你好，我是 Lio", "Hi, I’m Lio"), fontSize = 25.sp,
                                lineHeight = 32.sp, fontWeight = FontWeight.Bold)
                            if (!compact) Text(l("你的中国旅行向导", "Your guide to China"), color = Muted, fontSize = 15.sp)
                        }
                    }
                    if (j != null) {
                        BeijingBanner(j, l, Modifier.clip(RoundedCornerShape(24.dp)).clickable { navigate(Page.Trips) })
                        Text(l("明天 14:00 去${Beijing.afternoon.label(l, j.trip.indoors)}，18:30 吃烤鸭。要调整下午的安排吗？",
                            "Tomorrow, it’s ${Beijing.afternoon.label(l, j.trip.indoors)} at 14:00 and Peking duck at 18:30. Want to change the afternoon?"),
                            lineHeight = 24.sp)
                    } else EmptyTrip(l)
                }
            }
        }
        if (pending != null) return@Column
        if (!typing && j != null && j.unknown == null) {
            Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (j.proposal == null) {
                    val suggestion = if (j.trip.indoors) l("换回北海公园，保留晚餐", "Back to Beihai, keep dinner")
                        else l("明天下午改室内，保留晚餐", "Move indoors, keep dinner")
                    Example(suggestion, !busy) { send(suggestion) }
                }
                for (q in listOf(l("明天去哪？", "Tomorrow’s plan?"), l("晚餐几点？", "Dinner time?"),
                    l("酒店地址", "Hotel address"))) {
                    Example(q, !busy) { send(q) }
                }
            }
        }
        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = if (typing) 4.dp else 8.dp)
            .border(1.dp, Color(0xFFD9CCDD), RoundedCornerShape(27.dp))
            .padding(start = 17.dp, end = 3.dp, top = 3.dp, bottom = 3.dp),
            verticalAlignment = Alignment.CenterVertically) {
            BasicTextField(
                value = draft, onValueChange = { if (it.length <= MAX_QUESTION && '\u0000' !in it) type(it) },
                modifier = Modifier.weight(1f).heightIn(min = 44.dp),
                textStyle = MaterialTheme.typography.bodyLarge.copy(color = Ink),
                cursorBrush = SolidColor(Plum), maxLines = if (typing && compact) 2 else 3,
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                keyboardActions = KeyboardActions(onSend = { send(draft) }),
                decorationBox = { field ->
                    Box(contentAlignment = Alignment.CenterStart) {
                        if (draft.isEmpty()) Text(l("问问 Lio · 离线样例", "Ask Lio · offline demo"), color = Muted)
                        field()
                    }
                },
            )
            IconButton(onClick = { send(draft) }, enabled = draft.isNotBlank() && !busy,
                modifier = Modifier.background(if (draft.isBlank()) Tint else Plum, CircleShape)) {
                Icon(Icons.AutoMirrored.Filled.Send, l("发送", "Send"),
                    tint = if (draft.isBlank()) Muted else Color.White, modifier = Modifier.size(20.dp))
            }
        }
    }
}

@Composable
private fun Example(question: String, enabled: Boolean, click: () -> Unit) {
    OutlinedButton(onClick = click, enabled = enabled,
        contentPadding = PaddingValues(horizontal = 14.dp, vertical = 8.dp),
        border = androidx.compose.foundation.BorderStroke(1.dp, Color(0xFFE1D1E7))) {
        Text(question)
    }
}

@Composable
private fun Change(p: Proposal, l: Language, busy: Boolean, edit: Edit,
                   scenario: Scenario, select: (Scenario) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    fun decide(accept: Boolean) = edit { it.decide(p, accept, scenario, l, System.currentTimeMillis()) }
    val t = p.base
    val stop = Beijing.afternoon
    Column(Modifier.fillMaxWidth().background(Tint, RoundedCornerShape(22.dp)).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(l("待确认 · 行程仍为 v${t.version}", "Review change · still v${t.version}"), color = Plum,
            style = MaterialTheme.typography.labelLarge)
        Text(l("第 2 天", "Day 2") + "   ${stop.time}", style = MaterialTheme.typography.titleMedium)
        Text(stop.label(l, t.indoors), color = Muted)
        Text("→  " + stop.label(l, !t.indoors), style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
        Text("${Beijing.dinner.time}  ${Beijing.dinner.label(l, t.indoors)}  " + l("不变", "unchanged"),
            color = Jade, style = MaterialTheme.typography.bodyMedium)
        Box {
            TextButton(onClick = { expanded = true }) { Text(scenario.label(l) + "  ▾") }
            DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
                Scenario.entries.forEach { choice ->
                    DropdownMenuItem(text = { Text(choice.label(l)) }, onClick = {
                        select(choice)
                        expanded = false
                    })
                }
            }
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp, Alignment.End)) {
            TextButton(onClick = { decide(false) }, enabled = !busy) { Text(l("取消", "Cancel")) }
            Button(onClick = { decide(true) }, enabled = !busy) { Text(l("确认修改", "Confirm")) }
        }
    }
}

private fun Scenario.label(l: Language) = when (this) {
    Scenario.Normal -> l("模拟 · 正常回执", "Demo · normal reply")
    Scenario.Conflict -> l("模拟 · 另一端改名冲突", "Demo · version conflict")
    Scenario.LostReply -> l("模拟 · 回执中断", "Demo · lost reply")
}

@Composable
fun Unknown(id: String, l: Language, edit: Edit) {
    Column(Modifier.fillMaxWidth().background(Color(0xFFFFF2DC), RoundedCornerShape(18.dp)).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(l("修改结果未知，暂时显示上次核实的行程。", "Result unknown. Showing the last verified trip."))
        Text(id, color = Muted, style = MaterialTheme.typography.labelSmall)
        Button(onClick = { edit { it.checkAction(id, l, System.currentTimeMillis()) } }) {
            Text(l("核对原操作", "Check original request"))
        }
    }
}
