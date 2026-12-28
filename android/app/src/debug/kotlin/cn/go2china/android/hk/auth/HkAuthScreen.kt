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

private fun restoreFailureNotice(reason: SessionRestoreResult.FailureReason, language: String): String {
    fun t(en: String, zh: String) = language.copyFor(en, zh)
    return when (reason) {
        SessionRestoreResult.FailureReason.EXPIRED ->
            t("Your saved sign-in expired. Please sign in again.", "已保存的登录已过期，请重新登录。")
        SessionRestoreResult.FailureReason.SCOPE_MISMATCH ->
            t("Your saved sign-in didn’t match this account. Please sign in again.", "已保存的登录与当前账号不一致，请重新登录。")
        SessionRestoreResult.FailureReason.KEY_UNAVAILABLE,
        SessionRestoreResult.FailureReason.DECRYPT_FAILED,
        SessionRestoreResult.FailureReason.CORRUPT_ENVELOPE,
        SessionRestoreResult.FailureReason.VERSION_MISMATCH,
        SessionRestoreResult.FailureReason.INVALID_GRANT,
        SessionRestoreResult.FailureReason.STORAGE_ERROR ->
            t("Couldn’t restore your saved sign-in on this device. Please sign in again.", "无法恢复本机保存的登录状态，请重新登录。")
    }
}

@Composable
internal fun RestoringSessionStage(language: String, onSignOut: () -> Unit) {
    SignInStage(language, dense = true, privacy = false, heading = language.copyFor("Restoring session", "正在恢复会话")) {
        CircularProgressIndicator(color = Color.White)
        Spacer(Modifier.height(12.dp))
        Text(language.copyFor("Checking your saved sign-in on this device…", "正在校验本机保存的登录状态…"),
            color = mist, textAlign = TextAlign.Center)
        TextButton(onClick = onSignOut) {
            Text(language.copyFor("Sign out", "退出登录"), color = mist)
        }
    }
}

@Composable
internal fun HkAuthScreen(
    session: HkSession,
    language: String,
    onHelp: (() -> Unit)? = null,
    onSignedIn: () -> Unit,
    onSignOut: (() -> Unit)? = null,
) {
    if (session.client != null) {
        Account(session, language, onSignOut)
        return
    }
    if (session.restoring) {
        RestoringSessionStage(language) { onSignOut?.invoke() ?: session.signOut() }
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
    var unavailableProvider by remember { mutableStateOf<ProviderAvailability?>(null) }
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

    fun selectProvider(option: ProviderAvailability) {
        if (!option.available) {
            unavailableProvider = option
            return
        }
        when (option.provider) {
            SignInProvider.GOOGLE, SignInProvider.APPLE -> run { login.launchConfiguredProvider(option.provider) }
            SignInProvider.INVITE -> go(Page.INVITE)
            SignInProvider.EMAIL, SignInProvider.PASSWORD -> go(Page.EMAIL)
        }
    }

    BackHandler(page != Page.WELCOME && !busy) { back() }
    val notice = result?.let { authNotice(it, language, attemptedSetup) }
        ?: session.restoreFailure?.let { restoreFailureNotice(it, language) }
    val optionsModel = login.optionsModel
    unavailableProvider?.let { blocked ->
        ProviderUnavailableDialog(
            availability = blocked,
            fallbacks = optionsModel.fallbackOptions(blocked.provider),
            language = language,
            onFallback = { target ->
                when (target) {
                    SignInProvider.INVITE -> go(Page.INVITE)
                    SignInProvider.EMAIL, SignInProvider.PASSWORD -> go(Page.EMAIL)
                    SignInProvider.GOOGLE, SignInProvider.APPLE -> selectProvider(optionsModel.availability(target))
                }
            },
            onHelp = onHelp,
            onDismiss = { unavailableProvider = null },
        )
    }
    if (page == Page.WELCOME) {
        WelcomePage(
            language = language,
            busy = busy,
            notice = notice,
            onEmail = { run(login::discover) },
            onInvite = { go(Page.INVITE) },
            showInvite = cn.go2china.android.BuildConfig.DEBUG,
            onHelp = onHelp,
        )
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
                            val wireLang = cn.go2china.android.i18n.G2CLocale.normalize(language).toLegacyBilingualWire()
                            run { login.challenge(email, wireLang, isSetup) }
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
                                val wireLang = cn.go2china.android.i18n.G2CLocale.normalize(language).toLegacyBilingualWire()
                                run { login.challenge(email, wireLang, true) }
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
                            val wireLang = cn.go2china.android.i18n.G2CLocale.normalize(language).toLegacyBilingualWire()
                            run { login.challenge(email, wireLang, false) }
                        }, enabled = !busy && email.isNotBlank()) { Text(t("Email me a sign-in code", "获取邮箱登录验证码"), color = mist) }
                    }
                    if (!setup) {
                        val thirdParty = optionsModel.visibleThirdPartyProviders(
                            isDebugBuild = cn.go2china.android.BuildConfig.DEBUG,
                        )
                        if (thirdParty.isNotEmpty()) {
                            Spacer(Modifier.height(10.dp))
                            ProviderAvailabilityRow(thirdParty, language, enabled = !busy, onSelect = ::selectProvider)
                        }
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

@Composable
private fun Account(session: HkSession, language: String, onSignOut: (() -> Unit)? = null) {
    val client = session.client ?: return
    val scope = rememberCoroutineScope()
    var setup by remember(client) { mutableStateOf(false) }
    var offline by remember(client) { mutableStateOf(false) }
    var confirm by remember(client) { mutableStateOf(false) }
    var busy by remember(client) { mutableStateOf(false) }
    var status by remember(client) { mutableStateOf<AuthResult?>(null) }
    fun t(en: String, zh: String) = language.copyFor(en, zh)
    if (offline) {
        SessionRoadbook(client, language) { offline = false }
        return
    }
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
        when {
            session.persistedOnDevice -> Text(t(
                "Your sign-in is kept encrypted on this device and cleared when you sign out. You can renew during the last 24 hours.",
                "登录状态已在本机加密保存，退出登录时将立即清除。到期前 24 小时内可以续期。",
            ))
            session.hasPersistentStore -> Text(
                t(
                    "Couldn’t save your sign-in in encrypted storage on this device. It stays in memory for this run only; you’ll need to sign in again after closing the app. You can renew during the last 24 hours.",
                    "未能将登录状态加密保存到本机，当前仅在内存中有效；关闭应用后需重新登录。到期前 24 小时内可以续期。",
                ),
                color = MaterialTheme.colorScheme.error,
            )
            else -> Text(t(
                "Your sign-in is kept in memory only and cleared when you sign out. You can renew during the last 24 hours.",
                "登录状态仅在内存中有效，退出登录时将立即清除。到期前 24 小时内可以续期。",
            ))
        }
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
        status?.let { authNotice(it, language) }?.let { Text(it) }
        val navigation = LocalAppNavigation.current
        if (status == AuthResult.UNKNOWN) Text(t("Your previous session remains available until its expiry.",
            "原登录状态仍可用，到期后需要重新登录。"))
        OutlinedButton(onClick = {
            if (client.isCurrent()) {
                if (status == AuthResult.UNKNOWN) offline = true
                else navigation.open(AppDestination.Roadbook)
            }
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
            if (client.isCurrent()) {
                if (onSignOut != null) onSignOut() else session.signOut()
            }
        }) { Text(t("Sign out", "退出登录")) } },
        dismissButton = { TextButton(onClick = { confirm = false }) { Text(t("Cancel", "取消")) } })
}
