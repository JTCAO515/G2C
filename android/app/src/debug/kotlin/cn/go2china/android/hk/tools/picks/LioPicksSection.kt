package cn.go2china.android.hk.tools.picks

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material.icons.filled.ArrowDropDown
import androidx.compose.material.icons.filled.Check
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import cn.go2china.android.R
import cn.go2china.android.shell.LocalAppNavigation
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.IOException

@Composable
internal fun LioPicksSection(language: String, modifier: Modifier = Modifier) {
    val zh = language == "zh"
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        WithCatalog(zh) { catalog ->
            val store = LocalWishes.current
            key(store) { Showcase(catalog, zh, store?.target?.cityId) }
        }
    }
}

@Composable
internal fun WithCatalog(zh: Boolean, content: @Composable (List<Pick>) -> Unit) {
    val assets = LocalContext.current.assets
    val places by produceState<List<Pick>?>(null, assets) {
        value = withContext(Dispatchers.IO) {
            try {
                val artwork = assets.list("tf105h/PlaceThumbs").orEmpty().toSet()
                readPicks(assets.open(PICKS_FILE).use { it.readBytes() }, artwork)
            } catch (_: IOException) {
                emptyList()
            } catch (_: IllegalArgumentException) {
                emptyList()
            }
        }
    }
    val catalog = places
    when {
        catalog == null -> LinearProgressIndicator(Modifier.fillMaxWidth())
        catalog.isEmpty() -> Text(if (zh) "无法读取随包精选。" else "Couldn’t load the bundled picks.")
        else -> content(catalog)
    }
}

@Composable
private fun Showcase(places: List<Pick>, zh: Boolean, initialCity: String?) {
    var city by remember { mutableStateOf(initialCity) }
    var category by remember { mutableStateOf(Category.Hotels) }
    var browse by remember { mutableStateOf<Selection?>(null) }
    var opened by remember { mutableStateOf<Pick?>(null) }
    val nav = LocalAppNavigation.current
    val preview = remember(city, category, places) { places.filter(Selection(category, city)::inCity).take(5) }
    val large = LocalDensity.current.fontScale > 1.15f
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val split = maxWidth < 342.dp || large
        Column {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                Image(painterResource(R.drawable.tf105_lio_head), null, Modifier.size(28.dp))
                Text(if (zh) "Lio 精选" else "Lio’s Picks", Modifier.weight(1f).semantics { heading() },
                    style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                if (!split) CityMenu(city, cities, zh) { city = it }
                TextButton(onClick = { browse = Selection(Category.ForYou, city) }) {
                    Text(if (zh) "查看全部" else "See all")
                    Icon(Icons.AutoMirrored.Filled.ArrowForward, null, Modifier.padding(start = 3.dp).size(16.dp))
                }
            }
            if (split) CityMenu(city, cities, zh) { city = it }
        }
    }
    Segments(category, zh, inline = true) { category = it }
    if (preview.isEmpty()) {
        val name = cityLabel(city, zh)
        Text(if (zh) "${name}暂无${category.title(zh)}精选。" else "No ${category.title(zh).lowercase()} in $name yet.")
        OutlinedButton(onClick = { city = null }) { Text(cityLabel(null, zh)) }
    } else key(city, category) {
        Row(Modifier.horizontalScroll(rememberScrollState()).height(IntrinsicSize.Max),
            horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            for (place in preview) {
                PickCard(place, zh, Modifier.width(if (large) 256.dp else 210.dp).fillMaxHeight(), preview = true) { opened = place }
            }
            Surface(onClick = { browse = Selection(category, city) }, modifier = Modifier.width(148.dp).fillMaxHeight(),
                color = MaterialTheme.colorScheme.primaryContainer, shape = RoundedCornerShape(16.dp)) {
                Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp, Alignment.CenterVertically)) {
                    Icon(Icons.AutoMirrored.Filled.ArrowForward, null, tint = MaterialTheme.colorScheme.primary)
                    Text(if (zh) "查看更多${category.title(zh)}" else "See more ${category.title(zh)}",
                        style = MaterialTheme.typography.titleSmall)
                    Text(cityLabel(city, zh), style = MaterialTheme.typography.bodySmall)
                }
            }
        }
    }

    browse?.let { initial ->
        PicksPage(if (zh) "Lio 精选" else "Lio’s Picks", zh, { browse = null }) {
            Browser(places, initial, zh) { opened = it }
        }
    }
    opened?.let { place ->
        PicksPage(if (zh) "地点详情" else "Place details", zh, { opened = null }) {
            PlaceDetails(place, zh, places) {
                opened = null
                browse = null
                nav.ask(place.question(zh))
            }
        }
    }
}

@Composable
internal fun Segments(selected: Category, zh: Boolean, inline: Boolean = false, choose: (Category) -> Unit) {
    val scheme = MaterialTheme.colorScheme
    Row(Modifier.fillMaxWidth().selectableGroup().background(scheme.surfaceContainerLow, CircleShape)
        .border(1.dp, scheme.outlineVariant, CircleShape).padding(3.dp).height(IntrinsicSize.Min)) {
        for (item in Category.entries) {
            if (inline && item == Category.ForYou) continue
            val active = item == selected
            Box(Modifier.weight(1f).fillMaxHeight().heightIn(min = 48.dp).clip(CircleShape)
                .then(if (active) Modifier.background(scheme.primaryContainer) else Modifier)
                .selectable(active, role = Role.Tab) { choose(item) }.padding(horizontal = 2.dp, vertical = 6.dp),
                contentAlignment = Alignment.Center) {
                Text(item.title(zh), color = if (active) scheme.primary else scheme.onSurfaceVariant,
                    textAlign = TextAlign.Center, style = MaterialTheme.typography.labelLarge,
                    fontWeight = if (active) FontWeight.Bold else FontWeight.Medium)
            }
        }
    }
}

internal fun cityLabel(city: String?, zh: Boolean) = city?.let { cities.getValue(it)(zh) }
    ?: if (zh) "全部城市" else "All cities"

@Composable
internal fun CityMenu(city: String?, options: Map<String, Label>, zh: Boolean, select: (String?) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    Box {
        TextButton(onClick = { expanded = true }) {
            Text(cityLabel(city, zh), fontFamily = FontFamily.Serif, fontWeight = FontWeight.Bold)
            Icon(Icons.Filled.ArrowDropDown, null)
        }
        DropdownMenu(expanded, onDismissRequest = { expanded = false }) {
            for (id in listOf(null) + options.keys) {
                DropdownMenuItem(text = { Text(cityLabel(id, zh)) },
                    trailingIcon = { if (city == id) Icon(Icons.Filled.Check, null) },
                    onClick = { expanded = false; select(id) })
            }
        }
    }
}

@Composable
internal fun PicksPage(title: String, zh: Boolean, close: () -> Unit, content: @Composable () -> Unit) {
    val probe = LocalAppNavigation.current.isProbe
    Dialog(onDismissRequest = close, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxSize()) {
            Column(Modifier.safeDrawingPadding().imePadding()) {
                Row(Modifier.fillMaxWidth().padding(horizontal = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                    IconButton(onClick = close) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, if (zh) "返回" else "Back")
                    }
                    Image(painterResource(R.drawable.tf105_lio_head), null, Modifier.size(24.dp))
                    Text(title, Modifier.weight(1f).padding(6.dp).semantics { heading() }, style = MaterialTheme.typography.titleMedium)
                    if (probe) Text(if (zh) "无网模拟" else "Offline demo", Modifier.padding(end = 8.dp),
                        style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.primary)
                }
                content()
            }
        }
    }
}
