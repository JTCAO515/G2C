package cn.go2china.android.hk.tools

import android.content.Intent
import android.speech.tts.TextToSpeech
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import cn.go2china.android.chinasim.*
import cn.go2china.android.i18n.G2CLocale
import java.util.Locale
import kotlinx.coroutines.delay

/**
 * Native Jetpack Compose Material3 interactive 5-Minute China Survival Simulator (#B05 China Sim).
 * Runs 100% offline ($0 LLM, zero network, zero PII) with optional Android TextToSpeech Mandarin cues.
 */
@Composable
internal fun Toolkit.ChinaSimPanel() {
    val context = LocalContext.current
    val locale = G2CLocale.normalize(language)
    val colors = MaterialTheme.colorScheme

    var simState by remember { mutableStateOf(ChinaSimEngine.start(ChinaSimMode.FULL_FIVE)) }
    var clockStarted by remember { mutableStateOf(false) }
    var audioEnabled by remember { mutableStateOf(true) }
    var showBrightFace by remember { mutableStateOf(false) }
    var nicknameInput by remember { mutableStateOf("") }
    var cityInput by remember { mutableStateOf("") }

    var ttsReady by remember { mutableStateOf(false) }
    val ttsHolder = remember { arrayOfNulls<TextToSpeech>(1) }
    val tts = remember(context) {
        TextToSpeech(context.applicationContext) { status ->
            if (status == TextToSpeech.SUCCESS) {
                ttsHolder[0]?.language = Locale.SIMPLIFIED_CHINESE
                ttsReady = true
            }
        }.also { ttsHolder[0] = it }
    }
    DisposableEffect(tts) {
        onDispose {
            tts.stop()
            tts.shutdown()
        }
    }

    LaunchedEffect(simState.mode, simState.isCompleted, clockStarted) {
        while (clockStarted && !simState.isCompleted) {
            delay(1000L)
            simState = ChinaSimEngine.advanceClock(simState, 1)
        }
    }

    fun speakZh(textZh: String) {
        if (audioEnabled && ttsReady) {
            tts.speak(textZh, TextToSpeech.QUEUE_FLUSH, null, "g2c-china-sim")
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

        // Mode selector & audio/restart controls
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
                        simState = ChinaSimEngine.start(mode)
                    },
                    label = { Text(ChinaSimCopy.modeLabel(mode, locale)) },
                )
            }
            Spacer(Modifier.weight(1f))
            TextButton(onClick = {
                audioEnabled = !audioEnabled
                if (!audioEnabled) tts.stop()
            }) {
                Text(if (audioEnabled) t("语音:开", "Audio:On") else t("语音:关", "Muted"))
            }
        }

        // Metrics strip
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            SimMetricChip(
                label = t("关卡", "Level"),
                value = "${(simState.currentIndex + 1).coerceAtMost(simState.levels.size)}/${simState.levels.size}",
                modifier = Modifier.weight(1f),
            )
            SimMetricChip(
                label = t("用时", "Time"),
                value = "${simState.totalElapsedSeconds}s",
                modifier = Modifier.weight(1f),
            )
            SimMetricChip(
                label = t("得分", "Score"),
                value = "${simState.score}",
                modifier = Modifier.weight(1f),
            )
            SimMetricChip(
                label = t("失误", "Mistakes"),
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
                        label = { Text(t("虚拟昵称（可选，严禁填真实隐私）", "Virtual nickname (optional, zero PII)")) },
                    )
                    OutlinedTextField(
                        value = cityInput,
                        onValueChange = { cityInput = it },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                        label = { Text(t("出发城市或中国首站", "Departure or target city")) },
                    )
                    if (stamp.piiBlocked) {
                        Text(
                            text = t("检测到疑似个人隐私，已自动过滤。", "Personal details detected and stripped automatically."),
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
                            context.startActivity(Intent.createChooser(intent, ChinaSimCopy.shareButton(locale)))
                        },
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(ChinaSimCopy.shareButton(locale))
                    }
                    OutlinedButton(
                        onClick = {
                            clockStarted = false
                            simState = ChinaSimEngine.start(simState.mode)
                        },
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(t("再玩一局", "Play again"))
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
                                    Text(t("重播", "Play"))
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
                                Text(t("扫码支付 ¥28.00", "Scan QR & Pay ¥28.00"))
                            }
                            OutlinedButton(onClick = { dispatch(ChinaSimAction.PayTryCash) }, modifier = Modifier.fillMaxWidth()) {
                                Text(t("递出 ¥100 现金大钞", "Hand ¥100 Cash Note"))
                            }
                        } else {
                            Button(onClick = { dispatch(ChinaSimAction.PaySplit240) }, modifier = Modifier.fillMaxWidth()) {
                                Text(t("拆成 ¥120 + ¥120（省 ¥7.20 · 0%）", "Split ¥120 + ¥120 (Save ¥7.20 · 0%)"))
                            }
                            OutlinedButton(onClick = { dispatch(ChinaSimAction.PaySingle240) }, modifier = Modifier.fillMaxWidth()) {
                                Text(t("单笔付 ¥240（承担 ¥7.20 手续费）", "Pay ¥240 at once (¥7.20 fee)"))
                            }
                        }

                        ChinaSimLevel.HSR_GATE -> if (simState.subStep == 0) {
                            OutlinedButton(
                                onClick = { dispatch(ChinaSimAction.HsrChooseMainlandIdLane) },
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Text(t("二代身份证自助通道（禁入）", "Mainland ID Auto-Lane (Blocked)"))
                            }
                            Button(
                                onClick = { dispatch(ChinaSimAction.HsrChoosePassportLane) },
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Text(t("人工 / 外籍护照识别通道", "Manual / Foreign Passport Lane"))
                            }
                        } else {
                            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                for (color in PlatformColor.entries) {
                                    val swatch = when (color) {
                                        PlatformColor.BLUE -> Color(0xFF1F4F99)
                                        PlatformColor.YELLOW -> Color(0xFF9B6C08)
                                        PlatformColor.GREEN -> Color(0xFF145C42)
                                        PlatformColor.PURPLE -> Color(0xFF642966)
                                        PlatformColor.ORANGE -> Color(0xFFB84A16)
                                    }
                                    Button(
                                        onClick = { dispatch(ChinaSimAction.HsrChoosePlatformColor(color)) },
                                        modifier = Modifier.weight(1f),
                                        colors = ButtonDefaults.buttonColors(containerColor = swatch, contentColor = Color.White),
                                        contentPadding = PaddingValues(horizontal = 4.dp, vertical = 10.dp),
                                    ) {
                                        Text(color.name.take(3), style = MaterialTheme.typography.labelMedium)
                                    }
                                }
                            }
                        }

                        ChinaSimLevel.MENU_DECODE -> if (simState.subStep == 0) {
                            FilledTonalButton(
                                onClick = { dispatch(ChinaSimAction.MenuActivateLens) },
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Text(
                                    if (simState.menuLensActive) {
                                        t("Lio 译码已开 — 致敏食材与杂费已高亮", "Lio Lens Active — Allergens & Fees Highlighted")
                                    } else {
                                        t("开启 Lio 镜头译码", "Activate Lio Lens Decode")
                                    },
                                )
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
                                    t("默认勾选：茶位纸巾费 ¥8（取消勾选省 ¥8）", "Pre-checked: 茶位纸巾费 ¥8 (Uncheck optional fee)"),
                                    style = MaterialTheme.typography.bodySmall,
                                )
                            }
                            OutlinedButton(
                                onClick = { dispatch(ChinaSimAction.MenuChoosePeanutDish) },
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Text(
                                    if (simState.menuLensActive) {
                                        "担担面 — ${t("含花生碎/花生酱（避开）", "Contains Peanuts")}"
                                    } else {
                                        "担担面（含花生碎、花生酱）"
                                    },
                                )
                            }
                            OutlinedButton(
                                onClick = { dispatch(ChinaSimAction.MenuChooseLardDish) },
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Text(
                                    if (simState.menuLensActive) {
                                        "猪油拌饭 — ${t("含猪油（避开）", "Contains Pork Lard")}"
                                    } else {
                                        "猪油拌饭（含猪油）"
                                    },
                                )
                            }
                            Button(
                                onClick = { dispatch(ChinaSimAction.MenuChooseSafeDish) },
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Text(
                                    if (simState.menuLensActive) {
                                        "清炒时蔬豆腐煲 — ${t("菜籽油（安全可选）", "Rapeseed Oil · Safe")}"
                                    } else {
                                        "清炒时蔬豆腐煲（菜籽油）"
                                    },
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
                                Text(t("一键全屏出示纯中文忌口卡", "Show Pure Chinese Allergy Card"))
                            }
                        }

                        ChinaSimLevel.RIDE_CODE -> {
                            OutlinedCard(Modifier.fillMaxWidth()) {
                                Row(
                                    Modifier.fillMaxWidth().padding(10.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                ) {
                                    Text("“${ChinaSimConstants.RIDE_PROMPT_VOICE_ZH}”", fontWeight = FontWeight.Bold)
                                    TextButton(onClick = { speakZh(ChinaSimConstants.RIDE_PROMPT_VOICE_ZH) }) {
                                        Text(t("播放", "Play"))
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
                                Text(t("china-nia-arrival-fee.org（收费 $49）", "china-nia-arrival-fee.org ($49 Fee)"))
                            }
                            Button(
                                onClick = { dispatch(ChinaSimAction.NiaChooseOfficialFree) },
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Text(t("官方 NIA 免费电子入境卡（¥0 免费）", "Official NIA Digital Arrival Card (¥0 Free)"))
                            }
                            OutlinedButton(
                                onClick = { dispatch(ChinaSimAction.NiaChooseTerminalTout) },
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Text(t("付 $30 现金给航站楼陌生带路人", "Pay $30 cash to hallway helper"))
                            }
                        } else {
                            Button(
                                onClick = { dispatch(ChinaSimAction.TaxChooseCustomsBeforeBagDrop) },
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Text(t("托运前带未拆封商品过海关验核盖章", "Verify sealed goods at Customs BEFORE bag drop"))
                            }
                            OutlinedButton(
                                onClick = { dispatch(ChinaSimAction.TaxChoosePackCheckedFirst) },
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Text(t("先托运行李再找海关补盖章", "Check bags first, then ask Customs"))
                            }
                            OutlinedButton(
                                onClick = { dispatch(ChinaSimAction.TaxChooseSkipCustoms) },
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Text(t("跳过海关查验直接登机", "Skip Customs and board directly"))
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
                Text(
                    text = ChinaSimConstants.BRIGHT_FACE_ALLERGY_ZH,
                    style = MaterialTheme.typography.headlineSmall,
                    fontWeight = FontWeight.Bold,
                    color = Color(0xFF1F1A15),
                )
            },
            confirmButton = {
                Button(onClick = {
                    showBrightFace = false
                    dispatch(ChinaSimAction.MenuConfirmBrightFaceShown)
                }) {
                    Text(t("服务员已确认 — 下一关", "Staff Confirmed — Continue"))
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
