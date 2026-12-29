import Foundation
import Testing
@testable import CJLioUser

/// Comprehensive unit & compliance gate tests for `#B01 Transit Flash` (Build 112-A).
struct LioTransitFlashTests {
    private static var transitFlashDir: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // CJLioUserTests
            .deletingLastPathComponent() // Tests
            .deletingLastPathComponent() // CJShell
            .appendingPathComponent("Sources/CJLioUser/TransitFlash")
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

    // MARK: - 1. Exact Turnback Formula & 6-Hub Coverage

    @Test func exactTurnbackFormulaMatchesBackendAndWebSpec() {
        // PVG 08:00 -> 18:00 (10h), liveTransfer=38m -> ceil(38*1.35)=52m, buffer=150m, luggage=20m => 222m deduction
        // latestTurnback = 18:00 - 222m = 14:18; alert = 13:48; earliestCity = 08:00 + 45 + 38 = 09:23 -> net = 295m (4.5h)
        let eval = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(
                hub: .pvg,
                terminal: "T2",
                arrivalMinutesOfDay: 8 * 60,
                nextDepartureMinutesOfDay: 18 * 60,
                arrivalDelayMinutes: 0,
                liveTransferMinutes: 38,
                bagsCheckedThrough: true,
                usesLuggageStorage: true,
                isRoundtripACnA: false
            )
        )
        #expect(eval.canEnterCity)
        #expect(eval.intlCheckinSecurityBufferMinutes == 150)
        #expect(eval.bufferedReturnTransferMinutes == 52)
        #expect(eval.luggagePickupMinutes == 20)
        #expect(eval.totalReturnDeductionMinutes == 222)
        #expect(eval.latestTurnbackClock == "14:18")
        #expect(eval.turnbackAlertClock == "13:48")
        #expect(eval.earliestCityArrivalClock == "09:23")
        #expect(eval.netCityWindowMinutes == 295)
        #expect(eval.recommendedRoute?.tier == .medium4h30)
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

    // MARK: - 2. Fail-Closed Redlines (A->CN->A & <3.5h) & Delay Compression

    @Test func failClosedEnforcedOn209vs210BoundaryAndArrivalDelayAndRoundtrip() {
        // HKG default transfer=28 -> buffered=38, luggage=20, buffer=150 => 208m; inbound=45+28=73m
        // Total for net=210m is 491m; 490m gives 209m -> fail-closed!
        let at209 = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(
                hub: .hkg,
                arrivalMinutesOfDay: 8 * 60,
                nextDepartureMinutesOfDay: 8 * 60 + 490
            )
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
            )
        )
        #expect(at210.netCityWindowMinutes == 210)
        #expect(at210.canEnterCity)
        #expect(at210.recommendedRoute?.tier == .short2h30)

        // Arrival delay automatically compresses net window below 210m -> fail-closed
        let delayed = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(
                hub: .pvg,
                arrivalMinutesOfDay: 8 * 60,
                nextDepartureMinutesOfDay: 18 * 60,
                arrivalDelayMinutes: 100
            )
        )
        #expect(delayed.netCityWindowMinutes == 195)
        #expect(!delayed.canEnterCity)
        #expect(delayed.recommendedRoute == nil)

        // A -> CN -> A roundtrip fails closed even on a 14-hour layover
        let roundtrip = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(
                hub: .can,
                arrivalMinutesOfDay: 7 * 60,
                nextDepartureMinutesOfDay: 21 * 60,
                isRoundtripACnA: true
            )
        )
        #expect(!roundtrip.canEnterCity)
        #expect(roundtrip.blockReasons.contains(.roundtripACnA))
        #expect(roundtrip.recommendedRoute == nil)

        // Cross-midnight layover rolls cleanly to (+1d)
        let overnight = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(
                hub: .tfu,
                arrivalMinutesOfDay: 22 * 60,
                nextDepartureMinutesOfDay: 11 * 60
            )
        )
        #expect(overnight.canEnterCity)
        #expect(overnight.latestTurnbackClock.contains("(+1d)"))
    }

    // MARK: - 3. Pure Simplified Chinese BrightFace & Zero Double Greeting

    @Test func driverCardBrightFaceIsStrictlyPureSimplifiedChineseWithZeroDoubleGreeting() {
        for hub in LioTransitFlashHub.allCases {
            for term in hub.terminals {
                let eval = LioTransitFlashEngine.evaluate(
                    LioTransitFlashInput(hub: hub, terminal: term, arrivalMinutesOfDay: 8 * 60, nextDepartureMinutesOfDay: 19 * 60)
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

                    // Exactly one greeting ("您好") and one closing ("谢谢") — strictly zero double greetings!
                    let greetingCount = joined.components(separatedBy: "您好").count - 1
                    let closingCount = joined.components(separatedBy: "谢谢").count - 1
                    #expect(greetingCount == 1, "\(hub.rawValue) \(term) double greeting: \(joined)")
                    #expect(closingCount == 1, "\(hub.rawValue) \(term) double closing: \(joined)")
                }
            }
        }
    }

    // MARK: - 4. Zero-PII Live Activity Projection & ADR-0018 Unbundled Pricing

    @Test func liveActivityProjectionAndAdr0018UnbundlingHold() {
        let eval = LioTransitFlashEngine.evaluate(
            LioTransitFlashInput(hub: .pkx, arrivalMinutesOfDay: 8 * 60, nextDepartureMinutesOfDay: 19 * 60)
        )
        #expect(eval.separateSellersOnly)
        #expect(eval.combinedPackagePriceProhibited)
        #expect(eval.unbundledItems.allSatisfy { !$0.isBundled })
        #expect(Set(eval.unbundledItems.map(\.sellerName)).count == eval.unbundledItems.count)

        for language in LioLanguage.allCases {
            let snap = eval.liveActivitySnapshot(language: language)
            #expect(snap.kind == .layoverTurnback)
            #expect(snap.deepLinkURL == LioLiveActivityDeepLink.layoverTurnback)
            #expect(snap.primaryTitle == "PKX Main")
            #expect(!LioLiveActivityPrivacyGuard.containsForbiddenPII(snap.primaryTitle))
            #expect(!LioLiveActivityPrivacyGuard.containsForbiddenPII(snap.secondarySubtitle ?? ""))
            #expect(!LioLiveActivityPrivacyGuard.containsForbiddenPII(snap.countdownLabel))
        }
    }

    // MARK: - 5. 8-Language Copy Symmetry & Zero Binary `.text(` Guard

    @Test func eightLanguageCopyIsCompleteAndZeroBinaryTextCallsExist() throws {
        let evalGo = LioTransitFlashEngine.evaluate(LioTransitFlashInput(hub: .pvg))
        let evalStop = LioTransitFlashEngine.evaluate(LioTransitFlashInput(hub: .pvg, isRoundtripACnA: true))
        let forbiddenVPN = ["翻墙", "梯子", "科学上网", "bypass gfw", "vpn", "data routing region"]

        for language in LioLanguage.allCases {
            let strings: [String] = [
                LioTransitFlashCopy.title(language),
                LioTransitFlashCopy.toolSubtitle(language),
                LioTransitFlashCopy.introLede(language),
                LioTransitFlashCopy.borderDisclaimer(language),
                LioTransitFlashCopy.adrUnbundledNotice(language),
                LioTransitFlashCopy.inputsHeading(language),
                LioTransitFlashCopy.terminalLabel(language),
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
                LioTransitFlashCopy.statusDetail(for: evalStop, language),
                LioTransitFlashCopy.turnbackRedlineLabel(language),
                LioTransitFlashCopy.turnbackAlertLabel(language),
                LioTransitFlashCopy.earliestCityLabel(language),
                LioTransitFlashCopy.netWindowLabel(language),
                LioTransitFlashCopy.driverCardButton(language),
                LioTransitFlashCopy.driverCardTitle(language),
                LioTransitFlashCopy.driverCardTravelerGloss(hub: .pvg, terminal: "T2", language: language),
                LioTransitFlashCopy.pushLiveActivityButton(language),
                LioTransitFlashCopy.liveActivityPinnedNotice(language),
                LioTransitFlashCopy.liveActivityUnavailableNotice(language),
                LioTransitFlashCopy.luggageHeading(language),
                LioTransitFlashCopy.qrLockerBadge(language),
                LioTransitFlashCopy.routesHeading(language),
                LioTransitFlashCopy.recommendedBadge(language),
                LioTransitFlashCopy.airsideHeading(language),
                LioTransitFlashCopy.unbundledHeading(language),
                LioTransitFlashCopy.lastTrainLabel(language),
            ] + LioTransitFlashHub.allCases.map { LioTransitFlashCopy.hubCityName($0, language) }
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
        }

        // Source-level anti-regression: ZERO binary `.text(` calls in TransitFlash/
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
