package cn.go2china.android.hk.auth

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Email
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.input.*
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.*
import cn.go2china.android.shell.AppDestination
import cn.go2china.android.shell.LocalAppNavigation
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private enum class Page { WELCOME, INVITE, EMAIL, REGISTER, RESET, CODE }

@Composable
internal fun HkAuthScreen(session: HkSession, language: String, onSignedIn: () -> Unit) {
    if (session.client != null) {
        Account(session, language)
        return
    }
    val login = remember(session) { session.begin() }
    DisposableEffect(login) { onDispose { login.close() } }
    val scope = rememberCoroutineScope()
    val focus = LocalFocusManager.current
    var page by remember { mutableStateOf(Page.WELCOME) }
    var origin by remember { mutableStateOf(Page.EMAIL) }
    var busy by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf(if (session.expired) AuthResult.EXPIRED else null) }
    var replacingPassword by remember { mutableStateOf(false) }
    // No saveable credentials or personal fields. A configuration change drops unfinished inputs.
    var email by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var digits by remember { mutableStateOf("") }
    var privacy by remember { mutableStateOf(false) }
    var invalidPaste by remember { mutableStateOf(false) }
    var resendAt by remember { mutableStateOf(Instant.EPOCH) }
    var attemptedSetup by remember { mutableStateOf(false) }
    fun t(en: String, zh: String) = language.copyFor(en, zh)

    fun go(next: Page) {
        focus.clearFocus()
        privacy = false
        replacingPassword = false
        if (next != Page.CODE) {
            login.discardChallenge()
            password = ""
        }
        if (next == Page.WELCOME) email = ""
        digits = ""
        invalidPaste = false
        result = null
        page = next
    }

    fun back() = go(when (page) {
        Page.CODE -> origin
        Page.RESET, Page.REGISTER -> Page.EMAIL
        else -> Page.WELCOME
    })

    fun run(action: () -> AuthResult) {
        if (busy) return
        focus.clearFocus()
        busy = true
        result = null
        val from = page
        attemptedSetup = from == Page.CODE && login.pending?.mode == "password-setup"
        scope.launch {
            try {
                val answer = withContext(Dispatchers.IO) { action() }
                when (answer) {
                    AuthResult.SIGNED_IN -> {
                        password = ""
                        digits = ""
                        if (session.client != null) onSignedIn()
                    }
                    AuthResult.READY -> go(Page.EMAIL)
                    AuthResult.CHECK_EMAIL, AuthResult.LINK -> {
                        if (from != Page.CODE) origin = from
                        resendAt = Instant.now().plusSeconds(60)
                        go(Page.CODE)
                    }
                    else -> {
                        if (from == Page.CODE) {
                            digits = ""
                            if (login.pending == null) go(if (answer == AuthResult.UNKNOWN) Page.EMAIL else origin)
                            else if (answer in setOf(AuthResult.COMMON, AuthResult.EMAIL, AuthResult.LENGTH)) {
                                password = ""
                                replacingPassword = true
                            }
                        }
                        result = if (from == Page.WELCOME && answer == AuthResult.UNKNOWN) AuthResult.UNAVAILABLE else answer
                    }
                }
            } finally {
                busy = false
            }
        }
    }

    BackHandler(page != Page.WELCOME && !busy) { back() }
    val notice = result?.let { message(it, language, attemptedSetup) }
    if (page == Page.WELCOME) {
        WelcomePage(language, busy, notice, { run(login::discover) }, { go(Page.INVITE) })
        return
    }

    val setup = page == Page.RESET || page == Page.REGISTER
    val heading = when (page) {
        Page.INVITE -> t("Use an invite code", "使用内部测试邀请码")
        Page.REGISTER -> t("Create your account", "创建账号")
        Page.RESET -> t("Reset your password", "重设密码")
        Page.CODE -> t("Enter the code", "输入验证码")
        else -> null
    }
    val secret: (String) -> Unit = { password = it; result = null }
    val emailChanged: (String) -> Unit = { email = it; result = null }
    val submit = { val raw = password; password = ""; run { login.password(email, raw) } }
    key(page) {
        SignInStage(language, heading != null, privacy, heading) {
            if (notice != null) {
                Text(notice, color = Color.White, modifier = Modifier.fillMaxWidth()
                    .background(Color(0xff552637), RoundedCornerShape(14.dp)).padding(12.dp))
                Spacer(Modifier.height(12.dp))
            }
            when {
                page == Page.INVITE -> {
                    Text(t("Use only your own invitation. Use fictional trip details and leave out personal information.",
                        "只使用发给你的邀请码。测试时请使用虚构行程，别填写个人信息。"), color = mist)
                    Spacer(Modifier.height(12.dp))
                    Entry(t("Invitation code", "邀请码"), password, !busy, secret, language) { privacy = it }
                    Spacer(Modifier.height(12.dp))
                    SignInAction(t("Agree and continue", "同意并继续"), password.isNotBlank(), busy) {
                        val raw = password
                        password = ""
                        run { login.invite(raw, consent = true) }
                    }
                }
                page == Page.CODE -> {
                    val ticket = login.pending
                    if (ticket != null) {
                        val isSetup = ticket.mode == "password-setup"
                        var now by remember(ticket) { mutableStateOf(Instant.now()) }
                        LaunchedEffect(ticket) {
                            while (now < ticket.expires) { delay(1000); now = Instant.now() }
                        }
                        Text(t("If eligible, check $email for a six-digit code. It expires in 10 minutes.",
                            "符合条件时，$email 会收到六位验证码，10 分钟内有效。"), color = mist)
                        Spacer(Modifier.height(12.dp))
                        if (replacingPassword) {
                            Entry(t("New password", "新密码"), password, !busy, secret, language) { privacy = it }
                            Rules(SetupRules(password, email), language)
                        }
                        Entry(t("6-digit code", "6 位验证码"), digits, !busy, { text ->
                            val parsed = codeDigits(text)
                            invalidPaste = parsed == null
                            digits = parsed ?: ""
                            result = null
                        }, language, KeyboardType.NumberPassword) { privacy = it }
                        if (invalidPaste) Text(t("Enter one six-digit code.", "请输入一组六位数字。"))
                        if (result == AuthResult.DENIED) Text(t("${login.attemptsLeft} attempts left", "还可尝试 ${login.attemptsLeft} 次"))
                        if (now >= ticket.expires) Text(t("Code expired.", "验证码已过期。"))
                        Spacer(Modifier.height(12.dp))
                        SignInAction(when (ticket.mode) {
                            "password-setup" -> t("Set password and sign in", "设置密码并登录")
                            "link" -> t("Link and sign in", "确认关联并登录")
                            else -> t("Sign in", "登录")
                        }, digits.length == 6 && now < ticket.expires && (!isSetup || SetupRules(password, email).ready), busy) {
                            val code = digits
                            val raw = password.takeIf { isSetup }
                            run { login.confirm(code, raw) }
                        }
                        val wait = (resendAt.epochSecond - now.epochSecond).coerceAtLeast(0)
                        if (ticket.mode != "link") TextButton(onClick = {
                            login.discardChallenge()
                            run { login.challenge(email, language, isSetup) }
                        }, enabled = !busy && wait == 0L && (!isSetup || SetupRules(password, email).ready)) {
                            Text(if (wait > 0) t("Resend in ${wait}s", "${wait} 秒后可重发") else t("Resend code", "重新发送验证码"), color = mist)
                        }
                    }
                }
                else -> {
                    if (setup) {
                        Text(if (page == Page.RESET) t("Verify your email to set a new password. This signs you out on other devices.",
                            "输入注册邮箱和新密码，验证后生效。其他设备上的登录会退出。")
                        else t("Sign up with email. We’ll send a code to make sure it’s you.",
                            "用邮箱注册，我们会发验证码确认是你本人。"), color = mist)
                        Spacer(Modifier.height(12.dp))
                    }
                    Entry(t("Email", "邮箱"), email, !busy, emailChanged, language, KeyboardType.Email)
                    Spacer(Modifier.height(12.dp))
                    if ("password" in login.methods) {
                        Entry(if (setup) t("New password", "新密码") else t("Password", "密码"),
                            password, !busy, secret, language) { privacy = it }
                        if (setup) {
                            val rules = SetupRules(password, email)
                            Rules(rules, language)
                            SignInAction(t("Send code", "发送验证码"), rules.ready && email.isNotBlank(), busy) {
                                run { login.challenge(email, language, true) }
                            }
                        } else {
                            @OptIn(ExperimentalLayoutApi::class)
                            FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                                TextButton(onClick = { go(Page.RESET) }, enabled = !busy) { Text(t("Forgot password?", "忘记密码？"), color = mist) }
                                TextButton(onClick = { go(Page.REGISTER) }, enabled = !busy) { Text(t("Register", "注册"), color = Color.White) }
                            }
                            SignInAction(t("Sign in", "登录"), email.isNotBlank() && password.isNotEmpty(), busy, submit)
                        }
                    }
                    if (!setup && "email" in login.methods) {
                        TextButton(onClick = {
                            password = ""
                            run { login.challenge(email, language, false) }
                        }, enabled = !busy && email.isNotBlank()) { Text(t("Email me a sign-in code", "获取邮箱登录验证码"), color = mist) }
                    }
                    if (!setup && login.methods.any { it in providers }) {
                        val names = login.methods.filter { it in providers }.joinToString(" / ") { it.replaceFirstChar(Char::uppercase) }
                        Text(t("$names sign-in isn’t available on Android yet.", "Android 暂不支持 $names 登录。"),
                            color = mist, style = MaterialTheme.typography.bodySmall, textAlign = TextAlign.Center)
                    }
                }
            }
            TextButton(onClick = { back() }, enabled = !busy) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, null, tint = mist)
                Text(t(" Back", " 返回"), color = mist)
            }
        }
    }
}

@Composable
private fun Entry(
    label: String, value: String, enabled: Boolean, change: (String) -> Unit, language: String,
    keyboard: KeyboardType = KeyboardType.Password, onFocus: (Boolean) -> Unit = {}
) {
    val email = keyboard == KeyboardType.Email
    var visible by remember { mutableStateOf(false) }
    val fill = Color(0xbb28202c)
    OutlinedTextField(
        value = value, onValueChange = change, enabled = enabled, singleLine = true,
        modifier = Modifier.fillMaxWidth().onFocusChanged {
            if (!it.isFocused) visible = false
            onFocus(it.isFocused)
        },
        leadingIcon = { Icon(if (email) Icons.Default.Email else Icons.Default.Lock, null, tint = mist) },
        trailingIcon = if (email) null else ({
            TextButton(onClick = { visible = !visible }, enabled = enabled) {
                Text(if (visible) language.copyFor("Hide", "隐藏") else language.copyFor("Show", "显示"), color = Color.White)
            }
        }),
        placeholder = { Text(label, color = mist) },
        visualTransformation = if (email || visible) VisualTransformation.None else PasswordVisualTransformation(),
        keyboardOptions = KeyboardOptions(keyboardType = keyboard, autoCorrectEnabled = false),
        shape = RoundedCornerShape(16.dp),
        colors = OutlinedTextFieldDefaults.colors(
            focusedTextColor = Color.White, unfocusedTextColor = Color.White, disabledTextColor = mist,
            cursorColor = Color.White, focusedBorderColor = mist, unfocusedBorderColor = Color.White.copy(.38f),
            focusedContainerColor = fill, unfocusedContainerColor = fill, disabledContainerColor = fill
        )
    )
}

@Composable
private fun Rules(rules: SetupRules, language: String) {
    Column(Modifier.fillMaxWidth().padding(vertical = 10.dp)) {
        fun label(met: Boolean, text: String) = (if (met) "✓  " else "○  ") + text
        Text(label(rules.length, language.copyFor("8–128 characters", "8 至 128 个字符")), color = mist)
        Text(label(rules.different, language.copyFor("Different from your email", "不能和邮箱相同")), color = mist)
        Text(label(rules.uncommon, language.copyFor("Not a common password", "不是常见密码")), color = mist)
    }
}

private fun message(result: AuthResult, language: String, setup: Boolean = false): String? {
    fun t(en: String, zh: String) = language.copyFor(en, zh)
    return when (result) {
        AuthResult.INPUT -> t("Check your email, password or code.", "请检查邮箱、密码或验证码格式。")
        AuthResult.DENIED -> t("Sign-in failed. Check your details or request a new code.", "登录失败。请检查输入或重新获取验证码。")
        AuthResult.INVITE_DENIED -> t("Invitation unavailable.", "邀请码不可用。")
        AuthResult.CLOSED -> t("Registration is currently closed.", "暂未开放注册。")
        AuthResult.UNAVAILABLE -> t("Couldn’t check sign-in methods. Check your connection and try again.", "暂时无法获取登录方式，请检查网络后重试。")
        AuthResult.OFF -> t("Email sign-in is currently unavailable.", "邮箱登录暂未开放。")
        AuthResult.THROTTLED -> t("Too many attempts. Please wait.", "尝试次数过多，请稍后再试。")
        AuthResult.UNKNOWN -> if (setup) t("We couldn’t confirm the change. Try signing in with the new password.",
            "密码修改结果未确认，请尝试用新密码登录。")
            else t("We couldn’t confirm the result. Nothing was resent.", "结果未确认，未自动重发。")
        AuthResult.EXPIRED -> t("Session or code expired. Start again.", "登录或验证码已失效，请重新开始。")
        AuthResult.LENGTH -> t("Use 8–128 characters without control characters.", "请使用 8 至 128 个字符，不能包含控制字符。")
        AuthResult.COMMON -> t("Choose a less common password.", "请换一个不常用的密码。")
        AuthResult.EMAIL -> t("Your password must differ from your email.", "密码不能与邮箱相同。")
        AuthResult.TOO_EARLY -> t("Renew in the final 24 hours.", "可在到期前 24 小时内续期。")
        AuthResult.UNCHANGED -> t("The expiry hasn’t been extended.", "服务器未延长会话，请查看到期时间。")
        AuthResult.RENEWED -> t("Session renewed.", "已续期。")
        AuthResult.BUSY -> t("An earlier request is still pending.", "上一项请求仍在处理中。")
        else -> null
    }
}

@Composable
private fun Account(session: HkSession, language: String) {
    val client = session.client ?: return
    val scope = rememberCoroutineScope()
    var setup by remember(client) { mutableStateOf(false) }
    var confirm by remember(client) { mutableStateOf(false) }
    var busy by remember(client) { mutableStateOf(false) }
    var status by remember(client) { mutableStateOf<AuthResult?>(null) }
    fun t(en: String, zh: String) = language.copyFor(en, zh)
    if (setup) {
        HkFirstUse(client, language) { setup = false }
        return
    }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)) {
        Surface(shape = RoundedCornerShape(22.dp), color = MaterialTheme.colorScheme.primaryContainer) {
            Row(Modifier.fillMaxWidth().padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                SignInLion(74.dp)
                Column(Modifier.weight(1f).padding(start = 14.dp)) {
                    Text(t("Signed in", "已登录"), style = MaterialTheme.typography.titleLarge)
                    session.expires?.let {
                        val date = it.atZone(ZoneId.systemDefault()).format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm"))
                        Text(t("Expires $date (local time)", "到期时间 $date（本地时间）"))
                    }
                }
            }
        }
        Button(onClick = { setup = true }, enabled = !busy, modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp)) {
            Text(t("Set up my profile", "完善个人资料"))
        }
        Text(t("Closing the app completely ends this sign-in. You can renew during the last 24 hours.",
            "应用进程结束后需重新登录。到期前 24 小时内可以续期。"))
        OutlinedButton(onClick = {
            if (!busy) {
                busy = true
                scope.launch {
                    try {
                        val result = withContext(Dispatchers.IO) { session.renew(client) }
                        if (client.isCurrent()) status = result
                    } finally { busy = false }
                }
            }
        }, enabled = !busy, modifier = Modifier.fillMaxWidth().heightIn(min = 50.dp)) {
            Text(if (busy) t("Renewing…", "续期中…") else t("Renew session", "续期"))
        }
        status?.let { message(it, language) }?.let { Text(it) }
        val navigation = LocalAppNavigation.current
        if (status == AuthResult.UNKNOWN) Text(t("Your previous session remains available until its expiry.",
            "原登录状态仍可用，到期后需要重新登录。"))
        OutlinedButton(onClick = {
            if (client.isCurrent()) navigation.open(AppDestination.Roadbook)
        }, modifier = Modifier.fillMaxWidth().heightIn(min = 50.dp)) {
            Text(t("Open my saved roadbooks offline", "离线查看我保存的路书"))
        }
        TextButton(onClick = { confirm = true }, modifier = Modifier.fillMaxWidth()) {
            Text(t("Sign out on this device", "退出本机登录"), color = MaterialTheme.colorScheme.error)
        }
    }
    if (confirm) AlertDialog(onDismissRequest = { confirm = false },
        title = { Text(t("Sign out?", "退出登录？")) },
        text = { Text(t("You’ll need to sign in again. Your account won’t be deleted.",
            "下次使用需要重新登录，你的账号不会被删除。")) },
        confirmButton = { TextButton(onClick = {
            if (client.isCurrent()) session.signOut()
        }) { Text(t("Sign out", "退出登录")) } },
        dismissButton = { TextButton(onClick = { confirm = false }) { Text(t("Cancel", "取消")) } })
}
