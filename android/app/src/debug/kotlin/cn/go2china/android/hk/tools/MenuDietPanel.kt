package cn.go2china.android.hk.tools

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.findViewTreeLifecycleOwner
import cn.go2china.android.hk.lio.AllergyCrossContaminationBanner
import cn.go2china.android.hk.lio.BrightFaceFullscreenDialog
import cn.go2china.android.hk.lio.NonClinicalDisclaimerBanner
import cn.go2china.android.hk.me.Food
import cn.go2china.android.hk.me.MenuDietCards
import cn.go2china.android.hk.trips.BrightFaceShowCard
import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale

private fun Food.label(zh: Boolean): String {
    val text = if (zh) this.zh else en
    return if (request != null) text else if (zh) "${text}过敏" else "$text allergy"
}

private fun MenuChoices.summary(zh: Boolean) =
    (foods.map { it.label(zh) } + notes.map { if (zh) it.zh else it.en }).joinToString(if (zh) "、" else " · ")

@Composable
internal fun Toolkit.MenuDietPanel(diet: MenuDiet,enabled: Boolean) {
    var editing by remember(diet) { mutableStateOf(false) }
    var walletImportOpen by remember(diet) { mutableStateOf(false) }
    val lifecycle = LocalView.current.findViewTreeLifecycleOwner()?.lifecycle
    DisposableEffect(lifecycle,diet) {
        val listener = LifecycleEventObserver { _,event ->
            if (event == Lifecycle.Event.ON_STOP) {
                editing = false
                walletImportOpen = false
                diet.clear()
            }
        }
        lifecycle?.addObserver(listener)
        onDispose {
            lifecycle?.removeObserver(listener)
            walletImportOpen = false
            diet.clear()
        }
    }
    if (!diet.current(client)) return
    val choices = diet.choices
    OutlinedButton(onClick = { editing = true },enabled = enabled,modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
        Text(if (choices.empty) t("饮食偏好与过敏 · 选填","Diet & allergies · Optional")
            else t("修改本餐选择","Edit this meal’s choices"))
    }
    OutlinedButton(
        onClick = { walletImportOpen = true },
        enabled = enabled,
        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
    ) {
        Text(t("从本人卡包显式导入忌口/过敏卡（默认关闭）","Import diet/allergy card from My Cards (off by default)"))
    }
    if (!choices.empty) {
        if (diet.importedFromWallet) {
            Note(t("已从本人卡包临时导入（仅本餐本地核对，换号或重选图片自动清空）",
                "Temporarily imported from My Cards (this meal only; cleared on account switch or new photo)"))
        }
        Text(choices.summary(zh),fontWeight = FontWeight.Medium)
        TextButton(onClick = { diet.clear() },enabled = enabled) {
            Text(if (diet.importedFromWallet) t("取消导入并清空","Clear imported choices")
                else t("清除本餐选择","Clear meal choices"))
        }
    }
    Note(t("只在本机核对，不随菜单上传，也不会自动读取或回写卡包。","Checked on this device only. Never sent with the menu, auto-read or saved to My Cards."))
    if (editing) DietEditor(diet) { editing = false }
    if (walletImportOpen) ChooseDietCard(onCancel = { walletImportOpen = false }) { foods ->
        diet.importFromWallet(client,foods)
        walletImportOpen = false
    }
}

@Composable
private fun Toolkit.DietEditor(diet: MenuDiet,close: () -> Unit) {
    var draft by remember { mutableStateOf(diet.choices) }
    var wallet by remember { mutableStateOf(false) }
    if (wallet) {
        ChooseDietCard(onCancel = { wallet = false }) { foods ->
            diet.importFromWallet(client,foods)
            draft = diet.choices
            wallet = false
            close()
        }
    } else AlertDialog(
        onDismissRequest = close,
        title = { Text(t("本餐需要避开什么？","What do you avoid?")) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()),verticalArrangement = Arrangement.spacedBy(5.dp)) {
                Note(t("只用于本餐核对。向店员出示前还需确认。","For this meal only. You’ll confirm again before showing staff."))
                OutlinedButton({ wallet = true }) { Text(t("从我的卡片选择","Choose from My Cards")) }
                for (allergy in listOf(false,true)) {
                    Text(if (allergy) t("过敏","Allergies") else t("饮食偏好","Diet"),fontWeight = FontWeight.Bold)
                    Food.entries.filter { (it.request == null) == allergy }.forEach { food ->
                        DietToggle(food.label(zh),food in draft.foods) { draft = draft.toggle(food) }
                    }
                }
                Text(t("其他要求","Other requests"),fontWeight = FontWeight.Bold)
                MenuNote.entries.forEach { note ->
                    DietToggle(if (zh) note.zh else note.en,note in draft.notes) { draft = draft.toggle(note) }
                }
            }
        },
        dismissButton = { TextButton(close) { Text(t("取消","Cancel")) } },
        confirmButton = { TextButton({
            diet.choose(client,draft)
            close()
        }) { Text(t("用于本餐核对","Apply to this meal")) } },
    )
}

@Composable
private fun DietToggle(label: String,selected: Boolean,onToggle: () -> Unit) {
    Row(Modifier.fillMaxWidth().heightIn(min = 48.dp).toggleable(selected) { onToggle() },
        verticalAlignment = Alignment.CenterVertically) {
        Checkbox(selected,onCheckedChange = null)
        Text(label,Modifier.padding(start = 10.dp))
    }
}

@Composable
private fun Toolkit.ChooseDietCard(onCancel: () -> Unit,use: (Set<Food>) -> Unit) {
    val context = LocalContext.current
    var permitted by remember { mutableStateOf(false) }
    var cards by remember { mutableStateOf<List<Set<Food>>?>(null) }
    var failed by remember { mutableStateOf(false) }
    var selected by remember { mutableStateOf<Set<Food>?>(null) }
    if (permitted) LaunchedEffect(client) {
        val result = MenuDietCards(client,context.noBackupFilesDir).readForThisMeal()
        if (client.isCurrent()) {
            cards = result
            failed = result == null
        }
    }
    AlertDialog(
        onDismissRequest = onCancel,
        title = { Text(t("我的饮食卡","My food cards")) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()),verticalArrangement = Arrangement.spacedBy(10.dp)) {
                val options = cards
                when {
                    !permitted -> Text(t("允许本次在本机打开我的卡包？只列出本人已确认的饮食选项。选用一张卡将替换本餐选择，不会修改原卡。",
                        "Open My Cards on this device for this meal? Only confirmed food choices will appear. Using a card replaces this meal’s choices and leaves the card unchanged."))
                    failed -> Text(t("无法核对本机卡包，请返回手动选择。","Can’t verify this wallet. Go back to choose manually."))
                    options == null -> LinearProgressIndicator()
                    options.isEmpty() -> Text(t("暂无已确认的饮食卡。可在「我的 → 我的卡片」中添加。",
                        "No confirmed food cards. Add one in Me → My Cards."))
                    else -> options.forEachIndexed { index,foods ->
                        FilterChip(selected = selected === foods,onClick = { selected = foods },
                            label = { Text("${index+1} · " + MenuChoices(foods).summary(zh)) },
                            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp))
                    }
                }
            }
        },
        dismissButton = { TextButton(onCancel) { Text(t("取消","Cancel")) } },
        confirmButton = {
            if (!permitted) TextButton(onClick = { if (client.isCurrent()) permitted = true }) {
                Text(t("仅本次打开","Open this time"))
            } else if (!cards.isNullOrEmpty()) TextButton(onClick = {
                if (client.isCurrent()) selected?.let(use)
            },enabled = selected != null) { Text(t("选用此卡","Use this card")) }
        },
    )
}

@Composable
internal fun Toolkit.MenuDietStaff(diet: MenuDiet,order: MenuOrder) {
    val choices = diet.choices
    val locale = G2CLocale.normalize(language)
    var review by remember(order,choices) { mutableStateOf<MenuReview?>(null) }
    var face by remember(order,choices) { mutableStateOf<StaffMenu?>(null) }
    var allergyOnlyBrightFace by remember(order,choices) { mutableStateOf(false) }
    fun cancel() {
        diet.cancel()
        review = null
        face = null
        allergyOnlyBrightFace = false
    }
    if (!diet.current(client)) return
    Note(t("先核对菜名、数量与价格，再请店员确认酱料、高汤、共用锅具和油。不能确认时请另选。",
        "Check dishes, quantities and prices. Ask about sauces, stock, shared cookware and oil. If uncertain, choose another dish."))
    OutlinedButton(onClick = { review = diet.review(client,order) }) { Text(t("向店员出示","Show staff")) }
    review?.let { pending ->
        AlertDialog(onDismissRequest = ::cancel,title = { Text(t("确认本次出示内容","Review before showing staff")) },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()),verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(order.chinese)
                    Text(t("以下个人选择会显示给店员。","Staff will see these personal choices."),fontWeight = FontWeight.Bold)
                    Text(pending.choices.summary(zh))
                    AllergyCrossContaminationBanner(language = language)
                    NonClinicalDisclaimerBanner(language = language)
                }
            },
            dismissButton = { TextButton(::cancel) { Text(t("取消","Cancel")) } },
            confirmButton = { TextButton({
                face = diet.confirm(client,order,pending)
                review = null
            }) { Text(t("确认并出示","Confirm & show")) } })
    }
    face?.let { shown ->
        val allergenNames = remember(choices) { choices.foods.filter { it.request == null }.map { it.zh } }
        val dietRequests = remember(choices) {
            choices.foods.mapNotNull { it.request } +
                MenuNote.entries.filter { it in choices.notes }.map { it.zh }
        }
        val menuBrightFace = remember(shown, order, allergenNames, dietRequests) {
            BrightFaceShowCard.forMenuOrder(
                dishesZh = order.chinese,
                allergenNamesZh = allergenNames,
                dietRequestsZh = dietRequests,
            )
        }
        val allergyBrightFace = remember(allergenNames, dietRequests) {
            BrightFaceShowCard.forAllergy(
                allergenNamesZh = allergenNames,
                dietRequestsZh = dietRequests,
            )
        }
        when {
            menuBrightFace != null -> {
                BrightFaceFullscreenDialog(
                    card = menuBrightFace,
                    language = language,
                    onDismiss = ::cancel,
                )
            }
            allergyOnlyBrightFace && allergyBrightFace != null -> {
                BrightFaceFullscreenDialog(
                    card = allergyBrightFace,
                    language = language,
                    onDismiss = ::cancel,
                )
            }
            else -> {
                AlertDialog(
                    onDismissRequest = ::cancel,
                    title = { Text(t("无法生成纯中文完整点菜卡", "Cannot build pure-Chinese full order card")) },
                    text = {
                        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            Text(G2CCopy.brightFaceNonChineseNotice(locale))
                            Text(
                                t("为避免遗漏菜品，未自动删减含外文字符的菜名；您仍可单独出示已确认的纯中文过敏/忌口卡。",
                                    "No dish was dropped automatically; you can still show your confirmed pure-Chinese allergy/diet card."),
                                style = MaterialTheme.typography.bodySmall,
                            )
                        }
                    },
                    confirmButton = {
                        if (allergyBrightFace != null) {
                            TextButton(onClick = { allergyOnlyBrightFace = true }) {
                                Text(G2CCopy.brightFaceFullscreenButton(locale))
                            }
                        }
                    },
                    dismissButton = {
                        TextButton(onClick = ::cancel) { Text(G2CCopy.closeButton(locale)) }
                    },
                )
            }
        }
    }
}

// Travel-side hints only. Never append inferred ingredients to the confirmed staff card.
@Composable
internal fun Toolkit.DishDietCheck(diet: MenuDiet,dish: Dish) {
    if (!diet.current(client)) return
    val selected = diet.choices.foods
    if (selected.isEmpty()) return
    val groups = selected.groupBy(dish::dietFlag)
    for (flag in MenuDietFlag.entries) {
        val foods = groups[flag] ?: continue
        val message = dish.dietNotice(flag,foods,zh)
        if (flag == MenuDietFlag.UNVERIFIED) Note(message)
        else Text(message,color = MaterialTheme.colorScheme.error,
            fontWeight = if (flag == MenuDietFlag.CHECK) FontWeight.Normal else FontWeight.SemiBold,
            style = MaterialTheme.typography.bodyMedium)
    }
    if (selected.any { it.request == null }) {
        AllergyCrossContaminationBanner(language = language)
        NonClinicalDisclaimerBanner(language = language)
    }
}
