package cn.go2china.android.hk.tools

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import androidx.core.content.ContextCompat
import androidx.activity.ComponentActivity
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import cn.go2china.android.shell.AppDestination
import kotlinx.coroutines.delay
import java.time.Duration
import java.time.Instant
import java.time.ZoneId

/** Local UI preferences can never establish an arrival. Only a current shell projection can. */
internal class Checklist(
    val key: String,
    private val records: () -> String,
    private val persist: (String) -> Unit,
    val current: () -> Boolean,
) {
    var marks by mutableStateOf(ArrivalMarks.load(key, records()))
        private set
    private var expanded by mutableStateOf(false)
    val collapsed get() = marks.dismissed && !expanded

    private fun save(next: ArrivalMarks) {
        persist(next.stored(key, records()))
        marks = next
    }

    fun toggle(step: ArrivalStep) { if (current()) save(marks.toggle(step)) }
    fun dismiss() {
        if (!current()) return
        expanded = false
        save(marks.dismiss())
    }
    fun restore() { if (current()) expanded = true }
}

@Composable
internal fun Toolkit.activeChecklist(source: ToolkitArrival?): Checklist? {
    val latest by rememberUpdatedState(source)
    if (source == null) return null
    val context = LocalContext.current
    val lifecycle = (LocalActivity.current as ComponentActivity).lifecycle
    var tick by remember(source) { mutableStateOf(Instant.now()) }
    var zone by remember(source) { mutableStateOf(ZoneId.systemDefault()) }
    DisposableEffect(source, lifecycle, context) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) {
                tick = Instant.now()
                zone = ZoneId.systemDefault()
            }
        }
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(ctx: Context?, intent: Intent?) {
                tick = Instant.now()
                zone = ZoneId.systemDefault()
            }
        }
        val filter = IntentFilter().apply {
            addAction(Intent.ACTION_TIME_CHANGED)
            addAction(Intent.ACTION_TIMEZONE_CHANGED)
            addAction(Intent.ACTION_DATE_CHANGED)
        }
        lifecycle.addObserver(observer)
        ContextCompat.registerReceiver(context, receiver, filter, ContextCompat.RECEIVER_NOT_EXPORTED)
        onDispose {
            lifecycle.removeObserver(observer)
            runCatching { context.unregisterReceiver(receiver) }
        }
    }
    // Like 105's per-minute timeline, with an earlier wake for expiry, timezone switch or local midnight.
    val until = source.validUntil(client, nav.isProbe, tick, zone) ?: return null
    LaunchedEffect(source, tick, zone) {
        delay(Duration.between(Instant.now(), until).toMillis().coerceIn(1L, 60_000L))
        tick = Instant.now()
        zone = ZoneId.systemDefault()
    }
    return remember(source.dayKey, client) {
        val preferences = context.getSharedPreferences("toolkit-arrival-${source.accountKey}", Context.MODE_PRIVATE)
        Checklist(source.dayKey,
            records = { (preferences.all["marks"] as? String).orEmpty() },
            persist = { preferences.edit().putString("marks", it).apply() },
        ) {
            val active = latest
            active != null && active.dayKey == source.dayKey &&
                active.validUntil(client, nav.isProbe, Instant.now(), ZoneId.systemDefault()) != null
        }
    }
}

@Composable
internal fun Toolkit.ArrivalBanner(list: Checklist) {
    val count = list.marks.count
    val total = ArrivalStep.entries.size
    if (list.collapsed) {
        OutlinedButton(onClick = list::restore, modifier = Modifier.heightIn(min = 48.dp)) {
            Text(t("展开落地清单（$count/$total）", "Show arrival checklist ($count/$total)"))
        }
    } else {
        Surface(shape = RoundedCornerShape(20.dp), color = MaterialTheme.colorScheme.primaryContainer) {
            Row(Modifier.fillMaxWidth().padding(6.dp), verticalAlignment = Alignment.CenterVertically) {
                Surface(onClick = { if (list.current()) path.add(Route(Page.Arrival, arrivalKey = list.key)) },
                    color = MaterialTheme.colorScheme.primaryContainer, shape = RoundedCornerShape(16.dp),
                    modifier = Modifier.weight(1f)) {
                    Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(Page.Arrival.title(zh), fontWeight = FontWeight.Bold)
                        Note(t("已完成 $count/$total · 点开继续", "$count of $total done · Tap to continue"))
                        LinearProgressIndicator(progress = { count.toFloat() / total },
                            modifier = Modifier.fillMaxWidth(), trackColor = MaterialTheme.colorScheme.surface)
                    }
                }
                IconButton(onClick = list::dismiss) {
                    Icon(Icons.Default.Close, t("收起落地横条", "Dismiss arrival banner"))
                }
            }
        }
    }
}

@Composable
internal fun Toolkit.ArrivalSteps(list: Checklist, route: Route) {
    val count = list.marks.count
    val total = ArrivalStep.entries.size
    Text(t("已完成 $count/$total", "$count of $total done"), style = MaterialTheme.typography.titleMedium)
    for (step in ArrivalStep.entries) {
        val description = when (step) {
            ArrivalStep.Entry -> t("核对入境要求与官方入境卡", "Check entry requirements and the official arrival card")
            ArrivalStep.Pay -> t("支付宝、微信绑定境外卡", "Link your card to Alipay or Weixin Pay")
            ArrivalStep.Internet -> t("漫游、eSIM 或当地 SIM 卡", "Roaming, eSIM or a local SIM")
            ArrivalStep.Transfer -> t("接机、出租车、大巴或地铁", "Pickup, taxi, bus or metro")
            ArrivalStep.Taxi -> t("出示酒店地址或使用滴滴", "Show a hotel address or use DiDi")
            ArrivalStep.Emergency -> t("应急电话、使领馆和求助卡", "Emergency numbers, embassies and help cards")
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Checkbox(list.marks.checked(step), onCheckedChange = { list.toggle(step) },
                modifier = Modifier.semantics { contentDescription = t(step.zh, step.en) })
            Column(Modifier.weight(1f)) {
                Entry(t(step.zh, step.en), description) {
                    if (list.current()) when (step) {
                        ArrivalStep.Pay -> open(Page.Payment)
                        ArrivalStep.Emergency -> open(Page.Help)
                        else -> route.expandedStep = if (route.expandedStep == step) null else step
                    }
                }
            }
        }
        if (route.expandedStep == step) Column(Modifier.padding(start = 16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            when (step) {
                ArrivalStep.Entry -> {
                    Note(t("请向国家移民管理局核对适用的入境政策和填卡要求。这里不判断签证或免签资格。",
                        "Check the National Immigration Administration’s guidance for your trip. This checklist cannot determine visa eligibility."))
                    LinkButton(Link(t("官方入境卡", "Official arrival card"), "https://s.nia.gov.cn/ArrivalCardFillingPC/"))
                }
                ArrivalStep.Internet -> {
                    Note(t("漫游 · 向运营商确认中国漫游资费，保留原号码接收银行验证码。",
                        "Roaming · Check China rates with your carrier and keep your home number available for bank texts."))
                    Note(t("旅行 eSIM · 确认手机支持 eSIM 且未锁网，使用 Wi-Fi 安装。",
                        "Travel eSIM · Check your phone supports eSIM and is unlocked. Install using Wi-Fi."))
                    Note(t("本地 SIM 卡 · 带护照前往运营商营业厅办理。",
                        "Local SIM · Bring your passport to a carrier shop."))
                }
                ArrivalStep.Transfer -> {
                    Note(t("已订接机请核对碰面地点和等候时间。乘车请按机场指示前往上车点，乘大巴或地铁前请确认末班时间。",
                        "Confirm your pickup point and waiting time. Follow airport signs to the taxi queue or check the last bus or metro before leaving."))
                    Entry(t("机场车站", "Airports & Stations")) { open(Page.Hubs) }
                    Entry(t("地铁线路图", "Metro maps")) { open(Page.Metro) }
                    Entry(t("打车", "Ride")) { open(Page.Ride) }
                }
                ArrivalStep.Taxi -> {
                    Entry(t("本人路书与住宿", "My roadbook and stay"), t("请先确认入住地址", "Verify the hotel address first")) {
                        if (list.current()) nav.open(AppDestination.Roadbook)
                    }
                    Entry(t("打车去酒店", "Ride to your hotel")) { open(Page.Ride) }
                    Entry(t("给司机看中文", "Show taxi phrases")) { open(Page.TaxiCards) }
                }
                ArrivalStep.Pay, ArrivalStep.Emergency -> Unit
            }
        }
    }
}
