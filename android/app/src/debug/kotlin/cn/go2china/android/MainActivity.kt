package cn.go2china.android

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.io.IOException
import java.util.Locale
import kotlinx.coroutines.*

val Plum = Color(0xFF642966)
val Ink = Color(0xFF321838)
val Muted = Color(0xFF705F76)
val Tint = Color(0xFFF6EFF8)
val Jade = Color(0xFF146552)
val Hairline = Color(0xFFEDE5EE)
private val palette = lightColorScheme(
    primary = Plum, background = Color.White, surface = Color.White, onSurface = Ink,
    onBackground = Ink, onSurfaceVariant = Muted, outline = Muted, outlineVariant = Hairline,
)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val client = shared ?: Client(LocalStore(noBackupFilesDir,
            if (Locale.getDefault().language == "zh") Language.ZH else Language.EN)).also { shared = it }
        setContent {
            MaterialTheme(colorScheme = palette) {
                Surface(Modifier.fillMaxSize()) {
                    Box(Modifier.safeDrawingPadding().imePadding(), contentAlignment = Alignment.TopCenter) {
                        val session = client.session
                        when {
                            client.failed -> Column(Modifier.padding(24.dp)) {
                                Text("本机数据无法核实，请重新读取。\nCouldn’t verify local data. Reload to check the result.")
                                Button(onClick = { client.reload() }) { Text("重新读取 · Reload") }
                            }
                            session == null -> CircularProgressIndicator(Modifier.padding(40.dp))
                            else -> key(session.account.owner) { Home(session, client) }
                        }
                    }
                }
            }
        }
    }

    private companion object {
        // Only the application-private directory and account state survive an Activity.
        var shared: Client? = null
    }
}

private class Client(private val store: LocalStore) {
    var session by mutableStateOf<Session?>(null)
        private set
    var failed by mutableStateOf(false)
        private set
    var busy by mutableStateOf(false)
        private set
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

    init { reload() }

    fun send(owner: Owner, text: String, language: Language, lose: Boolean) =
        execute { store.send(owner, text, language, lose) }
    fun checkMessage(owner: Owner, id: String) = execute { store.checkMessage(owner, id) }
    fun exercise(step: DemoStep) = execute { store.exercise(step) }
    fun reload() = execute { store.open() }
    fun select(owner: Owner, language: Language) = execute { store.switchTo(owner, language) }
    fun edit(owner: Owner, change: (Account) -> Account) = execute { store.update(owner, change) }

    private fun execute(operation: () -> Session) {
        if (busy) return
        busy = true
        scope.launch {
            try {
                session = withContext(Dispatchers.IO) { operation() }
                failed = false
            } catch (_: IOException) {
                session = null
                failed = true
            } finally {
                busy = false
            }
        }
    }
}

enum class Page(val zh: String, val en: String) {
    Trips("行程", "Trips"), Toolkit("工具箱", "Toolkit"), Me("我的", "Me"), Lio("Lio", "Lio")
}

typealias Edit = ((Account) -> Account) -> Unit

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Home(session: Session, client: Client) {
    val account = session.account
    val owner = account.owner
    val l = session.language
    var page by remember { mutableStateOf(Page.Lio) }
    var draft by remember { mutableStateOf("") }
    val focus = LocalFocusManager.current
    val navigate: (Page) -> Unit = {
        focus.clearFocus()
        page = it
    }
    val typing = page == Page.Lio && WindowInsets.isImeVisible
    val edit: Edit = { client.edit(owner, it) }
    if (session.demo != null) {
        DemoScreen(session.demo, l, client.busy, client::reload, client::exercise)
        return
    }
    BackHandler(page != Page.Lio) { navigate(Page.Lio) }
    Column(Modifier.widthIn(max = 600.dp).fillMaxSize()) {
        if (!typing) Row(Modifier.fillMaxWidth().padding(horizontal = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = { navigate(Page.Me) }) {
                Icon(Icons.Default.Settings, l("账号与设置", "Account settings"), tint = Plum)
            }
            Text(l("离线模拟 · 账号 $owner", "Offline demo · $owner"), Modifier.weight(1f),
                style = MaterialTheme.typography.labelLarge, color = Muted)
            if (page == Page.Lio && account.message == null) {
                var menu by remember { mutableStateOf(false) }
                Box {
                    IconButton(onClick = { menu = true }, enabled = !client.busy) {
                        Icon(Icons.Default.MoreVert, l("消息演练", "Message demo"))
                    }
                    DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                        for (lose in listOf(false, true)) {
                            DropdownMenuItem(text = {
                                Text(if (lose) l("示例提问 · 模拟丢回执", "Sample · lose reply")
                                    else l("发送示例提问", "Send sample question"))
                            }, onClick = {
                                menu = false
                                client.send(owner, l.sampleQuestion(), l, lose)
                            })
                        }
                    }
                }
            }
            TextButton(onClick = { client.select(owner, if (l == Language.ZH) Language.EN else Language.ZH) },
                enabled = !client.busy) { Text(l("English", "中文")) }
        }
        Box(Modifier.weight(1f).fillMaxWidth()) {
            when (page) {
                Page.Lio -> Chat(account, l, draft, { draft = it }, client.busy, typing, edit, navigate, session.missingReceipt,
                    { client.send(owner, it, l, false) }, { client.checkMessage(owner, it) })
                Page.Trips -> Itinerary(account.journey, l, edit, navigate)
                Page.Toolkit -> Toolkit(account.journey, l, edit, navigate)
                Page.Me -> Settings(owner, l, !client.busy, { client.exercise(DemoStep.Open) }) {
                    focus.clearFocus()
                    client.select(if (owner == Owner.A) Owner.B else Owner.A, l)
                }
            }
        }
        if (typing) return@Column
        HorizontalDivider(color = Hairline)
        Row(Modifier.fillMaxWidth().padding(vertical = 5.dp, horizontal = 8.dp),
            verticalAlignment = Alignment.CenterVertically) {
            for (item in Page.entries) {
                val selected = page == item
                val color = if (selected) Plum else Muted
                val tab = Modifier.weight(if (item == Page.Lio) 1.35f else 1f)
                    .clip(RoundedCornerShape(28.dp))
                    .selectable(selected, role = Role.Tab, onClick = { navigate(item) })
                if (item == Page.Lio) {
                    Row(tab.background(if (selected) Plum else Tint).heightIn(min = 50.dp),
                        horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
                        Lion()
                        Spacer(Modifier.width(5.dp))
                        Text("Lio", color = if (selected) Color.White else Plum, style = MaterialTheme.typography.titleMedium)
                    }
                } else {
                    Column(tab.heightIn(min = 52.dp), horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.Center) {
                        Icon(when (item) {
                            Page.Trips -> Icons.Default.Place
                            Page.Toolkit -> Icons.Default.Build
                            else -> Icons.Default.Person
                        }, null, tint = color, modifier = Modifier.size(21.dp))
                        Text(l(item.zh, item.en), fontSize = 12.sp, lineHeight = 17.sp, color = color)
                    }
                }
            }
        }
    }
}

@Composable
fun Lion(size: Int = 34) {
    Box(Modifier.size(size.dp).clip(CircleShape)) {
        Image(painterResource(R.drawable.lio_idle), null, Modifier.fillMaxSize().graphicsLayer {
            scaleX = 1.68f
            scaleY = 1.68f
            translationY = this.size.height * 0.28f
        })
    }
}
