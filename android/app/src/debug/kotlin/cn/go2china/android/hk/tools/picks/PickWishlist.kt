package cn.go2china.android.hk.tools.picks

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.shell.AppDestination
import cn.go2china.android.shell.LocalAppNavigation
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.IOException
import javax.crypto.SecretKey

internal val LocalWishes = staticCompositionLocalOf<WishStore?> { null }

@Composable
internal fun PickWishes(
    client: HkClient, target: WishTarget?, key: (String, Boolean) -> SecretKey, content: @Composable () -> Unit,
) {
    val context = LocalContext.current.applicationContext
    val store = remember(client, target) {
        target?.let { WishStore(client, it, { context.noBackupFilesDir }, key) }
    }
    DisposableEffect(store) { onDispose { store?.close() } }
    CompositionLocalProvider(LocalWishes provides store, content = content)
}

@Composable
private fun WithWishes(
    zh: Boolean, places: List<Pick>, openTrips: () -> Unit,
    content: @Composable (WishList, Map<String, Pick>, (Pick) -> Unit) -> Unit,
) {
    val store = LocalWishes.current
    if (store == null) {
        Text(if (zh) "请先在行程读取当前出行，再使用本机想去清单。"
            else "Load your current journey in Trips before using the wishlist on this device.")
        OutlinedButton(onClick = openTrips) { Text(if (zh) "打开行程" else "Open Trips") }
        return
    }
    key(store) {
        val catalog = remember(places) { places.associateBy { it.id } }
        val scope = rememberCoroutineScope()
        var list by remember { mutableStateOf<WishList?>(null) }
        var busy by remember { mutableStateOf(false) }
        var failed by remember { mutableStateOf(false) }
        fun update(place: Pick?) {
            if (busy) return
            busy = true
            failed = false
            list = null
            scope.launch {
                try {
                    list = withContext(Dispatchers.IO) {
                        if (place == null) store.read(catalog) else store.add(place, catalog)
                    }
                } catch (_: IOException) {
                    failed = true
                } finally {
                    busy = false
                }
            }
        }
        LaunchedEffect(store) { update(null) }
        val current = list
        when {
            failed -> {
                Text(if (zh) "无法确认本机清单，请重新读取后核对。" else "Couldn’t confirm your local wishlist. Reload it to check.",
                    color = MaterialTheme.colorScheme.error)
                OutlinedButton(onClick = { update(null) }) { Text(if (zh) "重新读取" else "Reload") }
            }
            current == null -> LinearProgressIndicator(Modifier.fillMaxWidth())
            else -> {
                Text(if (current.target.tripId == null) {
                    if (zh) "个人想去清单 · 仅保存在本机" else "Personal wishlist · On this device only"
                } else {
                    if (zh) "当前行程的本机清单 · 不改动行程安排" else "Local wishlist for this trip · Your itinerary stays unchanged"
                }, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                content(current, catalog) { update(it) }
            }
        }
    }
}

@Composable
internal fun WishAction(places: List<Pick>, place: Pick, zh: Boolean) {
    val nav = LocalAppNavigation.current
    var opened by remember { mutableStateOf(false) }
    WithWishes(zh, places, { nav.open(AppDestination.Trips) }) { list, _, add ->
        when (list.status(place)) {
            WishStatus.Available -> Button(onClick = { add(place) }, modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
                Text(if (zh) "加入想去清单" else "Save to wishlist")
            }
            WishStatus.InTrip -> Text(if (zh) "已在行程中" else "Already in your itinerary")
            WishStatus.Saved -> Text(if (zh) "已加入想去清单" else "Saved to wishlist", color = MaterialTheme.colorScheme.tertiary)
            WishStatus.Full -> Text(if (zh) "清单或行程已满，无法添加。" else "Your wishlist or trip is full.")
        }
        TextButton(onClick = { opened = true }) { Text(if (zh) "查看想去清单" else "View wishlist") }
    }
    if (opened) PickWishlist(if (zh) "zh" else "en") { opened = false }
}

@Composable
internal fun PickWishlist(language: String, onClose: () -> Unit) {
    val zh = language == "zh"
    val nav = LocalAppNavigation.current
    val trips = { onClose(); nav.open(AppDestination.Trips) }
    key(LocalWishes.current) {
        PicksPage(if (zh) "想去清单" else "Wishlist", zh, onClose) {
            Column(Modifier.fillMaxSize().padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                WithCatalog(zh) { places ->
                    WithWishes(zh, places, trips) { list, catalog, _ ->
                        var opened by remember { mutableStateOf<Pick?>(null) }
                        LazyColumn(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                            if (list.ids.isEmpty()) item {
                                Text(if (zh) "还没有收藏。可在 Lio 精选的地点详情里添加。"
                                    else "Your list is empty. Save a place from Lio’s Picks.")
                            }
                            items(list.ids, key = { it }) { id ->
                                val place = catalog.getValue(id)
                                PickCard(place, zh, Modifier.fillMaxWidth()) { opened = place }
                            }
                        }
                        OutlinedButton(onClick = trips, modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
                            Text(if (zh) "打开行程" else "Open Trips")
                        }
                        opened?.let { place ->
                            PicksPage(if (zh) "地点详情" else "Place details", zh, { opened = null }) {
                                PlaceDetails(place, zh, catalog = null) {
                                    onClose()
                                    nav.ask(place.question(zh))
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
