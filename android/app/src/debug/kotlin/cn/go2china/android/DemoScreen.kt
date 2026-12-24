package cn.go2china.android

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp

// The Beijing fixture carries bilingual labels in each of its two place-name fields.
private fun String.localized(l: Language) = l(substringBefore(" / "), substringAfter(" / ").substringBefore(" / "))

@Composable
fun DemoScreen(view: DemoView, l: Language, busy: Boolean, close: () -> Unit, run: (DemoStep) -> Unit) {
    BackHandler { close() }
    val trip = view.trip
    val review = view.review
    val id = view.id
    val afternoon = trip.stops.single { it.location.day == 2 && it.location.time == "14:30" }
    val dinner = trip.stops.single { it.location.day == 2 && it.location.time == "18:30" }
    Column(Modifier.fillMaxSize().padding(horizontal = 20.dp)) {
        TextButton(onClick = close, enabled = !busy) {
            Text(l("← 我的   ·   跨端行程演练   ·   离线 A", "← Me   ·   Trip demo   ·   Offline A"))
        }
        key(view) {
            Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(l("北京 · 第 2 天", "Beijing · Day 2"), style = MaterialTheme.typography.headlineSmall,
                    fontWeight = FontWeight.Bold)
                Column(Modifier.fillMaxWidth().background(Tint, RoundedCornerShape(18.dp)).padding(16.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(l("上次核实", "Last verified") + " · v${trip.revision.version}", color = Plum)
                    for (stop in listOf(afternoon, dinner)) {
                        Text("${stop.location.time}   ${stop.text.localized(l)}", fontWeight = FontWeight.SemiBold)
                    }
                }
                when {
                    view.verified -> Text(l("已核对原回执和行程，烤鸭晚餐不变。", "Receipt and trip verified. Dinner is unchanged."), color = Jade)
                    id != null -> Text(if (view.missing) l("还没查到回执。结果仍未知，不会重发。", "No receipt yet. Still unknown. No resend.")
                        else l("回执中断，结果未知。只核对原操作。", "Reply lost. Result unknown. Check the original request only."))
                    else -> Text(l("模拟另一端把 14:00 改到 14:30。旧提议仍写着 14:00，晚餐不变。",
                        "Another simulated device moved 14:00 to 14:30. The old suggestion still says 14:00. Dinner stays put."), color = Muted)
                }
                if (id != null) Text(id, style = MaterialTheme.typography.bodySmall, color = Plum)
                if (view.expired) Text(l("确认已失效，请重新查看。", "Review expired. Request a fresh one."))
                if (review != null) {
                    val diff = review.change
                    Text(l("重新计算的变更 · 待确认", "Recalculated change · pending"), color = Plum,
                        style = MaterialTheme.typography.titleMedium)
                    Text("${diff.before.time}   ${diff.before.name.localized(l)}")
                    Text("→  ${diff.after.time}   ${diff.after.name.localized(l)}", fontWeight = FontWeight.Bold)
                    if ("user" in diff.marks) Text(l("将替换你选过的地点。", "This replaces a stop you chose."), color = Muted)
                    Text(l("18:30 烤鸭晚餐不变", "18:30 Peking duck dinner unchanged"), color = Jade)
                    var lose by remember { mutableStateOf(false) }
                    Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                        Checkbox(checked = lose, onCheckedChange = { lose = it }, enabled = !busy)
                        Text(l("模拟丢回执", "Simulate lost reply"))
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        TextButton(onClick = { run(DemoStep.Open) }, enabled = !busy) { Text(l("取消", "Cancel")) }
                        Button(onClick = { run(DemoStep.Accept(review, lose)) }, enabled = !busy) {
                            Text(l("确认修改", "Confirm"))
                        }
                    }
                } else if (id == null) {
                    Button(onClick = { run(DemoStep.Preview) }, enabled = !busy) { Text(l("查看重算差异", "Review changes")) }
                } else if (view.verified) {
                    OutlinedButton(onClick = { run(DemoStep.Restart(id)) }, enabled = !busy) {
                        Text(l("重新演练", "Start another demo"))
                    }
                } else {
                    Button(onClick = { run(DemoStep.Check(id)) }, enabled = !busy) { Text(l("核对原操作", "Check original request")) }
                }
                Text(l("独立离线样例，不改变 Trips 里的行程。", "Isolated offline sample. Your Trips tab stays unchanged."),
                    style = MaterialTheme.typography.bodySmall, color = Muted)
                Spacer(Modifier.height(8.dp))
            }
        }
    }
}
