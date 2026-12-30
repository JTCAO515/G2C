import XCTest
@testable import CJLioUser
import CJLioLiveActivity

final class LioProactive2Tests: XCTestCase {
    // MARK: - 1. 10 Scenarios, 8-Language Parity & Zero Compliance Violations

    func testAllTenScenariosHaveComplete8LanguageCopyAndAllowlistedDeepLinks() {
        XCTAssertEqual(LioProactive2ScenarioID.allCases.count, 10)
        let forbiddenTokens = [
            "翻墙", "梯子", "科学上网", "防火长城", "bypass gfw", "great firewall",
            "vpn", "data routing region", "anthropic", "TODO", "TBD"
        ]

        for scenario in LioProactive2ScenarioID.allCases {
            XCTAssertNotNil(LioProactive2DeepLink.validated(scenario.deepLinkURL), "Deep link must be allowlisted for \(scenario)")
            XCTAssertEqual(LioProactive2DeepLink.scenario(for: scenario.deepLinkURL), scenario)

            let title = LioProactive2Localization.title(for: scenario)
            let body = LioProactive2Localization.body(for: scenario)
            let cta = LioProactive2Localization.primaryCTA(for: scenario)

            for bundle in [title, body, cta] {
                for language in LioLanguage.allCases {
                    let rendered = bundle.text(language)
                    XCTAssertFalse(rendered.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    let lowered = rendered.lowercased()
                    for bad in forbiddenTokens {
                        XCTAssertFalse(lowered.contains(bad), "Forbidden token '\(bad)' in \(scenario) (\(language.rawValue))")
                    }
                }
                // Non-English/Chinese languages must not copy English verbatim
                XCTAssertNotEqual(bundle.de, bundle.en, "German must not copy English for \(scenario)")
                XCTAssertNotEqual(bundle.fr, bundle.en, "French must not copy English for \(scenario)")
                XCTAssertNotEqual(bundle.ja, bundle.en, "Japanese must not copy English for \(scenario)")
            }
        }

        // Apple Review 4.5.4: S04 defaults strictly to .inApp
        XCTAssertEqual(LioProactive2ScenarioID.s04CheckoutEveLuggage.defaultLevel, .inApp)
    }

    func testDeepLinkAllowlistRejectsQueryParametersFragmentsAndUnknownHosts() {
        let rejected = [
            "https://evil.example/proactive/late-hotel-card",
            "go2china://proactive/late-hotel-card?room=808",
            "go2china://proactive/late-hotel-card#section",
            "go2china://user:pass@proactive/late-hotel-card",
            "go2china://proactive:443/late-hotel-card",
            "go2china://proactive/unregistered-route"
        ]
        for raw in rejected {
            let url = URL(string: raw)!
            XCTAssertNil(LioProactive2DeepLink.validated(url), "Must reject \(raw)")
        }
    }

    // MARK: - 2. 5-Color HSR Dynamic Island Contract (v1 Backward Compat, Zero PII, WCAG AA)

    func testHSRLiveActivityV1BackwardCompatibleDecodingAndV2FiveColorParsing() throws {
        let v1JSON = """
        {
          "kind": "transit_countdown",
          "primaryTitle": "G12 · Gate closes -5m",
          "secondarySubtitle": "Gate 14B",
          "transitCode": "G12",
          "progress": 0.4,
          "countdownTargetEpoch": 1798765500,
          "countdownLabel": "40m",
          "remainingStayDays": 0,
          "isStayOverdue": false,
          "overdueDays": 0,
          "languageCode": "de-DE",
          "deepLinkPath": "go2china://live-activity/transit",
          "updatedAtEpoch": 1798763100
        }
        """.data(using: .utf8)!

        let v1 = try JSONDecoder().decode(LioProactive2HSRLiveActivityState.self, from: v1JSON)
        XCTAssertEqual(v1.transitCode, "G12")
        XCTAssertNil(v1.platformColor)
        XCTAssertNil(v1.gateCode)
        XCTAssertFalse(v1.manualLaneHint)
        XCTAssertNil(v1.proactiveRouteKey)
        XCTAssertEqual(v1.languageCode, "de")

        // P2-7: Missing mandatory kind or primaryTitle throws DecodingError
        let malformedJSON = #"{"transitCode":"G12"}"#.data(using: .utf8)!
        XCTAssertThrowsError(try JSONDecoder().decode(LioProactive2HSRLiveActivityState.self, from: malformedJSON))

        let v2JSON = """
        {
          "kind": "transit_countdown",
          "primaryTitle": "G12 · Gate closes -5m",
          "secondarySubtitle": "Gate 14B · Green platform marker",
          "transitCode": "G12",
          "progress": 0.5,
          "countdownTargetEpoch": 1798765500,
          "countdownLabel": "25m",
          "remainingStayDays": 0,
          "isStayOverdue": false,
          "overdueDays": 0,
          "languageCode": "en",
          "deepLinkPath": "go2china://live-activity/transit",
          "updatedAtEpoch": 1798763100,
          "platformColor": "green",
          "gateCode": "14B",
          "manualLaneHint": true,
          "proactiveRouteKey": "hsr_boarding"
        }
        """.data(using: .utf8)!

        let v2 = try JSONDecoder().decode(LioProactive2HSRLiveActivityState.self, from: v2JSON)
        XCTAssertEqual(v2.platformColor, .green)
        XCTAssertEqual(v2.gateCode, "14B")
        XCTAssertTrue(v2.manualLaneHint)
        XCTAssertEqual(v2.proactiveRouteKey, .hsrBoarding)

        let reencoded = try JSONEncoder().encode(v2)
        let roundTripped = try JSONDecoder().decode(LioProactive2HSRLiveActivityState.self, from: reencoded)
        XCTAssertEqual(roundTripped, v2)
    }

    func testHSRLiveActivityStripsPIIAndRejectsInvalidGateCodesAndMeetsWCAGAA() throws {
        let piiJSON = """
        {
          "kind": "transit_countdown",
          "primaryTitle": "Passport E12345678 · Room 1208",
          "secondarySubtitle": "Phone +86 13800138000",
          "transitCode": "G12",
          "progress": 0.5,
          "countdownLabel": "40m",
          "languageCode": "en",
          "deepLinkPath": "go2china://live-activity/transit?passport=E12345678",
          "updatedAtEpoch": 1798763100,
          "platformColor": "rainbow",
          "gateCode": "Room 808",
          "manualLaneHint": true
        }
        """.data(using: .utf8)!

        let sanitized = try JSONDecoder().decode(LioProactive2HSRLiveActivityState.self, from: piiJSON)
        XCTAssertFalse(sanitized.primaryTitle.contains("E12345678"))
        XCTAssertFalse(sanitized.primaryTitle.contains("1208"))
        XCTAssertNil(sanitized.secondarySubtitle)
        XCTAssertNil(sanitized.platformColor)
        XCTAssertNil(sanitized.gateCode)
        XCTAssertEqual(sanitized.deepLinkPath, "go2china://live-activity/transit")

        // All 5 China HSR platform colors must satisfy WCAG AA (>= 4.5:1)
        for color in LioRailPlatformMarkerColor.allCases {
            let palette = LioProactive2PlatformBadgePalette.palette(for: color)
            XCTAssertGreaterThanOrEqual(palette.contrastRatio, 4.5, "WCAG AA contrast failed for \(color.rawValue)")
        }
    }

    // MARK: - 3. AlarmKit 15m Beijing Clock Math & iOS 17-25 Fallback

    func testAlarm15mPalaceMuseumBeijingClockAndFallbackBackends() {
        let palace = LioProactive2OfficialVenueCatalog.venue(id: "beijing.palace-museum")!
        XCTAssertTrue(palace.officialOnly)
        XCTAssertFalse(palace.partnerLinks)
        XCTAssertEqual(palace.officialURL.absoluteString, "https://ticket.dpm.org.cn/")

        // Visit 2027-01-10 -> releases 2027-01-03 20:00 CST -> T-15m fires at 19:45 CST (11:45 UTC / 06:45 EST)
        let now = LioBeijingAlarmClock.date(year: 2027, month: 1, day: 2, hour: 12, minute: 0)!
        let nycTZ = TimeZone(identifier: "America/New_York")!
        let plan = LioProactive2Alarm15mAdapter.planOfficialVenueTicketDrop15m(
            venue: palace,
            visitYear: 2027,
            visitMonth: 1,
            visitDay: 10,
            now: now,
            deviceTimeZone: nycTZ,
            capability: .alarmKitAuthorized
        )
        XCTAssertNotNil(plan)
        XCTAssertEqual(plan?.backend, .alarmKitSilenceBypass)
        XCTAssertEqual(plan?.leadMinutes, 15)
        XCTAssertEqual(plan?.beijingFireClock, "19:45")
        XCTAssertEqual(plan?.localFireClock, "06:45")
        XCTAssertTrue(plan?.zeroCommissionAttested == true)

        // Legacy iOS 17-25 or denied AlarmKit degrades cleanly to Time-Sensitive notification
        let fallback = LioProactive2Alarm15mAdapter.planOfficialVenueTicketDrop15m(
            venue: palace,
            visitYear: 2027,
            visitMonth: 1,
            visitDay: 10,
            now: now,
            deviceTimeZone: nycTZ,
            capability: .legacyOSBelow26
        )
        XCTAssertEqual(fallback?.backend, .timeSensitiveNotificationFallback)

        // All flagship venues in catalog enforce ADR-0018 partner_links == false
        for venue in LioProactive2OfficialVenueCatalog.flagshipVenues {
            XCTAssertFalse(venue.partnerLinks, "ADR-0018 violation on \(venue.id)")
            XCTAssertEqual(venue.officialURL.scheme, "https")
        }

        // S09 T-12h quiet shift: 10:00 departure -> T-12h is 22:00 prev night -> shifts to 20:30 CST
        let dep = LioBeijingAlarmClock.date(year: 2027, month: 1, day: 12, hour: 10, minute: 0)!
        let taxPlan = LioProactive2Alarm15mAdapter.planTaxRefundCheck12h(
            departureDate: dep,
            now: now,
            deviceTimeZone: LioBeijingAlarmClock.timeZone,
            capability: .alarmKitAuthorized
        )
        XCTAssertEqual(taxPlan?.beijingFireClock, "20:30")

        // S05 240h T-6h uses AlarmKit silence bypass; T-24h uses Time-Sensitive notification
        let exitDeadline = LioBeijingAlarmClock.date(year: 2027, month: 1, day: 9, hour: 23, minute: 59)!
        let t24 = LioProactive2Alarm15mAdapter.planTransit240hExit(
            exitDeadline: exitDeadline, hoursBefore: 24, now: now, capability: .alarmKitAuthorized
        )
        let t6 = LioProactive2Alarm15mAdapter.planTransit240hExit(
            exitDeadline: exitDeadline, hoursBefore: 6, now: now, capability: .alarmKitAuthorized
        )
        XCTAssertEqual(t24?.backend, .timeSensitiveNotificationFallback)
        XCTAssertEqual(t6?.backend, .alarmKitSilenceBypass)

        // P1-6: Runtime capability detection checks NSAlarmKitUsageDescription and degrades cleanly
        XCTAssertEqual(
            LioProactive2Alarm15mAdapter.detectRuntimeCapability(infoDictionary: [:]),
            .missingUsageDescription
        )
        XCTAssertEqual(
            LioProactive2Alarm15mAdapter.selectBackend(
                for: LioProactive2Alarm15mAdapter.detectRuntimeCapability(infoDictionary: [:])
            ),
            .timeSensitiveNotificationFallback
        )
    }

    // MARK: - 4. 1.8s Captive-Portal Auto-Offline Survival Coordinator

    @MainActor
    func testCaptivePortal1800msAutoOfflineAndBackoffGuard() async {
        let coord = LioProactive2OfflineCaptiveCoordinator()
        XCTAssertFalse(coord.usesOfflineSurvival)

        let t0 = Date(timeIntervalSince1970: 1_798_760_000)
        // Airport 302 captive redirect -> immediately switches to Offline Survival Mode
        let state = await coord.runAutomaticProbeIfAllowed(
            at: t0,
            probe: { .redirect(statusCode: 302, location: "http://wifi.airport.local/login") }
        )
        XCTAssertEqual(state, .captiveOrDegraded(.captiveRedirect))
        XCTAssertTrue(coord.usesOfflineSurvival)
        XCTAssertEqual(coord.probeCount, 1)

        // Within 5s backoff window -> automatic probe is skipped (no retry storm)
        _ = await coord.runAutomaticProbeIfAllowed(
            at: t0.addingTimeInterval(2),
            probe: { .healthy(statusCode: 200, latencySeconds: 0.1) }
        )
        XCTAssertEqual(coord.probeCount, 1)

        // After 5s backoff -> healthy probe restores online state
        let recovered = await coord.runAutomaticProbeIfAllowed(
            at: t0.addingTimeInterval(6),
            probe: { .healthy(statusCode: 200, latencySeconds: 0.2) }
        )
        XCTAssertEqual(recovered, .online)
        XCTAssertFalse(coord.usesOfflineSurvival)
        XCTAssertEqual(coord.probeCount, 2)

        // P1-6: If OS path drops to `.offline` mid-probe, stale healthy probe result must NOT overwrite `.offline`
        let staleResult = await coord.runAutomaticProbeIfAllowed(
            at: t0.addingTimeInterval(10),
            force: true,
            probe: {
                await MainActor.run {
                    coord.handleSystemPathChange(satisfied: false, at: t0.addingTimeInterval(10.1))
                }
                return .healthy(statusCode: 200, latencySeconds: 0.1)
            }
        )
        XCTAssertEqual(staleResult, .offline)
        XCTAssertTrue(coord.usesOfflineSurvival)
    }

    // MARK: - 5. Store: Fail-Closed Defaults, Quiet Hours, Caps, 72h Cooldown, Mute & Sign-Out Purge

    @MainActor
    func testStoreFailClosedQuietHoursCapsMuteAndFourStepSignOutPurge() {
        let store = LioProactive2Store(language: .german)
        // Fail-closed by default
        XCTAssertFalse(store.preferences.featureEnabled)
        XCTAssertFalse(store.preferences.remotePushEnabled)
        XCTAssertFalse(store.canDeliverPush(for: .s01FlightDelayMidnight, at: .now))

        // Build all 10 cards offline with zero concrete PII leakage and verify S06 lock-screen state in all 8 languages
        store.refreshCards()
        XCTAssertEqual(store.cards.count, 10)
        let concretePIICategories: Set<LioLiveActivityPrivacyGuard.PIICategory> = [
            .nationalID, .paymentCard, .phoneNumber, .hotelRoom, .confirmationCode, .emailAddress, .allergyOrMedical
        ]
        for card in store.cards {
            XCTAssertTrue(card.offlineReady)
            let titleHits = Set(LioLiveActivityPrivacyGuard.matchedCategories(in: card.title)).intersection(concretePIICategories)
            let bodyHits = Set(LioLiveActivityPrivacyGuard.matchedCategories(in: card.body)).intersection(concretePIICategories)
            XCTAssertTrue(titleHits.isEmpty, "Unexpected concrete PII in \(card.scenario) title: \(titleHits)")
            XCTAssertTrue(bodyHits.isEmpty, "Unexpected concrete PII in \(card.scenario) body: \(bodyHits)")
        }

        // Verify S06 Lock Screen Live Activity state & ALL 10 cards' checklistItems/tripDiffPreview
        // localize cleanly across all 8 languages with ZERO English fallback (P1-5)
        let enStore = LioProactive2Store(language: .english)
        let enCards = Dictionary(uniqueKeysWithValues: LioProactive2ScenarioID.allCases.map { ($0, enStore.buildCard(for: $0)) })
        for lang in LioLanguage.allCases {
            let langStore = LioProactive2Store(language: lang)
            let s06 = langStore.buildCard(for: .s06HSRBoardingT45, hsrTrainCode: "G12", hsrGateCode: "14B", hsrPlatformColor: .green)
            guard let hsr = s06.hsrState else {
                XCTFail("Missing hsrState for \(lang.rawValue)")
                continue
            }
            XCTAssertNotNil(hsr.secondarySubtitle, "Lock-screen subtitle must not be stripped in \(lang.rawValue)")
            XCTAssertTrue(LioLiveActivityPrivacyGuard.matchedCategories(in: hsr.primaryTitle).isEmpty)
            XCTAssertTrue(LioLiveActivityPrivacyGuard.matchedCategories(in: hsr.secondarySubtitle ?? "").isEmpty)
            XCTAssertEqual(hsr.languageCode, lang.wireCode)

            if lang != .english {
                XCTAssertNotEqual(hsr.primaryTitle, enCards[.s06HSRBoardingT45]?.hsrState?.primaryTitle)
                XCTAssertNotEqual(hsr.secondarySubtitle, enCards[.s06HSRBoardingT45]?.hsrState?.secondarySubtitle)
                for sid in [LioProactive2ScenarioID.s04CheckoutEveLuggage, .s05Transit240hExit, .s09DepartureTaxRefund12h, .s10LandingFirstHour] {
                    let localized = langStore.buildCard(for: sid)
                    XCTAssertEqual(localized.checklistItems.count, enCards[sid]?.checklistItems.count)
                    XCTAssertNotEqual(localized.checklistItems, enCards[sid]?.checklistItems, "Checklist fell back to English for \(sid) in \(lang.rawValue)")
                }
                let s02 = langStore.buildCard(for: .s02WeatherIndoorSwap)
                XCTAssertNotEqual(s02.tripDiffPreview?.originalStopTitle, enCards[.s02WeatherIndoorSwap]?.tripDiffPreview?.originalStopTitle)
                XCTAssertNotEqual(s02.tripDiffPreview?.proposedStopTitle, enCards[.s02WeatherIndoorSwap]?.tripDiffPreview?.proposedStopTitle)
            }
        }

        // Enable feature & test remotePushEnabled, P3 daily cap = 1, and cross-midnight 60m rolling window (P1-6)
        store.preferences.featureEnabled = true
        store.preferences.remotePushEnabled = false
        let noon = LioBeijingAlarmClock.date(year: 2027, month: 1, day: 6, hour: 12, minute: 0)!
        XCTAssertFalse(store.canDeliverPush(for: .s01FlightDelayMidnight, at: noon))

        store.preferences.remotePushEnabled = true
        store.preferences.scenarioLevels[.s04CheckoutEveLuggage] = .inAppAndNotify
        XCTAssertTrue(store.canDeliverPush(for: .s04CheckoutEveLuggage, at: noon))
        store.recordDispatched(scenario: .s04CheckoutEveLuggage, at: noon)
        // P3 daily cap = 1 blocks 2nd P3 push even 3 hours later
        XCTAssertFalse(store.canDeliverPush(for: .s04CheckoutEveLuggage, at: noon.addingTimeInterval(3 * 3600)))

        // Cross-midnight 60m rolling cap: P2 at 23:45 blocks next P2 at 00:15 next day (even if quiet hours disabled)
        let crossStore = LioProactive2Store(language: .english)
        crossStore.preferences.featureEnabled = true
        crossStore.preferences.remotePushEnabled = true
        crossStore.preferences.quietStartMinute = 0
        crossStore.preferences.quietEndMinute = 0
        let t2345 = LioBeijingAlarmClock.date(year: 2027, month: 1, day: 6, hour: 23, minute: 45)!
        let t0015 = LioBeijingAlarmClock.date(year: 2027, month: 1, day: 7, hour: 0, minute: 15)!
        crossStore.recordDispatched(scenario: .s02WeatherIndoorSwap, at: t2345)
        XCTAssertFalse(crossStore.canDeliverPush(for: .s08VenueClosureConflict48h, at: t0015))

        let night = LioBeijingAlarmClock.date(year: 2027, month: 1, day: 5, hour: 23, minute: 0)!
        XCTAssertTrue(store.isInQuietHours(at: night))
        XCTAssertTrue(store.canDeliverPush(for: .s01FlightDelayMidnight, at: night)) // P1 bypasses quiet
        XCTAssertFalse(store.canDeliverPush(for: .s02WeatherIndoorSwap, at: night))  // P2 blocked in quiet

        // 2 consecutive dismisses on P2 -> 72h cooldown + downgrade suggestion
        store.dismissCard(.s02WeatherIndoorSwap, at: noon)
        store.dismissCard(.s02WeatherIndoorSwap, at: noon.addingTimeInterval(60))
        XCTAssertFalse(store.canDeliverPush(for: .s02WeatherIndoorSwap, at: noon.addingTimeInterval(3600)))

        // One-tap mute returns X-Lio-Muted-Reminders wire token AND cancels S03/S05/S09 alarms accurately (P1-6)
        let s03Plan = LioProactive2Alarm15mAdapter.planOfficialVenueTicketDrop15m(
            venue: LioProactive2OfficialVenueCatalog.flagshipVenues[0],
            visitYear: 2027, visitMonth: 1, visitDay: 10,
            now: LioBeijingAlarmClock.date(year: 2027, month: 1, day: 2, hour: 12, minute: 0)!,
            capability: .alarmKitAuthorized
        )!
        let s05Plan = LioProactive2Alarm15mAdapter.planTransit240hExit(
            exitDeadline: LioBeijingAlarmClock.date(year: 2027, month: 1, day: 9, hour: 23, minute: 59)!,
            hoursBefore: 6,
            now: LioBeijingAlarmClock.date(year: 2027, month: 1, day: 2, hour: 12, minute: 0)!,
            capability: .alarmKitAuthorized
        )!
        let s09Plan = LioProactive2Alarm15mAdapter.planTaxRefundCheck12h(
            departureDate: LioBeijingAlarmClock.date(year: 2027, month: 1, day: 12, hour: 10, minute: 0)!,
            now: LioBeijingAlarmClock.date(year: 2027, month: 1, day: 2, hour: 12, minute: 0)!,
            capability: .alarmKitAuthorized
        )!
        store.trackScheduledAlarm(s03Plan)
        store.trackScheduledAlarm(s05Plan)
        store.trackScheduledAlarm(s09Plan)
        XCTAssertEqual(store.scheduledAlarmIDs.count, 3)

        _ = store.muteKind(.s03TicketDropAlarm15m)
        XCTAssertFalse(store.scheduledAlarmIDs.contains(s03Plan.alarmID))
        _ = store.muteKind(.s05Transit240hExit)
        XCTAssertFalse(store.scheduledAlarmIDs.contains(s05Plan.alarmID))
        _ = store.muteKind(.s09DepartureTaxRefund12h)
        XCTAssertFalse(store.scheduledAlarmIDs.contains(s09Plan.alarmID))
        XCTAssertTrue(store.scheduledAlarmIDs.isEmpty)

        let header = store.muteKind(.s08VenueClosureConflict48h)
        XCTAssertTrue(header.contains("venue_conflict_48h"))
        XCTAssertEqual(store.preferences.level(for: .s08VenueClosureConflict48h), .off)

        // Four-step atomic sign-out purge wipes tokens, alarms, cards, cooldowns & resets preferences
        store.registerPushTokenID("pt_a1b2c3d4e5f6a7b8c9d0e1f2")
        store.trackScheduledAlarm(s03Plan)
        store.handleSignOut()
        XCTAssertTrue(store.registeredPushTokenIDs.isEmpty)
        XCTAssertTrue(store.scheduledAlarmIDs.isEmpty)
        XCTAssertTrue(store.cards.isEmpty)
        XCTAssertFalse(store.preferences.featureEnabled)
        XCTAssertEqual(store.signOutPurgeCount, 1)
    }
}
