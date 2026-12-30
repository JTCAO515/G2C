package cn.go2china.android.hk.tools

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import cn.go2china.android.hk.commerce.*
import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale

/**
 * Native Android eSIM Store & `EuiccManager` eUICC Compatibility Guard screen.
 *
 * - Runs [SystemEuiccProbe] automatically on mount.
 * - If eUICC is unsupported or disabled (or user marks carrier-locked), strictly blocks eSIM checkout
 *   and renders the Airport Physical SIM Counters + compliant `+86` Companion Number fallback guide
 *   for zero traveler drop-off.
 * - When `checkoutEnabled == false` (fail-closed default), shows Info Guide + 3-item compatibility checklist
 *   + manual LPA parser (`LPA:1$<SM-DP+>$<ActivationCode>`) for any eSIM the traveler already owns.
 */
@Composable
internal fun Toolkit.EsimStorePanel(
    tripDays: Int = 7,
    featureConfig: EsimFeatureConfig = EsimFeatureConfig(
        checkoutEnabled = cn.go2china.android.BuildConfig.G2C_COMMERCE_ESIM_ENABLED,
    ),
) {
    val context = LocalContext.current
    val locale = G2CLocale.normalize(language)
    val colors = MaterialTheme.colorScheme
    var euiccStatus by remember(context) { mutableStateOf(SystemEuiccProbe(context).detect()) }
    var carrierLocked by remember { mutableStateOf(false) }
    var checklist by remember {
        mutableStateOf(EsimPreflightChecklist(hardwareSupportsEsim = euiccStatus.canInstallEsim))
    }
    var rawLpaInput by remember { mutableStateOf("") }
    val parsedLpa = remember(rawLpaInput) { EsimLpaParser.parse(rawLpaInput) }

    val decision = remember(euiccStatus, carrierLocked, tripDays, featureConfig, locale) {
        EsimStoreLogic.evaluateCompatibility(
            status = euiccStatus,
            carrierLocked = carrierLocked,
            tripDays = tripDays,
            config = featureConfig,
            locale = locale,
        )
    }

    Column(verticalArrangement = Arrangement.spacedBy(12.dp), modifier = Modifier.fillMaxWidth()) {
        Text(
            text = G2CCopy.esimTitle(locale),
            modifier = Modifier.semantics { heading() },
            style = MaterialTheme.typography.headlineSmall,
            fontWeight = FontWeight.Bold,
        )
        Note(G2CCopy.esimRealWorldExemptionNote(locale))

        when (decision) {
            is EsimCompatibilityDecision.RouteToAirportSimAndPlus86 -> {
                val fallback = decision.fallback
                Surface(
                    shape = RoundedCornerShape(18.dp),
                    color = colors.errorContainer.copy(alpha = 0.55f),
                    border = BorderStroke(1.dp, colors.error.copy(alpha = 0.45f)),
                ) {
                    Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(
                            text = fallback.headline,
                            style = MaterialTheme.typography.bodyMedium,
                            fontWeight = FontWeight.SemiBold,
                            color = colors.onErrorContainer,
                        )
                        Text(
                            text = fallback.requiredDocumentHint,
                            style = MaterialTheme.typography.bodySmall,
                            color = colors.onErrorContainer,
                        )
                    }
                }

                Text(
                    text = G2CCopy.esimAirportSimHeading(locale),
                    modifier = Modifier.semantics { heading() },
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Bold,
                )
                for (counter in fallback.airportCounters) {
                    Surface(
                        shape = RoundedCornerShape(16.dp),
                        color = colors.surfaceContainerLow,
                        border = BorderStroke(1.dp, colors.outlineVariant),
                    ) {
                        Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Text(
                                text = "${counter.iataCode} · ${if (zh) counter.airportZh else counter.airportEn}",
                                style = MaterialTheme.typography.titleSmall,
                                fontWeight = FontWeight.Bold,
                            )
                            Text(counter.carriers, style = MaterialTheme.typography.labelMedium, color = colors.primary)
                            Text(
                                text = if (zh) counter.locationHintZh else counter.locationHintEn,
                                style = MaterialTheme.typography.bodySmall,
                                color = colors.onSurfaceVariant,
                            )
                        }
                    }
                }

                Text(
                    text = G2CCopy.esimPlus86Heading(locale),
                    modifier = Modifier.semantics { heading() },
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Bold,
                )
                for (tip in fallback.plus86Guidance) {
                    Note("• $tip")
                }

                OutlinedButton(
                    onClick = {
                        carrierLocked = false
                        val refreshed = SystemEuiccProbe(context).detect()
                        euiccStatus = refreshed
                        checklist = checklist.copy(hardwareSupportsEsim = refreshed.canInstallEsim)
                    },
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                ) {
                    Text(G2CCopy.esimRecheckButton(locale))
                }
            }

            is EsimCompatibilityDecision.EligibleForEsim -> {
                Surface(
                    shape = RoundedCornerShape(18.dp),
                    color = colors.primaryContainer.copy(alpha = 0.45f),
                    border = BorderStroke(1.dp, colors.outlineVariant),
                ) {
                    Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(
                            text = if (decision.checkoutEnabled) {
                                G2CCopy.esimHardwareSupported(locale)
                            } else {
                                G2CCopy.esimInfoModeBadge(locale)
                            },
                            style = MaterialTheme.typography.labelLarge,
                            fontWeight = FontWeight.Bold,
                            color = colors.primary,
                        )
                        Note(
                            G2CCopy.pick(
                                locale,
                                en = "Recommended coverage: ${decision.recommendedDays} days (trip days + 1 buffer). Live supplier prices only — never simulated.",
                                zh = "建议覆盖天数：${decision.recommendedDays} 天（行程天数 + 1 天缓冲）。当前仅展示实时供应商报价，绝不展示虚构价格。",
                                ja = "推奨日数：${decision.recommendedDays} 日間（旅程日数 + 1日余裕）。実在する最新料金のみ表示します。",
                                ko = "권장 이용 기간: ${decision.recommendedDays}일 (여행 일수 + 1일 여유). 실제 공급사 요금만 표시합니다.",
                                fr = "Durée recommandée : ${decision.recommendedDays} jours (durée du voyage + 1 jour). Tarifs réels uniquement.",
                                es = "Cobertura recomendada: ${decision.recommendedDays} días (días del viaje + 1 de margen). Solo precios reales.",
                                ru = "Рекомендуемый срок: ${decision.recommendedDays} дн. (длительность поездки + 1 день). Только реальные тарифы.",
                                de = "Empfohlene Laufzeit: ${decision.recommendedDays} Tage (Reisetage + 1 Tag Puffer). Nur echte Anbieterpreise.",
                            ),
                        )
                    }
                }

                Text(
                    G2CCopy.esimPreflightHeading(locale),
                    modifier = Modifier.semantics { heading() },
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Bold,
                )
                ChecklistToggleRow(
                    label = G2CCopy.esimCheckHardware(locale),
                    checked = checklist.hardwareSupportsEsim,
                    onToggle = { checklist = checklist.copy(hardwareSupportsEsim = it) },
                )
                ChecklistToggleRow(
                    label = G2CCopy.esimCheckNotMainlandDualSim(locale),
                    checked = checklist.notMainlandDualPhysicalSimOnly,
                    onToggle = { checklist = checklist.copy(notMainlandDualPhysicalSimOnly = it) },
                )
                ChecklistToggleRow(
                    label = G2CCopy.esimCheckCarrierUnlocked(locale),
                    checked = checklist.carrierUnlocked,
                    onToggle = { checklist = checklist.copy(carrierUnlocked = it) },
                )

                TextButton(onClick = { carrierLocked = true }, modifier = Modifier.heightIn(min = 48.dp)) {
                    Text(G2CCopy.esimCarrierLockedPrompt(locale))
                }

                HorizontalDivider()
                Text(
                    G2CCopy.esimLpaHeading(locale),
                    modifier = Modifier.semantics { heading() },
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                )
                OutlinedTextField(
                    value = rawLpaInput,
                    onValueChange = { rawLpaInput = it },
                    modifier = Modifier.fillMaxWidth(),
                    singleLine = true,
                    label = { Text("LPA:1\$smdp.example.com\$ACTIVATION") },
                )
                if (rawLpaInput.isNotBlank()) {
                    if (parsedLpa != null) {
                        Note("SM-DP+: ${parsedLpa.smdpAddress}\nActivation: ${parsedLpa.activationCode}")
                    } else {
                        Text(
                            G2CCopy.esimLpaInvalid(locale),
                            color = colors.error,
                            style = MaterialTheme.typography.bodySmall,
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun ChecklistToggleRow(label: String, checked: Boolean, onToggle: (Boolean) -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .heightIn(min = 48.dp)
            .clickable(role = Role.Checkbox) { onToggle(!checked) }
            .padding(vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Checkbox(checked = checked, onCheckedChange = null)
        Text(label, modifier = Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
    }
}
