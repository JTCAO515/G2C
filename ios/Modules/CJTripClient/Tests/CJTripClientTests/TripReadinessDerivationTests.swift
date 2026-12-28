import Foundation
import Testing
@testable import CJTripClient

struct TripReadinessDerivationTests {
    @Test func esimPlanAddsOneBufferDayAndSelectsMatchingTier() {
        let cases: [(trip: Int, buffered: Int, tier: Int)] = [
            (1, 2, 3),
            (6, 7, 7),
            (7, 8, 10),
            (14, 15, 15),
            (15, 16, 30),
            (30, 31, 60),
        ]
        let unlocked = TripDeviceCapabilitySnapshot(
            hardwareIdentifier: "iPhone16,2",
            modelRegionHint: "LL/A",
            carrierLocked: false,
            hardwareSupportsESIM: true,
            osMajorVersion: 18,
            osMinorVersion: 2
        )
        for c in cases {
            let plan = TripReadinessESIMPlan.derive(tripDays: c.trip, device: unlocked)
            #expect(plan.tripDays == c.trip)
            #expect(plan.bufferedCoverageDays == c.buffered)
            #expect(plan.recommendedTierDays == c.tier)
            #expect(!plan.recommendsPhysicalSIMFallback)
            #expect(plan.fallbackOptions.isEmpty)
            #expect(plan.deviceSnapshot.supportsAppleOneTapInstall)
        }
    }

    @Test func mainlandCHAAndCarrierLockedSwitchToPhysicalSIMAndPlus86Fallbacks() {
        let mainlandCHA = TripDeviceCapabilitySnapshot(
            hardwareIdentifier: "iPhone16,2",
            modelRegionHint: "CH/A",
            carrierLocked: false,
            hardwareSupportsESIM: true,
            osMajorVersion: 18,
            osMinorVersion: 2
        )
        let chPlan = TripReadinessESIMPlan.derive(tripDays: 7, device: mainlandCHA)
        #expect(chPlan.eligibility == .mainlandChinaDualPhysicalSIM)
        #expect(chPlan.recommendsPhysicalSIMFallback)
        #expect(chPlan.fallbackOptions.contains(.airportPhysicalTouristSIM))
        #expect(chPlan.fallbackOptions.contains(.compliantPlus86SecondaryNumber))
        #expect(!chPlan.deviceSnapshot.supportsAppleOneTapInstall)

        let locked = TripDeviceCapabilitySnapshot(
            hardwareIdentifier: "iPhone17,1",
            modelRegionHint: "LL/A",
            carrierLocked: true,
            hardwareSupportsESIM: true,
            osMajorVersion: 26,
            osMinorVersion: 0
        )
        let lockedPlan = TripReadinessESIMPlan.derive(tripDays: 10, device: locked)
        #expect(lockedPlan.eligibility == .carrierLocked)
        #expect(lockedPlan.recommendsPhysicalSIMFallback)
        #expect(lockedPlan.fallbackOptions.count == 3)
    }

    @Test func transit240hRejectsSameOriginRoundTripAndAcceptsHKMOTW() {
        let sameUS = Transit240hRouteValidator.evaluate(origin: "US", next: "United States")
        #expect(sameUS.verdict == .blockedSameOriginReturn)
        #expect(!sameUS.isEligiblePattern)

        let usToHK = Transit240hRouteValidator.evaluate(origin: "US", next: "Hong Kong")
        #expect(usToHK.verdict == .validThirdRegion)
        #expect(usToHK.isEligiblePattern)
        #expect(usToHK.usesHKMOTWThirdRegion)

        let hkRoundTrip = Transit240hRouteValidator.evaluate(origin: "HK", next: "香港")
        #expect(hkRoundTrip.verdict == .blockedSameOriginReturn)
        #expect(!hkRoundTrip.isEligiblePattern)

        let ukToMO = Transit240hRouteValidator.evaluate(origin: "UK", next: "Macau")
        #expect(ukToMO.verdict == .validThirdRegion)
        #expect(ukToMO.usesHKMOTWThirdRegion)

        let cnOrigin = Transit240hRouteValidator.evaluate(origin: "China", next: "JP")
        #expect(cnOrigin.verdict == .invalidMainlandEndpoint)
        #expect(!cnOrigin.isEligiblePattern)

        let missing = Transit240hRouteValidator.evaluate(origin: "FR", next: "")
        #expect(missing.verdict == .incomplete)
    }
}
