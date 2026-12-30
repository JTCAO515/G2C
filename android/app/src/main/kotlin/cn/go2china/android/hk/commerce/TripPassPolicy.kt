package cn.go2china.android.hk.commerce

import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale

/**
 * Google Play Payments Policy & ADR-0006 Trip Pass Compliance Gate for Android MVP (B113-C).
 *
 * Non-negotiable policy invariants:
 * 1. Android MVP does NOT bundle fabricated or unregistered Play Billing SKUs (`ACTIVE_ANDROID_SKUS` is empty)
 *    and does NOT render broken in-app purchase buttons.
 * 2. Digital Trip Pass memberships NEVER link to external Web Checkout / Stripe / third-party payment pages
 *    from inside the Android app (strict compliance with Google Play Payments Policy).
 * 3. Cross-platform verified entitlements sync read-only from the authenticated account.
 * 4. Physical / real-world travel services (eSIM connectivity, airport SIM guidance, hotels, transfers) stay
 *    strictly separated from digital membership ledgers (real-world goods exemption).
 * 5. P0 life-safety emergency cards (110/120/119/122/12308/12367) and L0 trust infrastructure (10 official-
 *    exclusive zero-commission venue rules, offline roadbook) are permanently FREE across all tiers and NEVER
 *    paywalled or upsold in an emergency.
 * 6. Copy strictly uses "High limit (fair use)" / "高额度（合理使用）" — NEVER "unlimited" / "无限".
 */
enum class TripPassTier(val wireCode: String, val durationDays: Int?, val seats: Int) {
    FREE("free", null, 1),
    SPRINT_7D("pass_sprint_7d", 7, 1),
    EXPLORER_14D("pass_explorer_14d", 14, 1),
    EXPLORER_30D("pass_explorer_30d", 30, 1),
    DUO_14D("pass_duo_14d", 14, 2),
    GUARDIAN_14D("pass_guardian_14d", 14, 1),
    BUSINESS_ANNUAL("pass_business_annual", 365, 1);

    companion object {
        fun fromWire(raw: String?): TripPassTier =
            entries.firstOrNull { it.wireCode == raw?.trim()?.lowercase() } ?: FREE
    }
}

enum class CommerceFulfillmentChannel {
    /** Digital Trip Pass — Android MVP syncs verified account entitlement read-only; zero external web checkout. */
    ACCOUNT_ENTITLEMENT_SYNC_ONLY,
    /** Physical / real-world travel services (eSIM, hotels, rail, transfers) — Google Play real-world exemption. */
    REAL_WORLD_SERVICE_EXEMPTION,
    /** ADR-0018 R11 10 official-exclusive venues — zero-commission official channel only. */
    OFFICIAL_ZERO_COMMISSION_ONLY,
}

data class TripPassEntitlementSummary(
    val activeTier: TripPassTier = TripPassTier.FREE,
    val syncedFromAccount: Boolean = false,
    val inAppPurchaseAvailable: Boolean = TripPassComplianceGate.IN_APP_PLAY_BILLING_ENABLED,
)

object TripPassComplianceGate {
    const val IN_APP_PLAY_BILLING_ENABLED: Boolean = false
    val ACTIVE_ANDROID_SKUS: List<String> = emptyList()

    val FORBIDDEN_MEMBERSHIP_COPY_TERMS: List<String> = listOf(
        "unlimited",
        "无限",
        "无限制",
        "stripe.com",
        "checkout.stripe",
        "paypal.com",
        "buy on web",
        "外部网页支付",
    )

    /** Strict Google Play policy: digital Trip Pass never links out to external web checkout inside Android. */
    fun canShowExternalWebCheckoutForDigitalPass(): Boolean = false

    /** P0 emergency safety cards & L0 official booking rules remain permanently free in every tier. */
    fun isEmergencyAndOfficialRulesAlwaysFree(tier: TripPassTier): Boolean = true

    /** Classifies fulfillment channel ensuring digital Trip Pass and physical travel services never mix. */
    fun fulfillmentChannelFor(isDigitalMembership: Boolean, isOfficialExclusiveVenue: Boolean): CommerceFulfillmentChannel =
        when {
            isOfficialExclusiveVenue -> CommerceFulfillmentChannel.OFFICIAL_ZERO_COMMISSION_ONLY
            isDigitalMembership -> CommerceFulfillmentChannel.ACCOUNT_ENTITLEMENT_SYNC_ONLY
            else -> CommerceFulfillmentChannel.REAL_WORLD_SERVICE_EXEMPTION
        }

    /**
     * Enforces outbound URL policy per fulfillment channel:
     * - Digital Trip Pass (`ACCOUNT_ENTITLEMENT_SYNC_ONLY`) ALWAYS blocks external web checkout URLs.
     * - Official-exclusive venues route exclusively to zero-commission official URLs.
     * - Real-world travel services delegate to [CustomTabsL1Router] (HTTPS + allowlist + fail-closed).
     */
    fun validateOutboundUrl(
        channel: CommerceFulfillmentChannel,
        partnerId: String? = null,
        destinationUrl: String? = null,
        venueId: String? = null,
        venueName: String? = null,
        config: L1AttributionConfig = L1AttributionConfig.FAIL_CLOSED_DEFAULT,
    ): L1LinkResolution = when (channel) {
        CommerceFulfillmentChannel.ACCOUNT_ENTITLEMENT_SYNC_ONLY ->
            L1LinkResolution.Blocked("google_play_digital_goods_policy")
        CommerceFulfillmentChannel.OFFICIAL_ZERO_COMMISSION_ONLY -> {
            val official = runCatching {
                CustomTabsL1Router.matchOfficialExclusive(
                    venueId = venueId,
                    venueName = venueName,
                    destinationUrl = destinationUrl,
                )
            }.getOrElse {
                return L1LinkResolution.Blocked("unsafe_destination_url")
            } ?: return L1LinkResolution.Blocked("official_exclusive_venue_required")
            val resolved = CustomTabsL1Router.resolve(
                partnerId = "",
                destinationUrl = null,
                venueId = official.venueId,
                venueName = official.nameEn,
                config = L1AttributionConfig.FAIL_CLOSED_DEFAULT,
            )
            if (resolved is L1LinkResolution.OpenCustomTab && resolved.officialOnly && !resolved.affiliateActive) {
                resolved
            } else {
                L1LinkResolution.Blocked("official_exclusive_venue_required")
            }
        }
        CommerceFulfillmentChannel.REAL_WORLD_SERVICE_EXEMPTION -> {
            if (partnerId.isNullOrBlank()) {
                L1LinkResolution.Blocked("missing_partner_id")
            } else {
                CustomTabsL1Router.resolve(
                    partnerId = partnerId,
                    destinationUrl = destinationUrl,
                    venueId = venueId,
                    venueName = venueName,
                    config = config,
                )
            }
        }
    }

    /** Audits every 8-language Trip Pass & eSIM disclosure string against ADR-0006 and Google Play rules. */
    fun complianceAuditStrings(): List<String> = buildList {
        for (locale in G2CLocale.entries) {
            add(G2CCopy.tripPassTitle(locale))
            add(G2CCopy.tripPassSyncOnlyBadge(locale))
            add(G2CCopy.tripPassPolicyNotice(locale))
            add(G2CCopy.esimRealWorldExemptionNote(locale))
        }
    }
}
