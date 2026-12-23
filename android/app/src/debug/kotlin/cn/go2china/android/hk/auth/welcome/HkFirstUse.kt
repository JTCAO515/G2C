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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.me.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

internal enum class Step { LOAD, NAME, BIRTH, HELP }
internal val helpOptions = mapOf(
    "plan_trip" to ("Plan my trip" to "规划行程"),
    "translate" to ("Translate and talk" to "翻译沟通"),
    "pay_transport" to ("Paying and getting around" to "支付与交通"),
    "food" to ("Food and drink" to "吃喝推荐"),
    "emergency" to ("Emergencies" to "应急求助")
)

// The same account-bound MeApi and allowed edits used by Me. Never submit a second write
// to resolve a missing receipt. Only an explicit fresh read may leave the verification step.
internal class FirstUse(private val api: MeApi) {
    var profile: Profile? = null
        private set
    var pending: ProfileEdit? = null
        private set

    fun read(): Boolean {
        val current = api.profile()
        val match = when (val edit = pending) {
            is ProfileEdit.Name -> edit.value == current.name
            is ProfileEdit.Help -> edit.values == current.help
            else -> false
        }
        profile = current
        pending = null
        return match
    }

    fun save(edit: ProfileEdit) {
        if (pending != null || profile == null) throw MeFailure(Issue.PENDING)
        require(edit is ProfileEdit.Name && edit.value != null || edit is ProfileEdit.Help)
        pending = edit
        try {
            api.profile(edit)
        } catch (failure: MeFailure) {
            if (failure.issue != Issue.UNKNOWN) pending = null
            throw failure
        } catch (invalid: IllegalArgumentException) {
            pending = null
            throw invalid
        }
    }
}

@Composable
internal fun HkFirstUse(client: HkClient, language: String, onDone: () -> Unit) = key(client) {
    fun t(en: String, zh: String) = language.copyFor(en, zh)
    val api = remember { MeApi(client) }
    val practice = LocalProfilePractice.current
    if (practice != null) {
        if (practice.owner === client && api.current()) {
            PracticeFirstUse(api, practice, language, onDone)
        } else {
            Text(t("This session has ended.", "此会话已结束。"))
        }
    } else {
        ProfileSetup(api, language, onDone)
    }
}

@Composable
private fun ProfileSetup(api: MeApi, language: String, onDone: () -> Unit) {
    fun t(en: String, zh: String) = language.copyFor(en, zh)
    val setup = remember { FirstUse(api) }
    val scope = rememberCoroutineScope()
    var step by remember { mutableStateOf(Step.LOAD) }
    var name by remember { mutableStateOf("") }
    var help by remember { mutableStateOf(emptySet<String>()) }
    var busy by remember { mutableStateOf(false) }
    var notice by remember { mutableStateOf<String?>(null) }
    var check by remember { mutableStateOf(false) }
    fun back() {
        if (check) onDone() else when (step) {
            Step.BIRTH -> step = Step.NAME
            Step.HELP -> step = Step.BIRTH
            else -> onDone()
        }
        notice = null
    }
    BackHandler { if (!busy) back() }

    fun perform(edit: ProfileEdit? = null) {
        if (busy) return
        busy = true
        notice = null
        scope.launch {
            try {
                val same = withContext(Dispatchers.IO) {
                    if (edit == null) setup.read() else { setup.save(edit); false }
                }
                if (!api.current()) return@launch
                if (edit != null) {
                    notice = t("Update received. Check the current value.", "已收到更新回执，请核对当前值。")
                } else {
                    val current = checkNotNull(setup.profile)
                    name = current.name.orEmpty()
                    help = current.help
                    if (step == Step.LOAD) step = Step.NAME
                    else notice = if (same) t("Your change is saved.", "已核对，修改已保存。")
                        else t("Your current profile differs. Review it before editing.", "当前值与提交内容不同，请核对后再修改。")
                }
            } catch (failure: MeFailure) {
                if (api.current()) notice = failure.issue.message(language)
            } catch (_: IllegalArgumentException) {
                notice = t("Check your name and its length.", "请检查昵称和长度。")
            } finally {
                check = setup.pending != null
                busy = false
            }
        }
    }

    val trimmed = name.trim()
    val changed = when (step) {
        Step.NAME -> trimmed != setup.profile?.name
        Step.HELP -> help != setup.profile?.help
        else -> false
    }
    Column(Modifier.fillMaxSize().verticalScroll(key(step) { rememberScrollState() }).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)) {
        SetupHeading(step, language)
        when (step) {
            Step.LOAD -> Text(t("Check your current profile before choosing a name or topics. Your answers are saved only when you tap Save.",
                "先查看当前资料，再选择昵称和需要的帮助。只有点保存才会更新资料。"))
            Step.NAME -> {
                OutlinedTextField(name, { name = it; notice = null }, Modifier.fillMaxWidth(), singleLine = true,
                    label = { Text(t("Name or nickname", "名字或昵称")) }, enabled = !busy && !check,
                    shape = RoundedCornerShape(16.dp))
                Text(t("Up to 30 characters. You can change it later in Me.", "最多 30 个字，以后可以在「我的」里改。"))
            }
            Step.BIRTH -> {
                Text(t("To check your age. Only the year and month are kept. They’re never shown to others.",
                    "用于确认年龄。只存年月，不对外展示。"))
                Surface(shape = RoundedCornerShape(18.dp), color = MaterialTheme.colorScheme.primaryContainer) {
                    Text(if (setup.profile?.birth != null) t("Already on your profile", "个人资料中已有出生年月")
                        else t("Not provided", "尚未填写"), Modifier.fillMaxWidth().padding(18.dp))
                }
                Text(t("Birth dates can’t be edited on this Android version. No age check is performed here.",
                    "此 Android 版本暂不能编辑出生年月，本页不会完成年龄验证。"))
            }
            Step.HELP -> {
                Text(t("Optional. Saved to your profile only. Lio doesn’t use these choices when answering.",
                    "选填。仅保存在个人资料里，Lio 回答时不会用到。"))
                for ((code, text) in helpOptions) {
                    val selected = code in help
                    Surface(color = if (selected) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceContainerLow,
                        shape = RoundedCornerShape(16.dp)) {
                        Row(Modifier.fillMaxWidth().heightIn(min = 54.dp).toggleable(selected, enabled = !busy && !check,
                            role = Role.Checkbox) { help = if (it) help + code else help - code; notice = null }
                            .padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                            Text(t(text.first, text.second), Modifier.weight(1f))
                            Checkbox(selected, onCheckedChange = null)
                        }
                    }
                }
            }
        }
        notice?.let { Text(it, color = MaterialTheme.colorScheme.primary) }
        val title = when {
            busy -> t("Please wait…", "请稍候…")
            check -> t("Check current value", "核对当前值")
            step == Step.LOAD -> t("View my profile", "查看我的资料")
            changed && step == Step.NAME -> t("Save name", "保存昵称")
            changed -> t("Save topics", "保存选择")
            step == Step.HELP -> t("Done", "完成")
            else -> t("Continue", "继续")
        }
        Button(onClick = {
            when {
                check || step == Step.LOAD -> perform()
                step == Step.NAME && changed -> perform(ProfileEdit.Name(api, trimmed))
                step == Step.HELP && changed -> perform(ProfileEdit.Help(api, help))
                step == Step.NAME -> { notice = null; step = Step.BIRTH }
                step == Step.BIRTH -> step = Step.HELP
                else -> onDone()
            }
        }, enabled = !busy && (check || step != Step.NAME || trimmed.codePointCount(0, trimmed.length) in 1..30),
            modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp)) { Text(title) }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            if (!check && step in setOf(Step.BIRTH, Step.HELP)) {
                TextButton(onClick = ::back, enabled = !busy) { Text(t("Back", "返回")) }
            }
            TextButton(onClick = onDone, enabled = !busy) {
                Text(if (check) t("Close without checking", "暂不核对，关闭") else t("Maybe later", "以后再说"))
            }
        }
    }
}

@Composable
internal fun SetupHeading(step: Step, language: String) {
    fun t(en: String, zh: String) = language.copyFor(en, zh)
    val top = when (step) {
        Step.LOAD -> "Set up my profile" to "完善个人资料"
        Step.NAME -> "What should Lio call you?" to "Lio 该怎么称呼你？"
        Step.BIRTH -> "Your birth month and year" to "你的出生年月"
        Step.HELP -> "What do you most often need help with?" to "你最常需要哪些帮助？"
    }
    if (step != Step.LOAD) {
        Text("${step.ordinal} / 3", color = MaterialTheme.colorScheme.primary)
        LinearProgressIndicator(progress = { step.ordinal / 3f }, modifier = Modifier.fillMaxWidth())
    } else SignInLion(100.dp)
    Text(t(top.first, top.second), style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
    Text(t(top.second, top.first), color = MaterialTheme.colorScheme.onSurfaceVariant)
}
