package cn.go2china.android

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.lio.HkLioScreen
import cn.go2china.android.hk.lio.LioWire
import cn.go2china.android.hk.trips.TripFailure
import cn.go2china.android.hk.trips.TripTimeline
import cn.go2china.android.hk.me.HkMeScreen
import cn.go2china.android.hk.tools.HkToolsScreen
import cn.go2china.android.hk.trips.HkTripsScreen
import java.util.Locale

class HongKongActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        protectSession(window)
        setContent {
            val colors = lightColorScheme(
                primary = Color(0xFF642966), secondaryContainer = Color(0xFFF3E4F6),
                surface = Color.White, background = Color.White, onSurface = Color(0xFF321838),
            )
            MaterialTheme(colorScheme = colors) {
                Surface(Modifier.fillMaxSize()) {
                    Box(Modifier.safeDrawingPadding().imePadding(), contentAlignment = Alignment.TopCenter) {
                        var language by rememberSaveable {
                            mutableStateOf(if (Locale.getDefault().language == "zh") "zh" else "en")
                        }
                        SessionHost(language) { language = if (language == "zh") "en" else "zh" }
                    }
                }
            }
        }
    }
}

private enum class Tab(val zh: String, val en: String) {
    Trips("行程", "Trips"), Toolkit("工具箱", "Toolkit"), Me("我的", "Me"), Lio("Lio", "Lio")
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun HkShell(
    client: HkClient?,
    environment: String,
    language: String,
    changeLanguage: () -> Unit,
    signOut: () -> Unit,
    account: @Composable (done: () -> Unit) -> Unit,
) {
    // Never restore a previous session's destination, inputs or account screens.
    key(client) {
        val chinese = language == "zh"
        var tab by remember { mutableStateOf(Tab.Lio) }
        var manage by remember { mutableStateOf(false) }
        val focus = LocalFocusManager.current
        val keyboard = WindowInsets.isImeVisible
        BackHandler(client != null && (manage || tab != Tab.Lio)) {
            if (manage) manage = false else tab = Tab.Lio
        }
        Column(Modifier.widthIn(max = 720.dp).fillMaxSize()) {
            if (!keyboard) {
                Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Text(environment, Modifier.weight(1f), style = MaterialTheme.typography.labelLarge,
                        color = MaterialTheme.colorScheme.primary)
                    if (client != null) TextButton(onClick = { manage = !manage }) {
                        Text(if (manage) (if (chinese) "返回" else "Back") else (if (chinese) "账号" else "Account"))
                    }
                    TextButton(onClick = changeLanguage) { Text(if (chinese) "English" else "中文") }
                }
                HorizontalDivider()
            }
            Box(Modifier.weight(1f).fillMaxWidth()) {
                if (client == null || manage) {
                    account { manage = false }
                } else {
                    when (tab) {
                        Tab.Trips -> HkTripsScreen(client, language) { tripTimeline(client, it) }
                        Tab.Toolkit -> HkToolsScreen(client, language)
                        Tab.Me -> HkMeScreen(client, language) { if (client.isCurrent()) signOut() }
                        Tab.Lio -> HkLioScreen(client, language)
                    }
                }
            }
            if (client != null && !keyboard && !manage) {
                HorizontalDivider()
                NavigationBar(containerColor = Color.White, windowInsets = WindowInsets(0)) {
                    Tab.entries.forEach { page ->
                        NavigationBarItem(
                            selected = page == tab,
                            onClick = { focus.clearFocus(); tab = page },
                            label = { Text(if (chinese) page.zh else page.en) },
                            icon = {
                                Icon(when (page) {
                                    Tab.Trips -> Icons.Default.Place
                                    Tab.Toolkit -> Icons.Default.Build
                                    Tab.Me -> Icons.Default.Person
                                    Tab.Lio -> Icons.Default.Favorite
                                }, null)
                            },
                        )
                    }
                }
            }
        }
    }
}

// Trips chooses a version only after a tap. A failed read never selects an older default chat.
internal fun tripTimeline(client: HkClient, version: Int): TripTimeline {
    require(version == 4 || version == 2)
    val reply = client.execute(LioWire.timeline(version = version))
    if (reply.status != 200) throw TripFailure(reply.status)
    val page = LioWire.decodeTimeline(reply.body, version = version, session = client)
    val completed = page.messages.filter { it.status == "completed" }.map { it.messageId to it.text }
    return TripTimeline(client, version, page.conversationId, completed)
}
