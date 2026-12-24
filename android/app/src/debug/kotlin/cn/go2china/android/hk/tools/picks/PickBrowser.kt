package cn.go2china.android.hk.tools.picks

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp

@Composable
internal fun Browser(places: List<Pick>, initial: Selection, zh: Boolean, open: (Pick) -> Unit) {
    var selection by remember { mutableStateOf(initial) }
    val category = selection.category
    val options = remember(category, places) {
        val available = places.filter(selection::inCategory).map { it.city }.toSet()
        cities.filterKeys { it in available }
    }
    val matches = remember(selection, zh, places) { selection.results(places, zh) }
    val focus = LocalFocusManager.current
    val reset = { focus.clearFocus(); selection = Selection(category) }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(start = 16.dp, end = 16.dp, bottom = 28.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item {
            CityMenu(selection.city, options, zh) { selection = selection.changeCity(it) }
            Segments(category, zh) {
                if (it != category) {
                    focus.clearFocus()
                    selection = Selection(it, selection.city)
                }
            }
        }
        if (category == Category.ForYou) {
            item {
                val title = selection.city?.let {
                    val label = cityLabel(it, zh)
                    if (zh) "$label 精选推荐" else "Top picks in $label"
                } ?: if (zh) "为你精选" else "Curated for you"
                Text(title, style = MaterialTheme.typography.titleLarge, fontFamily = FontFamily.Serif, fontWeight = FontWeight.Bold)
                Text(if (zh) "根据随包资料排序" else "From the bundled guide", style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        } else {
            item {
                Filters(places, selection, zh, reset) { selection = it }
            }
        }
        val first = matches.firstOrNull()
        if (first == null) {
            item {
                Column(Modifier.fillMaxWidth().padding(vertical = 18.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Text(when {
                        selection.recommendedOnly -> if (zh) "随包资料暂无 Lio 推荐标记。" else "No Lio Recommended badges in this guide."
                        category == Category.Hotels -> if (zh) "没找到符合条件的酒店。" else "No hotels match your filters."
                        else -> if (zh) "暂无符合条件的精选地点。" else "No picks match your filters yet."
                    })
                    TextButton(onClick = reset) { Text(if (zh) "重置筛选" else "Reset filters") }
                }
            }
        } else {
            item(key = first.id) { PickCard(first, zh, Modifier.fillMaxWidth()) { open(first) } }
            if (matches.size > 1 && category == Category.ForYou) {
                item { Text(if (zh) "更多推荐" else "More to explore", style = MaterialTheme.typography.titleMedium) }
            }
            items(matches.drop(1), key = { it.id }) { place -> Alternative(place, first, zh) { open(place) } }
        }
    }
}

private enum class Panel { Budget, More }

@Composable
private fun Filters(places: List<Pick>, selection: Selection, zh: Boolean, reset: () -> Unit, change: (Selection) -> Unit) {
    val category = selection.category
    var panel by remember(category) { mutableStateOf<Panel?>(null) }
    val focus = LocalFocusManager.current
    val choices = remember(category, selection.city, places) {
        places.filter(selection::inCity).map { it.kind }.distinct().sorted()
    }
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        key(category) {
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalAlignment = Alignment.CenterVertically) {
                if (category == Category.Hotels) {
                    FilterChip(selected = panel == Panel.Budget || selection.band != null,
                        onClick = { panel = if (panel == Panel.Budget) null else Panel.Budget },
                        label = { Text(selection.band?.let { bands.getValue(it)(zh) } ?: if (zh) "价格与星级" else "Price & stars") })
                    FilterChip(selected = panel == Panel.More || selection.keyword.isNotBlank() || selection.recommendedOnly,
                        onClick = { panel = if (panel == Panel.More) null else Panel.More },
                        label = { Text(if (zh) "筛选" else "Filters") })
                } else if (choices.size > 1) {
                    var expanded by remember { mutableStateOf(false) }
                    val label = if (category == Category.Food) Label("菜系", "Cuisine") else Label("类型", "Type")
                    Box {
                        FilterChip(selected = selection.kind != null, onClick = { expanded = true },
                            label = { Text((selection.kind?.let(kinds::getValue) ?: label)(zh) + " ▾") })
                        DropdownMenu(expanded, onDismissRequest = { expanded = false }) {
                            for (kind in listOf(null) + choices) {
                                DropdownMenuItem(text = { Text(kind?.let { kinds.getValue(it)(zh) } ?: if (zh) "全部类型" else "All types") },
                                    onClick = { expanded = false; change(selection.copy(kind = kind)) })
                            }
                        }
                    }
                }
                var sort by remember { mutableStateOf(false) }
                fun sortLabel(name: Boolean) = if (name) { if (zh) "名称" else "Name" } else if (zh) "智能排序" else "Smart sort"
                Box {
                    FilterChip(selected = selection.byName, onClick = { sort = true }, label = { Text(sortLabel(selection.byName) + " ▾") })
                    DropdownMenu(sort, onDismissRequest = { sort = false }) {
                        for (name in listOf(false, true)) {
                            DropdownMenuItem(text = { Text(sortLabel(name)) }, onClick = {
                                sort = false
                                change(selection.copy(byName = name))
                            })
                        }
                    }
                }
                TextButton(onClick = { panel = null; reset() }) { Text(if (zh) "重置" else "Reset") }
            }
        }
        when (panel) {
            Panel.Budget -> {
                Text(if (zh) "每晚参考价位 · 暂无星级信息" else "Guide ranges per night · No star information yet",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    for (band in listOf(null) + bands.keys) {
                        FilterChip(selected = selection.band == band, onClick = { change(selection.copy(band = band)) },
                            label = { Text(band?.let { bands.getValue(it)(zh) } ?: if (zh) "不限价位" else "Any price") })
                    }
                }
            }
            Panel.More -> {
                OutlinedTextField(value = selection.keyword, onValueChange = { change(selection.copy(keyword = it)) },
                    label = { Text(if (zh) "酒店名称" else "Hotel name") }, singleLine = true, modifier = Modifier.fillMaxWidth(),
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                    keyboardActions = KeyboardActions(onDone = { focus.clearFocus() }))
                Row(Modifier.fillMaxWidth().heightIn(min = 48.dp).toggleable(selection.recommendedOnly, role = Role.Switch) {
                    change(selection.copy(recommendedOnly = it))
                }, verticalAlignment = Alignment.CenterVertically) {
                    Text(if (zh) "仅 Lio 推荐" else "Lio Recommended only", Modifier.weight(1f))
                    Switch(checked = selection.recommendedOnly, onCheckedChange = null)
                }
            }
            null -> Unit
        }
    }
}

@Composable
internal fun PlaceDetails(place: Pick, zh: Boolean, catalog: List<Pick>?, ask: () -> Unit) {
    var showing by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        PickCard(place, zh, Modifier.fillMaxWidth())
        Text(when (place.category) {
            Category.Hotels -> if (zh) "每晚价位仅供参考，未查询实时房价和空房。预订前请向酒店确认。"
                else "Nightly rates are indicative. Check current prices and availability with the hotel."
            Category.Food -> if (zh) "餐饮资料来自随包指南。营业时间和食材请向店家确认。"
                else "From the bundled guide. Confirm hours and ingredients with the restaurant."
            else -> if (zh) "景点资料来自随包指南。出发前请确认开放时间和预约要求。"
                else "From the bundled guide. Check opening hours and reservation rules before visiting."
        }, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        if (catalog != null) WishAction(catalog, place, zh)
        OutlinedButton(onClick = { showing = true }, Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
            Text(if (zh) "出示中文地点名" else "Show in Chinese")
        }
        OutlinedButton(onClick = ask, Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
            if (place.category == Category.Food) {
                Text(if (zh) "问 Lio · 帮我点餐" else "Ask Lio · Help me order")
            } else {
                Text(if (zh) "问 Lio" else "Ask Lio")
            }
        }
        Text(if (zh) "只填写草稿，核对后再发送。" else "Opens a draft for you to review before sending.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    if (showing) PicksPage(if (zh) "出示中文" else "Show in Chinese", zh, { showing = false }) {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(18.dp)) {
            Text("您好，我想去", style = MaterialTheme.typography.headlineMedium)
            Surface(shape = RoundedCornerShape(20.dp), color = MaterialTheme.colorScheme.primaryContainer) {
                Column(Modifier.fillMaxWidth().padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(cities.getValue(place.city).zh, style = MaterialTheme.typography.titleLarge)
                    Text(place.name.zh, style = MaterialTheme.typography.displaySmall, fontWeight = FontWeight.Bold)
                }
            }
            Text("麻烦您帮我确认一下地点，谢谢！", style = MaterialTheme.typography.titleLarge)
            Text(place.name.en, style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}
