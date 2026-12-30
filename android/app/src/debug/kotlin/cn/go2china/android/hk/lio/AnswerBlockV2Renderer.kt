package cn.go2china.android.hk.lio

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import cn.go2china.android.hk.lio.v4.*
import cn.go2china.android.hk.trips.BrightFaceRejectReason
import cn.go2china.android.hk.trips.BrightFaceResult
import cn.go2china.android.hk.trips.BrightFaceShowCard
import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import java.time.Instant

/**
 * Jetpack Compose (Material3) renderers for Build 109–113 closed `AnswerBlock.v2` and `blocks.1`
 * structured answer cards, v4 Focus Bar, ADR-0018 Official-Exclusive zero-commission red-badged cards,
 * Pure Simplified Chinese BrightFace fullscreen cards (single thanks == 1), High-Contrast Offline
 * Emergency 120/12367 cards, and Allergy Cross-Contamination / Non-Clinical Disclaimer banners.
 */
private val OfficialCrimson = Color(0xFFB32840)
private val EmergencyRed = Color(0xFF9E1C28)
private val EmergencyDarkBg = Color(0xFF2B0B0E)
private val EmergencyAmber = Color(0xFFFFD166)
private val WarningCrimson = Color(0xFF88222C)

sealed interface AnswerBlockV2UiAction {
    data class FocusPlace(val place: AnswerBlockV2Place) : AnswerBlockV2UiAction
    data class PlaceAction(val place: AnswerBlockV2Place, val action: AnswerBlockV2PlaceAction) : AnswerBlockV2UiAction
    data class ReviewTripDraft(val draft: AnswerBlockV2Block.TripDraftCard) : AnswerBlockV2UiAction
    data class ReviewTripDiff(val diff: AnswerBlockV2Block.TripDiffCard) : AnswerBlockV2UiAction
    data class LaunchTool(val entry: AnswerBlockV2ToolEntry) : AnswerBlockV2UiAction
    data class OpenOfficialOrSourceLink(val card: AnswerBlockV2Block.VerifiedLinkCard) : AnswerBlockV2UiAction
    data class ReviewPartnerOffer(val card: AnswerBlockV2Block.CommerceActionCard) : AnswerBlockV2UiAction
}

sealed interface LioBlocks1UiAction {
    data class MediaPickAction(val card: LioBlocks1Block.MediaPickCard, val action: Blocks1MediaPickAction) : LioBlocks1UiAction
    data class DriverSecondary(val card: LioBlocks1Block.DriverActionCard, val action: Blocks1DriverSecondaryAction) : LioBlocks1UiAction
    data class ShopAction(val card: LioBlocks1Block.ShopCard, val action: Blocks1ShopAction) : LioBlocks1UiAction
    data class TripDiffAction(val card: LioBlocks1Block.TripDiffCard, val action: Blocks1TripDiffAction) : LioBlocks1UiAction
    data class InlineTool(val action: LioBlocks1Block.InlineToolAction) : LioBlocks1UiAction
    data class MemoryToastAction(val toast: LioBlocks1Block.MemoryToast, val action: Blocks1MemoryToastAction) : LioBlocks1UiAction
    data class CallEmergencyNumber(val label: String, val number: String) : LioBlocks1UiAction
    data class OpenSource(val source: Blocks1LegacyCard.Source) : LioBlocks1UiAction
}

@Composable
internal fun OfficialExclusiveZeroCommissionBadge(
    language: String,
    modifier: Modifier = Modifier,
) {
    val locale = G2CLocale.normalize(language)
    Column(modifier = modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Surface(
            shape = RoundedCornerShape(999.dp),
            color = OfficialCrimson,
        ) {
            Text(
                text = G2CCopy.officialChannelBadge(locale),
                modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
                style = MaterialTheme.typography.labelMedium,
                fontWeight = FontWeight.Bold,
                color = Color.White,
            )
        }
        Text(
            text = G2CCopy.officialZeroCommissionNote(locale),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
internal fun AllergyCrossContaminationBanner(
    language: String,
    modifier: Modifier = Modifier,
) {
    val locale = G2CLocale.normalize(language)
    val colors = MaterialTheme.colorScheme
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(14.dp),
        color = colors.errorContainer.copy(alpha = 0.65f),
        border = BorderStroke(1.dp, OfficialCrimson.copy(alpha = 0.6f)),
    ) {
        Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(
                text = G2CCopy.allergyCrossContaminationTitle(locale),
                style = MaterialTheme.typography.labelLarge,
                fontWeight = FontWeight.Bold,
                color = colors.onErrorContainer,
            )
            Text(
                text = G2CCopy.allergyCrossContaminationBanner(locale),
                style = MaterialTheme.typography.bodySmall,
                color = colors.onErrorContainer,
            )
        }
    }
}

@Composable
internal fun NonClinicalDisclaimerBanner(
    language: String,
    modifier: Modifier = Modifier,
) {
    val locale = G2CLocale.normalize(language)
    val colors = MaterialTheme.colorScheme
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(14.dp),
        color = colors.secondaryContainer.copy(alpha = 0.72f),
        border = BorderStroke(1.dp, colors.outlineVariant),
    ) {
        Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(
                text = G2CCopy.nonClinicalDisclaimerTitle(locale),
                style = MaterialTheme.typography.labelLarge,
                fontWeight = FontWeight.Bold,
                color = colors.onSecondaryContainer,
            )
            Text(
                text = G2CCopy.nonClinicalDisclaimerBanner(locale),
                style = MaterialTheme.typography.bodySmall,
                color = colors.onSecondaryContainer,
            )
        }
    }
}

/**
 * High-contrast offline emergency card highlighting 120 (Medical), 110 (Police), 119 (Fire),
 * 122 (Traffic), 12308 (Consular Protection), and clearly separated 12367 (NIA Immigration ONLY).
 */
@Composable
internal fun EmergencyHighContrastCard(
    language: String,
    onSelectNumber: ((label: String, number: String) -> Unit)? = null,
    modifier: Modifier = Modifier,
) {
    val locale = G2CLocale.normalize(language)
    val entries = remember(locale) { G2CCopy.emergencyNumbers(locale) }
    val primaryEmergency = remember(entries) { entries.filter { it.number != "12367" } }
    val niaEntry = remember(entries) { entries.firstOrNull { it.number == "12367" } }

    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(20.dp),
        color = EmergencyDarkBg,
        border = BorderStroke(1.5.dp, EmergencyRed),
    ) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    text = G2CCopy.emergencyTitle(locale),
                    modifier = Modifier.weight(1f).semantics { heading() },
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.ExtraBold,
                    color = Color.White,
                )
                Surface(shape = RoundedCornerShape(999.dp), color = EmergencyRed) {
                    Text(
                        text = G2CCopy.emergencyOfflineBadge(locale),
                        modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp),
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = FontWeight.Bold,
                        color = Color.White,
                    )
                }
            }

            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                for (entry in primaryEmergency) {
                    val isMedical120 = entry.number == "120"
                    Surface(
                        shape = RoundedCornerShape(14.dp),
                        color = if (isMedical120) EmergencyRed else Color(0xFF3E1519),
                        border = BorderStroke(1.dp, if (isMedical120) Color.White.copy(alpha = 0.7f) else Color.White.copy(alpha = 0.18f)),
                        modifier = Modifier.fillMaxWidth().semantics {
                            contentDescription = "${entry.number} · ${entry.title} · ${entry.note}"
                        }.then(
                            if (onSelectNumber != null) {
                                Modifier.clickable(role = Role.Button) { onSelectNumber(entry.title, entry.number) }
                            } else {
                                Modifier
                            },
                        ),
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp).padding(horizontal = 14.dp, vertical = 10.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            Text(
                                text = entry.number,
                                fontSize = 24.sp,
                                fontWeight = FontWeight.ExtraBold,
                                color = if (isMedical120) Color.White else EmergencyAmber,
                            )
                            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                Text(
                                    text = "${entry.title} · ${entry.zhLabel}",
                                    style = MaterialTheme.typography.titleSmall,
                                    fontWeight = FontWeight.Bold,
                                    color = Color.White,
                                )
                                Text(
                                    text = entry.note,
                                    style = MaterialTheme.typography.bodySmall,
                                    color = Color.White.copy(alpha = 0.88f),
                                )
                            }
                        }
                    }
                }
            }

            if (niaEntry != null) {
                Surface(
                    shape = RoundedCornerShape(14.dp),
                    color = Color(0xFF1F2B3A),
                    border = BorderStroke(1.dp, EmergencyAmber.copy(alpha = 0.8f)),
                    modifier = Modifier.fillMaxWidth().then(
                        if (onSelectNumber != null) {
                            Modifier.clickable(role = Role.Button) { onSelectNumber(niaEntry.title, niaEntry.number) }
                        } else {
                            Modifier
                        },
                    ),
                ) {
                    Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            Text(
                                text = niaEntry.number,
                                fontSize = 22.sp,
                                fontWeight = FontWeight.ExtraBold,
                                color = EmergencyAmber,
                            )
                            Text(
                                text = "${niaEntry.title} · ${niaEntry.zhLabel}",
                                style = MaterialTheme.typography.titleSmall,
                                fontWeight = FontWeight.Bold,
                                color = Color.White,
                            )
                        }
                        Text(
                            text = G2CCopy.emergency12367NonEmergencyNote(locale),
                            style = MaterialTheme.typography.bodySmall,
                            color = Color.White.copy(alpha = 0.92f),
                        )
                    }
                }
            }

            NonClinicalDisclaimerBanner(language = language)
        }
    }
}

/**
 * Full-screen pure Simplified Chinese BrightFace surface for local drivers/staff.
 * Enforces pure white background, black high-contrast ink, `keepScreenOn`, zero foreign text,
 * zero chat history/focus tags/PII, and strictly single thanks (`card.thanksCount == 1`).
 */
@Composable
internal fun BrightFaceFullscreenDialog(
    card: BrightFaceShowCard,
    language: String,
    onDismiss: () -> Unit,
) {
    val locale = G2CLocale.normalize(language)
    val closeLabel = G2CCopy.pick(locale, "Done", "完成", "閉じる", "완료", "Fermer", "Cerrar", "Готово", "Fertig")
    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        val view = LocalView.current
        DisposableEffect(view) {
            val previous = view.keepScreenOn
            view.keepScreenOn = true
            onDispose { view.keepScreenOn = previous }
        }
        Column(
            modifier = Modifier
                .fillMaxSize()
                .background(Color.White)
                .safeDrawingPadding()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 24.dp, vertical = 20.dp),
            verticalArrangement = Arrangement.spacedBy(18.dp),
        ) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                OutlinedButton(
                    onClick = onDismiss,
                    modifier = Modifier.heightIn(min = 48.dp),
                    border = BorderStroke(1.dp, Color.Black.copy(alpha = 0.35f)),
                ) {
                    Text(closeLabel, color = Color.Black, fontWeight = FontWeight.SemiBold)
                }
            }
            Spacer(Modifier.height(8.dp))
            card.greetingZh?.let { greeting ->
                Text(greeting, fontSize = 22.sp, lineHeight = 30.sp, color = Color.Black)
            }
            card.leadZh?.let { lead ->
                Text(lead, fontSize = 22.sp, lineHeight = 30.sp, color = Color.Black)
            }
            Text(
                text = card.mainZh,
                fontSize = 34.sp,
                lineHeight = 46.sp,
                fontWeight = FontWeight.Bold,
                color = Color.Black,
            )
            for (detail in card.detailsZh) {
                Text(detail, fontSize = 22.sp, lineHeight = 32.sp, color = Color.Black)
            }
            card.noteZh?.let { note ->
                Text(note, fontSize = 20.sp, lineHeight = 29.sp, fontWeight = FontWeight.SemiBold, color = WarningCrimson)
            }
            card.closingZh?.let { closing ->
                Text(closing, fontSize = 22.sp, lineHeight = 30.sp, color = Color.Black)
            }
        }
    }
}

@Composable
internal fun V4FocusBar(
    frame: LioV4FocusFrame?,
    language: String,
    onStripFocus: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val locale = G2CLocale.normalize(language)
    val colors = MaterialTheme.colorScheme
    var showBasis by remember { mutableStateOf(false) }

    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(16.dp),
        color = colors.surfaceContainerLow,
        border = BorderStroke(1.dp, colors.outlineVariant),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Column(Modifier.weight(1f)) {
                Text(
                    text = G2CCopy.focusPrefix(locale),
                    style = MaterialTheme.typography.labelSmall,
                    color = colors.onSurfaceVariant,
                )
                val summary = if (frame == null || (frame.mode == LioV4FocusMode.PREVIEW && frame.legs.isEmpty())) {
                    G2CCopy.focusNeutral(locale)
                } else {
                    val modeLabel = G2CCopy.focusModeLabel(frame.mode.wire, locale)
                    val cities = frame.legs.joinToString(" → ") { leg ->
                        leg.displayName ?: G2CCopy.cityLabel(leg.cityKey, locale)
                    }
                    if (cities.isNotEmpty()) "$modeLabel · $cities" else modeLabel
                }
                Text(
                    text = summary,
                    style = MaterialTheme.typography.labelLarge,
                    fontWeight = FontWeight.SemiBold,
                    color = colors.primary,
                )
            }
            if (frame != null && !frame.basis.isEmpty) {
                TextButton(onClick = { showBasis = true }, modifier = Modifier.heightIn(min = 48.dp)) {
                    Text(G2CCopy.focusBasisButton(locale))
                }
            }
            if (frame != null && (frame.mode != LioV4FocusMode.PREVIEW || frame.legs.isNotEmpty())) {
                TextButton(onClick = onStripFocus, modifier = Modifier.heightIn(min = 48.dp)) {
                    Text(G2CCopy.focusStrip(locale))
                }
            }
        }
    }

    if (showBasis && frame != null) {
        AlertDialog(
            onDismissRequest = { showBasis = false },
            title = { Text(G2CCopy.focusBasisButton(locale)) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    frame.basis.sanitizedTripDateLabel?.let { Text(it, fontWeight = FontWeight.SemiBold) }
                    frame.basis.sanitizedObjectLabel?.let { Text(it) }
                    if (frame.basis.preferenceCategories.isNotEmpty()) {
                        Text(frame.basis.preferenceCategories.joinToString(" · ") {
                            G2CCopy.preferenceCategoryLabel(it.wire, locale)
                        })
                    }
                    if (LioV4PreferenceCategory.ALLERGEN_CHECK_NEEDED in frame.basis.preferenceCategories) {
                        AllergyCrossContaminationBanner(language = language)
                    }
                    Text(
                        G2CCopy.pick(
                            locale,
                            en = "Only trip dates, targets, and preference categories are shown. Private notes stay hidden.",
                            zh = "仅按需展示引用的行程日期、目标对象与偏好类别，默认不展示敏感隐私原话。",
                            ja = "参照中の日付・対象・好みの区分のみ表示します。",
                            ko = "참조한 날짜, 대상, 선호 범주만 표시합니다.",
                            fr = "Seules les dates, cibles et catégories de préférences sont affichées.",
                            es = "Solo se muestran fechas, destinos y categorías de preferencia.",
                            ru = "Показываются только даты, объекты и категории предпочтений.",
                            de = "Nur Reisedaten, Zielobjekte und Präferenzkategorien werden angezeigt.",
                        ),
                        style = MaterialTheme.typography.bodySmall,
                        color = colors.onSurfaceVariant,
                    )
                }
            },
            confirmButton = {
                TextButton(onClick = { showBasis = false }) { Text(G2CCopy.okButton(locale)) }
            },
        )
    }
}

@Composable
internal fun AnswerBlockV2BatchView(
    batch: AnswerBlockV2Batch,
    language: String,
    now: Instant = Instant.now(),
    onAction: (AnswerBlockV2UiAction) -> Unit = {},
) {
    val locale = G2CLocale.normalize(language)
    val safeBatch = remember(batch, now, locale) { batch.degradingExpiredBlocks(now = now, locale = locale) }
    Column(verticalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
        for (block in safeBatch.blocks) {
            when (block) {
                is AnswerBlockV2Block.Prose -> ProseBlockCard(block)
                is AnswerBlockV2Block.PlaceCard -> PlaceBlockCard(block.place, locale, onAction)
                is AnswerBlockV2Block.PlaceCarousel -> PlaceCarouselCard(block.places, locale, onAction)
                is AnswerBlockV2Block.TripDraftCard -> TripDraftBlockCard(block, locale, onAction)
                is AnswerBlockV2Block.TripDiffCard -> TripDiffBlockCard(block, locale, now, onAction)
                is AnswerBlockV2Block.ToolActionStrip -> ToolStripBlockCard(block, locale, onAction)
                is AnswerBlockV2Block.InlineWidget -> InlineWidgetBlockCard(block, locale)
                is AnswerBlockV2Block.VerifiedLinkCard -> VerifiedLinkBlockCard(block, language, locale, now, onAction)
                is AnswerBlockV2Block.CommerceActionCard -> CommerceActionBlockCard(block, locale, onAction)
            }
        }
    }
}

@Composable
internal fun LioBlocks1BatchView(
    payload: LioBlocks1Payload,
    language: String,
    onAction: (LioBlocks1UiAction) -> Unit = {},
) {
    val locale = G2CLocale.normalize(language)
    val colors = MaterialTheme.colorScheme
    var activeBrightFace by remember { mutableStateOf<BrightFaceShowCard?>(null) }

    Column(verticalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
        for (block in payload.blocks) {
            when (block) {
                is LioBlocks1Block.Text -> {
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        block.lead?.let { lead ->
                            Text(lead, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                        }
                        Text(block.body, style = MaterialTheme.typography.bodyLarge)
                    }
                }
                is LioBlocks1Block.MediaPickCard -> {
                    Surface(
                        shape = RoundedCornerShape(18.dp),
                        color = colors.surfaceContainerLow,
                        border = BorderStroke(
                            width = if (block.isOfficialExclusiveVenue) 1.5.dp else 1.dp,
                            color = if (block.isOfficialExclusiveVenue) OfficialCrimson else colors.outlineVariant,
                        ),
                    ) {
                        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            if (block.isOfficialExclusiveVenue) {
                                OfficialExclusiveZeroCommissionBadge(language = language)
                            }
                            Text(
                                text = block.title ?: block.primaryId,
                                style = MaterialTheme.typography.titleMedium,
                                fontWeight = FontWeight.Bold,
                            )
                            block.subtitle?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = colors.onSurfaceVariant) }
                            block.primaryReasonKeys.forEach { reason ->
                                Text("• $reason", style = MaterialTheme.typography.bodyMedium)
                            }
                            Text(block.tradeoff, style = MaterialTheme.typography.bodySmall, color = colors.onSurfaceVariant)
                            if (block.actions.isNotEmpty()) {
                                Row(
                                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                                ) {
                                    for (action in block.actions) {
                                        OutlinedButton(
                                            onClick = { onAction(LioBlocks1UiAction.MediaPickAction(block, action)) },
                                            modifier = Modifier.heightIn(min = 48.dp),
                                        ) {
                                            Text(G2CCopy.blocks1ActionLabel(action.wire, locale))
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                is LioBlocks1Block.DriverActionCard -> {
                    val brightFaceResult = remember(block) { block.toBrightFaceResult() }
                    Surface(
                        shape = RoundedCornerShape(18.dp),
                        color = colors.surfaceContainerLow,
                        border = BorderStroke(1.dp, colors.outlineVariant),
                    ) {
                        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            block.eyebrow?.let { Text(it, style = MaterialTheme.typography.labelSmall, color = colors.primary) }
                            Text(block.destinationZh, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
                            block.addressZh?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
                            block.gloss?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = colors.onSurfaceVariant) }
                            when (brightFaceResult) {
                                is BrightFaceResult.Ready -> {
                                    Button(
                                        onClick = { activeBrightFace = brightFaceResult.card },
                                        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                                    ) {
                                        Text(G2CCopy.brightFaceFullscreenButton(locale))
                                    }
                                    Text(
                                        text = G2CCopy.brightFacePureChineseHint(locale),
                                        style = MaterialTheme.typography.bodySmall,
                                        color = colors.onSurfaceVariant,
                                    )
                                }
                                is BrightFaceResult.Rejected -> {
                                    val errorText = if (brightFaceResult.reason == BrightFaceRejectReason.PII_DETECTED) {
                                        G2CCopy.showCardUnavailable(locale)
                                    } else {
                                        G2CCopy.brightFaceNonChineseNotice(locale)
                                    }
                                    Text(
                                        text = errorText,
                                        style = MaterialTheme.typography.bodySmall,
                                        color = colors.error,
                                    )
                                }
                            }
                            if (block.secondaryActions.isNotEmpty()) {
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    for (sec in block.secondaryActions) {
                                        OutlinedButton(
                                            onClick = { onAction(LioBlocks1UiAction.DriverSecondary(block, sec)) },
                                            modifier = Modifier.heightIn(min = 48.dp),
                                        ) {
                                            Text(G2CCopy.blocks1ActionLabel(sec.wire, locale))
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                is LioBlocks1Block.ShopCard -> {
                    Surface(
                        shape = RoundedCornerShape(18.dp),
                        color = colors.surfaceContainerLow,
                        border = BorderStroke(1.dp, colors.outlineVariant),
                    ) {
                        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            Text(block.itemLabel, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                            block.quotedPriceCny?.let { Text("¥$it", style = MaterialTheme.typography.bodyMedium) }
                            if (block.sampleMinCny != null && block.sampleMaxCny != null) {
                                Text("¥${block.sampleMinCny} – ¥${block.sampleMaxCny}", style = MaterialTheme.typography.bodySmall, color = colors.onSurfaceVariant)
                            }
                            block.specChecks.forEach { check ->
                                val keyText = G2CCopy.specCheckKeyLabel(check.key.wire, locale)
                                val statusText = G2CCopy.specCheckStatusLabel(check.status.wire, locale)
                                Text("$keyText: $statusText", style = MaterialTheme.typography.bodySmall)
                            }
                            if (block.actions.isNotEmpty()) {
                                Row(
                                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                                ) {
                                    for (action in block.actions) {
                                        OutlinedButton(
                                            onClick = { onAction(LioBlocks1UiAction.ShopAction(block, action)) },
                                            modifier = Modifier.heightIn(min = 48.dp),
                                        ) {
                                            Text(G2CCopy.blocks1ActionLabel(action.wire, locale))
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                is LioBlocks1Block.TripDiffCard -> {
                    Surface(
                        shape = RoundedCornerShape(18.dp),
                        color = colors.secondaryContainer.copy(alpha = 0.55f),
                        border = BorderStroke(1.dp, colors.outlineVariant),
                    ) {
                        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text(block.summary, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
                            for (change in block.changes) {
                                val opLabel = G2CCopy.tripDiffOpLabel(change.op.wire, locale)
                                val prefix = listOfNotNull(change.dayLabel, opLabel).joinToString(" · ")
                                Text("$prefix: ${change.label}", style = MaterialTheme.typography.bodyMedium)
                                change.detail?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = colors.onSurfaceVariant) }
                            }
                            if (block.actions.isNotEmpty()) {
                                Row(
                                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                                ) {
                                    for (action in block.actions) {
                                        Button(
                                            onClick = { onAction(LioBlocks1UiAction.TripDiffAction(block, action)) },
                                            modifier = Modifier.heightIn(min = 48.dp),
                                        ) {
                                            Text(G2CCopy.blocks1ActionLabel(action.wire, locale))
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                is LioBlocks1Block.InlineToolAction -> {
                    AssistChip(
                        onClick = { onAction(LioBlocks1UiAction.InlineTool(block)) },
                        label = { Text(block.label ?: G2CCopy.blocks1ActionLabel(block.action.wire, locale)) },
                    )
                }
                is LioBlocks1Block.MemoryToast -> {
                    Surface(
                        shape = RoundedCornerShape(14.dp),
                        color = colors.surfaceContainerLow,
                        border = BorderStroke(1.dp, colors.outlineVariant),
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth().padding(12.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            Text(block.summary, modifier = Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
                            for (action in block.actions) {
                                TextButton(onClick = { onAction(LioBlocks1UiAction.MemoryToastAction(block, action)) }) {
                                    Text(G2CCopy.blocks1ActionLabel(action.wire, locale))
                                }
                            }
                        }
                    }
                }
                is LioBlocks1Block.LegacyCard -> {
                    when (val legacy = block.card) {
                        is Blocks1LegacyCard.Source -> {
                            Surface(
                                shape = RoundedCornerShape(18.dp),
                                color = colors.surfaceContainerLow,
                                border = BorderStroke(
                                    width = if (legacy.isOfficialExclusive) 1.5.dp else 1.dp,
                                    color = if (legacy.isOfficialExclusive) OfficialCrimson else colors.outlineVariant,
                                ),
                            ) {
                                Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                    if (legacy.isOfficialExclusive) {
                                        OfficialExclusiveZeroCommissionBadge(language = language)
                                    }
                                    Text(legacy.title, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
                                    Text("${legacy.publisher} · ${legacy.host} · ${legacy.observedAt}", style = MaterialTheme.typography.bodySmall, color = colors.onSurfaceVariant)
                                    OutlinedButton(
                                        onClick = { onAction(LioBlocks1UiAction.OpenSource(legacy)) },
                                        modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                                    ) {
                                        Text(
                                            if (legacy.isOfficialExclusive) G2CCopy.officialOpenChannelButton(locale)
                                            else G2CCopy.reviewSourceButton(locale),
                                        )
                                    }
                                }
                            }
                        }
                        is Blocks1LegacyCard.LocalHelp -> {
                            EmergencyHighContrastCard(
                                language = language,
                                onSelectNumber = { label, num -> onAction(LioBlocks1UiAction.CallEmergencyNumber(label, num)) },
                            )
                        }
                        is Blocks1LegacyCard.AllergyOffer -> {
                            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                AllergyCrossContaminationBanner(language = language)
                                NonClinicalDisclaimerBanner(language = language)
                            }
                        }
                        is Blocks1LegacyCard.Steps -> {
                            Surface(
                                shape = RoundedCornerShape(16.dp),
                                color = colors.surfaceContainerLow,
                                border = BorderStroke(1.dp, colors.outlineVariant),
                            ) {
                                Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                    legacy.destinationZh?.let { Text(it, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold) }
                                    legacy.steps.forEachIndexed { idx, step ->
                                        Text("${idx + 1}. $step", style = MaterialTheme.typography.bodyMedium)
                                    }
                                }
                            }
                        }
                        is Blocks1LegacyCard.Ask -> {
                            val brightFace = remember(legacy) { legacy.toBrightFace() }
                            Surface(
                                shape = RoundedCornerShape(16.dp),
                                color = colors.surfaceContainerLow,
                                border = BorderStroke(1.dp, colors.outlineVariant),
                            ) {
                                Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                    Text(legacy.zh, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                                    Text(legacy.gloss, style = MaterialTheme.typography.bodySmall, color = colors.onSurfaceVariant)
                                    if (brightFace != null) {
                                        OutlinedButton(
                                            onClick = { activeBrightFace = brightFace },
                                            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                                        ) {
                                            Text(G2CCopy.brightFaceFullscreenButton(locale))
                                        }
                                    }
                                }
                            }
                        }
                        is Blocks1LegacyCard.SavePhraseHint -> {
                            val brightFace = remember(legacy) { legacy.toBrightFace() }
                            Surface(
                                shape = RoundedCornerShape(16.dp),
                                color = colors.surfaceContainerLow,
                                border = BorderStroke(1.dp, colors.outlineVariant),
                            ) {
                                Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                    Text(legacy.zh, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                                    Text(legacy.gloss, style = MaterialTheme.typography.bodySmall, color = colors.onSurfaceVariant)
                                    if (brightFace != null) {
                                        OutlinedButton(
                                            onClick = { activeBrightFace = brightFace },
                                            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                                        ) {
                                            Text(G2CCopy.brightFaceFullscreenButton(locale))
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    activeBrightFace?.let { card ->
        BrightFaceFullscreenDialog(
            card = card,
            language = language,
            onDismiss = { activeBrightFace = null },
        )
    }
}

@Composable
private fun ProseBlockCard(block: AnswerBlockV2Block.Prose) {
    Text(
        text = block.plainText,
        style = MaterialTheme.typography.bodyLarge,
    )
}

@Composable
private fun PlaceBlockCard(
    place: AnswerBlockV2Place,
    locale: G2CLocale,
    onAction: (AnswerBlockV2UiAction) -> Unit,
    modifier: Modifier = Modifier,
) {
    val colors = MaterialTheme.colorScheme
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(18.dp),
        color = colors.surfaceContainerLow,
        border = BorderStroke(1.dp, colors.outlineVariant),
    ) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(place.name, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            Text(place.areaLabel, style = MaterialTheme.typography.bodySmall, color = colors.onSurfaceVariant)
            if (place.actions.isNotEmpty()) {
                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    for (action in place.actions) {
                        OutlinedButton(
                            onClick = { onAction(AnswerBlockV2UiAction.PlaceAction(place, action)) },
                            modifier = Modifier.heightIn(min = 48.dp),
                        ) {
                            Text(G2CCopy.placeActionLabel(action.wire, locale))
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun PlaceCarouselCard(
    places: List<AnswerBlockV2Place>,
    locale: G2CLocale,
    onAction: (AnswerBlockV2UiAction) -> Unit,
) {
    Row(
        modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        for (place in places) {
            PlaceBlockCard(place, locale, onAction, modifier = Modifier.width(248.dp))
        }
    }
}

@Composable
private fun TripDraftBlockCard(
    block: AnswerBlockV2Block.TripDraftCard,
    locale: G2CLocale,
    onAction: (AnswerBlockV2UiAction) -> Unit,
) {
    val colors = MaterialTheme.colorScheme
    Surface(
        shape = RoundedCornerShape(18.dp),
        color = colors.primaryContainer.copy(alpha = 0.45f),
        border = BorderStroke(1.dp, colors.outlineVariant),
    ) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            val route = block.days.flatMap { it.segments }.map { it.cityLabel }.distinct().joinToString(" → ")
            Text(
                text = G2CCopy.tripScheduleTitle(block.dayCount, locale),
                style = MaterialTheme.typography.labelLarge,
                fontWeight = FontWeight.Bold,
                color = colors.primary,
            )
            Text(
                text = "$route · v${block.planRevision}",
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.Bold,
            )
            HorizontalDivider(color = colors.outlineVariant)
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                for (day in block.days) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalAlignment = Alignment.Top,
                    ) {
                        Text(
                            text = G2CCopy.tripScheduleDayLabel(day.day, locale),
                            style = MaterialTheme.typography.labelLarge,
                            fontWeight = FontWeight.Bold,
                            color = OfficialCrimson,
                        )
                        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                            for (seg in day.segments) {
                                val purpose = G2CCopy.tripSegmentPurpose(seg.purpose.wire, locale)
                                val stops = G2CCopy.tripStopsCount(seg.stops.size, locale)
                                Text(
                                    text = "${seg.cityLabel} · $purpose · $stops",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = colors.onSurfaceVariant,
                                )
                            }
                        }
                    }
                }
            }
            Button(
                onClick = { onAction(AnswerBlockV2UiAction.ReviewTripDraft(block)) },
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
            ) {
                Text(G2CCopy.tripPlanEFullPlan(locale))
            }
        }
    }
}

@Composable
private fun TripDiffBlockCard(
    block: AnswerBlockV2Block.TripDiffCard,
    locale: G2CLocale,
    now: Instant,
    onAction: (AnswerBlockV2UiAction) -> Unit,
) {
    val colors = MaterialTheme.colorScheme
    val expired = !block.expiresAtInstant.isAfter(now)
    Surface(
        shape = RoundedCornerShape(18.dp),
        color = colors.secondaryContainer.copy(alpha = 0.55f),
        border = BorderStroke(1.dp, colors.outlineVariant),
    ) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (expired) {
                Text(
                    text = G2CCopy.expiredTripDiffNotice(locale),
                    style = MaterialTheme.typography.bodyMedium,
                    color = colors.onSurfaceVariant,
                )
            } else {
                Text(
                    text = G2CCopy.tripDiffChangesSummary(block.changeCount, locale),
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                )
                Button(
                    onClick = { onAction(AnswerBlockV2UiAction.ReviewTripDiff(block)) },
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                ) {
                    Text(G2CCopy.tripDiffReviewAction(locale))
                }
            }
        }
    }
}

@Composable
private fun ToolStripBlockCard(
    block: AnswerBlockV2Block.ToolActionStrip,
    locale: G2CLocale,
    onAction: (AnswerBlockV2UiAction) -> Unit,
) {
    Row(
        modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        for (entry in block.entries) {
            AssistChip(
                onClick = { onAction(AnswerBlockV2UiAction.LaunchTool(entry)) },
                label = { Text(G2CCopy.toolLabel(entry.tool.wire, locale)) },
            )
        }
    }
}

@Composable
private fun InlineWidgetBlockCard(block: AnswerBlockV2Block.InlineWidget, locale: G2CLocale) {
    val colors = MaterialTheme.colorScheme
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = colors.surfaceContainerLow,
        border = BorderStroke(1.dp, colors.outlineVariant),
    ) {
        Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(
                text = G2CCopy.widgetTitle(block.widget.wire, locale),
                style = MaterialTheme.typography.labelLarge,
                fontWeight = FontWeight.SemiBold,
                color = colors.primary,
            )
            Text(
                text = G2CCopy.observedCaption(block.observedAt, locale),
                style = MaterialTheme.typography.bodySmall,
                color = colors.onSurfaceVariant,
            )
        }
    }
}

@Composable
private fun VerifiedLinkBlockCard(
    block: AnswerBlockV2Block.VerifiedLinkCard,
    language: String,
    locale: G2CLocale,
    now: Instant,
    onAction: (AnswerBlockV2UiAction) -> Unit,
) {
    val colors = MaterialTheme.colorScheme
    val expired = !block.expiresAtInstant.isAfter(now)
    Surface(
        shape = RoundedCornerShape(18.dp),
        color = if (block.isOfficialExclusive) colors.errorContainer.copy(alpha = 0.22f) else colors.surfaceContainerLow,
        border = BorderStroke(
            width = if (block.isOfficialExclusive) 1.5.dp else 1.dp,
            color = if (block.isOfficialExclusive) OfficialCrimson else colors.outlineVariant,
        ),
    ) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (block.isOfficialExclusive) {
                OfficialExclusiveZeroCommissionBadge(language = language)
            }
            Text(block.label, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
            if (expired) {
                Text(
                    text = if (block.isOfficialExclusive) G2CCopy.expiredOfficialLinkNotice(locale) else G2CCopy.expiredSourceLinkNotice(locale),
                    style = MaterialTheme.typography.bodySmall,
                    color = colors.onSurfaceVariant,
                )
            } else if (block.isOfficialExclusive) {
                Button(
                    onClick = { onAction(AnswerBlockV2UiAction.OpenOfficialOrSourceLink(block)) },
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = OfficialCrimson, contentColor = Color.White),
                ) {
                    Text(G2CCopy.officialOpenChannelButton(locale), fontWeight = FontWeight.SemiBold)
                }
            } else {
                OutlinedButton(
                    onClick = { onAction(AnswerBlockV2UiAction.OpenOfficialOrSourceLink(block)) },
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                ) {
                    Text(G2CCopy.reviewSourceButton(locale))
                }
            }
        }
    }
}

@Composable
private fun CommerceActionBlockCard(
    block: AnswerBlockV2Block.CommerceActionCard,
    locale: G2CLocale,
    onAction: (AnswerBlockV2UiAction) -> Unit,
) {
    val colors = MaterialTheme.colorScheme
    Surface(
        shape = RoundedCornerShape(18.dp),
        color = colors.surfaceContainerLow,
        border = BorderStroke(1.dp, colors.outlineVariant),
    ) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(
                text = "${G2CCopy.partnerDisclosureBadge(locale)} · ${G2CCopy.commerceCategoryLabel(block.category.wire, locale)}",
                style = MaterialTheme.typography.labelMedium,
                color = colors.primary,
                fontWeight = FontWeight.SemiBold,
            )
            Text(block.seller, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            Text(
                text = G2CCopy.merchantOfRecordCaption(block.mor, block.suitability.wire, locale),
                style = MaterialTheme.typography.bodySmall,
                color = colors.onSurfaceVariant,
            )
            OutlinedButton(
                onClick = { onAction(AnswerBlockV2UiAction.ReviewPartnerOffer(block)) },
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
            ) {
                Text(G2CCopy.reviewPartnerButton(locale))
            }
        }
    }
}
