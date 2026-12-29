import Foundation
import Testing
@testable import CJLioUser

/// Comprehensive unit & R1 remediation gate tests for `#B01 Transit Flash` (Build 112-A).
struct LioTransitFlashTests {
    private static var transitFlashDir: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // CJLioUserTests
            .deletingLastPathComponent() // Tests
            .deletingLastPathComponent() // CJShell
            .appendingPathComponent("Sources/CJLioUser/TransitFlash")
    }

    private static var fixedReferenceDate: Date {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(identifier: "Asia/Shanghai")!
        return cal.date(from: DateComponents(year: 2026, month: 12, day: 29, hour: 12, minute: 0))!
    }

    private static func containsHan(_ text: String) -> Bool {
        text.unicodeScalars.contains { (0x4E00...0x9FFF).contains($0.value) }
    }

    private static func containsLatin(_ text: String) -> Bool {
        text.unicodeScalars.contains { (0x41...0x5A).contains($0.value) || (0x61...0x7A).contains($0.value) }
    }

    private static func containsKanaHangulOrCyrillic(_ text: String) -> Bool {
        text.unicodeScalars.contains { s in
            (0x3040...0x30FF).contains(s.value)
                || (0xAC00...0xD7AF).contains(s.value)
                || (0x0400...0x052F).contains(s.value)
        }
    }

    // MARK: - 1. Exact Turnback Formula, Integer Ceiling, CAN T2/T3 & 6-Hub Coverage

    @Test func exactTurnbackFormulaIntegerCeilingAndCanT2T3GroundTruth() {
        // [P2] Exact integer ceiling avoids IEEE-754 float drift: 180 * 1.35 == 243 (not 244)
        #expect(LioTransitFlashEngine.ceilCongestedTransferMinutes(38) == 52)
        #expect(LioTransitFlashEngine.ceilCongestedTransferMinutes(180) == 243)
        #expect(LioTransitFlashEngine.ceilCongestedTransferMinutes(20) == 27)

        // [P0-2] Guangzhou Baiyun active terminals are T2 & T3 only (old T1 closed)
        #expect(LioTransitFlashHub.can.terminals == ["T2", "T3"])
        #expect(!LioTransitFlashHub.can.terminals.contains("T1"))
        #expect(LioTransitFlashHub.can.pureChineseDriverMain(terminal: "T3") == "广州白云国际机场3号航站楼（国际出发）")
        #expect(LioTransitFlashHub.can.luggageSpots().map(\.terminal) == ["T2", "T3"])

        // PVG 08:00 -> 18:00 (10h, US passport), liveTransfer=38m -> ceil(38*1.35)=52m, buffer=150m, luggage=20m => 222m deduction
        // latestTurnback = 18:00 - 222m = 14:18; alert = 13:48; earliestCity = 08:00 + 45 + 38 = 09:23 -> net = 295m (4.5h)
        let eval = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(
                hub: .pvg,
                terminal: "T2",
                nationalityCode: "US",
                arrivalMinutesOfDay: 8 * 60,
                nextDepartureMinutesOfDay: 18 * 60,
                arrivalDelayMinutes: 0,
                liveTransferMinutes: 38,
                bagsCheckedThrough: true,
                usesLuggageStorage: true,
                isRoundtripACnA: false
            ),
            referenceDate: Self.fixedReferenceDate
        )
        #expect(eval.canEnterCity)
        #expect(eval.turnbackFeasible)
        #expect(eval.freeL0Tool)
        #expect(eval.intlCheckinSecurityBufferMinutes == 150)
        #expect(eval.bufferedReturnTransferMinutes == 52)
        #expect(eval.luggagePickupMinutes == 20)
        #expect(eval.totalReturnDeductionMinutes == 222)
        #expect(eval.latestTurnbackClock == "14:18")
        #expect(eval.turnbackAlertClock == "13:48")
        #expect(eval.earliestCityArrivalClock == "09:23")
        #expect(eval.netCityWindowMinutes == 295)
        #expect(eval.recommendedRoute?.tier == .medium4h30)

        // [P0-1] Zero fictitious layover_pass_digital SKU
        #expect(!eval.unbundledItems.contains { $0.id == "layover_pass_digital" })
    }

    @Test func allSixHubsHaveLuggageSpotsThreeExpressMicroRoutesAndAirsideFallbacks() {
        #expect(LioTransitFlashHub.allCases.map(\.rawValue) == ["PVG", "PKX", "PEK", "CAN", "TFU", "HKG"])
        for hub in LioTransitFlashHub.allCases {
            #expect(!hub.luggageSpots().isEmpty, "\(hub.rawValue) missing luggage spots")
            let routes = hub.microRoutes()
            #expect(routes.map(\.tier) == [.short2h30, .medium4h30, .long7h])
            #expect(routes.allSatisfy { $0.maxRadiusFromExpressMinutes <= 15 })
            #expect(hub.airsideOptions().count == 3)
        }
    }

    // MARK: - 2. Fail-Closed Redlines (24h, Nationality, HKG SAR, A->CN->A, <3.5h, Infeasible & Negative Day)

    @Test func failClosedEnforcedOn24hNationalityHkgBoundaryDelayRoundtripAndInfeasibleClocks() {
        // [P0-3] >24h layover fails closed
        let over24h = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(
                hub: .pvg,
                nationalityCode: "US",
                arrivalMinutesOfDay: 8 * 60,
                nextDepartureMinutesOfDay: 14 * 60,
                extraLayoverDays: 1 // 30h total
            ),
            referenceDate: Self.fixedReferenceDate
        )
        #expect(!over24h.canEnterCity)
        #expect(over24h.blockReasons.contains(.layoverExceeds24h))
        #expect(!over24h.canPinLiveActivity)

        // [P0-3] Uncovered / OTHER / missing nationality fails closed on Mainland hubs
        for nat in ["", "OTHER", "IN"] {
            let blocked = LioTransitFlashEngine.evaluate(
                LioTransitFlashInput(
                    hub: .pek,
                    nationalityCode: nat,
                    arrivalMinutesOfDay: 7 * 60,
                    nextDepartureMinutesOfDay: 20 * 60
                ),
                referenceDate: Self.fixedReferenceDate
            )
            #expect(!blocked.canEnterCity, "Expected fail-closed for nationality=\(nat)")
            #expect(
                blocked.blockReasons.contains(.nationalityNotVerified)
                    || blocked.blockReasons.contains(.visaNotEligible)
            )
        }

        // [P0-3] HKG uses independent HKSAR rules (not Mainland 240h transit / A->CN->A gate)
        let hkgIndependent = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(
                hub: .hkg,
                nationalityCode: "OTHER",
                arrivalMinutesOfDay: 8 * 60,
                nextDepartureMinutesOfDay: 19 * 60,
                isRoundtripACnA: true
            ),
            referenceDate: Self.fixedReferenceDate
        )
        #expect(hkgIndependent.canEnterCity)
        #expect(hkgIndependent.usesHKGSARRules)

        // [P1-1] Negative day offset formats (-1d); short infeasible layover yields nil turnback clock
        #expect(LioTransitFlashEngine.formatClock(-42) == "23:18 (-1d)")
        let infeasibleShort = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(
                hub: .pvg,
                nationalityCode: "US",
                arrivalMinutesOfDay: 30, // 00:30
                nextDepartureMinutesOfDay: 180 // 03:00 (150m < 222m deduction)
            ),
            referenceDate: Self.fixedReferenceDate
        )
        #expect(!infeasibleShort.canEnterCity)
        #expect(!infeasibleShort.turnbackFeasible)
        #expect(infeasibleShort.latestTurnbackClock == nil)
        #expect(infeasibleShort.turnbackAlertClock == nil)
        #expect(!infeasibleShort.canPinLiveActivity)
        #expect(infeasibleShort.liveActivitySnapshot(language: .english, now: Self.fixedReferenceDate) == nil)

        // [P1-4] Unified cross-platform clamping bounds (0...480 delay, 15...150 transfer)
        let clampedInput = LioTransitFlashInput(
            hub: .pvg,
            arrivalDelayMinutes: 900,
            liveTransferMinutes: 5
        )
        #expect(clampedInput.arrivalDelayMinutes == 480)
        #expect(clampedInput.liveTransferMinutes == 15)
        let clampedHigh = LioTransitFlashInput(hub: .pvg, liveTransferMinutes: 240)
        #expect(clampedHigh.liveTransferMinutes == 150)

        // HKG 209m vs 210m floor boundary
        let at209 = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(
                hub: .hkg,
                arrivalMinutesOfDay: 8 * 60,
                nextDepartureMinutesOfDay: 8 * 60 + 490
            ),
            referenceDate: Self.fixedReferenceDate
        )
        #expect(at209.netCityWindowMinutes == 209)
        #expect(!at209.canEnterCity)
        #expect(at209.blockReasons.contains(.netWindowBelow3h30))
        #expect(at209.recommendedRoute == nil)

        let at210 = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(
                hub: .hkg,
                arrivalMinutesOfDay: 8 * 60,
                nextDepartureMinutesOfDay: 8 * 60 + 491
            ),
            referenceDate: Self.fixedReferenceDate
        )
        #expect(at210.netCityWindowMinutes == 210)
        #expect(at210.canEnterCity)
        #expect(at210.recommendedRoute?.tier == .short2h30)

        // Arrival delay automatically compresses net window below 210m -> fail-closed
        let delayed = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(
                hub: .pvg,
                nationalityCode: "US",
                arrivalMinutesOfDay: 8 * 60,
                nextDepartureMinutesOfDay: 18 * 60,
                arrivalDelayMinutes: 100
            ),
            referenceDate: Self.fixedReferenceDate
        )
        #expect(delayed.netCityWindowMinutes == 195)
        #expect(!delayed.canEnterCity)
        #expect(delayed.recommendedRoute == nil)

        // A -> CN -> A roundtrip fails closed on Mainland hubs
        let roundtrip = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(
                hub: .can,
                terminal: "T3",
                nationalityCode: "US",
                arrivalMinutesOfDay: 7 * 60,
                nextDepartureMinutesOfDay: 21 * 60,
                isRoundtripACnA: true
            ),
            referenceDate: Self.fixedReferenceDate
        )
        #expect(!roundtrip.canEnterCity)
        #expect(roundtrip.blockReasons.contains(.roundtripACnA))
        #expect(roundtrip.recommendedRoute == nil)

        // Cross-midnight layover rolls cleanly to (+1d)
        let overnight = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(
                hub: .tfu,
                nationalityCode: "US",
                arrivalMinutesOfDay: 22 * 60,
                nextDepartureMinutesOfDay: 11 * 60
            ),
            referenceDate: Self.fixedReferenceDate
        )
        #expect(overnight.canEnterCity)
        #expect(overnight.latestTurnbackClock?.contains("(+1d)") == true)
    }

    // MARK: - 3. Pure Simplified Chinese BrightFace & Zero Double Greeting

    @Test func driverCardBrightFaceIsStrictlyPureSimplifiedChineseWithZeroDoubleGreeting() {
        for hub in LioTransitFlashHub.allCases {
            for term in hub.terminals {
                let eval = LioTransitFlashEngine.evaluate(
                    LioTransitFlashInput(
                        hub: hub,
                        terminal: term,
                        nationalityCode: "US",
                        arrivalMinutesOfDay: 8 * 60,
                        nextDepartureMinutesOfDay: 19 * 60
                    ),
                    referenceDate: Self.fixedReferenceDate
                )
                for language in LioLanguage.allCases {
                    let card = eval.driverShowCardContent(language: language)
                    #expect(card.presentation == .driver)
                    #expect(card.leadZH == nil, "leadZH must be nil to prevent double greeting")
                    let brightLines = [
                        card.brightFace.greeting,
                        card.leadZH,
                        card.brightFace.main,
                        card.noteZH,
                        card.brightFaceClosing,
                    ].compactMap { $0 } + card.detailsZH
                    let joined = brightLines.joined(separator: "\n")
                    #expect(Self.containsHan(joined), "\(hub.rawValue) \(term) missing Han")
                    #expect(!Self.containsLatin(joined), "Latin leaked onto BrightFace for \(hub.rawValue) \(term): \(joined)")
                    #expect(!Self.containsKanaHangulOrCyrillic(joined), "Non-Chinese leaked onto BrightFace: \(joined)")

                    let greetingCount = joined.components(separatedBy: "您好").count - 1
                    let closingCount = joined.components(separatedBy: "谢谢").count - 1
                    #expect(greetingCount == 1, "\(hub.rawValue) \(term) double greeting: \(joined)")
                    #expect(closingCount == 1, "\(hub.rawValue) \(term) double closing: \(joined)")
                }
            }
        }
    }

    // MARK: - 4. [P0-1] App Store eSIM Gate & [P0-4] Real Turnback Countdown + Zero-PII Live Activity

    @Test func appStoreEsimGateAndRealTurnbackCountdownAndFailClosedLiveActivityHold() {
        // [P0-1] App Store Release with showsESIMItem: false hides eSIM row and NEVER emits layover_pass_digital
        let evalNoEsim = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(hub: .pkx, nationalityCode: "US", arrivalMinutesOfDay: 8 * 60, nextDepartureMinutesOfDay: 19 * 60),
            referenceDate: Self.fixedReferenceDate,
            showsESIMItem: false
        )
        #expect(evalNoEsim.separateSellersOnly)
        #expect(evalNoEsim.combinedPackagePriceProhibited)
        #expect(evalNoEsim.unbundledItems.allSatisfy { !$0.isBundled })
        #expect(!evalNoEsim.unbundledItems.contains { $0.id == "layover_pass_digital" })
        #expect(!evalNoEsim.unbundledItems.contains { $0.id == "esim_24h_short" })
        #expect(Set(evalNoEsim.unbundledItems.map(\.sellerName)).count == evalNoEsim.unbundledItems.count)

        let evalWithEsim = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(hub: .pkx, nationalityCode: "US", arrivalMinutesOfDay: 8 * 60, nextDepartureMinutesOfDay: 19 * 60),
            referenceDate: Self.fixedReferenceDate,
            showsESIMItem: true
        )
        #expect(evalWithEsim.unbundledItems.contains { $0.id == "esim_24h_short" })

        // [P0-4] Real remaining minutes until turnback (NOT total netCityWindowMinutes!)
        // PVG 08:00 -> 18:00 -> latestTurnback = 14:18 (858m).
        // At 12:00 (720m), remaining = 138m (NOT netCityWindow 295m!).
        // At 15:00 (900m), turnback passed -> remaining = 0 ("Now").
        let evalPvg = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(hub: .pvg, terminal: "T2", nationalityCode: "US", arrivalMinutesOfDay: 8 * 60, nextDepartureMinutesOfDay: 18 * 60),
            referenceDate: Self.fixedReferenceDate
        )
        #expect(evalPvg.remainingMinutesUntilTurnback(now: Self.fixedReferenceDate, referenceMinutesOfDay: 12 * 60) == 138)
        #expect(evalPvg.remainingMinutesUntilTurnback(now: Self.fixedReferenceDate, referenceMinutesOfDay: 15 * 60) == 0)

        let snapNoon = evalPvg.liveActivitySnapshot(referenceMinutesOfDay: 12 * 60, language: .english, now: Self.fixedReferenceDate)
        #expect(snapNoon != nil)
        #expect(snapNoon?.kind == .layoverTurnback)
        #expect(snapNoon?.deepLinkURL == LioLiveActivityDeepLink.layoverTurnback)
        #expect(snapNoon?.primaryTitle == "PVG T2")
        #expect(snapNoon?.countdownLabel == "14:18 · 2h")
        #expect(snapNoon?.countdownTargetEpoch == Self.fixedReferenceDate.addingTimeInterval(138 * 60).timeIntervalSince1970)

        let snapPassed = evalPvg.liveActivitySnapshot(referenceMinutesOfDay: 15 * 60, language: .english, now: Self.fixedReferenceDate)
        #expect(snapPassed?.countdownLabel == "14:18 · Now")

        // [P0-4] Airside-blocked evaluation MUST return nil snapshot (fail-closed)
        let evalBlocked = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(hub: .pvg, nationalityCode: "US", isRoundtripACnA: true),
            referenceDate: Self.fixedReferenceDate
        )
        #expect(!evalBlocked.canPinLiveActivity)
        #expect(evalBlocked.liveActivitySnapshot(language: .english, now: Self.fixedReferenceDate) == nil)

        // [P0-4] Pinned terminal parser round-trips zero-PII primaryTitle cleanly
        let parsed = LioTransitFlashPinnedTerminal.parse(primaryTitle: "CAN T3")
        #expect(parsed == LioTransitFlashPinnedTerminal(hub: .can, terminal: "T3"))
    }

    // MARK: - 5. Full 8-Language Copy Localization (Zero EN/ZH Fallback) & Zero Binary `.text(` Guard

    @Test func eightLanguageCopyIsFullyLocalizedAndZeroBinaryTextCallsExist() throws {
        let evalGo = LioTransitFlashEngine.evaluate(LioTransitFlashInput(hub: .pvg, nationalityCode: "US"), referenceDate: Self.fixedReferenceDate)
        let evalHkg = LioTransitFlashEngine.evaluate(LioTransitFlashInput(hub: .hkg), referenceDate: Self.fixedReferenceDate)
        let evalStop = LioTransitFlashEngine.evaluate(LioTransitFlashInput(hub: .pvg, nationalityCode: "US", isRoundtripACnA: true), referenceDate: Self.fixedReferenceDate)
        let evalVisa = LioTransitFlashEngine.evaluate(LioTransitFlashInput(hub: .pvg, nationalityCode: "OTHER"), referenceDate: Self.fixedReferenceDate)
        let evalOver24h = LioTransitFlashEngine.evaluate(LioTransitFlashInput(hub: .pvg, nationalityCode: "US", extraLayoverDays: 1), referenceDate: Self.fixedReferenceDate)
        let forbiddenVPN = ["翻墙", "梯子", "科学上网", "bypass gfw", "vpn", "data routing region"]

        for language in LioLanguage.allCases {
            let strings: [String] = [
                LioTransitFlashCopy.title(language),
                LioTransitFlashCopy.toolSubtitle(language),
                LioTransitFlashCopy.introLede(language),
                LioTransitFlashCopy.borderDisclaimer(language),
                LioTransitFlashCopy.hkgDisclaimer(language),
                LioTransitFlashCopy.adrUnbundledNotice(language),
                LioTransitFlashCopy.inputsHeading(language),
                LioTransitFlashCopy.terminalLabel(language),
                LioTransitFlashCopy.nationalityLabel(language),
                LioTransitFlashCopy.nationalityOtherLabel(language),
                LioTransitFlashCopy.arrivalClockLabel(language),
                LioTransitFlashCopy.departureClockLabel(language),
                LioTransitFlashCopy.delayStepperLabel(30, language),
                LioTransitFlashCopy.transferStepperLabel(38, language),
                LioTransitFlashCopy.bagsCheckedThroughToggle(language),
                LioTransitFlashCopy.luggageStorageToggle(language),
                LioTransitFlashCopy.roundtripToggle(language),
                LioTransitFlashCopy.statusGoTitle(language),
                LioTransitFlashCopy.statusStayTitle(language),
                LioTransitFlashCopy.statusDetail(for: evalGo, language),
                LioTransitFlashCopy.statusDetail(for: evalHkg, language),
                LioTransitFlashCopy.statusDetail(for: evalStop, language),
                LioTransitFlashCopy.statusDetail(for: evalVisa, language),
                LioTransitFlashCopy.statusDetail(for: evalOver24h, language),
                LioTransitFlashCopy.turnbackRedlineLabel(language),
                LioTransitFlashCopy.turnbackAlertLabel(language),
                LioTransitFlashCopy.turnbackInfeasibleLabel(language),
                LioTransitFlashCopy.earliestCityLabel(language),
                LioTransitFlashCopy.netWindowLabel(language),
                LioTransitFlashCopy.driverCardButton(language),
                LioTransitFlashCopy.driverCardTitle(language),
                LioTransitFlashCopy.driverCardTravelerGloss(hub: .can, terminal: "T3", language: language),
                LioTransitFlashCopy.pushLiveActivityButton(language),
                LioTransitFlashCopy.liveActivityPinnedNotice(language),
                LioTransitFlashCopy.liveActivityBlockedAirsideNotice(language),
                LioTransitFlashCopy.liveActivityUnavailableNotice(language),
                LioTransitFlashCopy.luggageHeading(language),
                LioTransitFlashCopy.qrLockerBadge(language),
                LioTransitFlashCopy.routesHeading(language),
                LioTransitFlashCopy.recommendedBadge(language),
                LioTransitFlashCopy.airsideHeading(language),
                LioTransitFlashCopy.unbundledHeading(language),
                LioTransitFlashCopy.lastTrainLabel(language),
                LioTransitFlashCopy.terminalTransitNote(hub: .can, terminal: "T2", language: language) ?? "",
                LioTransitFlashCopy.terminalTransitNote(hub: .can, terminal: "T3", language: language) ?? "",
            ] + LioTransitFlashHub.allCases.map { LioTransitFlashCopy.hubCityName($0, language) }
              + LioTransitFlashHub.allCases.flatMap { $0.luggageSpots().map { LioTransitFlashCopy.luggageLocation(id: $0.id, language: language) } }
              + LioTransitFlashHub.allCases.flatMap { hub in
                  LioTransitFlashRouteTier.allCases.flatMap { tier in
                      [
                          LioTransitFlashCopy.routeCorridor(hub: hub, tier: tier, language: language),
                          LioTransitFlashCopy.routeStops(hub: hub, tier: tier, language: language),
                      ]
                  }
              }
              + LioTransitFlashHub.allCases.flatMap { $0.airsideOptions().map { LioTransitFlashCopy.airsideOptionName(id: $0.id, language: language) } }
              + evalGo.unbundledItems.map { LioTransitFlashCopy.unbundledItemTitle($0.id, language) }
              + evalStop.unbundledItems.map { LioTransitFlashCopy.unbundledItemTitle($0.id, language) }

            for value in strings {
                let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
                #expect(!trimmed.isEmpty, "Empty copy for \(language.bcp47)")
                let lower = trimmed.lowercased()
                for bad in forbiddenVPN {
                    #expect(!lower.contains(bad), "Forbidden term '\(bad)' in \(language.bcp47): \(value)")
                }
            }

            // [P1-2] Non-English locales must have localized hub luggage, route stops & airside names (zero EN fallback)
            if language != .english {
                #expect(
                    LioTransitFlashCopy.luggageLocation(id: "can-t3", language: language)
                        != LioTransitFlashCopy.luggageLocation(id: "can-t3", language: .english),
                    "CAN T3 luggage fell back to English in \(language.bcp47)"
                )
                #expect(
                    LioTransitFlashCopy.routeStops(hub: .pvg, tier: .medium4h30, language: language)
                        != LioTransitFlashCopy.routeStops(hub: .pvg, tier: .medium4h30, language: .english),
                    "PVG 4.5h route stops fell back to English in \(language.bcp47)"
                )
                #expect(
                    LioTransitFlashCopy.airsideOptionName(id: "can-lounge", language: language)
                        != LioTransitFlashCopy.airsideOptionName(id: "can-lounge", language: .english),
                    "CAN airside lounge fell back to English in \(language.bcp47)"
                )
            }
        }

        // Source-level anti-regression: ZERO binary `.text(` or `language == .chinese ?` fallback shortcuts in TransitFlash/
        let files = try FileManager.default.contentsOfDirectory(at: Self.transitFlashDir, includingPropertiesForKeys: nil)
            .filter { $0.pathExtension == "swift" }
        #expect(files.count == 3)
        let binaryRegex = try NSRegularExpression(pattern: #"\b(?:language|lang|appLanguage|uiLanguage|l)\.text\s*\("#)
        for file in files {
            let src = try String(contentsOf: file, encoding: .utf8)
            let range = NSRange(src.startIndex..., in: src)
            #expect(binaryRegex.firstMatch(in: src, range: range) == nil, "Binary .text() found in \(file.lastPathComponent)")
        }
    }
}
