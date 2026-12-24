package cn.go2china.android.hk.me

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.*
import java.time.ZoneId
import java.time.format.DateTimeFormatter

internal val topics = linkedMapOf(
    "plan_trip" to ("trip planning" to "规划行程"),"translate" to ("translation" to "翻译"),
    "pay_transport" to ("payment and transport" to "支付和交通"),"food" to ("food" to "餐饮"),
    "emergency" to ("emergencies" to "紧急求助"),
)
private fun Profile.helpText(zh: Boolean) = help.joinToString(if (zh) "、" else ", ") {
    val pair = topics.getValue(it)
    if (zh) pair.second else pair.first
}

internal class Story(val lines: List<String>,val status: String?,val updated: java.time.Instant?)

internal fun MeApi.readStory(language: String): Story {
    val zh = language == "zh"
    try {
        if (!consent(ConsentKind.MEMORY).granted)
            return Story(emptyList(),if (zh) "记忆未开启，仅显示个人资料。" else "Only your profile is shown until memory is enabled.",null)
        val data = memories()
        val visible = data.rows.filter { it.subject == "self" && it.context == null && it.status == "active" }
        val status = if (data.next == null) null else if (zh) "这里只显示了部分记忆。" else "Only part of your memory list has loaded."
        val updated = try { memoryUpdate() } catch (e: MeFailure) {
            if (e.issue != Issue.NOT_OPEN) throw e
            null
        }
        return Story(visible.map { if (zh) "你说过「${it.text}」" else "You said “${it.text}”" },status,updated)
    } catch (e: MeFailure) {
        return Story(emptyList(),e.issue.message(language),null)
    }
}

@Composable
internal fun StoryText(profile: Profile?,error: Issue?,story: Story?,language: String,preview: Boolean) {
    val zh = language == "zh"
    fun t(en: String,ch: String) = if (zh) ch else en
    Image(painterResource(cn.go2china.android.R.drawable.tf105_lio_head),null,Modifier.size(54.dp))
    Text(t("What Lio knows about you","Lio 对你的了解"),fontSize = 24.sp,lineHeight = 30.sp,fontWeight = FontWeight.ExtraBold)
    val updated = listOfNotNull(profile?.updated,story?.updated).maxOrNull()
    if (updated != null) Text(t("Updated ","更新于 ") + DateTimeFormatter.ofPattern("yyyy-MM-dd")
        .withZone(ZoneId.systemDefault()).format(updated),color = MaterialTheme.colorScheme.onSurfaceVariant)
    HorizontalDivider()
    val additional = if (preview || profile == null) emptyList() else buildList {
        profile.birth?.let {
            val months = java.time.temporal.ChronoUnit.MONTHS.between(java.time.YearMonth.parse(it),
                java.time.YearMonth.now(java.time.ZoneOffset.UTC))
            if (months >= 12) add(t("You’re about ${months/12}.","你大约 ${months/12} 岁。"))
        }
        for (code in profile.needs) add(when (code) {
            "vegetarian" -> t("You prefer vegetarian meals.","你吃素。")
            "halal" -> t("You prefer halal meals.","你需要清真餐食。")
            "allergy" -> t("You’ve noted an allergy.","你提到有过敏情况。")
            "reduced_mobility" -> t("You’ve noted limited mobility.","你提到行动不便。")
            "with_children" -> t("You’re travelling with children.","你会和孩子一起旅行。")
            "with_seniors" -> t("You’re travelling with older people.","你会和长辈一起旅行。")
            else -> profile.other?.let { t("You noted “$it”","你还写道「$it」") } ?: continue
        })
    }
    val content = listOfNotNull(
        error?.message(language),
        profile?.name?.let { t("Your name is $it.","你叫$it。") },
        profile?.takeIf { it.help.isNotEmpty() }?.let {
            t("You’d like my help with ${it.helpText(false)}.","你希望我在${it.helpText(true)}方面帮忙。")
        },
    ) + additional + story?.lines.orEmpty() + listOfNotNull(story?.status)
    val text = content.joinToString("\n\n").ifEmpty {
        if (story == null) t("View your profile and the preferences you’ve chosen to share with Lio.",
            "查看你的个人资料，以及你选择让 Lio 记住的偏好。")
        else t("No personal memories to show yet.","暂无可展示的本人记忆。")
    }
    Text(text,Modifier.heightIn(min = if (preview) 112.dp else 0.dp),
        fontSize = 18.sp,lineHeight = 26.sp,maxLines = if (preview) 6 else Int.MAX_VALUE,overflow = TextOverflow.Ellipsis)
    if (!preview && profile != null)
        Text(t("Lio doesn’t use your profile details when answering.","Lio 回答时不会使用你填写的个人资料。"),
            style = MaterialTheme.typography.bodySmall)
}

@Composable
internal fun ProfilePanel(api: MeApi,language: String,profile: Profile,
                          invitationSource: (Profile?) -> Unit,update: (Profile) -> Unit) {
    val practice = LocalProfilePractice.current
    if (practice != null) {
        PracticeProfilePanel(practice,api,language,profile,invitationSource,update)
        return
    }
    val zh = language == "zh"
    fun t(en: String,ch: String) = if (zh) ch else en
    val work = rememberCoroutineScope()
    var name by remember { mutableStateOf(profile.name.orEmpty()) }
    var help by remember { mutableStateOf(profile.help) }
    var pending by remember { mutableStateOf<ProfileEdit?>(null) }
    var busy by remember { mutableStateOf(false) }
    var note by remember { mutableStateOf("") }
    fun submit(edit: ProfileEdit?) {
        if (busy) return
        busy = true
        val compare = pending
        // Withhold the old public signature even if this write loses its ACK or the editor closes.
        invitationSource(null)
        work.launch {
            try {
                val p = withContext(Dispatchers.IO) { api.profile(edit) }
                if (api.current()) {
                    update(p)
                    if (edit == null) invitationSource(p)
                    pending = edit
                    val matches = when (compare) {
                        is ProfileEdit.Name -> p.name == compare.value
                        is ProfileEdit.Help -> p.help == compare.values
                        else -> false
                    }
                    note = when {
                        edit != null -> t("Update acknowledged. Check the current value.","已收到更新回执，请核对当前值。")
                        matches -> t("Current value matches.","当前值与选择一致。")
                        else -> t("The current value differs. Review it first.","当前值不符，请重新核对。")
                    }
                    name = p.name.orEmpty()
                    help = p.help
                }
            } catch (e: MeFailure) {
                note = e.issue.message(language)
                if (e.issue == Issue.UNKNOWN) pending = edit
            } catch (_: IllegalArgumentException) {
                note = t("Check the name and length.","请检查昵称和长度。")
            } finally { busy = false }
        }
    }
    MeSurface {
        Text(t("Preferred name","昵称"),fontWeight = FontWeight.Bold)
        OutlinedTextField(name,{ name = it },enabled = !busy && pending == null,modifier = Modifier.fillMaxWidth(),
            singleLine = true,label = { Text(t("What should Lio call you?","希望 Lio 怎么称呼你？")) })
        Button(enabled = !busy && pending == null && name.isNotBlank() && name.trim() != profile.name,
            onClick = { submit(ProfileEdit.Name(api,name.trim())) }) { Text(t("Save name","保存昵称")) }
        if (note.isNotEmpty()) Text(note)
        if (pending != null) Button(enabled = !busy,onClick = { submit(null) }) { Text(t("Check current value","核对当前值")) }
    }
    MeSurface {
        Text(t("What would you like help with?","希望 Lio 在哪些方面帮忙？"),fontWeight = FontWeight.Bold)
        topics.forEach { (code,labels) ->
            Row(Modifier.fillMaxWidth().heightIn(min = 48.dp).clickable(enabled = !busy && pending == null) {
                help = if (code in help) help - code else help + code
            },verticalAlignment = Alignment.CenterVertically) {
                Checkbox(code in help,onCheckedChange = null)
                Text(if (zh) labels.second else labels.first,Modifier.padding(start = 10.dp))
            }
        }
        Button(enabled = !busy && pending == null && profile.help != help,onClick = { submit(ProfileEdit.Help(api,help)) }) {
            Text(t("Save choices","保存选择"))
        }
    }
    MeSurface {
        val needs = mapOf("halal" to t("Halal","清真"),"vegetarian" to t("Vegetarian","素食"),"allergy" to t("Allergy","过敏"),
            "reduced_mobility" to t("Limited mobility","行动不便"),"with_children" to t("With children","与孩子同行"),
            "with_seniors" to t("With seniors","与长辈同行"),"other" to t("Other","其他"))
        val none = t("Not set","未设置")
        Text(t("Birth month","出生年月") + " · " + (profile.birth ?: none))
        Text(t("Travel needs","旅行需求") + " · " +
            (profile.needs.map { needs.getValue(it) } + listOfNotNull(profile.other)).joinToString().ifEmpty { none })
        Text(t("These details are read-only here.","这两项资料在此仅供查看。"),style = MaterialTheme.typography.bodySmall)
    }
}

@Composable
internal fun AvatarPanel(api: MeApi,language: String,current: String?,update: (String?) -> Unit) {
    val work = rememberCoroutineScope()
    var selected by remember { mutableStateOf(current) }
    var busy by remember { mutableStateOf(false) }
    var check by remember { mutableStateOf(false) }
    var note by remember { mutableStateOf("") }
    fun t(en: String,ch: String) = if (language == "zh") ch else en
    MeSurface {
        portraits.keys.chunked(4).forEach { row ->
            Row(Modifier.fillMaxWidth(),horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                row.forEach { code ->
                    val art = portraits.getValue(code)
                    Image(painterResource(art.art),if (language == "zh") art.zh else art.en,
                        Modifier.weight(1f).aspectRatio(1f).clip(CircleShape)
                            .border(if (selected == code) 3.dp else 1.dp,
                                if (selected == code) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outlineVariant,CircleShape)
                            .clickable(enabled = !busy && !check) { selected = code }.padding(3.dp))
                }
            }
        }
        selected?.let { val art = portraits.getValue(it); Text(t(art.en,art.zh)) }
        Button(enabled = !busy && (check || selected != null && selected != current),onClick = {
            if (!busy) {
                busy = true
                val verifying = check
                val wanted = selected
                work.launch {
                    try {
                        val value = withContext(Dispatchers.IO) { api.avatar(if (verifying) null else AvatarEdit(api,wanted)) }
                        if (api.current()) {
                            update(value)
                            selected = value
                            check = !verifying
                            note = when {
                                !verifying -> t("Update acknowledged. Check the current value.","已收到更新回执，请核对当前值。")
                                value == wanted -> t("Current value matches.","当前值与选择一致。")
                                else -> t("Current value differs.","当前值与选择不符。")
                            }
                        }
                    } catch (e: MeFailure) {
                        note = e.issue.message(language)
                        if (e.issue == Issue.UNKNOWN) check = true
                    } finally { busy = false }
                }
            }
        }) { Text(if (check) t("Check current value","核对当前值") else t("Save avatar","保存头像")) }
        if (note.isNotEmpty()) Text(note)
    }
}

@Composable
internal fun FeedbackPanel(api: MeApi,language: String,mid: String?,back: () -> Unit) {
    val work = rememberCoroutineScope()
    var problem by remember(mid) { mutableStateOf("") }
    var expectation by remember(mid) { mutableStateOf("") }
    var pending by remember { mutableStateOf(api.hasPendingFeedback()) }
    var busy by remember { mutableStateOf(false) }
    var done by remember { mutableStateOf(false) }
    var note by remember { mutableStateOf("") }
    fun t(en: String,ch: String) = if (language == "zh") ch else en
    MeSurface {
        if (!done && !pending) {
            if (mid != null) Text(t("About this Lio reply","关于这条 Lio 回复"),fontWeight = FontWeight.Bold)
            Field(problem,t("What went wrong?","遇到了什么问题？"),1200) { if (!busy) problem = it }
            Field(expectation,t("What did you expect? (optional)","希望怎样改进？（选填）"),1200) { if (!busy) expectation = it }
            Text(if (mid == null) t("Only your feedback will be sent. Leave out personal details.",
                "仅提交你填写的反馈，请不要包含个人信息。") else
                t("Includes a reference to this reply so we can investigate. Leave out personal details.",
                    "将附上这条回复的编号以便核查。请勿填写个人信息。"))
        }
        if (pending) Text(t("A previous submission is waiting for its receipt.","上次提交的结果待核对。"))
        if (note.isNotEmpty()) Text(note)
        if (!done) Button(enabled = !busy && (pending || problem.isNotBlank()),onClick = {
            if (!busy) {
                val check = pending
                val issue = problem.trim()
                val expected = expectation.trim()
                busy = true
                work.launch {
                    try {
                        withContext(Dispatchers.IO) {
                            if (check) api.checkFeedback() else Feedback(api,issue,expected,message = mid).submit()
                        }
                        if (api.current()) {
                            note = t("Feedback submitted.","反馈已提交。")
                            problem = ""
                            expectation = ""
                            pending = false
                            done = true
                        }
                    } catch (e: MeFailure) {
                        pending = api.hasPendingFeedback()
                        note = e.issue.message(language)
                    } catch (_: IllegalArgumentException) {
                        note = t("Check the text and length.","请检查文字和长度。")
                    } finally { busy = false }
                }
            }
        }) { Text(if (pending) t("Check original feedback","核对原反馈") else t("Send feedback","提交反馈")) }
        TextButton(onClick = back,enabled = !busy) { Text(if (done) t("Done","完成") else t("Cancel","取消")) }
    }
}

@Composable
internal fun UsagePanel(api: MeApi,language: String) {
    val scope = rememberCoroutineScope()
    var attempt by remember { mutableStateOf("") }
    var result by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    fun t(en: String,ch: String) = if (language == "zh") ch else en
    MeSurface {
        Text(t("Look up one request. This won’t show your remaining allowance.","仅查询单次请求，不显示剩余额度。"))
        Field(attempt,t("Original attempt ID","原请求尝试编号"),200) { if (!busy && '\u0000' !in it) attempt = it }
        Button(enabled = !busy && attempt.isNotBlank(),onClick = {
            if (!busy) {
                val original = attempt
                busy = true
                scope.launch {
                    try {
                        val usage = withContext(Dispatchers.IO) { api.usage(original) }
                        if (api.current()) result = listOfNotNull(usage.status,
                            t("Reserved","预留") + " · " + usage.reserved + " " + usage.unit,
                            usage.confirmed?.let { t("Confirmed","已确认") + " · $it " + usage.unit },
                            if (usage.exceeded) t("Limit exceeded","已超限") else null,
                            if (usage.cancelled) t("Cancelled","已取消") else null).joinToString("\n")
                    } catch (e: MeFailure) { result = e.issue.message(language) }
                    finally { busy = false }
                }
            }
        }) { Text(t("Check usage","查询用量")) }
        if (result.isNotEmpty()) Text(result)
    }
}
