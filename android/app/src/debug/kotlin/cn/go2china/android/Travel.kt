package cn.go2china.android

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

@Composable
fun BeijingBanner(j: Journey, l: Language, modifier: Modifier = Modifier) {
    Box(modifier.fillMaxWidth().clip(RoundedCornerShape(24.dp))
        .background(Brush.linearGradient(listOf(Color(0xFFF3E8F8), Color(0xFFFFEEE2))))) {
        Temple(Modifier.align(Alignment.BottomEnd).width(104.dp).height(112.dp))
        Column(Modifier.padding(start = 18.dp, end = 102.dp, top = 18.dp, bottom = 18.dp),
            verticalArrangement = Arrangement.spacedBy(7.dp)) {
            Text(l("已核实 · v", "VERIFIED · v") + j.trip.version, color = Plum,
                fontWeight = FontWeight.Bold, fontSize = 12.sp, letterSpacing = 1.sp)
            Text(j.trip.title(l), fontSize = 23.sp, lineHeight = 28.sp, fontWeight = FontWeight.Bold)
            Text(l("第 1 天 / 共 3 天", "Day 1 of 3") + "   ·   " + l("北京", "Beijing"), color = Muted,
                style = MaterialTheme.typography.bodyMedium)
        }
    }
}

@Composable
private fun Temple(modifier: Modifier) {
    Canvas(modifier) {
        scale(size.width / 104f, size.height / 112f, Offset.Zero) {
            drawCircle(Color(0xFFFFBD88), 24f, Offset(68f, 32f))
            drawCircle(Color(0xFFEBC1C5), 60f, Offset(92f, 117f))
            drawCircle(Color(0xFFDCAAC1), 38f, Offset(17f, 122f))
            drawLine(Plum, Offset(49f, 17f), Offset(49f, 37f), 2f)
            drawCircle(Color(0xFFC58331), 4f, Offset(49f, 16f))
            repeat(3) { level ->
                val y = 44f + level * 20
                val width = 26f + level * 9
                drawRect(Color(0xFFAF5164), Offset(57 - width, y), Size(2 * width - 16, 21f))
                for (i in -2..2) {
                    val x = 49 + i * (width - 11) / 2
                    drawLine(Color(0xFFF4B98B), Offset(x, y), Offset(x, y + 19), 2.5f)
                }
                drawPath(Path().apply {
                    moveTo(49f, y - 23)
                    quadraticTo(49f + width * .5f, y - 4, 49 + width, y - 3)
                    lineTo(49 + width - 4, y + 3)
                    lineTo(49 - width + 4, y + 3)
                    lineTo(49 - width, y - 3)
                    quadraticTo(49f - width * .5f, y - 4, 49f, y - 23)
                    close()
                }, if (level == 2) Plum else Color(0xFF885182))
                drawLine(Color(0xFFF6CC92), Offset(49 - width + 2, y), Offset(47 + width, y), 1.3f)
            }
            drawRect(Color.White, Offset(6f, 103f), Size(86f, 4f))
            drawRect(Color(0xFFF2D9CB), Offset(0f, 107f), Size(98f, 5f))
        }
    }
}

@Composable
fun EmptyTrip(l: Language) {
    Text(l("这个模拟账号还没有行程。", "No trip on this demo account."), color = Muted)
}

@Composable
private fun Sheet(title: String, content: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)) {
        Text(title, style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
        content()
        Spacer(Modifier.height(8.dp))
    }
}

@Composable
fun Itinerary(j: Journey?, l: Language, edit: Edit, navigate: (Page) -> Unit) {
    Sheet(l("行程", "Trips")) {
        if (j == null) EmptyTrip(l) else {
            BeijingBanner(j, l)
            if (j.proposal != null) TextButton(onClick = { navigate(Page.Lio) }) {
                Text(l("有建议待确认 · 返回 Lio", "Pending change · Review in Lio"))
            }
            if (j.unknown != null) Unknown(j.unknown, l, edit)
            RoadbookSave(j, l, edit)
            Timeline(j.trip, l)
            Text(Beijing.hotel + "\n" + Beijing.address, color = Muted)
            OutlinedButton(onClick = { navigate(Page.Toolkit) }) { Text(l("前往工具箱", "Open Toolkit")) }
        }
    }
}

@Composable
private fun Timeline(trip: Trip, l: Language) {
    for ((day, stops) in Beijing.stops.groupBy { it.day }) {
        Text(l("第 $day 天", "Day $day"), color = Plum, style = MaterialTheme.typography.titleMedium)
        for (stop in stops) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(stop.time, color = Muted, style = MaterialTheme.typography.bodyMedium)
                Spacer(Modifier.size(7.dp).background(if (stop == Beijing.dinner) Jade else Plum, CircleShape))
                Text(stop.label(l, trip.indoors), style = MaterialTheme.typography.bodyLarge)
            }
        }
        HorizontalDivider(color = Hairline)
    }
}

@Composable
private fun RoadbookSave(j: Journey, l: Language, edit: Edit) {
    if (j.savedAt == null) {
        Button(onClick = { edit { it.saveRoadbook(System.currentTimeMillis()) } },
            enabled = j.unknown == null, modifier = Modifier.fillMaxWidth()) {
            Text(l("保存离线路书和司机卡", "Save roadbook & driver card"))
        }
    } else {
        val localTime = Instant.ofEpochMilli(j.savedAt).atZone(ZoneId.systemDefault())
            .format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm"))
        Text(l("已保存到本机 · v", "Saved offline · v") + j.trip.version + "  ·  " + localTime,
            color = Jade, style = MaterialTheme.typography.bodyMedium)
    }
}

@Composable
fun Toolkit(j: Journey?, l: Language, edit: Edit, navigate: (Page) -> Unit) {
    var show by remember { mutableStateOf(false) }
    BackHandler(show) { show = false }
    if (show && j?.savedAt != null) {
        val compact = LocalConfiguration.current.screenHeightDp < 640
        val gap = if (compact) 9.dp else 22.dp
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = gap),
            verticalArrangement = Arrangement.spacedBy(gap)) {
            TextButton(onClick = { show = false }) { Text(l("← 收起司机卡", "← Close driver card")) }
            Text("师傅您好，请送我到", fontSize = 21.sp, color = Muted)
            Text(Beijing.hotel, fontSize = 34.sp, lineHeight = 43.sp, fontWeight = FontWeight.Bold)
            Text(Beijing.address, fontSize = 29.sp, lineHeight = 39.sp)
            Text("谢谢！", fontSize = 24.sp, lineHeight = 30.sp)
            HorizontalDivider()
            Text(l("中文司机卡 · 离线样例", "Chinese driver card · Offline demo"), color = Muted,
                style = MaterialTheme.typography.bodySmall)
        }
        return
    }
    Sheet(l("工具箱", "Toolkit")) {
        if (j == null) EmptyTrip(l) else {
            Text(l("离线路书", "Roadbook"), style = MaterialTheme.typography.titleLarge)
            if (j.unknown != null) Unknown(j.unknown, l, edit)
            RoadbookSave(j, l, edit)
            if (j.savedAt == null) {
                Text(l("保存三天的路线和酒店中文地址，断网后也能打开。", "Keep the three-day itinerary and Chinese hotel address on this device."), color = Muted)
                TextButton(onClick = { navigate(Page.Trips) }) { Text(l("查看行程", "View trip")) }
            } else {
                Column(Modifier.fillMaxWidth().background(Tint, RoundedCornerShape(22.dp)).padding(18.dp),
                    verticalArrangement = Arrangement.spacedBy(9.dp)) {
                    Text(l("酒店 · 中文司机卡", "Hotel · Chinese driver card"), color = Plum)
                    Text(Beijing.hotel, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
                    Text(Beijing.address)
                    Button(onClick = { show = true }) { Text(l("出示给司机", "Show driver card")) }
                }
                Text(j.trip.title(l), style = MaterialTheme.typography.titleLarge)
                Timeline(j.trip, l)
            }
        }
    }
}

@Composable
fun Settings(owner: Owner, l: Language, enabled: Boolean, exercise: () -> Unit, switch: () -> Unit) {
    Sheet(l("我的", "Me")) {
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
            Lion(54)
            if (owner == Owner.A) OutlinedButton(onClick = exercise, enabled = enabled) {
                Text(l("跨端行程演练 · 离线", "Cross-device trip demo"))
            }
        }
        Text(l("模拟账号 $owner", "Demo account $owner"), style = MaterialTheme.typography.titleLarge)
        Text(l("仅在本机体验合成行程与示例问答。没有连接真实账号、预订或在线 Lio，请勿输入个人信息。",
            "Local sample trips and scripted answers only. No live accounts, bookings or online Lio. Please keep personal details out of this demo."),
            color = Muted)
        val other = if (owner == Owner.A) Owner.B else Owner.A
        Button(onClick = switch, enabled = enabled) { Text(l("切换到模拟账号 $other", "Switch to demo account $other")) }
        Text(l("切换后会清空未发送的草稿。", "Switching discards your unsent draft."), color = Muted)
    }
}
