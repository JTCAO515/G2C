package cn.go2china.android.hk.me

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

internal enum class Editor { NAME, AVATAR, FEEDBACK }

@Composable
internal fun EditPanel(editor: Editor, api: MeApi, language: String, showValue: (String) -> Unit = {}) = key(editor,api) {
    fun t(en: String, zh: String) = if (language == "zh") zh else en
    val scope = rememberCoroutineScope()
    var value by remember { mutableStateOf("") }
    var expanded by remember { mutableStateOf(false) }
    val feedback = editor == Editor.FEEDBACK
    var check by remember { mutableStateOf(feedback && api.hasPendingFeedback()) }
    var busy by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf("") }
    fun perform() {
        if (busy) return
        busy = true
        message = ""
        val original = value.trim()
        val reading = check
        scope.launch {
            try {
                val answer = withContext(Dispatchers.IO) {
                    when {
                        feedback -> {
                            if (reading) api.checkFeedback() else Feedback(api,original,"").submit()
                            t("Feedback submitted.","反馈已提交。")
                        }
                        reading -> {
                            val current = if (editor == Editor.NAME) api.profile().name else api.avatar()
                            if (current == original) t("Current value matches.","当前值与选择一致。")
                            else t("Current value differs. Reopen to review.","当前值与选择不符，请重新查看。")
                        }
                        else -> {
                            if (editor == Editor.NAME) api.profile(ProfileEdit.Name(api,original))
                            else api.avatar(AvatarEdit(api,original))
                            t("Update acknowledged. Check the current value.","已收到更新回执，请核对当前值。")
                        }
                    }
                }
                if (api.current()) {
                    message = answer
                    if (!feedback) showValue(if (reading) answer else original)
                    if (feedback || reading) value = ""
                    check = !feedback && !reading
                }
            } catch (failure: MeFailure) {
                if (api.current()) {
                    message = failure.issue.message(language)
                    if (!feedback && !reading && failure.issue == Issue.UNKNOWN) showValue(message)
                    if (feedback) check = api.hasPendingFeedback()
                    else if (failure.issue == Issue.UNKNOWN) check = true
                }
            } catch (_: IllegalArgumentException) {
                message = t("Check the text and length.","请检查文字内容和长度。")
            } finally {
                busy = false
            }
        }
    }

    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (editor == Editor.AVATAR) {
            Box {
                OutlinedButton(enabled = !busy && !check,onClick = { expanded = true }) {
                    Text(value.ifEmpty { t("Choose a preset","选择预设头像") })
                }
                DropdownMenu(expanded = expanded,onDismissRequest = { expanded = false }) {
                    avatars.forEach { preset ->
                        DropdownMenuItem(text = { Text(preset) },onClick = { value = preset; expanded = false })
                    }
                }
            }
        } else if (!(feedback && check)) {
            OutlinedTextField(value = value,onValueChange = { value = it },enabled = !busy && !check,
                label = { Text(if (feedback) t("What went wrong?","遇到了什么问题？") else t("New preferred name","新昵称")) },
                singleLine = !feedback,modifier = Modifier.fillMaxWidth())
            if (feedback) Text(t("Please leave out private details. Only this text will be sent.",
                "请勿填写隐私信息。仅发送此处文字。"),style = MaterialTheme.typography.bodySmall)
        }
        Button(onClick = ::perform,enabled = !busy && (check || value.isNotBlank())) {
            Text(when {
                busy -> t("Working…","处理中…")
                check && feedback -> t("Check original feedback","核对原反馈")
                check -> t("Check current value","核对当前值")
                feedback -> t("Send feedback","提交反馈")
                editor == Editor.NAME -> t("Save name","保存昵称")
                else -> t("Save avatar","保存头像")
            })
        }
        if (message.isNotEmpty()) Text(message)
    }
}
