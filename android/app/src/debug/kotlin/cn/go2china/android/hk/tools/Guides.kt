package cn.go2china.android.hk.tools

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import android.content.res.AssetManager
import androidx.compose.ui.platform.LocalContext
import cn.go2china.android.hk.commerce.CustomTabsL1Router
import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.lio.OfficialExclusiveZeroCommissionBadge
import cn.go2china.android.hk.trips.AlertChoices
import cn.go2china.android.hk.trips.InMemoryReminderScheduler
import cn.go2china.android.hk.trips.Kind
import cn.go2china.android.hk.trips.NotificationPermissionState
import cn.go2china.android.hk.trips.ProbeReminderRegistry
import cn.go2china.android.hk.trips.REMINDER_CHINA_ZONE
import cn.go2china.android.hk.trips.ReminderDeepLink
import cn.go2china.android.hk.trips.ReminderIds
import cn.go2china.android.hk.trips.ReminderRouteResult
import cn.go2china.android.hk.trips.ReminderTargetType
import cn.go2china.android.hk.trips.Roadbook
import cn.go2china.android.hk.trips.ScheduleOutcome
import cn.go2china.android.hk.trips.ScheduledReminder
import cn.go2china.android.hk.trips.Trips
import cn.go2china.android.hk.trips.messageText
import cn.go2china.android.hk.trips.rememberReminderScheduler
import cn.go2china.android.hk.trips.resolveSightBookingDeepLink
import cn.go2china.android.hk.trips.roadbookKey
import cn.go2china.android.hk.trips.statusText
import cn.go2china.android.shell.AppDestination
import com.google.gson.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException
import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.LocalDateTime
import java.time.ZoneId

internal fun readAlertChoicesFailClosed(client: HkClient, noBackupFilesDir: File): AlertChoices? = try {
    Roadbook(Trips(client), File(noBackupFilesDir, "travel-books"), ::roadbookKey).alertChoices()
} catch (_: Exception) {
    null
}

internal fun loadValidSightIds(assets: AssetManager): Set<String> = try {
    assets.open("tf105d/sights.json").bufferedReader().use { reader ->
        JsonParser.parseReader(reader).asJsonObject.rows("rules", 64).map { it.text("id") }.toSet()
    }
} catch (_: Exception) {
    emptySet()
}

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
internal fun Toolkit.Guide(page: Page, initialSightId: String? = null, initialVisitDay: String? = null) {
    when (page) {
        Page.Payment -> Payment()
        Page.Cards, Page.TaxiCards -> Phrases(taxiOnly = page == Page.TaxiCards)
        Page.Hubs -> Directory(true)
        Page.Sights -> Directory(false, initialSightId, initialVisitDay)
        Page.Reminders -> {
            val scheduler = rememberReminderScheduler(nav.isProbe)
            LaunchedEffect(client.scope, nav.isProbe) {
                if (nav.isProbe) ProbeReminderRegistry.syncAccount(client.scope)
            }
            var tick by remember(client) { mutableIntStateOf(0) }
            val permission = remember(scheduler, tick) { scheduler.permissionState() }
            val sightCount = remember(scheduler, client.scope, tick) {
                scheduler.pending(client.scope).count { it.deepLink.targetType == ReminderTargetType.SightBooking }
            }
            Note(t("通知权限：", "Notification permission: ") + permission.statusText(zh, nav.isProbe))
            Note(t("已调度本机景点放票提醒：$sightCount 条", "Scheduled sight release alerts: $sightCount"))
            if (nav.isProbe && scheduler is InMemoryReminderScheduler) {
                OutlinedButton(onClick = {
                    scheduler.simulatedPermission =
                        if (scheduler.simulatedPermission == NotificationPermissionState.Granted)
                            NotificationPermissionState.Denied else NotificationPermissionState.Granted
                    tick++
                }) {
                    Text(if (permission == NotificationPermissionState.Granted)
                        t("模拟拒绝通知权限", "Simulate permission denied") else t("模拟允许通知权限", "Simulate permission granted"))
                }
            }
            if (sightCount > 0) {
                TextButton(onClick = {
                    scheduler.pending(client.scope)
                        .filter { it.deepLink.targetType == ReminderTargetType.SightBooking }
                        .forEach { scheduler.cancel(it.id, client.scope) }
                    tick++
                }) {
                    Text(t("清空本账号景点放票提醒", "Clear sight release alerts for this account"))
                }
            }
            Entry(t("行程提醒", "Trip reminders"), t("查看本人行程与提醒设置", "Review your trip and reminder settings")) { nav.reminders() }
            Entry(t("景点预约", "Sight bookings"), t("查询规则并设置放票提醒", "Check rules and schedule release alerts")) { open(Page.Sights) }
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
private fun Toolkit.Directory(hubs: Boolean, initialExpandedId: String? = null, initialVisitDay: String? = null) {
    var query by remember { mutableStateOf("") }
    var hubFilter by remember { mutableIntStateOf(0) }
    var expanded by remember(initialExpandedId) { mutableStateOf(initialExpandedId) }
    val key = if (hubs) "places" else "rules"
    val path = if (hubs) "hubs" else "sights"
    if (hubs) {
        Tabs(listOf(t("全部", "All"), t("机场", "Airports"), t("车站", "Rail stations")), hubFilter) {
            hubFilter = it
            expanded = null
        }
    }
    OutlinedTextField(query, { query = it; expanded = null }, Modifier.fillMaxWidth(), singleLine = true,
        shape = RoundedCornerShape(18.dp), label = { Text(t("搜索城市或名称", "Search city or name")) })
    Bundled(path, { data ->
        val root = data.asJsonObject
        val reviewDays = if (hubs) DEFAULT_REVIEW_DAYS else root.int("review_days", 1..90).toLong()
        reviewDays to root.rows(key, 64)
    }) { (reviewDays, rows) ->
        val entries = rows.filter { row ->
            val typeOk = !hubs || when (hubFilter) {
                1 -> row.optional("hub_type") == "airport"
                2 -> row.optional("hub_type") == "rail"
                else -> true
            }
            val words = if (hubs) listOf(row.text("name_zh"), row.text("name_en"), row.optional("code").orEmpty(), row.text("city"))
            else listOf(row.block("name").text("zh"), row.block("name").text("en"), row.block("city").text("zh"),
                row.block("city").text("en")) + row.field("aliases").asJsonArray.map { it.asString }
            typeOk && words.any { it.contains(query.trim(), ignoreCase = true) }
        }
        if (entries.isEmpty()) Note(t("未在随包资料中找到。", "No match in the offline guide."))
        for (row in entries) {
            val id = row.text("id")
            val name = if (hubs) row.text("name_$wireLanguage") else row.block("name").text(wireLanguage)
            val subtitle = if (hubs) row.optional("code") ?: row.text("name_zh") else row.block("city").text(wireLanguage)
            Entry(name, subtitle) { expanded = if (expanded == id) null else id }
            if (expanded == id) {
                if (hubs) {
                    if (!zh) Text(row.text("name_zh"))
                    for (part in listOf("to_city", "foreigner_tips")) {
                        row.field("${part}_$wireLanguage").asJsonArray.forEach { Text(it.asString) }
                    }
                    Note(t("核对日期 ", "Checked ") + row.text("checked_on"))
                } else {
                    Sight(row, reviewDays, if (id == initialExpandedId) initialVisitDay else null)
                    TextButton(onClick = { expanded = null }) { Text(t("关闭预约指引", "Close booking guide")) }
                }
            }
        }
    }
}

@Composable
private fun Toolkit.Sight(row: JsonObject, reviewDays: Long = DEFAULT_REVIEW_DAYS, initialVisitDay: String? = null) {
    val sightId = row.text("id")
    if (CustomTabsL1Router.matchOfficialExclusive(venueId = sightId) != null) {
        OfficialExclusiveZeroCommissionBadge(language = language)
    }
    Note(t("仅供核对规则与设置放票提醒，未预约或付款。", "Guide & local release alert only. No reservation or payment has been made."))
    val checked = LocalDate.parse(row.text("checked_on"))
    if (freshRule(checked, today(), reviewDays)) {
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
            key(row.text("id")) { ReleaseGuide(row, checked, window, reviewDays, initialVisitDay) }
        }
        for (key in listOf("limits", "notes")) row.block(key).field(wireLanguage).asJsonArray.forEach { Note(it.asString) }
    } else {
        Note(t("资料待复核，放票时间请查官方渠道。", "This guide is due for review. Check the official ticket page for release times."))
    }
    Note(t("核对日期 $checked，出发前请再核实。", "Checked $checked. Confirm before visiting."))
    val official = row.block("official_channel")
    LinkButton(Link(official.block("name").text(wireLanguage), official.text("url")))
}

@Composable
private fun Toolkit.ReleaseGuide(
    row: JsonObject,
    checked: LocalDate,
    window: Long,
    reviewDays: Long = DEFAULT_REVIEW_DAYS,
    initialVisitDay: String? = null,
) {
    val sightId = row.text("id")
    val sightName = row.block("name").text(wireLanguage)
    val appContext = LocalContext.current.applicationContext
    val scope = rememberCoroutineScope()
    val scheduler = rememberReminderScheduler(nav.isProbe)
    LaunchedEffect(client.scope, nav.isProbe) {
        if (nav.isProbe) ProbeReminderRegistry.syncAccount(client.scope)
    }
    var visit by remember(initialVisitDay) {
        mutableStateOf(initialVisitDay?.let { runCatching { LocalDate.parse(it) }.getOrNull() })
    }
    var scheduleTick by remember(sightId, client.scope) { mutableIntStateOf(0) }
    var alertNotice by remember(sightId, visit) { mutableStateOf<String?>(null) }
    var working by remember(sightId, visit) { mutableStateOf(false) }
    val now = LocalDateTime.now(REMINDER_CHINA_ZONE)
    DateField(t("参观日", "Visit day"), (visit ?: now.toLocalDate()).toString()) {
        visit = LocalDate.parse(it)
        alertNotice = null
    }
    visit?.let { date ->
        val closed = row.field("closed_weekdays").takeUnless { it.isJsonNull }?.asJsonArray
        if (closed?.any { it.asString == date.dayOfWeek.name.lowercase() } == true) {
            Note(t("通常为闭馆日，请向官方确认节假日安排。", "Usually closed that day. Check the official holiday schedule."))
        }
        val release = releasePreview(checked, date, window, row.optional("release_time")?.let(LocalTime::parse), now, reviewDays)
        val message = when {
            date < now.toLocalDate() -> t("参观日已过，请重新选日期。", "This visit date has passed. Pick a new date.")
            release == null -> t("该日期的规则待复核，请查看官方渠道。", "Check the official channel for the rule on this date.")
            release.time == null -> t("预计首日 ${release.day}，未公布具体时间。", "First booking day · ${release.day}. Exact time unpublished.")
            else -> t("预计放票 ", "Expected release · ") + "${release.day} ${release.time}"
        }
        Note(message)
        if (release != null) {
            val permission = remember(scheduler, scheduleTick) { scheduler.permissionState() }
            val scheduledId = remember(client.scope, sightId, date) {
                if (client.scope.isNotBlank()) ReminderIds.forSightBooking(client.scope, sightId, date) else ""
            }
            val isScheduled = remember(scheduledId, client.scope, scheduleTick) {
                scheduledId.isNotEmpty() && scheduler.isScheduled(scheduledId, client.scope)
            }
            if (release.checkAt > now) {
                Text(t("建议查看时间 ", "Suggested time to check · ") +
                    "${release.checkAt.toLocalDate()} ${release.checkAt.toLocalTime()}" + t("（北京时间）", " (China time)"))
            }
            Note(t("通知权限：", "Notification permission: ") + permission.statusText(zh, nav.isProbe))
            if (isScheduled) {
                Text(t("已在本机调度放票提醒。", "Local release alert scheduled."), fontWeight = FontWeight.SemiBold)
                OutlinedButton(onClick = {
                    if (client.isCurrent()) {
                        scheduler.cancel(scheduledId, client.scope)
                        scheduleTick++
                        alertNotice = t("已取消放票提醒。", "Release alert cancelled.")
                    }
                }, modifier = Modifier.fillMaxWidth()) {
                    Text(t("取消放票提醒", "Cancel release alert"))
                }
                if (nav.isProbe) {
                    TextButton(enabled = !working, onClick = {
                        val pendingItem = scheduler.pending(client.scope).singleOrNull { it.id == scheduledId }
                        val raw = pendingItem?.deepLink?.encode()
                        if (raw != null) {
                            working = true
                            scope.launch {
                                try {
                                    val choices = withContext(Dispatchers.IO) {
                                        readAlertChoicesFailClosed(client, appContext.noBackupFilesDir)
                                    }
                                    if (!client.isCurrent()) {
                                        alertNotice = ScheduleOutcome.InvalidSession.messageText(zh)
                                        return@launch
                                    }
                                    if (choices == null) {
                                        alertNotice = t(
                                            "无法核对本机提醒静音设置，未模拟跳转。",
                                            "Could not verify local alert settings. Simulation refused.",
                                        )
                                        return@launch
                                    }
                                    when (val resolved = resolveSightBookingDeepLink(
                                        rawPayload = raw,
                                        currentScope = client.scope,
                                        isCurrent = client::isCurrent,
                                        mutedKinds = choices.muted,
                                        dismissedIds = choices.dismissed,
                                        validSightIds = setOf(sightId),
                                        now = Instant.now(),
                                    )) {
                                        is ReminderRouteResult.OpenSightBooking ->
                                            alertNotice = t("模拟回跳成功：已定位至「$sightName」（${resolved.visitDay}）。",
                                                "Simulated deep-link ok: opened $sightName (${resolved.visitDay}).")
                                        is ReminderRouteResult.Rejected ->
                                            alertNotice = if (zh) resolved.detailZh else resolved.detailEn
                                        is ReminderRouteResult.Navigate -> Unit
                                    }
                                } finally {
                                    working = false
                                }
                            }
                        }
                    }) {
                        Text(t("模拟通知点击回跳", "Simulate notification tap"))
                    }
                }
            } else if (release.checkAt > now) {
                OutlinedButton(enabled = !working, onClick = {
                    if (!client.isCurrent() || client.scope.isBlank()) {
                        alertNotice = ScheduleOutcome.InvalidSession.messageText(zh)
                        return@OutlinedButton
                    }
                    working = true
                    scope.launch {
                        try {
                            val choices = withContext(Dispatchers.IO) {
                                readAlertChoicesFailClosed(client, appContext.noBackupFilesDir)
                            }
                            if (!client.isCurrent() || client.scope.isBlank()) {
                                alertNotice = ScheduleOutcome.InvalidSession.messageText(zh)
                                return@launch
                            }
                            if (choices == null) {
                                alertNotice = t(
                                    "无法核对本机提醒静音设置，未调度通知。",
                                    "Could not verify local alert settings. Alert not scheduled.",
                                )
                                return@launch
                            }
                            if (Kind.booking_release in choices.muted) {
                                alertNotice = ScheduleOutcome.Muted.messageText(zh)
                                return@launch
                            }
                            val instantNow = Instant.now()
                            val triggerAt = release.checkAt.atZone(REMINDER_CHINA_ZONE).toInstant().coerceAtLeast(instantNow)
                            val expiresAt = date.plusDays(1).atStartOfDay(REMINDER_CHINA_ZONE).toInstant()
                            val reminderKey = ReminderIds.accountHash("sight/$sightId/$date")
                            val link = ReminderDeepLink.create(
                                accountScope = client.scope,
                                tripId = "sight-booking",
                                dayIndex = 1,
                                stopId = sightId,
                                reminderId = reminderKey,
                                kind = Kind.booking_release,
                                scheduledDay = date,
                                expiresAt = expiresAt,
                                targetType = ReminderTargetType.SightBooking,
                            )
                            val title = if (zh) "放票提醒 · $sightName" else "Tickets opening · $sightName"
                            val body = if (zh) "参观日 $date，建议查官方放票（北京时间）。" else "Visit $date. Check official release (China time)."
                            val item = ScheduledReminder(
                                id = scheduledId,
                                accountScopeHash = link.accountScopeHash,
                                kind = Kind.booking_release,
                                title = title.take(120),
                                body = body.take(400),
                                triggerAt = triggerAt,
                                expiresAt = expiresAt,
                                deepLink = link,
                            )
                            val outcome = scheduler.schedule(item, instantNow, REMINDER_CHINA_ZONE)
                            scheduleTick++
                            alertNotice = outcome.messageText(zh)
                        } finally {
                            working = false
                        }
                    }
                }, modifier = Modifier.fillMaxWidth()) {
                    Text(t("设置本机放票提醒", "Set local release alert"))
                }
            }
            alertNotice?.let { Note(it) }
        }
        Note(t("仅在本机设置放票提醒，未预约或付款。", "Local release alert only. No booking or payment was made."))
    }
}
