import Foundation
import Testing
@testable import CJLioUser

/// Build 110 B110-4 — `LioCriticalAlarmScheduler` unit tests (Refs #35, #3651):
/// - Time-zone-safe `Asia/Shanghai` arithmetic (Palace Museum 7d 20:00 CST - 3m -> 19:57 CST, HSR -30m)
///   invariant across any device time zone / DST offset
/// - iOS 26 `AlarmKit` primary path vs automatic graceful `UNUserNotificationCenter` fallback
/// - Zero-PII & valid transit code validation (fail-closed)
/// - Account-scoped cancellation and sign-out / deletion purge isolation
/// - 7-language localized copy completeness with zero placeholders
struct LioCriticalAlarmSchedulerTests {
    private actor MockAlarmKitBackend: LioAlarmKitBackend {
        nonisolated let isSupportedOnCurrentOS: Bool
        var authResult: LioAlarmKitAuthResult
        var scheduleError: Error?
        var scheduled: [LioCriticalAlarmRequest] = []
        var cancelledUUIDs: [UUID] = []

        init(
            isSupported: Bool = true,
            authResult: LioAlarmKitAuthResult = .authorized,
            scheduleError: Error? = nil
        ) {
            self.isSupportedOnCurrentOS = isSupported
            self.authResult = authResult
            self.scheduleError = scheduleError
        }

        func requestAuthorization() async -> LioAlarmKitAuthResult {
            authResult
        }

        func schedule(_ request: LioCriticalAlarmRequest) async throws {
            if let scheduleError {
                throw scheduleError
            }
            scheduled.append(request)
        }

        func cancel(alarmUUID: UUID) async {
            cancelledUUIDs.append(alarmUUID)
        }
    }

    private actor MockFallbackNotificationBackend: LioFallbackNotificationBackend {
        var authorized: Bool
        var scheduleError: Error?
        var scheduled: [LioCriticalAlarmRequest] = []
        var cancelledIDs: [String] = []
        var pending: Set<String> = []

        init(authorized: Bool = true, scheduleError: Error? = nil, pending: Set<String> = []) {
            self.authorized = authorized
            self.scheduleError = scheduleError
            self.pending = pending
        }

        func requestAuthorization() async -> Bool {
            authorized
        }

        func schedule(_ request: LioCriticalAlarmRequest) async throws {
            if let scheduleError {
                throw scheduleError
            }
            scheduled.append(request)
            pending.insert(request.identifier)
        }

        func cancel(identifier: String) async {
            cancelledIDs.append(identifier)
            pending.remove(identifier)
        }

        func pendingIdentifiers() async -> Set<String> {
            pending
        }
    }

    private struct StubAlarmError: LocalizedError {
        let errorDescription: String?
    }

    // MARK: - 1. Asia/Shanghai Time-Zone Safe Arithmetic (Palace Museum & HSR)

    @Test func palaceMuseumTicketDropComputesExactBeijing1957SevenDaysPriorRegardlessOfTimeZone() throws {
        // Visit date: 2026-10-15 Beijing time -> 7 days prior is 2026-10-08 20:00:00+08:00 (12:00:00 UTC)
        // Fire time (3 minutes early): 2026-10-08 19:57:00+08:00 (11:57:00 UTC).
        let now = try #require(LioBeijingAlarmClock.date(year: 2026, month: 10, day: 1, hour: 9, minute: 0))
        let request = try LioCriticalAlarmRequest.palaceMuseumTicketDrop(
            visitYear: 2026,
            visitMonth: 10,
            visitDay: 15,
            leadMinutes: 3,
            language: .english,
            now: now
        )

        let releaseParts = LioBeijingAlarmClock.beijingComponents(from: request.eventDate)
        #expect(releaseParts.year == 2026)
        #expect(releaseParts.month == 10)
        #expect(releaseParts.day == 8)
        #expect(releaseParts.hour == 20)
        #expect(releaseParts.minute == 0)

        let fireParts = LioBeijingAlarmClock.beijingComponents(from: request.fireDate)
        #expect(fireParts.year == 2026)
        #expect(fireParts.month == 10)
        #expect(fireParts.day == 8)
        #expect(fireParts.hour == 19)
        #expect(fireParts.minute == 57)

        // Verify exact UTC equivalence (independent of US DST / Europe / Japan device time zones).
        var utcCal = Calendar(identifier: .gregorian)
        utcCal.timeZone = TimeZone(secondsFromGMT: 0)!
        let utcFire = utcCal.dateComponents([.year, .month, .day, .hour, .minute], from: request.fireDate)
        #expect(utcFire.year == 2026)
        #expect(utcFire.month == 10)
        #expect(utcFire.day == 8)
        #expect(utcFire.hour == 11)
        #expect(utcFire.minute == 57)

        // Verify same instant viewed from America/New_York during EDT (UTC-4): 07:57 AM EDT.
        var nyCal = Calendar(identifier: .gregorian)
        nyCal.timeZone = try #require(TimeZone(identifier: "America/New_York"))
        let nyFire = nyCal.dateComponents([.year, .month, .day, .hour, .minute], from: request.fireDate)
        #expect(nyFire.hour == 7)
        #expect(nyFire.minute == 57)

        // Cross-month boundary check: visit 2026-05-03 -> 7 days prior is 2026-04-26 19:57 CST.
        let aprilNow = try #require(LioBeijingAlarmClock.date(year: 2026, month: 4, day: 20, hour: 10, minute: 0))
        let crossMonth = try LioCriticalAlarmRequest.palaceMuseumTicketDrop(
            visitYear: 2026,
            visitMonth: 5,
            visitDay: 3,
            now: aprilNow
        )
        let crossParts = LioBeijingAlarmClock.beijingComponents(from: crossMonth.fireDate)
        #expect(crossParts.year == 2026)
        #expect(crossParts.month == 4)
        #expect(crossParts.day == 26)
        #expect(crossParts.hour == 19)
        #expect(crossParts.minute == 57)
    }

    @Test func hsrDepartureComputesExactMinus30MinutesInBeijingTimeAcrossMidnightBoundary() throws {
        // Train G12 departing 00:15 CST on 2026-10-15 -> fires 30 minutes prior at 2026-10-14 23:45 CST!
        let now = try #require(LioBeijingAlarmClock.date(year: 2026, month: 10, day: 14, hour: 12, minute: 0))
        let request = try LioCriticalAlarmRequest.hsrDeparture(
            trainCode: "G12",
            departureStation: "Shanghai Hongqiao",
            year: 2026,
            month: 10,
            day: 15,
            departureHour: 0,
            departureMinute: 15,
            leadMinutes: 30,
            language: .chinese,
            now: now
        )

        let fireParts = LioBeijingAlarmClock.beijingComponents(from: request.fireDate)
        #expect(fireParts.year == 2026)
        #expect(fireParts.month == 10)
        #expect(fireParts.day == 14)
        #expect(fireParts.hour == 23)
        #expect(fireParts.minute == 45)
        #expect(request.kind == .hsrDeparture)
        #expect(request.deepLinkURL == LioLiveActivityDeepLink.transitCountdown)
        #expect(request.title.contains("G12"))
    }

    // MARK: - 2. Fail-Closed Validation (Past Fire Date, Invalid Train Code, PII)

    @Test func rejectsPastFireDatesInvalidTransitCodesAndSensitivePII() throws {
        let pastNow = try #require(LioBeijingAlarmClock.date(year: 2026, month: 10, day: 10, hour: 12, minute: 0))
        #expect(throws: LioCriticalAlarmValidationError.pastFireDate) {
            _ = try LioCriticalAlarmRequest.palaceMuseumTicketDrop(
                visitYear: 2026,
                visitMonth: 10,
                visitDay: 15, // release was Oct 8 -> already past!
                now: pastNow
            )
        }

        // Passport number masquerading as train code must be rejected.
        let futureNow = try #require(LioBeijingAlarmClock.date(year: 2026, month: 10, day: 1, hour: 8, minute: 0))
        #expect(throws: LioCriticalAlarmValidationError.invalidTransitCode) {
            _ = try LioCriticalAlarmRequest.hsrDeparture(
                trainCode: "E12345678",
                year: 2026,
                month: 10,
                day: 15,
                departureHour: 9,
                departureMinute: 0,
                now: futureNow
            )
        }

        // PII inside station, uniqueKey, or post-truncation boundary must be rejected.
        #expect(throws: LioCriticalAlarmValidationError.containsSensitiveContent(field: "departureStation")) {
            _ = try LioCriticalAlarmRequest.hsrDeparture(
                trainCode: "G1234",
                departureStation: "Beijing South Room 1208",
                year: 2026,
                month: 10,
                day: 15,
                departureHour: 9,
                departureMinute: 0,
                now: futureNow
            )
        }

        let scope = LioAttractionReminderScope(account: "acct-validation")
        let futureEvent = futureNow.addingTimeInterval(7200)
        let futureFire = futureNow.addingTimeInterval(3600)

        // P2-3: PII inside uniqueKey must be rejected.
        #expect(throws: LioCriticalAlarmValidationError.containsSensitiveContent(field: "uniqueKey")) {
            _ = try LioCriticalAlarmRequest(
                scope: scope,
                uniqueKey: "palace-E12345678",
                kind: .officialVenueTicketDrop,
                eventDate: futureEvent,
                fireDate: futureFire,
                leadMinutes: 3,
                title: "Palace Museum",
                body: "Official channel release.",
                language: .english,
                deepLinkURL: LioLiveActivityDeepLink.attractionEntry,
                now: futureNow
            )
        }

        // P2-3: Truncation boundary (96 chars on title, 240 chars on body) must re-check PII after truncation.
        // 98 chars: 10-digit suffix doesn't match passportNumber pre-truncation,
        // but truncating to 96 chars turns it into an 8-digit passport number (`E12345678`).
        let titleEdge = String(repeating: "a", count: 86) + " E1234567890"
        #expect(titleEdge.count == 98)
        #expect(LioLiveActivityPrivacyGuard.matchedCategories(in: titleEdge).isEmpty)
        #expect(throws: LioCriticalAlarmValidationError.containsSensitiveContent(field: "title")) {
            _ = try LioCriticalAlarmRequest(
                scope: scope,
                uniqueKey: "edge-title",
                kind: .officialVenueTicketDrop,
                eventDate: futureEvent,
                fireDate: futureFire,
                leadMinutes: 3,
                title: titleEdge,
                body: "Official release soon.",
                language: .english,
                deepLinkURL: LioLiveActivityDeepLink.attractionEntry,
                now: futureNow
            )
        }

        let bodyEdge = String(repeating: "b", count: 230) + " E1234567890"
        #expect(bodyEdge.count == 242)
        #expect(LioLiveActivityPrivacyGuard.matchedCategories(in: bodyEdge).isEmpty)
        #expect(throws: LioCriticalAlarmValidationError.containsSensitiveContent(field: "body")) {
            _ = try LioCriticalAlarmRequest(
                scope: scope,
                uniqueKey: "edge-body",
                kind: .officialVenueTicketDrop,
                eventDate: futureEvent,
                fireDate: futureFire,
                leadMinutes: 3,
                title: "Palace Museum",
                body: bodyEdge,
                language: .english,
                deepLinkURL: LioLiveActivityDeepLink.attractionEntry,
                now: futureNow
            )
        }
    }

    // MARK: - 3. iOS 26 AlarmKit Scheduling & Automatic Graceful UNUserNotificationCenter Fallback

    @Test func schedulesWithAlarmKitWhenAvailableAndAuthorized() async throws {
        let now = try #require(LioBeijingAlarmClock.date(year: 2026, month: 10, day: 1, hour: 9, minute: 0))
        let request = try LioCriticalAlarmRequest.palaceMuseumTicketDrop(
            visitYear: 2026,
            visitMonth: 10,
            visitDay: 15,
            now: now
        )
        let alarmKit = MockAlarmKitBackend(isSupported: true, authResult: .authorized)
        let fallback = MockFallbackNotificationBackend(authorized: true, pending: [request.identifier])
        let ledger = LioCriticalAlarmLedger(store: LioInMemorySharedKeyValueStore())
        let scheduler = LioCriticalAlarmScheduler(alarmKit: alarmKit, fallbackNotifications: fallback, ledger: ledger)

        let outcome = await scheduler.schedule(request, now: now)
        #expect(outcome == .scheduledAlarmKit(id: request.identifier, alarmUUID: request.alarmUUID, fireDate: request.fireDate))
        #expect(await alarmKit.scheduled == [request])
        // Any stale local notification with the same ID is cleared to prevent duplicate alerts.
        #expect(await fallback.cancelledIDs.contains(request.identifier))
        #expect(await fallback.scheduled.isEmpty)
    }

    @Test func gracefullyFallsBackToLocalNotificationsOnOlderOSMissingPlistDeniedOrError() async throws {
        let now = try #require(LioBeijingAlarmClock.date(year: 2026, month: 10, day: 1, hour: 9, minute: 0))
        let request = try LioCriticalAlarmRequest.hsrDeparture(
            trainCode: "G21",
            departureStation: "Beijing South",
            year: 2026,
            month: 10,
            day: 15,
            departureHour: 14,
            departureMinute: 30,
            now: now
        )

        let degradationCases: [(MockAlarmKitBackend, LioCriticalAlarmFallbackReason)] = [
            (MockAlarmKitBackend(isSupported: false, authResult: .unavailable), .alarmKitUnavailable),
            (MockAlarmKitBackend(isSupported: true, authResult: .missingUsageDescription), .missingUsageDescription),
            (MockAlarmKitBackend(isSupported: true, authResult: .denied), .alarmKitDenied),
            (
                MockAlarmKitBackend(
                    isSupported: true,
                    authResult: .authorized,
                    scheduleError: StubAlarmError(errorDescription: "maximumLimitReached")
                ),
                .alarmKitScheduleFailed
            )
        ]

        for (alarmKit, expectedReason) in degradationCases {
            let fallback = MockFallbackNotificationBackend(authorized: true)
            let ledger = LioCriticalAlarmLedger(store: LioInMemorySharedKeyValueStore())
            let scheduler = LioCriticalAlarmScheduler(alarmKit: alarmKit, fallbackNotifications: fallback, ledger: ledger)
            let outcome = await scheduler.schedule(request, now: now)
            #expect(
                outcome == .scheduledLocalNotificationFallback(
                    id: request.identifier,
                    fireDate: request.fireDate,
                    reason: expectedReason
                ),
                "Expected fallback \(expectedReason), got \(outcome)"
            )
            #expect(await fallback.scheduled == [request])
        }

        // If fallback notifications are also denied, returns `.permissionDenied`.
        let deniedFallback = MockFallbackNotificationBackend(authorized: false)
        let deniedScheduler = LioCriticalAlarmScheduler(
            alarmKit: MockAlarmKitBackend(isSupported: false, authResult: .unavailable),
            fallbackNotifications: deniedFallback,
            ledger: LioCriticalAlarmLedger(store: LioInMemorySharedKeyValueStore())
        )
        #expect(await deniedScheduler.schedule(request, now: now) == .permissionDenied)
    }

    @Test func cancelAndAccountPurgeIsolateAccountScopesAcrossAlarmKitLedgerAndFallbackUnion() async throws {
        let now = try #require(LioBeijingAlarmClock.date(year: 2026, month: 10, day: 1, hour: 9, minute: 0))
        let acctA = LioAttractionReminderScope(account: "acct-alpha")
        let acctB = LioAttractionReminderScope(account: "acct-beta")

        let reqA = try LioCriticalAlarmRequest.palaceMuseumTicketDrop(
            visitYear: 2026,
            visitMonth: 10,
            visitDay: 15,
            scope: acctA,
            now: now
        )
        let reqB = try LioCriticalAlarmRequest.palaceMuseumTicketDrop(
            visitYear: 2026,
            visitMonth: 10,
            visitDay: 15,
            scope: acctB,
            now: now
        )
        #expect(reqA.identifier != reqB.identifier)
        #expect(reqA.alarmUUID != reqB.alarmUUID)

        // P0-2 honest regression test: schedule BOTH reqA and reqB through the iOS 26 AlarmKit
        // primary path (ZERO manual fallback.pending seeding!), then purge acctA.
        let alarmKit = MockAlarmKitBackend(isSupported: true, authResult: .authorized)
        let fallback = MockFallbackNotificationBackend(authorized: true, pending: ["other.unrelated.notification"])
        let ledger = LioCriticalAlarmLedger(store: LioInMemorySharedKeyValueStore())
        let scheduler = LioCriticalAlarmScheduler(alarmKit: alarmKit, fallbackNotifications: fallback, ledger: ledger)

        let outA = await scheduler.schedule(reqA, now: now)
        let outB = await scheduler.schedule(reqB, now: now)
        #expect(outA == .scheduledAlarmKit(id: reqA.identifier, alarmUUID: reqA.alarmUUID, fireDate: reqA.fireDate))
        #expect(outB == .scheduledAlarmKit(id: reqB.identifier, alarmUUID: reqB.alarmUUID, fireDate: reqB.fireDate))
        // Confirm fallback notification queue has ZERO alarm entries for acctA/acctB.
        #expect(await fallback.pending == ["other.unrelated.notification"])

        // Purging acctA MUST cancel reqA in AlarmKit via ledger without touching acctB!
        let purgedA = await scheduler.purgeAccountAlarms(scope: acctA)
        #expect(purgedA == 1)
        #expect(await alarmKit.cancelledUUIDs == [reqA.alarmUUID])
        #expect(ledger.identifiers(forScope: acctA).isEmpty)
        #expect(ledger.identifiers(forScope: acctB) == [reqB.identifier])

        // Also verify union purge: 1 ledger alarm (reqB) + 1 orphan fallback notification for acctB -> cancels BOTH.
        let orphanB = try LioCriticalAlarmRequest.hsrDeparture(
            trainCode: "G12",
            year: 2026,
            month: 10,
            day: 16,
            departureHour: 9,
            departureMinute: 0,
            scope: acctB,
            now: now
        )
        try await fallback.schedule(orphanB)
        let purgedB = await scheduler.purgeAccountAlarms(scope: acctB)
        #expect(purgedB == 2)
        #expect(await alarmKit.cancelledUUIDs.contains(reqB.alarmUUID))
        #expect(await alarmKit.cancelledUUIDs.contains(orphanB.alarmUUID))
        #expect(await fallback.pending == ["other.unrelated.notification"])
        #expect(ledger.identifiers(forScope: acctB).isEmpty)
    }

    // MARK: - 4. Complete 7-Language Copy & Compiler Guard Verification

    @Test func alarmCopyCoversAllSevenLanguagesWithZeroPlaceholders() throws {
        let forbiddenTokens = ["TODO", "TBD", "FIXME", "%@", "%d", "{", "}"]
        let nonEnglish: [LioLanguage] = [.chinese, .french, .japanese, .russian, .spanish, .korean]

        let now = try #require(LioBeijingAlarmClock.date(year: 2026, month: 10, day: 1, hour: 9, minute: 0))
        for lang in LioLanguage.allCases {
            // Verify BOTH presets (including non-3m lead time) pass zero-PII validation in ALL 7 languages.
            _ = try LioCriticalAlarmRequest.palaceMuseumTicketDrop(
                visitYear: 2026,
                visitMonth: 10,
                visitDay: 15,
                language: lang,
                now: now
            )
            let customLead = try LioCriticalAlarmRequest.palaceMuseumTicketDrop(
                visitYear: 2026,
                visitMonth: 10,
                visitDay: 15,
                leadMinutes: 5,
                language: lang,
                now: now
            )
            if nonEnglish.contains(lang) {
                #expect(!customLead.title.contains("Palace Museum"), "Untranslated English venue leak in \(lang.wireCode)")
            }
            _ = try LioCriticalAlarmRequest.hsrDeparture(
                trainCode: "G12",
                departureStation: "Shanghai Hongqiao",
                year: 2026,
                month: 10,
                day: 15,
                departureHour: 9,
                departureMinute: 0,
                language: lang,
                now: now
            )
            _ = try LioCriticalAlarmRequest.hsrDeparture(
                trainCode: "G12",
                departureStation: nil,
                year: 2026,
                month: 10,
                day: 15,
                departureHour: 9,
                departureMinute: 0,
                language: lang,
                now: now
            )

            let samples = [
                LioCriticalAlarmCopy.palaceMuseumTitle(lang),
                LioCriticalAlarmCopy.palaceMuseumBody(releaseClock: "20:00", visitDay: "2026-10-15", language: lang),
                LioCriticalAlarmCopy.officialVenueTitle(venue: "National Museum", leadMinutes: 3, language: lang),
                LioCriticalAlarmCopy.hsrTitle(trainCode: "G12", leadMinutes: 30, language: lang),
                LioCriticalAlarmCopy.hsrBody(station: "Shanghai Hongqiao", departureClock: "09:00", language: lang),
                LioCriticalAlarmCopy.hsrBody(station: nil, departureClock: "09:00", language: lang),
                LioCriticalAlarmCopy.stopActionLabel(lang)
            ]
            for text in samples {
                #expect(!text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                for token in forbiddenTokens {
                    #expect(!text.contains(token), "Placeholder \(token) in \(text)")
                }
            }
            if nonEnglish.contains(lang) {
                #expect(LioCriticalAlarmCopy.palaceMuseumTitle(lang) != LioCriticalAlarmCopy.palaceMuseumTitle(.english))
                #expect(LioCriticalAlarmCopy.stopActionLabel(lang) != LioCriticalAlarmCopy.stopActionLabel(.english))
            }
        }

        let sourceURL = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser/AlarmKit/LioCriticalAlarmScheduler.swift")
        let source = try String(contentsOf: sourceURL, encoding: .utf8)
        #expect(source.contains("#if canImport(AlarmKit)"))
        #expect(source.contains("@available(iOS 26.0, *)"))
        #expect(source.contains("Asia/Shanghai"))
        #expect(source.contains("UNUserNotificationCenter"))
        // P0-2 guard: LioSystemAlarmKitBackend guards schedule & cancel on hasUsageDescription().
        #expect(source.contains("guard #available(iOS 26.0, *), hasUsageDescription() else {\n            throw"))
        #expect(source.contains("guard #available(iOS 26.0, *), hasUsageDescription() else { return }"))
    }
}
