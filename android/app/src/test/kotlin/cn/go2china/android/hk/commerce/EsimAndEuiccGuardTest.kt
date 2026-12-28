package cn.go2china.android.hk.commerce

import cn.go2china.android.i18n.G2CCopy
import cn.go2china.android.i18n.G2CLocale
import com.google.gson.JsonParser
import org.junit.Assert.*
import org.junit.Test
import java.time.Instant

class EsimAndEuiccGuardTest {
    @Test
    fun esimCheckoutDefaultsFailClosedAndRoutesUnsupportedEuiccToAirportSimAndPlus86() {
        assertFalse(EsimFeatureConfig.FAIL_CLOSED_DEFAULT.checkoutEnabled)

        // Unsupported hardware, disabled eUICC, unknown capability, or carrier lock -> zero-dropoff fallback!
        for (blockedStatus in listOf(
            EuiccSupportStatus.UNSUPPORTED_HARDWARE,
            EuiccSupportStatus.HARDWARE_PRESENT_DISABLED,
            EuiccSupportStatus.UNKNOWN,
        )) {
            val decision = EsimStoreLogic.evaluateCompatibility(blockedStatus, tripDays = 10, locale = G2CLocale.ZH)
            assertTrue("Expected airport SIM fallback for $blockedStatus", decision is EsimCompatibilityDecision.RouteToAirportSimAndPlus86)
            val fallback = (decision as EsimCompatibilityDecision.RouteToAirportSimAndPlus86).fallback
            assertTrue(fallback.airportCounters.size >= 5)
            assertTrue(fallback.plus86Guidance.any { "+86" in it })
        }

        // Carrier-locked device even with eUICC hardware -> still routes to airport SIM + +86 fallback!
        val lockedDecision = EsimStoreLogic.evaluateCompatibility(
            status = EuiccSupportStatus.SUPPORTED_AND_ENABLED,
            carrierLocked = true,
            tripDays = 7,
            config = EsimFeatureConfig(checkoutEnabled = true),
        )
        assertTrue(lockedDecision is EsimCompatibilityDecision.RouteToAirportSimAndPlus86)

        // Supported & unlocked -> eligible with tripDays + 1 recommendation, respecting fail-closed checkout flag.
        val eligible = EsimStoreLogic.evaluateCompatibility(
            status = EuiccSupportStatus.SUPPORTED_AND_ENABLED,
            carrierLocked = false,
            tripDays = 7,
        ) as EsimCompatibilityDecision.EligibleForEsim
        assertFalse(eligible.checkoutEnabled)
        assertEquals(8, eligible.recommendedDays)
    }

    @Test
    fun planFilteringHidesExpiredQuotesAndRecommendsTripPlusOneDayBuffer() {
        val now = Instant.parse("2026-12-28T10:00:00Z")
        val plans = listOf(
            EsimPlanQuote("expired-5d", "S1", EsimCoverage.MAINLAND, 5, 10, 990, "HK", now.minusSeconds(3600), now.minusSeconds(60), true, false),
            EsimPlanQuote("live-7d", "S1", EsimCoverage.MAINLAND, 7, 10, 1290, "HK", now.minusSeconds(60), now.plusSeconds(3600), true, false),
            EsimPlanQuote("live-15d", "S1", EsimCoverage.MAINLAND, 15, 20, 1990, "SG", now.minusSeconds(60), now.plusSeconds(3600), true, false),
        )
        val active = EsimStoreLogic.availablePlans(EsimCoverage.MAINLAND, plans, now)
        assertEquals(listOf("live-7d", "live-15d"), active.map { it.id })
        // 7-day trip needs 7 + 1 = 8 days buffer -> recommends live-15d!
        assertEquals("live-15d", EsimStoreLogic.recommendedPlanId(7, EsimCoverage.MAINLAND, plans, now))
        assertEquals("live-7d", EsimStoreLogic.recommendedPlanId(5, EsimCoverage.MAINLAND, plans, now))

        // P2: formattedPriceUsd always formats decimal point with Locale.US regardless of device default locale.
        val previous = java.util.Locale.getDefault()
        try {
            java.util.Locale.setDefault(java.util.Locale.GERMANY)
            assertEquals("USD 12.90", active.first().formattedPriceUsd)
        } finally {
            java.util.Locale.setDefault(previous)
        }
    }

    @Test
    fun lpaParserAndComplianceCopyAuditPassAllVectors() {
        val alignment = JsonParser.parseString(
            javaClass.getResourceAsStream("/contracts/ui/android-mvp-golden-alignment.v1.json")!!.use { it.readBytes().decodeToString() },
        ).asJsonObject
        val lpa = alignment.getAsJsonObject("esim_lpa_vectors")
        for (v in lpa.getAsJsonArray("valid")) {
            val parsed = EsimLpaParser.parse(v.asString)
            assertNotNull("Expected valid LPA: ${v.asString}", parsed)
        }
        for (inv in lpa.getAsJsonArray("invalid")) {
            assertNull("Expected invalid LPA to be rejected: ${inv.asString}", EsimLpaParser.parse(inv.asString))
        }

        // Zero forbidden connectivity terms across all 8 languages.
        for (line in EsimStoreLogic.complianceAuditStrings()) {
            val lowered = line.lowercase()
            for (forbidden in G2CCopy.FORBIDDEN_COMPLIANCE_TERMS) {
                assertFalse("Forbidden term '$forbidden' found in: $line", forbidden in lowered)
            }
        }
    }
}
