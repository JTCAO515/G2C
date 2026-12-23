package cn.go2china.android.hk.auth

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.me.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

// Only the offline host supplies ProfilePractice. All reads still use the signed-in client's
// strict profile decoder. Never use an ordinary profile write as a fallback for this flow.
internal class FirstUsePractice(private val api: MeApi, private val sample: ProfilePractice) {
    private var expected: ((Profile) -> Boolean)? = null
    val checking get() = expected != null
    private var shown: Profile? = null

    private fun checkSession() {
        if (api.client !== sample.owner || !api.current()) {
            shown = null
            expected = null
            throw MeFailure(Issue.SESSION)
        }
    }

    fun read(): Profile {
        checkSession()
        val current = api.profile()
        val matches = expected?.invoke(current)
        expected = null
        shown = current
        if (matches == false) throw MeFailure(Issue.CONFLICT)
        return current
    }

    private fun write(matches: (Profile) -> Boolean, commit: () -> Profile): Profile {
        checkSession()
        if (checking) throw MeFailure(Issue.PENDING)
        expected = matches
        val receipt = try {
            commit()
        } catch (failure: MeFailure) {
            if (failure.issue != Issue.UNKNOWN) expected = null
            throw failure
        }
        checkSession()
        if (!matches(receipt)) throw MeFailure(Issue.UNKNOWN)
        return read()
    }

    fun required(name: String, month: String): Profile {
        val original = checkNotNull(shown)
        require(name in sample.names && month in sample.months)
        // Send both fields to the offline host atomically. The birthday month itself is too early.
        val oldEnough = practiceAgeAllowed(month, sample.now, original.minAge)
        return write({
            oldEnough && it.minAge == original.minAge && it.name == name && it.birth == month &&
                it.help == original.help && it.needs == original.needs && it.other == original.other
        }) { sample.birth(original, month, name) }
    }

    fun optional(help: Set<String>, needs: Set<String>, other: String?): Profile {
        checkSession()
        if (checking) throw MeFailure(Issue.PENDING)
        val original = checkNotNull(shown)
        val birth = original.birth
        if (original.name == null || birth == null || !practiceAgeAllowed(birth, sample.now, original.minAge))
            throw MeFailure(Issue.UNDER_AGE)
        require(helpOptions.keys.containsAll(help) && sample.needs.containsAll(needs))
        require(other == null || "other" in needs && other in sample.otherOptions)
        if (help == original.help && needs == original.needs && other == original.other) return original
        val added = !original.needs.containsAll(needs) || other != null && other != original.other
        return write({
            it.name == original.name && it.birth == birth && it.minAge == original.minAge &&
                it.help == help && it.needs == needs && it.other == other
        }) {
            sample.optional(original, needs, other, if (added) PRACTICE_CONSENT else null,
                help.takeIf { it != original.help })
        }
    }
}

@Composable
internal fun PracticeFirstUse(api: MeApi, sample: ProfilePractice, language: String, onDone: () -> Unit) = key(sample) {
    fun t(en: String, zh: String) = language.copyFor(en, zh)
    val scope = rememberCoroutineScope()
    val flow = remember { FirstUsePractice(api, sample) }
    var step by remember { mutableStateOf(Step.LOAD) }
    var profile by remember { mutableStateOf<Profile?>(null) }
    var name by remember { mutableStateOf<String?>(null) }
    var month by remember { mutableStateOf<String?>(null) }
    var help by remember { mutableStateOf(emptySet<String>()) }
    var needs by remember { mutableStateOf(emptySet<String>()) }
    var other by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var checking by remember { mutableStateOf(false) }
    var issue by remember { mutableStateOf<Issue?>(null) }
    var finished by remember { mutableStateOf(false) }

    fun back() {
        if (busy) return
        if (step == Step.BIRTH && !checking) {
            month = null
            issue = null
            step = Step.NAME
        } else onDone()
    }
    BackHandler(onBack = ::back)

    fun advance() {
        if (busy) return
        if (step == Step.NAME) {
            step = Step.BIRTH
            return
        }
        if (finished) return onDone()
        val action = step
        val verify = checking
        busy = true
        issue = null
        scope.launch {
            try {
                val current = withContext(Dispatchers.IO) {
                    when {
                        verify || action == Step.LOAD -> flow.read()
                        action == Step.BIRTH -> flow.required(checkNotNull(name), checkNotNull(month))
                        else -> flow.optional(help, needs, other)
                    }
                }
                if (!api.current()) return@launch
                profile = current
                name = current.name?.takeIf { it in sample.names }
                month = current.birth?.takeIf { it in sample.months }
                help = current.help
                needs = current.needs
                other = current.other
                when (action) {
                    Step.LOAD -> step = Step.NAME
                    Step.BIRTH -> step = Step.HELP
                    Step.HELP -> finished = true
                    Step.NAME -> Unit
                }
            } catch (failure: MeFailure) {
                if (api.current()) {
                    issue = failure.issue
                    if (failure.issue == Issue.CONFLICT || failure.issue == Issue.STALE) step = Step.LOAD
                }
            } finally {
                checking = flow.checking
                busy = false
            }
        }
    }

    val enabled = !busy && !checking
    val minimum = profile?.minAge
    Column(Modifier.fillMaxSize().verticalScroll(key(step, finished) { rememberScrollState() }).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text(t("Offline practice · Fictional profiles only", "无网演练 · 仅使用虚构资料"),
            color = MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.titleMedium)
        if (finished) {
            Text(t("Profile checked", "已核对演练资料"), style = MaterialTheme.typography.headlineMedium)
            Text(t("You can review or remove these sample details in Me.", "可在「我的」里查看或删除演练资料。"))
        } else {
            SetupHeading(step, language)
            when (step) {
                Step.LOAD -> Text(t("Use a sample name and birth month. No personal information is needed.",
                    "请选择示例称呼和出生年月，不需要填写个人信息。"))
                Step.NAME -> {
                    Text(t("Your choice is saved together with the birth month in the next step.",
                        "称呼会在下一步和出生年月一起保存。"))
                    for (option in sample.names) Choice(option, name == option, enabled) { name = option }
                }
                Step.BIRTH -> {
                    Text(t("To check age, only the year and month are kept. The birthday month doesn’t count yet.",
                        "用于确认年龄，只存年月。生日当月仍算未满。"))
                    Text(t("Reference month (UTC) · ${sample.now}   Minimum age · $minimum",
                        "演练基准月（UTC）· ${sample.now}   最低年龄 · $minimum 岁"))
                    for (option in sample.months) {
                        Choice(option, month == option, enabled) {
                            month = option
                            issue = null
                        }
                    }
                }
                Step.HELP -> {
                    Text(t("Name and birth month checked. Choose any topics, or skip this step.",
                        "已核对称呼和出生年月。以下内容选填，可多选或跳过。"))
                    for ((code, label) in helpOptions) {
                        Choice(t(label.first, label.second), code in help, enabled, multiple = true) {
                            help = if (it) help + code else help - code
                        }
                    }
                    Text(t("Anything to note in your profile?", "有什么需要记在你的资料里？"),
                        style = MaterialTheme.typography.titleMedium)
                    Text(t("Ticking one means you agree to Lio saving it. You can view, change and delete these in Me. They can reveal your health, your beliefs or who you travel with. Nothing unticked is saved.",
                        "勾选即同意 Lio 保存这些，你可以在「我的」里查看、修改和删除。这些内容可能涉及你的健康、信仰或同行人。不勾就不存。"))
                    Text(t("These are only saved in your account. Lio doesn’t use them when answering. For anything important, like allergies or foods you can’t eat, tell Lio directly in the chat.",
                        "这些只保存在你的账号里，Lio 回答时不会用到。过敏、饮食禁忌等要紧的事，请在对话里直接告诉 Lio。"))
                    for (code in sample.needs) {
                        val label = when (code) {
                            "vegetarian" -> t("Vegetarian", "素食")
                            "with_children" -> t("Travelling with children", "带小孩")
                            "other" -> t("Something else", "其他")
                            else -> continue
                        }
                        Choice(label, code in needs, enabled, multiple = true) {
                            needs = if (it) needs + code else needs - code
                            if ("other" !in needs) other = null
                        }
                    }
                    if ("other" in needs) {
                        for (option in sample.otherOptions) {
                            Choice(option, other == option, enabled) { other = option }
                        }
                    }
                    val before = checkNotNull(profile)
                    if (needs != before.needs || other != before.other) {
                        TextButton(onClick = {
                            needs = before.needs
                            other = before.other
                            issue = null
                        }, enabled = enabled) {
                            Text(t("Decline these changes and keep my topics", "不更改特别需求，保留帮助选择"))
                        }
                    }
                }
            }
        }
        issue?.let {
            val text = when {
                checking -> t("The result isn’t confirmed. Check the current profile before continuing.",
                    "结果未确认，请先核对当前资料。")
                it == Issue.UNDER_AGE -> t("You must be at least $minimum. Nothing was saved. Check the month and year.",
                    "需满 $minimum 周岁才能继续。本次填写的内容没有保存，请核对年月。")
                it == Issue.UNAVAILABLE && step != Step.LOAD -> t("Couldn’t save just now. Try again or come back later.",
                    "暂时无法保存。可以重试或以后再说。")
                else -> it.message(language)
            }
            Text(text, color = MaterialTheme.colorScheme.error)
        }
        val ready = when (step) {
            Step.NAME -> name != null
            Step.BIRTH -> month != null && issue != Issue.UNDER_AGE
            else -> true
        }
        Button(onClick = ::advance, enabled = !busy && (checking || ready),
            modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp)) {
            Text(when {
                busy -> t("Please wait…", "请稍候…")
                checking -> t("Check current profile", "核对当前资料")
                finished -> t("Done", "完成")
                step == Step.LOAD -> t("View sample profile", "查看演练资料")
                step == Step.BIRTH -> t("Save name and check age", "保存称呼并确认年龄")
                step == Step.HELP -> t("Confirm choices", "确认选择")
                else -> t("Continue", "继续")
            })
        }
        if (!finished && step == Step.BIRTH && !checking) {
            TextButton(onClick = ::back, enabled = !busy) { Text(t("Back", "上一步")) }
        }
        if (!finished && (step != Step.BIRTH || issue == Issue.UNAVAILABLE || checking)) {
            TextButton(onClick = onDone, enabled = !busy) {
                Text(when {
                    checking -> t("Close without checking", "暂不核对，关闭")
                    step == Step.HELP -> t("Skip without saving these choices", "跳过，不保存本页选择")
                    else -> t("Maybe later", "以后再说")
                })
            }
        }
    }
}

@Composable
private fun Choice(label: String, selected: Boolean, enabled: Boolean, multiple: Boolean = false, change: (Boolean) -> Unit) {
    val colors = MaterialTheme.colorScheme
    Surface(shape = RoundedCornerShape(16.dp), color = if (selected) colors.primaryContainer else colors.surfaceContainerLow) {
        Row(Modifier.fillMaxWidth().heightIn(min = 50.dp).toggleable(selected, enabled,
            role = if (multiple) Role.Checkbox else Role.RadioButton, onValueChange = change)
            .padding(horizontal = 16.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(label, Modifier.weight(1f))
            if (multiple) Checkbox(selected, onCheckedChange = null, enabled = enabled)
            else RadioButton(selected, onClick = null, enabled = enabled)
        }
    }
}
