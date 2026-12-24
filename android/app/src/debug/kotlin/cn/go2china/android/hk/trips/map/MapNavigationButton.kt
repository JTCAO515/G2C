package cn.go2china.android.hk.trips.map

import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import cn.go2china.android.shell.LocalAppNavigation
import java.util.Locale

private enum class NavDialogState { Confirm, Unavailable }

@Composable
internal fun MapNavigationButton(
    stop: MapStop,
    zh: Boolean,
    isSessionCurrent: () -> Boolean,
    compact: Boolean = false,
) {
    val target = remember(stop) { MapNavigationHandoff.buildTarget(stop) } ?: return
    val context = LocalContext.current
    val isProbe = LocalAppNavigation.current.isProbe
    var dialog by remember(target.geoUri, isProbe) { mutableStateOf<NavDialogState?>(null) }
    var lastResult by remember(target.geoUri, isProbe) { mutableStateOf<MapNavigationResult?>(null) }
    fun t(c: String, e: String) = if (zh) c else e

    FilledTonalButton(
        { dialog = NavDialogState.Confirm },
        modifier = if (compact) Modifier.height(34.dp) else Modifier,
        contentPadding = PaddingValues(horizontal = if (compact) 10.dp else 12.dp, vertical = 0.dp),
    ) {
        Text(
            t("外部导航", "Directions"),
            style = if (compact) MaterialTheme.typography.labelMedium else LocalTextStyle.current,
            maxLines = 1,
        )
    }
    when (dialog) {
        null -> Unit
        NavDialogState.Confirm -> AlertDialog(
            onDismissRequest = { dialog = null },
            title = { Text(t("确认打开外部地图导航", "Confirm external navigation")) },
            text = {
                Column(
                    Modifier.verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Text(
                        if (isProbe) t(
                            "无网模拟：不会打开外部地图应用，确认后仅演示不可用提示。",
                            "Offline demo: No external app will open. Confirming only rehearses the unavailable notice.",
                        ) else t(
                            "将通过系统 geo: 链接仅移交下方站点名称与已核实坐标（不包含地址备注、房号或站点 ID）。",
                            "Only the stop name and verified coordinates below will be handed off via a system geo: link (no private address, notes, or stop ID).",
                        ),
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    Text(t("目的地", "Destination"), style = MaterialTheme.typography.labelMedium)
                    Text(target.label.ifEmpty { t("已标注地点", "Pinned stop") }, style = MaterialTheme.typography.titleMedium)
                    Text(t("坐标（${target.crs}）", "Coordinates (${target.crs})"), style = MaterialTheme.typography.labelMedium)
                    Text(
                        String.format(Locale.US, "%.6f, %.6f", target.latitude, target.longitude),
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    Text(
                        t(
                            "提示：国内地图应用（如高德）通常直接对齐 GCJ-02；若移交至 WGS-84 地图应用可能出现百米级偏移，请在目标地图内核对落点。",
                            "Note: Mainland map apps (e.g., Amap) align directly to GCJ-02. WGS-84 apps may offset by ~100–600 m; verify the pin before navigating.",
                        ),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            },
            dismissButton = {
                TextButton({ dialog = null }) { Text(t("取消", "Cancel")) }
            },
            confirmButton = {
                TextButton({
                    if (dialog != NavDialogState.Confirm) return@TextButton
                    val result = MapNavigationHandoff.dispatch(
                        target = target,
                        confirmed = true,
                        packageName = context.packageName,
                        isProbe = isProbe,
                        isSessionCurrent = isSessionCurrent(),
                    ) { uri ->
                        try {
                            context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(uri)))
                            true
                        } catch (_: ActivityNotFoundException) {
                            false
                        } catch (_: SecurityException) {
                            false
                        }
                    }
                    lastResult = result
                    dialog = if (result == MapNavigationResult.Launched) null else NavDialogState.Unavailable
                }) {
                    Text(if (isProbe) t("演练不可用", "Test unavailable") else t("确认并打开导航", "Open map app"))
                }
            },
        )
        NavDialogState.Unavailable -> AlertDialog(
            onDismissRequest = { dialog = null },
            title = { Text(t("无法打开地图", "Maps could not be opened")) },
            text = {
                Text(
                    when (lastResult) {
                        MapNavigationResult.BlockedInProbe -> t(
                            "无网模拟不打开外部应用。已保留当前站点，你仍可查看地址或出示卡。",
                            "External apps are disabled in offline demo. Your stop remains selected; you can still view the address or show card.",
                        )
                        MapNavigationResult.BlockedPackageOrSession -> t(
                            "当前会话或包名不允许外跳，已保留当前站点。",
                            "External launch is blocked for this session or build. Your stop stays selected.",
                        )
                        MapNavigationResult.BlockedUnverifiedTarget -> t(
                            "坐标未经核实，无法发起导航。",
                            "Unverified coordinates. Navigation is unavailable.",
                        )
                        else -> t(
                            "没有检测到可用的地图应用。已保留当前站点，你仍可查看地址或出示卡。",
                            "No compatible map app was found. Your stop remains selected; you can still view its address or show card.",
                        )
                    },
                )
            },
            confirmButton = {
                TextButton({ dialog = null }) { Text(t("返回行程地图", "Back to trip map")) }
            },
        )
    }
}
