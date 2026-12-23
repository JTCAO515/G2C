package cn.go2china.android.hk.trips.map

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import cn.go2china.android.shell.LocalAppNavigation

@Composable
internal fun TodayTripMap(points: List<TripMapPoint>, day: Int, language: String, onOpen: () -> Unit) =
    TodayTripMap(points, day, language, null, onOpen)

@Composable
internal fun TodayTripMap(
    points: List<TripMapPoint>, day: Int, language: String, nextStopName: String?, onOpen: () -> Unit,
) {
    val stops = remember(points, day) { TripMap(points).inRange(MapRange.Day(day)) }
    val count = stops.count { it.position != null }
    if (count == 0) return
    val zh = language == "zh"
    val description = if (zh) "展开今天的地图，$count 个地点，相对位置示意"
        else "Expand today's map, $count ${if (count == 1) "place" else "places"}, relative positions"
    val next = nextStopName?.takeIf { it.isNotBlank() }
    Surface(onClick = onOpen, modifier = Modifier.fillMaxWidth().height(168.dp)
        .semantics { contentDescription = listOfNotNull(description, next).joinToString(", ") }, shape = RoundedCornerShape(22.dp),
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)) {
        Box(Modifier.clearAndSetSemantics {}) {
            StopPlot(stops, zh, Modifier.fillMaxSize())
            Surface(Modifier.align(Alignment.TopEnd).padding(8.dp), shape = CircleShape, shadowElevation = 2.dp) {
                ExpandIcon(Modifier.padding(12.dp))
            }
            Surface(Modifier.align(Alignment.BottomEnd).padding(8.dp), shape = CircleShape, shadowElevation = 1.dp) {
                val caption = next ?: if (zh) "今天的地图" else "Today's map"
                Text(if (zh) "相对位置示意 · $caption" else "Relative positions · $caption",
                    Modifier.padding(horizontal = 12.dp, vertical = 5.dp), style = MaterialTheme.typography.labelMedium,
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
    }
}

@Composable
internal fun TripMapScreen(
    points: List<TripMapPoint>, language: String, onBack: () -> Unit,
    initialDay: Int? = null, onSelect: (TripMapPoint) -> Unit = {},
) = key(points, initialDay) {
    val map = remember { TripMap(points) }
    val catalog by rememberPublicCatalog()
    val zh = language == "zh"
    val probe = LocalAppNavigation.current.isProbe
    var range by remember { mutableStateOf(map.initial(initialDay)) }
    val stops = remember(range) { map.inRange(range) }
    val missing = stops.count { it.position == null }
    var selectedId by remember { mutableStateOf<String?>(null) }
    val selection = stops.preferred(selectedId)
    var expanded by remember(range) { mutableStateOf(false) }
    var center by remember(range) { mutableStateOf(false) }
    var nearby by remember(range) { mutableStateOf<List<MapStop>?>(null) }
    var help by remember { mutableStateOf(false) }
    fun choose(stop: MapStop, fromList: Boolean) {
        selectedId = stop.point.id
        expanded = false
        center = fromList
        onSelect(stop.point)
    }
    fun back() {
        if (expanded) expanded = false else onBack()
    }

    Dialog(onDismissRequest = ::back, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxSize()) {
            BoxWithConstraints(Modifier.safeDrawingPadding()) {
                val dockLimit = maxHeight * .42f
                Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.surfaceContainerLow)) {
                    Row(Modifier.fillMaxWidth().padding(horizontal = 6.dp, vertical = 4.dp),
                        verticalAlignment = Alignment.CenterVertically) {
                        IconButton(onBack) { Icon(Icons.Default.Close, if (zh) "关闭" else "Close") }
                        Box(Modifier.weight(1f), contentAlignment = Alignment.Center) {
                            RangeMenu(map, range, zh) { next ->
                                selectedId = map.inRange(next).preferred(selection?.point?.id)?.point?.id
                                range = next
                                expanded = false
                                center = false
                            }
                        }
                        IconButton({ help = true }) {
                            Icon(Icons.Default.Info, if (zh) "定位与手动选择" else "Location and manual selection")
                        }
                    }
                    val mode = if (!probe) "" else if (zh) "无网模拟 · " else "Offline demo · "
                    Text(mode + if (zh) "相对位置示意 · 无定位或导航" else "Relative positions · No GPS or directions",
                        Modifier.padding(start = 16.dp, end = 12.dp, bottom = 8.dp),
                        style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    if (selection == null) {
                        Text(if (zh) "这趟行程还没有地点。" else "No stops on this trip yet.", Modifier.padding(20.dp))
                    } else {
                        val hasPins = missing < stops.size
                        if (hasPins) {
                            key(range) {
                                StopPlot(stops, zh, Modifier.fillMaxWidth().weight(1f), selection, center) { members ->
                                    if (members.size == 1) choose(members.single(), false)
                                    else {
                                        center = false
                                        nearby = members
                                    }
                                }
                            }
                        } else {
                            Text(if (zh) "暂无可核实的坐标，请从列表选择地点。" else "No verified coordinates. Select a stop below.",
                                Modifier.padding(horizontal = 16.dp, vertical = 8.dp), style = MaterialTheme.typography.bodyMedium)
                            StopList(stops, selection, zh, Modifier.weight(1f)) { choose(it, true) }
                        }
                        Surface(Modifier.fillMaxWidth().padding(8.dp).heightIn(max = dockLimit),
                            shape = RoundedCornerShape(24.dp), shadowElevation = 6.dp) {
                            Column {
                                if (hasPins) {
                                    val label = if (expanded) {
                                        if (zh) "收起地点列表" else "Hide stops list"
                                    } else if (zh) "展开地点列表" else "Show stops list"
                                    Row(Modifier.fillMaxWidth().clickable(role = Role.Button) {
                                        center = false
                                        expanded = !expanded
                                    }
                                        .heightIn(min = 48.dp).padding(horizontal = 16.dp),
                                        verticalAlignment = Alignment.CenterVertically) {
                                        Icon(Icons.AutoMirrored.Filled.List, null, tint = MaterialTheme.colorScheme.primary)
                                        Text(label, Modifier.padding(start = 8.dp).weight(1f),
                                            style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                                        Icon(if (expanded) Icons.Default.KeyboardArrowDown else Icons.Default.KeyboardArrowUp, null)
                                    }
                                }
                                if (expanded) StopList(stops, selection, zh, Modifier.weight(1f)) { choose(it, true) }
                                else key(selection) {
                                    StopDetails(selection, stops.indexOf(selection) + 1, stops.size, missing, zh, catalog)
                                }
                            }
                        }
                    }
                }
            }
        }
        nearby?.let { members ->
            AlertDialog(
                onDismissRequest = { nearby = null },
                title = { Text(if (zh) "选择地点" else "Choose a stop") },
                text = {
                    StopList(members, selection, zh, Modifier.heightIn(max = 320.dp)) { stop ->
                        nearby = null
                        choose(stop, true)
                    }
                },
                confirmButton = { TextButton({ nearby = null }) { Text(if (zh) "取消" else "Cancel") } },
            )
        }
        if (help) AlertDialog(
            onDismissRequest = { help = false },
            title = { Text(if (zh) "手动查看地点" else "Choose a stop manually") },
            text = { Text(if (zh) "此版本不读取你的位置。点编号或从列表选站。× 表示多个地点，点开可选站。双指缩放，拖动查看其他地点。只有已核实坐标的站点会显示在示意图上。"
                else "This build does not read your location. Tap a number or choose a stop from the list. Tap a × count to choose among grouped stops. Pinch to zoom and drag to pan. Only stops with verified coordinates appear on the diagram.") },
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
private fun RangeMenu(map: TripMap, range: MapRange, zh: Boolean, change: (MapRange) -> Unit) {
    var opened by remember { mutableStateOf(false) }
    Box {
        FilledTonalButton({ opened = true }, modifier = Modifier.heightIn(min = 48.dp)) {
            Text(range.title(zh), Modifier.weight(1f, fill = false), maxLines = 1, overflow = TextOverflow.Ellipsis)
            Icon(Icons.Default.ArrowDropDown, if (zh) "地图范围" else "Map range")
        }
        DropdownMenu(opened, { opened = false }) {
            @Composable fun option(item: MapRange) {
                DropdownMenuItem(text = { Text(item.title(zh)) }, onClick = { opened = false; change(item) },
                    modifier = Modifier.semantics { selected = range == item },
                    trailingIcon = { if (range == item) Icon(Icons.Default.Check, null) })
            }
            option(MapRange.Trip)
            for ((heading, options) in listOf((if (zh) "城市" else "Cities") to map.cities,
                (if (zh) "天数" else "Days") to map.days)) {
                if (options.isEmpty()) continue
                HorizontalDivider()
                Text(heading, Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
                    style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
                options.forEach { option(it) }
            }
        }
    }
}

@Composable
private fun StopList(stops: List<MapStop>, selection: MapStop?, zh: Boolean, modifier: Modifier, choose: (MapStop) -> Unit) {
    val index = stops.indexOfFirst { it == selection }.coerceAtLeast(0)
    val state = rememberLazyListState(index)
    LaunchedEffect(stops, selection) { state.scrollToItem(index) }
    LazyColumn(modifier.fillMaxWidth(), state) {
        items(stops, key = { it.point.id }) { stop ->
            val active = selection == stop
            val p = stop.point
            Row(Modifier.fillMaxWidth().semantics { selected = active }
                .then(if (active) Modifier.background(MaterialTheme.colorScheme.primaryContainer) else Modifier)
                .clickable(role = Role.Button) { choose(stop) }.heightIn(min = 56.dp)
                .padding(horizontal = 12.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                StopNumber(stop, active)
                Column(Modifier.padding(start = 10.dp)) {
                    Text(p.name, style = MaterialTheme.typography.bodyLarge)
                    val status = if (stop.position != null) null else if (zh) "暂无坐标" else "No coordinates"
                    Text(listOfNotNull(MapRange.Day(p.day).title(zh), p.time, status).joinToString(" · "),
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun StopDetails(
    stop: MapStop, index: Int, total: Int, missing: Int, zh: Boolean, catalog: PublicMapSearch.Catalog?,
) {
    val p = stop.point
    Column(Modifier.verticalScroll(rememberScrollState()).padding(start = 16.dp, end = 16.dp, top = 6.dp, bottom = 14.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp)) {
        val counter = if (zh) "第 $index/$total 站" else "STOP $index OF $total"
        Text(listOfNotNull(counter, MapRange.Day(p.day).title(zh), p.time).joinToString(" · "),
            style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
        Row(verticalAlignment = Alignment.CenterVertically) {
            StopNumber(stop, true)
            Text(p.name, Modifier.padding(start = 8.dp), style = MaterialTheme.typography.titleLarge)
        }
        val address = p.address?.takeIf { it.isNotBlank() }
        val search = catalog?.find(stop)
        if (stop.position != null) FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (search != null) MapSearchButton(search, zh)
            if (address != null) {
                var show by remember { mutableStateOf(false) }
                FilledTonalButton({ show = true }, contentPadding = PaddingValues(horizontal = 12.dp)) {
                    Text(if (zh) "出示卡" else "Show card")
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
        if (address != null) Text(address, style = MaterialTheme.typography.bodyMedium)
        if (stop.position != null && search == null) {
            Text(if (zh) "无法核对公开地点，仅限本地查看。" else "Public listing unconfirmed. Local view only.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        val hint = when {
            stop.position == null -> if (zh) "本站暂无坐标" else "No coordinates for this stop"
            missing == 0 -> null
            zh -> "$missing 个地点暂无坐标"
            missing == 1 -> "1 stop without coordinates"
            else -> "$missing stops without coordinates"
        }
        if (hint != null) Text(hint, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
