package cn.go2china.android.hk.commerce

import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import java.time.Instant
import java.util.Locale

/**
 * Native Android eSIM Store & `EuiccManager` eUICC Hardware Compatibility Guard (ADR-0018 Wave C2b / B110-6).
 *
 * Redlines:
 * - Fail-closed checkout gate (`checkoutEnabled = false` by default unless explicitly injected via BuildConfig/env).
 * - Hardware eUICC guard: Android devices lacking `FEATURE_TELEPHONY_EUICC` or with `EuiccManager.isEnabled == false`
 *   (e.g. Mainland China models, carrier-locked Samsung KR/US models, or budget Android phones) are strictly blocked
 *   from eSIM checkout and automatically routed to Airport Physical SIM + compliant `+86` companion number instructions
 *   for zero traveler drop-off.
 * - Zero fabricated/simulated prices: only unexpired real supplier quotes (`validUntil > now`) are displayed.
 * - Zero prohibited connectivity terminology (`vpn`, `翻墙`, `gfw`, `科学上网`, `梯子`, `firewall bypass`, `unblock`).
 */
data class EsimFeatureConfig(
    val checkoutEnabled: Boolean = false,
) {
    companion object {
        val FAIL_CLOSED_DEFAULT = EsimFeatureConfig(checkoutEnabled = false)
    }
}

enum class EuiccSupportStatus {
    /** `FEATURE_TELEPHONY_EUICC` present AND `EuiccManager.isEnabled == true`. */
    SUPPORTED_AND_ENABLED,
    /** Hardware feature present, but `EuiccManager.isEnabled == false` (carrier/OS restricted). */
    HARDWARE_PRESENT_DISABLED,
    /** Device lacks eUICC hardware (or API < 28 / Mainland dual-physical-SIM model). */
    UNSUPPORTED_HARDWARE,
    /** Hardware capability could not be determined (fail-closed toward fallback guide). */
    UNKNOWN;

    val canInstallEsim: Boolean get() = this == SUPPORTED_AND_ENABLED
}

/** Injectable platform probe so JVM unit tests can deterministically exercise every eUICC hardware state. */
fun interface EuiccCapabilityProbe {
    fun detect(): EuiccSupportStatus
}

enum class EsimCoverage(val wire: String) {
    MAINLAND("mainland"),
    HONG_KONG("hong_kong"),
    MACAO("macao"),
    REGIONAL("regional");

    fun title(locale: G2CLocale): String = when (this) {
        MAINLAND -> G2CCopy.pick(locale, "Mainland China", "中国大陆", "中国本土", "중국 본토", "Chine continentale", "China continental", "Материковый Китай", "Festlandchina")
        HONG_KONG -> G2CCopy.pick(locale, "Hong Kong", "香港", "香港", "홍콩", "Hong Kong", "Hong Kong", "Гонконг", "Hongkong")
        MACAO -> G2CCopy.pick(locale, "Macao", "澳门", "マカオ", "마카오", "Macao", "Macao", "Макао", "Macau")
        REGIONAL -> G2CCopy.pick(locale, "Mainland China, Hong Kong & Macao", "中国大陆、香港及澳门", "中国本土・香港・マカオ", "중국 본토·홍콩·마카오", "Chine continentale, Hong Kong et Macao", "China continental, Hong Kong y Macao", "Китай, Гонконг и Макао", "Festlandchina, Hongkong & Macau")
    }
}

/** A real supplier quote with explicit expiry. Never constructed from synthetic placeholder prices. */
data class EsimPlanQuote(
    val id: String,
    val supplierName: String,
    val coverage: EsimCoverage,
    val days: Int,
    val gigabytes: Int,
    val priceMinorUsd: Int,
    val egressRegion: String?,
    val quotedAt: Instant,
    val validUntil: Instant,
    val hotspotSupported: Boolean,
    val realNameRequired: Boolean,
) {
    fun isExpired(now: Instant): Boolean = !validUntil.isAfter(now)

    val formattedPriceUsd: String
        get() {
            val dollars = priceMinorUsd / 100
            val cents = kotlin.math.abs(priceMinorUsd % 100)
            return String.format(Locale.US, "USD %d.%02d", dollars, cents)
        }
}

/** Mandatory 3-item pre-purchase compatibility checklist (all 3 required before checkout enables). */
data class EsimPreflightChecklist(
    val hardwareSupportsEsim: Boolean = false,
    val notMainlandDualPhysicalSimOnly: Boolean = false,
    val carrierUnlocked: Boolean = false,
) {
    val canProceedToCheckout: Boolean
        get() = hardwareSupportsEsim && notMainlandDualPhysicalSimOnly && carrierUnlocked

    val completedCount: Int
        get() = listOf(hardwareSupportsEsim, notMainlandDualPhysicalSimOnly, carrierUnlocked).count { it }
}

data class AirportSimCounter(
    val iataCode: String,
    val airportEn: String,
    val airportZh: String,
    val carriers: String,
    val locationHintEn: String,
    val locationHintZh: String,
)

/** Zero-dropoff fallback guidance when eUICC is unsupported or carrier-locked. */
data class PhysicalSimAndPlus86Fallback(
    val reason: EuiccSupportStatus,
    val headline: String,
    val airportCounters: List<AirportSimCounter>,
    val plus86Guidance: List<String>,
    val requiredDocumentHint: String,
)

sealed interface EsimCompatibilityDecision {
    data class EligibleForEsim(
        val status: EuiccSupportStatus,
        val checkoutEnabled: Boolean,
        val recommendedDays: Int,
    ) : EsimCompatibilityDecision

    data class RouteToAirportSimAndPlus86(
        val fallback: PhysicalSimAndPlus86Fallback,
    ) : EsimCompatibilityDecision
}

/** Pure LPA string parser (`LPA:1$<SM-DP+>$<ActivationCode>[$<OID>[$<ConfirmationCode>]]`), aligned 1:1 with iOS. */
object EsimLpaParser {
    data class LpaPayload(
        val rawLpa: String,
        val smdpAddress: String,
        val activationCode: String,
        val confirmationCode: String?,
    )

    fun parse(raw: String): LpaPayload? {
        val trimmed = raw.trim()
        if (!trimmed.startsWith("LPA:1$")) return null
        if (trimmed.any { it.code <= 0x20 || it.code >= 0x7F }) return null
        val parts = trimmed.removePrefix("LPA:1$").split('$')
        if (parts.size !in 2..4) return null
        val smdp = parts[0]
        val activation = parts[1]
        if (!isValidSmdpAddress(smdp) || !isValidToken(activation, required = true)) return null
        if (parts.size >= 3 && !isValidToken(parts[2], required = false)) return null
        if (parts.size >= 4 && !isValidToken(parts[3], required = false)) return null
        val confirmation = parts.getOrNull(3)?.takeIf { it.isNotEmpty() }
        return LpaPayload(trimmed, smdp, activation, confirmation)
    }

    private fun isValidSmdpAddress(host: String): Boolean {
        if (host.isEmpty() || host.length > 253 || '.' !in host) return false
        if (host.startsWith('.') || host.endsWith('.') || ".." in host) return false
        val labels = host.split('.')
        if (labels.size < 2) return false
        for (label in labels) {
            if (label.isEmpty() || label.length > 63 || label.startsWith('-') || label.endsWith('-')) return false
            if (label.any { ch -> !(ch in 'a'..'z' || ch in 'A'..'Z' || ch in '0'..'9' || ch == '-') }) return false
        }
        val tld = labels.last()
        return tld.any { it in 'a'..'z' || it in 'A'..'Z' }
    }

    private fun isValidToken(token: String, required: Boolean): Boolean {
        if (token.isEmpty()) return !required
        if (token.length > 128) return false
        return token.all { ch ->
            ch.code in 0x21..0x7E && ch != '?' && ch != '#' && ch != '&' && ch != '$'
        }
    }
}

object EsimStoreLogic {
    val MAJOR_AIRPORT_SIM_COUNTERS: List<AirportSimCounter> = listOf(
        AirportSimCounter("PEK / PKX", "Beijing Capital / Daxing", "北京首都 / 大兴机场", "China Mobile · China Unicom · China Telecom", "International Arrivals Hall, after customs exit", "国际到达厅海关出口外运营商柜台"),
        AirportSimCounter("PVG / SHA", "Shanghai Pudong / Hongqiao", "上海浦东 / 虹桥机场", "China Unicom · China Telecom · China Mobile", "T1/T2 International Arrivals telecom desks", "T1/T2 国际到达层通信服务柜台"),
        AirportSimCounter("CAN", "Guangzhou Baiyun", "广州白云机场", "China Mobile · China Unicom · China Telecom", "T1/T2 International Arrivals Hall counters", "T1/T2 国际到达大厅营业厅"),
        AirportSimCounter("SZX", "Shenzhen Bao'an", "深圳宝安机场", "China Telecom · China Unicom", "GTC & International Arrivals counters", "国际到达及地面交通中心通信柜台"),
        AirportSimCounter("TFU / CTU", "Chengdu Tianfu / Shuangliu", "成都天府 / 双流机场", "China Telecom · China Mobile", "T1 International Arrivals service counter", "T1 国际到达旅客通信柜台"),
        AirportSimCounter("XIY", "Xi'an Xianyang", "西安咸阳机场", "China Unicom · China Mobile", "T3/T5 International Arrivals service desk", "T3/T5 国际到达通信服务柜台"),
    )

    fun availablePlans(
        coverage: EsimCoverage,
        plans: List<EsimPlanQuote>,
        now: Instant = Instant.now(),
    ): List<EsimPlanQuote> = plans
        .filter { it.coverage == coverage && !it.isExpired(now) && it.priceMinorUsd > 0 && it.days > 0 }
        .sortedWith(compareBy<EsimPlanQuote>({ it.days }, { it.priceMinorUsd }, { it.gigabytes }))

    /** Auto-derives `tripDays + 1` buffer tier (B110 Trip Readiness alignment) from live unexpired quotes. */
    fun recommendedPlanId(
        tripDays: Int,
        coverage: EsimCoverage,
        plans: List<EsimPlanQuote>,
        now: Instant = Instant.now(),
    ): String? {
        val candidates = availablePlans(coverage, plans, now)
        if (candidates.isEmpty()) return null
        val targetDays = (tripDays.coerceAtLeast(1) + 1)
        return candidates.firstOrNull { it.days >= targetDays }?.id ?: candidates.last().id
    }

    /** Evaluates Android eUICC hardware compatibility and enforces zero-dropoff fallback when unsupported or locked. */
    fun evaluateCompatibility(
        status: EuiccSupportStatus,
        carrierLocked: Boolean = false,
        tripDays: Int = 7,
        config: EsimFeatureConfig = EsimFeatureConfig.FAIL_CLOSED_DEFAULT,
        locale: G2CLocale = G2CLocale.EN,
    ): EsimCompatibilityDecision {
        if (!status.canInstallEsim || carrierLocked) {
            return EsimCompatibilityDecision.RouteToAirportSimAndPlus86(
                buildFallback(status, locale),
            )
        }
        return EsimCompatibilityDecision.EligibleForEsim(
            status = status,
            checkoutEnabled = config.checkoutEnabled,
            recommendedDays = tripDays.coerceAtLeast(1) + 1,
        )
    }

    fun buildFallback(reason: EuiccSupportStatus, locale: G2CLocale): PhysicalSimAndPlus86Fallback {
        val isZh = locale == G2CLocale.ZH
        return PhysicalSimAndPlus86Fallback(
            reason = reason,
            headline = G2CCopy.esimEuiccUnsupportedBanner(locale),
            airportCounters = MAJOR_AIRPORT_SIM_COUNTERS,
            plus86Guidance = if (isZh) {
                listOf(
                    "到达国际机场海关出口后，携带护照原件在移动/联通/电信官方柜台办理 7/15/30 天短期实体旅游卡（含本地 +86 号码与流量）。",
                    "拥有合规 +86 实名手机号后，可顺利接收 12306 高铁、美团/大众点评排号、滴滴打车与餐厅取号短信验证码。",
                    "若本机有运营商网络锁，建议优先在出发前联系原运营商解锁，或在机场租用随身 Wi-Fi 搭配副机使用。",
                )
            } else {
                listOf(
                    "After customs at major China airports, present your original passport at an official China Mobile, China Unicom, or China Telecom desk for a 7/15/30-day tourist physical SIM with a local +86 number.",
                    "A compliant local +86 number lets you receive SMS verification codes for 12306 rail, Didi rides, restaurant queues, and local attraction registration.",
                    "If your phone is carrier-locked, request carrier unlock before flying or rent a pocket Wi-Fi router at the arrival hall.",
                )
            },
            requiredDocumentHint = G2CCopy.pick(
                locale,
                en = "Original passport required for official airport SIM registration (real-name telecom rule).",
                zh = "机场官方柜台办理实体卡需出示本人护照原件完成实名登记。",
                ja = "空港の公式カウンターで物理SIMを購入する際はパスポート原本が必要です。",
                ko = "공항 공식 통신사 카운터에서 물리 SIM 개통 시 여권 원본이 필요합니다.",
                fr = "Passeport original requis pour l'enregistrement de la carte SIM à l'aéroport.",
                es = "Se requiere pasaporte original para registrar la tarjeta SIM en el aeropuerto.",
                ru = "Для оформления физической SIM в аэропорту требуется оригинал паспорта.",
                de = "Für die Registrierung der Flughafen-SIM-Karte ist der Original-Reisepass erforderlich.",
            ),
        )
    }

    /** Audits every user-facing eSIM string across all 8 locales for zero prohibited connectivity terminology. */
    fun complianceAuditStrings(): List<String> = buildList {
        for (locale in G2CLocale.entries) {
            add(G2CCopy.esimTitle(locale))
            add(G2CCopy.esimEuiccUnsupportedBanner(locale))
            val fb = buildFallback(EuiccSupportStatus.UNSUPPORTED_HARDWARE, locale)
            add(fb.headline)
            add(fb.requiredDocumentHint)
            addAll(fb.plus86Guidance)
            EsimCoverage.entries.forEach { add(it.title(locale)) }
        }
    }
}
