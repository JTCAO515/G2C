package cn.go2china.android.hk.tools

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.platform.LocalContext
import cn.go2china.android.shell.AppDestination
import com.google.gson.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.IOException
import java.time.LocalDate
import java.time.LocalTime
import java.time.LocalDateTime
import java.time.ZoneId

/** Read only bundled 105 resources. No fallback to a remote catalogue. */
@Composable
internal fun <T : Any> Toolkit.Bundled(path: String, parse: (JsonElement) -> T, content: @Composable (T) -> Unit) {
    val assets = LocalContext.current.assets
    key(path) {
        var data by remember { mutableStateOf<T?>(null) }
        var failed by remember { mutableStateOf(false) }
        LaunchedEffect(path) {
            data = try {
                withContext(Dispatchers.IO) {
                    assets.open("tf105d/$path.json").bufferedReader().use { parse(JsonParser.parseReader(it)) }
                }
            } catch (_: IOException) {
                failed = true
                null
            } catch (_: JsonParseException) {
                failed = true
                null
            }
        }
        if (failed) Note(t("无法读取随包资料。", "Bundled guide unavailable."))
        else data?.let { content(it) } ?: LinearProgressIndicator(Modifier.fillMaxWidth())
    }
}

@Composable
internal fun Toolkit.Guide(page: Page) {
    when (page) {
        Page.Payment -> Payment()
        Page.Cards, Page.TaxiCards -> Phrases(taxiOnly = page == Page.TaxiCards)
        Page.Hubs -> Directory(true)
        Page.Sights -> Directory(false)
        Page.Reminders -> {
            Entry(t("行程提醒", "Trip reminders"), t("查看本人行程与提醒设置", "Review your trip and reminder settings")) { nav.reminders() }
            Entry(t("景点预约", "Sight bookings")) { open(Page.Sights) }
        }
        Page.Help -> {
            Entry(t("紧急求助与使领馆", "Emergency numbers and embassies"),
                t("查看电话与联系地址", "See phone numbers and addresses")) { nav.open(AppDestination.Help) }
            Entry(t("求助出示卡", "Show a help card"), t("给身边的人看中文大字", "Show a Chinese phrase in large type")) { open(Page.Cards) }
            Entry(t("我在哪里", "Where am I?"), t("输入坐标查询中文地址", "Find a Chinese address from coordinates")) { request(Tool.Reverse) }
        }
        else -> Unit
    }
}

@Composable
private fun Toolkit.Payment() {
    var provider by remember { mutableIntStateOf(0) }
    Tabs(listOf(t("支付宝", "Alipay"), t("微信支付", "Weixin Pay")), provider) { provider = it }
    val alipay = provider == 0
    val steps = listOf(
        t("在官方 App 开通", "Set up the official app") to
            t("安装官方 App，按页面提示登录或注册。填写手机号时选择正确的国家或地区区号。",
                "Install the official app and follow its sign-in or registration prompts. Choose the country code for your mobile number."),
        t("找到银行卡入口", "Find bank cards") to if (alipay)
            t("支付宝 → 我的 → 银行卡", "Alipay → Me → Bank Cards") else
            t("微信 → 我 → 服务 → 钱包 → 银行卡", "WeChat → Me → Services → Wallet → Bank Cards"),
        t("绑定境外银行卡", "Add your international card") to
            t("在官方 App 里选择添加或绑定银行卡，核对卡片资料并按发卡行提示完成验证。",
                "Use Add Card or Link a Card in the official app. Confirm your card details and follow the issuer’s verification prompts."),
        t("按提示完成验证", "Finish any verification") to
            t("如果官方 App 要求实名，请按其提示填写支持的证件信息。看到绑卡成功提示后，再用这张卡支付。",
                "If asked, verify your identity in the official app. Check its confirmation before relying on the card."),
    )
    steps.forEachIndexed { i, (title, detail) ->
        Text("${i + 1}   $title", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
        Note(detail)
    }
    LinkButton(Link(t("官方指南", "Official guide"), if (alipay)
        "https://english.beijing.gov.cn/latest/specials/essentialtipsfornewarrivals/paymentservices/202408/t20240830_3785647.html"
        else "https://www.tenpayglobal.com/en/consumption/wechat/"))
    var help by remember { mutableStateOf(false) }
    Entry(t("收不到验证码或绑卡失败？", "Missing a code or card rejected?")) { help = !help }
    if (help) Note(t("核对区号、手机号、证件类型和姓名。仍未解决，请联系发卡行或支付平台的官方客服。",
        "Check your country code, phone number, ID type and name. Contact the issuer or the payment app’s support if verification fails."))
}

@Composable
private fun Toolkit.Phrases(taxiOnly: Boolean) {
    val titles = linkedMapOf("help" to t("求助", "Help"), "dining" to t("点菜", "Dining"), "directions" to t("问路", "Directions"),
        "taxi" to t("打车", "Taxis"), "shopping" to t("购物", "Shopping"), "healthcare" to t("看病", "Seeing a doctor"),
        "business" to t("商务", "Business"))
    var category by remember { mutableIntStateOf(0) }
    var show by remember { mutableStateOf<Pair<String, String>?>(null) }
    if (!taxiOnly) Tabs(titles.values.toList(), category) { category = it }
    val id = if (taxiOnly) "taxi" else titles.keys.elementAt(category)
    Bundled("phrases", { data ->
        data.asJsonArray.map { row -> row.asJsonArray.map { it.asString } }
    }) { phrases ->
        for (row in phrases.filter { it.first().startsWith("$id-") }) {
            Entry(t(row[1], row[2]), t(row[2], row[1])) { show = row[1] to row[2] }
        }
    }
    Entry(t("我的卡包", "My cards"), t("前往「我的」查看卡包，不会自动保存。", "Open Me to find your cards. Nothing is saved automatically.")) { nav.open(AppDestination.Me) }
    show?.let { (chinese, english) ->
        AlertDialog(onDismissRequest = { show = null },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(16.dp)) {
                    Text(chinese, style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold)
                    Text(english)
                }
            }, confirmButton = {
                TextButton(onClick = { show = null }) { Text(t("完成", "Done")) }
            }, dismissButton = {
                TextButton(onClick = { request(Tool.Speak, Field.Source to "zh", Field.Words to chinese) }) {
                    Text(t("朗读", "Read aloud"))
                }
            })
    }
}

@Composable
private fun Toolkit.Directory(hubs: Boolean) {
    var query by remember { mutableStateOf("") }
    var expanded by remember { mutableStateOf<String?>(null) }
    val key = if (hubs) "places" else "rules"
    val path = if (hubs) "hubs" else "sights"
    OutlinedTextField(query, { query = it; expanded = null }, Modifier.fillMaxWidth(), singleLine = true,
        shape = RoundedCornerShape(18.dp), label = { Text(t("搜索城市或名称", "Search city or name")) })
    Bundled(path, { data -> data.asJsonObject.rows(key, 64) }) { rows ->
        val entries = rows.filter { row ->
            val words = if (hubs) listOf(row.text("name_zh"), row.text("name_en"), row.optional("code").orEmpty(), row.text("city"))
            else listOf(row.block("name").text("zh"), row.block("name").text("en"), row.block("city").text("zh"),
                row.block("city").text("en")) + row.field("aliases").asJsonArray.map { it.asString }
            words.any { it.contains(query.trim(), ignoreCase = true) }
        }
        if (entries.isEmpty()) Note(t("未在随包资料中找到。", "No match in the offline guide."))
        for (row in entries) {
            val id = row.text("id")
            val name = if (hubs) row.text("name_$language") else row.block("name").text(language)
            val subtitle = if (hubs) row.optional("code") ?: row.text("name_zh") else row.block("city").text(language)
            Entry(name, subtitle) { expanded = if (expanded == id) null else id }
            if (expanded == id) {
                if (hubs) {
                    if (!zh) Text(row.text("name_zh"))
                    for (part in listOf("to_city", "foreigner_tips")) {
                        row.field("${part}_$language").asJsonArray.forEach { Text(it.asString) }
                    }
                    Note(t("核对日期 ", "Checked ") + row.text("checked_on"))
                } else {
                    Sight(row)
                    TextButton(onClick = { expanded = null }) { Text(t("关闭预约指引", "Close booking guide")) }
                }
            }
        }
    }
}

@Composable
private fun Toolkit.Sight(row: JsonObject) {
    Note(t("仅供核对规则，未预约或付款。", "Guide only. No reservation or payment has been made."))
    val checked = LocalDate.parse(row.text("checked_on"))
    if (freshRule(checked, today())) {
        Text(when (row.text("requirement")) {
            "required" -> t("需要预约", "Booking required")
            "not_required" -> t("无需提前预约", "No advance booking required")
            else -> t("可预约或现场购票", "Book ahead or buy on site")
        }, fontWeight = FontWeight.Bold)
        row.field("window_days").takeUnless { it.isJsonNull }?.asInt?.let {
            Text(t("预约窗口约 $it 天", "Booking window · $it days"))
        }
        row.optional("release_time")?.let { Text(t("放票时间 ", "Ticket release ") + it + t("（北京时间）", " (China time)")) }
        val window = row.field("window_days").takeUnless { it.isJsonNull }?.asLong
        if (window != null && row.text("requirement") != "not_required") {
            key(row.text("id")) { ReleaseGuide(row, checked, window) }
        }
        for (key in listOf("limits", "notes")) row.block(key).field(language).asJsonArray.forEach { Note(it.asString) }
    } else {
        Note(t("资料待复核，放票时间请查官方渠道。", "This guide is due for review. Check the official ticket page for release times."))
    }
    Note(t("核对日期 $checked，出发前请再核实。", "Checked $checked. Confirm before visiting."))
    val official = row.block("official_channel")
    LinkButton(Link(official.block("name").text(language), official.text("url")))
}

@Composable
private fun Toolkit.ReleaseGuide(row: JsonObject, checked: LocalDate, window: Long) {
    var visit by remember { mutableStateOf<LocalDate?>(null) }
    val now = LocalDateTime.now(ZoneId.of("Asia/Shanghai"))
    DateField(t("参观日", "Visit day"), (visit ?: now.toLocalDate()).toString()) { visit = LocalDate.parse(it) }
    visit?.let { date ->
        val closed = row.field("closed_weekdays").takeUnless { it.isJsonNull }?.asJsonArray
        if (closed?.any { it.asString == date.dayOfWeek.name.lowercase() } == true) {
            Note(t("通常为闭馆日，请向官方确认节假日安排。", "Usually closed that day. Check the official holiday schedule."))
        }
        val release = releasePreview(checked, date, window, row.optional("release_time")?.let(LocalTime::parse), now)
        val message = when {
            date < now.toLocalDate() -> t("参观日已过，请重新选日期。", "This visit date has passed. Pick a new date.")
            release == null -> t("该日期的规则待复核，请查看官方渠道。", "Check the official channel for the rule on this date.")
            release.time == null -> t("预计首日 ${release.day}，未公布具体时间。", "First booking day · ${release.day}. Exact time unpublished.")
            else -> t("预计放票 ", "Expected release · ") + "${release.day} ${release.time}"
        }
        Note(message)
        if (release != null && release.checkAt > now) {
            Text(t("建议查看时间 ", "Suggested time to check · ") +
                "${release.checkAt.toLocalDate()} ${release.checkAt.toLocalTime()}" + t("（北京时间）", " (China time)"))
        }
        Note(t("仅预览，没有设置通知、预约或付款。", "Preview only. No alert, booking or payment was made."))
    }
}
