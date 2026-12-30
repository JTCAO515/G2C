package cn.go2china.android.hk.lio

import androidx.compose.foundation.gestures.scrollBy
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.platform.LocalConfiguration
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.currentStateAsState
import cn.go2china.android.shell.LocalAppNavigation
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.input.nestedscroll.NestedScrollConnection
import androidx.compose.ui.input.nestedscroll.NestedScrollSource
import androidx.compose.ui.input.nestedscroll.nestedScroll
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.core.HkClient
import cn.go2china.android.hk.core.HkSessionLost
import cn.go2china.android.hk.lio.LioChat.Notice
import cn.go2china.android.hk.lio.v4.AnswerBlockV2Tool
import cn.go2china.android.hk.lio.v4.Blocks1DriverSecondaryAction
import cn.go2china.android.hk.lio.v4.Blocks1InlineToolActionKind
import cn.go2china.android.hk.lio.v4.Blocks1MediaPickAction
import cn.go2china.android.hk.lio.v4.Blocks1ShopAction
import cn.go2china.android.hk.lio.v4.Blocks1TripDiffAction
import cn.go2china.android.hk.lio.v4.LioV4FocusFrame
import cn.go2china.android.hk.lio.v4.LioV4FocusMode
import cn.go2china.android.hk.lio.v4.LioV4FocusRefs
import cn.go2china.android.hk.lio.v4.LioV4ViewGeneration
import cn.go2china.android.shell.AppDestination
import cn.go2china.android.shell.TodayTool
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.first
import java.io.IOException

@Composable
internal fun HkLioScreen(
    client: HkClient,
    language: String,
    archiveConfig: LioArchiveConfig = LioArchiveConfig(),
    cardActions: LioCardActions = LioCardActions(),
) {
    key(client) { LioConversation(client, language, archiveConfig, cardActions) }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun LioConversation(
    client: HkClient,
    language: String,
    archiveConfig: LioArchiveConfig,
    cardActions: LioCardActions,
) {
    if (!client.isCurrent()) return
    val dir = LocalContext.current.noBackupFilesDir
    val service = remember { LioChat(client, dir) }
    val jobs = rememberCoroutineScope()
    val list = rememberLazyListState()
    val focus = LocalFocusManager.current
    val keyboard = LocalSoftwareKeyboardController.current
    var busy by remember { mutableStateOf(false) }
    var snapshot by remember { mutableStateOf<LioPage?>(null) }
    var resumedConversationId by remember { mutableStateOf<String?>(null) }
    var resumedVersion by remember { mutableStateOf(4) }
    var notice by remember { mutableStateOf(Notice.Ready) }
    val nav = LocalAppNavigation.current
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val active = lifecycle.currentStateAsState().value == Lifecycle.State.RESUMED
    val compact = LocalConfiguration.current.screenHeightDp < 640
    val draft = rememberChatDraft(client, resumedConversationId)
    val archiveStore = remember(client, service, archiveConfig) {
        val source = archiveConfig.source ?: WireArchiveSource(client, service) {
            if (draft.ready && draft.text.isNotEmpty()) {
                listOf(ArchiveLocalDraft(resumedConversationId, draft.text))
            } else emptyList()
        }
        LioArchiveStore(client, source, resumedConversationId)
    }
    DisposableEffect(archiveStore) {
        onDispose { archiveStore.clear(revoke = true) }
    }
    val input = remember { FocusRequester() }
    var history by remember { mutableStateOf(false) }
    var showArchive by remember { mutableStateOf(false) }
    var earlierFailed by remember { mutableStateOf(false) }
    var earlierTarget by remember { mutableStateOf<String?>(null) }
    var offer by remember { mutableStateOf<String?>(null) }
    var submitting by remember { mutableStateOf(false) }
    var paused by remember { mutableStateOf(false) }
    var watching by remember { mutableStateOf<String?>(null) }
    var followId by remember { mutableStateOf<String?>(null) }
    var readingHistory by remember { mutableStateOf(false) }
    var focusFrame by remember(client) { mutableStateOf<LioV4FocusFrame?>(null) }
    var focusRevision by remember(client) { mutableIntStateOf(1) }
    val userScroll = remember {
        object : NestedScrollConnection {
            override fun onPreScroll(available: Offset, source: NestedScrollSource): Offset {
                if (source == NestedScrollSource.UserInput && available.y != 0f) {
                    readingHistory = true
                    earlierTarget = null
                    followId = null
                }
                return Offset.Zero
            }
        }
    }
    val page = snapshot
    val inArchivedChat = resumedConversationId != null
    val pending = page?.messages?.any { it.pending } == true
    fun tr(zh: String, en: String) = language.t(zh, en)
    val canSend = page != null && !busy && !pending && notice == Notice.Ready && active &&
        draft.ready && draft.text.isNotBlank() && nav.canSendToLio &&
        (!inArchivedChat || archiveConfig.onSendToArchived != null)

    fun put(text: String) {
        if (busy || !draft.ready || !client.isCurrent()) return
        if (draft.text.isNotEmpty() && draft.text != text) offer = text
        else {
            draft.change(text)
            input.requestFocus()
        }
    }

    LaunchedEffect(nav.lioDraft, draft.ready, busy) {
        val incoming = nav.lioDraft
        if (incoming != null && draft.ready && !busy && client.isCurrent()) {
            put(incoming)
            nav.consumeDraft()
        }
    }

    // The shell restores both bars when IME visibility changes. Its next measure can
    // shrink the list again, even after the keyboard inset has already reached zero.
    val keyboardVisible = WindowInsets.isImeVisible
    val latestId = page?.messages?.lastOrNull()?.messageId
    var questionHeight by remember(latestId) { mutableIntStateOf(0) }
    val spacing = 8.dp
    val gap = with(LocalDensity.current) { spacing.roundToPx() }
    LaunchedEffect(page, followId, keyboardVisible, gap) {
        val messages = page?.messages.orEmpty()
        val target = followId ?: return@LaunchedEffect
        if (keyboardVisible || messages.lastOrNull()?.messageId != target) return@LaunchedEffect
        snapshotFlow {
            val layout = list.layoutInfo
            if (layout.totalItemsCount == messages.size && layout.viewportSize.height > 0) {
                layout.viewportSize to questionHeight
            } else null
        }.collect { measurement ->
            if (measurement == null || followId != target || snapshot !== page) return@collect
            list.scrollToItem(messages.lastIndex)
            val layout = list.layoutInfo
            val latest = layout.visibleItemsInfo.lastOrNull { it.key == target } ?: return@collect
            // A previously off-screen question gets its first measurement after scrollToItem.
            if (measurement.second == 0 || followId != target || snapshot !== page) return@collect
            val delta = replyScrollDelta(latest.offset, latest.size, layout.viewportEndOffset, measurement.second + gap)
            if (delta > 0) list.scrollBy(delta.toFloat())
        }
    }

    // Stable lazy-list keys keep the old first row visible on a prepend. Wait for the new rows
    // to be measured before jumping once, without competing with follow-latest or an IME close.
    LaunchedEffect(page, earlierTarget, keyboardVisible, active) {
        val target = earlierTarget ?: return@LaunchedEffect
        if (!active || keyboardVisible || page?.messages?.firstOrNull()?.messageId != target) return@LaunchedEffect
        snapshotFlow { list.layoutInfo }.first { it.totalItemsCount == page.messages.size && it.viewportSize.height > 0 }
        if (snapshot === page && earlierTarget == target && client.isCurrent()) {
            list.scrollToItem(0)
            earlierTarget = null
        }
    }

    fun loadEarlier() {
        if (busy || !client.isCurrent() || !active || pending || notice != Notice.Ready ||
            page?.nextBefore == null || snapshot !== page) return
        val request = EarlierMessages(client, page)
        history = false
        readingHistory = true
        followId = null
        earlierTarget = null
        earlierFailed = false
        watching = null
        busy = true
        jobs.launch {
            val result = try {
                withContext(Dispatchers.IO) { request.read(service) }
            } finally {
                busy = false
            }
            if (!request.appliesTo(snapshot)) return@launch
            if (lifecycle.currentState != Lifecycle.State.RESUMED && result.page != null) return@launch
            notice = result.notice
            snapshot = result.page
            earlierFailed = result.retry
            earlierTarget = result.firstInserted
        }
    }

    fun fetch(sending: Boolean = false, probe: Boolean = false) {
        if (busy || !client.isCurrent() || !active) return
        val text = draft.text
        if (sending && (!canSend || !nav.canSendToLio || !draft.takeForSend())) return
        val targetArchivedId = resumedConversationId
        val targetArchivedVersion = resumedVersion
        if (sending && targetArchivedId != null) {
            val scopedSender = archiveConfig.onSendToArchived
            if (scopedSender == null || !scopedSender(targetArchivedId, text)) {
                if (!draft.returnRejected(text)) offer = text
                notice = Notice.Refused
            }
            return
        }
        busy = true
        watching = null
        earlierFailed = false
        earlierTarget = null
        val previousTarget = followId
        followId = null
        if (sending) {
            submitting = true
            readingHistory = false
            focus.clearFocus()
            keyboard?.hide()
        }
        jobs.launch {
            val result = try {
                withContext(Dispatchers.IO) {
                    when {
                        sending && !nav.canSendToLio -> LioChat.View(Notice.Refused)
                        sending -> service.send(text, language, requireNotNull(page))
                        targetArchivedId != null -> LioChat.View(Notice.Ready, service.page(targetArchivedId, null, targetArchivedVersion))
                        probe && page != null -> service.progress(page)
                        else -> service.refresh()
                    }
                }
            } catch (_: HkSessionLost) {
                LioChat.View(Notice.Expired)
            } catch (e: HkFailure) {
                LioChat.View(when {
                    sending -> Notice.Unknown
                    probe && e.status == 404 -> Notice.Disabled
                    e.status == 401 || e.status == 403 -> Notice.Refused
                    else -> Notice.Offline
                })
            } catch (_: IOException) {
                LioChat.View(if (sending) Notice.Unknown else Notice.Offline)
            } catch (_: IllegalArgumentException) {
                LioChat.View(if (sending) Notice.Unknown else Notice.Invalid)
            } finally {
                busy = false
            }
            if (!client.isCurrent() || resumedConversationId != targetArchivedId) return@launch
            notice = result.notice
            if (probe && result.notice in setOf(Notice.Offline, Notice.Invalid, Notice.Disabled)) {
                // A failed read says nothing about the original send. Keep the pending turn for a user retry.
                if (!readingHistory) followId = previousTarget
                paused = true
                return@launch
            }
            paused = false
            snapshot = result.page
            // Keep following an asynchronous answer only while the traveler has not scrolled away.
            val rows = result.page?.messages.orEmpty()
            val latest = rows.lastOrNull()?.messageId
            if (!readingHistory && (sending || latest == previousTarget || (page == null && rows.size > 1))) {
                followId = latest
            }
            submitting = false
            if (sending && result.notice in setOf(Notice.Refused, Notice.Quota, Notice.InvalidInput)) {
                if (!draft.returnRejected(text)) offer = text
            }
            if (probe && result.notice == Notice.Ready) watching = rows.firstOrNull { it.pending }?.messageId
        }
    }

    fun returnToMainChat() {
        if (!client.isCurrent() || busy) return
        resumedConversationId = null
        resumedVersion = 4
        archiveStore.setActiveConversation(null)
        snapshot = null
        earlierFailed = false
        earlierTarget = null
        readingHistory = false
        followId = null
        watching = null
        paused = false
        notice = Notice.Ready
        fetch()
    }

    // Follow only after an explicit Progress tap. Never poll an ambiguous send or submit a second question.
    LaunchedEffect(watching, active, history, showArchive, offer, busy) {
        val target = watching ?: return@LaunchedEffect
        if (!active || history || showArchive || offer != null || busy || resumedConversationId != null) {
            paused = true
            watching = null
            return@LaunchedEffect
        }
        val schedule = ReplySchedule()
        val started = System.nanoTime()
        try {
            while (isActive && watching == target && client.isCurrent()) {
                val previous = snapshot ?: break
                val turn = previous.messages.firstOrNull { it.messageId == target && it.pending } ?: break
                val elapsed = (System.nanoTime() - started) / 1_000_000
                val step = schedule.next(turn, elapsed) ?: break
                delay(step.waitMs)
                val result = withContext(Dispatchers.IO) {
                    if (step.probe) service.progress(previous) else service.continueReading(previous)
                }
                if (watching != target || snapshot !== previous || !client.isCurrent()) break
                notice = result.notice
                snapshot = result.page
                if (result.notice != Notice.Ready) break
            }
        } catch (failure: HkFailure) {
            if (watching != target || !client.isCurrent()) return@LaunchedEffect
            notice = when (failure.status) {
                401, 403 -> Notice.Refused.also { snapshot = null }
                404 -> Notice.Disabled
                else -> Notice.Offline
            }
        } catch (_: HkSessionLost) {
            if (watching == target) {
                snapshot = null
                notice = Notice.Expired
            }
        } catch (_: IOException) {
            if (watching == target) notice = Notice.Offline
        } catch (_: IllegalArgumentException) {
            if (watching == target) notice = Notice.Invalid
        } finally {
            if (watching == target) {
                paused = snapshot?.messages?.any { it.messageId == target && it.pending } == true
                watching = null
            }
        }
    }

    var opened by remember { mutableStateOf(false) }
    LaunchedEffect(active) {
        if (active && nav.isProbe && !opened) {
            opened = true
            fetch()
        }
    }

    if (showArchive) {
        LioChatArchiveSheet(
            client = client,
            store = archiveStore,
            language = language,
            close = { showArchive = false },
            onResume = { selection ->
                showArchive = false
                if (!client.isCurrent()) return@LioChatArchiveSheet
                if (selection.conversationId == null) {
                    returnToMainChat()
                } else {
                    resumedConversationId = selection.conversationId
                    resumedVersion = selection.timelineVersion
                    archiveStore.setActiveConversation(selection.conversationId)
                    earlierFailed = false
                    earlierTarget = null
                    readingHistory = true
                    followId = null
                    watching = null
                    paused = false
                    notice = Notice.Ready
                    snapshot = selection.cachedPage
                    if (selection.cachedPage == null) fetch()
                }
            },
        )
        return
    }

    if (history && page != null) {
        HistoryList(
            page = page,
            language = language,
            canLoadOlder = !pending && notice == Notice.Ready,
            dismiss = { history = false },
            earlier = ::loadEarlier,
            openArchive = { showArchive = true },
        ) { index ->
            history = false
            earlierTarget = null
            readingHistory = true
            followId = null
            jobs.launch { list.scrollToItem(index) }
        }
    }
    offer?.let { proposed ->
        AlertDialog(onDismissRequest = { offer = null },
            title = { Text(tr("保留当前草稿？", "Keep your current draft?")) },
            text = { Text(proposed, maxLines = 6, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis) },
            dismissButton = { TextButton({ offer = null }) { Text(tr("保留", "Keep draft")) } },
            confirmButton = {
                TextButton({
                    if (client.isCurrent() && !busy) draft.change(draft.text + "\n" + proposed)
                    offer = null
                }) { Text(tr("追加到草稿", "Add to draft")) }
            })
    }

    Column(Modifier.fillMaxSize().padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        if (!keyboardVisible) {
            val pose = if (!active || paused || notice != Notice.Ready) Portrait.Idle
                else page?.messages?.firstOrNull { it.pending }?.portrait() ?: Portrait.Idle
            LioHeader(language, pose, active && !history && !showArchive && offer == null, compact,
                canBrowse = !busy, canRefresh = !busy,
                history = { if (page?.messages.isNullOrEmpty()) showArchive = true else history = true },
                refresh = { fetch() })
        }
        if (!keyboardVisible && !inArchivedChat && page != null) {
            V4FocusBar(
                frame = focusFrame,
                language = language,
                onStripFocus = {
                    val rev = ++focusRevision
                    focusFrame = focusFrame?.stripToNeutralPreview("ep-$rev")
                },
            )
        }
        if (inArchivedChat && !keyboardVisible) {
            Surface(color = MaterialTheme.colorScheme.secondaryContainer, shape = RoundedCornerShape(12.dp)) {
                Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        if (archiveConfig.onSendToArchived == null) {
                            tr("已恢复旧对话（只读预览，未新建重复会话）", "Viewing past chat (read-only · no duplicate created)")
                        } else {
                            tr("已恢复旧对话", "Resumed past chat")
                        },
                        Modifier.weight(1f),
                        style = MaterialTheme.typography.labelMedium,
                    )
                    TextButton(::returnToMainChat, enabled = !busy) { Text(tr("返回主对话", "Main chat")) }
                }
            }
        }
        if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
        val hint = when (notice) {
            Notice.Ready -> null
            Notice.Accepted -> tr("已收到问题，正在等待记录。", "Question accepted. Check again for the reply.")
            Notice.Unknown -> tr("结果未知。请核对原问题，先别重发。", "Outcome unknown. Check the original question before sending anything else.")
            Notice.Quota -> tr("今天的提问次数已用完。", "You’ve reached today’s question limit.")
            Notice.Refused -> tr("请求未获准。", "Request declined.")
            Notice.Conflict -> tr("原问题与回执不符，已暂停发送。", "Receipt conflict. Sending is paused.")
            Notice.InvalidInput -> tr("请缩短或修改问题后再发送。", "Shorten or edit your question before sending.")
            Notice.Invalid -> tr("无法核实记录，请核对后继续。", "Couldn’t verify this record. Check again.")
            Notice.Offline -> tr("无法读取，请稍后核对。", "Couldn’t load the conversation. Check again later.")
            Notice.Disabled -> tr("暂不支持进度查询，请核对对话。", "Progress unavailable. Check the conversation.")
            Notice.Expired -> tr("请重新登录。", "Please sign in again.")
        }
        if (pending && !keyboardVisible) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text(if (paused) tr("已暂停查看", "Updates paused") else tr("等待回复", "Waiting for Lio"),
                    Modifier.weight(1f), style = MaterialTheme.typography.labelLarge)
                TextButton({
                    if (watching == null) fetch(probe = true) else {
                        paused = true
                        watching = null
                    }
                }, enabled = !busy) {
                    Text(when {
                        watching != null -> tr("暂停查看进度", "Pause updates")
                        paused -> tr("继续查看", "Resume updates")
                        else -> tr("查看进度", "Progress")
                    })
                }
            }
        }
        LazyColumn(
            Modifier.weight(1f).fillMaxWidth().nestedScroll(userScroll),
            state = list,
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            if (page != null && page.messages.isNotEmpty() && page.nextBefore != null && !pending && notice == Notice.Ready) {
                item(key = "lio-earlier-messages") {
                    OutlinedButton(::loadEarlier, enabled = !busy, modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
                        Text(tr("更早的消息", "Earlier messages"))
                    }
                }
            }
            if (page == null || page.messages.isEmpty()) item {
                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    if (hint != null) Text(hint, color = MaterialTheme.colorScheme.error)
                    if (page == null && !busy) {
                        Button({ fetch() }, Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
                            Text(if (hint == null) tr("打开对话", "Open chat") else tr("核对", "Check"))
                        }
                    }
                    if (hint == null && !busy && !inArchivedChat) ChatWelcome(language, compact, page != null, ::put)
                }
            }
            items(page?.messages.orEmpty(), key = { it.messageId }) { message ->
                Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(spacing)) {
                    val measureQuestion = if (message.messageId == latestId) {
                        Modifier.onSizeChanged { questionHeight = it.height }
                    } else Modifier
                    Surface(Modifier.align(Alignment.End).widthIn(max = 300.dp).then(measureQuestion),
                        shape = RoundedCornerShape(20.dp, 20.dp, 6.dp, 20.dp), color = MaterialTheme.colorScheme.primaryContainer) {
                        Text(message.text, Modifier.padding(12.dp))
                    }
                    if (message.status != "failed" && message.answer.isNotEmpty()) {
                        ReplyBody(message, language, message === page?.messages?.lastOrNull() &&
                            message.status == "completed" && !pending && !busy && !inArchivedChat, ::put)
                    }
                    message.blocks1?.let { blocksPayload ->
                        LioBlocks1BatchView(
                            payload = blocksPayload,
                            language = language,
                            onAction = { uiAction ->
                                when (uiAction) {
                                    is LioBlocks1UiAction.MediaPickAction -> when (uiAction.action) {
                                        Blocks1MediaPickAction.PREVIEW_ITINERARY -> nav.open(AppDestination.Trips)
                                        Blocks1MediaPickAction.GET_A_RIDE -> nav.open(AppDestination.Ride)
                                        Blocks1MediaPickAction.FACE_TO_FACE -> nav.open(AppDestination.Translate)
                                        Blocks1MediaPickAction.SAVE_TO_CARDS -> nav.open(AppDestination.Me)
                                        Blocks1MediaPickAction.OPEN_PLACE -> nav.open(AppDestination.Toolkit)
                                        Blocks1MediaPickAction.COMPARE_ALTERNATIVE -> uiAction.card.title?.let(::put)
                                    }
                                    is LioBlocks1UiAction.DriverSecondary -> when (uiAction.action) {
                                        Blocks1DriverSecondaryAction.GET_A_RIDE -> nav.open(AppDestination.Ride)
                                        Blocks1DriverSecondaryAction.PLAY_AUDIO -> Unit
                                    }
                                    is LioBlocks1UiAction.ShopAction -> when (uiAction.action) {
                                        Blocks1ShopAction.SCAN_TAG -> nav.open(AppDestination.Scan)
                                        Blocks1ShopAction.ASK_SELLER -> uiAction.card.inquiryZh?.let(::put)
                                        else -> Unit
                                    }
                                    is LioBlocks1UiAction.TripDiffAction -> when (uiAction.action) {
                                        Blocks1TripDiffAction.PREVIEW_ITINERARY -> nav.open(AppDestination.Trips)
                                        else -> Unit
                                    }
                                    is LioBlocks1UiAction.InlineTool -> when (uiAction.action.action) {
                                        Blocks1InlineToolActionKind.SCAN_TAG -> nav.open(AppDestination.Scan)
                                        Blocks1InlineToolActionKind.SAVE_TO_CARDS -> nav.open(AppDestination.Me)
                                        Blocks1InlineToolActionKind.FACE_TO_FACE -> nav.open(AppDestination.Translate)
                                        Blocks1InlineToolActionKind.PREVIEW_ITINERARY -> nav.open(AppDestination.Trips)
                                        Blocks1InlineToolActionKind.GET_A_RIDE -> nav.open(AppDestination.Ride)
                                        Blocks1InlineToolActionKind.COMPARE_PRICES -> nav.open(AppDestination.Toolkit)
                                    }
                                    is LioBlocks1UiAction.CallEmergencyNumber -> cardActions.onDial?.invoke(uiAction.number)
                                    is LioBlocks1UiAction.MemoryToastAction -> nav.privacy()
                                    is LioBlocks1UiAction.OpenSource -> Unit
                                }
                            },
                        )
                    }
                    message.answerBlocksV2?.let { v2Batch ->
                        AnswerBlockV2BatchView(
                            batch = v2Batch,
                            language = language,
                            onAction = { uiAction ->
                                when (uiAction) {
                                    is AnswerBlockV2UiAction.FocusPlace -> {
                                        val rev = ++focusRevision
                                        focusFrame = LioV4FocusFrame(
                                            view = LioV4ViewGeneration("android-lio", "v-lio", rev),
                                            episodeId = "ep-$rev",
                                            mode = LioV4FocusMode.INSPECT,
                                            focusRefs = LioV4FocusRefs(subject = uiAction.place.placeRef),
                                        )
                                    }
                                    is AnswerBlockV2UiAction.PlaceAction -> {
                                        put(uiAction.place.name)
                                    }
                                    is AnswerBlockV2UiAction.ReviewTripDraft,
                                    is AnswerBlockV2UiAction.ReviewTripDiff,
                                    -> nav.open(AppDestination.Trips)
                                    is AnswerBlockV2UiAction.LaunchTool -> when (uiAction.entry.tool) {
                                        AnswerBlockV2Tool.TAXI, AnswerBlockV2Tool.RETURN_HOTEL -> nav.open(AppDestination.Ride)
                                        AnswerBlockV2Tool.TRANSPORT -> nav.open(AppDestination.Transport)
                                        AnswerBlockV2Tool.TRANSLATION, AnswerBlockV2Tool.FACE_TO_FACE -> nav.open(AppDestination.Translate)
                                        AnswerBlockV2Tool.SCAN, AnswerBlockV2Tool.MENU_ORDER -> nav.open(AppDestination.Scan)
                                        AnswerBlockV2Tool.NEARBY -> nav.open(AppDestination.Nearby)
                                        AnswerBlockV2Tool.ROADBOOK -> nav.open(AppDestination.Roadbook)
                                        AnswerBlockV2Tool.LOCAL_SUPPORT -> nav.open(AppDestination.Help)
                                        AnswerBlockV2Tool.METRO_GUIDE -> nav.openToday(TodayTool.Metro)
                                        AnswerBlockV2Tool.REMINDERS -> nav.reminders()
                                        else -> nav.open(AppDestination.Toolkit)
                                    }
                                    is AnswerBlockV2UiAction.OpenOfficialOrSourceLink,
                                    is AnswerBlockV2UiAction.ReviewPartnerOffer,
                                    -> Unit
                                }
                            },
                        )
                    }
                    message.itinerary?.let { ChatPlan(it, language, ::put) }
                    if (message.pending) Text(when {
                        paused -> tr("更新已暂停，可核对回答状态。", "Updates are paused. Check reply status for the latest result.")
                        message.progress != null -> message.progress
                        message.activity == "checking_places" -> tr("正在查找地点…", "Checking places…")
                        message.activity == "checking_weather" -> tr("正在核对天气…", "Checking the weather…")
                        message.activity == "checking_travel_information" -> tr("正在核对出行信息…", "Checking travel information…")
                        message.status == "sending" -> tr("正在等待处理…", "Waiting to start…")
                        else -> tr("正在回答…", "Working on it…")
                    })
                    if (message.failure != null) Text(if (message.failure == "quota")
                        tr("本次回答已达服务限额。", "Service limit reached for this reply.")
                        else tr("暂时无法确认回答。", "This answer is unavailable."))
                    if (message.status == "completed" && message.sources.isNotEmpty()) {
                        Text(message.sources.joinToString(" · "), style = MaterialTheme.typography.labelMedium)
                    }
                    if (message.status == "completed") {
                        val locale = cn.go2china.android.i18n.G2CLocale.normalize(language)
                        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                            Text(
                                if (nav.isProbe) tr("离线示例，未请求 AI。", "Offline sample · No AI request.")
                                else cn.go2china.android.i18n.G2CCopy.aiDisclaimer(locale),
                                Modifier.weight(1f),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            if (!nav.isProbe) {
                                TextButton(onClick = { nav.feedback(message.messageId) }) {
                                    Text(cn.go2china.android.i18n.G2CCopy.reportAiReply(locale))
                                }
                            }
                        }
                    }
                    key(page) {
                        LioReplyActions(service, requireNotNull(page), message, language, enabled = !busy,
                            onInspect = { if (watching != null) paused = true; watching = null },
                            put = ::put, cardActions = cardActions)
                    }
                }
            }
        }
        if (submitting) {
            Text(tr("正在发送…", "Sending…"), style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.primary)
        }
        if (hint != null && !page?.messages.isNullOrEmpty()) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(hint, Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
                TextButton({ fetch() }, enabled = !busy) { Text(tr("核对", "Check")) }
            }
        }
        if (earlierFailed && page != null && !keyboardVisible) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(tr("暂时看不到更早的消息，请再试一次。", "Couldn’t show earlier messages. Try again."),
                    Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
                TextButton(::loadEarlier, enabled = !busy) { Text(tr("重试", "Retry")) }
            }
        }
        if (readingHistory && page != null && !keyboardVisible) {
            TextButton({
                earlierTarget = null
                readingHistory = false
                followId = page.messages.lastOrNull()?.messageId
            }, Modifier.align(Alignment.End), enabled = !busy) {
                Icon(Icons.Default.KeyboardArrowDown, null)
                Text(tr("回到最新", "Latest"))
            }
        }
        LioComposer(language, draft, input, canSend, !busy,
            send = { fetch(sending = true) }, open = { fetch() }, needsRead = page == null)
    }
}
