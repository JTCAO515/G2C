package cn.go2china.android.hk.me

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

// An offline host supplies all examples. No text/keyboard input and no restricted profile PUT.
@Composable
internal fun PracticeProfilePanel(practice: ProfilePractice,api: MeApi,language: String,shown: Profile,
                                  invitationSource: (Profile?) -> Unit,update: (Profile) -> Unit) {
    fun t(en: String,zh: String) = if (language == "zh") zh else en
    val scope = rememberCoroutineScope()
    val none = t("Not set","未填")
    val labels = mapOf("vegetarian" to t("Vegetarian","素食"),"with_children" to t("With children","与孩子同行"),
        "other" to t("Other","其他"))
    val current = practice.owner === api.client && api.current()
    if (!current || !practice.includes(shown) || !labels.keys.containsAll(practice.needs)) {
        Text(t("The example profile is unavailable. Reopen Me.","示例资料暂不可用，请重新打开「我的」。"))
        return
    }

    var busy by remember(practice) { mutableStateOf(false) }
    var review by remember(practice,shown) { mutableStateOf<PracticeEdit?>(null) }
    var reconcile by remember(practice) { mutableStateOf(false) }
    var sessionLost by remember(practice) { mutableStateOf(false) }
    var status by remember(practice) { mutableStateOf("") }
    var section by remember(practice) { mutableStateOf("") }
    val enabled = !busy && !reconcile && !sessionLost

    if (sessionLost) {
        Text(t("This session has ended. Reopen Me after signing in again.", "此会话已结束，请重新登录后再打开「我的」。"))
        return
    }

    fun save(edit: PracticeEdit?) {
        if (busy || sessionLost || practice.owner !== api.client || !api.current()) {
            sessionLost = true
            invitationSource(null)
            return
        }
        if (edit != null && (edit.shown !== shown || reconcile)) return
        busy = true
        invitationSource(null)
        status = ""
        scope.launch {
            try {
                val actual = withContext(Dispatchers.IO) {
                    if (edit == null) api.profile() else edit.apply(api,practice)
                }
                if (api.current() && practice.owner === api.client && practice.includes(actual)) {
                    update(actual)
                    invitationSource(actual)
                    reconcile = false
                    status = when {
                        edit == null -> t("Current example loaded. Check the values.","已读回当前示例，请核对各项。")
                        edit is PracticeEdit.Birth && edit.month == null && edit.name == null ->
                            t("Example birth month cleared.","已清除示例出生年月。")
                        edit is PracticeEdit.Needs && edit.values.isEmpty() && edit.shown.needs.isNotEmpty() ->
                            t("Example travel needs cleared.","已清除示例旅行需求。")
                        else -> t("Example saved and verified.","示例已保存并核对。")
                    }
                } else throw MeFailure(Issue.SESSION)
            } catch (failure: MeFailure) {
                if (failure.issue == Issue.SESSION || !api.current() || practice.owner !== api.client) {
                    sessionLost = true
                    reconcile = false
                    invitationSource(null)
                } else {
                    reconcile = failure.issue in setOf(Issue.UNKNOWN,Issue.STALE,Issue.CONFLICT,Issue.INVALID_REPLY)
                    status = when (failure.issue) {
                        Issue.UNDER_AGE -> t("The minimum age is ${shown.minAge}. Nothing changed.",
                            "最低年龄为 ${shown.minAge} 周岁，没有改动。")
                        Issue.CONSENT -> t("Consent wasn’t confirmed. Nothing changed.","未确认同意，没有改动。")
                        Issue.UNAVAILABLE -> t("The example service is unavailable. No save confirmed.",
                            "示例服务暂不可用，未确认保存。")
                        Issue.CONFLICT, Issue.STALE -> t("The example changed before confirmation. Read it back before editing again.",
                            "确认前示例资料已变化，请先重新读回核对后再编辑。")
                        Issue.UNKNOWN -> t("The write receipt wasn’t confirmed. Read back the current example instead of retrying.",
                            "写回执未确认，请先读回当前示例核对，未自动重试。")
                        else -> failure.issue.message(language)
                    }
                }
            } finally { busy = false }
        }
    }
    fun request(edit: PracticeEdit,area: String) {
        status = ""
        section = area
        if (edit.removesDetails) review = edit else save(edit)
    }

    @Composable fun result(area: String) {
        if (area == section) {
            if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (status.isNotEmpty()) Text(status,style = MaterialTheme.typography.bodyMedium)
            if (reconcile) OutlinedButton(enabled = !busy,onClick = { save(null) }) {
                Text(t("Check current example","核对当前示例"))
            }
        }
    }

    MeSurface {
        Text(t("Offline practice · Fictional data only","无网演练 · 仅合成资料"),
            color = MaterialTheme.colorScheme.primary,fontWeight = FontWeight.Bold)
        Text(t("Choose from the examples. No personal information is needed or sent.",
            "只选预设示例，不填写个人信息，不向服务器发送。"))
    }

    MeSurface {
        var name by remember(shown) { mutableStateOf(shown.name) }
        Text(t("Preferred name","昵称") + " · " + (shown.name ?: none),fontWeight = FontWeight.Bold)
        SampleChoices(practice.names,name,enabled) { name = it; status = "" }
        Button(enabled = enabled && name != null && name != shown.name,onClick = {
            request(PracticeEdit.Birth(shown,shown.birth,name),"name")
        }) { Text(t("Save example name","保存示例昵称")) }
        result("name")
    }
    MeSurface {
        var month by remember(shown) { mutableStateOf(shown.birth) }
        Text(t("Birth month and year","出生年月") + " · " + (shown.birth ?: none),fontWeight = FontWeight.Bold)
        Text(t("Age check only. The birthday month doesn’t count yet. Example date: ${practice.now} UTC.",
            "仅用于核对年龄，生日当月仍算未满。示例日期为 ${practice.now}（UTC）。"),
            style = MaterialTheme.typography.bodySmall)
        SampleChoices(practice.months,month,enabled) { month = it; status = "" }
        Button(enabled = enabled && month != shown.birth && month != null,onClick = {
            request(PracticeEdit.Birth(shown,month),"birth")
        }) { Text(t("Save birth month","保存出生年月")) }
        if (shown.birth != null) OutlinedButton(enabled = enabled,onClick = {
            request(PracticeEdit.Birth(shown,null),"birth")
        }) { Text(t("Clear birth month","清除出生年月")) }
        result("birth")
    }

    MeSurface {
        var needs by remember(shown) { mutableStateOf(shown.needs) }
        var other by remember(shown) { mutableStateOf(shown.other) }
        Text(t("Travel needs · Optional","旅行需求 · 选填"),fontWeight = FontWeight.Bold)
        Text(t("Ticking one means you agree to Lio saving it. You can view, change and delete these in Me. They can reveal your health, your beliefs or who you travel with. Nothing unticked is saved.",
            "勾选即同意 Lio 保存这些，你可以在「我的」里查看、修改和删除。这些内容可能涉及你的健康、信仰或同行人。不勾就不存。"),
            style = MaterialTheme.typography.bodyMedium)
        Text(t("In this practice, choices stay in the offline sample. Lio doesn’t use them when answering.",
            "演练选择只保存在无网示例中，Lio 回答时不会使用。"),style = MaterialTheme.typography.bodySmall)
        for (code in practice.needs) {
            SampleTick(labels.getValue(code),code in needs,enabled) { checked ->
                needs = if (checked) needs + code else needs - code
                if ("other" !in needs) other = null
                status = ""
            }
        }
        if ("other" in needs) {
            SampleChoices(practice.otherOptions,other,enabled) { other = it; status = "" }
            if (other != null) TextButton(enabled = enabled,onClick = { other = null; status = "" }) {
                Text(t("Remove example text","移除示例文字"))
            }
        }
        val changed = needs != shown.needs || other != shown.other
        Button(enabled = enabled && changed,onClick = {
            request(PracticeEdit.Needs(shown,needs,other,shown.help),"needs")
        }) { Text(t("Save travel needs","保存旅行需求")) }
        if (shown.needs.isNotEmpty()) OutlinedButton(enabled = enabled,onClick = {
            request(PracticeEdit.Needs(shown,emptySet(),null,shown.help),"needs")
        }) { Text(t("Clear travel needs","清除旅行需求")) }
        if (changed) TextButton(enabled = enabled,onClick = { needs = shown.needs; other = shown.other; status = "" }) {
            Text(t("Discard changes","放弃更改"))
        }
        result("needs")
    }
    MeSurface {
        var help by remember(shown) { mutableStateOf(shown.help) }
        Text(t("What would you like help with?","希望 Lio 在哪些方面帮忙？"),fontWeight = FontWeight.Bold)
        for ((code,pair) in topics) SampleTick(t(pair.first,pair.second),code in help,enabled) {
            help = if (it) help + code else help - code
            status = ""
        }
        Button(enabled = enabled && help != shown.help,onClick = {
            request(PracticeEdit.Needs(shown,shown.needs,shown.other,help),"help")
        }) { Text(t("Save choices","保存选择")) }
        result("help")
    }
    review?.let { edit ->
        val (title, impact) = when {
            edit is PracticeEdit.Birth ->
                t("Clear the example birth month and year?","清除示例出生年月？") to
                    t("Only the birth month and year will be cleared from this offline example.",
                        "只清除本次无网示例的出生年月，其他资料保持不变。")
            edit is PracticeEdit.Needs && !edit.help.containsAll(edit.shown.help) ->
                t("Remove unchecked help topics?","移除未勾选的帮助主题？") to
                    t("This offline example will keep only the help topics you’ve selected.",
                        "本次无网示例只保留已勾选的帮助主题，其他资料保持不变。")
            edit is PracticeEdit.Needs && !edit.values.containsAll(edit.shown.needs) ->
                t("Remove saved travel needs?","移除已保存的旅行需求？") to
                    t("Removing a travel need from this offline example also deletes its consent record. Help topics stay unchanged.",
                        "在本次无网示例中，移除一项旅行需求也会删除该项的同意记录。帮助主题不变。")
            else ->
                t("Clear the text under “Other”?","清除「其他」中的文字？") to
                    t("The text will be cleared from this offline example. “Other” will stay selected.",
                        "本次无网示例会清除这段文字，仍保留「其他」选项。")
        }
        AlertDialog(onDismissRequest = { review = null },title = {
            Text(title)
        },text = {
            Text(impact)
        },dismissButton = { TextButton(onClick = { review = null }) { Text(t("Cancel","取消")) } },
            confirmButton = { TextButton(enabled = enabled,onClick = { review = null; save(edit) }) {
                Text(t("Confirm removal","确认移除"))
            } })
    }
}

@Composable
private fun SampleChoices(values: List<String>,selected: String?,enabled: Boolean,choose: (String) -> Unit) {
    for (row in values.chunked(2)) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        row.forEach { value ->
            FilterChip(selected = value == selected,enabled = enabled,onClick = { choose(value) },
                label = { Text(value) },modifier = Modifier.weight(1f))
        }
    }
}

@Composable
private fun SampleTick(label: String,selected: Boolean,enabled: Boolean,change: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().heightIn(min = 48.dp).toggleable(selected,enabled = enabled,onValueChange = change),
        verticalAlignment = Alignment.CenterVertically) {
        Checkbox(selected,onCheckedChange = null,enabled = enabled)
        Text(label,Modifier.padding(start = 12.dp))
    }
}
