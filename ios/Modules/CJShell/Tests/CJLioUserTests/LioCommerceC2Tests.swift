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
            "LPA:1$123.456$CODE",
            "LPA:1$123.456.789.0$CODE",
            "LPA:1$smdp.example.com$",
            "LPA:1$smdp.example.com$CODE WITH SPACE",
            "LPA:1$smdp.example.com$CODE?evil=1",
            "LPA:1$smdp.example.com$CODE&other=1",
            "LPA:1$smdp.example.com$CODE#frag",
            "LPA:1$smdp.example.com$CODE$1.2.840?bad=1$CONF77",
            "LPA:1$smdp.example.com$CODE$1.2.840$CONF&77",
            "LPA:1$smdp.example.com$CODE$1.2.840$CONF#77",
            "LPA:1$smdp.example.com$CODE$1.2.840$CONF\u{200B}77",
            "LPA:1$smdp.example.com$CODE$1.2.840$CONF\u{202E}77",
            "LPA:1$smdp.example.com$CODE$中文OID$CONF77",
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
                subID: LioAffiliateLinkBuilder.anonymousSubID(channel: "attraction", placement: "beijing.mutianyu", nonce: "n1"),
                config: .disabled
            )
        )
        #expect(unconfigured.url == base)
        #expect(!unconfigured.affiliateActive)
        #expect(!unconfigured.isOfficial)
        #expect(unconfigured.subID == nil)
        #expect(unconfigured.disclosureKind == .affiliateInactive)
        #expect(unconfigured.badgeText(.english) == "Partner")
        #expect(unconfigured.badgeText(.chinese) == "合作")

        // Degrading strips any caller-injected affiliate parameters.
        let injected = try #require(URL(string: "https://www.trip.com/things-to-do/list?keyword=Mutianyu&Allianceid=999&SID=abc&sub_id=bad"))
        let stripped = try #require(LioAffiliateLinkBuilder.build(baseURL: injected, partner: .tripCom, config: .disabled))
        #expect(stripped.url == base)

        // anonymousSubID produces a 32-char lowercase hex SHA-256 digest matching backend `_validate_sub_id`.
        let subA = LioAffiliateLinkBuilder.anonymousSubID(channel: "Attraction", placement: "beijing.mutianyu", nonce: "fixed")
        let subB = LioAffiliateLinkBuilder.anonymousSubID(channel: "Attraction", placement: "beijing.mutianyu", nonce: "fixed")
        #expect(subA == subB)
        #expect(subA.count == 32)
        #expect(LioAffiliateLinkBuilder.isValidSubID(subA))
        #expect(subA.wholeMatch(of: #/^[0-9a-f]{32}$/#) != nil)
        #expect(!subA.contains("mutianyu"))
        let random1 = LioAffiliateLinkBuilder.anonymousSubID(channel: "Attraction", placement: "beijing.mutianyu")
        let random2 = LioAffiliateLinkBuilder.anonymousSubID(channel: "Attraction", placement: "beijing.mutianyu")
        #expect(random1 != random2)
        #expect(LioAffiliateLinkBuilder.isValidSubID(random1) && LioAffiliateLinkBuilder.isValidSubID(random2))

        // Trip.com aligns with backend: Allianceid + SID (SID carries attribution digest, no sub_id param).
        let configured = try #require(
            LioAffiliateLinkBuilder.build(
                baseURL: base,
                partner: .tripCom,
                venueID: "beijing.mutianyu",
                subID: subA,
                config: LioAffiliateConfig(tripComAllianceID: "987654", tripComSID: "12345")
            )
        )
        #expect(configured.affiliateActive)
        #expect(!configured.isOfficial)
        #expect(configured.subID == subA)
        let components = try #require(URLComponents(url: configured.url, resolvingAgainstBaseURL: false))
        let items = components.queryItems ?? []
        #expect(items.first(where: { $0.name == "Allianceid" })?.value == "987654")
        #expect(items.first(where: { $0.name == "SID" })?.value == subA)
        #expect(items.first(where: { $0.name == "sub_id" }) == nil)
        #expect(items.first(where: { $0.name == "keyword" })?.value == "Mutianyu")

        // Non-hex caller subID is ignored (never emitted raw).
        let badSub = try #require(
            LioAffiliateLinkBuilder.build(
                baseURL: base,
                partner: .klook,
                subID: "alice@example.com",
                config: LioAffiliateConfig(klookAID: "777")
            )
        )
        #expect(badSub.subID == nil)
        let badSubItems = try #require(URLComponents(url: badSub.url, resolvingAgainstBaseURL: false)?.queryItems)
        #expect(badSubItems.first(where: { $0.name == "aid" })?.value == "777")
        #expect(badSubItems.first(where: { $0.name == "sub_id" }) == nil)

        // All partner query parameter names match backend Wave C1 `PARTNER_SPECS`.
        let wiseBase = try #require(URL(string: "https://wise.com/"))
        let wise = try #require(
            LioAffiliateLinkBuilder.build(
                baseURL: wiseBase,
                partner: .wise,
                subID: subA,
                config: LioAffiliateConfig(wisePartnerCode: "g2c-wise")
            )
        )
        let wiseItems = try #require(URLComponents(url: wise.url, resolvingAgainstBaseURL: false)?.queryItems)
        #expect(wiseItems.first(where: { $0.name == "utm_source" })?.value == "g2c-wise")
        #expect(wiseItems.first(where: { $0.name == "utm_content" })?.value == subA)
        #expect(wiseItems.first(where: { $0.name == "partner" }) == nil)
        #expect(wiseItems.first(where: { $0.name == "sub_id" }) == nil)

        let bounceBase = try #require(URL(string: "https://bounce.com/"))
        let bounce = try #require(
            LioAffiliateLinkBuilder.build(
                baseURL: bounceBase,
                partner: .bounce,
                subID: subA,
                config: LioAffiliateConfig(bouncePartnerID: "g2c-bounce")
            )
        )
        let bounceItems = try #require(URLComponents(url: bounce.url, resolvingAgainstBaseURL: false)?.queryItems)
        #expect(bounceItems.first(where: { $0.name == "ref" })?.value == "g2c-bounce")
        #expect(bounceItems.first(where: { $0.name == "sub_id" })?.value == subA)
        #expect(bounceItems.first(where: { $0.name == "partner" }) == nil)

        let viatorBase = try #require(URL(string: "https://www.viator.com/"))
        let viator = try #require(
            LioAffiliateLinkBuilder.build(
                baseURL: viatorBase,
                partner: .viator,
                subID: subA,
                config: LioAffiliateConfig(viatorPID: "P001")
            )
        )
        let viatorItems = try #require(URLComponents(url: viator.url, resolvingAgainstBaseURL: false)?.queryItems)
        #expect(viatorItems.first(where: { $0.name == "pid" })?.value == "P001")
        #expect(viatorItems.first(where: { $0.name == "mcid" })?.value == subA)
        #expect(viatorItems.first(where: { $0.name == "sub_id" }) == nil)
    }

    @Test func affiliateBuilderHardBlocksOfficialOnlyVenuesAndLeavesOfficial12306Untagged() throws {
        let config = LioAffiliateConfig(tripComAllianceID: "111", tripComSID: "222", klookAID: "333", travelpayoutsMarker: "444")
        let tripSearch = try #require(URL(string: "https://www.trip.com/things-to-do/list?keyword=GreatWall"))

        for venueID in LioAttractionPartner.officialOnly {
            #expect(LioAffiliateLinkBuilder.build(
                baseURL: tripSearch,
                partner: .tripCom,
                venueID: venueID,
                subID: LioAffiliateLinkBuilder.anonymousSubID(channel: "t", placement: venueID),
                config: config
            ) == nil, "Expected nil for officialOnly venue \(venueID)")
        }

        // Common abbreviations, substring matches, and URL query/host fallbacks are all blocked.
        for aliasZH in ["故宫博物院", "紫禁城", "参观紫禁城半日", "国博", "陕历博", "天安门", "天安门广场周边"] {
            #expect(LioAffiliateLinkBuilder.build(
                baseURL: tripSearch,
                partner: .klook,
                venueNameZH: aliasZH,
                config: config
            ) == nil, "Expected nil for officialOnly ZH alias \(aliasZH)")
        }
        #expect(LioAffiliateLinkBuilder.build(
            baseURL: tripSearch,
            partner: .tripCom,
            venueNameEN: "National Museum of China",
            config: config
        ) == nil)
        let palaceQueryURL = try #require(URL(string: "https://www.trip.com/things-to-do/list?keyword=Palace%20Museum"))
        #expect(LioAffiliateLinkBuilder.build(
            baseURL: palaceQueryURL,
            partner: .tripCom,
            config: config
        ) == nil)
        let palaceOfficialURL = try #require(URL(string: "https://ticket.dpm.org.cn/"))
        #expect(LioAffiliateLinkBuilder.build(
            baseURL: palaceOfficialURL,
            partner: .tripCom,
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

        // Opaque hotel relay hand-off URL stays untouched and carries accurate disclosure per server state.
        let relayURL = try #require(URL(string: "https://api.go2china.space/v1/tools/hotel/out/opaque_handle_1234567890"))
        let hotelRelayActive = try #require(
            LioAffiliateLinkBuilder.buildHotelLink(
                url: relayURL,
                affiliateAlreadyServerSide: true,
                config: config,
                subID: "ignored"
            )
        )
        #expect(hotelRelayActive.url == relayURL)
        #expect(hotelRelayActive.affiliateActive)
        #expect(hotelRelayActive.disclosureKind == .affiliateActive)
        #expect(hotelRelayActive.subID == nil)

        let hotelRelayUnknown = try #require(
            LioAffiliateLinkBuilder.buildHotelLink(
                url: relayURL,
                affiliateAlreadyServerSide: nil,
                config: config,
                subID: "ignored"
            )
        )
        #expect(hotelRelayUnknown.url == relayURL)
        #expect(!hotelRelayUnknown.affiliateActive)
        #expect(hotelRelayUnknown.disclosureKind == .serverRelayUnknown)
        #expect(hotelRelayUnknown.disclosure(.chinese).contains("如启用合作推广将另行明示"))
        #expect(!hotelRelayUnknown.disclosure(.chinese).contains("未启用分佣链接"))
        #expect(!hotelRelayUnknown.disclosure(.english).lowercased().contains("no affiliate commission"))
        let destUnknown = try #require(LioSafariDestination.make(from: hotelRelayUnknown, language: .chinese))
        #expect(destUnknown.kind == .partner(affiliateActive: nil))
        #expect(destUnknown.disclosureNote?.contains("如启用合作推广将另行明示") == true)
        let directNeutral = try #require(
            LioSafariDestination.partner(url: relayURL, name: "Trip.com", affiliateActive: nil, language: .chinese)
        )
        #expect(directNeutral.disclosureNote?.contains("如启用合作推广将另行明示") == true)
    }

    @Test func attractionAndTransportAffiliateHelpersRespectRulesAndSafetyChecks() throws {
        let config = LioAffiliateConfig(tripComAllianceID: "555", tripComSID: "666", klookAID: "777")
        let palace = try #require(LioAttractionBookingRule.all.first { $0.id == "beijing.palace-museum" })
        #expect(LioAttractionPartner.affiliateLinks(for: palace, config: config).isEmpty)

        let mutianyu = try #require(LioAttractionBookingRule.all.first { $0.id == "beijing.mutianyu" })
        let partnerLinks = LioAttractionPartner.affiliateLinks(for: mutianyu, config: config)
        #expect(partnerLinks.count == 2)
        #expect(partnerLinks.allSatisfy { $0.affiliateActive && ($0.subID.map(LioAffiliateLinkBuilder.isValidSubID) ?? false) })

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
        #expect(!LioInAppSafariValidation.isAllowedURL(URL(string: "http://www.trip.com/")!))
        #expect(!LioInAppSafariValidation.isAllowedURL(URL(string: "javascript:alert(1)")!))
        #expect(!LioInAppSafariValidation.isAllowedURL(URL(string: "file:///etc/passwd")!))
        #expect(!LioInAppSafariValidation.isAllowedURL(URL(string: "https://user:pass@example.com/")!))
    }

    @Test func officialOnlyParityCoversAll10VenuesMultilingualTraditionalZeroWidthAndEncodingBypasses() throws {
        let config = LioAffiliateConfig(tripComAllianceID: "111", tripComSID: "222", klookAID: "333", travelpayoutsMarker: "444")
        let tripSearch = try #require(URL(string: "https://www.trip.com/things-to-do/list?keyword=GreatWall"))

        // All 10 officialOnly IDs aligned with backend SSOT.
        let expected10: Set<String> = [
            "beijing.palace-museum",
            "beijing.national-museum",
            "beijing.mao-mausoleum",
            "beijing.tiananmen-rostrum",
            "beijing.tiananmen-square",
            "beijing.prince-gong-mansion",
            "xian.shaanxi-history-museum",
            "xian.beilin-museum",
            "chengdu.museum",
            "shanghai.museum-east",
        ]
        #expect(expected10.isSubset(of: LioAffiliateLinkBuilder.officialOnlyVenueIDs))
        #expect(LioAffiliateLinkBuilder.officialOnlyVenueIDs.count == 30)
        for id in LioAffiliateLinkBuilder.officialOnlyVenueIDs {
            #expect(LioAffiliateLinkBuilder.build(baseURL: tripSearch, partner: .tripCom, venueID: id, config: config) == nil, "\(id)")
        }

        // Traditional Chinese, parentheticals, zero-width chars, 8-language aliases, and missing 4 venues.
        let blockedNames = [
            "恭王府博物馆", "恭王府", "恭王府博物館", "Prince Gong's Mansion", "Prince Kung's Palace Museum", "공왕부",
            "西安碑林博物馆", "西安碑林博物館", "Forest of Stone Steles", "시안 비림박물관",
            "成都博物馆", "成都博物館", "成博", "Chengdu Museum", "청두박물관",
            "上海博物馆东馆", "上海博物馆（东馆）", "上海博物馆(东馆)", "上海博物館東館", "Shanghai Museum (East)", "상하이박물관 동관",
            "故宮博物院", "故\u{200B}宫博物院", "Palace\u{200B} Museum", "Cité interdite", "자금성", "Запретный город",
            "Verbotene Stadt", "Ciudad Prohibida", "National Museum", "Mausoleum of Mao Zedong", "산시역사박물관",
        ]
        for alias in blockedNames {
            #expect(LioAffiliateLinkBuilder.build(baseURL: tripSearch, partner: .klook, venueNameZH: alias, config: config) == nil, "ZH \(alias)")
            #expect(LioAffiliateLinkBuilder.build(baseURL: tripSearch, partner: .klook, venueNameEN: alias, config: config) == nil, "EN \(alias)")
        }

        // URL-encoded zero-width chars, official hosts for the 4 added venues, shared-host east path, and 9x percent encoding fail-closed.
        let blockedURLStrings = [
            "https://www.klook.com/search/result/?query=%E6%95%85%E2%80%8B%E5%AE%AB",
            "https://www.trip.com/things-to-do/list?keyword=Palace%E2%80%8B%20Museum",
            "https://www.pgm.org.cn/",
            "https://www.beilin-museum.com/",
            "https://www.cdmuseum.com/zhinan/",
            "https://reservation.shanghaimuseum.net/",
            "https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-east",
            "https://www.klook.com/search/result/?query=Palace%25252525252525252520Museum",
        ]
        for raw in blockedURLStrings {
            let url = try #require(URL(string: raw))
            #expect(LioAffiliateLinkBuilder.build(baseURL: url, partner: .klook, config: config) == nil, "URL \(raw)")
        }

        // Legitimate non-official venues remain allowed (zero false positives).
        for allowed in ["National Museum of Korea", "Shanghai Museum (People's Square)", "Mutianyu Great Wall"] {
            #expect(LioAffiliateLinkBuilder.build(baseURL: tripSearch, partner: .klook, venueNameEN: allowed, config: config) != nil, "Allowed \(allowed)")
        }
    }

    @Test func travelWalletMoneyFormattingRespectsISO4217ZeroTwoAndThreeDecimalCurrencies() {
        #expect(LioWalletReceiptRecord.formatMoney(minor: 15000, currency: "JPY") == "JPY 15000")
        #expect(LioWalletReceiptRecord.formatMoney(minor: 50000, currency: "KRW") == "KRW 50000")
        #expect(LioWalletReceiptRecord.formatMoney(minor: 350000, currency: "VND") == "VND 350000")
        #expect(LioWalletReceiptRecord.formatMoney(minor: 1500, currency: "CLP") == "CLP 1500")
        #expect(LioWalletReceiptRecord.formatMoney(minor: 12500, currency: "KWD") == "KWD 12.500")
        #expect(LioWalletReceiptRecord.formatMoney(minor: 750, currency: "BHD") == "BHD 0.750")
        #expect(LioWalletReceiptRecord.formatMoney(minor: -1005, currency: "OMR") == "-OMR 1.005")
        #expect(LioWalletReceiptRecord.formatMoney(minor: 1990, currency: "USD") == "USD 19.90")
        // P2-4: 64-bit safe formatting (amounts whose whole unit exceeds Int32.max = 2_147_483_647).
        #expect(LioWalletReceiptRecord.formatMoney(minor: 500_000_000_025, currency: "USD") == "USD 5000000000.25")
        #expect(LioWalletReceiptRecord.formatMoney(minor: 5_000_000_000_125, currency: "KWD") == "KWD 5000000000.125")
        #expect(LioWalletReceiptRecord.formatMoney(minor: -500_000_000_005, currency: "USD") == "-USD 5000000000.05")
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

    @Test func taxRefundCalculatorParsesThousandsCommasAndRejectsMalformedInput() {
        #expect(LioTaxRefundCalculator.parseSpendCNY("1000") == 1000)
        #expect(LioTaxRefundCalculator.parseSpendCNY("1,000") == 1000)
        #expect(LioTaxRefundCalculator.parseSpendCNY("¥1,500.50") == Decimal(string: "1500.50")!)
        #expect(LioTaxRefundCalculator.parseSpendCNY("CNY 12,345.67") == Decimal(string: "12345.67")!)
        #expect(LioTaxRefundCalculator.parseSpendCNY("1，200元") == 1200)
        #expect(LioTaxRefundCalculator.parseSpendCNY("1,2") == nil)
        #expect(LioTaxRefundCalculator.parseSpendCNY("1,,000") == nil)
        #expect(LioTaxRefundCalculator.parseSpendCNY("-500") == nil)
        #expect(LioTaxRefundCalculator.parseSpendCNY("") == nil)
        #expect(LioTaxRefundCalculator.parseSpendCNY("abc") == nil)

        let parsed = LioTaxRefundCalculator.parseSpendCNY("¥1,500.50") ?? 0
        let calc = LioTaxRefundCalculator.calculate(spendCNY: parsed, mode: .standardAirport)
        #expect(calc.meetsMinimum)
        #expect(calc.grossRefundCNY == Decimal(string: "165.06")!)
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

    @Test func all30OfficialOnlyURLsAndRedirectWrapsBlockedWhileGenericHostsAndIndependentMuseumsStayUnblocked() throws {
        let config = LioAffiliateConfig(tripComAllianceID: "111", tripComSID: "222", klookAID: "333", travelpayoutsMarker: "444")
        let exclusiveRules = LioAttractionBookingRule.all.filter { $0.officialOnly || !$0.partnerLinks }
        #expect(exclusiveRules.count == 30)
        #expect(exclusiveRules.allSatisfy { $0.officialOnly && !$0.partnerLinks })

        // P0-2 / ADR-0018: Every single one of the 30 official-exclusive venues MUST be blocked by rule, URL-only, AND Trip.com/Klook redirect wraps.
        let samplePartnerLink = LioAttractionPartner.Link(partner: .tripCom, url: try #require(URL(string: "https://www.trip.com/things-to-do/list?keyword=sight")))
        for rule in exclusiveRules {
            #expect(
                LioAffiliateLinkBuilder.buildAttractionLink(for: rule, link: samplePartnerLink, config: config) == nil,
                "Rule-level officialOnly bypass for \(rule.id)"
            )
            let directURL = rule.officialChannel.url
            #expect(
                LioAffiliateLinkBuilder.build(baseURL: directURL, partner: .tripCom, config: config) == nil,
                "URL-only Trip.com bypass for \(rule.id): \(directURL.absoluteString)"
            )
            #expect(
                LioAffiliateLinkBuilder.build(baseURL: directURL, partner: .klook, config: config) == nil,
                "URL-only Klook bypass for \(rule.id): \(directURL.absoluteString)"
            )
            let encoded = try #require(
                directURL.absoluteString.addingPercentEncoding(withAllowedCharacters: .alphanumerics)
            )
            let tripWrap = try #require(URL(string: "https://www.trip.com/redirect?url=\(encoded)"))
            let klookWrap = try #require(URL(string: "https://www.klook.com/redirect?target=\(encoded)"))
            #expect(
                LioAffiliateLinkBuilder.build(baseURL: tripWrap, partner: .tripCom, config: config) == nil,
                "Trip.com redirect-wrap bypass for \(rule.id): \(tripWrap.absoluteString)"
            )
            #expect(
                LioAffiliateLinkBuilder.build(baseURL: klookWrap, partner: .klook, config: config) == nil,
                "Klook redirect-wrap bypass for \(rule.id): \(klookWrap.absoluteString)"
            )
        }

        // Explicitly confirm the 5 shared-host exclusive venues flagged in R1.
        let fiveSharedHostURLs = [
            "https://www.szmuseum.com/News/Index/OpenGuide",
            "https://www.hzzx.gov.cn/cshz/content/2025-11/20/content_9127903.htm",
            "https://www.xizang.gov.cn/zwgk/xxfb/gsgg_428/201902/t20190223_61151.html",
            "https://english.beijing.gov.cn/latest/news/202201/t20220106_2584077.html",
            "https://www.lijiang.cn/news/travel/article/180993.html",
        ]
        for raw in fiveSharedHostURLs {
            let u = try #require(URL(string: raw))
            #expect(LioAffiliateLinkBuilder.build(baseURL: u, partner: .tripCom, config: config) == nil, "Missed shared-host URL \(raw)")
        }

        // P0-3: Unrelated Guangzhou/Nanjing/news URLs on shared gov/media hosts MUST NOT be falsely blocked.
        let unrelatedSharedHostURLs = [
            "https://wglj.gz.gov.cn/xxgk/qt/rdjyzxta/zxta/content/post_9813546.html",
            "https://www.gz.gov.cn/zwgk/unrelated.html",
            "https://zschina.nanjing.gov.cn/lyzx/202604/t20260430_5833519.html",
            "https://www.xinhuanet.com/travel/2026/unrelated.htm",
            "https://www.xhby.net/content/unrelated.html",
            "https://hznews.hangzhou.com.cn/chengshi/unrelated.htm",
            "https://www.ctnews.com.cn/dongtai/unrelated.html",
            "https://cq.cnr.cn/news/unrelated.shtml",
            "https://m.tibetcti.com/unrelated",
            "https://wlt.xizang.gov.cn/unrelated.html",
            "https://www.cq.gov.cn/unrelated.html",
            "https://news.xmnn.cn/unrelated.html",
        ]
        for raw in unrelatedSharedHostURLs {
            let u = try #require(URL(string: raw))
            #expect(
                LioAffiliateLinkBuilder.build(baseURL: u, partner: .tripCom, config: config) != nil,
                "Unrelated shared-host URL falsely blocked: \(raw)"
            )
        }

        // P1-2: Independent museums NOT blocked by generic substring aliases, while exact names ARE blocked.
        let tripGeneric = try #require(URL(string: "https://www.trip.com/things-to-do/list?keyword=museum"))
        let independentMuseums: [(id: String, zh: String, en: String)] = [
            ("pl_su_suzhou_bowuguan_xi", "苏州博物馆西馆", "Suzhou Museum, West Branch"),
            ("pl_gz_guangdong_meishuguan", "广东美术馆（白鹅潭馆区）", "Guangdong Museum of Art (Bai'etan)"),
            ("pl_nj_nanjing_gushengwu", "南京古生物博物馆", "Nanjing Museum of Paleontology"),
        ]
        for m in independentMuseums {
            #expect(
                !LioAffiliateLinkBuilder.isOfficialOnlyVenue(id: m.id, nameZH: m.zh, nameEN: m.en),
                "Independent museum falsely marked official-only: \(m.id)"
            )
            #expect(
                LioAffiliateLinkBuilder.build(
                    baseURL: tripGeneric,
                    partner: .tripCom,
                    venueID: m.id,
                    venueNameZH: m.zh,
                    venueNameEN: m.en,
                    config: config
                ) != nil,
                "Independent museum partner link falsely blocked: \(m.id)"
            )
        }
        for exactPair in [("苏州博物馆", "Suzhou Museum"), ("广东省博物馆", "Guangdong Museum"), ("南京博物院", "Nanjing Museum")] {
            #expect(LioAffiliateLinkBuilder.isOfficialOnlyVenue(id: "custom", nameZH: exactPair.0, nameEN: ""))
            #expect(LioAffiliateLinkBuilder.isOfficialOnlyVenue(id: "custom", nameZH: "", nameEN: exactPair.1))
        }
    }
}
