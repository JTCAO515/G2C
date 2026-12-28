package cn.go2china.android.hk.auth

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Email
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shadow
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.*
import cn.go2china.android.R

internal fun String.copyFor(en: String, zh: String) = if (this == "zh") zh else en
internal val mist = Color.White.copy(.86f)
internal val cinnabar = Color(0xffc0352b)

@Composable
internal fun SignInStage(
    language: String, dense: Boolean, privacy: Boolean, heading: String? = null,
    externalPolicy: Boolean = true,
    content: @Composable ColumnScope.() -> Unit
) {
    BoxWithConstraints(Modifier.fillMaxSize(), contentAlignment = Alignment.TopCenter) {
        LionWall(dense)
        val compact = maxHeight < 540.dp
        val lion = when {
            maxHeight < 360.dp -> 72.dp
            dense -> if (compact) 86.dp else 120.dp
            compact -> 124.dp
            maxHeight < 668.dp -> 160.dp
            else -> 204.dp
        }
        val entrance = remember { Animatable(0f) }
        LaunchedEffect(Unit) { entrance.animateTo(1f, tween(350)) }
        CompositionLocalProvider(LocalContentColor provides Color.White) {
            Column(Modifier.graphicsLayer {
                alpha = entrance.value
                translationY = 24.dp.toPx() * (1f - entrance.value)
            }.widthIn(max = 480.dp).fillMaxWidth().verticalScroll(rememberScrollState())
                .heightIn(min = maxHeight).padding(horizontal = if (maxWidth < 350.dp) 16.dp else 24.dp),
                horizontalAlignment = Alignment.CenterHorizontally) {
                Spacer(Modifier.height(if (compact || dense) 12.dp else 38.dp))
                SignInLion(lion, privacy)
                Spacer(Modifier.height(8.dp))
                val halo = Shadow(Color.Black, blurRadius = 16f)
                if (heading == null) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Go2China", fontWeight = FontWeight.Bold, fontSize = 26.sp,
                            style = MaterialTheme.typography.headlineMedium.copy(shadow = halo))
                        if (cn.go2china.android.BuildConfig.DEBUG) {
                            Spacer(Modifier.width(8.dp))
                            Text("BETA", fontSize = 11.sp, fontWeight = FontWeight.Bold,
                                modifier = Modifier.background(cinnabar, RoundedCornerShape(6.dp)).padding(6.dp, 2.dp))
                        }
                    }
                    Text(language.copyFor("Your local helper in China", "你在中国的本地助手"),
                        style = MaterialTheme.typography.bodyLarge.copy(shadow = halo), textAlign = TextAlign.Center)
                } else {
                    Text(heading, style = MaterialTheme.typography.headlineMedium.copy(shadow = halo),
                        fontWeight = FontWeight.Bold, textAlign = TextAlign.Center)
                }
                Spacer(Modifier.weight(1f).heightIn(min = 20.dp))
                content()
                LegalLinks(language, externalPolicy)
                Spacer(Modifier.height(12.dp))
            }
        }
    }
}

@Composable
internal fun SignInAction(label: String, enabled: Boolean, busy: Boolean = false, action: () -> Unit) {
    Button(onClick = action, enabled = enabled && !busy, modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp),
        shape = RoundedCornerShape(16.dp), colors = ButtonDefaults.buttonColors(
            containerColor = cinnabar, contentColor = Color.White, disabledContainerColor = cinnabar.copy(.56f),
            disabledContentColor = Color.White.copy(.76f))) {
        if (busy) CircularProgressIndicator(Modifier.size(20.dp), color = Color.White, strokeWidth = 2.dp)
        else Text(label, fontSize = 17.sp, fontWeight = FontWeight.SemiBold, textAlign = TextAlign.Center)
    }
}

@Composable
internal fun HkWelcome(language: String, onEmail: () -> Unit, onInvite: () -> Unit) {
    WelcomePage(language, false, null, onEmail, onInvite, externalPolicy = false)
}

@Composable
internal fun WelcomePage(
    language: String, busy: Boolean, notice: String?, onEmail: () -> Unit,
    onInvite: () -> Unit, externalPolicy: Boolean = true,
    showInvite: Boolean = true,
    thirdPartyOptions: List<ProviderAvailability> = emptyList(),
    onProvider: ((ProviderAvailability) -> Unit)? = null,
    onHelp: (() -> Unit)? = null,
) {
    SignInStage(language, dense = false, privacy = false, externalPolicy = externalPolicy) {
        if (notice != null) {
            Text(notice, color = Color.White, modifier = Modifier.fillMaxWidth()
                .background(Color(0xcc352637), RoundedCornerShape(16.dp)).padding(12.dp))
            Spacer(Modifier.height(12.dp))
        }
        Button(onClick = onEmail, enabled = !busy, shape = RoundedCornerShape(16.dp),
            modifier = Modifier.fillMaxWidth().heightIn(min = 54.dp),
            colors = ButtonDefaults.buttonColors(containerColor = cinnabar, contentColor = Color.White,
                disabledContainerColor = cinnabar.copy(.6f))) {
            if (busy) CircularProgressIndicator(Modifier.size(22.dp), color = Color.White, strokeWidth = 2.dp)
            else {
                Icon(Icons.Default.Email, null, Modifier.size(20.dp))
                Spacer(Modifier.width(10.dp))
                Text(language.copyFor("Continue with email", "使用邮箱继续"), fontWeight = FontWeight.SemiBold, fontSize = 17.sp)
            }
        }
        if (thirdPartyOptions.isNotEmpty() && onProvider != null) {
            Spacer(Modifier.height(12.dp))
            ProviderAvailabilityRow(thirdPartyOptions, language, enabled = !busy, onSelect = onProvider)
        }
        if (showInvite) {
            TextButton(onClick = onInvite, enabled = !busy) {
                Text(language.copyFor("Use an invite code  ›", "使用内部测试邀请码  ›"), color = mist)
            }
        }
        if (onHelp != null) {
            TextButton(onClick = onHelp, enabled = !busy) {
                Text(language.copyFor("Need help?", "本地协助"), color = mist, fontSize = 13.sp)
            }
        }
    }
}

@Composable
internal fun ProviderAvailabilityRow(
    options: List<ProviderAvailability>,
    language: String,
    enabled: Boolean,
    onSelect: (ProviderAvailability) -> Unit,
) {
    @OptIn(ExperimentalLayoutApi::class)
    FlowRow(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(10.dp, Alignment.CenterHorizontally),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        for (option in options) {
            OutlinedButton(
                onClick = { onSelect(option) },
                enabled = enabled,
                shape = RoundedCornerShape(14.dp),
                border = BorderStroke(1.dp, Color.White.copy(if (option.available) 0.55f else 0.28f)),
                colors = ButtonDefaults.outlinedButtonColors(
                    containerColor = Color(0x6628202c),
                    contentColor = if (option.available) Color.White else mist,
                ),
            ) {
                val badge = if (option.available) "" else language.copyFor(" · Unavailable", " · 暂不可用")
                Text(option.provider.label(language) + badge, fontSize = 13.sp)
            }
        }
    }
}

@Composable
internal fun ProviderUnavailableDialog(
    availability: ProviderAvailability,
    fallbacks: List<SignInProvider>,
    language: String,
    onFallback: (SignInProvider) -> Unit,
    onHelp: (() -> Unit)? = null,
    onDismiss: () -> Unit,
) {
    fun t(en: String, zh: String) = language.copyFor(en, zh)
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(availability.provider.label(language)) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(availability.reasonCopy(language) ?: t(
                    "This sign-in method isn’t available right now.",
                    "该登录方式当前暂不可用。",
                ))
                for (fallback in fallbacks) {
                    TextButton(onClick = { onDismiss(); onFallback(fallback) }) {
                        Text(t("Use ${fallback.label(language)}", "改用${fallback.label(language)}"))
                    }
                }
                if (onHelp != null) {
                    TextButton(onClick = { onDismiss(); onHelp() }) {
                        Text(t("Open local help", "查看本地协助"))
                    }
                }
            }
        },
        confirmButton = {
            TextButton(onClick = onDismiss) { Text(t("OK", "知道了")) }
        },
    )
}

private enum class Details { TERMS, PRIVACY, PHOTOS }

@Composable
private fun LegalLinks(language: String, externalPolicy: Boolean) {
    var detail by remember { mutableStateOf<Details?>(null) }
    fun label(page: Details) = when (page) {
        Details.TERMS -> language.copyFor("Terms of Service", "服务条款")
        Details.PRIVACY -> language.copyFor("Privacy Policy", "隐私政策")
        Details.PHOTOS -> language.copyFor("Photo credits", "照片来源")
    }
    Text(language.copyFor("By continuing you agree to our", "继续即表示你同意"), color = mist,
        style = MaterialTheme.typography.bodySmall, textAlign = TextAlign.Center)
    @OptIn(ExperimentalLayoutApi::class)
    FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.Center) {
        for (page in Details.entries) {
            TextButton(onClick = { detail = page }, contentPadding = PaddingValues(horizontal = 6.dp)) {
                Text(label(page), color = Color.White, fontWeight = FontWeight.SemiBold, fontSize = 12.sp)
            }
        }
    }
    val page = detail ?: return
    val resources = LocalContext.current.resources
    val uri = LocalUriHandler.current
    val policy = "https://go2china.space/privacy"
    val terms = "https://go2china.space/terms"
    var unable by remember(page) { mutableStateOf(false) }
    AlertDialog(onDismissRequest = { detail = null }, title = { Text(label(page)) }, text = {
        Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            when (page) {
                Details.TERMS -> {
                    if (cn.go2china.android.BuildConfig.DEBUG) {
                        Text(language.copyFor(
                            "Use fictional trip details for this test. Leave out personal information.",
                            "测试期间请使用虚构的旅行信息，别在行程中填写个人信息。"))
                    } else {
                        Text(language.copyFor(
                            "Go2China provides travel planning assistance and localized tools. AI-generated travel suggestions may be inaccurate; verify critical entry rules, schedules, and bookings with official sources.",
                            "Go2China 为你提供中国旅行规划协助与本地实用工具。AI 生成的出行建议仅供参考，重要入境规则、时刻表与预订请以官方渠道核实为准。"))
                        SelectionContainer { Text(terms) }
                    }
                }
                Details.PRIVACY -> {
                    Text(language.copyFor(
                        "Your sign-in goes to Go2China. On the Go2China app, your session is kept encrypted on this device with Android Keystore so you stay signed in across restarts. Signing out removes it from this device.",
                        "登录请求会发送给 Go2China。在 Go2China 正式版中，登录状态会通过 Android Keystore 加密保存在本机以便重启后恢复，退出登录时会将其从本机清除。"))
                    SelectionContainer { Text(policy) }
                    if (unable) Text(language.copyFor("Copy the address into a browser.", "请复制网址到浏览器查看。"))
                }
                Details.PHOTOS -> {
                    Text(language.copyFor("Photos on the sign-in screen, resized and cropped, otherwise unchanged.",
                        "登录页照片，仅缩放和裁切，未做其他修改。"))
                    val credits = remember(resources) {
                        resources.openRawResource(R.raw.tf105c_credits).bufferedReader().use { it.readText() }
                    }
                    SelectionContainer { Text(credits, style = MaterialTheme.typography.bodySmall) }
                }
            }
        }
    }, confirmButton = {
        TextButton(onClick = { detail = null }) { Text(language.copyFor("Close", "关闭")) }
    }, dismissButton = {
        if (page == Details.PRIVACY && externalPolicy) TextButton(onClick = {
            try { uri.openUri(policy) } catch (_: IllegalArgumentException) { unable = true }
        }) { Text(language.copyFor("Open in browser", "在浏览器中打开")) }
    })
}
