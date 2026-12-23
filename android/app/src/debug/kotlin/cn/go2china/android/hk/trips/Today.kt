package cn.go2china.android.hk.trips

import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import cn.go2china.android.R
import cn.go2china.android.hk.trips.map.*
import cn.go2china.android.hk.tools.todayRoutes
import cn.go2china.android.shell.*
import java.time.LocalDateTime
import java.time.temporal.ChronoUnit

internal fun TripGuide.mapPoints(zh: Boolean) = sections.flatMap { section ->
    section.days.flatMap { day ->
        day.stops.map { stop ->
            val coordinates = stop.point?.let { TripMapCoordinate(it.lon, it.lat, "GCJ-02") }
            TripMapPoint(stop.id, stop.name(zh), day.number, section.city.cityName(zh).ifBlank { null },
                stop.time, coordinates, stop.address)
        }
    }
}

@Composable
internal fun Today(
    guide: TripGuide, now: LocalDateTime, language: String, points: List<TripMapPoint>,
    onMap: (Int) -> Unit, onHotel: (GuideCity) -> Unit, onStop: (GuideDay, GuideStop) -> Unit,
    itinerary: () -> Unit, alerts: () -> Unit, book: () -> Unit, show: (GuideStop) -> Unit, recap: () -> Unit,
) {
    val zh = language == "zh"
    val day = guide.today(now.toLocalDate())
    val arrival = day?.number == 1
    val remaining = if (arrival) emptyList() else guide.upcoming(now)
    val next = remaining.firstOrNull()
    val city = guide.sections.first { day == null || day in it.days }
    if (day != null) {
        TodayTripMap(points, day.number, language, next?.name(zh)) { onMap(day.number) }
    }
    if (next != null && day != null) {
        Paper {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                TripThumb(next.name(zh), if (LocalDensity.current.fontScale > 1.2f) 56 else 80, next.thumbnail())
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    val clock = next.time ?: if (zh) "时间待定" else "Time TBD"
                    Text((if (zh) "下一站" else "UP NEXT") + " · $clock", fontSize = 12.sp,
                        fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.primary)
                    Text(next.name(zh), fontSize = 21.sp, fontWeight = FontWeight.Bold)
                    if (next.zh != next.en) Hint(next.name(!zh))
                    if (next.point == null) Hint(if (zh) "地点未核实" else "Unverified place")
                    next.address?.let { Hint(it) }
                }
            }
            PlumButton(if (zh) "出发" else "Let’s go") { onStop(day, next) }
            if (next.zh.containsHan()) {
                TextButton({ show(next) }, Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
                    Text(if (zh) "出示下一站中文卡" else "Show next stop in Chinese")
                }
            }
        }
    } else {
        Paper {
            val start = guide.start
            val end = guide.end
            when {
                start == null -> {
                    SectionTitle(if (zh) "还没有出行日期" else "Dates not set")
                    Hint(if (zh) "已按天保留你的安排。" else "Your itinerary is organized by day.")
                }
                now.toLocalDate() < start -> {
                    val count = ChronoUnit.DAYS.between(now.toLocalDate(), start)
                    SectionTitle(if (zh) "还有 $count 天出发" else if (count == 1L) "1 day to go" else "$count days to go")
                    Hint(guide.title)
                }
                end != null && now.toLocalDate() > end -> SectionTitle(if (zh) "行程已结束" else "Your trip has ended")
                arrival -> {
                    SectionTitle(if (zh) "抵达日 · 先安顿下来" else "Arrival day · Settle in")
                    Hint(if (zh) "确认网络、支付方式和酒店地址。" else "Check your connection, payment method and hotel address.")
                }
                else -> SectionTitle(if (zh) "今天没有更多定时安排" else "No more scheduled stops today")
            }
            if (end != null && now.toLocalDate() > end) {
                PlumButton(if (zh) "看看这趟旅行" else "Look back", click = recap)
            } else PlumButton(if (zh) "查看行程" else "See itinerary", click = itinerary)
        }
    }
    QuickTools(zh)
    if (day != null) {
        SectionTitle(if (arrival) (if (zh) "抵达日安排" else "Arrival plans") else if (zh) "今天稍后" else "Later today")
        val later = if (arrival) day.stops else remaining.drop(1)
        if (later.isEmpty()) Hint(if (zh) "今天稍后没有其他安排" else "Nothing else planned for later today")
        later.forEach { stop -> StopRow(stop, zh, false) { onStop(day, stop) } }
    }
    // Keep the original hotel-card path available even when there is no stop today.
    OutlinedButton({ onHotel(city) }, Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
        Icon(Icons.Default.Home, null)
        Spacer(Modifier.width(8.dp))
        Text(if (zh) "回酒店 · 中文出示卡" else "Back to hotel · Chinese card")
    }
    Row(Modifier.fillMaxWidth()) {
        TextButton(alerts, Modifier.weight(1f)) { Text(if (zh) "行程提醒" else "Reminders") }
        TextButton(book, Modifier.weight(1f)) { Text(if (zh) "离线路书" else "Offline roadbook") }
    }
}

// LioTripsQuickToolItem.resolve, build 105: Talk has one slot, preferring Face to Face.
internal fun todayShortcuts(available: Set<TodayTool>): List<TodayTool> = listOf(
    TodayTool.Ride, TodayTool.Metro, TodayTool.Cards,
    if (TodayTool.Face in available) TodayTool.Face else TodayTool.Translate,
    TodayTool.Nearby, TodayTool.Scan, TodayTool.Roadbook,
).filter { it in available }.take(4)

@Composable
internal fun QuickTools(zh: Boolean) {
    val nav = LocalAppNavigation.current
    val colors = MaterialTheme.colorScheme
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.weight(1f)) { SectionTitle(if (zh) "此刻用得上" else "Useful right now") }
        TextButton({ nav.open(AppDestination.Toolkit) }) { Text(if (zh) "全部工具 ›" else "All tools ›") }
    }
    val tools = todayShortcuts(todayRoutes.keys)
    val columns = if (LocalDensity.current.fontScale > 1.15f) 2 else 4
    tools.chunked(columns).forEach { row ->
        Row(Modifier.fillMaxWidth()) {
            for (tool in row) {
                Column(Modifier.weight(1f).heightIn(min = 56.dp).clickable(role = Role.Button) {
                    nav.openToday(tool)
                }.padding(vertical = 6.dp), horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    val icon = when (tool) {
                        TodayTool.Ride -> R.drawable.tf105f_ride
                        TodayTool.Metro -> R.drawable.tf105f_rail
                        TodayTool.Cards -> R.drawable.tf105f_card
                        TodayTool.Face, TodayTool.Translate -> R.drawable.tf105f_talk
                        else -> null
                    }
                    val size = Modifier.size(26.dp)
                    if (icon != null) Icon(painterResource(icon), null, size, tint = colors.onSurface)
                    else Icon(when (tool) {
                        TodayTool.Nearby -> Icons.Default.Place
                        TodayTool.Scan -> Icons.Default.Search
                        else -> Icons.AutoMirrored.Filled.List
                    }, null, size, tint = colors.onSurface)
                    Text(tool.title(zh), fontSize = 12.sp, color = colors.primary, textAlign = TextAlign.Center)
                }
            }
        }
    }
}

@Composable
internal fun EmptyHome(zh: Boolean, loaded: Boolean, hasJourney: Boolean, busy: Boolean, refresh: () -> Unit,
                       start: (() -> Unit)?, book: () -> Unit) {
    val nav = LocalAppNavigation.current
    Paper {
        Image(painterResource(R.drawable.tf105_lio_head), null, Modifier.size(68.dp).align(Alignment.CenterHorizontally))
        Text(when {
            !loaded -> if (zh) "你的中国之旅" else "Your trip to China"
            hasJourney -> if (zh) "这趟出行还没有安排" else "No itinerary for this journey yet"
            else -> if (zh) "暂无进行中的出行" else "No active journey"
        }, fontSize = 21.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center, modifier = Modifier.fillMaxWidth())
        if (!loaded) {
            PlumButton(if (zh) "读取当前出行" else "Read current journey", !busy, refresh)
        } else {
            PlumButton(if (zh) "和 Lio 一起规划" else "Plan with Lio", !busy) {
                nav.ask(if (zh) "帮我规划这次中国旅行吧。" else "Help me plan my trip to China.")
            }
            if (start != null) TextButton(start, Modifier.fillMaxWidth(), enabled = !busy) {
                Text(if (zh) "新建出行" else "Start a journey")
            }
        }
    }
    QuickTools(zh)
    OutlinedButton(book, Modifier.fillMaxWidth().heightIn(min = 48.dp), enabled = !busy) {
        Text(if (zh) "打开离线路书" else "Open offline roadbook")
    }
}
