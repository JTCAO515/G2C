package cn.go2china.android

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.graphics.luminance
import androidx.core.view.WindowCompat
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.links.AppLinkDestination
import cn.go2china.android.hk.links.AppLinkRouter
import cn.go2china.android.hk.lio.HkLioScreen
import cn.go2china.android.hk.lio.LioWire
import cn.go2china.android.hk.me.HkMeScreen
import cn.go2china.android.hk.me.walletKey
import cn.go2china.android.hk.tools.picks.PickWishes
import cn.go2china.android.hk.tools.HkToolsScreen
import cn.go2china.android.hk.tools.ToolkitArrival
import cn.go2china.android.hk.tools.Toolkit
import cn.go2china.android.hk.tools.ToolContent
import cn.go2china.android.hk.trips.HkTripsScreen
import cn.go2china.android.hk.trips.ReminderContracts
import cn.go2china.android.hk.trips.ReminderRouteQueue
import cn.go2china.android.hk.trips.ReminderTargetType
import cn.go2china.android.hk.trips.TripFailure
import cn.go2china.android.hk.trips.TripTimeline
import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import cn.go2china.android.shell.*
import com.google.gson.JsonObject

internal val LocalReminderRouteSignal = compositionLocalOf { 0 }
internal val LocalAppLinkDestination = compositionLocalOf<AppLinkDestination?> { null }
internal val LocalConsumeAppLink = compositionLocalOf<() -> Unit> { {} }

class HongKongActivity : ComponentActivity() {
    private var reminderRouteSignal by mutableIntStateOf(0)
    private var pendingAppLink by mutableStateOf<AppLinkDestination?>(null)

    private fun handleIncomingIntent(intent: Intent?) {
        if (intent?.action == ReminderContracts.ACTION_OPEN) {
            val payload = intent.getStringExtra(ReminderContracts.EXTRA_PAYLOAD)
            if (payload != null && ReminderRouteQueue.shared.enqueue(payload)) {
                reminderRouteSignal++
            }
        }
        if (intent?.action == Intent.ACTION_VIEW) {
            val destination = AppLinkRouter.parse(intent.dataString)
            if (destination != null) {
                pendingAppLink = destination
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (savedInstanceState == null) {
            handleIncomingIntent(intent)
        }
        enableEdgeToEdge()
        protectSession(window)
        setContent {
            val preferences = remember { DisplayPreferences(applicationContext) }
            TravelTheme(preferences) {
                val light = MaterialTheme.colorScheme.background.luminance() > .5f
                SideEffect {
                    WindowCompat.getInsetsController(window, window.decorView).apply {
                        isAppearanceLightStatusBars = light
                        isAppearanceLightNavigationBars = light
                    }
                }
                TravelCanvas()
                Box(Modifier.fillMaxSize().safeDrawingPadding().imePadding(), contentAlignment = Alignment.TopCenter) {
                    var showLanguagePicker by remember { mutableStateOf(false) }
                    CompositionLocalProvider(
                        LocalReminderRouteSignal provides reminderRouteSignal,
                        LocalAppLinkDestination provides pendingAppLink,
                        LocalConsumeAppLink provides { pendingAppLink = null },
                    ) {
                        SessionHost(preferences.language) { showLanguagePicker = true }
                    }
                    if (showLanguagePicker) {
                        LanguagePickerDialog(
                            prefs = preferences,
                            locale = G2CLocale.normalize(preferences.language),
                        ) { showLanguagePicker = false }
                    }
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleIncomingIntent(intent)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun HkShell(
    client: HkClient?,
    probeLabel: String?,
    language: String,
    changeLanguage: () -> Unit,
    signOut: () -> Unit,
    catalogId: (JsonObject) -> String? = { null },
    arrivalForTrip: (String) -> ToolkitArrival? = { null },
    extraHeader: @Composable () -> Unit = {},
    accountHelp: (() -> Unit)? = null,
    account: @Composable (done: () -> Unit) -> Unit,
) {
    key(client) {
        val zh = language == "zh"
        val focus = LocalFocusManager.current
        val keyboard = WindowInsets.isImeVisible
        val home = if (client == null) AppDestination.Account else AppDestination.Lio
        var path by remember { mutableStateOf(listOf(home)) }
        var rootKey by remember { mutableIntStateOf(0) }
        val route = path.last()
        fun back() {
            focus.clearFocus()
            path = if (path.size > 1) path.dropLast(1) else listOf(home)
        }
        fun tab(page: AppDestination) {
            focus.clearFocus()
            if (page == route) rootKey++
            path = listOf(page)
        }
        val nav = remember {
            AppNavigation(probeLabel != null) { destination ->
                focus.clearFocus()
                if (destination == AppDestination.Help && path.last() == AppDestination.Account && accountHelp != null) {
                    accountHelp()
                } else if (destination != path.last()) {
                    val index = path.indexOf(destination)
                    path = if (index >= 0) path.take(index + 1) else path + destination
                }
            }
        }
        val journey = remember(client) { client?.let { WishlistContext(it, catalogId) } }
        val preferences = LocalDisplay.current
        var pendingTripDeepLink by remember { mutableStateOf<String?>(null) }
        var pendingToolDeepLink by remember { mutableStateOf<String?>(null) }
        val routeSignal = LocalReminderRouteSignal.current
        val appLink = LocalAppLinkDestination.current
        val consumeAppLink = LocalConsumeAppLink.current
        LaunchedEffect(client) {
            if (!nav.isProbe && client != null) nav.canSendToLio = preferences.allowsAI(client.scope)
        }
        LaunchedEffect(client, appLink) {
            if (client == null || !client.isCurrent() || appLink == null) return@LaunchedEffect
            consumeAppLink()
            focus.clearFocus()
            val locale = G2CLocale.normalize(language)
            when (appLink) {
                is AppLinkDestination.SharedTrip -> {
                    path = listOf(AppDestination.Trips)
                    nav.openSharedTrip(appLink.shareSlug)
                }
                is AppLinkDestination.PlanHandoff -> {
                    path = listOf(AppDestination.Lio)
                    appLink.cityKey?.let { cityKey ->
                        nav.ask(G2CCopy.appLinkPlanPrompt(cityKey, locale))
                    }
                }
                is AppLinkDestination.WalletHandoff -> {
                    if (appLink.section == "esim") {
                        path = listOf(AppDestination.Toolkit)
                        nav.openToolSlug("esim")
                    } else {
                        path = listOf(AppDestination.Me)
                        nav.openWalletSection(appLink.section)
                    }
                }
                AppLinkDestination.ChinaReadyStart -> {
                    path = listOf(AppDestination.Toolkit)
                    nav.openToolSlug("payment")
                }
                AppLinkDestination.ChinaSim -> {
                    path = listOf(AppDestination.Toolkit)
                    nav.openToolSlug("sim")
                }
                is AppLinkDestination.OfficialTicketGuide -> {
                    path = listOf(AppDestination.Toolkit)
                    nav.openVenueGuide(appLink.venueSlug)
                }
                is AppLinkDestination.ToolHandoff -> {
                    path = listOf(AppDestination.Toolkit)
                    nav.openToolSlug(appLink.toolSlug)
                }
            }
        }
        LaunchedEffect(client, routeSignal) {
            if (client == null || !client.isCurrent()) return@LaunchedEffect
            val link = ReminderRouteQueue.shared.peek() ?: return@LaunchedEffect
            val raw = ReminderRouteQueue.shared.consumeRaw() ?: return@LaunchedEffect
            focus.clearFocus()
            when (link.targetType) {
                ReminderTargetType.TripStop -> {
                    pendingTripDeepLink = raw
                    path = listOf(AppDestination.Trips)
                }
                ReminderTargetType.SightBooking -> {
                    pendingToolDeepLink = raw
                    path = listOf(AppDestination.Toolkit)
                }
            }
        }
        val fullScreen = nav.fullScreenCount > 0
        val isTab = route in tabs
        BackHandler(path.size > 1 || route != home) { back() }
        CompositionLocalProvider(LocalAppNavigation provides nav) {
            Column(Modifier.widthIn(max = 720.dp).fillMaxSize()) {
                if (!keyboard && fullScreen && probeLabel != null) {
                    DemoLabel(probeLabel, Modifier.align(Alignment.CenterHorizontally))
                }
                if (!keyboard && !fullScreen) {
                    when {
                        route == AppDestination.Lio || client == null && route == AppDestination.Account ->
                            HomeHeader(zh, probeLabel, client != null, changeLanguage, languageCode = language)
                        !isTab -> PageHeader(route, zh, probeLabel, ::back, languageCode = language)
                        probeLabel != null -> DemoLabel(probeLabel, Modifier.align(Alignment.CenterHorizontally))
                    }
                }
                if (route == AppDestination.Lio && !keyboard && !fullScreen && nav.isProbe) extraHeader()
                Box(Modifier.weight(1f).fillMaxWidth()) {
                    key(route, rootKey) {
                        when (route) {
                            AppDestination.Account -> account { if (client != null) back() }
                            AppDestination.Help -> SupportScreen(zh, nav.isProbe, language = language)
                            AppDestination.Trips -> {
                                HkTripsScreen(
                                    client = checkNotNull(journey),
                                    language = language,
                                    timeline = { tripTimeline(journey, it) },
                                    pendingDeepLink = pendingTripDeepLink,
                                    onConsumeDeepLink = { pendingTripDeepLink = null },
                                )
                                TodayToolHost(checkNotNull(client), language, probeLabel)
                            }
                            AppDestination.Settings, AppDestination.Toolkit -> {
                                PickWishes(checkNotNull(client), checkNotNull(journey).target, ::walletKey) {
                                    if (route == AppDestination.Toolkit) {
                                        // No trusted live source has been integrated. Do not infer arrival from a date.
                                        val target = journey.target
                                        val arrival = remember(client, target) {
                                            if (nav.isProbe) target?.tripId?.let(arrivalForTrip) else null
                                        }
                                        HkToolsScreen(
                                            client = client,
                                            language = language,
                                            arrival = arrival,
                                            pendingReminderDeepLink = pendingToolDeepLink,
                                            onConsumeReminderDeepLink = { pendingToolDeepLink = null },
                                        )
                                    } else SettingsScreen(zh, nav, client, probeLabel)
                                }
                            }
                            AppDestination.Me -> HkMeScreen(checkNotNull(client), language) {
                                if (client.isCurrent()) {
                                    consumeAppLink()
                                    signOut()
                                }
                            }
                            AppDestination.Lio -> {
                                HkLioScreen(checkNotNull(client), language)
                                TodayToolHost(client, language, probeLabel)
                            }
                            else -> error("A tool requires the Toolkit route")
                        }
                    }
                }
                if (isTab && !keyboard && !fullScreen) FloatingTabs(route, zh, ::tab, languageCode = language)
            }
        }
    }
}

// Keep the interrupted screen mounted. SOS owns Back until its window closes.
@Composable
internal fun SupportOverlay(
    zh: Boolean,
    probeLabel: String?,
    language: String = if (zh) "zh" else "en",
    dismiss: () -> Unit,
) {
    Dialog(onDismissRequest = dismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        Surface(Modifier.fillMaxSize()) {
            TravelCanvas()
            Column(Modifier.fillMaxSize().safeDrawingPadding().imePadding()) {
                PageHeader(AppDestination.Help, zh, probeLabel, dismiss, languageCode = language)
                SupportScreen(zh, probe = probeLabel != null, language = language)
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

// Keep the loaded itinerary and scroll position alive while a Today shortcut is open.
// Popping its last page closes the dialog without navigating through Toolkit home.
@Composable
private fun TodayToolHost(client: HkClient, language: String, probeLabel: String?) {
    val nav = LocalAppNavigation.current
    val kit = remember(client, language, nav) { Toolkit(client, language, nav) }
    LaunchedEffect(kit, nav.todayTool) { kit.consumeTodayTool() }
    DisposableEffect(nav) { onDispose { nav.takeTodayTool() } }
    val route = kit.path.lastOrNull() ?: return
    Dialog(onDismissRequest = kit::back,
        properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        Surface(Modifier.fillMaxSize()) {
            Column(Modifier.safeDrawingPadding().imePadding()) {
                if (probeLabel != null) DemoLabel(probeLabel, Modifier.align(Alignment.CenterHorizontally))
                key(route) { ToolContent(kit, route) }
            }
        }
    }
}
