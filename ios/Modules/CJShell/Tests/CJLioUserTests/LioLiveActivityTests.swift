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
        var onRequestSuspended: (@MainActor () async -> Void)?
        var onUpdateSuspended: (@MainActor () async -> Void)?

        init(areActivitiesEnabled: Bool = true) {
            self.areActivitiesEnabled = areActivitiesEnabled
        }

        var activeActivityIDs: [String] { activeIDs }

        func request(
            activityID: String,
            kind: LioJourneyLiveActivityKind,
            state: LioJourneyLiveActivityContentState
        ) async throws -> String {
            if let hook = onRequestSuspended {
                onRequestSuspended = nil
                await hook()
            }
            if let error = nextRequestError {
                nextRequestError = nil
                throw error
            }
            requestCalls.append((activityID, kind, state))
            activeIDs.append(activityID)
            return activityID
        }

        func update(activityID: String, state: LioJourneyLiveActivityContentState) async throws {
            if let hook = onUpdateSuspended {
                onUpdateSuspended = nil
                await hook()
            }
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

    @Test func redactedFactoryFailsClosedOnAnyTaintedFieldAndPreservesCleanFields() {
        let snapshot = LioJourneyLiveActivitySnapshot.redacted(
            kind: .nextStop,
            primaryTitle: "故宫博物院 Room 1208",
            secondarySubtitle: "Forbidden City · Conf #AB12CD",
            transitCode: "MU5101",
            countdownLabel: "25m · +86 13800138000"
        )
        // Fail-closed: tainted fields are cleared entirely so no residual fragments can leak.
        #expect(snapshot.primaryTitle == LioLiveActivityCopy.kindLabel(.nextStop, language: .english))
        #expect(!snapshot.primaryTitle.contains("1208"))
        #expect(snapshot.secondarySubtitle == nil)
        #expect(snapshot.transitCode == "MU5101")
        #expect(snapshot.countdownLabel.isEmpty)

        let clean = LioJourneyLiveActivitySnapshot.redacted(
            kind: .nextStop,
            primaryTitle: "故宫博物院",
            secondarySubtitle: "Forbidden City",
            transitCode: "MU5101",
            countdownLabel: "25m"
        )
        #expect(clean.primaryTitle == "故宫博物院")
        #expect(clean.secondarySubtitle == "Forbidden City")
        #expect(clean.transitCode == "MU5101")
        #expect(clean.countdownLabel == "25m")
    }

    @Test func blocksZeroWidthNFKCHomoglyphSeparatorAndVariantBypassesWithZeroPartialLeak() throws {
        let cases: [(String, LioLiveActivityPrivacyGuard.PIICategory)] = [
            // P0-1: zero-width / CGJ / variation selector / BOM bypasses
            ("E\u{200B}12345678", .passportNumber),
            ("E\u{200C}12345678", .passportNumber),
            ("E\u{200D}12345678", .passportNumber),
            ("E\u{FEFF}12345678", .passportNumber),
            ("E\u{034F}12345678", .passportNumber),
            ("E\u{FE0F}12345678", .passportNumber),
            ("alice\u{200B}@example.com", .emailAddress),
            ("110105\u{200B}19900101123X", .nationalID),
            // P0-2: fullwidth NFKC, NFD diacritics, Cyrillic homoglyphs, en-dash/em-dash/minus/dot separators
            ("Ｅ１２３４５６７８", .passportNumber),
            ("１３８００１３８０００", .phoneNumber),
            ("Ｒｏｏｍ １２０８", .hotelRoom),
            ("ａｌｉｃｅ＠ｅｘａｍｐｌｅ．ｃｏｍ", .emailAddress),
            ("ＰＮＲ ７Ｋ９ＬＭ２", .confirmationCode),
            ("１１０１０５１９９００１０１１２３Ｘ", .nationalID),
            ("re\u{0301}servation: AB12CD", .confirmationCode),
            ("confirmacio\u{0301}n: AB12CD", .confirmationCode),
            ("habitacio\u{0301}n 1208", .hotelRoom),
            ("Passport: Е12345678", .passportNumber),
            ("Е12345678", .passportNumber),
            ("4111–2222–3333–4444", .paymentCard),
            ("4111—2222—3333—4444", .paymentCard),
            ("4111−2222−3333−4444", .paymentCard),
            ("4111.2222.3333.4444", .paymentCard),
            ("电话：(010) 6512-3456", .phoneNumber),
            ("138.0013.8000", .phoneNumber),
            ("(010) 6512-3456", .phoneNumber),
            // P0-3: partial-leak regressions & multilingual high-frequency variants
            ("Guest: Alice Johnson", .personNameLabel),
            ("Passenger: John Robert Smith", .personNameLabel),
            ("姓名：张三 李四", .personNameLabel),
            ("旅客：Wang Wei", .personNameLabel),
            ("Guest Alice Johnson", .personNameLabel),
            ("Passenger - Alice Johnson", .personNameLabel),
            ("旅客 张三", .personNameLabel),
            ("Name=Alice Johnson", .personNameLabel),
            ("Confirmation Number: AB12CD", .confirmationCode),
            ("Confirmation Code AB12CD", .confirmationCode),
            ("Conf. #AB12CD", .confirmationCode),
            ("Conf. AB12CD", .confirmationCode),
            ("Confirmation No. AB12CD", .confirmationCode),
            ("Reservation No. XY9876", .confirmationCode),
            ("Reservation ID: XY9876", .confirmationCode),
            ("Order ref AB12CD", .confirmationCode),
            ("Ref: AB12CD", .confirmationCode),
            ("Ticket #123456", .confirmationCode),
            ("订单编号: ORD992817", .confirmationCode),
            ("预订码: AB12CD", .confirmationCode),
            ("取票码: 123456", .confirmationCode),
            ("Room No. 1208", .hotelRoom),
            ("Room No 1208", .hotelRoom),
            ("Room Number 1208", .hotelRoom),
            ("1208 Room", .hotelRoom),
            ("1208号", .hotelRoom),
            ("1208 号房", .hotelRoom),
            ("1208房间", .hotelRoom),
            ("房间号为 1208", .hotelRoom),
            ("客室番号 1208", .hotelRoom),
            ("객실 번호 1208", .hotelRoom),
            ("комната 1208", .hotelRoom),
            ("№ 1208", .hotelRoom),
            ("hab. 1208", .hotelRoom),
            ("Apt 1208", .hotelRoom),
            ("Unit 1208", .hotelRoom),
            ("Room B-1208", .hotelRoom),
            ("Room 12-08", .hotelRoom),
            ("Passport: E 1234 5678", .passportNumber),
            ("Passport E 12345678", .passportNumber),
            ("Pass No 12345678", .passportNumber),
            ("护照号码：12345678", .passportNumber),
            ("护照号码：E12345678", .passportNumber),
            ("E123456", .passportNumber),
            ("E-12345678", .passportNumber),
            ("110105 19900101 123X", .nationalID),
            ("身份证 110105 19900101 123X", .nationalID),
            ("Diabetic traveler", .allergyOrMedical),
            ("Coeliac", .allergyOrMedical),
            ("Penicillin", .allergyOrMedical),
            ("心脏病", .allergyOrMedical),
            ("Allergic to shrimp", .allergyOrMedical),
            ("青霉素过敏", .allergyOrMedical),
            ("Severe peanut allergy", .allergyOrMedical),
            // R12 alignment (P1-1): private notes, PIN/password, CJK floor+room/#room, guest labels, US phones, CJK medical
            ("私密备注：带处方药", .privateNote),
            ("私人备注：门禁卡在枕头下", .privateNote),
            ("备注：不要敲门", .privateNote),
            ("Private note: gate code", .privateNote),
            ("PIN: 8899", .confirmationCode),
            ("密码：123456", .confirmationCode),
            ("12楼805", .hotelRoom),
            ("#1208", .hotelRoom),
            ("住客：李四", .personNameLabel),
            ("预订人：王五", .personNameLabel),
            ("(415) 555-0199", .phoneNumber),
            ("415-555-0199", .phoneNumber),
            ("胰岛素随身带", .allergyOrMedical),
            ("急救药在包里", .allergyOrMedical),
            ("病史说明", .allergyOrMedical),
            ("血型 O", .allergyOrMedical),
            ("用药剂量", .allergyOrMedical)
        ]

        for (sample, expectedCategory) in cases {
            let found = LioLiveActivityPrivacyGuard.matchedCategories(in: sample)
            #expect(found.contains(expectedCategory), "Expected \(expectedCategory) in '\(sample)', got \(found)")
            #expect(
                LioLiveActivityPrivacyGuard.stripPII(sample, maxLength: 64).isEmpty,
                "Expected fail-closed empty string for '\(sample)'"
            )
            #expect(throws: LioLiveActivityValidationError.self) {
                _ = try LioJourneyLiveActivitySnapshot(kind: .nextStop, primaryTitle: sample)
            }
            let payload = try JSONSerialization.data(withJSONObject: [
                "kind": "next_stop",
                "primaryTitle": sample,
                "secondarySubtitle": sample,
                "countdownLabel": sample,
                "languageCode": "en"
            ])
            let decoded = try JSONDecoder().decode(LioJourneyLiveActivityContentState.self, from: payload)
            #expect(decoded.primaryTitle == LioLiveActivityCopy.kindLabel(.nextStop, language: .english))
            #expect(decoded.secondarySubtitle == nil)
            #expect(decoded.countdownLabel.isEmpty)
        }
    }

    @Test func truncationBoundaryRechecksPIIAndNeverCrashes() throws {
        // 50 chars: 10-digit suffix does not match passportNumber pre-truncation,
        // but truncating to 48 chars turns it into an 8-digit passport match.
        let passportEdge = String(repeating: "a", count: 38) + " E1234567890"
        // 50 chars: 20-digit run does not match paymentCard pre-truncation,
        // but truncating to 48 chars turns it into an 18-digit card match.
        let cardEdge = String(repeating: "a", count: 30) + "41112222333344445555"

        for sample in [passportEdge, cardEdge] {
            #expect(sample.count == 50)
            #expect(LioLiveActivityPrivacyGuard.matchedCategories(in: sample).isEmpty)
            #expect(LioLiveActivityPrivacyGuard.stripPII(sample, maxLength: 48).isEmpty)
            #expect(throws: LioLiveActivityValidationError.self) {
                _ = try LioJourneyLiveActivitySnapshot(kind: .nextStop, primaryTitle: sample)
            }
            let redacted = LioJourneyLiveActivitySnapshot.redacted(
                kind: .nextStop,
                primaryTitle: sample,
                secondarySubtitle: String(repeating: "b", count: 54) + " E1234567890",
                countdownLabel: String(repeating: "c", count: 14) + " E1234567890"
            )
            #expect(redacted.primaryTitle == LioLiveActivityCopy.kindLabel(.nextStop, language: .english))
            #expect(redacted.secondarySubtitle == nil)
            #expect(redacted.countdownLabel.isEmpty)

            let payload = try JSONSerialization.data(withJSONObject: [
                "kind": "next_stop",
                "primaryTitle": sample,
                "languageCode": "en"
            ])
            let decoded = try JSONDecoder().decode(LioJourneyLiveActivityContentState.self, from: payload)
            #expect(decoded.primaryTitle == LioLiveActivityCopy.kindLabel(.nextStop, language: .english))
        }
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
        for invalid in ["E12345678", "PASS1234", "ROOM1208", "CA981; DROP", "TOOLONGCODE99", "CA９８１", "Ｇ１２３４"] {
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
            "go2china://live-activity/visa-stay",
            "go2china://live-activity/attraction-entry",
            "go2china://live-activity/pickup-arrival"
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
            "go2china://show-card:/driver",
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
          "languageCode": "pt-BR",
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

    // MARK: - 5. 8-Language Copy Completeness (Zero Placeholders)

    @Test func allEightLanguagesHaveCompleteNonPlaceholderCopy() throws {
        let forbiddenTokens = ["TODO", "TBD", "FIXME", "%@", "%d", "{", "}"]
        #expect(LioLanguage.allCases.count == 8)

        for lang in LioLanguage.allCases {
            var samples: [String] = [
                LioLiveActivityCopy.driverCardAction(lang),
                LioLiveActivityCopy.openJourneyAction(lang),
                LioLiveActivityCopy.attractionEntryAction(lang),
                LioLiveActivityCopy.pickupCardAction(lang),
                LioLiveActivityCopy.advanceNextStopAction(lang),
                LioLiveActivityCopy.speakChineseAction(lang),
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

    @Test @MainActor func signOutAndAccountDeletionDuringSuspendedRequestOrUpdateLeaveNoZombieActivity() async throws {
        let runtime = MockLiveActivityRuntime(areActivitiesEnabled: true)
        let controller = LioJourneyLiveActivityController(
            runtime: runtime,
            isFeatureEnabled: { true },
            minimumUpdateInterval: 0,
            idGenerator: { "act-race" }
        )
        let s1 = try LioJourneyLiveActivitySnapshot(kind: .nextStop, primaryTitle: "故宫博物院")
        let s2 = try LioJourneyLiveActivitySnapshot(kind: .nextStop, primaryTitle: "外滩")

        // Case 1: handleSignOut() fires while runtime.request(...) is suspended.
        runtime.onRequestSuspended = {
            _ = await controller.handleSignOut()
        }
        let raceStart = await controller.startOrUpdate(snapshot: s1)
        #expect(raceStart == .ended(count: 1, immediate: true))
        #expect(runtime.endCalls.contains { $0.activityID == "act-race" && $0.immediate })
        #expect(runtime.activeIDs.isEmpty)
        #expect(controller.activeActivityID == nil)
        #expect(controller.currentSnapshot == nil)
        #expect(controller.lastUpdateDate == nil)

        // Case 2: handleAccountDeletion() fires while runtime.update(...) is suspended.
        let started = await controller.startOrUpdate(snapshot: s1)
        #expect(started == .started(activityID: "act-race"))
        runtime.onUpdateSuspended = {
            _ = await controller.handleAccountDeletion()
        }
        let raceUpdate = await controller.startOrUpdate(snapshot: s2)
        #expect(raceUpdate == .ended(count: 0, immediate: true))
        #expect(runtime.activeIDs.isEmpty)
        #expect(controller.activeActivityID == nil)
        #expect(controller.currentSnapshot == nil)
        #expect(controller.lastUpdateDate == nil)
        #expect(controller.lastOutcome == .ended(count: 1, immediate: true))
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
        #expect(views.contains("adaptiveColor"))
        #expect(views.contains(".accessibilityElement(children: .contain)"))
        #expect(views.contains("lio.live-activity.action-link"))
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
        #expect(checklist.contains("CFBundleURLTypes"))
        #expect(checklist.contains("<string>go2china</string>"))
    }

    // MARK: - 9. App Wiring Bridge (Feature Flag, Allowlisted Route, Snapshot Builder)

    @Test func featureFlagIsStrictlyYesOnly() {
        #expect(LioLiveActivityFeature.infoKey == "G2CLiveActivityEnabled")
        #expect(LioLiveActivityFeature.enabled(infoValue: "YES") == true)
        for off in [nil, "", "NO", "yes", "true", "1", true, 1] as [Any?] {
            #expect(LioLiveActivityFeature.enabled(infoValue: off) == false)
        }
    }

    @Test @MainActor func liveActivityRouteAcceptsOnlyAllowlistedParameterFreeLinks() {
        let route = LioLiveActivityRoute()
        #expect(route.pending == nil)

        #expect(route.open(URL(string: "go2china://show-card/driver")!))
        #expect(route.pending == .driverCard)
        #expect(route.take() == .driverCard)
        #expect(route.pending == nil)

        #expect(route.open(URL(string: "go2china://live-activity/next-stop")!))
        #expect(route.take() == .nextStop)
        #expect(route.open(URL(string: "go2china://live-activity/transit")!))
        #expect(route.take() == .transit)
        #expect(route.open(URL(string: "go2china://live-activity/visa-stay")!))
        #expect(route.take() == .visaStay)

        for rejected in [
            "go2china://show-card/driver?order=123",
            "go2china://live-activity/next-stop#frag",
            "go2china://user:pass@show-card/driver",
            "go2china://show-card:443/driver",
            "go2china://show-card:/driver",
            "go2china://tool/taxi",
            "https://go2china.space/show-card/driver"
        ] {
            #expect(route.open(URL(string: rejected)!) == false, "Expected reject for \(rejected)")
            #expect(route.pending == nil)
        }

        #expect(route.open(URL(string: "go2china://live-activity/visa-stay")!))
        route.clear()
        #expect(route.pending == nil)
    }

    @Test func snapshotBuilderProjectsRealJourneyStatesWithoutPII() {
        let arrival = LioArrivalDay("2026-12-20")!
        let overdueToday = LioArrivalDay("2027-01-01")!
        let overdueStay = LioVisaStayCountdownState.compute(arrivalDay: arrival, policy: .transit240h, today: overdueToday)
        let urgent = LioLiveActivitySnapshotBuilder.build(
            phase: .inChina(day: 13),
            cityName: "Beijing",
            nextStopNameZH: "故宫博物院",
            nextStopNameEN: "Forbidden City",
            nextStopTime: "10:00",
            minutesUntilNextStop: 30,
            arrivalTransitNumber: "MU5101",
            stayCountdown: overdueStay,
            language: .english
        )
        #expect(urgent?.kind == .visaStayCountdown)
        #expect(urgent?.isStayOverdue == true)
        #expect(urgent?.deepLinkURL == LioLiveActivityDeepLink.visaStayCountdown)

        let activeStay = LioVisaStayCountdownState.compute(arrivalDay: arrival, policy: .visaFree30, today: LioArrivalDay("2026-12-25")!)
        let transit = LioLiveActivitySnapshotBuilder.build(
            phase: .arrivalDay,
            cityName: "Shanghai",
            nextStopNameZH: "外滩",
            nextStopNameEN: "The Bund",
            nextStopTime: "15:00",
            minutesUntilNextStop: 45,
            arrivalTransitNumber: "MU5101",
            stayCountdown: activeStay,
            language: .english
        )
        #expect(transit?.kind == .transitCountdown)
        #expect(transit?.transitCode == "MU5101")
        #expect(transit?.deepLinkURL == LioLiveActivityDeepLink.transitCountdown)

        let nextStop = LioLiveActivitySnapshotBuilder.build(
            phase: .inChina(day: 3),
            cityName: "Beijing",
            nextStopNameZH: "故宫博物院 Room 802",
            nextStopNameEN: "Forbidden City",
            nextStopTime: "14:00",
            minutesUntilNextStop: 25,
            arrivalTransitNumber: "MU5101",
            stayCountdown: activeStay,
            language: .chinese
        )
        #expect(nextStop?.kind == .nextStop)
        #expect(nextStop?.deepLinkURL == LioLiveActivityDeepLink.driverCard)
        #expect(nextStop?.primaryTitle.contains("802") == false)
        #expect(nextStop?.countdownLabel == "25m")

        let ended = LioLiveActivitySnapshotBuilder.build(
            phase: .ended,
            cityName: "Beijing",
            nextStopNameZH: "故宫博物院",
            nextStopNameEN: "Forbidden City",
            nextStopTime: "14:00",
            minutesUntilNextStop: 25,
            arrivalTransitNumber: "MU5101",
            stayCountdown: activeStay,
            language: .english
        )
        #expect(ended == nil)
    }

    @Test func projectAndInfoPlistWireG2CWidgetsAndLiveActivityFlag() throws {
        let pbx = try String(
            contentsOf: Self.repoRoot.appendingPathComponent("ios/CJProbeApp.xcodeproj/project.pbxproj"),
            encoding: .utf8
        )
        #expect(pbx.contains("space.go2china.app.widgets"))
        #expect(pbx.contains("com.apple.product-type.app-extension"))
        #expect(pbx.contains("Embed Foundation Extensions"))
        #expect(pbx.contains("Widgets/G2CWidgetsBundle.swift"))
        #expect(pbx.contains("Widgets/G2CWidgets.entitlements"))

        let entitlements = try String(
            contentsOf: Self.repoRoot.appendingPathComponent("ios/Widgets/G2CWidgets.entitlements"),
            encoding: .utf8
        )
        #expect(entitlements.contains("com.apple.security.application-groups"))
        #expect(entitlements.contains("group.g2c.offline"))

        let infoPlist = try String(
            contentsOf: Self.repoRoot.appendingPathComponent("ios/App/Info.plist"),
            encoding: .utf8
        )
        #expect(infoPlist.contains("<key>NSSupportsLiveActivities</key><true/>"))
        #expect(infoPlist.contains("<key>G2CLiveActivityEnabled</key><string>$(G2C_LIVE_ACTIVITY_ENABLED)</string>"))
        #expect(infoPlist.contains("com.googleusercontent.apps.$(G2C_GOOGLE_IOS_CLIENT)"))
        #expect(infoPlist.contains("<string>go2china</string>"))
        #expect(pbx.contains("CodeSignOnCopy"))
    }

    // MARK: - 10. R1 Review Regression Tests (P1-1, P1-2, P1-3, P2-8)

    @Test @MainActor func restartedControllerAdoptsExistingActivityDeduplicatesAndEndsOrphans() async throws {
        let runtime = MockLiveActivityRuntime(areActivitiesEnabled: true)
        // Simulate two activities left alive by the OS after an app restart.
        runtime.activeIDs = ["orphan-1", "orphan-2"]
        let controller = LioJourneyLiveActivityController(
            runtime: runtime,
            isFeatureEnabled: { true }
        )
        let snapshot = try LioJourneyLiveActivitySnapshot(kind: .nextStop, primaryTitle: "故宫博物院")
        let outcome = await controller.startOrUpdate(snapshot: snapshot)
        #expect(outcome == .updated(activityID: "orphan-1"))
        #expect(runtime.requestCalls.isEmpty)
        #expect(runtime.updateCalls.count == 1)
        #expect(runtime.updateCalls[0].activityID == "orphan-1")
        #expect(runtime.endCalls.contains { $0.activityID == "orphan-2" && $0.immediate })
        #expect(runtime.activeIDs == ["orphan-1"])

        // Simulate a second restart where the trip is now ended and endCurrent must clean orphan activities.
        runtime.activeIDs = ["orphan-a", "orphan-b"]
        let restarted = LioJourneyLiveActivityController(
            runtime: runtime,
            isFeatureEnabled: { true }
        )
        let ended = await restarted.endCurrent(immediate: true)
        #expect(ended == .ended(count: 2, immediate: true))
        #expect(runtime.endAllCalls == [true])
        #expect(runtime.activeIDs.isEmpty)
    }

    @Test @MainActor func syncInvalidateCancelsSuspendedRequestBeforeAsyncDismissalRuns() async throws {
        let runtime = MockLiveActivityRuntime(areActivitiesEnabled: true)
        let controller = LioJourneyLiveActivityController(
            runtime: runtime,
            isFeatureEnabled: { true },
            idGenerator: { "act-sync-cancel" }
        )
        let snapshot = try LioJourneyLiveActivitySnapshot(kind: .nextStop, primaryTitle: "故宫博物院")
        runtime.onRequestSuspended = {
            controller.invalidateAndCancelPending()
        }
        let outcome = await controller.startOrUpdate(snapshot: snapshot)
        #expect(outcome == .ended(count: 1, immediate: true))
        #expect(runtime.endCalls.contains { $0.activityID == "act-sync-cancel" && $0.immediate })
        #expect(controller.activeActivityID == nil)
        #expect(controller.currentSnapshot == nil)
    }

    @Test func visaStayStoreClearPreventsCrossAccountCountdownLeak() throws {
        let suite = "lio.visaStay.isolation." + UUID().uuidString
        let defaults = try #require(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }

        LioVisaStayCountdownStore.save(
            arrival: LioArrivalDay("2026-12-01"),
            policy: .transit240h,
            defaults: defaults
        )
        #expect(LioVisaStayCountdownStore.load(defaults: defaults).arrival == LioArrivalDay("2026-12-01"))

        LioVisaStayCountdownStore.clear(defaults: defaults)
        let cleared = LioVisaStayCountdownStore.load(defaults: defaults)
        #expect(cleared.arrival == nil)
        #expect(cleared.policy == .visaFree30)

        let nextAccountSnapshot = LioLiveActivitySnapshotBuilder.build(
            phase: .inChina(day: 1),
            cityName: "Beijing",
            nextStopNameZH: nil,
            nextStopNameEN: nil,
            nextStopTime: nil,
            minutesUntilNextStop: nil,
            arrivalTransitNumber: nil,
            stayCountdown: cleared.arrival.map {
                LioVisaStayCountdownState.compute(arrivalDay: $0, policy: cleared.policy, today: LioArrivalDay("2026-12-25")!)
            },
            language: .english
        )
        #expect(nextAccountSnapshot == nil)
    }

    @Test func liveActivityLayoutTokensMatchLioTheme() {
        #expect(LioLiveActivityLayout.Spacing.xxs == Double(LioTheme.Spacing.xxs))
        #expect(LioLiveActivityLayout.Spacing.xs == Double(LioTheme.Spacing.xs))
        #expect(LioLiveActivityLayout.Spacing.sm == Double(LioTheme.Spacing.sm))
        #expect(LioLiveActivityLayout.Spacing.md == Double(LioTheme.Spacing.md))
        #expect(LioLiveActivityLayout.cardCornerRadius == Double(LioTheme.Radius.card))
    }

    // MARK: - 11. Build 110 Live Activity 2.0 (attractionEntry & pickupArrival Zero-PII & Deep-Link Gates)

    @Test @MainActor func attractionEntryAndPickupArrivalStrictlyEnforceZeroPIIAndAllowlistedLinks() throws {
        #expect(LioJourneyLiveActivityKind.allCases == [
            .nextStop, .transitCountdown, .visaStayCountdown, .attractionEntry, .pickupArrival, .layoverTurnback
        ])

        // Clean official venue entry & airport pickup snapshots pass strict init & builders.
        let cleanEntry = LioLiveActivitySnapshotBuilder.buildAttractionEntry(
            venueNameZH: "故宫博物院",
            venueNameEN: "Palace Museum",
            gateHint: "Meridian Gate · 08:30",
            minutesUntilEntry: 25,
            language: .english
        )
        #expect(cleanEntry.kind == .attractionEntry)
        #expect(cleanEntry.primaryTitle == "Palace Museum")
        #expect(cleanEntry.secondarySubtitle == "Meridian Gate · 08:30")
        #expect(cleanEntry.countdownLabel == "25m")
        #expect(cleanEntry.deepLinkURL == LioLiveActivityDeepLink.attractionEntry)

        let cleanPickup = LioLiveActivitySnapshotBuilder.buildPickupArrival(
            hubNameZH: "上海浦东国际机场 T2",
            hubNameEN: "Pudong Airport T2",
            meetingPointHint: "Arrivals 1F Exit · Free wait",
            flightOrTrainCode: "MU5101",
            freeWaitRemainingMinutes: 42,
            language: .english
        )
        #expect(cleanPickup.kind == .pickupArrival)
        #expect(cleanPickup.primaryTitle == "Pudong Airport T2")
        #expect(cleanPickup.transitCode == "MU5101")
        #expect(cleanPickup.countdownLabel == "42m")
        #expect(cleanPickup.deepLinkURL == LioLiveActivityDeepLink.pickupArrival)

        // Zero-PII redline: passport number, full name, room number, phone number, order code
        // must NEVER enter ActivityAttributes / ContentState on either new kind.
        let piiSamples = [
            "Passport E12345678",
            "Guest: John Smith",
            "姓名：王小明",
            "Room 1208",
            "房号 805",
            "+86 138 0013 8000",
            "13912345678",
            "Order #ORD992817",
            "alice@example.com",
            "Peanut allergy"
        ]
        for kind in [LioJourneyLiveActivityKind.attractionEntry, .pickupArrival, .layoverTurnback] {
            for sample in piiSamples {
                #expect(throws: LioLiveActivityValidationError.self) {
                    _ = try LioJourneyLiveActivitySnapshot(kind: kind, primaryTitle: sample)
                }
                #expect(throws: LioLiveActivityValidationError.self) {
                    _ = try LioJourneyLiveActivitySnapshot(
                        kind: kind,
                        primaryTitle: "故宫博物院",
                        secondarySubtitle: sample
                    )
                }
                let redacted = LioJourneyLiveActivitySnapshot.redacted(
                    kind: kind,
                    primaryTitle: sample,
                    secondarySubtitle: sample,
                    countdownLabel: sample
                )
                #expect(!LioLiveActivityPrivacyGuard.containsForbiddenPII(redacted.primaryTitle))
                #expect(redacted.secondarySubtitle == nil)
                #expect(redacted.countdownLabel.isEmpty)
            }
        }

        // Builder also fails closed on PII-tainted pickup/attraction inputs.
        let taintedPickup = LioLiveActivitySnapshotBuilder.buildPickupArrival(
            hubNameZH: "浦东机场 13800138000",
            hubNameEN: "PVG Driver +86 13800138000",
            meetingPointHint: "Guest: Alice Johnson · Room 1208",
            flightOrTrainCode: "E12345678",
            freeWaitRemainingMinutes: 30,
            language: .english
        )
        #expect(!LioLiveActivityPrivacyGuard.containsForbiddenPII(taintedPickup.primaryTitle))
        #expect(taintedPickup.secondarySubtitle == nil)
        #expect(taintedPickup.transitCode == nil)

        // Route accepts both new allowlisted URLs and records exact pendingURL.
        let route = LioLiveActivityRoute()
        #expect(route.open(LioLiveActivityDeepLink.attractionEntry))
        #expect(route.pending == .nextStop)
        #expect(route.pendingURL == LioLiveActivityDeepLink.attractionEntry)
        #expect(route.take() == .nextStop)
        #expect(route.pendingURL == nil)

        #expect(route.open(LioLiveActivityDeepLink.pickupArrival))
        #expect(route.pending == .driverCard)
        #expect(route.pendingURL == LioLiveActivityDeepLink.pickupArrival)
        #expect(route.take() == .driverCard)
        #expect(route.pendingURL == nil)

        // Build 112-A (#B01 Transit Flash): layoverTurnback allowlisted link & zero-PII builder.
        let cleanLayover = LioLiveActivitySnapshotBuilder.buildLayoverTurnback(
            hubCode: "PVG",
            terminalCode: "T2",
            terminalNameZH: "上海浦东国际机场2号航站楼（国际出发）",
            turnbackClockLabel: "14:18",
            minutesUntilTurnback: 135,
            language: .english
        )
        #expect(cleanLayover.kind == .layoverTurnback)
        #expect(cleanLayover.primaryTitle == "PVG T2")
        #expect(cleanLayover.secondarySubtitle == "上海浦东国际机场2号航站楼（国际出发）")
        #expect(cleanLayover.countdownLabel == "14:18 · 2h")
        #expect(cleanLayover.deepLinkURL == LioLiveActivityDeepLink.layoverTurnback)
        #expect(LioLiveActivityCopy.spokenChineseDirective(for: cleanLayover.contentState).contains("上海浦东国际机场2号航站楼"))

        let taintedLayover = LioLiveActivitySnapshotBuilder.buildLayoverTurnback(
            hubCode: "E12345678",
            terminalCode: "PNR ABC123",
            terminalNameZH: "Guest: Alice Johnson · Passport E12345678",
            turnbackClockLabel: "13800138000",
            minutesUntilTurnback: 90,
            language: .english
        )
        #expect(!LioLiveActivityPrivacyGuard.containsForbiddenPII(taintedLayover.primaryTitle))
        #expect(taintedLayover.secondarySubtitle == nil)
        #expect(!LioLiveActivityPrivacyGuard.containsForbiddenPII(taintedLayover.countdownLabel))

        LioTransitFlashPinnedTerminalStore.shared.save(
            LioTransitFlashPinnedTerminal(hub: .can, terminal: "T3")
        )
        #expect(route.open(LioLiveActivityDeepLink.layoverTurnback))
        #expect(route.pending == .layoverTurnback)
        #expect(route.pendingURL == LioLiveActivityDeepLink.layoverTurnback)
        #expect(route.take() == .layoverTurnback)
        #expect(route.pendingURL == nil)

        route.clear()
        #expect(LioTransitFlashPinnedTerminalStore.shared.load() == nil)
    }

    @Test @MainActor func germanLockScreenPIILabelsAreStrictlyRedacted() throws {
        let germanPIISamples = [
            "Reisepass: C01X00T47",
            "Zimmer 1208",
            "Zimmernummer: 805A",
            "Buchung #BK884920",
            "Reservierung REF99120",
            "Bestätigung: CONF7731",
            "Gast: Max Mustermann",
            "Passagier: Anna Schmidt",
            "Telefon: 030 1234567",
            "Handy: 0176 9876543",
            "Starke Erdnussallergie",
            "Keine Schalentiere oder Meeresfrüchte",
            "Notiz: Privatadresse im Anhang",
        ]
        for sample in germanPIISamples {
            #expect(
                LioLiveActivityPrivacyGuard.containsForbiddenPII(sample),
                "German PII sample escaped lock-screen guard: \(sample)"
            )
            #expect(throws: LioLiveActivityValidationError.self) {
                _ = try LioJourneyLiveActivitySnapshot(kind: .nextStop, primaryTitle: sample)
            }
            let redacted = LioJourneyLiveActivitySnapshot.redacted(
                kind: .nextStop,
                primaryTitle: sample,
                secondarySubtitle: sample,
                countdownLabel: sample
            )
            #expect(!LioLiveActivityPrivacyGuard.containsForbiddenPII(redacted.primaryTitle))
            #expect(redacted.secondarySubtitle == nil)
        }
    }
}
