package cn.go2china.android.hk.lio

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.lio.v4.*
import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import java.time.Instant

/**
 * Jetpack Compose (Material3) renderer for Build 109/110 closed `AnswerBlock.v2` (`blocks.1`) batches
 * and the v4 Focus Bar.
 *
 * Enforces:
 * - Automatic degradation of expired `commerce_action_card` and `inline_widget` blocks prior to rendering.
 * - Neutral, zero-commission presentation for all 10 official-exclusive attractions (`scope == official_only`).
 * - Explicit partner disclosure (Seller, Merchant of Record, Suitability) on `commerce_action_card`.
 * - Privacy-safe on-demand Focus Basis inspection (zero sensitive prose).
 */
sealed interface AnswerBlockV2UiAction {
    data class FocusPlace(val place: AnswerBlockV2Place) : AnswerBlockV2UiAction
    data class PlaceAction(val place: AnswerBlockV2Place, val action: AnswerBlockV2PlaceAction) : AnswerBlockV2UiAction
    data class ReviewTripDraft(val draft: AnswerBlockV2Block.TripDraftCard) : AnswerBlockV2UiAction
    data class ReviewTripDiff(val diff: AnswerBlockV2Block.TripDiffCard) : AnswerBlockV2UiAction
    data class LaunchTool(val entry: AnswerBlockV2ToolEntry) : AnswerBlockV2UiAction
    data class OpenOfficialOrSourceLink(val card: AnswerBlockV2Block.VerifiedLinkCard) : AnswerBlockV2UiAction
    data class ReviewPartnerOffer(val card: AnswerBlockV2Block.CommerceActionCard) : AnswerBlockV2UiAction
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
                    val cities = frame.legs.joinToString(" → ") { leg ->
                        leg.displayName ?: G2CCopy.cityLabel(leg.cityKey, locale)
                    }
                    if (cities.isNotEmpty()) "${frame.mode.wire} · $cities" else frame.mode.wire
                }
                Text(
                    text = summary,
                    style = MaterialTheme.typography.labelLarge,
                    fontWeight = FontWeight.SemiBold,
                    color = colors.primary,
                )
            }
            if (frame != null && !frame.basis.isEmpty) {
                TextButton(onClick = { showBasis = true }) {
                    Text(G2CCopy.focusBasisButton(locale))
                }
            }
            if (frame != null && (frame.mode != LioV4FocusMode.PREVIEW || frame.legs.isNotEmpty())) {
                TextButton(onClick = onStripFocus) {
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
                        Text(frame.basis.preferenceCategories.joinToString(" · ") { it.wire })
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
                TextButton(onClick = { showBasis = false }) { Text("OK") }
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
                is AnswerBlockV2Block.PlaceCard -> PlaceBlockCard(block.place, onAction)
                is AnswerBlockV2Block.PlaceCarousel -> PlaceCarouselCard(block.places, onAction)
                is AnswerBlockV2Block.TripDraftCard -> TripDraftBlockCard(block, locale, onAction)
                is AnswerBlockV2Block.TripDiffCard -> TripDiffBlockCard(block, locale, now, onAction)
                is AnswerBlockV2Block.ToolActionStrip -> ToolStripBlockCard(block, onAction)
                is AnswerBlockV2Block.InlineWidget -> InlineWidgetBlockCard(block)
                is AnswerBlockV2Block.VerifiedLinkCard -> VerifiedLinkBlockCard(block, locale, now, onAction)
                is AnswerBlockV2Block.CommerceActionCard -> CommerceActionBlockCard(block, locale, onAction)
            }
        }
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
                        OutlinedButton(onClick = { onAction(AnswerBlockV2UiAction.PlaceAction(place, action)) }) {
                            Text(action.wire.replace('_', ' '))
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
    onAction: (AnswerBlockV2UiAction) -> Unit,
) {
    Row(
        modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        for (place in places) {
            PlaceBlockCard(place, onAction, modifier = Modifier.width(248.dp))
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
                text = "$route · ${block.dayCount}d · v${block.planRevision}",
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.Bold,
            )
            Button(
                onClick = { onAction(AnswerBlockV2UiAction.ReviewTripDraft(block)) },
                modifier = Modifier.fillMaxWidth(),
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
                    text = "${block.diffVersion} · ${block.changeCount} change(s)",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                )
                Button(
                    onClick = { onAction(AnswerBlockV2UiAction.ReviewTripDiff(block)) },
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text(G2CCopy.pick(locale, "Review changes", "核对行程改动", "変更を確認", "변경 사항 확인", "Examiner les modifications", "Revisar cambios", "Проверить изменения", "Änderungen prüfen"))
                }
            }
        }
    }
}

@Composable
private fun ToolStripBlockCard(
    block: AnswerBlockV2Block.ToolActionStrip,
    onAction: (AnswerBlockV2UiAction) -> Unit,
) {
    Row(
        modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        for (entry in block.entries) {
            AssistChip(
                onClick = { onAction(AnswerBlockV2UiAction.LaunchTool(entry)) },
                label = { Text(entry.tool.wire) },
            )
        }
    }
}

@Composable
private fun InlineWidgetBlockCard(block: AnswerBlockV2Block.InlineWidget) {
    val colors = MaterialTheme.colorScheme
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = colors.surfaceContainerLow,
        border = BorderStroke(1.dp, colors.outlineVariant),
    ) {
        Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(block.widget.wire.uppercase(), style = MaterialTheme.typography.labelMedium, color = colors.primary)
            Text("Observed: ${block.observedAt}", style = MaterialTheme.typography.bodySmall, color = colors.onSurfaceVariant)
        }
    }
}

@Composable
private fun VerifiedLinkBlockCard(
    block: AnswerBlockV2Block.VerifiedLinkCard,
    locale: G2CLocale,
    now: Instant,
    onAction: (AnswerBlockV2UiAction) -> Unit,
) {
    val colors = MaterialTheme.colorScheme
    val expired = !block.expiresAtInstant.isAfter(now)
    Surface(
        shape = RoundedCornerShape(18.dp),
        color = if (block.isOfficialExclusive) colors.tertiaryContainer.copy(alpha = 0.35f) else colors.surfaceContainerLow,
        border = BorderStroke(1.dp, colors.outlineVariant),
    ) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            if (block.isOfficialExclusive) {
                Text(
                    text = G2CCopy.officialChannelBadge(locale),
                    style = MaterialTheme.typography.labelMedium,
                    color = colors.tertiary,
                    fontWeight = FontWeight.SemiBold,
                )
            }
            Text(block.label, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
            if (expired) {
                Text(
                    text = if (block.isOfficialExclusive) G2CCopy.expiredOfficialLinkNotice(locale) else G2CCopy.expiredSourceLinkNotice(locale),
                    style = MaterialTheme.typography.bodySmall,
                    color = colors.onSurfaceVariant,
                )
            } else {
                OutlinedButton(
                    onClick = { onAction(AnswerBlockV2UiAction.OpenOfficialOrSourceLink(block)) },
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text(block.action.replace('_', ' '))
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
                text = "${G2CCopy.partnerDisclosureBadge(locale)} · ${block.category.wire}",
                style = MaterialTheme.typography.labelMedium,
                color = colors.primary,
                fontWeight = FontWeight.SemiBold,
            )
            Text(block.seller, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            Text("MoR: ${block.mor} · ${block.suitability.wire}", style = MaterialTheme.typography.bodySmall, color = colors.onSurfaceVariant)
            OutlinedButton(
                onClick = { onAction(AnswerBlockV2UiAction.ReviewPartnerOffer(block)) },
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(block.action.replace('_', ' '))
            }
        }
    }
}
