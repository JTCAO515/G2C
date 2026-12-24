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
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.IOException

@Composable
internal fun rememberPublicCatalog(): State<PublicMapSearch.Catalog?> {
    val assets = LocalContext.current.assets
    return produceState<PublicMapSearch.Catalog?>(null, assets) {
        value = withContext(Dispatchers.IO) {
            try {
                assets.open("tf105h/LioPlaces.v1.json").use { PublicMapSearch.Catalog(it.readBytes()) }
            } catch (_: IOException) {
                null
            } catch (_: IllegalArgumentException) {
                null
            }
        }
    }
}

private enum class SearchDialog { Preview, Unavailable }

@Composable
internal fun MapSearchButton(search: PublicMapSearch, zh: Boolean, compact: Boolean = false) {
    val context = LocalContext.current
    val probe = LocalAppNavigation.current.isProbe
    var dialog by remember(search, probe) { mutableStateOf<SearchDialog?>(null) }
    fun t(chinese: String, english: String) = if (zh) chinese else english
    Button(
        { dialog = SearchDialog.Preview },
        modifier = if (compact) Modifier.height(34.dp) else Modifier,
        contentPadding = PaddingValues(horizontal = if (compact) 10.dp else 14.dp, vertical = 0.dp),
    ) {
        Text(
            t("在地图中查找", "Search maps"),
            style = if (compact) MaterialTheme.typography.labelMedium else LocalTextStyle.current,
            maxLines = 1,
        )
    }
    when (dialog) {
        null -> Unit
        SearchDialog.Preview -> AlertDialog(
            onDismissRequest = { dialog = null },
            title = { Text(t("地图查询预览", "Map search preview")) },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(if (probe) t("无网模拟，仅预览，不打开地图应用。", "Offline demo. Preview only. No map app will open.")
                        else t("确认后仅将下方城市和公开地点名交给系统地图应用。请核对搜索结果。",
                            "Only this city and public place name will go to your map app. Check the search result."))
                    Text(t("城市", "City"), style = MaterialTheme.typography.labelMedium)
                    Text(search.city, style = MaterialTheme.typography.titleMedium)
                    Text(t("地点", "Place"), style = MaterialTheme.typography.labelMedium)
                    Text(search.name, style = MaterialTheme.typography.titleMedium)
                }
            },
            dismissButton = { TextButton({ dialog = null }) { Text(t("取消", "Cancel")) } },
            confirmButton = {
                TextButton({
                    if (dialog != SearchDialog.Preview) return@TextButton
                    dialog = null
                    val opened = search.openConfirmed(context.packageName, probe) { uri ->
                        try {
                            context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(uri)))
                            true
                        } catch (_: ActivityNotFoundException) {
                            false
                        } catch (_: SecurityException) {
                            false
                        }
                    }
                    if (!opened) dialog = SearchDialog.Unavailable
                }) {
                    Text(if (probe) t("查看可用性", "Check availability") else t("确认并打开地图", "Open map app"))
                }
            },
        )
        SearchDialog.Unavailable -> AlertDialog(
            onDismissRequest = { dialog = null },
            title = { Text(t("无法打开地图", "Maps could not be opened")) },
            text = {
                Text(if (probe) t("无网模拟不打开外部应用。你仍可手选地点或出示已有地址。",
                    "External apps are off in the offline demo. You can still choose a stop or show its address.")
                else t("没有可用的地图应用。你仍可手选地点或出示已有地址。",
                    "No map app is available. You can still choose a stop or show its address."))
            },
            confirmButton = { TextButton({ dialog = null }) { Text(t("返回行程地图", "Back to trip map")) } },
        )
    }
}
