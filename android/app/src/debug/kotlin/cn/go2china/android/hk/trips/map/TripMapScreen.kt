package cn.go2china.android.hk.trips.map

import androidx.activity.ComponentActivity
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import cn.go2china.android.shell.LocalAppNavigation

@Composable
internal fun TodayTripMap(points: List<TripMapPoint>, day: Int, language: String, onOpen: () -> Unit) =
    TodayTripMap(points, day, language, null, onOpen)

@Composable
internal fun TodayTripMap(
    points: List<TripMapPoint>,
    day: Int,
    language: String,
    nextStopName: String?,
    onOpen: () -> Unit,
) {
    val stops = remember(points, day) { TripMap(points).inRange(MapRange.Day(day)) }
    val count = stops.count { it.position != null }
    if (count == 0) return
    val zh = language == "zh"
    val description = if (zh) "展开今天的地图，$count 个地点，地理坐标视图"
    else "Expand today's map, $count ${if (count == 1) "place" else "places"}, coordinate view"
    val next = nextStopName?.takeIf { it.isNotBlank() }
    Surface(
        onClick = onOpen,
        modifier = Modifier
            .fillMaxWidth()
            .height(168.dp)
            .semantics { contentDescription = listOfNotNull(description, next).joinToString(", ") },
        shape = RoundedCornerShape(22.dp),
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
    ) {
        Box(Modifier.clearAndSetSemantics {}) {
            StopPlot(stops, zh, Modifier.fillMaxSize())
            Surface(Modifier.align(Alignment.TopEnd).padding(8.dp), shape = CircleShape, shadowElevation = 2.dp) {
                ExpandIcon(Modifier.padding(12.dp))
            }
            Surface(Modifier.align(Alignment.BottomEnd).padding(8.dp), shape = CircleShape, shadowElevation = 1.dp) {
                val caption = next ?: if (zh) "今天的地图" else "Today's map"
                Text(
                    if (zh) "离线坐标视图 · $caption" else "Offline coord view · $caption",
                    Modifier.padding(horizontal = 12.dp, vertical = 5.dp),
                    style = MaterialTheme.typography.labelMedium,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
    }
}

@Composable
internal fun TripMapScreen(
    points: List<TripMapPoint>,
    language: String,
    onBack: () -> Unit,
    initialDay: Int? = null,
    onSelect: (TripMapPoint) -> Unit = {},
    accountScope: String? = null,
    isSessionCurrent: () -> Boolean = { true },
    consentFeatureEnabled: Boolean = LocationConsentFeature.DEFAULT_ENABLED,
    locationStore: LocationConsentStore? = null,
    locationHostOverride: TripLocationHost? = null,
) = key(points, initialDay, accountScope) {
    val map = remember { TripMap(points) }
    val catalog by rememberPublicCatalog()
    val zh = language == "zh"
    val probe = LocalAppNavigation.current.isProbe
    var range by remember { mutableStateOf(map.initial(initialDay)) }
    val stops = remember(range) { map.inRange(range) }
    val missing = remember(stops) { stops.count { it.position == null } }
    var selectedId by remember { mutableStateOf<String?>(null) }
    val selection = stops.preferred(selectedId)
    var expanded by remember(range) { mutableStateOf(false) }
    var center by remember(range) { mutableStateOf(false) }
    var requestedZoomViewport by remember(range) { mutableStateOf<Viewport?>(null) }
    var nearbyCluster by remember(range) { mutableStateOf<PinCluster?>(null) }
    var help by remember { mutableStateOf(false) }

    // Location state machine (105.1e). `hkProbe` never registers a permission launcher or touches LocationManager.
    var probeScenario by remember { mutableStateOf(ProbeLocationScenario.UnavailableOffline) }
    val probeHost = remember(probe) { if (probe) ProbeTripLocationHost(probeScenario) else null }
    LaunchedEffect(probeHost, probeScenario) {
        probeHost?.scenario = probeScenario
    }

    var locationState by remember { mutableStateOf<TripLocationState>(TripLocationState.NotAsked) }
    var consentPromptVisible by remember { mutableStateOf(false) }
    var consentAllowed by remember { mutableStateOf(false) }
    var withdrawalIssue by remember { mutableStateOf<WithdrawalIssue?>(null) }

    val controller = remember(accountScope, consentFeatureEnabled, locationStore, probe) {
        val initialHost: TripLocationHost = locationHostOverride ?: probeHost ?: ProbeTripLocationHost()
        TripLocationController(
            host = initialHost,
            consentFeatureEnabled = consentFeatureEnabled,
            store = if (probe) null else locationStore,
            accountScope = accountScope,
            isSessionCurrent = isSessionCurrent,
            onStateChanged = { next -> locationState = next },
        )
    }

    if (!probe && locationHostOverride == null) {
        val activity = LocalActivity.current as? ComponentActivity
        var pendingPermResult by remember { mutableStateOf<((Map<String, Boolean>) -> Unit)?>(null) }
        val permLauncher = rememberLauncherForActivityResult(
            ActivityResultContracts.RequestMultiplePermissions()
        ) { results ->
            val cb = pendingPermResult
            pendingPermResult = null
            cb?.invoke(results)
        }
        val androidHost = remember(activity) {
            activity?.let { act ->
                AndroidTripLocationHost(
                    activity = act,
                    launchPermissionRequest = { callback ->
                        pendingPermResult = callback
                        permLauncher.launch(AndroidTripLocationHost.LOCATION_PERMISSIONS)
                    },
                    isProbe = false,
                )
            }
        }
        DisposableEffect(controller, androidHost) {
            if (androidHost != null) controller.attachHost(androidHost)
            onDispose {
                pendingPermResult = null
                controller.cancelPendingForLifecycle()
            }
        }
    } else {
        DisposableEffect(controller, locationHostOverride, probeHost) {
            val active = locationHostOverride ?: probeHost
            if (active != null) controller.attachHost(active)
            onDispose { controller.cancelPendingForLifecycle() }
        }
    }

    fun syncLocationSnapshot() {
        locationState = controller.state
        consentPromptVisible = controller.consentPromptVisible
        consentAllowed = controller.consentAllowed
        withdrawalIssue = controller.withdrawalIssue
    }

    LaunchedEffect(controller) { syncLocationSnapshot() }

    val activityForLifecycle = LocalActivity.current as? ComponentActivity
    DisposableEffect(activityForLifecycle, controller) {
        val lifecycle = activityForLifecycle?.lifecycle
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_PAUSE -> {
                    controller.onHostPaused()
                    syncLocationSnapshot()
                }
                Lifecycle.Event.ON_STOP -> {
                    controller.cancelPendingForLifecycle()
                    syncLocationSnapshot()
                }
                else -> Unit
            }
        }
        lifecycle?.addObserver(observer)
        onDispose { lifecycle?.removeObserver(observer) }
    }

    fun choose(stop: MapStop, fromList: Boolean) {
        selectedId = stop.point.id
        expanded = false
        center = fromList && stop.position != null
        onSelect(stop.point)
    }

    fun back() {
        if (expanded) expanded = false else onBack()
    }

    Dialog(onDismissRequest = ::back, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxSize()) {
            BoxWithConstraints(Modifier.safeDrawingPadding()) {
                val availableHeight = maxHeight
                val compactHeight = availableHeight < 640.dp
                val dockLimit = if (compactHeight) (availableHeight * .52f).coerceAtLeast(200.dp) else availableHeight * .44f
                val containerModifier = if (compactHeight) {
                    Modifier.fillMaxSize()
                        .background(MaterialTheme.colorScheme.surfaceContainerLow)
                        .verticalScroll(rememberScrollState())
                } else {
                    Modifier.fillMaxSize()
                        .background(MaterialTheme.colorScheme.surfaceContainerLow)
                }
                Column(containerModifier) {
                    Row(
                        Modifier.fillMaxWidth()
                            .then(if (compactHeight) Modifier.height(44.dp) else Modifier)
                            .padding(horizontal = 6.dp, vertical = if (compactHeight) 0.dp else 4.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        IconButton(onBack) { Icon(Icons.Default.Close, if (zh) "关闭" else "Close") }
                        Box(Modifier.weight(1f), contentAlignment = Alignment.Center) {
                            RangeMenu(map, range, zh, compact = compactHeight) { next ->
                                selectedId = map.inRange(next).preferred(selection?.point?.id)?.point?.id
                                range = next
                                expanded = false
                                center = false
                                requestedZoomViewport = null
                            }
                        }
                        IconButton({ help = true }) {
                            Icon(Icons.Default.Info, if (zh) "定位与离线底图说明" else "Location and offline map info")
                        }
                    }
                    val mode = if (!probe) "" else if (zh) "无网模拟 · " else "Offline demo · "
                    val subtitle = if (compactHeight) {
                        mode + if (zh) "离线坐标视图（无授权底图）" else "Coord view (no licensed map tiles)"
                    } else {
                        mode + if (zh) "地理坐标视图（离线/无授权底图瓦片）· 直线连线表示行程顺序"
                        else "Geographic coordinate view (offline / no licensed map tiles) · Lines show stop order"
                    }
                    Text(
                        subtitle,
                        Modifier.padding(
                            start = if (compactHeight) 12.dp else 16.dp,
                            end = 12.dp,
                            bottom = if (compactHeight) 2.dp else 6.dp,
                        ),
                        style = if (compactHeight) MaterialTheme.typography.labelSmall else MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = if (compactHeight) 1 else 2,
                        overflow = TextOverflow.Ellipsis,
                    )

                    LocationStatusBanner(
                        state = locationState,
                        consentAllowed = consentAllowed,
                        withdrawalIssue = withdrawalIssue,
                        isProbe = probe,
                        zh = zh,
                        onRetry = {
                            controller.onLocateRequested()
                            syncLocationSnapshot()
                        },
                        onOpenSettings = {
                            controller.openAppSettings()
                        },
                        onWithdraw = {
                            controller.withdrawConsent()
                            syncLocationSnapshot()
                        },
                        probeScenario = probeScenario,
                        onSelectProbeScenario = { next ->
                            probeScenario = next
                            probeHost?.scenario = next
                            controller.cancelPendingForLifecycle()
                            controller.onLocateRequested()
                            syncLocationSnapshot()
                        },
                        modifier = Modifier.padding(
                            horizontal = if (compactHeight) 8.dp else 12.dp,
                            vertical = if (compactHeight) 2.dp else 4.dp,
                        ),
                        compact = compactHeight,
                    )

                    if (selection == null) {
                        Text(
                            if (zh) "这趟行程还没有地点。" else "No stops on this trip yet.",
                            Modifier.padding(20.dp),
                        )
                    } else {
                        val hasPins = missing < stops.size
                        if (hasPins) {
                            key(range) {
                                val mapModifier = if (compactHeight) {
                                    Modifier.fillMaxWidth().height(220.dp).heightIn(min = 220.dp)
                                } else {
                                    Modifier.fillMaxWidth().weight(1f)
                                }
                                StopPlot(
                                    stops = stops,
                                    zh = zh,
                                    modifier = mapModifier,
                                    selected = selection,
                                    centerSelection = center,
                                    requestedZoomViewport = requestedZoomViewport,
                                    onViewportConsumed = { requestedZoomViewport = null },
                                    userLocation = locationState as? TripLocationState.Resolved,
                                    showsUserDot = controller.showsUserDot,
                                    onLocateClick = {
                                        controller.onLocateRequested()
                                        syncLocationSnapshot()
                                    },
                                ) { cluster ->
                                    if (cluster.members.size == 1) {
                                        choose(cluster.members.single(), false)
                                    } else {
                                        center = false
                                        nearbyCluster = cluster
                                    }
                                }
                            }
                        } else {
                            Text(
                                if (zh) "暂无可核实的坐标，请从下方列表选择地点。" else "No verified coordinates. Select a stop below.",
                                Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
                                style = MaterialTheme.typography.bodyMedium,
                            )
                            val fallbackListModifier = if (compactHeight) Modifier.heightIn(max = dockLimit) else Modifier.weight(1f)
                            StopList(stops, selection, zh, fallbackListModifier) { choose(it, true) }
                        }
                        val dockPadding = if (compactHeight) {
                            Modifier.padding(horizontal = 6.dp, vertical = 3.dp)
                        } else {
                            Modifier.padding(8.dp)
                        }
                        val dockHeightModifier = if (compactHeight && !expanded) {
                            Modifier
                        } else {
                            Modifier.heightIn(max = dockLimit)
                        }
                        Surface(
                            Modifier.fillMaxWidth().then(dockPadding).then(dockHeightModifier),
                            shape = RoundedCornerShape(if (compactHeight) 18.dp else 24.dp),
                            shadowElevation = 6.dp,
                        ) {
                            Column {
                                if (hasPins) {
                                    val label = if (expanded) {
                                        if (zh) "收起地点列表" else "Hide stops list"
                                    } else if (zh) "展开地点列表" else "Show stops list"
                                    Row(
                                        Modifier
                                            .fillMaxWidth()
                                            .clickable(role = Role.Button) {
                                                center = false
                                                expanded = !expanded
                                            }
                                            .heightIn(min = if (compactHeight) 34.dp else 48.dp)
                                            .padding(horizontal = if (compactHeight) 12.dp else 16.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Icon(
                                            Icons.AutoMirrored.Filled.List,
                                            null,
                                            modifier = if (compactHeight) Modifier.size(18.dp) else Modifier,
                                            tint = MaterialTheme.colorScheme.primary,
                                        )
                                        Text(
                                            label,
                                            Modifier.padding(start = 8.dp).weight(1f),
                                            style = MaterialTheme.typography.labelLarge,
                                            color = MaterialTheme.colorScheme.primary,
                                        )
                                        if (missing > 0 && !expanded) {
                                            Text(
                                                if (zh) "$missing 站无坐标" else "$missing unplaced",
                                                Modifier.padding(end = 6.dp),
                                                style = MaterialTheme.typography.labelSmall,
                                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                            )
                                        }
                                        Icon(
                                            if (expanded) Icons.Default.KeyboardArrowDown else Icons.Default.KeyboardArrowUp,
                                            null,
                                        )
                                    }
                                }
                                if (expanded) {
                                    val listModifier = if (compactHeight) {
                                        Modifier.heightIn(max = (availableHeight * 0.45f).coerceAtLeast(160.dp))
                                    } else {
                                        Modifier.weight(1f)
                                    }
                                    StopList(stops, selection, zh, listModifier) { choose(it, true) }
                                } else key(selection) {
                                    val currentIndex = stops.indexOf(selection)
                                    StopDetails(
                                        stop = selection,
                                        index = currentIndex + 1,
                                        total = stops.size,
                                        missing = missing,
                                        zh = zh,
                                        catalog = catalog,
                                        isSessionCurrent = isSessionCurrent,
                                        onPrev = if (currentIndex > 0) {
                                            { choose(stops[currentIndex - 1], true) }
                                        } else null,
                                        onNext = if (currentIndex in 0 until stops.lastIndex) {
                                            { choose(stops[currentIndex + 1], true) }
                                        } else null,
                                        onOpenUnplacedList = { expanded = true },
                                        compact = compactHeight,
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }

        if (consentPromptVisible) {
            LocationConsentDialog(
                zh = zh,
                isProbe = probe,
                onAllow = {
                    controller.allowConsentAndLocate()
                    syncLocationSnapshot()
                },
                onDecline = {
                    controller.declineConsent()
                    syncLocationSnapshot()
                },
            )
        }

        nearbyCluster?.let { cluster ->
            AlertDialog(
                onDismissRequest = { nearbyCluster = null },
                title = {
                    Text(
                        if (cluster.isOverlappingExact) {
                            if (zh) "同坐标地点（${cluster.members.size}）" else "Same-coordinate stops (${cluster.members.size})"
                        } else {
                            if (zh) "选择邻近地点（${cluster.members.size}）" else "Choose a nearby stop (${cluster.members.size})"
                        }
                    )
                },
                text = {
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        if (cluster.isOverlappingExact) {
                            Text(
                                if (zh) "这些站点坐标相同（例如同一地点或往返返回），无法再通过缩放拆分，请直接选择站点。"
                                else "These stops share the same coordinates (e.g., a return visit) and cannot split further by zooming. Pick one below.",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        StopList(cluster.members, selection, zh, Modifier.heightIn(max = 280.dp)) { stop ->
                            nearbyCluster = null
                            choose(stop, true)
                        }
                    }
                },
                dismissButton = {
                    if (cluster.canZoomToSplit) {
                        TextButton({
                            nearbyCluster = null
                            requestedZoomViewport = WebMercator.zoomToCluster(cluster, Viewport())
                        }) {
                            Text(if (zh) "放大拆分" else "Zoom to split")
                        }
                    }
                },
                confirmButton = {
                    TextButton({ nearbyCluster = null }) { Text(if (zh) "取消" else "Cancel") }
                },
            )
        }

        if (help) AlertDialog(
            onDismissRequest = { help = false },
            title = { Text(if (zh) "地理坐标视图与定位说明" else "Coordinate view and location") },
            text = {
                Text(
                    if (zh) "本视图使用 Web Mercator（EPSG:3857）经纬度投影绘制已核实的 GCJ-02 站点、经纬度网格与动态比例尺。当前离线构建不含授权商用底图瓦片，直线连线仅表示同日行程顺序，虚线表示中间存在无坐标站点。点击定位前会先征求明确同意；拒绝或不可用时不会伪造位置，且保留当前站点。外部导航前必须显式确认。"
                    else "This view projects verified GCJ-02 stops with Web Mercator (EPSG:3857), a lat/lon graticule, and a live metric scale bar. No licensed commercial map tiles are bundled offline. Straight lines show same-day order only (dashed lines skip unplaced stops). Location always asks consent first; denials never fabricate coordinates or clear your selected stop. External navigation requires explicit confirmation."
                )
            },
            confirmButton = { TextButton({ help = false }) { Text(if (zh) "知道了" else "Got it") } },
        )
    }
}

private fun MapRange.title(zh: Boolean) = when (this) {
    MapRange.Trip -> if (zh) "整趟行程" else "Whole trip"
    is MapRange.City -> name
    is MapRange.Day -> if (zh) "第 $number 天" else "Day $number"
}

@Composable
private fun RangeMenu(
    map: TripMap,
    range: MapRange,
    zh: Boolean,
    compact: Boolean = false,
    change: (MapRange) -> Unit,
) {
    var opened by remember { mutableStateOf(false) }
    Box {
        FilledTonalButton(
            { opened = true },
            modifier = if (compact) Modifier.height(36.dp) else Modifier.heightIn(min = 48.dp),
            contentPadding = if (compact) PaddingValues(horizontal = 12.dp, vertical = 0.dp) else ButtonDefaults.ContentPadding,
        ) {
            Text(range.title(zh), Modifier.weight(1f, fill = false), maxLines = 1, overflow = TextOverflow.Ellipsis)
            Icon(Icons.Default.ArrowDropDown, if (zh) "地图范围" else "Map range")
        }
        DropdownMenu(opened, { opened = false }) {
            @Composable fun option(item: MapRange) {
                DropdownMenuItem(
                    text = { Text(item.title(zh)) },
                    onClick = { opened = false; change(item) },
                    modifier = Modifier.semantics { selected = range == item },
                    trailingIcon = { if (range == item) Icon(Icons.Default.Check, null) },
                )
            }
            option(MapRange.Trip)
            for ((heading, options) in listOf(
                (if (zh) "城市" else "Cities") to map.cities,
                (if (zh) "天数" else "Days") to map.days,
            )) {
                if (options.isEmpty()) continue
                HorizontalDivider()
                Text(
                    heading,
                    Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.primary,
                )
                options.forEach { option(it) }
            }
        }
    }
}

@Composable
private fun StopList(
    stops: List<MapStop>,
    selection: MapStop?,
    zh: Boolean,
    modifier: Modifier,
    choose: (MapStop) -> Unit,
) {
    val placed = remember(stops) { stops.filter { it.position != null } }
    val unplaced = remember(stops) { stops.filter { it.position == null } }
    val orderedRows = remember(placed, unplaced) { placed + unplaced }
    val selectedIndex = orderedRows.indexOfFirst { it == selection }.coerceAtLeast(0)
    val state = rememberLazyListState(selectedIndex)
    LaunchedEffect(orderedRows, selection) {
        if (orderedRows.isNotEmpty()) state.scrollToItem(selectedIndex)
    }

    LazyColumn(modifier.fillMaxWidth(), state) {
        items(placed, key = { "placed-${it.point.id}" }) { stop ->
            StopListRow(stop, selection == stop, zh, choose)
        }
        if (unplaced.isNotEmpty()) {
            item(key = "unplaced-header") {
                HorizontalDivider(Modifier.padding(vertical = 4.dp))
                Text(
                    if (zh) "暂无坐标的地点（${unplaced.size}）" else "Places without coordinates (${unplaced.size})",
                    Modifier.padding(horizontal = 16.dp, vertical = 6.dp),
                    style = MaterialTheme.typography.labelMedium,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            items(unplaced, key = { "unplaced-${it.point.id}" }) { stop ->
                StopListRow(stop, selection == stop, zh, choose)
            }
        }
    }
}

@Composable
private fun StopListRow(
    stop: MapStop,
    active: Boolean,
    zh: Boolean,
    choose: (MapStop) -> Unit,
) {
    val p = stop.point
    Row(
        Modifier
            .fillMaxWidth()
            .semantics { selected = active }
            .then(if (active) Modifier.background(MaterialTheme.colorScheme.primaryContainer) else Modifier)
            .clickable(role = Role.Button) { choose(stop) }
            .heightIn(min = 56.dp)
            .padding(horizontal = 12.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        StopNumber(stop, active)
        Column(Modifier.padding(start = 10.dp).weight(1f)) {
            Text(
                p.name,
                style = MaterialTheme.typography.bodyLarge,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
            val status = if (stop.position != null) null else if (zh) "暂无坐标" else "No coordinates"
            Text(
                listOfNotNull(MapRange.Day(p.day).title(zh), p.city, p.time, status).joinToString(" · "),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun StopDetails(
    stop: MapStop,
    index: Int,
    total: Int,
    missing: Int,
    zh: Boolean,
    catalog: PublicMapSearch.Catalog?,
    isSessionCurrent: () -> Boolean,
    onPrev: (() -> Unit)?,
    onNext: (() -> Unit)?,
    onOpenUnplacedList: () -> Unit,
    compact: Boolean = false,
) {
    val p = stop.point
    val bodyModifier = if (compact) {
        Modifier.padding(start = 10.dp, end = 10.dp, top = 0.dp, bottom = 6.dp)
    } else {
        Modifier.verticalScroll(rememberScrollState()).padding(start = 16.dp, end = 16.dp, top = 4.dp, bottom = 14.dp)
    }
    Column(
        bodyModifier,
        verticalArrangement = Arrangement.spacedBy(if (compact) 2.dp else 4.dp),
    ) {
        Row(
            Modifier.fillMaxWidth().then(if (compact) Modifier.height(26.dp) else Modifier),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            val counter = if (zh) "第 $index/$total 站" else "STOP $index OF $total"
            Text(
                listOfNotNull(counter, MapRange.Day(p.day).title(zh), p.city, p.time).joinToString(" · "),
                modifier = Modifier.weight(1f),
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.primary,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            if (total > 1) {
                TextButton(
                    onClick = { onPrev?.invoke() },
                    enabled = onPrev != null,
                    contentPadding = PaddingValues(horizontal = if (compact) 4.dp else 6.dp, vertical = 0.dp),
                    modifier = (if (compact) Modifier.height(26.dp).widthIn(min = 32.dp) else Modifier)
                        .semantics { contentDescription = if (zh) "上一站" else "Previous stop" },
                ) { Text("‹", style = if (compact) MaterialTheme.typography.titleMedium else MaterialTheme.typography.titleLarge) }
                TextButton(
                    onClick = { onNext?.invoke() },
                    enabled = onNext != null,
                    contentPadding = PaddingValues(horizontal = if (compact) 4.dp else 6.dp, vertical = 0.dp),
                    modifier = (if (compact) Modifier.height(26.dp).widthIn(min = 32.dp) else Modifier)
                        .semantics { contentDescription = if (zh) "下一站" else "Next stop" },
                ) { Text("›", style = if (compact) MaterialTheme.typography.titleMedium else MaterialTheme.typography.titleLarge) }
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            StopNumber(stop, true)
            Text(
                p.name,
                Modifier.padding(start = 8.dp).weight(1f),
                style = if (compact) MaterialTheme.typography.titleMedium else MaterialTheme.typography.titleLarge,
                maxLines = if (compact) 1 else 3,
                overflow = TextOverflow.Ellipsis,
            )
        }
        val address = p.address?.takeIf { it.isNotBlank() }
        val search = catalog?.find(stop)
        if (stop.position != null || address != null) {
            val actionsContent: @Composable () -> Unit = {
                if (stop.position != null) {
                    MapNavigationButton(stop, zh, isSessionCurrent, compact = compact)
                    if (search != null) MapSearchButton(search, zh, compact = compact)
                }
                if (address != null) {
                    var show by remember { mutableStateOf(false) }
                    FilledTonalButton(
                        { show = true },
                        modifier = if (compact) Modifier.height(34.dp) else Modifier,
                        contentPadding = PaddingValues(horizontal = if (compact) 10.dp else 12.dp, vertical = 0.dp),
                    ) {
                        Text(
                            if (zh) "出示卡" else "Show card",
                            style = if (compact) MaterialTheme.typography.labelMedium else LocalTextStyle.current,
                            maxLines = 1,
                        )
                    }
                    if (show) AlertDialog(
                        onDismissRequest = { show = false },
                        title = {
                            val probe = LocalAppNavigation.current.isProbe
                            Text(if (!probe) "请带我到这里" else if (zh) "无网模拟 · 请勿使用" else "Offline demo · Sample only")
                        },
                        text = {
                            Column(Modifier.verticalScroll(rememberScrollState())) {
                                Text(p.name, style = MaterialTheme.typography.headlineMedium)
                                Spacer(Modifier.height(12.dp))
                                Text(address, style = MaterialTheme.typography.titleLarge)
                            }
                        },
                        confirmButton = { TextButton({ show = false }) { Text(if (zh) "关闭" else "Close") } },
                    )
                }
            }
            if (compact) {
                Row(
                    Modifier.fillMaxWidth().padding(top = 2.dp).horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) { actionsContent() }
            } else {
                FlowRow(
                    Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) { actionsContent() }
            }
        }
        if (address != null) Text(address, style = MaterialTheme.typography.bodyMedium)
        if (stop.position != null && search == null) {
            Text(
                if (zh) "未在公开目录核对，外部查找已禁用；仍可使用已核实坐标确认后发起导航。"
                else "Public listing unconfirmed; place search is disabled. You can still confirm navigation using verified coordinates.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        if (stop.position == null) {
            Text(
                if (zh) "本站暂无已核实坐标，无法在地图落点或发起导航。"
                else "No verified coordinates for this stop. Pin and directions are unavailable.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.error,
            )
            if (address == null && missing > 1) {
                TextButton(onOpenUnplacedList, contentPadding = PaddingValues(horizontal = 0.dp, vertical = 2.dp)) {
                    Text(
                        if (zh) "共 $missing 个地点暂无坐标 · 查看清单" else "$missing stops without coordinates · View list",
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
            }
        } else if (missing > 0) {
            TextButton(onOpenUnplacedList, contentPadding = PaddingValues(horizontal = 0.dp, vertical = 2.dp)) {
                Text(
                    when {
                        zh -> "$missing 个地点暂无坐标 · 查看清单"
                        missing == 1 -> "1 stop without coordinates · View list"
                        else -> "$missing stops without coordinates · View list"
                    },
                    style = MaterialTheme.typography.bodySmall,
                )
            }
        }
    }
}
