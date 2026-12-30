package cn.go2china.android.hk.trips

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.core.*
import cn.go2china.android.hk.trips.map.LocationConsentFeature
import cn.go2china.android.hk.trips.map.TripMapScreen
import cn.go2china.android.journey.*
import cn.go2china.android.shell.*
import java.io.File
import java.io.IOException
import java.security.GeneralSecurityException
import java.time.DateTimeException
import java.time.LocalDateTime
import kotlinx.coroutines.*

internal class Prompt(
    val title: String, val description: String, val accept: String? = null,
    val updateJourney: Boolean = true, val apply: () -> String,
)

internal data class ActiveTripMap(val guide: TripGuide, val day: Int?, val fromSaved: Boolean)

internal fun resolveActiveTripMap(
    api: Trips,
    isSessionCurrent: Boolean,
    page: TripPage,
    hasReview: Boolean,
    unresolved: Boolean,
    mapShown: Boolean,
    mapDay: Int?,
    activeGuide: TripGuide?,
    savedMapGuide: TripGuide?,
): ActiveTripMap? {
    if (!isSessionCurrent) return null
    if (mapShown) {
        val plan = activeGuide?.takeIf { it.owner === api } ?: return null
        return ActiveTripMap(plan, mapDay, fromSaved = false)
    }
    if (page == TripPage.Library && !hasReview && !unresolved) {
        val saved = savedMapGuide?.takeIf { it.owner === api } ?: return null
        return ActiveTripMap(saved, day = null, fromSaved = true)
    }
    return null
}

// Only collapse two identical bilingual pairs in the label. The reviewed Location stays untouched.
internal fun Location.reviewName(): String {
    val parts = name.split(" / ")
    return if (parts.size == 4 && parts[0].isNotBlank() && parts[1].isNotBlank() &&
        parts[0] == parts[2] && parts[1] == parts[3]) "${parts[0]} / ${parts[1]}" else name
}

@Composable
internal fun HkTripsScreen(
    client: HkClient,
    language: String,
    timeline: ((Int) -> TripTimeline)? = null,
    pendingDeepLink: String? = null,
    onConsumeDeepLink: () -> Unit = {},
) = key(client) {
    val api = remember { Trips(client) }
    val journey = remember { Journey(api) }
    val nav = LocalAppNavigation.current
    val directory = LocalContext.current.noBackupFilesDir
    val vault = remember(api) { Roadbook(api, File(directory, "travel-books"), ::roadbookKey) }
    val zh = language == "zh"
    val scope = rememberCoroutineScope()
    var now by remember { mutableStateOf(LocalDateTime.now()) }
    var page by remember { mutableStateOf(TripPage.Home) }
    var planESession by remember(client) { mutableStateOf(TripPlanESession(accountScope = client.scope)) }
    var segment by remember { mutableStateOf(Segment.Today) }
    var selectedTrip by remember { mutableStateOf<String?>(null) }
    var mapDay by remember { mutableStateOf<Int?>(null) }
    var mapShown by remember { mutableStateOf(false) }
    var savedMapGuide by remember(client) { mutableStateOf<TripGuide?>(null) }
    var focus by remember { mutableStateOf<ReminderTarget?>(null) }
    var guide by remember { mutableStateOf<TripGuide?>(null) }
    var copy by remember { mutableStateOf<OfflineCopy?>(null) }
    var savedHotels by remember { mutableStateOf<List<HotelCard>>(emptyList()) }
    val assets = LocalContext.current.assets
    val places = remember(assets) { lazy {
        RecapPlaces(assets.open("tf105h/LioPlaces.v1.json").use { it.readBytes() })
    } }
    var visits by remember { mutableStateOf<VisitPage?>(null) }
    var stampKeys by remember { mutableStateOf<Set<String>>(emptySet()) }
    var bookFailure by remember { mutableStateOf(false) }
    var hotel by remember { mutableStateOf<HotelTarget?>(null) }
    var driver by remember { mutableStateOf<DriverPlace?>(null) }
    fun t(zh: String, en: String) = if (language == "zh") zh else en
    val unknown = t("结果未知，请查原动作。不要重新提交。", "Result unknown. Check the original action before doing anything else.")
    val updated = t("已收到保存回执，请重新读取出行。", "Saved. Read the journey again for the latest details.")
    val invalid = t("无法核实版本或内容，请重新读取。", "Could not verify this version. Read again.")
    var message by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var prompt by remember { mutableStateOf<Prompt?>(null) }
    var current by remember { mutableStateOf<Current?>(null) }
    var selected by remember { mutableStateOf<Offer?>(null) }
    var review by remember { mutableStateOf<Review?>(null) }
    var title by remember { mutableStateOf("") }
    var unresolved by remember { mutableStateOf(api.scope in api.journal.pending.keys || api.scope in api.journal.journeys.keys) }

    fun status(outcome: Outcome): String = when (outcome) {
        Outcome.Loaded, Outcome.ReviewReady -> ""
        Outcome.ReadCurrent -> t("已收到回执，请核对最新版本。", "Receipt received. Check the latest version.")
        Outcome.Verified -> t("已核对保存后的行程", "Saved itinerary verified")
        Outcome.Superseded -> t("当前行程已有更新", "The itinerary has changed since this action.")
        Outcome.CheckOriginal -> unknown
        is Outcome.Rejected -> when (outcome.reason) {
            "stale", "version" -> t("行程已变更，本次修改未保存。请重新读取并核对。", "The trip changed. Nothing was saved. Read the latest version and review again.")
            "expired" -> t("提议已过期，未保存。请重新读取。", "This proposal expired. Nothing was saved. Read again.")
            else -> t("未保存，请重新读取。", "Not saved. Read the journey again.")
        }
        Outcome.Invalid, Outcome.Ignored, Outcome.Denied -> invalid
        Outcome.Busy -> t("服务繁忙，未保存。请稍后重新读取。", "Busy. Nothing saved. Read again later.")
    }

    fun runTask(updateJourney: Boolean = false, block: () -> String) {
        if (busy || !client.isCurrent()) return
        busy = true
        prompt = null
        message = t("正在核对…", "Checking…")
        if (updateJourney) {
            current = null
            guide = null
            visits = null
            stampKeys = emptySet()
            review = null
            title = ""
            focus = null
            mapShown = false
            savedMapGuide = null
        }
        scope.launch {
            try {
                val result = withContext(Dispatchers.IO) { block() }
                if (client.isCurrent()) {
                    if (updateJourney) {
                        current = journey.view
                        review = journey.review
                        guide = journey.guide?.takeIf { current?.trip?.revision == it.revision || it.format == "structured.3" }
                        val trip = guide
                        val phase = TripPlanEPhase.resolve(trip?.start, trip?.end, now.toLocalDate())
                        planESession = planESession.sync(
                            tripId = trip?.revision?.tripId,
                            accountScope = client.scope,
                            phase = phase,
                            hasTrip = trip != null,
                        )
                        if (selectedTrip != trip?.revision?.tripId && (current != null || trip != null)) {
                            selectedTrip = trip?.revision?.tripId
                            segment = when (planESession.activeSegment(phase, trip != null)) {
                                TripPlanESegment.FULL_PLAN -> Segment.Itinerary
                                TripPlanESegment.NOW -> Segment.Today
                            }
                        }
                        if (review != null) page = TripPage.Home
                    }
                    message = result
                }
            } catch (error: CancellationException) {
                throw error
            } catch (error: TripFailure) {
                message = when (error.status) {
                    401, 403 -> t("当前账号无法访问。", "Access denied.")
                    404 -> t("此功能未开放或未找到记录。", "Feature unavailable or record not found.")
                    409 -> if (error.alreadyImported)
                        t("这趟出行已导入过，请重新读取。", "Already imported for this journey. Read again.")
                    else t("版本冲突，请重新读取。", "Conflict. Read again.")
                    else -> t("暂时无法核对。", "Unable to check right now.") + " HTTP ${error.status}"
                }
            } catch (error: NotSaved) {
                message = when (error.reason) {
                    "busy" -> t("服务繁忙，未保存。", "Busy. Not saved.")
                    else -> t("未保存，请重新读取。", "Not saved. Read again.")
                }
            } catch (error: Unresolved) {
                message = unknown
            } catch (error: GeneralSecurityException) {
                message = t("无法解锁本机副本。", "Couldn’t unlock your private copy.")
            } catch (error: java.security.ProviderException) {
                message = t("设备安全存储不可用。", "Secure storage is unavailable.")
            } catch (error: IOException) {
                message = t("无法读取或核实结果。请检查连接或本机存储。", "Result unavailable. Check your connection or local storage.")
            } catch (error: IllegalArgumentException) {
                message = invalid
            } catch (error: IllegalStateException) {
                message = invalid
            } catch (error: DateTimeException) {
                message = invalid
            } finally {
                unresolved = api.scope in api.journal.pending.keys || api.scope in api.journal.journeys.keys
                busy = false
            }
        }
    }

    fun read(block: () -> String) = runTask(block = block)
    @Composable fun action(label: String, click: () -> Unit) {
        OutlinedButton(click, Modifier.fillMaxWidth().heightIn(min = 48.dp), enabled = !busy) { Text(label) }
    }
    fun location(value: Location) = t("第 ${value.day} 天", "Day ${value.day}") + " · " +
        (value.time ?: t("时间待定", "Time TBD")) + "\n" + value.reviewName()

    fun refresh() = runTask(true) { status(journey.refresh()) }
    fun open(destination: TripPage) {
        if (busy) return
        if (destination != TripPage.Library) savedMapGuide = null
        page = destination
        message = ""
        if (destination == TripPage.Book) {
            copy = null
            savedHotels = emptyList()
            bookFailure = true
            read {
                val cards = vault.savedHotels()
                if (client.isCurrent()) savedHotels = cards
                val found = vault.open()
                if (client.isCurrent()) { copy = found; bookFailure = false }
                ""
            }
        }
    }
    fun fullMap(day: Int?) {
        if (guide == null) {
            message = t("请先读取已保存的出行。", "Read your saved journey first.")
        } else {
            savedMapGuide = null
            mapDay = day
            mapShown = true
        }
    }
    fun showHotel(plan: TripGuide, city: GuideCity) {
        read {
            val card = vault.loadHotel(plan, city)
            if (client.isCurrent()) hotel = HotelTarget(plan, city, card)
            ""
        }
    }
    fun showStop(stop: GuideStop) {
        if (stop.zh.containsHan()) driver = DriverPlace(stop.zh, stop.address, stop.point != null)
        else message = t("这站没有可出示的中文名称。", "This stop has no Chinese name to show.")
    }
    fun selectStop(day: GuideDay, stop: GuideStop) {
        if (stop.point != null) fullMap(day.number) else showStop(stop)
    }
    fun goToStop(target: ReminderTarget) {
        api.active()
        focus = target
        segment = Segment.Itinerary
        page = TripPage.Home
    }

    LaunchedEffect(client) {
        if (nav.isProbe && !unresolved && nav.tool != AppDestination.Roadbook) refresh()
        while (true) {
            delay(30_000)
            now = LocalDateTime.now()
        }
    }
    LaunchedEffect(pendingDeepLink, busy, review, unresolved) {
        if (pendingDeepLink != null && !busy && review == null && !unresolved && page != TripPage.Alerts) {
            page = TripPage.Alerts
        }
    }
    LaunchedEffect(page, review, unresolved) {
        if (page != TripPage.Library || review != null || unresolved) savedMapGuide = null
    }
    var sharedTripNotice by remember(client) { mutableStateOf<String?>(null) }
    LaunchedEffect(nav.remindersRequested, nav.tool, nav.appLinkSharedTripSlug, busy) {
        val sharedSlug = nav.appLinkSharedTripSlug
        if (sharedSlug != null) {
            sharedTripNotice = cn.go2china.android.i18n.G2CCopy.sharedTripBanner(
                sharedSlug,
                cn.go2china.android.i18n.G2CLocale.normalize(language),
            )
            nav.consumeAppLinkSharedTripSlug()
        }
        if (!busy && nav.remindersRequested) {
            open(TripPage.Alerts)
            nav.consumeReminders()
        } else if (!busy && nav.tool == AppDestination.Roadbook) {
            open(TripPage.Book)
            nav.consumeTool()
        }
    }
    BackHandler(enabled = page != TripPage.Home || review != null) {
        if (!busy) {
            if (review != null) { review = null; selected = null }
            else open(TripPage.Home)
        }
    }
    val plan = guide
    val points = remember(plan, zh) { plan?.mapPoints(zh).orEmpty() }
    val today = now.toLocalDate()
    LaunchedEffect(plan, segment, page, today) {
        if (plan != null && segment == Segment.Itinerary && page == TripPage.Home &&
            review == null && !unresolved && !busy && plan.start != null && plan.end != null && today in plan.start..plan.end) {
            val previousMessage = message
            read {
                val records = vault.arrivals(plan, java.time.ZoneId.systemDefault())
                if (client.isCurrent() && journey.guide === plan) stampKeys = records.map { it.key }.toSet()
                previousMessage
            }
        }
    }
    val colors = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize().background(Brush.verticalGradient(
        listOf(colors.primaryContainer.copy(alpha = .5f), colors.surface, colors.surface), endY = 680f))) {
        TripHeader(page, zh, plan?.caption(zh) ?: t("全部行程", "All trips"), busy || review != null || unresolved,
            ::open, ::refresh)
        if (page == TripPage.Home && review == null && !unresolved) {
            TripSwitch(zh, segment, busy, {
                if (it == Segment.Map) {
                    planESession = planESession.openMapOverlay()
                    fullMap(null)
                } else {
                    val chosen = if (it == Segment.Itinerary) TripPlanESegment.FULL_PLAN else TripPlanESegment.NOW
                    planESession = planESession.select(chosen)
                    segment = it
                    focus = null
                    message = ""
                }
            }, language = language)
        }
        val banner = if (review != null) t("请核对重新计算的改动", "Review the recalculated change") else message
        if (banner.isNotEmpty()) Text(banner, Modifier.padding(horizontal = 16.dp, vertical = 6.dp), color = colors.primary)
        sharedTripNotice?.let { noticeText ->
            Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp), verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                Text(noticeText, Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = colors.primary)
                TextButton({ sharedTripNotice = null }, modifier = Modifier.heightIn(min = 48.dp)) {
                    Text(cn.go2china.android.i18n.G2CCopy.closeButton(cn.go2china.android.i18n.G2CLocale.normalize(language)))
                }
            }
        }
        if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
        key(page, segment, focus, review, unresolved) {
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp)) {
                val shown = current
                val card = review
                when {
                    unresolved -> {
                        Text(t("有一笔操作待核对，不会自动重发。", "An action needs verification. It will not be resent."))
                        action(t("核对原动作和当前版本", "Check original action and current version")) {
                            runTask(true) {
                                if (api.scope in api.journal.pending.keys) {
                                    val recovered = api.recover()
                                    if (recovered is Long) t("已核对原回执 · 第 $recovered 版", "Original receipt verified · v$recovered")
                                    else t("原操作已核对，请重新读取。", "Original action verified. Read again.")
                                } else status(journey.refresh())
                            }
                        }
                    }
                    card != null -> {
                        val change = card.change
                        val summary = buildString {
                            appendLine(location(change.before))
                            appendLine("↓")
                            appendLine(location(change.after))
                            if (change.timeCleared) appendLine(t("原时间将清除", "The time will be cleared"))
                            if ("user" in change.marks) appendLine(t("将改动你定下的地点", "Changes a stop you chose"))
                            if ("tombstone" in change.marks) appendLine(t("会加回你删过的地点", "Restores a removed stop"))
                        }
                        Card { Text(summary, Modifier.padding(16.dp)) }
                        val expired = remember(card) { mutableStateOf(card.expires <= api.clock()) }
                        LaunchedEffect(card) {
                            while (!expired.value) {
                                delay(java.time.Duration.between(api.clock(), card.expires).toMillis().coerceIn(1L, 30_000L))
                                expired.value = card.expires <= api.clock()
                            }
                        }
                        if (expired.value) {
                            Hint(t("此确认已过期。请重新读取并核对。", "Confirmation expired. Read again to review the latest changes."))
                            action(t("读取当前出行", "Read current journey"), ::refresh)
                        } else action(t("确认这次替换", "Confirm replacement")) { runTask(true) { status(journey.accept(card)) } }
                        if (!expired.value) selected?.let { offer ->
                            action(t("拒绝提议", "Decline suggestion")) {
                                prompt = Prompt(t("拒绝提议", "Decline suggestion"), summary) {
                                    journey.decline(offer).confirm()
                                    t("已拒绝提议，请重新读取。", "Declined. Read the journey again.")
                                }
                            }
                        }
                        action(t("取消", "Cancel")) { review = null; selected = null }
                    }
                    page == TripPage.Library -> AllTrips(
                        api, vault, language, busy, timeline, ::read,
                        confirm = { prompt = it },
                        onOpenMap = { selectedGuide ->
                            if (client.isCurrent() && selectedGuide.owner === api) {
                                mapShown = false
                                savedMapGuide = selectedGuide
                            }
                        },
                    )
                    page == TripPage.Book -> {
                        if (savedHotels.isNotEmpty()) {
                            SectionTitle(t("本人确认的酒店司机卡 · 不含预订状态", "Hotel driver cards · No booking status"))
                            for (card in savedHotels) action(card.name) {
                                driver = DriverPlace(card.name, card.address, true)
                            }
                        }
                        BookPage(copy, plan, zh, busy, bookFailure && !busy,
                        keep = {
                            if (plan != null) prompt = Prompt(
                                t("保存到本机", "Save on device"),
                                t("保存行程、地点、备注和当时本人标记已订的酒店名，替换本机旧路书。司机卡单独保存。",
                                    "Replace your local copy with this itinerary, stops, notes and hotel names you marked booked. Driver cards are saved separately."),
                                updateJourney = false,
                            ) {
                                val saved = vault.keep(journey, plan)
                                if (client.isCurrent()) copy = saved
                                t("已核对本机副本。", "Offline copy verified.")
                            }
                        },
                        remove = { saved ->
                            prompt = Prompt(t("移除离线路书？", "Remove offline roadbook?"),
                                t("只移除本机这份副本。", "Only this local copy will be removed."), updateJourney = false) {
                                vault.removeCopy(saved)
                                copy = null
                                t("已移除本机副本。", "Offline copy removed.")
                            }
                        },
                        retry = { open(TripPage.Book) }, hotel = ::showHotel, select = ::showStop)
                    }
                    page == TripPage.Alerts -> TripReminderPanel(
                        api, journey, vault, plan, language,
                        busy, ::read, ::refresh, { prompt = it }, ::goToStop,
                        pendingDeepLink = pendingDeepLink,
                        onConsumeDeepLink = onConsumeDeepLink,
                    )
                    page == TripPage.Manage && plan?.format == "structured.3" -> {
                        Hint(t("这是旧版日历行程，仅可阅读和离线保存。", "This older itinerary is available for reading and offline use."))
                        action(t("离线路书", "Offline roadbook")) { open(TripPage.Book) }
                    }
                    page == TripPage.Manage && shown?.journeyId != null -> {
                        val trip = shown.trip
                        SectionTitle(trip?.title ?: t("当前出行", "Current journey"))
                        JourneyExtras(journey, shown, language == "zh", busy, ::read) { prompt = it }
                        if (trip != null) {
                            OutlinedTextField(title, { title = it }, Modifier.fillMaxWidth(), enabled = !busy,
                                label = { Text(t("新行程名称", "New title")) }, singleLine = true)
                            if (title.isNotBlank() && title != trip.title) action(t("修改名称", "Rename")) {
                                val next = title
                                prompt = Prompt(t("修改名称", "Rename"), "${trip.title} → $next") {
                                    journey.rename(next).confirm()
                                    updated
                                }
                            }
                            if (trip.revision.version > 1) action(t("撤销最新版本", "Undo latest revision")) {
                                prompt = Prompt(t("撤销最新版本", "Undo latest revision"),
                                    trip.title + t(" · 将上个版本的内容另存为新版本", " · Restore the previous contents as a new version")) {
                                    journey.undo().confirm()
                                    updated
                                }
                            }
                        }
                        action(t("结束这趟出行", "End journey")) {
                            prompt = Prompt(t("结束这趟出行", "End journey"),
                                t("此出行将不再是当前出行。", "This journey will no longer be active.")) {
                                journey.end().confirm()
                                updated
                            }
                        }
                    }
                    plan == null -> if (!busy) {
                        val start: (() -> Unit)? = if (shown != null && shown.journeyId == null) ({
                            prompt = Prompt(t("新建出行", "Start a journey"),
                                t("将创建当前出行，可能会复制默认会话中的行程。", "This may copy the itinerary from your default conversation.")) {
                                journey.ensure().confirm()
                                updated
                            }
                        }) else null
                        EmptyHome(zh, shown != null, shown?.journeyId != null, busy, ::refresh, start) { open(TripPage.Book) }
                        if (shown?.journeyId != null) action(t("管理出行", "Manage journey")) { open(TripPage.Manage) }
                    }
                    segment == Segment.Today -> {
                        Today(plan, now, language, points, ::fullMap, { showHotel(plan, it) }, ::selectStop,
                            { segment = Segment.Itinerary }, { open(TripPage.Alerts) }, { open(TripPage.Book) }, ::showStop,
                            recap = {
                                read {
                                    val recap = vault.visitPage(journey, plan, java.time.ZoneId.systemDefault(), places.value)
                                    if (client.isCurrent() && journey.guide === plan) visits = recap
                                    ""
                                }
                            })
                        if (shown?.offers?.isNotEmpty() == true) action(t("查看待确认修改", "Review proposed changes")) {
                            segment = Segment.Itinerary
                        }
                    }
                    else -> {
                        SectionTitle(plan.title)
                        val range = if (plan.start != null && plan.end != null)
                            "${plan.start.shortDate(zh)} – ${plan.end.shortDate(zh)}" else t("日期待定", "Dates not set")
                        Hint("$range · " + t("${plan.count} 站", "${plan.count} stops"))
                        shown?.offers?.forEachIndexed { index, offer ->
                            action(t("重新核对提议", "Review suggestion") + " ${index + 1}") {
                                selected = offer
                                runTask(true) { status(journey.preview(offer)) }
                            }
                        }
                        ItineraryCanvas(plan, zh, focus, today, false, { showHotel(plan, it) }, ::selectStop,
                            marked = stampKeys) { city, stop ->
                            val place = requireNotNull(city.stampKey(stop))
                            val zone = java.time.ZoneId.systemDefault()
                            fun showStamp(): String {
                                val cardPage = vault.visitPage(journey, plan, zone, places.value, place)
                                if (client.isCurrent() && journey.guide === plan) {
                                    stampKeys = stampKeys + place
                                    visits = cardPage
                                }
                                return ""
                            }
                            if (place in stampKeys) read { showStamp() }
                            else if (!busy) prompt = Prompt(t("确认本人到访", "Confirm your visit"),
                                t("我已到访「${stop.name(true)}」。只在这台设备保存首次到访记录。",
                                    "I visited ${stop.name(false)}. Keep my first stamp on this device only."),
                                updateJourney = false) {
                                vault.stamp(journey, plan, city, stop, zone)
                                showStamp()
                            }
                        }
                        if (shown != null) action(t("请 Lio 调整行程", "Ask Lio to adjust")) {
                            nav.ask(t("我想调整当前行程：", "I’d like to change my itinerary: "))
                        }
                        action(t("离线路书", "Offline roadbook")) { open(TripPage.Book) }
                        action(t("管理出行", "Manage journey")) { open(TripPage.Manage) }
                        action(t("全部行程", "All trips")) { open(TripPage.Library) }
                    }
                }
            }
        }
    }
    val activeMap = resolveActiveTripMap(
        api = api,
        isSessionCurrent = client.isCurrent(),
        page = page,
        hasReview = review != null,
        unresolved = unresolved,
        mapShown = mapShown,
        mapDay = mapDay,
        activeGuide = plan,
        savedMapGuide = savedMapGuide,
    )
    if (activeMap != null) key(client, activeMap.guide.revision, activeMap.fromSaved) {
        val activePoints = remember(activeMap.guide, zh) { activeMap.guide.mapPoints(zh) }
        TripMapScreen(
            points = activePoints,
            language = language,
            onBack = { if (activeMap.fromSaved) savedMapGuide = null else mapShown = false },
            initialDay = activeMap.day,
            accountScope = client.scope,
            isSessionCurrent = client::isCurrent,
            consentFeatureEnabled = LocationConsentFeature.DEFAULT_ENABLED,
        )
    }
    visits?.let { entry ->
        if (entry.source === plan && client.isCurrent()) {
            VisitDialog(entry, vault, journey, zh) { visits = null }
        }
    }
    driver?.let { DriverDialog(it, zh, language = language) { driver = null } }
    hotel?.let { target ->
        HotelDialog(target, zh, { hotel = null },
            save = { value ->
                hotel = null
                read {
                    val verified = vault.saveHotel(target.trip, target.city, value)
                    if (page == TripPage.Book) savedHotels = vault.savedHotels()
                    if (client.isCurrent()) hotel = HotelTarget(target.trip, target.city, verified)
                    ""
                }
            }, forget = {
                hotel = null
                read {
                    vault.removeHotel(target.trip, target.city, requireNotNull(target.saved))
                    if (page == TripPage.Book) savedHotels = vault.savedHotels()
                    t("已移除酒店卡。", "Hotel card removed.")
                }
            }, language = language)
    }
    prompt?.let { decision ->
        AlertDialog(onDismissRequest = { prompt = null }, title = { Text(decision.title) },
            text = { Text(decision.description) },
            confirmButton = { Button({ runTask(decision.updateJourney, decision.apply) }) { Text(decision.accept ?: t("确认", "Confirm")) } },
            dismissButton = { TextButton({ prompt = null }) { Text(t("取消", "Cancel")) } })
    }
}
