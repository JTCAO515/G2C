package cn.go2china.android

import android.view.Window
import android.view.WindowManager
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.remember
import androidx.compose.runtime.mutableStateOf
import java.util.concurrent.atomic.AtomicBoolean
import cn.go2china.android.hk.auth.*
import cn.go2china.android.shell.AppDestination
import cn.go2china.android.shell.AppNavigation
import cn.go2china.android.shell.LocalAppNavigation

internal fun protectSession(window: Window) {
    window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
}

private val introShown = AtomicBoolean(false)

@Composable
internal fun SessionHost(language: String, changeLanguage: () -> Unit) {
    val session = rememberHkSession()
    HkSessionExpiry(session)
    val intro = remember { mutableStateOf(!introShown.getAndSet(true) && session.client == null) }
    if (intro.value) {
        WelcomeIntro(language == "zh") { intro.value = false }
        return
    }
    val help = remember { mutableStateOf(false) }
    val navigation = remember { AppNavigation { if (it == AppDestination.Help) help.value = true } }
    HkWakeGate(session, language, header = {
        CompositionLocalProvider(LocalAppNavigation provides navigation) {
            HomeHeader(language == "zh", null, false, changeLanguage)
        }
    }) {
        HkShell(session.client, null, language, changeLanguage, session::signOut) { done ->
            HkAuthScreen(session, language, onSignedIn = done)
        }
    }
    if (help.value) SupportOverlay(language == "zh", null) { help.value = false }
}
