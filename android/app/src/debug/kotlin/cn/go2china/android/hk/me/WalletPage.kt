package cn.go2china.android.hk.me

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.Alignment
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import cn.go2china.android.shell.AppDestination
import cn.go2china.android.shell.LocalAppNavigation
import java.io.IOException
import java.security.GeneralSecurityException
import java.security.KeyStore
import java.security.ProviderException
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import kotlinx.coroutines.*

internal fun walletKey(slot: String,create: Boolean): SecretKey {
    val keys = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
    if (keys.containsAlias(slot)) return keys.getKey(slot,null) as? SecretKey ?: throw WalletFailure()
    if (!create) throw WalletFailure()
    return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore").apply {
        init(KeyGenParameterSpec.Builder(slot,KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).setKeySize(256).build())
    }.generateKey()
}

internal suspend fun localWallet(block: () -> Wallet): Wallet? = withContext(Dispatchers.IO) {
    try { block() }
    catch (_: IOException) { null }
    catch (_: GeneralSecurityException) { null }
    catch (_: ProviderException) { null }
    catch (_: SecurityException) { null }
}

private fun CardKind.heading(zh: Boolean) = when (this) {
    CardKind.FOOD -> if (zh) "过敏与忌口" else "Allergies & food limits"
    CardKind.PHRASE -> if (zh) "常用短句" else "Saved phrases"
}

@Composable
internal fun WalletPage(api: MeApi,language: String,store: WalletStore,onCount: (Int?) -> Unit,onBack: () -> Unit) {
    val zh = language == "zh"
    val nav = LocalAppNavigation.current
    fun t(en: String,ch: String) = if (zh) ch else en
    var archive by remember { mutableStateOf<Wallet?>(null) }
    var busy by remember { mutableStateOf(true) }
    var issue by remember { mutableStateOf(false) }
    var shown by remember { mutableStateOf<PocketCard?>(null) }
    var editing by remember { mutableStateOf<CardKind?>(null) }
    var original by remember { mutableStateOf<PocketCard?>(null) }
    var deleting by remember { mutableStateOf<PocketCard?>(null) }
    var clearing by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    fun close() {
        when {
            shown != null -> shown = null
            editing != null -> editing = null
            else -> onBack()
        }
    }
    suspend fun reload(next: Wallet? = null) {
        val before = archive
        val result = localWallet { if (next == null) store.read() else store.commit(requireNotNull(before),next) }
        if (!api.current()) return
        busy = false
        issue = result == null
        archive = result
        onCount(result?.cards?.size)
        if (result != null) editing = null
    }
    fun update(next: Wallet?) {
        if (busy || !api.current()) return
        busy = true
        scope.launch { reload(next) }
    }
    LaunchedEffect(store) { reload() }
    BackHandler { close() }
    if (!api.current()) return
    val display = shown
    val kind = editing
    val snapshot = archive
    if (display != null) {
        DisplayFace(display.face(),language) { shown = null }
        return
    }
    MeDetail(if (kind == null) t("My Cards","我的卡片") else kind.heading(zh), language,::close) {
        if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
        if (issue) {
            Text(t("Couldn’t verify the cards on this device. Reload before editing.",
                "暂时无法核对本机卡片，重新读取后再编辑。"),color = MaterialTheme.colorScheme.error)
            Button(onClick = { update(null) },enabled = !busy) { Text(t("Reload","重新读取")) }
        }
        if (snapshot != null && kind != null) {
            CardForm(kind,original,zh,busy) { update(snapshot.save(it)) }
        } else if (snapshot != null) {
            Text(t("Stored on this device only. Never uploaded to the cloud.","仅保存在本机，不上传云端。"))
            MeSurface {
                Text(t("Hotel","酒店"),style = MaterialTheme.typography.titleMedium)
                Text(t("Open your roadbook to show your confirmed hotel to the driver.",
                    "从本人路书打开已确认的酒店，出示给司机。"))
                OutlinedButton(onClick = { nav.open(AppDestination.Roadbook) }) {
                    Text(t("Hotel & roadbook","住宿与路书"))
                }
            }
            for (type in listOf(CardKind.FOOD,CardKind.PHRASE)) {
                val entries = snapshot.cards.filter { it.kind == type }
                MeSurface {
                    Text(type.heading(zh),style = MaterialTheme.typography.titleMedium)
                    Text(when (type) {
                        CardKind.FOOD -> t("Only items you confirm yourself are saved here.","只保存你本人确认的条目。")
                        CardKind.PHRASE -> t("Open saved phrases offline in large Chinese.","离线也能用中文大字出示。")
                    },style = MaterialTheme.typography.bodyMedium)
                    entries.forEach { card ->
                        HorizontalDivider()
                        Text(card.title(zh),fontWeight = FontWeight.Bold)
                        Button(enabled = !busy,onClick = { shown = card },modifier = Modifier.fillMaxWidth()) {
                            Text(t("Show full screen","全屏出示"))
                        }
                        Row {
                            TextButton(enabled = !busy,onClick = { original = card; editing = type }) { Text(t("Edit","编辑")) }
                            TextButton(enabled = !busy,onClick = { deleting = card }) { Text(t("Delete","删除")) }
                        }
                    }
                    val limit = when (type) { CardKind.PHRASE -> 100; CardKind.FOOD -> 20 }
                    if (entries.size < limit) OutlinedButton(onClick = { original = null; editing = type },
                        enabled = !busy,modifier = Modifier.fillMaxWidth()) {
                        Text(when (type) {
                            CardKind.PHRASE -> t("New phrase card","新建短句卡")
                            CardKind.FOOD -> t("New allergy or food card","新建过敏/忌口卡")
                        })
                    }
                }
            }
            if (snapshot.cards.isNotEmpty())
                TextButton(onClick = { clearing = true },enabled = !busy) { Text(t("Clear saved cards","清空已保存的卡片")) }
        }
    }
    val target = deleting
    if (snapshot != null && (clearing || target != null)) AlertDialog(
        onDismissRequest = { clearing = false; deleting = null },
        title = { Text(if (clearing) t("Clear all saved cards?","清空全部已保存的卡片？") else t("Delete this card?","删除这张卡片？")) },
        text = { Text(if (clearing) t("Your saved hotel stays. Phrases and food cards will be removed from this device.",
            "只移除本机短句和过敏忌口卡，保留酒店。") else t("This removes the card from this device.","这会把该卡片从这台手机上移除。")) },
        dismissButton = { TextButton(onClick = { clearing = false; deleting = null }) { Text(t("Cancel","取消")) } },
        confirmButton = { TextButton(onClick = {
            update(if (target == null) snapshot.clearSaved() else snapshot.remove(target))
            clearing = false
            deleting = null
        }) { Text(t("Delete","删除"),color = MaterialTheme.colorScheme.error) } })
}

@Composable
private fun CardForm(kind: CardKind,original: PocketCard?,zh: Boolean,busy: Boolean,save: (PocketCard) -> Unit) {
    fun t(en: String,ch: String) = if (zh) ch else en
    val key = remember { original?.key ?: id() }
    var titleZh by remember { mutableStateOf(original?.titleZh.orEmpty()) }
    var titleEn by remember { mutableStateOf(original?.titleEn.orEmpty()) }
    var chinese by remember { mutableStateOf(original?.zh.orEmpty()) }
    var english by remember { mutableStateOf(original?.en.orEmpty()) }
    var selected by remember { mutableStateOf(original?.foods.orEmpty().toSet()) }
    var confirmed by remember { mutableStateOf(false) }
    if (kind == CardKind.PHRASE) {
        Field(chinese,t("Chinese text (required)","中文大字（必填）"),240) { chinese = it }
        Field(english,t("English meaning (optional)","英文释义（选填）"),320) { english = it }
    }
    if (kind == CardKind.FOOD) {
        Field(titleZh,t("Label (optional)","卡片名称（选填）"),60) { titleZh = it; titleEn = it }
        for (allergy in listOf(true,false)) {
            Text(if (allergy) t("Food allergies","食物过敏") else t("Food preferences","饮食忌口"),
                style = MaterialTheme.typography.titleMedium)
            Food.entries.filter { (it.request == null) == allergy }.forEach { food ->
                Row(Modifier.fillMaxWidth().heightIn(min = 48.dp).toggleable(food in selected) { choose ->
                    confirmed = false
                    selected = if (choose) selected + food else selected - food
                },verticalAlignment = Alignment.CenterVertically) {
                    Checkbox(food in selected,onCheckedChange = null)
                    Text(if (zh) food.zh else food.en,Modifier.padding(start = 10.dp))
                }
            }
        }
        Text(if (zh) WARNING_ZH else WARNING_EN)
    } else {
        Field(titleZh,t("Chinese title (optional)","中文标题（选填）"),60) {
            titleZh = it; confirmed = false
        }
        Field(titleEn,t("English title (optional)","英文标题（选填）"),60) {
            titleEn = it; confirmed = false
        }
    }
    if (kind != CardKind.PHRASE) Row(Modifier.fillMaxWidth().heightIn(min = 48.dp).toggleable(confirmed) { confirmed = it },
        verticalAlignment = Alignment.CenterVertically) {
        Checkbox(confirmed,onCheckedChange = null)
        Text(t("I have checked these items myself","我已本人核对上述条目"),Modifier.padding(start = 10.dp))
    }
    val candidate = try {
        PocketCard(key,kind,titleZh.trim(),titleEn.trim(),chinese.trim(),english.trim(),selected,confirmed)
    } catch (_: IllegalArgumentException) { null }
    if (confirmed && candidate == null) Text(t("Check your selection.",
        "请核对所选条目。"),color = MaterialTheme.colorScheme.error)
    Button(enabled = candidate != null && !busy,onClick = { candidate?.let(save) },modifier = Modifier.fillMaxWidth()) {
        Text(t("Save to this device","保存到本机"))
    }
}

@Composable
internal fun Field(value: String,label: String,limit: Int,onChange: (String) -> Unit) {
    OutlinedTextField(value,{ if (it.codePointCount(0,it.length) <= limit) onChange(it) },
        label = { Text(label) },singleLine = limit <= 60,modifier = Modifier.fillMaxWidth())
}

@Composable
private fun DisplayFace(face: Face,language: String,close: () -> Unit) {
    val view = LocalView.current
    DisposableEffect(view) {
        val old = view.keepScreenOn
        view.keepScreenOn = true
        onDispose { view.keepScreenOn = old }
    }
    Column(Modifier.fillMaxSize().background(Color.White).verticalScroll(rememberScrollState()).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(22.dp)) {
        OutlinedButton(onClick = close) { Text(if (language == "zh") "完成" else "Done",color = Color.Black) }
        Text(face.zh,fontSize = 32.sp,lineHeight = 45.sp,fontWeight = FontWeight.Bold,color = Color.Black)
        if (face.note) Text(WARNING_ZH,color = Color(0xff88222c),fontSize = 21.sp,lineHeight = 31.sp)
        HorizontalDivider()
        if (face.en.isNotBlank()) Text(face.en,fontSize = 19.sp,lineHeight = 27.sp,color = Color.DarkGray)
        if (face.note) Text(WARNING_EN,color = Color(0xff88222c))
    }
}
