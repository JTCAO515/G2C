package cn.go2china.android

import android.view.Window
import android.view.WindowManager
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import cn.go2china.android.hk.auth.*

internal fun protectSession(window: Window) {
    window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
}

@Composable
internal fun SessionHost(language: String, changeLanguage: () -> Unit) {
    val session = remember { HkSession() }
    HkSessionExpiry(session)
    HkShell(session.client, if (language == "zh") "香港联调" else "HK integration",
        language, changeLanguage, session::signOut) { done ->
        HkAuthScreen(session, language, onSignedIn = done)
    }
}
