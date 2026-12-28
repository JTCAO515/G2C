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

        // PII inside station or custom title/body must be rejected.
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
        let scheduler = LioCriticalAlarmScheduler(alarmKit: alarmKit, fallbackNotifications: fallback)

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
            let scheduler = LioCriticalAlarmScheduler(alarmKit: alarmKit, fallbackNotifications: fallback)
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
            fallbackNotifications: deniedFallback
        )
        #expect(await deniedScheduler.schedule(request, now: now) == .permissionDenied)
    }

    @Test func cancelAndAccountPurgeIsolateAccountScopesCleanly() async throws {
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

        let alarmKit = MockAlarmKitBackend(isSupported: true, authResult: .authorized)
        let fallback = MockFallbackNotificationBackend(
            authorized: true,
            pending: [reqA.identifier, reqB.identifier, "other.unrelated.notification"]
        )
        let scheduler = LioCriticalAlarmScheduler(alarmKit: alarmKit, fallbackNotifications: fallback)

        let purged = await scheduler.purgeAccountAlarms(scope: acctA)
        #expect(purged == 1)
        #expect(await alarmKit.cancelledUUIDs == [reqA.alarmUUID])
        #expect(await fallback.pending == [reqB.identifier, "other.unrelated.notification"])

        await scheduler.cancel(reqB)
        #expect(await alarmKit.cancelledUUIDs.contains(reqB.alarmUUID))
        #expect(await fallback.pending == ["other.unrelated.notification"])
    }

    // MARK: - 4. Complete 7-Language Copy & Compiler Guard Verification

    @Test func alarmCopyCoversAllSevenLanguagesWithZeroPlaceholders() throws {
        let forbiddenTokens = ["TODO", "TBD", "FIXME", "%@", "%d", "{", "}"]
        let nonEnglish: [LioLanguage] = [.chinese, .french, .japanese, .russian, .spanish, .korean]

        let now = try #require(LioBeijingAlarmClock.date(year: 2026, month: 10, day: 1, hour: 9, minute: 0))
        for lang in LioLanguage.allCases {
            // Verify BOTH presets pass zero-PII validation in ALL 7 languages (with and without station).
            _ = try LioCriticalAlarmRequest.palaceMuseumTicketDrop(
                visitYear: 2026,
                visitMonth: 10,
                visitDay: 15,
                language: lang,
                now: now
            )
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
    }
}
