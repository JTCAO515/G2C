package cn.go2china.android

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import cn.go2china.android.hk.trips.Journey as ReadJourney
import cn.go2china.android.hk.trips.Roadbook
import cn.go2china.android.hk.trips.TripJournal
import cn.go2china.android.hk.trips.Trips
import cn.go2china.android.hk.trips.roadbookKey
import cn.go2china.android.journey.Outcome
import cn.go2china.android.shell.AppDestination
import cn.go2china.android.shell.LocalAppNavigation
import kotlinx.coroutines.*
import java.io.File
import java.io.IOException
import java.security.GeneralSecurityException
import java.security.ProviderException
import java.time.LocalDate
import java.time.ZoneId
import javax.crypto.SecretKey

// The sample trip and its one visit stay on the same day across restarts.
internal val recapStart = LocalDate.of(2025, 12, 12)

internal fun addSampleVisit(client: ProbeClient, directory: File, key: (Boolean) -> SecretKey) {
    require(client.mode == ProbeMode.Recap)
    val zone = ZoneId.systemDefault()
    val api = Trips(client, TripJournal()) { recapStart.atTime(12, 0).atZone(zone).toInstant() }
    val journey = ReadJourney(api)
    require(journey.refresh() == Outcome.Loaded)
    val plan = requireNotNull(journey.guide)
    require(plan.start == recapStart && requireNotNull(plan.end) < LocalDate.now(zone))
    val city = plan.sections.first()
    val stop = city.days.first().stops.first()
    require(stop.zh == "故宫博物院" && stop.point != null)
    val visit = Roadbook(api, File(directory, "travel-books"), key).stamp(journey, plan, city, stop, zone)
    require(visit.date == recapStart)
}

private enum class VisitState { Ready, Confirm, Saving, Saved, Failed }

@Composable
internal fun RecapSampleHeader(client: ProbeClient, zh: Boolean) {
    val directory = LocalContext.current.noBackupFilesDir
    val nav = LocalAppNavigation.current
    val scope = rememberCoroutineScope()
    var state by remember(client) { mutableStateOf(VisitState.Ready) }
    TextButton(modifier = Modifier.fillMaxWidth(), enabled = state != VisitState.Saving, onClick = {
        if (state == VisitState.Saved) nav.open(AppDestination.Trips) else state = VisitState.Confirm
    }) {
        Text(when (state) {
            VisitState.Saving -> zh.copy("正在保存…", "Saving…")
            VisitState.Saved -> zh.copy("已记录模拟到访 · 查看行程", "Sample visit saved · See trips")
            VisitState.Failed -> zh.copy("未能核实到访 · 重试", "Visit unverified · Retry")
            else -> zh.copy("模拟到访故宫博物院", "Simulate a Palace Museum visit")
        })
    }
    if (state == VisitState.Confirm) AlertDialog(
        onDismissRequest = { state = VisitState.Ready },
        title = { Text(zh.copy("添加模拟到访？", "Add a sample visit?")) },
        text = { Text(zh.copy("仅在本机为离线账号 K 记录 $recapStart 到访故宫博物院。不会使用定位或分享。",
            "Save a Palace Museum visit on $recapStart only for offline account K on this device. No location access or sharing.")) },
        dismissButton = { TextButton(onClick = { state = VisitState.Ready }) { Text(zh.copy("取消", "Cancel")) } },
        confirmButton = {
            TextButton(onClick = {
                state = VisitState.Saving
                scope.launch {
                    state = try {
                        withContext(Dispatchers.IO) { addSampleVisit(client, directory, ::roadbookKey) }
                        VisitState.Saved
                    } catch (_: IOException) {
                        VisitState.Failed
                    } catch (_: GeneralSecurityException) {
                        VisitState.Failed
                    } catch (_: ProviderException) {
                        VisitState.Failed
                    } catch (_: IllegalArgumentException) {
                        VisitState.Failed
                    }
                }
            }) { Text(zh.copy("确认添加", "Add visit")) }
        },
    )
}
