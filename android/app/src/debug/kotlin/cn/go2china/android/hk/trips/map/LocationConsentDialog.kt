package cn.go2china.android.hk.trips.map

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.filled.KeyboardArrowUp
import androidx.compose.material.icons.filled.LocationOn
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import java.util.Locale

@Composable
internal fun LocationConsentDialog(
    zh: Boolean,
    isProbe: Boolean,
    onAllow: () -> Unit,
    onDecline: () -> Unit,
) {
    fun t(c: String, e: String) = if (zh) c else e
    AlertDialog(
        onDismissRequest = onDecline,
        icon = { Icon(Icons.Default.LocationOn, null, tint = MaterialTheme.colorScheme.primary) },
        title = { Text(t("使用你的位置？", "Use your location?")) },
        text = {
            Column(
                Modifier.verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                if (isProbe) {
                    Surface(
                        color = MaterialTheme.colorScheme.secondaryContainer,
                        shape = RoundedCornerShape(12.dp),
                    ) {
                        Text(
                            t(
                                "无网模拟：点击允许仅演练状态流转与不可用提示，不会请求系统定位权限，也不会读取或伪造坐标。",
                                "Offline demo: Allowing only rehearses the state flow and unavailable notice. No OS permission or coordinates are used.",
                            ),
                            Modifier.padding(10.dp),
                            style = MaterialTheme.typography.bodySmall,
                        )
                    }
                }
                ConsentPoint(
                    title = t("用途", "What for"),
                    body = t(
                        "仅在行程地图打开期间，用于在地理坐标视图上标出你当前所在位置（WGS-84 原始定位点）。",
                        "Only while this trip map is open, to show your current position (raw WGS-84 fix) on the coordinate view.",
                    ),
                )
                ConsentPoint(
                    title = t("何时使用", "When"),
                    body = t(
                        "仅在你点击「定位到当前位置」且本 App 打开期间单次获取，不在后台持续定位。",
                        "Only on demand when you tap Locate while the app is open. Never in the background.",
                    ),
                )
                ConsentPoint(
                    title = t("留存与去向", "Storage and sharing"),
                    body = t(
                        "本页面不会把你的位置上传或与账号绑定保存；撤回同意、切号或离开页面时立即清除。",
                        "This screen does not upload or store your location with your account. It clears immediately on withdrawal, sign-out, or exit.",
                    ),
                )
                ConsentPoint(
                    title = t("不同意也能使用", "Without location"),
                    body = t(
                        "你可以随时手动选择站点、缩放查看坐标与出示地址卡；已选站点不会被清除。",
                        "You can always choose stops manually, zoom the map, and show address cards. Your selected stop stays intact.",
                    ),
                )
            }
        },
        dismissButton = {
            TextButton(onDecline) { Text(t("暂不，我手动选择", "Not now, choose manually")) }
        },
        confirmButton = {
            Button(onAllow) { Text(t("允许使用位置", "Allow location")) }
        },
    )
}

@Composable
private fun ConsentPoint(title: String, body: String) {
    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Text(title, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
        Text(body, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
internal fun LocationStatusBanner(
    state: TripLocationState,
    consentAllowed: Boolean,
    withdrawalIssue: WithdrawalIssue?,
    isProbe: Boolean,
    zh: Boolean,
    onRetry: () -> Unit,
    onOpenSettings: () -> Unit,
    onWithdraw: () -> Unit,
    probeScenario: ProbeLocationScenario,
    onSelectProbeScenario: (ProbeLocationScenario) -> Unit,
    modifier: Modifier = Modifier,
    compact: Boolean = false,
) {
    if (state == TripLocationState.NotAsked && withdrawalIssue == null && !isProbe) return
    fun t(c: String, e: String) = if (zh) c else e
    val isWarning = state !is TripLocationState.Resolved && state != TripLocationState.Locating && state != TripLocationState.NotAsked
    val containerColor = when {
        state is TripLocationState.Resolved -> MaterialTheme.colorScheme.primaryContainer.copy(alpha = .75f)
        isWarning || withdrawalIssue != null -> MaterialTheme.colorScheme.errorContainer.copy(alpha = .65f)
        else -> MaterialTheme.colorScheme.surfaceContainerHigh
    }
    var scenarioMenu by remember { mutableStateOf(false) }
    var detailsExpanded by remember(compact) { mutableStateOf(!compact) }
    val (title, detail) = statusCopy(state, withdrawalIssue, zh)

    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(if (compact) 12.dp else 14.dp),
        color = containerColor,
    ) {
        Column(
            Modifier.padding(
                horizontal = if (compact) 10.dp else 12.dp,
                vertical = if (compact) 2.dp else 8.dp,
            ),
            verticalArrangement = Arrangement.spacedBy(if (compact) 2.dp else 6.dp),
        ) {
            Row(
                Modifier
                    .fillMaxWidth()
                    .then(
                        if (compact) {
                            Modifier.heightIn(min = 34.dp).clickable(role = Role.Button) {
                                detailsExpanded = !detailsExpanded
                            }
                        } else Modifier,
                    ),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(if (compact) 6.dp else 8.dp),
            ) {
                Icon(
                    when {
                        state is TripLocationState.Resolved -> Icons.Default.LocationOn
                        isWarning || withdrawalIssue != null -> Icons.Default.Warning
                        else -> Icons.Default.Info
                    },
                    contentDescription = null,
                    modifier = Modifier.size(if (compact) 16.dp else 18.dp),
                    tint = if (isWarning || withdrawalIssue != null) MaterialTheme.colorScheme.error
                    else MaterialTheme.colorScheme.primary,
                )
                Column(Modifier.weight(1f)) {
                    Text(
                        title,
                        style = if (compact) MaterialTheme.typography.labelMedium else MaterialTheme.typography.labelLarge,
                        fontWeight = FontWeight.SemiBold,
                        maxLines = if (compact && !detailsExpanded) 1 else 2,
                        overflow = TextOverflow.Ellipsis,
                    )
                    if (!compact && detail.isNotEmpty()) {
                        Text(detail, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                if (compact && isProbe && !detailsExpanded) {
                    Box {
                        TextButton(
                            { scenarioMenu = true },
                            modifier = Modifier.height(32.dp),
                            contentPadding = PaddingValues(horizontal = 6.dp, vertical = 0.dp),
                        ) {
                            Text(t("演练", "Drill"), style = MaterialTheme.typography.labelSmall, maxLines = 1)
                        }
                        DropdownMenu(scenarioMenu, { scenarioMenu = false }) {
                            ProbeLocationScenario.entries.forEach { scenario ->
                                DropdownMenuItem(
                                    text = { Text(if (zh) scenario.zh else scenario.en) },
                                    onClick = {
                                        scenarioMenu = false
                                        onSelectProbeScenario(scenario)
                                    },
                                    trailingIcon = {
                                        if (scenario == probeScenario) Text("✓")
                                    },
                                )
                            }
                        }
                    }
                }
                if (compact) {
                    Icon(
                        if (detailsExpanded) Icons.Default.KeyboardArrowUp else Icons.Default.KeyboardArrowDown,
                        contentDescription = if (detailsExpanded) t("收起定位说明", "Collapse location details")
                        else t("展开定位说明", "Expand location details"),
                        modifier = Modifier.size(18.dp),
                        tint = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            if (detailsExpanded) {
                if (compact && detail.isNotEmpty()) {
                    Text(detail, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                Row(
                    Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    when (state) {
                        TripLocationState.PermissionPermanentlyDenied -> {
                            if (!isProbe) {
                                TextButton(onOpenSettings, contentPadding = PaddingValues(horizontal = 8.dp)) {
                                    Text(t("打开系统设置", "Open Settings"))
                                }
                            }
                            TextButton(onRetry, contentPadding = PaddingValues(horizontal = 8.dp)) {
                                Text(t("重新检查", "Recheck"))
                            }
                        }
                        TripLocationState.ConsentDeclined,
                        TripLocationState.PermissionDenied,
                        TripLocationState.LocationServicesDisabled,
                        is TripLocationState.Unavailable,
                        -> {
                            TextButton(onRetry, contentPadding = PaddingValues(horizontal = 8.dp)) {
                                Text(t("重试定位", "Retry"))
                            }
                        }
                        is TripLocationState.Resolved -> {
                            TextButton(onWithdraw, contentPadding = PaddingValues(horizontal = 8.dp)) {
                                Text(t("关闭定位", "Turn off"))
                            }
                        }
                        TripLocationState.Locating, TripLocationState.NotAsked -> Unit
                    }
                    if (withdrawalIssue != null) {
                        TextButton(onWithdraw, contentPadding = PaddingValues(horizontal = 8.dp)) {
                            Text(t("重试撤回", "Retry withdrawal"))
                        }
                    } else if (consentAllowed && state !is TripLocationState.Resolved && state != TripLocationState.NotAsked) {
                        TextButton(onWithdraw, contentPadding = PaddingValues(horizontal = 8.dp)) {
                            Text(t("撤回同意", "Withdraw consent"))
                        }
                    }
                    if (isProbe) {
                        Spacer(Modifier.weight(1f))
                        Box {
                            TextButton({ scenarioMenu = true }, contentPadding = PaddingValues(horizontal = 8.dp)) {
                                Text(t("切换演练场景", "Drill state"))
                            }
                            DropdownMenu(scenarioMenu, { scenarioMenu = false }) {
                                ProbeLocationScenario.entries.forEach { scenario ->
                                    DropdownMenuItem(
                                        text = { Text(if (zh) scenario.zh else scenario.en) },
                                        onClick = {
                                            scenarioMenu = false
                                            onSelectProbeScenario(scenario)
                                        },
                                        trailingIcon = {
                                            if (scenario == probeScenario) Text("✓")
                                        },
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

private fun statusCopy(
    state: TripLocationState,
    withdrawalIssue: WithdrawalIssue?,
    zh: Boolean,
): Pair<String, String> {
    fun t(c: String, e: String) = if (zh) c else e
    if (withdrawalIssue != null) {
        return t("本次使用已停止定位", "Location stopped for this session") to t(
            "撤回记录尚未清除，请重试或前往系统设置关闭定位。已选站点保留。",
            "Withdrawal could not be fully cleared yet. Retry or turn off location in Settings. Your stop stays selected.",
        )
    }
    return when (state) {
        TripLocationState.NotAsked ->
            t("未请求定位（默认手动选站）", "Location not requested (manual selection)") to ""
        TripLocationState.ConsentDeclined ->
            t("未开启定位，已保留当前站点", "Location off — selected stop kept") to t(
                "你仍可手动点选站点或重试开启定位。",
                "You can keep selecting stops manually or retry enabling location.",
            )
        TripLocationState.PermissionDenied ->
            t("系统定位权限未授予", "Location permission denied") to t(
                "未读取位置，已保留当前站点。可重试授权或手动选择地点。",
                "No location read. Your selected stop stays intact. Retry or select a stop manually.",
            )
        TripLocationState.PermissionPermanentlyDenied ->
            t("定位权限被永久拒绝", "Location permission permanently denied") to t(
                "请前往系统设置开启定位权限，或继续手动选择行程地点。",
                "Enable location access in Settings, or continue choosing stops manually.",
            )
        TripLocationState.LocationServicesDisabled ->
            t("系统定位服务已关闭", "Location services are turned off") to t(
                "请在设备设置中开启定位服务后重试，已选站点不受影响。",
                "Turn on device location services to retry. Your selected stop stays visible.",
            )
        is TripLocationState.Unavailable -> when (state.reason) {
            TripLocationState.UnavailableReason.ProbeOffline ->
                t("离线演示：定位不可用", "Offline demo: location unavailable") to t(
                    "hkProbe 不具备定位权限，也不伪造坐标；已保留当前站点。",
                    "hkProbe holds no location permission and never fabricates coordinates. Your stop stays selected.",
                )
            TripLocationState.UnavailableReason.NoProvider ->
                t("无可用定位信号源", "No location provider available") to t(
                    "当前设备没有开启 GPS 或网络定位，可手动选择站点。",
                    "No GPS or network provider is active. Select a stop manually.",
                )
            TripLocationState.UnavailableReason.TimedOut ->
                t("获取定位超时", "Location request timed out") to t(
                    "未伪造位置，已保留当前站点。可移步开阔处重试或手动选站。",
                    "No position was assumed. Your selected stop stays intact. Retry or select manually.",
                )
            TripLocationState.UnavailableReason.InvalidFix ->
                t("定位数据无效", "Location fix invalid") to t(
                    "已丢弃异常坐标，请重试或手动选择站点。",
                    "Malformed fix discarded. Please retry or choose a stop manually.",
                )
            TripLocationState.UnavailableReason.SessionEnded ->
                t("会话已变更，已停止定位", "Session ended — location stopped") to ""
            TripLocationState.UnavailableReason.ConsentStorageUnavailable ->
                t("无法保存定位授权状态", "Consent status could not be saved") to t(
                    "未授予或读取位置，请重试或手动选站。",
                    "No location was read. Please retry or choose a stop manually.",
                )
            TripLocationState.UnavailableReason.ProviderUnavailable ->
                t("定位暂时不可用", "Location temporarily unavailable") to t(
                    "已保留当前站点，请重试或手动选择。",
                    "Your selected stop stays intact. Retry or select manually.",
                )
        }
        TripLocationState.Locating ->
            t("正在等待授权或定位…", "Waiting for permission or fix…") to t(
                "仅单次获取，不会在后台持续定位。",
                "One-shot request only. Never runs in background.",
            )
        is TripLocationState.Resolved -> {
            val coords = String.format(Locale.US, "%.5f, %.5f (±%.0f m · %s)",
                state.latitude, state.longitude, state.accuracyMeters, state.crs)
            t("已获取设备位置（原始 GPS）", "Device location acquired (raw GPS)") to
                t("$coords · 行程点为 GCJ-02，国内区域可能存在百米级偏移差异",
                    "$coords · Trip stops use GCJ-02; mainland offsets of ~100–600 m may apply")
        }
    }
}
