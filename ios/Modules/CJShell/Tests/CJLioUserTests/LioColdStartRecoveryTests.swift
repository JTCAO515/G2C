import Foundation
import Testing
@testable import CJLioUser

/// Tests for `#3646`:
/// - 7-language cold-start onboarding value deck & permission pre-prompt copy hygiene (no placeholders / no jargon)
/// - `LioPermissionTimingGuard` cold-start blocking, scene matching, consent requirement & decline cooldown
/// - 5-case `LioRecoveryState` classification, retry-after clamping, countdown gating & offline fallback recommendations
/// - WCAG AA (>= 4.5:1) contrast checks in Light & Dark across elevated glass cards and Reduce Transparency fallbacks
struct LioColdStartRecoveryTests {
    private static var sourcesURL: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // CJLioUserTests
            .deletingLastPathComponent() // Tests
            .deletingLastPathComponent() // CJShell
            .appendingPathComponent("Sources/CJLioUser")
    }

    // MARK: - 1. 8-Language Coverage & Copy Hygiene

    @Test func onboardingValueDeckCoversAllSevenLanguagesCleanly() {
        #expect(LioLanguage.allCases.count == 8)
        #expect(LioOnboardingValueDeck.cards.count == 3)

        for card in LioOnboardingValueDeck.cards {
            let englishTitle = card.title(for: .english)
            let englishBody = card.body(for: .english)

            for language in LioLanguage.allCases {
                let strings = [
                    card.eyebrow(for: language),
                    card.title(for: language),
                    card.body(for: language),
                    card.primaryActionTitle(for: language, isLast: false),
                    card.primaryActionTitle(for: language, isLast: true),
                    card.skipActionTitle(for: language)
                ]
                for value in strings {
                    let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
                    #expect(!trimmed.isEmpty, "Empty onboarding copy for \(card.id) / \(language.rawValue)")
                    #expect(trimmed == value, "Untrimmed onboarding copy for \(card.id) / \(language.rawValue)")
                    #expect(
                        LioColdStartCopySafety.violations(in: value).isEmpty,
                        "Forbidden token in \(card.id)/\(language.rawValue): \(value)"
                    )
                }
                if language != .english {
                    #expect(card.title(for: language) != englishTitle, "Untranslated title for \(card.id)/\(language.rawValue)")
                    #expect(card.body(for: language) != englishBody, "Untranslated body for \(card.id)/\(language.rawValue)")
                }
            }
        }
    }

    @Test func permissionPrePromptCopyCoversAllSevenLanguagesAndAllContextualScenes() {
        let scenes: [LioPermissionScene] = [
            .nearbyPlaceLookup,
            .taxiPickupPin,
            .tripStopNavigation,
            .attractionBookingReminder,
            .arrivalChecklistReminder,
            .visaStayExpiryReminder
        ]
        for scene in scenes {
            let permission = scene.allowedPermission!
            let copy = LioPermissionPrePromptCopy(permission: permission, scene: scene)
            let englishReason = copy.reason(for: .english)
            for language in LioLanguage.allCases {
                let values = [
                    copy.title(for: language),
                    copy.reason(for: language),
                    copy.privacyNote(for: language),
                    copy.allowTitle(for: language),
                    copy.notNowTitle(for: language)
                ]
                for value in values {
                    #expect(!value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    #expect(LioColdStartCopySafety.violations(in: value).isEmpty, "Forbidden token in \(scene)/\(language): \(value)")
                }
                if language != .english {
                    #expect(copy.reason(for: language) != englishReason, "Untranslated reason for \(scene)/\(language.rawValue)")
                }
            }
        }
    }

    @Test func recoveryStatesCoverAllSevenLanguagesWithoutRawErrorsOrJargon() {
        for state in LioRecoveryState.sampleCases {
            let descriptor = state.descriptor(for: .english)
            let englishTitle = descriptor.title(for: .english)
            let englishMessage = descriptor.message(for: .english)

            for language in LioLanguage.allCases {
                let values = [
                    descriptor.badge(for: language),
                    descriptor.title(for: language),
                    descriptor.message(for: language),
                    descriptor.offlineSectionTitle(for: language),
                    descriptor.retryTitle(for: language, remainingSeconds: 0),
                    descriptor.retryTitle(for: language, remainingSeconds: 15)
                ]
                for value in values {
                    let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
                    #expect(!trimmed.isEmpty, "Empty recovery copy for \(state)/\(language.rawValue)")
                    #expect(
                        LioColdStartCopySafety.violations(in: value).isEmpty,
                        "Raw error/jargon leaked in \(state)/\(language.rawValue): \(value)"
                    )
                }
                if state == .rateLimited(retryAfterSeconds: 30) {
                    #expect(descriptor.retryTitle(for: language, remainingSeconds: 15).contains("15s"))
                }
                if language != .english {
                    #expect(descriptor.title(for: language) != englishTitle)
                    #expect(descriptor.message(for: language) != englishMessage)
                }
                for tool in descriptor.recommendedOfflineTools {
                    let title = tool.title(for: language)
                    let subtitle = tool.subtitle(for: language)
                    #expect(!title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    #expect(!subtitle.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    #expect(LioColdStartCopySafety.violations(in: title).isEmpty)
                    #expect(LioColdStartCopySafety.violations(in: subtitle).isEmpty)
                }
            }
        }
    }

    @Test func unsupportedLanguageTagsFallBackToEnglishNotChinese() {
        let unsupported = ["ar", "pt-BR", "zh-Hant", "zh-TW", "zh-HK", "", "xx-YY"]
        let state = LioRecoveryState.budgetPaused.descriptor(for: .english)
        for tag in unsupported {
            let normalized = LioLanguage(normalizing: tag)
            #expect(normalized == .english, "Expected .english fallback for '\(tag)'")
            #expect(state.title(for: normalized) == state.title(for: .english))
            #expect(state.title(for: normalized) != state.title(for: .chinese))
        }
        #expect(LioLanguage(normalizing: "de-DE") == .german)
        #expect(LioColdStartCopySafety.violations(in: "Todo lo offline sigue disponible.").isEmpty)
        #expect(LioColdStartCopySafety.violations(in: "TODO: replace copy").contains("TODO"))
        #expect(LioColdStartCopySafety.violations(in: "Error 503 service_budget_paused").contains("503"))
        #expect(LioColdStartCopySafety.violations(in: "free_daily_quota_exceeded").contains("free_daily_quota_exceeded"))
        #expect(LioColdStartCopySafety.violations(in: "free_rpm_limit_exceeded").contains("free_rpm_limit_exceeded"))
    }

    // MARK: - 2. Permission Timing Guard State Machine

    @Test func coldStartAndOnboardingScenesAlwaysBlockLocationAndNotifications() {
        var guardState = LioPermissionTimingGuard()
        let now = Date(timeIntervalSince1970: 1_766_600_000)

        for scene in [LioPermissionScene.coldLaunchFirstScreen, .onboardingValueShowcase] {
            for permission in LioProtectedPermission.allCases {
                let direct = guardState.requestDirectSystemPrompt(permission, scene: scene, now: now)
                let prePrompt = guardState.beginPrePrompt(permission, scene: scene, now: now)
                let consent = guardState.recordUserConsent(permission, scene: scene, accepted: true, now: now)
                let dispatched = guardState.markSystemPromptDispatched(permission, scene: scene)
                #expect(direct == .blockedColdStart)
                #expect(prePrompt == .blockedColdStart)
                #expect(consent == .blockedColdStart)
                #expect(!guardState.canPresentSystemPrompt(for: permission, in: scene))
                #expect(!dispatched)
                #expect(guardState.state(for: permission) == .idle)
            }
        }
    }

    @Test func contextualScenesRequirePrePromptAndExplicitUserConsent() {
        var guardState = LioPermissionTimingGuard(declineCooldown: 600)
        let t0 = Date(timeIntervalSince1970: 1_766_600_000)

        // Mismatched scene is blocked without changing state.
        let wrongNotif = guardState.beginPrePrompt(.notifications, scene: .taxiPickupPin, now: t0)
        let wrongLoc = guardState.beginPrePrompt(.locationWhenInUse, scene: .visaStayExpiryReminder, now: t0)
        #expect(wrongNotif == .blockedWrongScene)
        #expect(wrongLoc == .blockedWrongScene)
        #expect(guardState.state(for: .notifications) == .idle)
        #expect(guardState.state(for: .locationWhenInUse) == .idle)

        // Direct system request never jumps straight to `.allowSystemPrompt`.
        let directDecision = guardState.requestDirectSystemPrompt(.locationWhenInUse, scene: .taxiPickupPin, now: t0)
        guard case .showPrePrompt(let copy) = directDecision else {
            Issue.record("Expected .showPrePrompt, got \(directDecision)")
            return
        }
        #expect(copy.permission == .locationWhenInUse)
        #expect(copy.scene == .taxiPickupPin)
        #expect(!guardState.canPresentSystemPrompt(for: .locationWhenInUse, in: .taxiPickupPin))

        // Consent for a different scene cannot unlock the system prompt.
        let mismatchedConsent = guardState.recordUserConsent(.locationWhenInUse, scene: .nearbyPlaceLookup, accepted: true, now: t0)
        guard case .showPrePrompt = mismatchedConsent else {
            Issue.record("Expected pre-prompt refresh on mismatched active scene")
            return
        }
        #expect(!guardState.canPresentSystemPrompt(for: .locationWhenInUse, in: .nearbyPlaceLookup))

        // Explicit acceptance for the matching presented scene unlocks a single OS prompt dispatch.
        let approved = guardState.recordUserConsent(.locationWhenInUse, scene: .nearbyPlaceLookup, accepted: true, now: t0)
        #expect(approved == .allowSystemPrompt)
        #expect(guardState.canPresentSystemPrompt(for: .locationWhenInUse, in: .nearbyPlaceLookup))
        let firstDispatch = guardState.markSystemPromptDispatched(.locationWhenInUse, scene: .nearbyPlaceLookup)
        let secondDispatch = guardState.markSystemPromptDispatched(.locationWhenInUse, scene: .nearbyPlaceLookup)
        let afterDispatch = guardState.beginPrePrompt(.locationWhenInUse, scene: .taxiPickupPin, now: t0)
        #expect(firstDispatch)
        #expect(!secondDispatch)
        #expect(afterDispatch == .alreadyDispatched)

        // Notification permission remains independent.
        let notifPrompt = guardState.beginPrePrompt(.notifications, scene: .attractionBookingReminder, now: t0)
        guard case .showPrePrompt = notifPrompt else {
            Issue.record("Expected notification pre-prompt to remain available")
            return
        }
        let declineDecision = guardState.recordUserConsent(.notifications, scene: .attractionBookingReminder, accepted: false, now: t0)
        #expect(declineDecision == .blockedCooldown(retryAt: t0.addingTimeInterval(600)))
        #expect(!guardState.canPresentSystemPrompt(for: .notifications, in: .attractionBookingReminder))
        let duringCooldown = guardState.beginPrePrompt(.notifications, scene: .visaStayExpiryReminder, now: t0.addingTimeInterval(599))
        #expect(duringCooldown == .blockedCooldown(retryAt: t0.addingTimeInterval(600)))

        // After cooldown elapses, pre-prompt is allowed again.
        let afterCooldown = guardState.beginPrePrompt(.notifications, scene: .visaStayExpiryReminder, now: t0.addingTimeInterval(601))
        guard case .showPrePrompt = afterCooldown else {
            Issue.record("Expected notification pre-prompt after cooldown expiry")
            return
        }

        // Settings reset restores idle.
        guardState.resetForSettings(.locationWhenInUse)
        #expect(guardState.state(for: .locationWhenInUse) == .idle)
    }

    @Test func decliningAfterReadyToRequestSystemClearsApprovalAndEntersCooldown() {
        var guardState = LioPermissionTimingGuard(declineCooldown: 600)
        let t0 = Date(timeIntervalSince1970: 1_766_600_000)

        let prompt = guardState.beginPrePrompt(.locationWhenInUse, scene: .nearbyPlaceLookup, now: t0)
        guard case .showPrePrompt = prompt else {
            Issue.record("Expected .showPrePrompt, got \(prompt)")
            return
        }
        #expect(guardState.recordUserConsent(.locationWhenInUse, scene: .nearbyPlaceLookup, accepted: true, now: t0) == .allowSystemPrompt)
        #expect(guardState.canPresentSystemPrompt(for: .locationWhenInUse, in: .nearbyPlaceLookup))

        let declined = guardState.recordUserConsent(.locationWhenInUse, scene: .nearbyPlaceLookup, accepted: false, now: t0)
        let retryAt = t0.addingTimeInterval(600)
        #expect(declined == .blockedCooldown(retryAt: retryAt))
        #expect(guardState.state(for: .locationWhenInUse) == .declinedByUser(scene: .nearbyPlaceLookup, cooledDownUntil: retryAt))
        #expect(!guardState.canPresentSystemPrompt(for: .locationWhenInUse, in: .nearbyPlaceLookup))
    }

    // MARK: - 3. Recovery State Classification, Clamping & Offline Fallback Tools

    @Test func retryAfterClampingAndHeaderParsingAreSafe() {
        #expect(LioRecoveryTiming.clampedRetryAfterSeconds(nil) == 30)
        #expect(LioRecoveryTiming.clampedRetryAfterSeconds(-10) == 5)
        #expect(LioRecoveryTiming.clampedRetryAfterSeconds(0) == 5)
        #expect(LioRecoveryTiming.clampedRetryAfterSeconds(4) == 5)
        #expect(LioRecoveryTiming.clampedRetryAfterSeconds(5) == 5)
        #expect(LioRecoveryTiming.clampedRetryAfterSeconds(45) == 45)
        #expect(LioRecoveryTiming.clampedRetryAfterSeconds(300) == 300)
        #expect(LioRecoveryTiming.clampedRetryAfterSeconds(99_999) == 300)

        #expect(LioRecoveryTiming.parseRetryAfterHeader(" 42 ") == 42)
        #expect(LioRecoveryTiming.parseRetryAfterHeader("Wed, 21 Oct 2026 07:28:00 GMT") == nil)
        #expect(LioRecoveryTiming.parseRetryAfterHeader("-12") == nil)
        #expect(LioRecoveryTiming.parseRetryAfterHeader("99999999999999999999999") == nil)

        #expect(LioRecoveryTiming.formattedCountdown(seconds: -3) == "0s")
        #expect(LioRecoveryTiming.formattedCountdown(seconds: 15) == "15s")
        #expect(LioRecoveryTiming.formattedCountdown(seconds: 65) == "1:05")
        #expect(LioRecoveryTiming.formattedCountdown(seconds: 300) == "5:00")
    }

    @Test func recoveryClassificationMapsErrorsAndSurfacesCoreOfflineTools() {
        #expect(LioRecoveryState.classify(httpStatus: 503, errorCode: "service_budget_paused", isOffline: true) == .offline)
        #expect(LioRecoveryState.classify(httpStatus: 503, errorCode: "service_budget_paused") == .budgetPaused)
        #expect(LioRecoveryState.classify(httpStatus: 503) == .serviceDegraded)
        #expect(LioRecoveryState.classify(httpStatus: 502) == .serviceDegraded)
        #expect(LioRecoveryState.classify(httpStatus: 429, retryAfterHeader: "2") == .rateLimited(retryAfterSeconds: 5))
        #expect(LioRecoveryState.classify(httpStatus: 429, retryAfterHeader: "900") == .rateLimited(retryAfterSeconds: 300))
        #expect(LioRecoveryState.classify(httpStatus: 429, retryAfterHeader: "invalid") == .rateLimited(retryAfterSeconds: 30))
        #expect(LioRecoveryState.classify(httpStatus: 429, errorCode: "free_daily_quota_exceeded") == .freeQuotaExhausted)
        #expect(LioRecoveryState.classify(httpStatus: 429, errorCode: "free_rpm_limit_exceeded") == .rateLimited(retryAfterSeconds: 30))
        #expect(LioRecoveryState.classify(httpStatus: nil, errorCode: "free_rpm_limit_exceeded") == .rateLimited(retryAfterSeconds: 30))
        #expect(LioRecoveryState.classify(httpStatus: 429, errorCode: "free_quota_exhausted") == .freeQuotaExhausted)
        #expect(LioRecoveryState.classify(httpStatus: 200) == nil)
        #expect(LioRecoveryState.classify(httpStatus: 401) == nil)

        let coreTools: Set<LioOfflineFallbackTool> = [.driverCard, .allergyCard, .antiScamGuide, .visaStay240h]
        for state in LioRecoveryState.sampleCases {
            let descriptor = state.descriptor(for: .english)
            #expect(coreTools.isSubset(of: Set(descriptor.recommendedOfflineTools)), "Missing core offline tool for \(state)")
            if case .rateLimited = state {
                #expect(descriptor.showsCountdown)
                #expect(descriptor.initialCountdownSeconds == 30)
                #expect(!descriptor.retryAllowed(remainingSeconds: 1))
                #expect(descriptor.retryAllowed(remainingSeconds: 0))
            } else {
                #expect(!descriptor.showsCountdown)
                #expect(descriptor.initialCountdownSeconds == 0)
                #expect(descriptor.retryAllowed(remainingSeconds: 0))
            }
        }
        #expect(LioRecoveryState.offline.descriptor(for: .english).recommendedOfflineTools.contains(.offlineMetroMap))
        #expect(LioRecoveryState.budgetPaused.descriptor(for: .english).recommendedOfflineTools.contains(.offlineMetroMap))
    }

    // MARK: - 4. WCAG AA Contrast & Accessibility Identifier Verification

    @Test func allLightAndDarkTextPairingsMeetWCAGAA() {
        let lightBase: UInt32 = 0xF7F2F1
        let lightRedPeak = LioColdStartPalette.blend(0xE0505E, alpha: 0.58, over: lightBase)
        let lightVioletPeak = LioColdStartPalette.blend(0x9466D6, alpha: 0.56, over: lightBase)
        let lightSurfaces: [(String, UInt32)] = [
            ("elevatedBase", LioColdStartPalette.blend(LioColdStartPalette.lightElevatedFill, alpha: LioColdStartPalette.elevatedFillOpacity, over: lightBase)),
            ("elevatedRedPeak", LioColdStartPalette.blend(LioColdStartPalette.lightElevatedFill, alpha: LioColdStartPalette.elevatedFillOpacity, over: lightRedPeak)),
            ("elevatedVioletPeak", LioColdStartPalette.blend(LioColdStartPalette.lightElevatedFill, alpha: LioColdStartPalette.elevatedFillOpacity, over: lightVioletPeak)),
            ("opaqueFallback", LioColdStartPalette.lightSurface),
            ("surfaceSunken", LioColdStartPalette.lightSurfaceSunken)
        ]
        let lightTexts: [(String, UInt32)] = [
            ("ink", LioColdStartPalette.lightInk),
            ("inkSecondary", LioColdStartPalette.lightInkSecondary),
            ("vermilion", LioColdStartPalette.lightVermilion),
            ("jade", LioColdStartPalette.lightJade),
            ("gold", LioColdStartPalette.lightGold),
            ("porcelain", LioColdStartPalette.lightPorcelain)
        ]
        for (surfaceName, surface) in lightSurfaces {
            for (textName, text) in lightTexts {
                let ratio = LioColdStartPalette.contrastRatio(text, surface)
                #expect(ratio >= LioColdStartPalette.wcagAAMinimumContrast, "Light \(textName) on \(surfaceName) = \(ratio)")
            }
        }
        #expect(
            LioColdStartPalette.contrastRatio(LioColdStartPalette.lightOnVermilion, LioColdStartPalette.lightVermilion)
                >= LioColdStartPalette.wcagAAMinimumContrast
        )

        let darkBase: UInt32 = 0x1A1420
        let darkRedPeak = LioColdStartPalette.blend(0xE0505E, alpha: 0.38, over: darkBase)
        let darkVioletPeak = LioColdStartPalette.blend(0x9466D6, alpha: 0.44, over: darkBase)
        let darkSurfaces: [(String, UInt32)] = [
            ("elevatedBase", LioColdStartPalette.blend(LioColdStartPalette.darkElevatedFill, alpha: LioColdStartPalette.elevatedFillOpacity, over: darkBase)),
            ("elevatedRedPeak", LioColdStartPalette.blend(LioColdStartPalette.darkElevatedFill, alpha: LioColdStartPalette.elevatedFillOpacity, over: darkRedPeak)),
            ("elevatedVioletPeak", LioColdStartPalette.blend(LioColdStartPalette.darkElevatedFill, alpha: LioColdStartPalette.elevatedFillOpacity, over: darkVioletPeak)),
            ("opaqueFallback", LioColdStartPalette.darkElevatedFill),
            ("surfaceSunken", LioColdStartPalette.darkSurfaceSunken)
        ]
        let darkTexts: [(String, UInt32)] = [
            ("ink", LioColdStartPalette.darkInk),
            ("inkSecondary", LioColdStartPalette.darkInkSecondary),
            ("vermilion", LioColdStartPalette.darkVermilion),
            ("jade", LioColdStartPalette.darkJade),
            ("gold", LioColdStartPalette.darkGold),
            ("porcelain", LioColdStartPalette.darkPorcelain)
        ]
        for (surfaceName, surface) in darkSurfaces {
            for (textName, text) in darkTexts {
                let ratio = LioColdStartPalette.contrastRatio(text, surface)
                #expect(ratio >= LioColdStartPalette.wcagAAMinimumContrast, "Dark \(textName) on \(surfaceName) = \(ratio)")
            }
        }
        #expect(
            LioColdStartPalette.contrastRatio(LioColdStartPalette.darkOnVermilion, LioColdStartPalette.darkVermilion)
                >= LioColdStartPalette.wcagAAMinimumContrast
        )
    }

    @Test func requiredIdentifiersAndWaveU1AdoptionArePresent() throws {
        #expect(LioColdStartIdentifiers.valueCard == "lio.onboarding.value.card")
        #expect(LioColdStartIdentifiers.recoveryCard == "lio.recovery.card")
        #expect(LioColdStartIdentifiers.recoveryRetry == "lio.recovery.retry")
        #expect(LioColdStartIdentifiers.recoveryOfflineTools == "lio.recovery.offline-tools")

        let viewURL = Self.sourcesURL.appendingPathComponent("Onboarding/LioColdStartRecoveryView.swift")
        let source = try String(contentsOf: viewURL, encoding: .utf8)
        #expect(source.contains(".lioElevatedCard("))
        #expect(source.contains("LioPressableCardStyle("))
        #expect(source.contains(".lioNumericStyle("))
        #expect(source.contains("accessibilityReduceMotion"))
        #expect(source.contains("accessibilityReduceTransparency"))
        #expect(source.contains("dynamicTypeSize.isAccessibilitySize"))
        #expect(source.contains("LioColdStartIdentifiers.valueCard"))
        #expect(source.contains("LioColdStartIdentifiers.recoveryCard"))
        #expect(source.contains("LioColdStartIdentifiers.recoveryRetry"))
        #expect(source.contains("LioColdStartIdentifiers.recoveryOfflineTools"))
        #expect(!source.contains("service_budget_paused"))
        #expect(!source.contains("503"))
        #expect(!source.contains("429"))
    }
}
