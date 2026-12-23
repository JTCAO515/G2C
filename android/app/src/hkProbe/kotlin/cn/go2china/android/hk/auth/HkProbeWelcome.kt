package cn.go2china.android.hk.auth

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.core.HkClient
import kotlinx.coroutines.delay

private enum class Preview { START, UNAVAILABLE, METHODS, PASSWORD, CODE, INVITE, WAKE }

@Composable
private fun DemoLabel(language: String) {
    Text(language.copyFor("Offline demo · No sign-in or code delivery", "无网演练 · 不登录，不发码"),
        Modifier.fillMaxWidth().padding(8.dp), color = MaterialTheme.colorScheme.primary,
        textAlign = TextAlign.Center, style = MaterialTheme.typography.labelLarge)
}

@Composable
internal fun HkProbeWelcome(language: String, onBack: () -> Unit) {
    var page by remember { mutableStateOf(Preview.START) }
    fun t(en: String, zh: String) = language.copyFor(en, zh)
    fun back() {
        when (page) {
            Preview.START -> onBack()
            Preview.CODE, Preview.PASSWORD -> page = Preview.METHODS
            else -> page = Preview.START
        }
    }
    BackHandler(onBack = ::back)
    Column(Modifier.fillMaxSize(), horizontalAlignment = Alignment.CenterHorizontally) {
        DemoLabel(language)
        when (page) {
            Preview.START -> {
                Box(Modifier.weight(1f)) {
                    HkWelcome(language, { page = Preview.UNAVAILABLE }, { page = Preview.INVITE })
                }
                TextButton(onClick = { page = Preview.WAKE }) {
                    Text(t("Preview waking Lio", "预览点睛唤醒"))
                }
            }
            Preview.WAKE -> {
                val wake = remember { WakeSequence { page == Preview.WAKE } }
                WakePreview(wake, language, ::back, ::back)
            }
            else -> {
                val error = when (page) {
                    Preview.UNAVAILABLE -> AuthResult.UNAVAILABLE
                    Preview.INVITE -> AuthResult.INVITE_DENIED
                    Preview.PASSWORD -> AuthResult.DENIED
                    Preview.CODE -> AuthResult.EXPIRED
                    else -> null
                }
                key(page) {
                    SignInStage(language, true, false, t("Sign in", "登录"), externalPolicy = false) {
                        Text(t("Example only. No personal details are needed.", "仅演示登录状态，无需输入个人资料。"),
                            textAlign = TextAlign.Center, color = mist)
                        Spacer(Modifier.height(12.dp))
                        if (error != null) {
                            Text(checkNotNull(authNotice(error, language)), textAlign = TextAlign.Center)
                            Spacer(Modifier.height(16.dp))
                            if (page == Preview.UNAVAILABLE) {
                                SignInAction(t("Try again", "重试"), true) { page = Preview.METHODS }
                            }
                        } else {
                            SignInAction(t("Email and password", "邮箱和密码"), true) { page = Preview.PASSWORD }
                            TextButton(onClick = { page = Preview.CODE }) {
                                Text(t("Email code", "邮箱验证码"), color = mist)
                            }
                            Text(t("Apple and Google sign-in aren’t available on this Android build.",
                                "此 Android 版本暂不支持 Apple 和 Google 登录。"), textAlign = TextAlign.Center, color = mist)
                        }
                        TextButton(onClick = ::back) { Text(t("Back", "返回"), color = mist) }
                    }
                }
            }
        }
    }
}

@Composable
private fun WakePreview(sequence: WakeSequence, language: String, back: () -> Unit, finish: () -> Unit) {
    var interrupted by remember(sequence) { mutableStateOf(false) }
    fun t(en: String, zh: String) = language.copyFor(en, zh)
    if (interrupted) {
        RecoveryPanel(t("The preview was interrupted.", "演练已中断。")) {
            Button(onClick = { interrupted = false }) { Text(t("Resume waking Lio", "继续唤醒")) }
            TextButton(onClick = back) { Text(t("Back", "返回")) }
        }
    } else if (sequence.turn.step == WakeStep.DONE) {
        RecoveryPanel(t("Preview complete. No sign-in took place.", "演练结束，未执行登录。")) {
            Button(onClick = finish) { Text(t("Continue offline", "继续离线演练")) }
        }
    } else {
        Column(Modifier.fillMaxSize(), horizontalAlignment = Alignment.CenterHorizontally) {
            Box(Modifier.weight(1f)) { WakeCeremony(sequence, language) }
            TextButton(onClick = { sequence.pause(); interrupted = true }) {
                Text(t("Pause the preview", "中断演练"))
            }
        }
    }
}

@Composable
private fun RecoveryPanel(title: String, content: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(12.dp, Alignment.CenterVertically)) {
        SignInLion(96.dp)
        Text(title, style = MaterialTheme.typography.titleLarge, textAlign = TextAlign.Center)
        content()
    }
}

@Composable
internal fun HkRecoveryPractice(
    client: HkClient, language: String, onExpire: () -> Unit, onExit: () -> Unit, onReturnToDemo: () -> Unit,
) = key(client) {
    val preview = remember { RecoveryPractice(client) }
    fun t(en: String, zh: String) = language.copyFor(en, zh)
    fun leave() = preview.exit(onExit)
    fun back() {
        when (preview.page) {
            RecoveryPage.BOOK, RecoveryPage.WAKING, RecoveryPage.RETRYING -> preview.back()
            else -> leave()
        }
    }
    BackHandler(onBack = ::back)
    Column(Modifier.fillMaxSize(), horizontalAlignment = Alignment.CenterHorizontally) {
        if (preview.page != RecoveryPage.WELCOME) DemoLabel(language)
        when (preview.page) {
            RecoveryPage.FAILED, RecoveryPage.RETRIED -> {
                val failed = preview.page == RecoveryPage.FAILED
                RecoveryPanel(if (failed) t("Couldn’t restore the session", "暂时无法恢复会话")
                    else t("Back to the offline demo", "返回离线演练")) {
                    Text(if (failed) t("You can still read this demo account’s saved roadbook.",
                        "仍可只读查看此演示账号在本机保存的路书。")
                    else t("Only this device’s example is available. No account was verified.",
                        "仅可继续本机示例，未验证任何真实账号。"), textAlign = TextAlign.Center)
                    Button(onClick = { if (failed) preview.retry() else preview.wake() },
                        modifier = Modifier.fillMaxWidth().heightIn(min = 50.dp)) {
                        Text(if (failed) t("Try again", "重试") else t("Wake Lio", "唤醒 Lio"))
                    }
                    OutlinedButton(onClick = preview::book, modifier = Modifier.fillMaxWidth().heightIn(min = 50.dp)) {
                        Text(t("Read my offline roadbook", "只读查看我的离线路书"))
                    }
                    TextButton(onClick = { preview.expire(onExpire) }) {
                        Text(t("Simulate session expiry", "模拟登录过期"))
                    }
                    TextButton(onClick = ::leave) { Text(t("Leave this demo", "退出当前演练")) }
                }
            }
            RecoveryPage.RETRYING -> {
                val ticket = preview.retryTicket()
                LaunchedEffect(ticket) { delay(700); preview.finishRetry(ticket) }
                RecoveryPanel(t("Checking the local example…", "正在检查本机演示状态…")) {
                    LinearProgressIndicator(Modifier.fillMaxWidth())
                    TextButton(onClick = preview::back) { Text(t("Cancel", "取消")) }
                }
            }
            RecoveryPage.BOOK -> SessionRoadbook(client, language, preview::back)
            RecoveryPage.WAKING -> WakePreview(preview.wake, language, preview::back) {
                preview.returnToDemo(onReturnToDemo)
            }
            RecoveryPage.EXPIRED -> RecoveryPanel(checkNotNull(authNotice(AuthResult.EXPIRED, language))) {
                Text(t("Saved content is locked.", "已停止显示原账号的本机内容。"))
                Button(onClick = preview::welcome) { Text(t("View sign-in options", "重新查看登录方式")) }
                TextButton(onClick = ::leave) { Text(t("Leave this demo", "退出当前演练")) }
            }
            RecoveryPage.WELCOME -> HkProbeWelcome(language, ::leave)
            RecoveryPage.EXITED -> Unit
        }
    }
}
