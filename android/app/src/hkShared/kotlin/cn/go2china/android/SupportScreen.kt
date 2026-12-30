package cn.go2china.android

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.lio.BrightFaceFullscreenDialog
import cn.go2china.android.hk.lio.EmergencyHighContrastCard
import cn.go2china.android.hk.trips.BrightFaceHelpKind
import cn.go2china.android.hk.trips.BrightFaceShowCard
import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import cn.go2china.android.journey.*
import java.io.IOException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

private enum class SupportPage { Home, Cards, Embassy, Consulate }
private data class Office(val name: String, val translation: String, val address: String?, val phone: String?)
private data class Phone(val label: String, val number: String)

// Source: the bundled TestFlight 105 directories. No live contact or location query.
private fun offices(context: Context, embassy: Boolean): List<Office> {
    val name = if (embassy) "tf105d/embassies.json" else "tf105/consulates.json"
    val bytes = context.assets.open(name).use { it.readBytes() }
    val root = if (embassy) response(bytes).field("embassies") else {
        val payload = bytes.decodeToString(throwOnInvalidSequence = true)
        response("""{"items":$payload}""".encodeToByteArray()).field("items")
    }
    require(root.isJsonArray)
    return root.asJsonArray.map { element ->
        val row = element.obj()
        if (embassy) {
            val title = row.field("name").obj()
            Office(title.text("zh"), title.text("en"), row.get("address")?.obj()?.get("zh")?.asString,
                row.get("phone")?.asString?.takeIf { it.matches(Regex("""\+?[0-9]{3,18}""")) })
        } else {
            Office(row.text("name_zh"), row.text("name_en"), row.get("address_zh")?.asString, null)
        }
    }
}

@Composable
internal fun SupportScreen(zh: Boolean, probe: Boolean, language: String = if (zh) "zh" else "en") {
    val context = LocalContext.current
    val locale = G2CLocale.normalize(language)
    val isZh = locale == G2CLocale.ZH
    var page by remember { mutableStateOf(SupportPage.Home) }
    var card by remember { mutableStateOf<BrightFaceShowCard?>(null) }
    var phone by remember { mutableStateOf<Phone?>(null) }
    var unavailable by remember { mutableStateOf(false) }
    val home = page == SupportPage.Home
    BackHandler(!home) { page = SupportPage.Home }
    if (home) {
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(18.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp)) {
            item {
                EmergencyHighContrastCard(
                    language = language,
                    onSelectNumber = { label, number -> phone = Phone(label, number) },
                )
            }
            item {
                Group {
                    Option(G2CCopy.supportShowLocal(locale)) { page = SupportPage.Cards }
                    Option(G2CCopy.supportEmbassies(locale)) { page = SupportPage.Embassy }
                    Option(G2CCopy.supportConsulates(locale)) { page = SupportPage.Consulate }
                }
            }
            item { Text(G2CCopy.supportAdditionalLinesTitle(locale), style = MaterialTheme.typography.titleMedium) }
            item {
                Group {
                    for (line in listOf(
                        Phone(G2CCopy.supportCityServicesLine(locale), "12345"),
                        Phone(G2CCopy.supportConsumerComplaintsLine(locale), "12315"),
                    )) {
                        Option(line.label, line.number) { phone = line }
                    }
                }
            }
            item {
                Text(G2CCopy.emergencyDisclaimer(locale), style = MaterialTheme.typography.bodySmall)
            }
        }
    } else key(page) {
        var search by remember { mutableStateOf("") }
        var failed by remember { mutableStateOf(false) }
        val cards = page == SupportPage.Cards
        val rows by produceState<List<Office>?>(null) {
            if (cards) return@produceState
            try {
                value = withContext(Dispatchers.IO) { offices(context, page == SupportPage.Embassy) }
            } catch (_: IOException) {
                failed = true
            } catch (_: IllegalArgumentException) {
                failed = true
            }
        }
        Column(Modifier.fillMaxSize().padding(horizontal = 18.dp)) {
            TextButton(onClick = { page = SupportPage.Home }) { Text(G2CCopy.supportBackAll(locale)) }
            if (!cards) OutlinedTextField(search, { search = it }, Modifier.fillMaxWidth(),
                placeholder = { Text(G2CCopy.supportSearchPlaceholder(locale)) }, singleLine = true)
            val matches = rows?.filter { it.name.contains(search, true) || it.translation.contains(search, true) ||
                it.address?.contains(search, true) == true }
            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(vertical = 12.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp)) {
                when {
                    cards -> items(listOf(
                        BrightFaceHelpKind.GENERAL to G2CCopy.pick(locale, "General help", "一般求助", "一般的な助け", "일반 도움", "Aide générale", "Ayuda general", "Общая помощь", "Allgemeine Hilfe"),
                        BrightFaceHelpKind.LANGUAGE to G2CCopy.pick(locale, "Language help", "语言协助", "言葉のサポート", "언어 도움", "Aide linguistique", "Ayuda con el idioma", "Языковая помощь", "Sprachhilfe"),
                        BrightFaceHelpKind.MEDICAL to G2CCopy.pick(locale, "Medical help", "就医求助", "医療の助け", "의료 도움", "Aide médicale", "Ayuda médica", "Медицинская помощь", "Medizinische Hilfe"),
                        BrightFaceHelpKind.POLICE to G2CCopy.pick(locale, "Police help", "警方协助", "警察への相談", "경찰 도움", "Aide de la police", "Ayuda de la policía", "Помощь полиции", "Polizeihilfe"),
                    )) { (helpKind, label) ->
                        val brightFace = remember(helpKind) { BrightFaceShowCard.forHelp(helpKind) }
                        Group { Option(label, brightFace.mainZh.take(18) + "…") { card = brightFace } }
                    }
                    failed -> item { Text(G2CCopy.supportDirectoryError(locale)) }
                    matches == null -> item { CircularProgressIndicator() }
                    matches.isEmpty() -> item { Text(G2CCopy.supportNoMatches(locale)) }
                    else -> items(matches) { office ->
                        Group {
                            SelectionContainer {
                                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                    Text(if (isZh) office.name else office.translation, fontWeight = FontWeight.SemiBold)
                                    if (!isZh) Text(office.name, style = MaterialTheme.typography.bodyMedium)
                                    office.address?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
                                }
                            }
                            office.phone?.let { number ->
                                Option(number) { phone = Phone(if (isZh) office.name else office.translation, number) }
                            }
                        }
                    }
                }
            }
        }
    }
    card?.let { brightFace ->
        BrightFaceFullscreenDialog(card = brightFace, language = language) { card = null }
    }
    phone?.let { line ->
        AlertDialog(onDismissRequest = { phone = null }, title = { Text(line.label) },
            text = { Text(line.number, style = MaterialTheme.typography.headlineMedium) },
            confirmButton = {
                if (!probe) TextButton(onClick = {
                    try {
                        context.startActivity(Intent(Intent.ACTION_DIAL, Uri.fromParts("tel", line.number, null)))
                    } catch (_: ActivityNotFoundException) {
                        unavailable = true
                    }
                    phone = null
                }) { Text(G2CCopy.supportOpenDialer(locale)) }
            },
            dismissButton = { TextButton(onClick = { phone = null }) { Text(G2CCopy.closeButton(locale)) } })
    }
    if (unavailable) AlertDialog(onDismissRequest = { unavailable = false },
        text = { Text(G2CCopy.supportNoDialer(locale)) },
        confirmButton = { TextButton(onClick = { unavailable = false }) { Text(G2CCopy.okButton(locale)) } })
}
