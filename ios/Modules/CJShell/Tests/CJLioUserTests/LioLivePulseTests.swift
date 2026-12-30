import Foundation
import Testing
@testable import CJLioUser

/// Comprehensive tests for Build 114 Live Pulse (#2969 / #KB42):
/// - Closed 6-signal × 16-value taxonomy, zero free text, zero PII, zero amap_id/OSM
/// - Fail-closed feature switch & client transport
/// - Anti-fatigue throttling state machine (6h interval, 2/day cap, 2-dismiss -> 48h silence, cooldown, ShowCard 5s dwell, active PlacePage exemption)
/// - Encrypted offline outbox (FIFO cap 8, 20m queue_band TTL, 24h structural TTL, backup exclusion)
/// - Companion overlay expiry filtering (max 2 pills, expired 3h queue hidden)
/// - Exhaustive 8-language parity (+ Russian CLDR plurals, zero placeholders, medical 120 hotline)
struct LioLivePulseTests {
    private actor MockTransport: LioLivePulseTransport {
        var nextSubmitResults: [LioLivePulseSubmitResult]
        var undoResult: Bool = true
        var resetResult: Bool = true
        var summariesByID: [String: LioLivePulsePlaceOverlay] = [:]
        private(set) var submitted: [LioLivePulseSubmission] = []
        private(set) var undoneEventIDs: [String] = []
        private(set) var resetCount: Int = 0

        init(results: [LioLivePulseSubmitResult]) {
            self.nextSubmitResults = results
        }

        func submitVote(_ submission: LioLivePulseSubmission) async -> LioLivePulseSubmitResult {
            submitted.append(submission)
            if nextSubmitResults.isEmpty {
                return .queuedOffline
            }
            return nextSubmitResults.removeFirst()
        }

        func undoVote(eventID: String, undoToken: String) async -> Bool {
            undoneEventIDs.append(eventID)
            return undoResult
        }

        func resetIdentitySalt() async -> Bool {
            resetCount += 1
            return resetResult
        }

        func fetchSummaries(placeIDs: [String]) async -> [String: LioLivePulsePlaceOverlay] {
            summariesByID.filter { placeIDs.contains($0.key) }
        }
    }

    private let baseNow = Date(timeIntervalSince1970: 1_798_604_400) // 2026-12-30T04:20:00Z
    private let forbiddenPlaceholders = ["TODO", "TBD", "FIXME", "LOREM", "XXX", "{", "}", "</"]

    // MARK: - Feature Gate & Closed Taxonomy

    @Test func featureSwitchDefaultsFailClosed() {
        #expect(!LioLivePulseFeature.isEnabled(environment: [:]))
        #expect(!LioLivePulseFeature.isEnabled(environment: ["G2C_LIVE_PULSE_ENABLED": "0"]))
        #expect(!LioLivePulseFeature.isEnabled(environment: ["G2C_LIVE_PULSE_ENABLED": "off"]))
        #expect(!LioLivePulseFeature.isEnabled(environment: ["G2C_LIVE_PULSE_ENABLED": "true"]))
        #expect(LioLivePulseFeature.isEnabled(environment: ["G2C_LIVE_PULSE_ENABLED": "1"]))
        #expect(LioLivePulseFeature.isEnabled(environment: ["G2C_LIVE_PULSE_ENABLED": "on"]))
        #expect(LioLivePulseFeature.chinaMedicalEmergencyHotline == "120")
    }

    @Test func closedSixBySixteenTaxonomyAndZeroVendorIDs() throws {
        #expect(LioLivePulseSignalType.allCases.count == 6)
        #expect(LioLivePulseSignalValue.allCases.count == 16)
        let covered = Set(LioLivePulseSignalType.allCases.flatMap(\.allowedValues))
        #expect(covered == Set(LioLivePulseSignalValue.allCases))

        // Canonical place_id validation rejects Amap / Gaode / Autonavi / OSM
        #expect(LioLivePulsePlaceValidator.isValidCanonicalPlaceID("pl_bj_gugong"))
        #expect(LioLivePulsePlaceValidator.isValidCanonicalPlaceID("pl_sh_yuyuan_garden"))
        for bad in ["B000A83C36", "pl_bj_amap_gate", "pl_sh_gaode_1", "pl_gz_autonavi", "pl_bj_osm_node", "bad"] {
            #expect(!LioLivePulsePlaceValidator.isValidCanonicalPlaceID(bad), "Expected reject for \(bad)")
            #expect(throws: LioLivePulseValidationError.invalidPlaceID) {
                _ = try LioLivePulseSubmission(
                    placeID: bad,
                    signalType: .queueBand,
                    signalValue: .lt15m,
                    triggerSurface: .showCardDismiss
                )
            }
        }

        // Cross-signal mismatch rejected
        #expect(throws: LioLivePulseValidationError.signalValueMismatch) {
            _ = try LioLivePulseSubmission(
                placeID: "pl_bj_gugong",
                signalType: .queueBand,
                signalValue: .cardOK,
                triggerSurface: .showCardDismiss
            )
        }

        // Stale offline queue_band (>20m) rejected
        #expect(throws: LioLivePulseValidationError.staleOfflineSignal) {
            _ = try LioLivePulseSubmission(
                placeID: "pl_bj_gugong",
                signalType: .queueBand,
                signalValue: .lt15m,
                triggerSurface: .offlineOutboxFlush,
                clientQueuedAgeSeconds: 1201
            )
        }

        // Wire JSON contains strictly the 7 closed keys — zero GPS, zero free text, zero PII
        let sub = try LioLivePulseSubmission(
            placeID: "pl_bj_gugong",
            signalType: .foreignCardOK,
            signalValue: .cardOK,
            triggerSurface: .placePageStrip
        )
        let data = try JSONEncoder().encode(sub)
        let obj = try #require(JSONSerialization.jsonObject(with: data) as? [String: Any])
        #expect(Set(obj.keys) == [
            "schema_version",
            "place_id",
            "signal_type",
            "signal_value",
            "trigger_surface",
            "proximity_hint",
            "client_queued_age_seconds",
        ])
        #expect(obj["schema_version"] as? String == "live-pulse.1")
    }

    // MARK: - Anti-Fatigue Throttling State Machine

    @Test func antiFatigueThrottlingQuotasCooldownsAndExemptions() {
        var policy = LioLivePulsePromptPolicy()

        // Fail-closed when feature disabled
        #expect(
            policy.evaluate(
                placeID: "pl_bj_gugong",
                signalType: .queueBand,
                surface: .showCardDismiss,
                featureEnabled: false,
                now: baseNow
            ) == .suppress(.featureDisabled)
        )

        // ShowCard dwell nil or < 5s suppressed (fail-closed, P1-7); >= 5s allowed
        #expect(
            policy.evaluate(
                placeID: "pl_bj_gugong",
                signalType: .queueBand,
                surface: .showCardDismiss,
                featureEnabled: true,
                showCardDwellSeconds: nil,
                now: baseNow
            ) == .suppress(.showCardDwellTooShort)
        )
        #expect(
            policy.evaluate(
                placeID: "pl_bj_gugong",
                signalType: .queueBand,
                surface: .showCardDismiss,
                featureEnabled: true,
                showCardDwellSeconds: 4.9,
                now: baseNow
            ) == .suppress(.showCardDwellTooShort)
        )
        #expect(
            policy.evaluate(
                placeID: "pl_bj_gugong",
                signalType: .queueBand,
                surface: .showCardDismiss,
                featureEnabled: true,
                showCardDwellSeconds: 5.0,
                now: baseNow
            ) == .allow
        )

        // 1st passive prompt shown -> suppressed for 6h on passive surfaces
        policy.recordPassivePromptShown(at: baseNow)
        #expect(
            policy.evaluate(
                placeID: "pl_bj_tiantan",
                signalType: .passportGateSmooth,
                surface: .tripsTodayCard,
                featureEnabled: true,
                now: baseNow.addingTimeInterval(5 * 3600)
            ) == .suppress(.sixHourIntervalActive)
        )

        // Active PlacePage strip is EXEMPT from passive 6h interval & daily cap
        #expect(
            policy.evaluate(
                placeID: "pl_bj_tiantan",
                signalType: .passportGateSmooth,
                surface: .placePageStrip,
                featureEnabled: true,
                now: baseNow.addingTimeInterval(60)
            ) == .allow
        )

        // After 6h, 2nd passive prompt allowed; after recording 2nd, 3rd within 24h hits daily cap
        let t6h = baseNow.addingTimeInterval(6 * 3600 + 1)
        #expect(
            policy.evaluate(
                placeID: "pl_bj_tiantan",
                signalType: .passportGateSmooth,
                surface: .tripsTodayCard,
                featureEnabled: true,
                now: t6h
            ) == .allow
        )
        policy.recordPassivePromptShown(at: t6h)
        #expect(
            policy.evaluate(
                placeID: "pl_bj_yiheyuan",
                signalType: .queueBand,
                surface: .menuOrderDismiss,
                featureEnabled: true,
                now: baseNow.addingTimeInterval(14 * 3600)
            ) == .suppress(.dailyCapReached)
        )

        // 2 consecutive dismissals -> 48h automatic quiet mode
        let nextDay = baseNow.addingTimeInterval(30 * 3600)
        policy.recordDismissal(at: nextDay)
        policy.recordDismissal(at: nextDay.addingTimeInterval(10))
        #expect(
            policy.evaluate(
                placeID: "pl_bj_yiheyuan",
                signalType: .queueBand,
                surface: .tripsTodayCard,
                featureEnabled: true,
                now: nextDay.addingTimeInterval(47 * 3600)
            ) == .suppress(.quietPeriodActive)
        )
        #expect(
            policy.evaluate(
                placeID: "pl_bj_yiheyuan",
                signalType: .queueBand,
                surface: .tripsTodayCard,
                featureEnabled: true,
                now: nextDay.addingTimeInterval(48 * 3600 + 60)
            ) == .allow
        )

        // Contribution sets local cooldown; undo clears it
        let tAfterQuiet = nextDay.addingTimeInterval(49 * 3600)
        policy.recordContribution(placeID: "pl_bj_gugong", signalType: .queueBand, at: tAfterQuiet)
        #expect(
            policy.evaluate(
                placeID: "pl_bj_gugong",
                signalType: .queueBand,
                surface: .placePageStrip,
                featureEnabled: true,
                now: tAfterQuiet.addingTimeInterval(600)
            ) == .suppress(.signalCooldownActive)
        )
        policy.clearContributionCooldown(placeID: "pl_bj_gugong", signalType: .queueBand)
        #expect(
            policy.evaluate(
                placeID: "pl_bj_gugong",
                signalType: .queueBand,
                surface: .placePageStrip,
                featureEnabled: true,
                now: tAfterQuiet.addingTimeInterval(600)
            ) == .allow
        )

        // User opt-out suppresses all passive prompts
        policy.setPromptsEnabled(false)
        #expect(
            policy.evaluate(
                placeID: "pl_bj_gugong",
                signalType: .queueBand,
                surface: .tripsTodayCard,
                featureEnabled: true,
                now: tAfterQuiet.addingTimeInterval(700)
            ) == .suppress(.userOptedOut)
        )
    }

    // MARK: - Encrypted Offline Outbox (Dead-Zone Paradox) & Client

    @Test func offlineQueueEnforcesFIFOCapAndTTLsAndBackupExclusion() async throws {
        let tmpDir = FileManager.default.temporaryDirectory
            .appendingPathComponent("lio-live-pulse-test-\(UUID().uuidString)", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: tmpDir) }
        let fileURL = tmpDir.appendingPathComponent("outbox.json")
        let storage = LioLivePulseFileQueueStorage(fileURL: fileURL)
        let queue = LioLivePulseOfflineQueue(storage: storage)

        // Enqueue 10 items -> FIFO cap keeps newest 8
        for i in 0..<10 {
            try await queue.enqueue(
                placeID: "pl_bj_site\(i)",
                signalType: .wifiOrSignalDeadZone,
                signalValue: .weakOrDeadZone,
                triggerSurface: .placePageStrip,
                at: baseNow.addingTimeInterval(TimeInterval(i))
            )
        }
        #expect(await queue.count() == 8)

        // Verify iCloud backup exclusion attribute is set
        let values = try fileURL.resourceValues(forKeys: [.isExcludedFromBackupKey])
        #expect(values.isExcludedFromBackup == true)

        // Verify stale queue_band (>20m) is silently dropped while structural signal (<24h) flushes
        await queue.clearAll()
        try await queue.enqueue(
            placeID: "pl_bj_gugong",
            signalType: .queueBand,
            signalValue: .gt45m,
            triggerSurface: .showCardDismiss,
            at: baseNow
        )
        try await queue.enqueue(
            placeID: "pl_bj_gugong",
            signalType: .wifiOrSignalDeadZone,
            signalValue: .weakOrDeadZone,
            triggerSurface: .placePageStrip,
            at: baseNow
        )

        let flushTime = baseNow.addingTimeInterval(25 * 60) // +25m: queue_band expired (>20m), dead_zone valid (<24h)
        actor Collector {
            var items: [LioLivePulseSubmission] = []
            func append(_ item: LioLivePulseSubmission) { items.append(item) }
        }
        let collector = Collector()
        let result = await queue.flush(at: flushTime) { sub in
            await collector.append(sub)
            return true
        }
        #expect(result.flushed == 1)
        #expect(result.droppedExpired == 1)
        #expect(result.remaining == 0)

        let sent = await collector.items
        #expect(sent.count == 1)
        #expect(sent[0].signalType == .wifiOrSignalDeadZone)
        #expect(sent[0].triggerSurface == .offlineOutboxFlush)
        #expect(sent[0].clientQueuedAgeSeconds == 1500)
    }

    @Test func offlineQueueFlushGuardsReentrancyClearAllAndConcurrentEnqueue() async throws {
        // P1-6: (a) Concurrent flush() does not double-send; (b) clearAll() during await never resurrects
        // cleared items to disk; (c) enqueue() during await is preserved after flush() finishes.
        let storage = LioLivePulseInMemoryQueueStorage()
        let queue = LioLivePulseOfflineQueue(storage: storage)
        try await queue.enqueue(
            placeID: "pl_bj_gugong",
            signalType: .foreignCardOK,
            signalValue: .cardOK,
            triggerSurface: .placePageStrip,
            at: baseNow
        )

        actor Gate {
            var sendCount: Int = 0
            private var startedContinuation: CheckedContinuation<Void, Never>?
            private var releaseContinuation: CheckedContinuation<Void, Never>?
            private var hasStarted = false
            private var isReleased = false

            func markStartedAndWait() async {
                sendCount += 1
                hasStarted = true
                startedContinuation?.resume()
                startedContinuation = nil
                if !isReleased {
                    await withCheckedContinuation { cont in
                        releaseContinuation = cont
                    }
                }
            }

            func waitUntilStarted() async {
                if hasStarted { return }
                await withCheckedContinuation { cont in
                    startedContinuation = cont
                }
            }

            func release() {
                isReleased = true
                releaseContinuation?.resume()
                releaseContinuation = nil
            }
        }

        // Case 1: Re-entrant flush() + concurrent enqueue() during suspended sender
        let gate1 = Gate()
        let firstFlush = Task {
            await queue.flush(at: baseNow.addingTimeInterval(30)) { _ in
                await gate1.markStartedAndWait()
                return true
            }
        }
        await gate1.waitUntilStarted()

        // Re-entrant flush returns immediately without invoking sender a second time
        let reentrantResult = await queue.flush(at: baseNow.addingTimeInterval(30)) { _ in
            await gate1.markStartedAndWait()
            return true
        }
        #expect(reentrantResult.flushed == 0)
        #expect(await gate1.sendCount == 1)

        // New item enqueued concurrently while flush is suspended MUST survive flush completion
        try await queue.enqueue(
            placeID: "pl_bj_tiantan",
            signalType: .wifiOrSignalDeadZone,
            signalValue: .weakOrDeadZone,
            triggerSurface: .placePageStrip,
            at: baseNow.addingTimeInterval(40)
        )
        await gate1.release()
        let r1 = await firstFlush.value
        #expect(r1.flushed == 1)
        #expect(r1.remaining == 1)
        let persistedAfterConcurrentEnqueue = try storage.loadItems()
        #expect(persistedAfterConcurrentEnqueue.count == 1)
        #expect(persistedAfterConcurrentEnqueue[0].placeID == "pl_bj_tiantan")

        // Case 2: clearAll() during suspended sender must NOT resurrect cleared item on resume
        let gate2 = Gate()
        let secondFlush = Task {
            await queue.flush(at: baseNow.addingTimeInterval(60)) { _ in
                await gate2.markStartedAndWait()
                return false
            }
        }
        await gate2.waitUntilStarted()
        await queue.clearAll()
        await gate2.release()
        _ = await secondFlush.value
        #expect(await queue.count() == 0)
        #expect((try storage.loadItems()).isEmpty)
    }

    @Test func promptBarConfirmationMessageSupportsOfflineNoticeAcrossEightLanguages() {
        // P2-15a: Prompt bar confirmation text switches cleanly when `isSavedOffline: true`
        for lang in LioLanguage.allCases {
            #expect(
                LioLivePulsePromptBar.confirmationMessage(savedOffline: true, language: lang)
                    == LioLivePulseCopy.queuedOfflineNotice(lang)
            )
            #expect(
                LioLivePulsePromptBar.confirmationMessage(savedOffline: false, language: lang)
                    == LioLivePulseCopy.thanksConfirmation(lang)
            )
        }
    }

    @Test func clientFailClosedAndOfflineFlushAndSaltReset() async throws {
        let transportDisabled = MockTransport(results: [])
        let disabledClient = LioLivePulseClient(transport: transportDisabled, featureEnabled: { false })
        let blocked = try await disabledClient.submit(
            placeID: "pl_bj_gugong",
            signalType: .foreignCardOK,
            signalValue: .cardOK,
            triggerSurface: .placePageStrip,
            at: baseNow
        )
        #expect(blocked == .featureDisabled)
        #expect(await transportDisabled.submitted.isEmpty)

        // When offline, vote is enqueued; on reconnect flush sends it
        let okResp = LioLivePulseVoteResponse(
            outcome: "recorded",
            eventID: "lpv_" + String(repeating: "a", count: 32),
            placeID: "pl_bj_gugong",
            signalType: .wifiOrSignalDeadZone,
            signalValue: .weakOrDeadZone,
            undoToken: "tok1234567890123456"
        )
        let transport = MockTransport(results: [.queuedOffline, .recorded(okResp)])
        let client = LioLivePulseClient(transport: transport, featureEnabled: { true })

        let first = try await client.submit(
            placeID: "pl_bj_gugong",
            signalType: .wifiOrSignalDeadZone,
            signalValue: .weakOrDeadZone,
            triggerSurface: .placePageStrip,
            at: baseNow
        )
        #expect(first == .queuedOffline)
        #expect(await client.pendingOfflineCount() == 1)

        let flushed = await client.flushOfflineQueue(at: baseNow.addingTimeInterval(120))
        #expect(flushed.flushed == 1)
        #expect(await client.pendingOfflineCount() == 0)

        #expect(await client.undo(eventID: "lpv_" + String(repeating: "a", count: 32), undoToken: "tok1234567890123456"))
        #expect(await client.resetIdentitySalt())
        #expect(await transport.resetCount == 1)
    }

    // MARK: - Companion Overlay Expiry Filtering

    @Test func overlayDropsExpiredQueuePillAndCapsAtTwo() {
        let expiredQueue = LioLivePulsePill(
            signalType: .queueBand,
            badgeState: .verifiedConsensus,
            dominantValue: .lt15m,
            tone: .positive,
            independentN: 5,
            observedBucketUTC: baseNow.addingTimeInterval(-4 * 3600),
            expiresAt: baseNow.addingTimeInterval(-3600)
        )
        let freshClosure = LioLivePulsePill(
            signalType: .venueUnexpectedlyClosed,
            badgeState: .alertCaution,
            dominantValue: .unexpectedlyClosed,
            tone: .caution,
            independentN: 2,
            observedBucketUTC: baseNow.addingTimeInterval(-600),
            expiresAt: baseNow.addingTimeInterval(20 * 3600)
        )
        let freshGate = LioLivePulsePill(
            signalType: .passportGateSmooth,
            badgeState: .verifiedConsensus,
            dominantValue: .directScanOK,
            tone: .positive,
            independentN: 10,
            observedBucketUTC: baseNow.addingTimeInterval(-3600),
            expiresAt: baseNow.addingTimeInterval(30 * 86_400)
        )
        let freshCard = LioLivePulsePill(
            signalType: .foreignCardOK,
            badgeState: .verifiedConsensus,
            dominantValue: .cardOK,
            tone: .positive,
            independentN: 8,
            observedBucketUTC: baseNow.addingTimeInterval(-3600),
            expiresAt: baseNow.addingTimeInterval(60 * 86_400)
        )
        let placeOverlay = LioLivePulsePlaceOverlay(
            placeID: "pl_bj_gugong",
            verifiedThisWeek: true,
            weeklyTravelerCount: 10,
            pills: [freshCard, expiredQueue, freshGate, freshClosure]
        )
        let active = placeOverlay.activePills(at: baseNow)
        #expect(active.count == 2)
        // Sorted by urgency: closure > passport_gate (expired queue dropped, card capped at 2)
        #expect(active[0].signalType == .venueUnexpectedlyClosed)
        #expect(active[1].signalType == .passportGateSmooth)
    }

    // MARK: - Complete 8-Language Localization Parity

    @Test func allEightLanguagesAreCompleteDistinctAndPlaceholderFree() {
        #expect(LioLanguage.allCases.count == 8)

        func verifyClean(_ text: String, context: String) {
            let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
            #expect(!trimmed.isEmpty, "Empty string for \(context)")
            let upper = trimmed.uppercased()
            for token in forbiddenPlaceholders {
                #expect(!upper.contains(token), "Placeholder '\(token)' in \(context): \(text)")
            }
        }

        for lang in LioLanguage.allCases {
            verifyClean(LioLivePulseCopy.verifiedThisWeek(lang), context: "verified.\(lang.wireCode)")
            verifyClean(LioLivePulseCopy.travelerVerified30d(lang), context: "verified30.\(lang.wireCode)")
            verifyClean(LioLivePulseCopy.communityNonOfficialFootnote(lang), context: "footnote.\(lang.wireCode)")
            verifyClean(LioLivePulseCopy.shareCheckButton(lang), context: "share.\(lang.wireCode)")
            verifyClean(LioLivePulseCopy.thanksConfirmation(lang), context: "thanks.\(lang.wireCode)")
            verifyClean(LioLivePulseCopy.queuedOfflineNotice(lang), context: "offline.\(lang.wireCode)")
            verifyClean(LioLivePulseCopy.undoAction(lang), context: "undo.\(lang.wireCode)")
            verifyClean(LioLivePulseCopy.dismissAccessibilityLabel(lang), context: "dismiss.\(lang.wireCode)")
            verifyClean(LioLivePulseCopy.privacyToggleTitle(lang), context: "privacy.\(lang.wireCode)")
            verifyClean(LioLivePulseCopy.resetAnonymousIDTitle(lang), context: "reset.\(lang.wireCode)")
            let med = LioLivePulseCopy.medicalEmergencyFootnote(lang)
            verifyClean(med, context: "medical.\(lang.wireCode)")
            #expect(med.contains("120"), "Medical footnote missing 120 hotline in \(lang.wireCode)")

            for st in LioLivePulseSignalType.allCases {
                let q = LioLivePulseCopy.promptQuestion(for: st, language: lang)
                verifyClean(q, context: "q.\(st.rawValue).\(lang.wireCode)")
                if lang != .english {
                    #expect(q != LioLivePulseCopy.promptQuestion(for: st, language: .english))
                }
            }
            for sv in LioLivePulseSignalValue.allCases {
                verifyClean(LioLivePulseCopy.chipLabel(for: sv, language: lang), context: "chip.\(sv.rawValue).\(lang.wireCode)")
                let pill = LioLivePulseCopy.badgePillLabel(for: sv, language: lang)
                verifyClean(pill, context: "pill.\(sv.rawValue).\(lang.wireCode)")
                if lang != .english {
                    #expect(pill != LioLivePulseCopy.badgePillLabel(for: sv, language: .english))
                }
            }
        }

        // Russian CLDR 3-form plural verification (1 / 2 / 5)
        #expect(LioLivePulseCopy.travelerReportsCount(1, language: .russian) == "1 путешественник")
        #expect(LioLivePulseCopy.travelerReportsCount(2, language: .russian) == "2 путешественника")
        #expect(LioLivePulseCopy.travelerReportsCount(5, language: .russian) == "5 путешественников")
        #expect(LioLivePulseCopy.travelerReportsCount(21, language: .russian) == "21 путешественник")
    }
}
