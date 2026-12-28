package cn.go2china.android.hk.tools

import android.content.Intent
import android.speech.tts.TextToSpeech
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import cn.go2china.android.chinasim.*
import cn.go2china.android.i18n.G2CLocale
import java.util.Locale
import kotlinx.coroutines.delay

/**
 * Native Jetpack Compose Material3 interactive 5-Minute China Survival Simulator (#B05 China Sim).
 * Runs 100% offline ($0 LLM, zero network, zero PII) with lifecycle-safe Mandarin TextToSpeech
 * and complete 8-language (`en/zh/ja/ko/fr/es/ru/de`) localization via [ChinaSimCopy].
 */
@Composable
internal fun Toolkit.ChinaSimPanel() {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    val locale = G2CLocale.normalize(language)
    val colors = MaterialTheme.colorScheme

    var simState by remember { mutableStateOf(ChinaSimEngine.start(ChinaSimMode.FULL_FIVE)) }
    var clockStarted by remember { mutableStateOf(false) }
    var isForeground by remember { mutableStateOf(true) }
    var audioEnabled by remember { mutableStateOf(true) }
    var showBrightFace by remember { mutableStateOf(false) }
    var nicknameInput by remember { mutableStateOf("") }
    var cityInput by remember { mutableStateOf("") }

    var ttsEngine by remember { mutableStateOf<TextToSpeech?>(null) }
    var ttsReady by remember { mutableStateOf(false) }

    DisposableEffect(context, lifecycleOwner) {
        var disposed = false
        var localEngine: TextToSpeech? = null
        localEngine = TextToSpeech(context.applicationContext) { status ->
            if (disposed) return@TextToSpeech
            val active = localEngine ?: return@TextToSpeech
            if (status == TextToSpeech.SUCCESS) {
                val langResult = active.setLanguage(Locale.SIMPLIFIED_CHINESE)
                ttsReady = langResult != TextToSpeech.LANG_MISSING_DATA &&
                    langResult != TextToSpeech.LANG_NOT_SUPPORTED
            } else {
                ttsReady = false
            }
        }
        ttsEngine = localEngine

        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_STOP -> {
                    isForeground = false
                    localEngine?.stop()
                }
                Lifecycle.Event.ON_START -> {
                    isForeground = true
                }
                else -> Unit
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)

        onDispose {
            disposed = true
            lifecycleOwner.lifecycle.removeObserver(observer)
            ttsReady = false
            ttsEngine = null
            localEngine?.stop()
            localEngine?.shutdown()
        }
    }

    LaunchedEffect(simState.mode, simState.isCompleted, clockStarted, isForeground) {
        while (clockStarted && isForeground && !simState.isCompleted) {
            delay(1000L)
            simState = ChinaSimEngine.advanceClock(simState, 1)
        }
    }

    fun speakZh(textZh: String) {
        if (audioEnabled && ttsReady) {
            ttsEngine?.speak(textZh, TextToSpeech.QUEUE_FLUSH, null, "g2c-china-sim")
        }
    }

    fun dispatch(action: ChinaSimAction) {
        clockStarted = true
        val prevVoice = simState.voiceSubtitleZh
        val next = ChinaSimEngine.apply(action, simState)
        simState = next
        val nextVoice = next.voiceSubtitleZh
        if (nextVoice != null && nextVoice != prevVoice) {
            speakZh(nextVoice)
        }
    }

    Column(verticalArrangement = Arrangement.spacedBy(12.dp), modifier = Modifier.fillMaxWidth()) {
        Text(
            text = ChinaSimCopy.title(locale),
            style = MaterialTheme.typography.headlineSmall,
            fontWeight = FontWeight.Bold,
        )
        Note(ChinaSimCopy.lede(locale))

        // Mandatory trademark non-affiliation disclaimer
        Surface(
            shape = RoundedCornerShape(14.dp),
            color = colors.surfaceContainerLow,
            border = BorderStroke(1.dp, colors.outlineVariant),
        ) {
            Text(
                text = ChinaSimCopy.disclaimer(locale),
                modifier = Modifier.fillMaxWidth().padding(12.dp),
                style = MaterialTheme.typography.bodySmall,
                fontWeight = FontWeight.SemiBold,
                color = colors.onSurfaceVariant,
            )
        }

        // Mode selector & audio control
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            for (mode in ChinaSimMode.entries) {
                FilterChip(
                    selected = simState.mode == mode,
                    onClick = {
                        clockStarted = false
                        ttsEngine?.stop()
                        simState = ChinaSimEngine.start(mode)
                    },
                    label = { Text(ChinaSimCopy.modeLabel(mode, locale)) },
                )
            }
            Spacer(Modifier.weight(1f))
            TextButton(onClick = {
                audioEnabled = !audioEnabled
                if (!audioEnabled) ttsEngine?.stop()
            }) {
                Text(ChinaSimCopy.audioToggle(audioEnabled, locale))
            }
        }

        // Metrics strip
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            SimMetricChip(
                label = ChinaSimCopy.metricLevel(locale),
                value = "${(simState.currentIndex + 1).coerceAtMost(simState.levels.size)}/${simState.levels.size}",
                modifier = Modifier.weight(1f),
            )
            SimMetricChip(
                label = ChinaSimCopy.metricTime(locale),
                value = "${simState.totalElapsedSeconds}s",
                modifier = Modifier.weight(1f),
            )
            SimMetricChip(
                label = ChinaSimCopy.metricScore(locale),
                value = "${simState.score}",
                modifier = Modifier.weight(1f),
            )
            SimMetricChip(
                label = ChinaSimCopy.metricMistakes(locale),
                value = "${simState.mistakes}",
                modifier = Modifier.weight(1f),
            )
        }

        // Live feedback banner
        val feedbackColor = when (simState.feedbackKind) {
            ChinaSimFeedbackKind.SUCCESS -> colors.tertiary
            ChinaSimFeedbackKind.EASTER_EGG -> colors.primary
            ChinaSimFeedbackKind.MISTAKE -> colors.error
            else -> colors.onSurfaceVariant
        }
        Surface(
            shape = RoundedCornerShape(14.dp),
            color = colors.surfaceContainer,
            border = BorderStroke(1.dp, colors.outlineVariant),
        ) {
            Text(
                text = ChinaSimCopy.feedback(simState.feedbackCode, locale),
                modifier = Modifier.fillMaxWidth().padding(12.dp),
                style = MaterialTheme.typography.bodyMedium,
                fontWeight = FontWeight.SemiBold,
                color = feedbackColor,
            )
        }

        if (simState.isCompleted) {
            val stamp = ChinaSimStampSummary.make(simState, locale, nicknameInput, cityInput)
            Surface(
                shape = RoundedCornerShape(18.dp),
                color = colors.primaryContainer.copy(alpha = 0.45f),
                border = BorderStroke(1.5.dp, colors.primary),
            ) {
                Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(
                        text = ChinaSimCopy.completedHeading(locale),
                        style = MaterialTheme.typography.titleLarge,
                        fontWeight = FontWeight.Bold,
                        color = colors.primary,
                    )
                    Text(
                        text = "CHINA READY · ${stamp.rank.label} (TOP ${stamp.rank.topPercentile}%) · ${stamp.formattedDuration} · ¥${String.format(Locale.US, "%.2f", stamp.feeSavedRmb)}",
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.Bold,
                    )
                    Text(
                        text = "${stamp.nickname} · ${stamp.departureCity} · Ref ${stamp.anonymousRef} · Zero PII",
                        style = MaterialTheme.typography.bodySmall,
                        color = colors.onSurfaceVariant,
                    )
                    OutlinedTextField(
                        value = nicknameInput,
                        onValueChange = { nicknameInput = it },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                        label = { Text(ChinaSimCopy.nicknameLabel(locale)) },
                    )
                    OutlinedTextField(
                        value = cityInput,
                        onValueChange = { cityInput = it },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                        label = { Text(ChinaSimCopy.cityLabel(locale)) },
                    )
                    if (stamp.piiBlocked) {
                        Text(
                            text = ChinaSimCopy.piiBlockedNotice(locale),
                            style = MaterialTheme.typography.bodySmall,
                            color = colors.error,
                        )
                    }
                    Button(
                        onClick = {
                            val shareText = "${ChinaSimCopy.completedHeading(locale)} " +
                                "Rank ${stamp.rank.label} (${stamp.formattedDuration}) — ${stamp.universalLinkUrl}"
                            val intent = Intent(Intent.ACTION_SEND).apply {
                                type = "text/plain"
                                putExtra(Intent.EXTRA_TEXT, shareText)
                            }
                            runCatching {
                                context.startActivity(Intent.createChooser(intent, ChinaSimCopy.shareButton(locale)))
                            }
                        },
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(ChinaSimCopy.shareButton(locale))
                    }
                    OutlinedButton(
                        onClick = {
                            clockStarted = false
                            ttsEngine?.stop()
                            simState = ChinaSimEngine.start(simState.mode)
                        },
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(ChinaSimCopy.playAgain(locale))
                    }
                }
            }
        } else {
            val active = simState.currentLevel
            if (active != null) {
                Surface(
                    shape = RoundedCornerShape(18.dp),
                    color = colors.surface,
                    border = BorderStroke(1.dp, colors.outlineVariant),
                ) {
                    Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Text(
                            text = ChinaSimCopy.levelTitle(active, locale),
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.Bold,
                        )
                        simState.voiceSubtitleZh?.let { zhLine ->
                            OutlinedCard(Modifier.fillMaxWidth()) {
                                Row(
                                    Modifier.fillMaxWidth().padding(10.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                ) {
                                    Text(zhLine, modifier = Modifier.weight(1f), fontWeight = FontWeight.Bold)
                                    TextButton(onClick = { speakZh(zhLine) }) {
                                        Text(ChinaSimCopy.playVoice(locale))
                                    }
                                }
                            }
                        }
                        Text(
                            text = ChinaSimCopy.prompt(active, simState.subStep, locale),
                            style = MaterialTheme.typography.bodyMedium,
                        )

                        when (active) {
                            ChinaSimLevel.PAY_SCAN -> if (simState.subStep == 0) {
                                Button(onClick = { dispatch(ChinaSimAction.PayConfirm28) }, modifier = Modifier.fillMaxWidth()) {
                                    Text(ChinaSimCopy.l1Pay28(locale))
                                }
                                OutlinedButton(onClick = { dispatch(ChinaSimAction.PayTryCash) }, modifier = Modifier.fillMaxWidth()) {
                                    Text(ChinaSimCopy.l1TryCash(locale))
                                }
                            } else {
                                Button(onClick = { dispatch(ChinaSimAction.PaySplit240) }, modifier = Modifier.fillMaxWidth()) {
                                    Text(ChinaSimCopy.l1Split240(locale))
                                }
                                OutlinedButton(onClick = { dispatch(ChinaSimAction.PaySingle240) }, modifier = Modifier.fillMaxWidth()) {
                                    Text(ChinaSimCopy.l1Single240(locale))
                                }
                            }

                            ChinaSimLevel.HSR_GATE -> if (simState.subStep == 0) {
                                OutlinedButton(
                                    onClick = { dispatch(ChinaSimAction.HsrChooseMainlandIdLane) },
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Text(ChinaSimCopy.l2MainlandIdLane(locale))
                                }
                                Button(
                                    onClick = { dispatch(ChinaSimAction.HsrChoosePassportLane) },
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Text(ChinaSimCopy.l2PassportLane(locale))
                                }
                            } else {
                                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                    for (pair in PlatformColor.entries.chunked(2)) {
                                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                            for (color in pair) {
                                                val badgeColor = when (color) {
                                                    PlatformColor.BLUE -> Color(0xFF1F4F99)
                                                    PlatformColor.YELLOW -> Color(0xFFD4A017)
                                                    PlatformColor.GREEN -> Color(0xFF145C42)
                                                    PlatformColor.PURPLE -> Color(0xFF7B2CBF)
                                                    PlatformColor.ORANGE -> Color(0xFFD95D1E)
                                                }
                                                OutlinedButton(
                                                    onClick = { dispatch(ChinaSimAction.HsrChoosePlatformColor(color)) },
                                                    modifier = Modifier.weight(1f),
                                                    shape = RoundedCornerShape(14.dp),
                                                ) {
                                                    Row(
                                                        verticalAlignment = Alignment.CenterVertically,
                                                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                                                    ) {
                                                        Box(
                                                            modifier = Modifier
                                                                .size(14.dp)
                                                                .background(badgeColor, CircleShape)
                                                                .border(1.dp, colors.outlineVariant, CircleShape),
                                                        )
                                                        Text(
                                                            text = ChinaSimCopy.platformColorLabel(color, locale),
                                                            style = MaterialTheme.typography.labelLarge,
                                                            color = colors.onSurface,
                                                        )
                                                    }
                                                }
                                            }
                                            if (pair.size == 1) Spacer(Modifier.weight(1f))
                                        }
                                    }
                                }
                            }

                            ChinaSimLevel.MENU_DECODE -> if (simState.subStep == 0) {
                                FilledTonalButton(
                                    onClick = { dispatch(ChinaSimAction.MenuActivateLens) },
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Text(ChinaSimCopy.l3LensButton(simState.menuLensActive, locale))
                                }
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                                ) {
                                    Checkbox(
                                        checked = !simState.menuTeaFeeRemoved,
                                        onCheckedChange = { dispatch(ChinaSimAction.MenuToggleTeaFee) },
                                    )
                                    Text(
                                        text = ChinaSimCopy.l3TeaFeeToggle(locale),
                                        style = MaterialTheme.typography.bodySmall,
                                    )
                                }
                                OutlinedButton(
                                    onClick = { dispatch(ChinaSimAction.MenuChoosePeanutDish) },
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Text(
                                        if (simState.menuLensActive) ChinaSimCopy.l3DishDecoded(0, locale) else "担担面（含花生碎、花生酱）",
                                    )
                                }
                                OutlinedButton(
                                    onClick = { dispatch(ChinaSimAction.MenuChooseLardDish) },
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Text(
                                        if (simState.menuLensActive) ChinaSimCopy.l3DishDecoded(1, locale) else "猪油拌饭（含猪油）",
                                    )
                                }
                                Button(
                                    onClick = { dispatch(ChinaSimAction.MenuChooseSafeDish) },
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Text(
                                        if (simState.menuLensActive) ChinaSimCopy.l3DishDecoded(2, locale) else "清炒时蔬豆腐煲（菜籽油）",
                                    )
                                }
                            } else {
                                Surface(
                                    shape = RoundedCornerShape(16.dp),
                                    color = Color.White,
                                    border = BorderStroke(2.dp, colors.error),
                                ) {
                                    Text(
                                        text = ChinaSimConstants.BRIGHT_FACE_ALLERGY_ZH,
                                        modifier = Modifier.fillMaxWidth().padding(16.dp),
                                        style = MaterialTheme.typography.titleMedium,
                                        fontWeight = FontWeight.Bold,
                                        color = Color(0xFF1F1A15),
                                    )
                                }
                                Button(
                                    onClick = { showBrightFace = true },
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Text(ChinaSimCopy.l3ShowBrightFace(locale))
                                }
                            }

                            ChinaSimLevel.RIDE_CODE -> {
                                OutlinedCard(Modifier.fillMaxWidth()) {
                                    Row(
                                        Modifier.fillMaxWidth().padding(10.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                    ) {
                                        Text(
                                            text = "“${ChinaSimConstants.RIDE_PROMPT_VOICE_ZH}”",
                                            modifier = Modifier.weight(1f),
                                            fontWeight = FontWeight.Bold,
                                        )
                                        TextButton(onClick = { speakZh(ChinaSimConstants.RIDE_PROMPT_VOICE_ZH) }) {
                                            Text(ChinaSimCopy.playVoice(locale))
                                        }
                                    }
                                }
                                if (simState.subStep == 0) {
                                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                        for (code in listOf("3729", "7392", "7329", "8829")) {
                                            OutlinedButton(
                                                onClick = { dispatch(ChinaSimAction.RideChooseTail4(code)) },
                                                modifier = Modifier.weight(1f),
                                                contentPadding = PaddingValues(horizontal = 4.dp, vertical = 10.dp),
                                            ) {
                                                Text(code)
                                            }
                                        }
                                    }
                                } else {
                                    for (plate in listOf("沪A·D8892", ChinaSimConstants.VIRTUAL_PLATE_ZH, "沪B·D8829")) {
                                        OutlinedButton(
                                            onClick = { dispatch(ChinaSimAction.RideChoosePlate(plate)) },
                                            modifier = Modifier.fillMaxWidth(),
                                        ) {
                                            Text(plate)
                                        }
                                    }
                                }
                            }

                            ChinaSimLevel.AIRPORT_NIA -> if (simState.subStep == 0) {
                                OutlinedButton(
                                    onClick = { dispatch(ChinaSimAction.NiaChooseFakePaid49) },
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Text(ChinaSimCopy.l5FakePaid(locale))
                                }
                                Button(
                                    onClick = { dispatch(ChinaSimAction.NiaChooseOfficialFree) },
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Text(ChinaSimCopy.l5OfficialFree(locale))
                                }
                                OutlinedButton(
                                    onClick = { dispatch(ChinaSimAction.NiaChooseTerminalTout) },
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Text(ChinaSimCopy.l5TerminalTout(locale))
                                }
                            } else {
                                Button(
                                    onClick = { dispatch(ChinaSimAction.TaxChooseCustomsBeforeBagDrop) },
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Text(ChinaSimCopy.l5CustomsVerify(locale))
                                }
                                OutlinedButton(
                                    onClick = { dispatch(ChinaSimAction.TaxChoosePackCheckedFirst) },
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Text(ChinaSimCopy.l5PackChecked(locale))
                                }
                                OutlinedButton(
                                    onClick = { dispatch(ChinaSimAction.TaxChooseSkipCustoms) },
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Text(ChinaSimCopy.l5SkipCustoms(locale))
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    if (showBrightFace) {
        AlertDialog(
            onDismissRequest = { showBrightFace = false },
            containerColor = Color.White,
            title = null,
            text = {
                Column(Modifier.verticalScroll(rememberScrollState())) {
                    Text(
                        text = ChinaSimConstants.BRIGHT_FACE_ALLERGY_ZH,
                        style = MaterialTheme.typography.headlineSmall,
                        fontWeight = FontWeight.Bold,
                        color = Color(0xFF1F1A15),
                    )
                }
            },
            confirmButton = {
                Button(onClick = {
                    showBrightFace = false
                    dispatch(ChinaSimAction.MenuConfirmBrightFaceShown)
                }) {
                    Text(ChinaSimCopy.l3BrightFaceConfirm(locale))
                }
            },
        )
    }
}

@Composable
private fun SimMetricChip(label: String, value: String, modifier: Modifier = Modifier) {
    Surface(
        modifier = modifier,
        shape = RoundedCornerShape(12.dp),
        color = MaterialTheme.colorScheme.surfaceContainerLow,
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
    ) {
        Column(Modifier.padding(horizontal = 8.dp, vertical = 8.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Text(label, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(value, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
        }
    }
}
