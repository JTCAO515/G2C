package cn.go2china.android.hk.auth

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@Composable
internal fun HkAuthScreen(session: HkSession, language: String, onSignedIn: () -> Unit) {
    fun label(en: String, zh: String) = if (language == "zh") zh else en
    val scope = rememberCoroutineScope()
    val client = session.client
    var busy by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<AuthResult?>(null) }
    val login = remember(session, client) { if (client == null) session.begin() else null }
    DisposableEffect(login) { onDispose { login?.close() } }

    fun run(action: () -> AuthResult) {
        if (busy) return
        busy = true
        result = null
        scope.launch {
            try {
                val outcome = withContext(Dispatchers.IO) { action() }
                result = outcome
                if (outcome == AuthResult.SIGNED_IN && session.client != null) onSignedIn()
            } finally {
                busy = false
            }
        }
    }

    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        Text(label("Go2China account", "Go2China 账号"), style = MaterialTheme.typography.headlineSmall)
        Text(label("Sign-in lasts only while the app keeps this session in memory.", "登录状态仅保存在内存中，应用进程结束后需重新登录。"))
        if (client != null) {
            session.expires?.let {
                val date = it.atZone(ZoneId.systemDefault()).format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm"))
                Text(label("Expires $date (local time)", "到期时间 $date（本地时间）"))
            }
            Button(onClick = { run { session.renew(client) } }, enabled = !busy) {
                Text(label("Renew session", "续期"))
            }
            OutlinedButton(onClick = { session.signOut(); result = null }) {
                Text(label("Sign out on this device", "退出本机登录"))
            }
        } else if (login != null) {
            var email by remember { mutableStateOf("") }
            var password by remember { mutableStateOf("") }
            var code by remember { mutableStateOf("") }
            val pending = login.pending
            val methods = login.methods
            var invitation by remember { mutableStateOf(false) }
            Text(label("Use fictional trip details and leave out personal information. By signing in you agree to the demo terms and privacy policy.",
                "请使用虚构行程，勿在行程中填写个人信息。登录即表示同意演示条款和隐私政策。"))
            androidx.compose.foundation.text.selection.SelectionContainer {
                Text("https://go2china.space/privacy", style = MaterialTheme.typography.bodySmall)
            }
            if (invitation) {
                var inviteCode by remember { mutableStateOf("") }
                SecretInput(inviteCode, label("Invitation code", "邀请码"), !busy) { inviteCode = it }
                Button(onClick = {
                    val raw = inviteCode
                    inviteCode = ""
                    run { login.invite(raw, consent = true) }
                }, enabled = !busy && inviteCode.isNotEmpty()) {
                    Text(label("Agree and use my invitation", "同意并使用我的邀请码登录"))
                }
            } else if (pending == null && methods.isEmpty()) {
                Button(onClick = { run(login::discover) }, enabled = !busy) {
                    Text(label("Check sign-in options", "查看可用登录方式"))
                }
            } else if (pending == null) {
                if ("email" in methods || "password" in methods) {
                    OutlinedTextField(email, { email = it }, Modifier.fillMaxWidth(), enabled = !busy,
                        label = { Text(label("Email", "邮箱")) }, singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email))
                }
                if ("password" in methods) {
                    SecretInput(password, label("Password", "密码"), !busy) { password = it }
                    Button(onClick = {
                        val raw = password
                        password = ""
                        run { login.password(email, raw) }
                    }, enabled = !busy && email.isNotBlank() && password.isNotEmpty()) {
                        Text(label("Sign in with password", "密码登录"))
                    }
                }
                if ("email" in methods) {
                    OutlinedButton(onClick = {
                        password = ""
                        run { login.challenge(email, language, false) }
                    }, enabled = !busy && email.isNotBlank()) { Text(label("Email a sign-in code", "获取邮箱登录验证码")) }
                }
                if ("password" in methods) {
                    TextButton(onClick = {
                        password = ""
                        run { login.challenge(email, language, true) }
                    }, enabled = !busy && email.isNotBlank()) {
                        Text(label("Send code to register or reset password", "发送验证码，注册或重设密码"))
                    }
                }
                val names = methods.filter { it in providers }.joinToString(" / ") { it.replaceFirstChar(Char::uppercase) }
                if (names.isNotEmpty()) Text(label("$names sign-in is unavailable in this Android build.", "此 Android 版本暂不支持 $names 登录。"))
            } else {
                val setup = pending.mode == "password-setup"
                Text(if (pending.mode == "link") label("Confirm to link this sign-in method to your account.", "确认后将关联此登录方式。")
                    else label("If eligible, check $email for a six-digit code. It expires in 10 minutes.", "符合条件时，$email 会收到六位验证码，10 分钟内有效。"))
                SecretInput(code, label("Six-digit code", "六位验证码"), !busy, KeyboardType.NumberPassword) {
                    if (it.length <= 6 && it.all { digit -> digit in '0'..'9' }) code = it
                }
                if (setup) {
                    SecretInput(password, label("New password", "新密码"), !busy) { password = it }
                    Text(label("Use 8–128 characters. Setting a password signs out other devices.", "请设置 8 至 128 个字符。设置后，其他设备会退出登录。"))
                }
                Button(onClick = {
                    val digits = code
                    val secret = password.takeIf { setup }
                    code = ""
                    password = ""
                    run { login.confirm(digits, secret) }
                }, enabled = !busy && code.length == 6 && (!setup || password.isNotEmpty())) {
                    Text(when (pending.mode) {
                        "password-setup" -> label("Set password and sign in", "设置密码并登录")
                        "link" -> label("Link and sign in", "确认关联并登录")
                        else -> label("Sign in", "登录")
                    })
                }
                TextButton(onClick = { code = ""; password = ""; run(login::discover) }, enabled = !busy) {
                    Text(label("Change sign-in method", "更换登录方式"))
                }
            }
            if (pending == null) {
                TextButton(onClick = {
                    email = ""
                    password = ""
                    result = null
                    invitation = !invitation
                }, enabled = !busy) {
                    Text(if (invitation) label("Back to sign-in", "返回登录") else label("Use an invitation code", "使用邀请码"))
                }
            }
        }
        if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
        val notice = when (result) {
            AuthResult.INPUT -> label("Check the email, password or code format.", "请检查邮箱、密码、验证码或邀请码格式。")
            AuthResult.INVITE_DENIED -> label("Invitation unavailable.", "邀请码不可用。")
            AuthResult.DENIED -> label("Sign-in failed. Check your details or request a new code.", "登录失败。请检查输入或重新获取验证码。")
            AuthResult.CLOSED -> label("Registration is currently closed.", "暂未开放注册。")
            AuthResult.UNAVAILABLE -> label("Sign-in service unavailable.", "登录服务暂不可用。")
            AuthResult.OFF -> label("No sign-in methods available.", "暂无可用的登录方式。")
            AuthResult.THROTTLED -> label("Too many attempts. Please wait.", "尝试次数过多，请稍后再试。")
            AuthResult.UNKNOWN -> label("Result unknown. Nothing was resent. If resetting a password, try signing in with the new one.",
                "结果未确认，未自动重发。如果刚才重设了密码，请尝试用新密码登录。")
            AuthResult.EXPIRED -> label("Session or code expired. Start again.", "登录或验证码已失效，请重新开始。")
            AuthResult.LENGTH -> label("Use 8–128 characters without control characters.", "请使用 8 至 128 个字符，不能包含控制字符。")
            AuthResult.COMMON -> label("Choose a less common password.", "请换一个不常用的密码。")
            AuthResult.EMAIL -> label("Your password must differ from your email.", "密码不能与邮箱相同。")
            AuthResult.TOO_EARLY -> label("Renew in the final 24 hours.", "可在到期前 24 小时内续期。")
            AuthResult.UNCHANGED -> label("The server did not extend your session. Check the expiry above.", "服务器未延长会话，请查看上方到期时间。")
            AuthResult.RENEWED -> label("Session renewed.", "已续期。")
            AuthResult.BUSY -> label("An earlier request is still pending.", "上一项请求仍在处理中。")
            else -> null
        }
        if (notice != null) Text(notice)
    }
}

@Composable
private fun SecretInput(
    value: String, label: String, enabled: Boolean,
    type: KeyboardType = KeyboardType.Password, change: (String) -> Unit
) {
    OutlinedTextField(value, change, Modifier.fillMaxWidth(), enabled = enabled, singleLine = true,
        label = { Text(label) }, visualTransformation = PasswordVisualTransformation(),
        keyboardOptions = KeyboardOptions(keyboardType = type, autoCorrectEnabled = false))
}
