import Foundation
import Testing
@testable import CJLioUser

/// Wave U4 tests (Refs #3644):
/// - Zero-PII lock-screen guard (passport, national ID, payment card, phone, hotel room, confirmation code,
///   guest name label, email, allergy/medical details) — both strict rejection and safe stripping
/// - Safe transit codes (flights/HSR) and landmark names pass without false positives
/// - Progress clamping `[0, 1]` and stay-day normalization (non-negative remaining + explicit overdue state)
/// - Strict allowlisted `go2china://` deep links with zero query parameters
/// - Defense-in-depth `Codable` decoding
/// - 7-language copy completeness (`en`, `zh-Hans`, `fr-FR`, `ja-JP`, `ru-RU`, `es`, `ko-KR`) with zero placeholders
/// - Fail-closed controller lifecycle, deduplication, throttling, urgency bypass, expiration, and forced
///   sign-out / account-deletion immediate dismissal
/// - WCAG AA (`>= 4.5:1`) contrast across Light/Dark Lock Screen and Dynamic Island palettes
/// - WidgetKit template, Info.plist, and view-layer accessibility invariants
struct LioLiveActivityTests {
    // MARK: - Test Double Runtime

    @MainActor
    private final class MockLiveActivityRuntime: LioLiveActivityRuntime {
        var areActivitiesEnabled: Bool
        var activeIDs: [String] = []
        var requestCalls: [(activityID: String, kind: LioJourneyLiveActivityKind, state: LioJourneyLiveActivityContentState)] = []
        var updateCalls: [(activityID: String, state: LioJourneyLiveActivityContentState)] = []
        var endCalls: [(activityID: String, immediate: Bool)] = []
        var endAllCalls: [Bool] = []
        var nextRequestError: Error?
        var nextUpdateError: Error?

        init(areActivitiesEnabled: Bool = true) {
            self.areActivitiesEnabled = areActivitiesEnabled
        }

        var activeActivityIDs: [String] { activeIDs }

        func request(
            activityID: String,
            kind: LioJourneyLiveActivityKind,
            state: LioJourneyLiveActivityContentState
        ) async throws -> String {
            if let error = nextRequestError {
                nextRequestError = nil
                throw error
            }
            requestCalls.append((activityID, kind, state))
            activeIDs.append(activityID)
            return activityID
        }

        func update(activityID: String, state: LioJourneyLiveActivityContentState) async throws {
            if let error = nextUpdateError {
                nextUpdateError = nil
                throw error
            }
            updateCalls.append((activityID, state))
        }

        func end(activityID: String, finalState: LioJourneyLiveActivityContentState?, immediate: Bool) async {
            endCalls.append((activityID, immediate))
            activeIDs.removeAll { $0 == activityID }
        }

        func endAll(immediate: Bool) async {
            endAllCalls.append(immediate)
            activeIDs.removeAll()
        }
    }

    private struct StubError: LocalizedError {
        let errorDescription: String?
    }

    private static var repoRoot: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // CJLioUserTests
            .deletingLastPathComponent() // Tests
            .deletingLastPathComponent() // CJShell
            .deletingLastPathComponent() // Modules
            .deletingLastPathComponent() // ios
            .deletingLastPathComponent() // repo root
    }

    // MARK: - 1. Zero-PII Lock Screen Privacy Guard

    @Test func rejectsAllSensitivePIICategoriesOnStrictInit() {
        let cases: [(String, LioLiveActivityPrivacyGuard.PIICategory)] = [
            ("Passport E12345678", .passportNumber),
            ("EB1234567", .passportNumber),
            ("eb1234567", .passportNumber),
            ("护照号 E98765432", .passportNumber),
            ("ID 11010519900101123X", .nationalID),
            ("Card 4111 2222 3333 4444", .paymentCard),
            ("5200-8282-8282-8210", .paymentCard),
            ("Call +86 138 0013 8000", .phoneNumber),
            ("13912345678", .phoneNumber),
            ("联系电话: 021-55551234", .phoneNumber),
            ("Room 1208", .hotelRoom),
            ("Rm 402", .hotelRoom),
            ("Suite 8", .hotelRoom),
            ("1208房", .hotelRoom),
            ("房号 805", .hotelRoom),
            ("Chambre 304", .hotelRoom),
            ("Conf #AB12CD", .confirmationCode),
            ("Confirmation: XY98765", .confirmationCode),
            ("PNR 7K9LM2", .confirmationCode),
            ("订单号: ORD992817", .confirmationCode),
            ("Guest: Alice Johnson", .personNameLabel),
            ("姓名：张三", .personNameLabel),
            ("alice@example.com", .emailAddress),
            ("Peanut allergy", .allergyOrMedical),
            ("海鲜过敏", .allergyOrMedical)
        ]

        for (sample, expectedCategory) in cases {
            let found = LioLiveActivityPrivacyGuard.matchedCategories(in: sample)
            #expect(found.contains(expectedCategory), "Expected \(expectedCategory) in '\(sample)', got \(found)")
            #expect(throws: LioLiveActivityValidationError.self) {
                _ = try LioJourneyLiveActivitySnapshot(
                    kind: .nextStop,
                    primaryTitle: sample
                )
            }
            let redacted = LioJourneyLiveActivitySnapshot.redacted(
                kind: .nextStop,
                primaryTitle: sample,
                secondarySubtitle: sample,
                countdownLabel: sample
            )
            #expect(!LioLiveActivityPrivacyGuard.containsForbiddenPII(redacted.primaryTitle))
            if let subtitle = redacted.secondarySubtitle {
                #expect(!LioLiveActivityPrivacyGuard.containsForbiddenPII(subtitle))
            }
            #expect(!LioLiveActivityPrivacyGuard.containsForbiddenPII(redacted.countdownLabel))
        }
    }

    @Test func redactedFactoryStripsMixedPIIWhilePreservingSafeStopName() {
        let snapshot = LioJourneyLiveActivitySnapshot.redacted(
            kind: .nextStop,
            primaryTitle: "故宫博物院 Room 1208",
            secondarySubtitle: "Forbidden City · Conf #AB12CD",
            transitCode: "MU5101",
            countdownLabel: "25m · +86 13800138000"
        )
        #expect(snapshot.primaryTitle.contains("故宫博物院"))
        #expect(!snapshot.primaryTitle.contains("1208"))
        #expect(snapshot.secondarySubtitle?.contains("Forbidden City") == true)
        #expect(snapshot.secondarySubtitle?.contains("AB12CD") != true)
        #expect(snapshot.transitCode == "MU5101")
        #expect(snapshot.countdownLabel.contains("25m"))
        #expect(!snapshot.countdownLabel.contains("13800138000"))
    }

    @Test func allowsValidLandmarksFlightsAndHSRWithoutFalsePositives() throws {
        let safeStops: [(String, String, String?)] = [
            ("故宫博物院", "Forbidden City", nil),
            ("外滩", "The Bund", "MU5101"),
            ("广州塔", "Canton Tower", "CA981"),
            ("秦始皇帝陵博物院", "Terracotta Army", "G1234"),
            ("西湖", "West Lake", "D301"),
            ("北京南站", "Beijing South", "C2001")
        ]

        for (zh, en, code) in safeStops {
            let snapshot = try LioJourneyLiveActivitySnapshot(
                kind: code == nil ? .nextStop : .transitCountdown,
                primaryTitle: zh,
                secondarySubtitle: en,
                transitCode: code,
                progress: 0.45,
                countdownLabel: "1h 15m",
                rawRemainingStayDays: 8,
                language: .english
            )
            #expect(snapshot.primaryTitle == zh)
            #expect(snapshot.secondarySubtitle == en)
            #expect(snapshot.transitCode == code)
        }
    }

    @Test func rejectsInvalidTransitCodesContainingPIIOrNoise() {
        for invalid in ["E12345678", "PASS1234", "ROOM1208", "CA981; DROP", "TOOLONGCODE99"] {
            #expect(LioLiveActivityPrivacyGuard.validatedTransitCode(invalid) == nil)
            #expect(throws: LioLiveActivityValidationError.invalidTransitCode) {
                _ = try LioJourneyLiveActivitySnapshot(
                    kind: .transitCountdown,
                    primaryTitle: "PVG → PEK",
                    transitCode: invalid
                )
            }
        }
    }

    // MARK: - 2. Progress Clamping, Stay Days Normalization & Overdue Flag

    @Test func clampsProgressAndNormalizesStayDaysExplicitly() throws {
        let negative = try LioJourneyLiveActivitySnapshot(
            kind: .visaStayCountdown,
            primaryTitle: "240h Transit",
            progress: -0.4,
            rawRemainingStayDays: -2
        )
        #expect(negative.progress == 0)
        #expect(negative.remainingStayDays == 0)
        #expect(negative.isStayOverdue == true)
        #expect(negative.overdueDays == 2)

        let overOne = try LioJourneyLiveActivitySnapshot(
            kind: .transitCountdown,
            primaryTitle: "PVG → PEK",
            transitCode: "MU5101",
            progress: 1.75,
            rawRemainingStayDays: 0
        )
        #expect(overOne.progress == 1)
        #expect(overOne.remainingStayDays == 0)
        #expect(overOne.isStayOverdue == false)
        #expect(overOne.overdueDays == 0)

        let nonFinite = try LioJourneyLiveActivitySnapshot(
            kind: .visaStayCountdown,
            primaryTitle: "30-day Visa-Free",
            progress: .nan,
            rawRemainingStayDays: 12
        )
        #expect(nonFinite.progress == 0)
        #expect(nonFinite.remainingStayDays == 12)
        #expect(nonFinite.isStayOverdue == false)
        #expect(nonFinite.overdueDays == 0)
        #expect(LioJourneyLiveActivitySnapshot.clampProgress(.infinity) == 0)
    }

    // MARK: - 3. Strict Allowlisted Deep Links

    @Test func validatesAllowlistedDeepLinksAndRejectsAllQueryStringsOrUnsafeURLs() throws {
        let allowed = [
            "go2china://show-card/driver",
            "go2china://live-activity/next-stop",
            "go2china://live-activity/transit",
            "go2china://live-activity/visa-stay"
        ]
        for raw in allowed {
            let url = try #require(URL(string: raw))
            #expect(LioLiveActivityDeepLink.isAllowed(url), "Expected allowed: \(raw)")
            let snapshot = try LioJourneyLiveActivitySnapshot(
                kind: .nextStop,
                primaryTitle: "外滩",
                deepLinkURL: url
            )
            #expect(snapshot.deepLinkURL.absoluteString == raw)
        }

        let rejected = [
            "https://go2china.space/show-card/driver",
            "javascript:alert(1)",
            "go2china://show-card/driver?room=1208",
            "go2china://live-activity/next-stop?name=Alice",
            "go2china://live-activity/next-stop#frag",
            "go2china://user@show-card/driver",
            "go2china://show-card:8080/driver",
            "go2china://live-activity/../admin",
            "go2china://tool/unknown",
            "go2china://live-activity/"
        ]
        for raw in rejected {
            let url = try #require(URL(string: raw))
            #expect(!LioLiveActivityDeepLink.isAllowed(url), "Expected rejected: \(raw)")
            #expect(throws: LioLiveActivityValidationError.disallowedDeepLink) {
                _ = try LioJourneyLiveActivitySnapshot(
                    kind: .nextStop,
                    primaryTitle: "外滩",
                    deepLinkURL: url
                )
            }
        }
    }

    // MARK: - 4. Codable Round-Trip & Defense-in-Depth Decoding

    @Test func contentStateDecodesTamperedPayloadSafely() throws {
        let tamperedJSON = """
        {
          "kind": "visa_stay_countdown",
          "primaryTitle": "240h Transit Passport E12345678",
          "secondarySubtitle": "Room 1208",
          "transitCode": "INVALID9999",
          "progress": 4.2,
          "countdownLabel": "alice@example.com",
          "remainingStayDays": -3,
          "isStayOverdue": true,
          "overdueDays": 3,
          "languageCode": "de-DE",
          "deepLinkPath": "https://evil.example/?x=1",
          "updatedAtEpoch": 1700000000
        }
        """.data(using: .utf8)!

        let decoded = try JSONDecoder().decode(LioJourneyLiveActivityContentState.self, from: tamperedJSON)
        #expect(!LioLiveActivityPrivacyGuard.containsForbiddenPII(decoded.primaryTitle))
        #expect(decoded.secondarySubtitle == nil)
        #expect(decoded.transitCode == nil)
        #expect(decoded.progress == 1)
        #expect(decoded.countdownLabel.isEmpty)
        #expect(decoded.remainingStayDays == 0)
        #expect(decoded.isStayOverdue == true)
        #expect(decoded.overdueDays == 3)
        #expect(decoded.language == .english)
        #expect(decoded.deepLinkURL == LioLiveActivityDeepLink.visaStayCountdown)
    }

    // MARK: - 5. 7-Language Copy Completeness (Zero Placeholders)

    @Test func allSevenLanguagesHaveCompleteNonPlaceholderCopy() throws {
        let forbiddenTokens = ["TODO", "TBD", "FIXME", "%@", "%d", "{", "}"]
        #expect(LioLanguage.allCases.count == 7)

        for lang in LioLanguage.allCases {
            var samples: [String] = [
                LioLiveActivityCopy.driverCardAction(lang),
                LioLiveActivityCopy.openJourneyAction(lang),
                LioLiveActivityCopy.stayDaysRemaining(0, language: lang),
                LioLiveActivityCopy.stayDaysRemaining(1, language: lang),
                LioLiveActivityCopy.stayDaysRemaining(5, language: lang),
                LioLiveActivityCopy.stayLastDayToday(lang),
                LioLiveActivityCopy.stayOverdue(2, language: lang),
                LioLiveActivityCopy.overdueBadge(lang),
                LioLiveActivityCopy.onTrackBadge(lang),
                LioLiveActivityCopy.disabledNotice(lang)
            ]
            for kind in LioJourneyLiveActivityKind.allCases {
                samples.append(LioLiveActivityCopy.kindLabel(kind, language: lang))
                let snapshot = try LioJourneyLiveActivitySnapshot(
                    kind: kind,
                    primaryTitle: "故宫博物院",
                    secondarySubtitle: "Forbidden City",
                    transitCode: kind == .transitCountdown ? "G1234" : nil,
                    progress: 0.5,
                    countdownLabel: "45m",
                    rawRemainingStayDays: kind == .visaStayCountdown ? -2 : 6,
                    language: lang
                )
                samples.append(LioLiveActivityCopy.accessibilitySummary(for: snapshot.contentState))
                samples.append(LioLiveActivityCopy.minimalAccessibilityLabel(for: snapshot.contentState))
            }

            for text in samples {
                #expect(!text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, "Empty copy for \(lang.wireCode)")
                for token in forbiddenTokens {
                    #expect(!text.contains(token), "Placeholder '\(token)' found in '\(text)' for \(lang.wireCode)")
                }
            }
        }
    }

    // MARK: - 6. Controller Lifecycle, Fail-Closed, Throttle, Dedupe & Sign-Out Cleanup

    @Test @MainActor func controllerDefaultsToFailClosedWhenFlagIsOff() async throws {
        let runtime = MockLiveActivityRuntime(areActivitiesEnabled: true)
        let controller = LioJourneyLiveActivityController(runtime: runtime) // default flag = false
        let snapshot = try LioJourneyLiveActivitySnapshot(kind: .nextStop, primaryTitle: "外滩")

        let outcome = await controller.startOrUpdate(snapshot: snapshot)
        #expect(outcome == .disabled(reason: .featureFlagOff))
        #expect(runtime.requestCalls.isEmpty)
        #expect(controller.activeActivityID == nil)
    }

    @Test @MainActor func controllerDegradesGracefullyWhenSystemActivitiesDisabled() async throws {
        let runtime = MockLiveActivityRuntime(areActivitiesEnabled: false)
        let controller = LioJourneyLiveActivityController(
            runtime: runtime,
            isFeatureEnabled: { true }
        )
        let snapshot = try LioJourneyLiveActivitySnapshot(kind: .nextStop, primaryTitle: "外滩")

        let outcome = await controller.startOrUpdate(snapshot: snapshot)
        #expect(outcome == .disabled(reason: .systemActivitiesDisabled))
        #expect(runtime.requestCalls.isEmpty)
    }

    @Test @MainActor func controllerLifecycleHandlesStartDedupeThrottleUrgencyAndExpiry() async throws {
        let runtime = MockLiveActivityRuntime(areActivitiesEnabled: true)
        let controller = LioJourneyLiveActivityController(
            runtime: runtime,
            isFeatureEnabled: { true },
            minimumUpdateInterval: 15,
            idGenerator: { "act-1" }
        )
        let t0 = Date(timeIntervalSince1970: 1_000)

        let s1 = try LioJourneyLiveActivitySnapshot(
            kind: .transitCountdown,
            primaryTitle: "PVG → PEK",
            transitCode: "MU5101",
            progress: 0.2,
            countdownLabel: "2h 10m",
            rawRemainingStayDays: 5,
            updatedAt: t0
        )
        let startOutcome = await controller.startOrUpdate(snapshot: s1, now: t0)
        #expect(startOutcome == .started(activityID: "act-1"))
        #expect(runtime.requestCalls.count == 1)

        // Identical semantic snapshot (even with newer timestamp) deduplicates without updating.
        let s1Same = try LioJourneyLiveActivitySnapshot(
            kind: .transitCountdown,
            primaryTitle: "PVG → PEK",
            transitCode: "MU5101",
            progress: 0.2,
            countdownLabel: "2h 10m",
            rawRemainingStayDays: 5,
            updatedAt: t0.addingTimeInterval(30)
        )
        let dedupeOutcome = await controller.startOrUpdate(snapshot: s1Same, now: t0.addingTimeInterval(30))
        #expect(dedupeOutcome == .deduplicated(activityID: "act-1"))
        #expect(runtime.updateCalls.isEmpty)

        // Rapid non-urgent update inside 15s throttle window is throttled.
        let s2 = try LioJourneyLiveActivitySnapshot(
            kind: .transitCountdown,
            primaryTitle: "PVG → PEK",
            transitCode: "MU5101",
            progress: 0.35,
            countdownLabel: "1h 55m",
            rawRemainingStayDays: 5,
            updatedAt: t0.addingTimeInterval(5)
        )
        let throttled = await controller.startOrUpdate(snapshot: s2, now: t0.addingTimeInterval(5))
        if case .throttled(let id, let retryAfter) = throttled {
            #expect(id == "act-1")
            #expect(retryAfter == 10)
        } else {
            Issue.record("Expected throttled outcome, got \(throttled)")
        }
        #expect(runtime.updateCalls.isEmpty)

        // Update after throttle interval succeeds.
        let updated = await controller.startOrUpdate(snapshot: s2, now: t0.addingTimeInterval(16))
        #expect(updated == .updated(activityID: "act-1"))
        #expect(runtime.updateCalls.count == 1)

        // Overdue escalation bypasses throttle immediately.
        let overdue = try LioJourneyLiveActivitySnapshot(
            kind: .transitCountdown,
            primaryTitle: "PVG → PEK",
            transitCode: "MU5101",
            progress: 0.4,
            countdownLabel: "1h 50m",
            rawRemainingStayDays: -1,
            updatedAt: t0.addingTimeInterval(18)
        )
        let urgent = await controller.startOrUpdate(snapshot: overdue, now: t0.addingTimeInterval(18))
        #expect(urgent == .updated(activityID: "act-1"))
        #expect(runtime.updateCalls.count == 2)
        #expect(controller.currentState?.isStayOverdue == true)

        // Expiration before deadline does nothing; past deadline ends immediately.
        let notExpired = await controller.endIfExpired(now: t0.addingTimeInterval(20), expiresAt: t0.addingTimeInterval(100))
        #expect(notExpired == nil)
        #expect(controller.hasActiveActivity == true)

        let expired = await controller.endIfExpired(now: t0.addingTimeInterval(120), expiresAt: t0.addingTimeInterval(100))
        #expect(expired == .ended(count: 1, immediate: true))
        #expect(runtime.endCalls.last?.immediate == true)
        #expect(controller.hasActiveActivity == false)
    }

    @Test @MainActor func signOutAndAccountDeletionForceImmediateEndAllEvenWhenFlagOff() async throws {
        @MainActor final class FlagBox {
            var enabled = true
        }
        let flag = FlagBox()
        let runtime = MockLiveActivityRuntime(areActivitiesEnabled: true)
        let controller = LioJourneyLiveActivityController(
            runtime: runtime,
            isFeatureEnabled: { flag.enabled },
            idGenerator: { "act-session" }
        )
        let snapshot = try LioJourneyLiveActivitySnapshot(kind: .nextStop, primaryTitle: "故宫博物院")
        _ = await controller.startOrUpdate(snapshot: snapshot)
        runtime.activeIDs.append("act-orphan")

        // Even if the flag flips off AND system activities toggle off, sign-out must purge everything.
        flag.enabled = false
        runtime.areActivitiesEnabled = false
        let signOutOutcome = await controller.handleSignOut()
        #expect(signOutOutcome == .ended(count: 2, immediate: true))
        #expect(runtime.endAllCalls == [true])
        #expect(runtime.activeIDs.isEmpty)
        #expect(controller.activeActivityID == nil)
        #expect(controller.currentSnapshot == nil)

        // Repeat for account deletion path.
        flag.enabled = true
        runtime.areActivitiesEnabled = true
        _ = await controller.startOrUpdate(snapshot: snapshot)
        let deleteOutcome = await controller.handleAccountDeletion()
        #expect(deleteOutcome == .ended(count: 1, immediate: true))
        #expect(runtime.endAllCalls == [true, true])
        #expect(runtime.activeIDs.isEmpty)
        #expect(controller.hasActiveActivity == false)
    }

    @Test @MainActor func controllerSurfacesRuntimeFailureCleanly() async throws {
        let runtime = MockLiveActivityRuntime(areActivitiesEnabled: true)
        runtime.nextRequestError = StubError(errorDescription: "Budget exceeded")
        let controller = LioJourneyLiveActivityController(
            runtime: runtime,
            isFeatureEnabled: { true }
        )
        let snapshot = try LioJourneyLiveActivitySnapshot(kind: .nextStop, primaryTitle: "外滩")
        let outcome = await controller.startOrUpdate(snapshot: snapshot)
        #expect(outcome == .runtimeFailure(message: "Budget exceeded"))
        #expect(controller.activeActivityID == nil)
    }

    // MARK: - 7. WCAG AA Contrast Verification (>= 4.5:1)

    @Test func allLockScreenAndDynamicIslandPairsMeetWCAGAA() {
        let lightBackgrounds = [
            ("lightCard", LioLiveActivityColorPalette.lightCardSurface),
            ("lightElevated", LioLiveActivityColorPalette.lightElevatedSurface)
        ]
        let lightForegrounds = [
            ("ink", LioLiveActivityColorPalette.lightInk),
            ("inkSecondary", LioLiveActivityColorPalette.lightInkSecondary),
            ("vermilion", LioLiveActivityColorPalette.lightVermilion),
            ("porcelain", LioLiveActivityColorPalette.lightPorcelain),
            ("jade", LioLiveActivityColorPalette.lightJade),
            ("amber", LioLiveActivityColorPalette.lightAmber)
        ]
        for (bgName, bg) in lightBackgrounds {
            for (fgName, fg) in lightForegrounds {
                let ratio = LioLiveActivityColorPalette.contrastRatio(foreground: fg, background: bg)
                #expect(ratio >= 4.5, "Light \(fgName) on \(bgName) contrast \(ratio) < 4.5")
            }
        }
        for (accentName, accent) in lightForegrounds.dropFirst(2) {
            let ratio = LioLiveActivityColorPalette.contrastRatio(
                foreground: LioLiveActivityColorPalette.onLightAccent,
                background: accent
            )
            #expect(ratio >= 4.5, "White on light \(accentName) pill contrast \(ratio) < 4.5")
        }

        let darkBackgrounds = [
            ("darkCard", LioLiveActivityColorPalette.darkCardSurface),
            ("dynamicIslandBlack", LioLiveActivityColorPalette.dynamicIslandBlack)
        ]
        let darkForegrounds = [
            ("ink", LioLiveActivityColorPalette.darkInk),
            ("inkSecondary", LioLiveActivityColorPalette.darkInkSecondary),
            ("vermilion", LioLiveActivityColorPalette.darkVermilion),
            ("porcelain", LioLiveActivityColorPalette.darkPorcelain),
            ("jade", LioLiveActivityColorPalette.darkJade),
            ("amber", LioLiveActivityColorPalette.darkAmber)
        ]
        for (bgName, bg) in darkBackgrounds {
            for (fgName, fg) in darkForegrounds {
                let ratio = LioLiveActivityColorPalette.contrastRatio(foreground: fg, background: bg)
                #expect(ratio >= 4.5, "Dark \(fgName) on \(bgName) contrast \(ratio) < 4.5")
            }
        }
        for (accentName, accent) in darkForegrounds.dropFirst(2) {
            let ratio = LioLiveActivityColorPalette.contrastRatio(
                foreground: LioLiveActivityColorPalette.onDarkAccent,
                background: accent
            )
            #expect(ratio >= 4.5, "Dark ink on dark \(accentName) pill contrast \(ratio) < 4.5")
        }
    }

    // MARK: - 8. Widget Extension Template & View Accessibility Invariants

    @Test func widgetTemplateAndViewsRespectAccessibilityAndReleaseChecks() throws {
        let views = try String(
            contentsOf: Self.repoRoot.appendingPathComponent("ios/Modules/CJShell/Sources/CJLioUser/LiveActivity/LioJourneyLiveActivityViews.swift"),
            encoding: .utf8
        )
        #expect(views.contains("accessibilityReduceMotion"))
        #expect(views.contains(".monospacedDigit()"))
        #expect(views.contains("LioJourneyLiveActivityWidget"))
        #expect(views.contains("DynamicIsland"))
        #expect(views.contains("compactLeading"))
        #expect(views.contains("compactTrailing"))
        #expect(views.contains("minimal"))

        let bundle = try String(
            contentsOf: Self.repoRoot.appendingPathComponent("ios/Widgets/G2CWidgetsBundle.swift"),
            encoding: .utf8
        )
        #expect(bundle.contains("@main"))
        #expect(bundle.contains("WidgetBundle"))
        #expect(bundle.contains("LioJourneyLiveActivityWidget"))

        let plist = try String(
            contentsOf: Self.repoRoot.appendingPathComponent("ios/Widgets/Info.plist"),
            encoding: .utf8
        )
        #expect(plist.contains("com.apple.widgetkit-extension"))

        let checklist = try String(
            contentsOf: Self.repoRoot.appendingPathComponent("docs/release/live-activity-signing-checklist.md"),
            encoding: .utf8
        )
        #expect(checklist.contains("space.go2china.app.widgets"))
        #expect(checklist.contains("NSSupportsLiveActivities"))
        #expect(checklist.contains("G2C_LIVE_ACTIVITY_ENABLED"))
    }
}
