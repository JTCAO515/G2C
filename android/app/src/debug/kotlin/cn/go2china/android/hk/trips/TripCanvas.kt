package cn.go2china.android.hk.trips

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import cn.go2china.android.R
import cn.go2china.android.shell.*
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale

internal enum class TripPage(val zh: String, val en: String) {
    Home("行程", "Trips"), Manage("管理出行", "Manage journey"), Library("全部行程", "All trips"),
    Book("离线路书", "Offline roadbook"), Alerts("行程提醒", "Trip reminders")
}

internal enum class Segment(val zh: String, val en: String) {
    Today("此刻", "Now"), Itinerary("全程", "Full Plan"), Map("地图", "Map")
}

internal fun LocalDate.shortDate(zh: Boolean): String =
    format(DateTimeFormatter.ofPattern(if (zh) "M月d日" else "MMM d", if (zh) Locale.CHINA else Locale.ENGLISH))

internal fun TripGuide.caption(zh: Boolean): String {
    val length = if (zh) "${days.size} 天" else if (days.size == 1) "1 day" else "${days.size} days"
    val route = sections.map { it.city.cityName(zh) }.filter(String::isNotBlank).joinToString(" → ")
    return "${route.ifBlank { title }} · $length"
}

@Composable
internal fun TripHeader(
    page: TripPage, zh: Boolean, subtitle: String, busy: Boolean,
    open: (TripPage) -> Unit, refresh: () -> Unit,
) {
    val nav = LocalAppNavigation.current
    val colors = MaterialTheme.colorScheme
    var menu by remember { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        if (page != TripPage.Home) {
            IconButton({ open(TripPage.Home) }) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, if (zh) "返回" else "Back")
            }
        }
        Box(Modifier.weight(1f)) {
            Column(Modifier.fillMaxWidth().clickable(enabled = page == TripPage.Home && !busy,
                role = Role.Button, onClickLabel = if (zh) "行程菜单" else "Trip menu") { menu = true }) {
                Text(if (zh) page.zh else page.en, fontWeight = FontWeight.Bold,
                    style = if (page == TripPage.Home) MaterialTheme.typography.headlineLarge else MaterialTheme.typography.titleLarge)
                if (page == TripPage.Home) Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(subtitle, Modifier.weight(1f, fill = false), maxLines = 1, overflow = TextOverflow.Ellipsis,
                        color = colors.primary, style = MaterialTheme.typography.bodyMedium)
                    Icon(Icons.Default.ArrowDropDown, null, tint = colors.primary)
                }
            }
            DropdownMenu(menu, { menu = false }) {
                TripPage.entries.filter { it != TripPage.Home }.forEach { item ->
                    DropdownMenuItem(text = { Text(if (zh) item.zh else item.en) }, onClick = { menu = false; open(item) })
                }
                DropdownMenuItem(text = { Text(if (zh) "重新读取出行" else "Refresh journey") },
                    onClick = { menu = false; refresh() })
            }
        }
        if (page == TripPage.Home) {
            IconButton(refresh, enabled = !busy) {
                Icon(Icons.Default.Refresh, if (zh) "读取当前出行" else "Read current journey", tint = colors.primary)
            }
        }
        Surface(onClick = { nav.open(AppDestination.Help) }, shape = CircleShape, modifier = Modifier.size(48.dp),
            color = colors.errorContainer.copy(alpha = .55f)) {
            Box(contentAlignment = Alignment.Center) {
                Text("SOS", color = colors.error, fontSize = 13.sp, fontWeight = FontWeight.Bold)
            }
        }
    }
}

@Composable
internal fun TripSwitch(zh: Boolean, active: Segment, busy: Boolean, select: (Segment) -> Unit, language: String = if (zh) "zh" else "en") {
    val colors = MaterialTheme.colorScheme
    val locale = cn.go2china.android.i18n.G2CLocale.normalize(language)
    Row(
        Modifier.padding(horizontal = 16.dp, vertical = 6.dp).fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Row(Modifier.weight(1f).selectableGroup()
            .background(colors.primaryContainer.copy(alpha = .72f), CircleShape)
            .border(1.dp, colors.surface.copy(alpha = .9f), CircleShape).padding(4.dp)) {
            listOf(Segment.Today to TripPlanESegment.NOW, Segment.Itinerary to TripPlanESegment.FULL_PLAN).forEach { (segment, planE) ->
                val selected = segment == active
                Surface(shape = CircleShape, shadowElevation = if (selected) 3.dp else 0.dp,
                    color = if (selected) colors.surface else Color.Transparent,
                    modifier = Modifier.weight(1f)) {
                    Box(Modifier.selectable(selected, enabled = !busy, role = Role.Tab, onClick = { select(segment) })
                        .heightIn(min = 48.dp).padding(horizontal = 2.dp), contentAlignment = Alignment.Center) {
                        Text(planE.title(locale), textAlign = TextAlign.Center,
                            color = if (selected) colors.primary else colors.onSurfaceVariant,
                            fontSize = 14.sp, fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium)
                    }
                }
            }
        }
        Surface(
            onClick = { if (!busy) select(Segment.Map) },
            shape = CircleShape,
            color = colors.surfaceContainer,
            border = BorderStroke(1.dp, colors.outlineVariant),
            modifier = Modifier.heightIn(min = 48.dp),
        ) {
            Box(Modifier.padding(horizontal = 14.dp, vertical = 10.dp), contentAlignment = Alignment.Center) {
                Text(
                    cn.go2china.android.i18n.G2CCopy.tripMapButton(locale),
                    color = colors.primary,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.SemiBold,
                )
            }
        }
    }
}

@Composable
internal fun Paper(content: @Composable ColumnScope.() -> Unit) {
    Surface(shape = RoundedCornerShape(22.dp), modifier = Modifier.fillMaxWidth(),
        color = MaterialTheme.colorScheme.surface, border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
        shadowElevation = 1.dp) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp), content = content)
    }
}

@Composable
internal fun SectionTitle(text: String) {
    Text(text, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
}

@Composable
internal fun Hint(text: String) {
    Text(text, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
internal fun PlumButton(title: String, enabled: Boolean = true, click: () -> Unit) {
    Button(click, enabled = enabled, modifier = Modifier.fillMaxWidth().heightIn(min = 50.dp),
        colors = ButtonDefaults.buttonColors(containerColor = Color(0xff5d3f5a), contentColor = Color.White)) {
        Text(title, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
internal fun TripThumb(label: String, size: Int, asset: Int?) {
    val shape = RoundedCornerShape((size / 4).dp)
    val bounds = Modifier.size(size.dp).clip(shape)
    if (asset == null) {
        Box(bounds.background(MaterialTheme.colorScheme.primaryContainer), contentAlignment = Alignment.Center) {
            Text(label.take(1), fontSize = (size / 3).sp, color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.Bold)
        }
    } else Image(painterResource(asset), null, bounds, contentScale = ContentScale.Crop)
}

internal fun GuideStop.thumbnail(): Int? = when {
    zh == "故宫" || zh == "故宫博物院" || en in setOf("The Palace Museum", "Forbidden City") -> R.drawable.tf105f_beijingpalace
    zh in setOf("天坛", "天坛公园") || en == "Temple of Heaven" -> R.drawable.tf105f_beijingheaven
    zh == "798艺术区" || en == "798 Art District" -> R.drawable.tf105f_beijingart
    zh == "外滩" || en == "The Bund" -> R.drawable.tf105f_shanghaibund
    zh == "豫园" || en == "Yu Garden" -> R.drawable.tf105f_shanghaigarden
    zh == "武康路" || en == "Wukang Road" -> R.drawable.tf105f_shanghaiplane
    zh == "陆家嘴" || en == "Lujiazui" -> R.drawable.tf105f_shanghainight
    zh == "陈家祠" || en == "Chen Clan Ancestral Hall" -> R.drawable.tf105f_guangzhouchen
    zh == "沙面" || en == "Shamian Island" -> R.drawable.tf105f_guangzhoushamian
    zh == "广州塔" || en == "Canton Tower" -> R.drawable.tf105f_guangzhoutower
    else -> null
}

private fun GuideCity.image() = when (city) {
    "北京" -> R.drawable.tf105f_beijing
    "上海" -> R.drawable.tf105f_shanghai
    "广州" -> R.drawable.tf105f_guangzhou
    "杭州" -> R.drawable.tf105f_hangzhou
    "深圳" -> R.drawable.tf105f_shenzhen
    "苏州" -> R.drawable.tf105f_suzhou
    "成都" -> R.drawable.tf105f_chengdu
    "西安" -> R.drawable.tf105f_xian
    else -> null
}

@Composable
internal fun ItineraryCanvas(
    guide: TripGuide, zh: Boolean, focus: ReminderTarget?, today: LocalDate, offline: Boolean,
    hotel: (GuideCity) -> Unit, select: (GuideDay, GuideStop) -> Unit,
    bookedAtSave: Map<Int, String> = emptyMap(),
    marked: Set<String> = emptySet(),
    stamp: ((GuideCity, GuideStop) -> Unit)? = null,
) {
    val highlighted = focus?.day?.number ?: guide.today(today)?.number ?: 1
    val colors = MaterialTheme.colorScheme
    val nav = LocalAppNavigation.current
    guide.sections.forEach { section ->
        key(guide, section.first, focus) {
            var expanded by remember { mutableStateOf(section.days.any { it.number == highlighted }) }
            val city = section.city.cityName(zh).ifBlank { guide.title }
            Paper {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Row(Modifier.weight(1f).clickable(role = Role.Button) { expanded = !expanded }.heightIn(min = 56.dp),
                        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        TripThumb(city, 48, section.image())
                        Text(city, Modifier.weight(1f), fontSize = 19.sp, fontWeight = FontWeight.Bold)
                        Text(if (zh) "${section.days.size} 天" else if (section.days.size == 1) "1 day" else "${section.days.size} days",
                            color = colors.onSurfaceVariant, fontSize = 13.sp)
                        Icon(if (expanded) Icons.Default.KeyboardArrowUp else Icons.Default.KeyboardArrowDown,
                            if (expanded) (if (zh) "收起" else "Collapse") else if (zh) "展开" else "Expand", tint = colors.primary)
                    }
                    if (!offline) IconButton({ nav.ask(if (zh) "在$city，有哪些适合我的地方？" else "What would you recommend for me in $city?") }) {
                        Image(painterResource(R.drawable.tf105_lio_head), if (zh) "问 Lio" else "Ask Lio", Modifier.size(30.dp))
                    }
                }
                if (expanded) {
                    val stay = section.stay
                    val savedName = bookedAtSave[section.first]
                    val title = savedName ?: stay?.name ?: section.suggestion ?: if (zh) "我的酒店" else "My hotel"
                    val caption = section.stayCaption(zh, offline, savedName)
                    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(colors.surfaceContainerLow)
                        .clickable(role = Role.Button) { hotel(section) }.padding(12.dp),
                        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Icon(Icons.Default.Home, null, tint = colors.primary)
                        Column(Modifier.weight(1f)) { Hint(caption); Text(title, fontWeight = FontWeight.Medium) }
                        Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, if (zh) "中文酒店卡" else "Hotel card")
                    }
                    section.days.forEach { day ->
                        var open by remember(day) { mutableStateOf(day === focus?.day || offline) }
                        HorizontalDivider(color = colors.outlineVariant)
                        Row(Modifier.fillMaxWidth()
                            .clickable(role = Role.Button) { open = !open }.heightIn(min = 52.dp),
                            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Column(Modifier.weight(1f)) {
                                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                    Text(if (zh) "第 ${day.number} 天" else "Day ${day.number}", fontWeight = FontWeight.Bold)
                                    if (day.date == today) Text(if (zh) "今天" else "Today", color = colors.tertiary)
                                }
                                if (day.theme.isNotBlank()) Hint(day.theme)
                            }
                            day.date?.let { Hint(it.shortDate(zh)) }
                            Icon(if (open) Icons.Default.KeyboardArrowUp else Icons.Default.KeyboardArrowDown,
                                if (open) (if (zh) "收起" else "Collapse") else if (zh) "展开" else "Expand")
                        }
                        if (open) {
                            if (day.stops.isEmpty()) Hint(if (zh) "当天暂无安排" else "No stops planned")
                            day.stops.forEach { stop ->
                                if (focus?.stop === stop && focus.day === day) {
                                    val anchor = remember { BringIntoViewRequester() }
                                    LaunchedEffect(focus) {
                                        withFrameNanos { }
                                        anchor.bringIntoView()
                                    }
                                    Column(Modifier.fillMaxWidth().bringIntoViewRequester(anchor)
                                        .background(colors.primaryContainer, RoundedCornerShape(14.dp)).padding(10.dp)) {
                                        Text(if (zh) "提醒 · 第 ${day.number} 天" else "Reminder · Day ${day.number}",
                                            color = colors.primary, fontWeight = FontWeight.SemiBold)
                                        StopRow(stop, zh, true) { select(day, stop) }
                                    }
                                } else StopRow(stop, zh, true) { select(day, stop) }
                                val stampKey = section.stampKey(stop)
                                if (stamp != null && stampKey != null && day.date != null &&
                                    guide.end != null && today in day.date..guide.end) {
                                    TextButton({ stamp(section, stop) }, modifier = Modifier.align(Alignment.End)) {
                                        val label = if (stampKey in marked) {
                                            if (zh) "已到访 · 查看到访卡" else "Visited · View stamp"
                                        } else if (zh) "我到过这里 · 盖章" else "I was here · Stamp"
                                        Text(label)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
internal fun StopRow(stop: GuideStop, zh: Boolean, details: Boolean, click: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    val wide = LocalDensity.current.fontScale <= 1.25f
    Row(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = click).heightIn(min = 54.dp)
        .padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Box(Modifier.size(9.dp).background(colors.primaryContainer, CircleShape).border(1.dp, colors.primary, CircleShape))
        if (wide) Text(stop.time ?: "—", Modifier.widthIn(min = 46.dp), fontWeight = FontWeight.SemiBold)
        Column(Modifier.weight(1f)) {
            if (!wide) Hint(stop.time ?: "—")
            Text(stop.name(zh), fontWeight = FontWeight.Medium)
            if (details) {
                if (!zh && stop.zh != stop.en) Hint(stop.zh)
                stop.address?.let { Hint(it) }
                stop.note?.let { Hint(it) }
                stop.tip?.takeIf { it != stop.note }?.let { Hint(it) }
            }
            if (stop.point == null) Text(if (zh) "地点未核实" else "Unverified place",
                fontSize = 12.sp, color = colors.onSurfaceVariant)
        }
        stop.thumbnail()?.let { TripThumb(stop.name(zh), 44, it) }
    }
}

internal fun GuideCity.stayCaption(zh: Boolean, offline: Boolean, savedName: String?): String = when {
    offline && savedName != null -> if (zh) "保存时本人标记已订" else "Marked booked by you when saved"
    offline && suggestion != null -> if (zh) "住宿建议 · 离线副本不含预订状态" else "Suggested stay · No booking status in this copy"
    offline -> if (zh) "离线副本不含预订状态" else "No booking status in this copy"
    stay?.booked == true -> if (zh) "住宿 · 本人标记已订" else "Stay · Marked booked by you"
    stay != null -> if (zh) "住宿 · 预订状态未知" else "Stay · Booking status unknown"
    suggestion != null -> if (zh) "住宿建议 · 预订状态未知" else "Suggested stay · Booking status unknown"
    else -> if (zh) "住宿 · 设置或出示" else "Stay · Set or show"
}
