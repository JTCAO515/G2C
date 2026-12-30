package cn.go2china.android.hk.tools

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.*
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.commerce.CustomTabsL1Router
import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.tools.picks.LioPicksSection
import cn.go2china.android.hk.trips.ReminderRouteRejection
import cn.go2china.android.hk.trips.ReminderRouteResult
import cn.go2china.android.hk.trips.resolveSightBookingDeepLink
import cn.go2china.android.shell.*
import java.time.Instant
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

internal enum class Page(val zh: String, val en: String, val hint: String = "", val detail: String = "") {
    Arrival("落地当天要办的事", "Arrival day"),
    TaxiCards("打车常用语", "Taxi phrases"),
    Scan("扫一扫", "Scan"),
    Translate("翻译", "Translate"),
    Ride("打车", "Ride"),
    Transport("交通", "Transport"),
    Roadbook("路书", "Roadbook"),
    Nearby("附近", "Nearby"),
    Payment("支付开通指南", "Payment setup guide", "开通支付宝和微信支付", "Set up Alipay and Weixin Pay"),
    Currency("汇率换算", "Currency Converter", "人民币外币参考换算", "Convert yuan at ECB reference rates"),
    Metro("地铁", "Metro", "各城市可交互线路图", "Interactive line maps by city"),
    Reminders("提醒", "Reminders", "该出发了、免签天数", "Time to leave, visa-free days"),
    Menu("点餐", "Menu Helper", "拍菜单，用中文点菜", "Snap a menu, order in Chinese"),
    Sights("景点预约", "Sight Bookings", "查询预约规则与官方渠道", "Booking rules and official channels"),
    Cards("出示卡", "Show Cards", "常用语和求助，给对方看", "Phrases and help cards in large Chinese"),
    Face("面对面翻译", "Face to Face", "轮流输入，双向翻译", "Take turns in two languages"),
    Essentials("附近便利", "Nearby Essentials", "取款、药房、厕所、寄存", "ATM, pharmacy, toilets, luggage"),
    Help("本地协助", "Local Support", "急救、使领馆和求助卡", "Emergency numbers, embassies, help cards"),
    Hubs("机场车站", "Airports & Stations"),
    Lookup("航班车次", "Flight / Train"),
    Shop("购物", "Shop"),
    Esim("中国 eSIM", "China eSIM", "eUICC 兼容检测与机场实体卡兜底", "eUICC guard & airport physical SIM fallback"),
    ChinaSim("5分钟中国模拟", "China Sim", "5关行前免费生存演练", "5-min survival drill · Free"),
    Request("", "");

    fun title(zh: Boolean) = if (zh) this.zh else en
}

// Routability describes installed screens. Opening one does not grant permission to call a service.
internal val todayRoutes = mapOf(
    TodayTool.Ride to Page.Ride, TodayTool.Metro to Page.Metro, TodayTool.Cards to Page.Cards,
    TodayTool.Face to Page.Face, TodayTool.Translate to Page.Translate, TodayTool.Nearby to Page.Nearby,
    TodayTool.Scan to Page.Scan, TodayTool.Roadbook to Page.Roadbook,
)

internal class Route(
    val page: Page,
    val tool: Tool? = null,
    val initial: Map<Field, String> = emptyMap(),
    val arrivalKey: String? = null,
    val stationName: String? = null,
    val rideChoices: List<RidePoint> = emptyList(),
    val sightId: String? = null,
    val visitDay: String? = null,
) {
    val scroll = ScrollState(0)
    var expandedStep by mutableStateOf<ArrivalStep?>(null)
    var nearbyFilters = initial.filterKeys { it == Field.Category || it == Field.Radius }
}

internal class Toolkit(val client: HkClient, val language: String, val nav: AppNavigation) {
    val zh = language == "zh"
    val wireLanguage: String = cn.go2china.android.i18n.G2CLocale.normalize(language).toLegacyBilingualWire()
    val taxi = mutableStateMapOf<Field, RidePoint>()

    fun selectStop(field: Field, point: RidePoint) {
        if (client.isCurrent()) taxi[field] = point
    }

    fun farePage(tool: Tool, choices: List<RidePoint>) {
        if (client.isCurrent()) path.add(Route(Page.Request, tool, rideChoices = choices))
    }
    val rootScroll = ScrollState(0)
    val path = mutableStateListOf<Route>()
    fun t(zh: String, en: String) = if (this.zh) zh else en
    fun back() { if (path.isNotEmpty()) path.removeAt(path.lastIndex) }
    fun consumeTodayTool() {
        val target = nav.takeTodayTool() ?: return
        if (path.isEmpty()) open(todayRoutes.getValue(target))
    }

    fun open(page: Page) {
        if (client.isCurrent()) path.add(Route(page))
    }
    fun request(tool: Tool, vararg initial: Pair<Field, String>) {
        if (client.isCurrent()) path.add(Route(Page.Request, tool, initial.toMap()))
    }

    fun chooseCentre(search: Route, point: String) {
        if (!client.isCurrent() || search.tool != Tool.TaxiSearch || path.lastOrNull() !== search) return
        val parent = path.getOrNull(path.lastIndex - 1) ?: return
        val location = parent.nearbyFilters + mapOf(Field.Center to point, Field.System to "GCJ-02")
        when (parent.page) {
            Page.Essentials -> {
                back()
                path[path.lastIndex] = Route(Page.Essentials, initial = location)
            }
            Page.Nearby -> path.add(Route(Page.Request, Tool.Nearby, location))
            else -> Unit
        }
    }
}

@Composable
internal fun HkToolsScreen(
    client: HkClient,
    language: String,
    arrival: ToolkitArrival? = null,
    pendingReminderDeepLink: String? = null,
    onConsumeReminderDeepLink: () -> Unit = {},
) {
    val nav = LocalAppNavigation.current
    val appContext = LocalContext.current.applicationContext
    val kit = remember(client, language, nav) { Toolkit(client, language, nav) }
    var deepLinkError by remember(client) { mutableStateOf<String?>(null) }
    LaunchedEffect(kit, nav.tool) {
        val target = nav.tool ?: return@LaunchedEffect
        // The shell routes a saved Roadbook to Trips. Never consume F's pending request.
        if (target == AppDestination.Roadbook) return@LaunchedEffect
        val page = quick.firstOrNull { it.name == target.name } ?: return@LaunchedEffect
        kit.path.clear()
        kit.open(page)
        nav.consumeTool()
    }
    LaunchedEffect(kit, nav.appLinkToolSlug) {
        val slug = nav.appLinkToolSlug ?: return@LaunchedEffect
        nav.consumeAppLinkToolSlug()
        val targetPage = when (slug.trim().lowercase()) {
            "esim", "connectivity" -> Page.Esim
            "sim", "china-sim", "chinasim" -> Page.ChinaSim
            "metro", "metro-guide" -> Page.Metro
            "currency", "fx" -> Page.Currency
            "payment", "payment-guide", "alipay", "wechat" -> Page.Payment
            "menu", "menu-order" -> Page.Menu
            "sights", "tickets", "attraction-booking" -> Page.Sights
            "cards", "show-cards" -> Page.Cards
            "translate", "translation" -> Page.Translate
            "face", "face-to-face" -> Page.Face
            "taxi", "ride" -> Page.Ride
            "transport", "rail", "flights" -> Page.Transport
            "nearby" -> Page.Nearby
            "scan" -> Page.Scan
            "reminders", "visa-free-checker", "visa" -> Page.Reminders
            "help", "emergency", "local-support" -> Page.Help
            else -> null
        }
        if (targetPage != null) {
            kit.path.clear()
            kit.open(targetPage)
        }
    }
    LaunchedEffect(kit, nav.appLinkVenueSlug) {
        val venueSlug = nav.appLinkVenueSlug ?: return@LaunchedEffect
        nav.consumeAppLinkVenueSlug()
        val matched = runCatching {
            CustomTabsL1Router.matchOfficialExclusive(venueId = venueSlug, venueName = venueSlug)
        }.getOrNull()
        kit.path.clear()
        kit.path.add(Route(Page.Sights, sightId = matched?.venueId))
    }
    LaunchedEffect(kit, pendingReminderDeepLink) {
        val raw = pendingReminderDeepLink ?: return@LaunchedEffect
        if (!client.isCurrent() || client.scope.isBlank()) {
            deepLinkError = kit.t(ReminderRouteRejection.SessionInactive.zh, ReminderRouteRejection.SessionInactive.en)
            onConsumeReminderDeepLink()
            return@LaunchedEffect
        }
        val (choices, validSightIds) = withContext(Dispatchers.IO) {
            readAlertChoicesFailClosed(client, appContext.noBackupFilesDir) to loadValidSightIds(appContext.assets)
        }
        if (choices == null) {
            deepLinkError = kit.t(
                "无法核对本机提醒静音设置，未跳转。",
                "Could not verify local alert settings. Navigation refused.",
            )
            onConsumeReminderDeepLink()
            return@LaunchedEffect
        }
        when (val resolved = resolveSightBookingDeepLink(
            rawPayload = raw,
            currentScope = client.scope,
            isCurrent = client::isCurrent,
            mutedKinds = choices.muted,
            dismissedIds = choices.dismissed,
            validSightIds = validSightIds,
            now = Instant.now(),
        )) {
            is ReminderRouteResult.OpenSightBooking -> {
                deepLinkError = null
                kit.path.clear()
                kit.path.add(Route(Page.Sights, sightId = resolved.sightId, visitDay = resolved.visitDay.toString()))
            }
            is ReminderRouteResult.Rejected -> {
                deepLinkError = kit.t(resolved.detailZh, resolved.detailEn)
            }
            is ReminderRouteResult.Navigate -> {
                deepLinkError = kit.t(ReminderRouteRejection.UnsupportedKind.zh, ReminderRouteRejection.UnsupportedKind.en)
            }
        }
        onConsumeReminderDeepLink()
    }
    val checklist = kit.activeChecklist(arrival)
    LaunchedEffect(kit, checklist?.key) {
        kit.path.removeAll { it.page == Page.Arrival && it.arrivalKey != checklist?.key }
    }
    val route = kit.path.lastOrNull()
    key(kit, route) {
        if (route == null) {
            Column(Modifier.fillMaxSize()) {
                deepLinkError?.let { msg ->
                    Text(msg, Modifier.padding(horizontal = 16.dp, vertical = 8.dp), color = MaterialTheme.colorScheme.error)
                }
                kit.Home(checklist)
            }
        } else {
            ImmersivePage()
            BackHandler(onBack = kit::back)
            ToolContent(kit, route, checklist)
        }
    }
}

@Composable
internal fun ToolContent(kit: Toolkit, route: Route, checklist: Checklist? = null) {
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = kit::back) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, kit.t("返回", "Back"))
            }
            val title = route.tool?.let { kit.t(it.zh, it.en) } ?: route.page.title(kit.zh)
            Text(title, Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.titleLarge)
        }
        Column(Modifier.fillMaxSize().verticalScroll(route.scroll).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            with(kit) {
                when (route.page) {
                    Page.Arrival -> if (checklist != null && route.arrivalKey == checklist.key) ArrivalSteps(checklist, route)
                    Page.Metro -> MetroGuide()
                    Page.Face -> FaceToFace()
                    Page.Shop -> ShopNote()
                    Page.Esim -> EsimStorePanel()
                    Page.ChinaSim -> ChinaSimPanel()
                    Page.Request -> ToolPage(route.tool!!, route.initial)
                    Page.Currency -> ToolPage(Tool.Currency)
                    Page.Menu -> ToolPage(Tool.Menu)
                    Page.Essentials -> {
                        Entry(t("按地名选择搜索中心", "Choose a centre by place name"),
                            t("使用打车地点搜索，无需定位", "Use taxi place search without device location")) {
                            request(Tool.TaxiSearch)
                        }
                        ToolPage(Tool.Nearby, mapOf(Field.Category to "atm") + route.initial)
                    }
                    Page.Scan, Page.Translate, Page.Nearby, Page.Transport, Page.Ride,
                    Page.Roadbook, Page.Lookup -> Hub(route.page)
                    Page.Sights -> Guide(route.page, route.sightId, route.visitDay)
                    else -> Guide(route.page)
                }
            }
        }
    }
}

internal val quick = listOf(Page.Scan, Page.Translate, Page.Ride, Page.Transport, Page.Roadbook, Page.Nearby)

@Composable
private fun Toolkit.Home(checklist: Checklist?) {
    val groups = listOf(
        t("支付与换汇", "Money & Payments") to listOf(Page.Payment, Page.Currency),
        t("出行与网络", "Getting around & Connectivity") to listOf(Page.ChinaSim, Page.Metro, Page.Reminders, Page.Esim),
        t("餐饮与体验", "Dining & experiences") to listOf(Page.Menu, Page.Sights),
        t("沟通与出示", "Communication") to listOf(Page.Cards, Page.Face),
        t("帮助与便利", "Help & essentials") to listOf(Page.Essentials, Page.Help),
    )
    Column(Modifier.fillMaxSize().verticalScroll(rootScroll).padding(horizontal = 16.dp, vertical = 18.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)) {
        Text(t("工具箱", "Toolkit"), Modifier.semantics { heading() },
            style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold)
        if (checklist != null) ArrivalBanner(checklist)
        val scale = LocalDensity.current.fontScale
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Section(t("快捷工具", "Quick access"))
            Tiles(quick, when { scale >= 1.65f -> 1; scale >= 1.2f -> 2; else -> 3 }, true)
        }
        LioPicksSection(language)
        for ((title, items) in groups) Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Section(title)
            Tiles(items, if (scale >= 1.45f) 1 else 2, false)
        }
    }
}

@Composable
internal fun Section(label: String) {
    Text(label, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
}

@Composable
internal fun Note(text: String) {
    Text(text, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
private fun Toolkit.Tiles(entries: List<Page>, columns: Int, compact: Boolean) {
    for (row in entries.chunked(columns)) {
        Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            for (page in row) {
                Surface(onClick = { open(page) },
                    modifier = Modifier.weight(1f).fillMaxHeight().heightIn(min = 74.dp),
                    shape = RoundedCornerShape(18.dp), shadowElevation = 1.dp,
                    border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) {
                    if (compact) Column(Modifier.padding(horizontal = 5.dp, vertical = 10.dp),
                        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(6.dp, Alignment.CenterVertically)) {
                        QuickSymbol(page)
                        Text(page.title(zh), textAlign = TextAlign.Center, fontWeight = FontWeight.SemiBold,
                            style = MaterialTheme.typography.labelLarge)
                    } else Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(page.title(zh), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                        Note(t(page.hint, page.detail))
                    }
                }
            }
            repeat(columns - row.size) { Spacer(Modifier.weight(1f)) }
        }
    }
}

@Composable
private fun QuickSymbol(page: Page) {
    val ink = MaterialTheme.colorScheme.primary
    val paper = MaterialTheme.colorScheme.surface
    if (page == Page.Translate) {
        Box(Modifier.height(24.dp).border(1.6.dp, ink, RoundedCornerShape(6.dp)).padding(horizontal = 4.dp),
            contentAlignment = Alignment.Center) {
            Text("文 A", color = ink, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.Bold)
        }
        return
    }
    Canvas(Modifier.size(24.dp)) {
        val stroke = Stroke(1.9f, cap = StrokeCap.Round)
        scale(size.width / 24, pivot = Offset.Zero) {
            fun line(x: Int, y: Int, a: Int, b: Int) = drawLine(ink, Offset(x.toFloat(), y.toFloat()),
                Offset(a.toFloat(), b.toFloat()), 2f, StrokeCap.Round)
            when (page) {
                Page.Scan -> for (x in listOf(2, 22)) for (y in listOf(2, 22)) {
                    line(x, y, if (x < 12) 8 else 16, y)
                    line(x, y, x, if (y < 12) 8 else 16)
                }
                Page.Ride -> {
                    drawRoundRect(ink, Offset(1f, 9f), Size(22f, 10f), CornerRadius(3f))
                    line(4, 9, 6, 4); line(6, 4, 18, 4); line(18, 4, 20, 9)
                    for (x in listOf(5, 19)) {
                        drawCircle(paper, 1.6f, Offset(x.toFloat(), 13f))
                        line(x, 18, x, 20)
                    }
                }
                Page.Transport -> {
                    drawRoundRect(ink, Offset(4f, 2f), Size(16f, 17f), CornerRadius(4f))
                    drawRoundRect(paper, Offset(6f, 5f), Size(12f, 6f), CornerRadius(1f))
                    for (x in listOf(8f, 16f)) drawCircle(paper, 1.4f, Offset(x, 15f))
                    line(8, 18, 5, 22); line(16, 18, 19, 22)
                }
                Page.Roadbook -> {
                    drawRoundRect(ink, Offset(4f, 2f), Size(16f, 20f), CornerRadius(3f), style = stroke)
                    line(5, 17, 19, 17); line(9, 2, 9, 10)
                }
                Page.Nearby -> {
                    drawOval(ink, Offset(2f, 16f), Size(20f, 6f), style = stroke)
                    drawCircle(ink, 7f, Offset(12f, 8f))
                    drawPath(Path().apply { moveTo(6f, 11f); lineTo(12f, 19f); lineTo(18f, 11f); close() }, ink)
                    drawCircle(paper, 2.6f, Offset(12f, 8f))
                }
                else -> Unit
            }
        }
    }
}
