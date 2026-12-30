package cn.go2china.android.hk.lio

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.currentStateAsState
import cn.go2china.android.hk.commerce.CustomTabsL1Router
import cn.go2china.android.hk.commerce.L1AttributionConfig
import cn.go2china.android.hk.commerce.L1LinkResolution
import cn.go2china.android.hk.me.MeApi
import cn.go2china.android.hk.me.WalletPage
import cn.go2china.android.hk.me.WalletStore
import cn.go2china.android.hk.me.walletKey
import cn.go2china.android.hk.tools.CustomTabsLauncher
import cn.go2china.android.hk.tools.Field
import cn.go2china.android.hk.tools.RidePoint
import cn.go2china.android.hk.tools.Tool
import cn.go2china.android.hk.tools.Toolkit
import cn.go2china.android.hk.tools.ToolPage
import cn.go2china.android.hk.tools.cityLabel
import cn.go2china.android.hk.tools.cityNames
import cn.go2china.android.hk.tools.picks.*
import cn.go2china.android.hk.trips.BrightFaceShowCard
import cn.go2china.android.hk.trips.DriverDialog
import cn.go2china.android.hk.trips.DriverPlace
import cn.go2china.android.hk.trips.GuideStop
import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import cn.go2china.android.shell.*
import kotlinx.coroutines.*
import java.io.IOException
import java.time.DateTimeException
import java.time.LocalDate

/** Optional host-supplied callbacks for catalogue cards (kept off by default in hkProbe). */
internal data class LioCardActions(
    val onDial: ((String) -> Unit)? = null,
    val onSavePhrase: ((SavePhraseRequest) -> Boolean)? = null,
)

@Composable
internal fun AnswerDetails(
    page: LioPage,
    message: LioMessage,
    language: String,
    close: () -> Unit,
    put: (String) -> Unit,
    cardActions: LioCardActions = LioCardActions(),
) {
    val session = requireNotNull(page.session)
    val active = LocalLifecycleOwner.current.lifecycle.currentStateAsState().value == Lifecycle.State.RESUMED
    if (!active || !session.isCurrent()) {
        LaunchedEffect(Unit) { close() }
        return
    }
    val context = LocalContext.current
    val nav = LocalAppNavigation.current
    val origin = remember(page, message) { ReplyOrigin(session, page, message) }
    val locale = G2CLocale.normalize(language)
    val zh = locale == G2CLocale.ZH
    val plan = message.itinerary
    val placeLookup = plan?.contentVersion == "structured.4"
    val scope = rememberCoroutineScope()
    val kit = remember(session, language) { Toolkit(session, language, nav) }
    var reading by remember { mutableStateOf(false) }
    var loaded by remember { mutableStateOf(false) }
    var failed by remember { mutableStateOf(false) }
    var cards by remember { mutableStateOf<AnswerEvidence?>(null) }
    var places by remember { mutableStateOf<Map<String, GuideStop>?>(null) }
    var driver by remember { mutableStateOf<DriverPlace?>(null) }
    var phrase by remember { mutableStateOf<String?>(null) }
    var wallet by remember { mutableStateOf(false) }
    var pick by remember { mutableStateOf<Pick?>(null) }
    var savedPhrases by remember(session) { mutableStateOf(emptySet<SavePhraseRequest>()) }
    var failedPhrases by remember(session) { mutableStateOf(emptySet<SavePhraseRequest>()) }
    fun t(c: String, e: String) = language.t(c, e)
    fun ask(text: String) {
        close()
        if (session.isCurrent()) put(text)
    }
    fun read() {
        if (reading || !session.isCurrent()) return
        reading = true
        loaded = false
        failed = false
        cards = null
        places = null
        scope.launch {
            try {
                if (placeLookup) places = withContext(Dispatchers.IO) { origin.trip() }
                else cards = withContext(Dispatchers.IO) { origin.cardsV2(locale = locale) }
                loaded = true
            } catch (_: IOException) {
                failed = true
            } catch (_: IllegalArgumentException) {
                failed = true
            } catch (_: DateTimeException) {
                failed = true
            } finally {
                reading = false
                if (!session.isCurrent()) close()
            }
        }
    }

    val route = kit.path.lastOrNull()
    if (route != null) {
        val tool = requireNotNull(route.tool)
        PicksPage(if (zh) tool.zh else tool.en, zh, kit::back) {
            Column(Modifier.fillMaxSize().verticalScroll(route.scroll).padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)) {
                kit.ToolPage(tool, route.initial)
            }
        }
        return
    }
    val selected = pick
    if (selected != null) {
        PicksPage(selected.name(zh), zh, { pick = null }) {
            PlaceDetails(selected, zh, null) { ask(selected.question(zh)) }
        }
        return
    }
    if (wallet) {
        val directory = LocalContext.current.noBackupFilesDir
        val api = remember(session) { MeApi(session) }
        val store = remember(session) { WalletStore(session, directory, ::walletKey) }
        // WalletPage owns its header, editor and back stack. Keep only the modal boundary here.
        Dialog(onDismissRequest = { wallet = false },
            properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
            Surface(Modifier.fillMaxSize()) {
                Column(Modifier.safeDrawingPadding().imePadding()) {
                    if (nav.isProbe) Text(t("离线演示", "Offline demo"),
                        Modifier.align(Alignment.CenterHorizontally).padding(top = 6.dp),
                        style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
                    WalletPage(api, language, store, {}, { wallet = false })
                }
            }
        }
        return
    }

    PicksPage(G2CCopy.lioAnswerCards(locale), zh, close) {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(message.text, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            val resolvedBlocks1 = message.blocks1 ?: cards?.blocks1
            val resolvedV2Batch = message.answerBlocksV2 ?: cards?.answerBlocksV2
            resolvedBlocks1?.let { blocksPayload ->
                LioBlocks1BatchView(
                    payload = blocksPayload,
                    language = language,
                    onAction = { uiAction ->
                        when (uiAction) {
                            is LioBlocks1UiAction.CallEmergencyNumber -> cardActions.onDial?.invoke(uiAction.number)
                            is LioBlocks1UiAction.MemoryToastAction -> { close(); nav.privacy() }
                            is LioBlocks1UiAction.OpenSource -> {
                                if (!nav.isProbe) {
                                    val official = runCatching {
                                        CustomTabsL1Router.matchOfficialExclusive(
                                            venueName = uiAction.source.title,
                                            destinationUrl = uiAction.source.url,
                                        )
                                    }.getOrNull()
                                    val targetUrl = official?.officialUrl ?: uiAction.source.url
                                    val safeHost = verifiedPublicHttpsHost(targetUrl)
                                    if (safeHost != null) {
                                        CustomTabsLauncher.launch(
                                            context,
                                            L1LinkResolution.OpenCustomTab(
                                                url = targetUrl,
                                                host = safeHost,
                                                partnerId = null,
                                                officialOnly = official != null,
                                                affiliateActive = false,
                                                disclosureRequired = false,
                                            ),
                                        )
                                    }
                                }
                            }
                            else -> Unit
                        }
                    },
                )
            }
            resolvedV2Batch?.let { v2Batch ->
                AnswerBlockV2BatchView(
                    batch = v2Batch,
                    language = language,
                    onAction = { uiAction ->
                        when (uiAction) {
                            is AnswerBlockV2UiAction.ReviewTripDraft,
                            is AnswerBlockV2UiAction.ReviewTripDiff,
                            -> { close(); nav.open(AppDestination.Trips) }
                            is AnswerBlockV2UiAction.OpenOfficialOrSourceLink -> {
                                if (!nav.isProbe && uiAction.card.isOfficialExclusive) {
                                    val resolved = CustomTabsL1Router.resolve(
                                        partnerId = "",
                                        targetRef = uiAction.card.targetRef,
                                        venueName = uiAction.card.label,
                                        config = L1AttributionConfig.FAIL_CLOSED_DEFAULT,
                                    )
                                    if (resolved is L1LinkResolution.OpenCustomTab && resolved.officialOnly && !resolved.affiliateActive) {
                                        CustomTabsLauncher.launch(context, resolved)
                                    }
                                }
                            }
                            else -> Unit
                        }
                    },
                )
            }
            Text(t("回答来源", "Sources"), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
            if (message.citations.isEmpty()) {
                Text(t("这条回答没有附带公开来源。", "No public sources were attached to this reply."))
            }
            message.citations.forEach { Citation(it, language) }
            HorizontalDivider()
            if (plan != null) {
                Text(plan.title, style = MaterialTheme.typography.titleLarge)
                Text(t("回答中的行程 · 第 ${plan.revision.version} 版", "Itinerary in this reply · Version ${plan.revision.version}"))
                Text(t("仅为对话摘要，不代表预订或保存回执。", "A chat summary, not a booking or save receipt."))
                if (placeLookup) {
                    OutlinedButton(::read, enabled = !reading) { Text(t("核对行程原件", "Check original itinerary")) }
                } else {
                    Text(t("这版摘要没有可核对的地点原件。", "No place references for this version."))
                    OutlinedButton(::read, enabled = !reading) { Text(t("核对行程偏好来源", "Check trip preference sources")) }
                }
            } else {
                Text(t("查看原会话附带的地点、工具和出示卡。仅部分早期回答提供。", "Look up places, tools and show cards attached to earlier replies."))
                OutlinedButton(::read, enabled = !reading) { Text(t("查看原回答卡片", "Read original cards")) }
            }
            if (reading) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (failed) Text(t("无法核实这条回答的原件。请稍后再试。", "Couldn’t verify the original. Try again later."),
                color = MaterialTheme.colorScheme.error)
            if (loaded && placeLookup) {
                val verified = places
                if (verified == null) Text(t("未找到同一版行程。", "No matching itinerary found."))
                else {
                    Text(t("已匹配原行程版本和内容", "Itinerary version and content match"), color = MaterialTheme.colorScheme.tertiary)
                    plan.days.forEachIndexed { i, stops ->
                        Text(t("第 ${i + 1} 天", "Day ${i + 1}"), fontWeight = FontWeight.Bold)
                        for (stop in stops) {
                            val item = verified[stop.id]
                            val state = evaluateTripStopAction(item)
                            if (item == null) {
                                Text(stop.label, fontWeight = FontWeight.Medium)
                                DegradedHint(state, language)
                            } else {
                                Text(item.name(zh))
                                if (state is CardActionState.ShowOnly) {
                                    item.address?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
                                    OutlinedButton({ driver = DriverPlace(item.zh, item.address, true) }) {
                                        Text(t("出示中文地点", "Show destination in Chinese"))
                                    }
                                } else {
                                    DegradedHint(state, language)
                                }
                            }
                        }
                    }
                }
                Button({ close(); nav.open(AppDestination.Trips) }) { Text(t("查看我的行程", "View my trips")) }
            }
            if (loaded && !placeLookup) {
                val evidence = cards
                if (evidence == null || (evidence.cards.isEmpty() && evidence.places.isEmpty() &&
                        evidence.preferences.isEmpty() && !evidence.hiddenMemory && !evidence.memoryPrompt)) {
                    Text(t("没有可用的原回答卡片。", "No original cards available."))
                }
                if (evidence != null) {
                    if (evidence.places.isNotEmpty()) WithCatalog(zh) { catalog ->
                        Text(t("回答中的地点", "Places in this reply"), fontWeight = FontWeight.Bold)
                        for (span in evidence.places) {
                            val place = catalog.singleOrNull { it.id == span.id }
                            if (place == null) Text(t("${span.name} · 暂无随包详情", "${span.name} · No bundled details"),
                                color = MaterialTheme.colorScheme.onSurfaceVariant)
                            else OutlinedButton({ pick = place }, Modifier.fillMaxWidth()) { Text(place.name(zh)) }
                        }
                    }
                    val needsCatalog = evidence.cards.any { it is AnswerCard.PickChoice }
                    if (needsCatalog) {
                        WithCatalog(zh) { catalog ->
                            val byId = catalog.associateBy { it.id }
                            evidence.cards.forEach { card ->
                                CatalogCardItem(
                                    card = card,
                                    language = language,
                                    catalogById = byId,
                                    cardActions = cardActions,
                                    savedPhrases = savedPhrases,
                                    failedPhrases = failedPhrases,
                                    onOpenMetro = { close(); nav.openToday(TodayTool.Metro) },
                                    onOpenTaxi = { drop, label ->
                                        kit.selectStop(Field.Drop, RidePoint(drop, label))
                                        kit.request(Tool.Estimate, Field.Drop to drop)
                                    },
                                    onShowDriver = { driver = it },
                                    onOpenTransport = { from, to ->
                                        kit.request(Tool.Transport, Field.Start to from, Field.End to to)
                                    },
                                    onOpenCurrency = { quote ->
                                        if (quote == null) kit.request(Tool.Currency)
                                        else kit.request(Tool.Currency, Field.From to quote, Field.To to "CNY")
                                    },
                                    onShowPhrase = { phrase = it },
                                    onOpenWallet = { wallet = true },
                                    onOpenPlace = { pick = it },
                                    onSavePhrase = { req ->
                                        val ok = cardActions.onSavePhrase?.invoke(req) == true
                                        if (ok) {
                                            savedPhrases = savedPhrases + req
                                            failedPhrases = failedPhrases - req
                                        } else {
                                            failedPhrases = failedPhrases + req
                                        }
                                    },
                                )
                            }
                        }
                    } else {
                        evidence.cards.forEach { card ->
                            CatalogCardItem(
                                card = card,
                                language = language,
                                catalogById = emptyMap(),
                                cardActions = cardActions,
                                savedPhrases = savedPhrases,
                                failedPhrases = failedPhrases,
                                onOpenMetro = { close(); nav.openToday(TodayTool.Metro) },
                                onOpenTaxi = { drop, label ->
                                    kit.selectStop(Field.Drop, RidePoint(drop, label))
                                    kit.request(Tool.Estimate, Field.Drop to drop)
                                },
                                onShowDriver = { driver = it },
                                onOpenTransport = { from, to ->
                                    kit.request(Tool.Transport, Field.Start to from, Field.End to to)
                                },
                                onOpenCurrency = { quote ->
                                    if (quote == null) kit.request(Tool.Currency)
                                    else kit.request(Tool.Currency, Field.From to quote, Field.To to "CNY")
                                },
                                onShowPhrase = { phrase = it },
                                onOpenWallet = { wallet = true },
                                onOpenPlace = { pick = it },
                                onSavePhrase = { req ->
                                    val ok = cardActions.onSavePhrase?.invoke(req) == true
                                    if (ok) {
                                        savedPhrases = savedPhrases + req
                                        failedPhrases = failedPhrases - req
                                    } else {
                                        failedPhrases = failedPhrases + req
                                    }
                                },
                            )
                        }
                    }
                    if (evidence.hiddenMemory || evidence.memoryPrompt || evidence.preferences.isNotEmpty()) {
                        if (evidence.preferences.isNotEmpty()) {
                            Text(t("回答参考了已记住的偏好", "Saved preferences used in this reply"))
                            Text(evidence.preferences.joinToString(" · ") { it.title })
                        } else Text(t("未核实记忆授权或偏好，未展示记忆内容。", "No verified memory permission or preference to display."))
                        TextButton({ close(); nav.privacy() }) { Text(t("查看隐私设置", "Review privacy settings")) }
                    }
                }
            }
        }
    }
    driver?.let { DriverDialog(it, zh, language = language) { driver = null } }
    phrase?.let { line ->
        val brightFace = remember(line) { BrightFaceShowCard.forPhrase(line) }
        if (brightFace != null) {
            BrightFaceFullscreenDialog(card = brightFace, language = language) { phrase = null }
        } else {
            AlertDialog(onDismissRequest = { phrase = null }, confirmButton = {
                TextButton({ phrase = null }) { Text(t("完成", "Done")) }
            }, text = {
                Column(Modifier.verticalScroll(rememberScrollState())) {
                    if (nav.isProbe) Text(t("离线演示", "Offline demo"), style = MaterialTheme.typography.labelMedium)
                    Text(line, style = MaterialTheme.typography.headlineMedium)
                }
            })
        }
    }
}

@Composable
private fun CatalogCardItem(
    card: AnswerCard,
    language: String,
    catalogById: Map<String, Pick>,
    cardActions: LioCardActions,
    savedPhrases: Set<SavePhraseRequest>,
    failedPhrases: Set<SavePhraseRequest>,
    onOpenMetro: () -> Unit,
    onOpenTaxi: (drop: String, label: String) -> Unit,
    onShowDriver: (DriverPlace) -> Unit,
    onOpenTransport: (from: String, to: String) -> Unit,
    onOpenCurrency: (quote: String?) -> Unit,
    onShowPhrase: (String) -> Unit,
    onOpenWallet: () -> Unit,
    onOpenPlace: (Pick) -> Unit,
    onSavePhrase: (SavePhraseRequest) -> Unit,
) {
    val zh = language == "zh"
    fun t(c: String, e: String) = language.t(c, e)
    val actionState = evaluateCardAction(
        card = card,
        knownPlaceIds = catalogById.keys,
        canDial = cardActions.onDial != null,
        canSavePhrase = cardActions.onSavePhrase != null,
    )
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = MaterialTheme.colorScheme.surfaceContainerLow,
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            when (card) {
                is AnswerCard.Metro -> {
                    Text(t("地铁线路", "Metro map"), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                    Text(card.city, style = MaterialTheme.typography.titleMedium)
                    if (actionState is CardActionState.Actionable) {
                        Button(onOpenMetro, Modifier.heightIn(min = 48.dp)) { Text(t("看地铁线路", "Metro map")) }
                    } else {
                        DegradedHint(actionState, language)
                    }
                }
                is AnswerCard.Driver -> {
                    Text(t("给司机看", "Show the driver"), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                    Text(card.destination, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
                    card.address?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
                    card.landmark?.let { Text(t("地标：$it", "Landmark: $it"), style = MaterialTheme.typography.bodySmall) }
                    card.pickupNote?.let { Text(t("上车提示：$it", "Pickup note: $it"), style = MaterialTheme.typography.bodySmall) }
                    if (card.drop != null && actionState is CardActionState.Actionable) {
                        OutlinedButton({
                            onOpenTaxi(card.drop, listOfNotNull(card.destination, card.address).joinToString("\n"))
                        }, Modifier.heightIn(min = 48.dp)) { Text(t("核对打车路线", "Review taxi route")) }
                    } else if (card.drop != null) {
                        DegradedHint(actionState, language)
                    }
                    Button({
                        val detail = listOfNotNull(card.address, card.landmark, card.pickupNote).joinToString("\n").ifBlank { null }
                        onShowDriver(DriverPlace(card.destination, detail, false))
                    }, Modifier.heightIn(min = 48.dp)) {
                        Text(t("出示给司机", "Show to driver"))
                    }
                }
                is AnswerCard.Transport -> {
                    Text(t("火车与航班", "Trains & flights"), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                    if (card.from in cityNames && card.to in cityNames) {
                        Text(card.from.cityLabel(zh) + " → " + card.to.cityLabel(zh), style = MaterialTheme.typography.titleMedium)
                    }
                    if (actionState is CardActionState.Actionable) {
                        Button({ onOpenTransport(card.from, card.to) }, Modifier.heightIn(min = 48.dp)) {
                            Text(t("查火车和航班", "Trains & flights"))
                        }
                    } else {
                        DegradedHint(actionState, language)
                    }
                }
                is AnswerCard.Currency -> {
                    Text(t("汇率换算", "Convert currency"), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                    if (card.quote != null && card.cnyPerUnit != null) {
                        val suffix = card.asOf?.let { t("，截至 $it", ", as of $it") }.orEmpty()
                        Text(
                            t("1 ${card.quote} ≈ ¥${card.cnyPerUnit} · 参考汇率$suffix（非实时成交价）",
                                "1 ${card.quote} ≈ ¥${card.cnyPerUnit} · Reference rate$suffix (not live)"),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    if (actionState is CardActionState.Actionable) {
                        Button({ onOpenCurrency(card.quote) }, Modifier.heightIn(min = 48.dp)) {
                            Text(t("汇率换算", "Convert currency"))
                        }
                    } else {
                        DegradedHint(actionState, language)
                    }
                }
                is AnswerCard.Phrase -> {
                    Text(t("问问身边的人", "Ask someone nearby"), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                    Text(card.zh, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                    Text(card.gloss, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    card.original?.let { original ->
                        Surface(shape = RoundedCornerShape(10.dp), color = MaterialTheme.colorScheme.surface) {
                            Column(Modifier.fillMaxWidth().padding(10.dp)) {
                                Text(t("你问的是", "What you asked"), style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                                Text(original, style = MaterialTheme.typography.bodySmall)
                            }
                        }
                    }
                    // Staff-facing full-screen dialog displays ONLY card.zh, never traveler's original prompt.
                    Button({ onShowPhrase(card.zh) }, Modifier.heightIn(min = 48.dp)) { Text(t("出示中文", "Show in Chinese")) }
                }
                is AnswerCard.Source -> {
                    val isOfficialExclusive = remember(card) {
                        runCatching {
                            CustomTabsL1Router.matchOfficialExclusive(
                                venueName = card.source.title,
                                destinationUrl = card.source.host?.let { "https://$it/" },
                            )
                        }.getOrNull() != null
                    }
                    if (isOfficialExclusive) {
                        OfficialExclusiveZeroCommissionBadge(language = language)
                    }
                    Citation(card.source, language, card.publisher, card.publishedOn)
                }
                is AnswerCard.Steps -> {
                    Text(t("怎么去", "How to get there"), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                    card.destinationZh?.let {
                        Text(it, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                    }
                    card.lines.forEachIndexed { index, text -> Text("${index + 1}. $text") }
                }
                is AnswerCard.Allergy -> {
                    Text(t("核对过敏原", "Review possible allergens"), style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
                    if (card.options.isNotEmpty()) Text(card.options.joinToString(" · ") { if (zh) it.zh else it.en })
                    AllergyCrossContaminationBanner(language = language)
                    NonClinicalDisclaimerBanner(language = language)
                    Text(t("这些只是待核对的选项。没有确认或保存任何过敏信息。", "These are suggestions only. No allergy has been confirmed or saved."),
                        style = MaterialTheme.typography.bodySmall)
                    Button(onOpenWallet, Modifier.heightIn(min = 48.dp)) { Text(t("到我的卡包自行核对", "Review in My cards")) }
                }
                is AnswerCard.LocalHelp -> {
                    Text(t("当地求助", "Local help"), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                    card.channels.forEach { line -> Text(line, style = MaterialTheme.typography.bodyMedium) }
                    card.numbers.forEach { number ->
                        val dial = cardActions.onDial
                        if (dial != null) {
                            OutlinedButton({ dial(number) }, Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
                                Text(t("拨打 $number", "Call $number"))
                            }
                        } else {
                            Text(t("参考号码：$number（当前版本不自动外拨）", "Reference number: $number (manual dial only)"),
                                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
                is AnswerCard.PickChoice -> {
                    val primary = catalogById[card.primaryId]
                    val alt = card.altId?.let { catalogById[it] }
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(t("首选推荐", "Top pick"), Modifier.weight(1f),
                            style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                        Text(
                            when (card.verifiedStatus) {
                                VerifiedStatus.Verified -> t("已核对", "Verified")
                                VerifiedStatus.Stale -> t("待复核", "Needs review")
                                VerifiedStatus.Unknown -> t("未核对", "Unverified")
                            },
                            style = MaterialTheme.typography.labelSmall,
                            color = if (card.verifiedStatus == VerifiedStatus.Verified) MaterialTheme.colorScheme.tertiary
                            else MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    if (primary != null) {
                        Text(primary.name(zh), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                        OutlinedButton({ onOpenPlace(primary) }, Modifier.heightIn(min = 48.dp)) {
                            Text(t("查看地点详情", "View place details"))
                        }
                    } else {
                        Text(t("推荐地点", "Recommended place"), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                        DegradedHint(actionState, language)
                    }
                    card.primaryReasonKeys.forEach { reason ->
                        Text("• $reason", style = MaterialTheme.typography.bodyMedium)
                    }
                    Text(t("短板提示：${card.tradeoff}", "Keep in mind: ${card.tradeoff}"),
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    if (card.altId != null) {
                        HorizontalDivider()
                        Text(t("备选", "Alternative"), style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                        if (alt != null) {
                            OutlinedButton({ onOpenPlace(alt) }, Modifier.heightIn(min = 48.dp)) {
                                Text(alt.name(zh))
                            }
                        } else {
                            Text(t("当前版本暂无备选地点详情", "Alternative place details unavailable in this version"),
                                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        card.altWhen?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
                    }
                }
                is AnswerCard.SavePhraseHint -> {
                    val req = SavePhraseRequest(card.zh, card.gloss, card.phraseKind)
                    val isSaved = req in savedPhrases
                    val didFail = req in failedPhrases
                    Text(
                        if (card.phraseKind == PhraseKind.Inquiry) t("询价短句", "Inquiry phrase")
                        else t("常用短句", "Useful phrase"),
                        style = MaterialTheme.typography.labelLarge,
                        color = MaterialTheme.colorScheme.primary,
                    )
                    Text(card.zh, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                    Text(card.gloss, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button({ onShowPhrase(card.zh) }, Modifier.heightIn(min = 48.dp)) {
                            Text(t("全屏出示", "Show full screen"))
                        }
                        if (cardActions.onSavePhrase != null) {
                            OutlinedButton({ onSavePhrase(req) }, enabled = !isSaved, modifier = Modifier.heightIn(min = 48.dp)) {
                                Text(if (isSaved) t("已保存到卡包", "Saved") else t("保存到我的卡包", "Save to My cards"))
                            }
                        }
                    }
                    if (cardActions.onSavePhrase == null) {
                        Text(t("当前环境仅支持出示，如需保存请到「我的卡包」手动添加。", "Show-only in this view. Add manually in My cards to save."),
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    } else if (didFail) {
                        Text(t("保存失败，请重试。", "Couldn’t save. Please try again."),
                            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                    }
                }
                is AnswerCard.ShopAssist -> {
                    val basisLabel = when (card.priceVerdictScope) {
                        PriceVerdictScope.LocalOnly -> t("仅参考本地信息", "Local info only")
                        PriceVerdictScope.SampleCompared -> t("仅与样本对比", "Sample comparison only")
                        PriceVerdictScope.Unverified -> t("价格未核实", "Price unverified")
                    }
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(t("购物核对清单", "Shopping checklist"), Modifier.weight(1f),
                            style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                        Text(basisLabel, style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Text(card.itemLabel, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                    card.quotedPriceCny?.let { Text(t("报价：¥$it", "Quoted price: ¥$it"), style = MaterialTheme.typography.bodyMedium) }
                    card.barcode?.let {
                        Text(t("条码：$it", "Barcode: $it"), style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace)
                    }
                    card.specChecks.forEach { check ->
                        val keyText = when (check.key) {
                            SpecCheckKey.Brand -> t("品牌", "Brand")
                            SpecCheckKey.Model -> t("型号", "Model")
                            SpecCheckKey.Variant -> t("规格", "Variant")
                            SpecCheckKey.Qty -> t("数量", "Quantity")
                            SpecCheckKey.Warranty -> t("保修", "Warranty")
                        }
                        val statusText = when (check.status) {
                            SpecCheckStatus.Match -> t("一致", "Match")
                            SpecCheckStatus.Mismatch -> t("有差异", "Mismatch")
                            SpecCheckStatus.Unknown -> t("待确认", "Unknown")
                        }
                        Row(Modifier.fillMaxWidth()) {
                            Text(keyText, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                            Text(statusText, style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.Medium)
                        }
                    }
                    card.searchKeywordsZh?.let { keywords ->
                        Text(t("中文关键词：", "Chinese keywords: ") + keywords.joinToString(" · "),
                            style = MaterialTheme.typography.bodySmall)
                    }
                    card.inquiryZh?.let { inquiry ->
                        HorizontalDivider()
                        Text(inquiry, style = MaterialTheme.typography.bodyMedium)
                        Button({ onShowPhrase(inquiry) }, Modifier.heightIn(min = 48.dp)) {
                            Text(t("出示询价", "Show inquiry"))
                        }
                    }
                    Text(t("仅为中性核对提示，不构成真伪鉴定或防欺诈保证。",
                        "Neutral checklist only; does not certify authenticity or guarantee pricing."),
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
    }
}

@Composable
private fun DegradedHint(state: CardActionState, language: String) {
    if (state is CardActionState.Degraded) {
        Text(language.t(state.reasonZh, state.reasonEn), style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun Citation(
    source: AnswerSource,
    language: String,
    publisher: String? = null,
    publishedOn: String? = null,
) {
    val pastReview = source.day?.isBefore(LocalDate.now().minusDays(180)) == true
    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Text(source.title, fontWeight = FontWeight.Medium)
        val meta = listOfNotNull(
            publisher,
            publishedOn?.let { language.t("发布于 $it", "Published $it") },
            source.host ?: language.t("没有可核对的公开网址", "No verifiable public URL"),
            source.day?.let { language.t("核对日期 $it", "Checked $it") },
        )
        Text(meta.joinToString(" · "), style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
        if (pastReview) {
            Text(language.t("该来源已超过 180 天未复核，请以官方最新公告为准。",
                "Last checked over 180 days ago. Verify directly with the official source."),
                style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.error)
        }
    }
}
