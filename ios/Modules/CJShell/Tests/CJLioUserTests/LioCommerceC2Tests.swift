import Foundation
import Testing
@testable import CJLioUser

struct LioCommerceC2Tests {
    // MARK: - Helpers

    private func isolatedDefaults(_ suffix: String = UUID().uuidString) -> UserDefaults {
        let suite = "space.go2china.tests.commerce-c2.\(suffix)"
        let defaults = UserDefaults(suiteName: suite)!
        defaults.removePersistentDomain(forName: suite)
        return defaults
    }

    private func samplePlan(
        id: String,
        coverage: LioESIMCoverage = .mainland,
        days: Int,
        gb: Int,
        priceMinorUSD: Int,
        expiresAfter seconds: TimeInterval = 3600,
        now: Date
    ) -> LioESIMPlan {
        LioESIMPlan(
            id: id,
            supplierName: "eSIM Access",
            coverage: coverage,
            days: days,
            gigabytes: gb,
            priceMinorUSD: priceMinorUSD,
            egressRegion: "HK",
            quotedAt: now,
            validUntil: now.addingTimeInterval(seconds),
            hotspotSupported: true,
            realNameRequired: false
        )
    }

    // MARK: - eSIM Feature Gate & Preflight

    @Test func esimFeatureGateFailsClosedByDefault() {
        let defaults = isolatedDefaults()
        #expect(!LioESIMFeature.isEnabled(defaults: defaults, info: nil))
        #expect(!LioESIMFeature.isEnabled(defaults: defaults, info: [:]))
        #expect(!LioESIMFeature.isEnabled(defaults: defaults, info: [LioESIMFeature.infoKey: "NO"]))
        #expect(LioESIMFeature.isEnabled(defaults: defaults, info: [LioESIMFeature.infoKey: "YES"]))

        defaults.set(false, forKey: LioESIMFeature.defaultsKey)
        #expect(!LioESIMFeature.isEnabled(defaults: defaults, info: [LioESIMFeature.infoKey: "YES"]))

        defaults.set(true, forKey: LioESIMFeature.defaultsKey)
        #expect(LioESIMFeature.isEnabled(defaults: defaults, info: nil))
    }

    @Test func esimPreflightRequiresAllThreeChecks() {
        for mask in 0..<8 {
            let checklist = LioESIMPreflightChecklist(
                hardwareSupportsESIM: (mask & 1) != 0,
                notMainlandDualPhysicalSIMOnly: (mask & 2) != 0,
                carrierUnlocked: (mask & 4) != 0
            )
            if mask == 7 {
                #expect(checklist.canProceedToCheckout)
                #expect(checklist.completedCount == 3)
                #expect(checklist.missingTitles(.english).isEmpty)
            } else {
                #expect(!checklist.canProceedToCheckout)
                #expect(checklist.completedCount < 3)
                #expect(!checklist.missingTitles(.english).isEmpty)
                #expect(!checklist.missingTitles(.chinese).isEmpty)
            }
        }
    }

    @Test func esimRecommendationSelectsShortestValidPlanCoveringTripDays() {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        let plans = [
            samplePlan(id: "expired-7", days: 7, gb: 3, priceMinorUSD: 500, expiresAfter: -60, now: now),
            samplePlan(id: "hk-7", coverage: .hongKong, days: 7, gb: 5, priceMinorUSD: 600, now: now),
            samplePlan(id: "cn-7-b", days: 7, gb: 5, priceMinorUSD: 1200, now: now),
            samplePlan(id: "cn-7-a", days: 7, gb: 3, priceMinorUSD: 900, now: now),
            samplePlan(id: "cn-15", days: 15, gb: 5, priceMinorUSD: 1500, now: now),
            samplePlan(id: "cn-30", days: 30, gb: 10, priceMinorUSD: 2400, now: now),
        ]

        #expect(LioESIMStoreLogic.recommendedPlanID(for: 5, coverage: .mainland, plans: plans, now: now) == "cn-7-a")
        #expect(LioESIMStoreLogic.recommendedPlanID(for: 7, coverage: .mainland, plans: plans, now: now) == "cn-7-a")
        #expect(LioESIMStoreLogic.recommendedPlanID(for: 10, coverage: .mainland, plans: plans, now: now) == "cn-15")
        #expect(LioESIMStoreLogic.recommendedPlanID(for: 45, coverage: .mainland, plans: plans, now: now) == "cn-30")
        #expect(LioESIMStoreLogic.recommendedPlanID(for: 5, coverage: .hongKong, plans: plans, now: now) == "hk-7")
        #expect(LioESIMStoreLogic.recommendedPlanID(for: 5, coverage: .macao, plans: plans, now: now) == nil)
        #expect(LioESIMStoreLogic.recommendedPlanID(for: 5, coverage: .mainland, plans: [], now: now) == nil)
    }

    // MARK: - eSIM LPA Universal Install URL & Compliance Copy

    @Test func esimUniversalInstallURLAcceptsValidLPAAndRejectsMalformedInput() throws {
        let lpa = "LPA:1$smdp.example-carrier.com$ACT-12345-ABCDE"
        let url = try #require(LioESIMInstallHelper.appleUniversalInstallURL(lpa: lpa))
        let components = try #require(URLComponents(url: url, resolvingAgainstBaseURL: false))
        #expect(components.scheme == "https")
        #expect(components.host == "esimsetup.apple.com")
        #expect(components.path == "/esim_qrcode_provisioning")
        #expect(components.queryItems?.first(where: { $0.name == "carddata" })?.value == lpa)

        let parsed = try #require(LioESIMInstallHelper.parseLPA(lpa))
        #expect(parsed.smdpAddress == "smdp.example-carrier.com")
        #expect(parsed.activationCode == "ACT-12345-ABCDE")
        #expect(parsed.confirmationCode == nil)

        let withConfirm = "LPA:1$rsp.vendor.net$MATCHID99$1.2.840$CONF77"
        let parsedConfirm = try #require(LioESIMInstallHelper.parseLPA(withConfirm))
        #expect(parsedConfirm.confirmationCode == "CONF77")

        let invalidSamples = [
            "",
            "lpa:1$smdp.example.com$CODE",
            "LPA:2$smdp.example.com$CODE",
            "LPA:1$localhost$CODE",
            "LPA:1$-bad.example.com$CODE",
            "LPA:1$bad..example.com$CODE",
            "LPA:1$smdp.example.com$",
            "LPA:1$smdp.example.com$CODE WITH SPACE",
            "LPA:1$smdp.example.com$CODE?evil=1",
            "LPA:1$smdp.example.com$CODE&other=1",
            "LPA:1$smdp.example.com$CODE#frag",
            "LPA:1$https://smdp.example.com$CODE",
            "LPA:1$smdp.example.com$CODE\nINJECT",
            "LPA:1$smdp.example.com$A$B$C$D",
            "random-string",
        ]
        for bad in invalidSamples {
            #expect(LioESIMInstallHelper.appleUniversalInstallURL(lpa: bad) == nil, "Expected nil for \(bad)")
            #expect(LioESIMInstallHelper.parseLPA(bad) == nil, "Expected nil parse for \(bad)")
        }
    }

    @Test func esimCopyContainsNoForbiddenComplianceTerms() {
        let allStrings = LioESIMCopy.allComplianceAuditStrings
        #expect(!allStrings.isEmpty)
        for text in allStrings {
            let lowered = text.lowercased()
            for forbidden in LioESIMCopy.forbiddenComplianceTerms {
                #expect(!lowered.contains(forbidden), "Forbidden term '\(forbidden)' found in '\(text)'")
            }
        }
    }

    // MARK: - Affiliate Link Builder & In-App Safari Validation

    @Test func affiliateBuilderDowngradesSafelyWhenUnconfiguredAndAttachesSubIDWhenConfigured() throws {
        let base = try #require(URL(string: "https://www.trip.com/things-to-do/list?keyword=Mutianyu"))
        let unconfigured = try #require(
            LioAffiliateLinkBuilder.build(
                baseURL: base,
                partner: .tripCom,
                venueID: "beijing.mutianyu",
                subID: "g2c_attraction_test",
                config: .disabled
            )
        )
        #expect(unconfigured.url == base)
        #expect(!unconfigured.affiliateActive)
        #expect(!unconfigured.isOfficial)
        #expect(unconfigured.subID == nil)
        #expect(unconfigured.badgeText(.english) == "Partner")
        #expect(unconfigured.badgeText(.chinese) == "合作")

        let configured = try #require(
            LioAffiliateLinkBuilder.build(
                baseURL: base,
                partner: .tripCom,
                venueID: "beijing.mutianyu",
                subID: LioAffiliateLinkBuilder.anonymousSubID(channel: "Attraction", placement: "beijing.mutianyu"),
                config: LioAffiliateConfig(tripComAllianceID: "987654", tripComSID: "12345")
            )
        )
        #expect(configured.affiliateActive)
        #expect(!configured.isOfficial)
        let components = try #require(URLComponents(url: configured.url, resolvingAgainstBaseURL: false))
        let items = components.queryItems ?? []
        #expect(items.first(where: { $0.name == "Allianceid" })?.value == "987654")
        #expect(items.first(where: { $0.name == "SID" })?.value == "12345")
        #expect(items.first(where: { $0.name == "sub_id" })?.value == "g2c_attraction_beijing_mutianyu")
        #expect(items.first(where: { $0.name == "keyword" })?.value == "Mutianyu")
    }

    @Test func affiliateBuilderHardBlocksOfficialOnlyVenuesAndLeavesOfficial12306Untagged() throws {
        let config = LioAffiliateConfig(tripComAllianceID: "111", tripComSID: "222", klookAID: "333", travelpayoutsMarker: "444")
        let tripSearch = try #require(URL(string: "https://www.trip.com/things-to-do/list?keyword=Palace"))

        for venueID in LioAttractionPartner.officialOnly {
            #expect(LioAffiliateLinkBuilder.build(
                baseURL: tripSearch,
                partner: .tripCom,
                venueID: venueID,
                subID: "sub123",
                config: config
            ) == nil, "Expected nil for officialOnly venue \(venueID)")
        }

        // Even without matching ID, known official-only names are blocked.
        #expect(LioAffiliateLinkBuilder.build(
            baseURL: tripSearch,
            partner: .klook,
            venueNameZH: "故宫博物院",
            config: config
        ) == nil)
        #expect(LioAffiliateLinkBuilder.build(
            baseURL: tripSearch,
            partner: .tripCom,
            venueNameEN: "National Museum of China",
            config: config
        ) == nil)
        #expect(LioAffiliateLinkBuilder.build(
            baseURL: tripSearch,
            partner: .viator,
            venueNameZH: "陕西历史博物馆",
            config: config
        ) == nil)

        // Official 12306 link never receives affiliate tags or sub_id.
        let railOfficial = try #require(URL(string: "https://www.12306.cn/en/index.html"))
        let officialResult = try #require(
            LioAffiliateLinkBuilder.build(
                baseURL: railOfficial,
                partner: .official12306,
                subID: "should_not_attach",
                config: config
            )
        )
        #expect(officialResult.url == railOfficial)
        #expect(officialResult.isOfficial)
        #expect(!officialResult.affiliateActive)
        #expect(officialResult.subID == nil)
        #expect(officialResult.badgeText(.english) == "Official")
        #expect(officialResult.badgeText(.chinese) == "官方渠道")

        // Opaque hotel relay hand-off URL stays untouched.
        let relayURL = try #require(URL(string: "https://api.go2china.space/v1/tools/hotel/out/opaque_handle_1234567890"))
        let hotelRelay = try #require(
            LioAffiliateLinkBuilder.buildHotelLink(
                url: relayURL,
                affiliateAlreadyServerSide: true,
                config: config,
                subID: "ignored"
            )
        )
        #expect(hotelRelay.url == relayURL)
        #expect(hotelRelay.affiliateActive)
        #expect(hotelRelay.subID == nil)
    }

    @Test func attractionAndTransportAffiliateHelpersRespectRulesAndSafetyChecks() throws {
        let config = LioAffiliateConfig(tripComAllianceID: "555", tripComSID: "666", klookAID: "777")
        let palace = try #require(LioAttractionBookingRule.all.first { $0.id == "beijing.palace-museum" })
        #expect(LioAttractionPartner.affiliateLinks(for: palace, config: config).isEmpty)

        let mutianyu = try #require(LioAttractionBookingRule.all.first { $0.id == "beijing.mutianyu" })
        let partnerLinks = LioAttractionPartner.affiliateLinks(for: mutianyu, config: config)
        #expect(partnerLinks.count == 2)
        #expect(partnerLinks.allSatisfy { $0.affiliateActive })

        let query = try LioTransportQuery.make(
            from: "Shanghai",
            to: "Beijing",
            date: LioTransportQuery.date(year: 2026, month: 12, day: 28),
            today: LioTransportQuery.date(year: 2026, month: 12, day: 25)
        ).get()
        let railLinks = LioTransportLinks.affiliateBooking(.rail, query: query, language: .english, config: config)
        #expect(railLinks.count == 2)
        #expect(railLinks[0].isOfficial && !railLinks[0].affiliateActive)
        #expect(!railLinks[1].isOfficial && railLinks[1].affiliateActive)

        #expect(LioInAppSafariValidation.isAllowedURL(URL(string: "https://www.trip.com/")!))
        #expect(!LioInAppSafariValidation.isAllowedURL(URL(string: "javascript:alert(1)")!))
        #expect(!LioInAppSafariValidation.isAllowedURL(URL(string: "file:///etc/passwd")!))
        #expect(!LioInAppSafariValidation.isAllowedURL(URL(string: "https://user:pass@example.com/")!))
    }

    // MARK: - L0: Visa-Free / 240h Stay Countdown

    @Test func visaStayCountdownHandlesAllBoundariesAndPersistence() throws {
        let entry = try #require(LioArrivalDay("2026-12-01"))

        // 30-day unilateral visa-free: arrival day is Day 1 -> last allowed is Dec 30.
        let upcoming = LioVisaStayCountdownState.compute(arrivalDay: entry, policy: .visaFree30, today: LioArrivalDay("2026-11-28")!)
        #expect(upcoming.urgency == .upcoming)
        #expect(upcoming.lastAllowedDay == LioArrivalDay("2026-12-30")!)
        #expect(!upcoming.isWarningOrOverdue)

        let comfort = LioVisaStayCountdownState.compute(arrivalDay: entry, policy: .visaFree30, today: LioArrivalDay("2026-12-26")!)
        #expect(comfort.remainingDays == 4)
        #expect(comfort.urgency == .comfortable)
        #expect(!comfort.isWarningOrOverdue)

        let warn3 = LioVisaStayCountdownState.compute(arrivalDay: entry, policy: .visaFree30, today: LioArrivalDay("2026-12-27")!)
        #expect(warn3.remainingDays == 3)
        #expect(warn3.urgency == .warning)
        #expect(warn3.isWarningOrOverdue)

        let crit1 = LioVisaStayCountdownState.compute(arrivalDay: entry, policy: .visaFree30, today: LioArrivalDay("2026-12-29")!)
        #expect(crit1.remainingDays == 1)
        #expect(crit1.urgency == .critical)
        #expect(crit1.isWarningOrOverdue)

        let crit0 = LioVisaStayCountdownState.compute(arrivalDay: entry, policy: .visaFree30, today: LioArrivalDay("2026-12-30")!)
        #expect(crit0.remainingDays == 0)
        #expect(crit0.urgency == .critical)
        #expect(crit0.isWarningOrOverdue)

        let overdue = LioVisaStayCountdownState.compute(arrivalDay: entry, policy: .visaFree30, today: LioArrivalDay("2027-01-01")!)
        #expect(overdue.remainingDays == -2)
        #expect(overdue.urgency == .overdue)
        #expect(overdue.isWarningOrOverdue)

        // 240h transit (10-day conservative count): Dec 1 + 9 = Dec 10.
        let transit = LioVisaStayCountdownState.compute(arrivalDay: entry, policy: .transit240h, today: LioArrivalDay("2026-12-08")!)
        #expect(transit.lastAllowedDay == LioArrivalDay("2026-12-10")!)
        #expect(transit.remainingDays == 2)
        #expect(transit.urgency == .warning)

        // Local persistence round-trip
        let defaults = isolatedDefaults()
        LioVisaStayCountdownStore.save(arrival: entry, policy: .transit240h, defaults: defaults)
        let loaded = LioVisaStayCountdownStore.load(defaults: defaults)
        #expect(loaded.arrival == entry)
        #expect(loaded.policy == .transit240h)
    }

    // MARK: - L0: 11% Departure Tax Refund Calculator

    @Test func taxRefundCalculatorEnforcesMinimumThresholdAndNetRate() {
        let zero = LioTaxRefundCalculator.calculate(spendCNY: 0, mode: .standardAirport)
        #expect(!zero.meetsMinimum && zero.estimatedNetRefundCNY == 0 && zero.shortfallToMinimumCNY == 200)

        let negative = LioTaxRefundCalculator.calculate(spendCNY: -500, mode: .instantRefund)
        #expect(!negative.meetsMinimum && negative.spendCNY == 0 && negative.shortfallToMinimumCNY == 200)

        let below = LioTaxRefundCalculator.calculate(spendCNY: Decimal(string: "199.99")!, mode: .standardAirport)
        #expect(!below.meetsMinimum && below.estimatedNetRefundCNY == 0)
        #expect(below.shortfallToMinimumCNY == Decimal(string: "0.01")!)

        let exactMin = LioTaxRefundCalculator.calculate(spendCNY: 200, mode: .standardAirport)
        #expect(exactMin.meetsMinimum)
        #expect(exactMin.grossRefundCNY == 22)
        #expect(exactMin.estimatedFeeCNY == 4)
        #expect(exactMin.estimatedNetRefundCNY == 18)

        let sample = LioTaxRefundCalculator.calculate(spendCNY: 1000, mode: .instantRefund)
        #expect(sample.meetsMinimum)
        #expect(sample.grossRefundCNY == 110)
        #expect(sample.estimatedFeeCNY == 20)
        #expect(sample.estimatedNetRefundCNY == 90)
        #expect(LioTaxRefundCalculator.formatCNY(sample.estimatedNetRefundCNY) == "¥90.00")

        #expect(LioTaxRefundCalculator.airportSteps(.english).count == 4)
        #expect(LioTaxRefundCalculator.airportSteps(.chinese).count == 4)
    }

    // MARK: - L0: Payment Readiness & Anti-Scam Offline Integrity

    @Test func paymentReadinessTracksProgressAndPersistsLocally() {
        let defaults = isolatedDefaults()
        var state = LioPaymentReadinessState.load(defaults: defaults)
        #expect(state.completedCount == 0 && !state.isReady && !state.hasCoreWalletReady && state.fraction == 0)

        state.toggle(.alipayLinked)
        #expect(state.completedCount == 1 && state.hasCoreWalletReady && !state.isReady)
        state.save(defaults: defaults)

        var reloaded = LioPaymentReadinessState.load(defaults: defaults)
        #expect(reloaded.isCompleted(.alipayLinked))
        #expect(!reloaded.isCompleted(.wechatLinked))

        for step in LioPaymentReadinessStep.allCases where !reloaded.isCompleted(step) {
            reloaded.toggle(step)
        }
        #expect(reloaded.isReady && reloaded.fraction == 1.0)
        reloaded.toggle(.fxBackupReady)
        #expect(!reloaded.isReady && reloaded.completedCount == reloaded.totalCount - 1)
    }

    @Test func antiScamOfflineDataIsCompleteAndIncludesKeyWarningsAnd110Card() {
        #expect(LioAntiScamData.validateIntegrity())
        let ids = Set(LioAntiScamData.scenarios.map(\.id))
        #expect(ids.contains("shanghai-tea-house"))
        #expect(ids.contains("beijing-fake-guide"))
        #expect(ids.contains("hub-black-cab"))
        #expect(ids.contains("unmarked-pricing"))
        #expect(LioAntiScamData.police110Card.mainZH.contains("110"))
        #expect(LioAntiScamData.policeDialURL.absoluteString == "tel://110")

        for scenario in LioAntiScamData.scenarios {
            #expect(scenario.showCardContent.hasFace)
            #expect(!scenario.showCardContent.english.isEmpty)
        }
    }
}
