package cn.go2china.android.hk.lio

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import cn.go2china.android.R
import cn.go2china.android.shell.AppDestination
import cn.go2china.android.shell.LocalAppNavigation

internal fun String.t(zh: String, en: String) = if (this == "zh") zh else en

@Composable
internal fun ChatWelcome(language: String, compact: Boolean, knownEmpty: Boolean, put: (String) -> Unit) {
    val nav = LocalAppNavigation.current
    val palette = MaterialTheme.colorScheme
    var skipped by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(if (compact) 6.dp else 10.dp)) {
        Surface(shape = RoundedCornerShape(24.dp), color = palette.surface, shadowElevation = 2.dp) {
            Text(language.t("你好，我是 Lio。这次想去哪儿？", "Hi, I'm Lio. Where are you headed?"),
                Modifier.padding(horizontal = 16.dp, vertical = if (compact) 4.dp else 10.dp),
                style = MaterialTheme.typography.bodyMedium)
        }
        // On short screens the header portrait leaves room for the opening choices.
        if (!compact) Image(painterResource(R.drawable.tf105g_hello), null, Modifier.size(190.dp))
        if (knownEmpty && !skipped) {
            Surface(shape = RoundedCornerShape(24.dp), color = palette.surfaceContainerLow) {
                Column(Modifier.padding(horizontal = 14.dp, vertical = 4.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(language.t("想从哪里开始？", "Where should we start?"), Modifier.weight(1f),
                            style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                        TextButton({ skipped = true }) { Text(language.t("跳过", "Skip")) }
                    }
                    Starter(Icons.Default.DateRange, language.t("规划旅行", "Plan a trip"),
                        language.t("城市、天数与可调整草案", "Cities, days & a flexible draft")) {
                        put(language.t("我想规划一趟中国旅行：", "I want to plan a trip to China: "))
                    }
                    Starter(Icons.Default.Place, language.t("已经在中国", "Already in China"),
                        language.t("出行、餐饮与当下工具", "Getting around, food & daily tools")) {
                        put(language.t("我已经在国内了，现在想请你帮我处理：", "I’m already in China. Right now I need help with: "))
                    }
                    Starter(Icons.Default.Info, language.t("现在需要帮助", "Need help now"),
                        language.t("先解决眼前阻碍", "Step-by-step troubleshooting first")) {
                        put(language.t("我现在遇到一个问题需要帮助：", "I need help right now: "))
                    }
                }
            }
        }
        val ideas = listOf(
            language.t("胡同", "Hutongs") to language.t("走着逛胡同，半天", "Hutongs on foot, half a day"),
            language.t("长城", "Great Wall") to language.t("人少的那一段长城", "The Wall without the crowds"),
            language.t("烤鸭", "Roast duck") to language.t("本地人去哪吃烤鸭", "Where locals eat duck"),
        )
        for ((title, hook) in ideas) {
            Surface(onClick = { put(language.t("能给我这个旅行灵感的建议吗？", "Can you help me with this idea? ") + hook) },
                shape = RoundedCornerShape(24.dp), border = BorderStroke(1.dp, palette.outlineVariant)) {
                Row(Modifier.fillMaxWidth().heightIn(min = 48.dp).padding(horizontal = 16.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(title, fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodyMedium)
                    Text(hook, Modifier.weight(1f), color = palette.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium)
                }
            }
        }
        TextButton({ nav.open(AppDestination.Trips) }) { Text(language.t("查看我的行程", "View my trips")) }
    }
}

@Composable
private fun Starter(icon: ImageVector, title: String, subtitle: String, select: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = select).padding(vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Surface(shape = CircleShape, color = MaterialTheme.colorScheme.primaryContainer) {
            Icon(icon, null, Modifier.padding(9.dp).size(20.dp), tint = MaterialTheme.colorScheme.primary)
        }
        Column(Modifier.weight(1f)) {
            Text(title, fontWeight = FontWeight.Medium)
            Text(subtitle, color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
        }
    }
}

@Composable
internal fun ReplyBody(message: LioMessage, language: String, interactive: Boolean, put: (String) -> Unit) {
    val palette = MaterialTheme.colorScheme
    if (message.sections.isEmpty() || message.pending) {
        ReplyMarkdown(message.answer)
        return
    }
    val groups = message.sections.mapNotNull { it.group }
    val choices = remember(message) { QuestionChoices(groups) }
    var selected by remember(message) { mutableStateOf(emptySet<String>()) }
    for (section in message.sections) {
        val group = section.group
        when {
            !interactive || section.kind == ReplySection.Kind.Body -> ReplyMarkdown(section.plainText())
            section.kind == ReplySection.Kind.Emphasis -> Text(renderReplyMarkdown(section.text), style = MaterialTheme.typography.titleMedium)
            section.kind == ReplySection.Kind.Notice -> Surface(
                color = palette.secondaryContainer, shape = MaterialTheme.shapes.medium,
            ) { ReplyMarkdown(section.text, Modifier.padding(12.dp)) }
            group != null -> {
                Surface(shape = RoundedCornerShape(20.dp), color = palette.surfaceContainerLow,
                    border = BorderStroke(1.dp, palette.outlineVariant)) {
                    Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(renderReplyMarkdown(section.text), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                        Text(if (group.multiple) language.t("可多选", "Choose any") else language.t("单选", "Choose one"),
                            style = MaterialTheme.typography.labelMedium, color = palette.onSurfaceVariant)
                        group.options.forEach { option ->
                            val checked = option.id in selected
                            Surface(selected = checked, onClick = { selected = choices.toggle(selected, group, option) },
                                shape = RoundedCornerShape(14.dp), color = if (checked) palette.primaryContainer else palette.surface,
                                border = BorderStroke(1.dp, if (checked) palette.primary else palette.outlineVariant)) {
                                Row(Modifier.fillMaxWidth().heightIn(min = 48.dp).padding(horizontal = 14.dp, vertical = 8.dp),
                                    verticalAlignment = Alignment.CenterVertically) {
                                    Text(option.label, Modifier.weight(1f))
                                    if (checked) Icon(Icons.Default.CheckCircle, null, tint = palette.primary)
                                    else Box(Modifier.size(20.dp).border(1.dp, palette.outline, CircleShape))
                                }
                            }
                        }
                        if (group === groups.last()) {
                            Button({ put(choices.jointReply(selected)) }, enabled = selected.isNotEmpty(),
                                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
                                Text(language.t("好了，继续", "Done, continue"))
                            }
                        }
                    }
                }
            }
            section.exits.isNotEmpty() -> Row(Modifier.horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                section.exits.forEach { exit ->
                    OutlinedButton({ put(exit.prompt) }, Modifier.heightIn(min = 48.dp)) { Text(exit.label) }
                }
            }
            else -> Text(renderReplyMarkdown(section.text), style = MaterialTheme.typography.titleMedium)
        }
    }
}

@Composable
internal fun ChatPlan(plan: ChatItinerary, language: String, put: (String) -> Unit) {
    val nav = LocalAppNavigation.current
    val palette = MaterialTheme.colorScheme
    var expanded by remember(plan) { mutableStateOf(false) }
    Surface(color = palette.surfaceContainerLow, shape = RoundedCornerShape(20.dp)) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(language.t("这条回答中的行程", "Itinerary in this reply"), color = palette.primary,
                style = MaterialTheme.typography.labelLarge)
            Text(plan.title, fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.titleLarge)
            TextButton({ expanded = !expanded }) {
                Text(if (expanded) language.t("收起", "Collapse") else language.t("展开 ${plan.days.size} 天", "View ${plan.days.size} days"))
            }
            if (expanded) plan.days.forEachIndexed { index, stops ->
                Text(language.t("第 ${index + 1} 天", "Day ${index + 1}"), fontWeight = FontWeight.Bold)
                for (stop in stops) {
                    Row(Modifier.fillMaxWidth().heightIn(min = 48.dp).clickable(role = Role.Button,
                        onClickLabel = language.t("问 Lio", "Ask Lio"),
                        onClick = { put(language.t("请介绍一下行程中的「${stop.label}」。", "Tell me about ${stop.label} on my trip.")) }),
                        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Icon(Icons.Default.Place, null, tint = palette.primary, modifier = Modifier.size(18.dp))
                        Text(listOfNotNull(stop.time, stop.label).joinToString("  "), Modifier.weight(1f))
                        Icon(Icons.Default.Add, null, tint = palette.primary)
                    }
                }
            }
            Button({ nav.open(AppDestination.Trips) }, Modifier.fillMaxWidth()) {
                Text(language.t("查看我的行程", "View my trips"))
            }
            TextButton({ nav.open(AppDestination.Roadbook) }) { Text(language.t("查看路书", "Roadbook")) }
        }
    }
}
