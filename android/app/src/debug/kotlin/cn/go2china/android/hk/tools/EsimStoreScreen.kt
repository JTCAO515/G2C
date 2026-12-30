package cn.go2china.android.hk.tools

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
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
                    text = t("机场实体 SIM 卡办理柜台", "Airport Physical SIM Counters"),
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
                    text = t("合规 +86 副号与验证码指引", "Compliant +86 Companion Number Guide"),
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
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text(t("返回重新检测 eSIM 兼容性", "Back & re-check eSIM compatibility"))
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
                                t("已检测到 eSIM（eUICC）硬件支持", "eSIM (eUICC) hardware detected and ready")
                            } else {
                                t("信息指引 · 站内购买未开启", "Info guide · In-app checkout not enabled")
                            },
                            style = MaterialTheme.typography.labelLarge,
                            fontWeight = FontWeight.Bold,
                            color = colors.primary,
                        )
                        Note(
                            t(
                                "建议覆盖天数：${decision.recommendedDays} 天（行程天数 + 1 天缓冲）。当前仅展示实时供应商报价，绝不展示虚构价格。",
                                "Recommended coverage: ${decision.recommendedDays} days (trip days + 1 buffer). Prices are never simulated.",
                            ),
                        )
                    }
                }

                Text(t("购前必查（3 项确认）", "Pre-purchase compatibility checks (3 required)"), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                ChecklistToggleRow(
                    label = t("设备硬件支持 eSIM（eUICC 已检测）", "Android hardware supports eSIM (eUICC detected)"),
                    checked = checklist.hardwareSupportsEsim,
                    onToggle = { checklist = checklist.copy(hardwareSupportsEsim = it) },
                )
                ChecklistToggleRow(
                    label = t("非中国大陆双实体卡无 eSIM 机型", "Not a mainland China dual physical-SIM-only model"),
                    checked = checklist.notMainlandDualPhysicalSimOnly,
                    onToggle = { checklist = checklist.copy(notMainlandDualPhysicalSimOnly = it) },
                )
                ChecklistToggleRow(
                    label = t("手机未锁定运营商（Carrier Unlocked）", "Device is carrier-unlocked"),
                    checked = checklist.carrierUnlocked,
                    onToggle = { checklist = checklist.copy(carrierUnlocked = it) },
                )

                TextButton(onClick = { carrierLocked = true }) {
                    Text(t("我的手机有运营商锁？查看机场实体卡与 +86 方案", "Carrier-locked phone? View Airport Physical SIM & +86 Guide"))
                }

                HorizontalDivider()
                Text(t("已有 eSIM？手工解析 LPA 参数", "Already own an eSIM? Parse LPA parameters offline"), style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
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
                            t("LPA 格式无效，请核对 LPA:1\$SM-DP+\$激活码。", "Invalid LPA format. Expected LPA:1\$SM-DP+\$ActivationCode."),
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
        modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Checkbox(checked = checked, onCheckedChange = onToggle)
        Text(label, modifier = Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
    }
}
