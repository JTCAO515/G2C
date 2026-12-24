import Foundation
import Testing
@testable import CJLioUser

/// Comprehensive coverage for Issue #3649 generative AI content report & disclaimer compliance module.
@MainActor
struct LioAIContentReportTests {
    // MARK: - Helpers

    private final class MockSubmitter: LioAIContentReportSubmitting, @unchecked Sendable {
        private let lock = NSLock()
        private var responses: [LioAIContentReportSubmitResult]
        private(set) var receivedPayloads: [LioAIContentReportPayload] = []

        init(_ responses: [LioAIContentReportSubmitResult]) {
            self.responses = responses
        }

        func submit(_ payload: LioAIContentReportPayload) async -> LioAIContentReportSubmitResult {
            lock.withLock {
                receivedPayloads.append(payload)
                if responses.isEmpty { return .offline }
                return responses.removeFirst()
            }
        }
    }

    private final class ManualClock: @unchecked Sendable {
        private let lock = NSLock()
        private var current: Date

        init(_ start: Date = Date(timeIntervalSince1970: 1_766_600_000)) {
            self.current = start
        }

        func now() -> Date { lock.withLock { current } }
        func advance(by seconds: TimeInterval) { lock.withLock { current = current.addingTimeInterval(seconds) } }
    }

    private let forbiddenPlaceholders = ["TODO", "TBD", "FIXME", "LOREM", "XXX", "{", "}", "<", ">"]

    private func assertCleanCopy(_ text: String, context: String) {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        #expect(!trimmed.isEmpty, "Empty copy for \(context)")
        let upper = trimmed.uppercased()
        for token in forbiddenPlaceholders {
            #expect(!upper.contains(token), "Placeholder '\(token)' leaked in \(context): \(text)")
        }
    }

    // MARK: - 7-Language Copy & Disclaimers

    @Test func allSevenLanguagesHaveNonEmptyPlaceholderFreeDisclaimersAndReasons() {
        #expect(LioLanguage.allCases.count == 7)
        #expect(Set(LioAIContentReportCopy.disclaimersByLanguage.keys) == Set(LioLanguage.allCases))

        for language in LioLanguage.allCases {
            let disclaimer = LioAIContentReportCopy.disclaimer(for: language)
            assertCleanCopy(disclaimer, context: "disclaimer.\(language.wireCode)")

            for reason in LioAIContentReportReason.allCases {
                assertCleanCopy(reason.title(for: language), context: "reason.title.\(reason.rawValue).\(language.wireCode)")
                assertCleanCopy(reason.subtitle(for: language), context: "reason.subtitle.\(reason.rawValue).\(language.wireCode)")
            }

            let uiStrings: [(String, String)] = [
                ("reportAction", LioAIContentReportCopy.reportAction(language)),
                ("reportAccessibilityLabel", LioAIContentReportCopy.reportAccessibilityLabel(language)),
                ("sheetTitle", LioAIContentReportCopy.sheetTitle(language)),
                ("sheetSubtitle", LioAIContentReportCopy.sheetSubtitle(language)),
                ("reasonSectionTitle", LioAIContentReportCopy.reasonSectionTitle(language)),
                ("noteSectionTitle", LioAIContentReportCopy.noteSectionTitle(language)),
                ("notePlaceholder", LioAIContentReportCopy.notePlaceholder(language)),
                ("privacyHint", LioAIContentReportCopy.privacyHint(language)),
                ("sensitiveDetectedNotice", LioAIContentReportCopy.sensitiveDetectedNotice(language)),
                ("submitButton", LioAIContentReportCopy.submitButton(language)),
                ("submittingLabel", LioAIContentReportCopy.submittingLabel(language)),
                ("cancelButton", LioAIContentReportCopy.cancelButton(language)),
                ("doneButton", LioAIContentReportCopy.doneButton(language)),
                ("retryButton", LioAIContentReportCopy.retryButton(language)),
                ("receiptTitle", LioAIContentReportCopy.receiptTitle(language)),
                ("receiptBody", LioAIContentReportCopy.receiptBody(language)),
                ("receiptIDLabel", LioAIContentReportCopy.receiptIDLabel(language)),
                ("offlineTitle", LioAIContentReportCopy.offlineTitle(language)),
                ("offlineBody", LioAIContentReportCopy.offlineBody(language)),
                ("failedRetryableBody", LioAIContentReportCopy.failedRetryableBody(language)),
                ("rejectedBody", LioAIContentReportCopy.rejectedBody(language)),
                ("duplicateBody", LioAIContentReportCopy.duplicateBody(language)),
                ("cooldownBody", LioAIContentReportCopy.cooldownBody(language)),
                ("invalidMessageBody", LioAIContentReportCopy.invalidMessageBody(language)),
            ]
            for (name, value) in uiStrings {
                assertCleanCopy(value, context: "\(name).\(language.wireCode)")
            }
        }
    }

    @Test func unsupportedLanguageTagsFallBackToEnglish() {
        let english = LioAIContentReportCopy.disclaimer(for: .english)
        for unsupported in ["de", "ar-SA", "zh-Hant", "zh-TW", "", "xx-INVALID"] {
            #expect(LioAIContentReportCopy.disclaimer(forTag: unsupported) == english)
            #expect(LioAIContentReportReason.inaccurateInfo.title(forTag: unsupported) == LioAIContentReportReason.inaccurateInfo.title(for: .english))
        }
        #expect(LioAIContentReportCopy.disclaimer(forTag: "fr_FR") == LioAIContentReportCopy.disclaimer(for: .french))
        #expect(LioAIContentReportCopy.disclaimer(forTag: "zh-CN") == LioAIContentReportCopy.disclaimer(for: .chinese))
        #expect(LioAIContentReportCopy.disclaimer(forTag: "ja") == LioAIContentReportCopy.disclaimer(for: .japanese))
        #expect(LioAIContentReportCopy.disclaimer(forTag: "ko-KR") == LioAIContentReportCopy.disclaimer(for: .korean))
        #expect(LioAIContentReportCopy.disclaimer(forTag: "ru") == LioAIContentReportCopy.disclaimer(for: .russian))
        #expect(LioAIContentReportCopy.disclaimer(forTag: "es-ES") == LioAIContentReportCopy.disclaimer(for: .spanish))
    }

    // MARK: - PII Redaction & Payload Minimization

    @Test func sanitizerStripsEmailsPassportsIDsCardsPhonesAndSecrets() throws {
        let raw = """
        Wrong info sent to traveler@example.com with passport E12345678 and ID 11010119900101123X.
        Card 4111-1111-1111-1111, SSN 123-45-6789, phone +86 138 0013 8000, key sk-1234567890abcdef.
        Also check Bearer eyJhbGciOiJIUzI1NiJ9.payload and trip date 2026-12-25.
        Official hotline 12367 should stay readable.
        """
        let payload = try LioAIContentReportPayload.make(
            messageID: "msg-001",
            reason: .privacyConcern,
            note: raw,
            language: .english,
            appVersion: "0.1.0 (106)"
        )
        let note = try #require(payload.note)
        #expect(payload.redactionApplied)
        #expect(!note.contains("traveler@example.com"))
        #expect(!note.contains("E12345678"))
        #expect(!note.contains("11010119900101123X"))
        #expect(!note.contains("4111-1111-1111-1111"))
        #expect(!note.contains("123-45-6789"))
        #expect(!note.contains("138 0013 8000"))
        #expect(!note.contains("sk-1234567890abcdef"))
        #expect(!note.contains("eyJhbGciOiJIUzI1NiJ9"))
        #expect(note.contains("2026-12-25"), "ISO travel date should stay readable")
        #expect(note.contains("12367"), "Short public hotline should stay readable")
        #expect(note.contains(LioAIContentReportSanitizer.emailPlaceholder))
        #expect(note.contains(LioAIContentReportSanitizer.idPlaceholder))
        #expect(note.contains(LioAIContentReportSanitizer.cardPlaceholder))
        #expect(note.contains(LioAIContentReportSanitizer.phonePlaceholder))
        #expect(note.contains(LioAIContentReportSanitizer.secretPlaceholder))
        #expect(payload.appVersion == "0.1.0106" || !payload.appVersion.contains(" "))
        #expect(payload.locale == "en")
    }

    @Test func sanitizerLeavesHarmlessNoteUnchanged() {
        let result = LioAIContentReportSanitizer.sanitizeNote("The Forbidden City closes on Mondays; reply said open.")
        #expect(!result.wasRedacted)
        #expect(!result.wasTruncated)
        #expect(result.text == "The Forbidden City closes on Mondays; reply said open.")
        #expect(!LioAIContentReportSanitizer.containsSensitivePattern("Wrong bus line number 302"))
        #expect(LioAIContentReportSanitizer.containsSensitivePattern("Email me at a@b.com"))
    }

    @Test func payloadTruncatesByCharactersAndUTF8BytesWithoutLeakingPartialPIIOrPlaceholders() throws {
        // Long note exceeding 500 characters with a passport straddling past index 495.
        let prefix = String(repeating: "a", count: 492)
        let noteWithTailPassport = prefix + " E87654321"
        let payloadA = try LioAIContentReportPayload.make(
            messageID: "msg-trunc-a",
            reason: .inaccurateInfo,
            note: noteWithTailPassport,
            language: .english,
            appVersion: "1.0.0"
        )
        let textA = try #require(payloadA.note)
        #expect(textA.count <= LioAIContentReportSanitizer.maxNoteCharacters)
        #expect(textA.utf8.count <= LioAIContentReportSanitizer.maxNoteUTF8Bytes)
        #expect(payloadA.redactionApplied)
        #expect(!textA.contains("E87654321"))
        #expect(!textA.hasSuffix("[REDACTED_"), "Must not leave broken placeholder prefix")

        // Multi-byte UTF-8 truncation (3-byte CJK chars stay <= maxNoteCharacters and <= maxNoteUTF8Bytes).
        let longCJK = String(repeating: "行程信息有误", count: 140)
        let payloadB = try LioAIContentReportPayload.make(
            messageID: "msg-trunc-b",
            reason: .inaccurateInfo,
            note: longCJK,
            language: .chinese,
            appVersion: "1.0.0"
        )
        let textB = try #require(payloadB.note)
        #expect(textB.count <= LioAIContentReportSanitizer.maxNoteCharacters)
        #expect(textB.utf8.count <= LioAIContentReportSanitizer.maxNoteUTF8Bytes)
    }

    @Test func payloadRejectsBlankOrMalformedMessageID() {
        for badID in ["", "   ", "bad id", "bad\nid", String(repeating: "x", count: 129)] {
            #expect(throws: LioAIContentReportError.invalidMessageID) {
                _ = try LioAIContentReportPayload.make(
                    messageID: badID,
                    reason: .other,
                    note: "test",
                    language: .english,
                    appVersion: "1.0.0"
                )
            }
        }
    }

    @Test func luhnCheckValidatesCardNumbers() {
        #expect(LioAIContentReportSanitizer.passesLuhnCheck("4111111111111111"))
        #expect(LioAIContentReportSanitizer.passesLuhnCheck("4242424242424242"))
        #expect(!LioAIContentReportSanitizer.passesLuhnCheck("4111111111111112"))
        #expect(!LioAIContentReportSanitizer.passesLuhnCheck("12345"))
    }

    // MARK: - Dedup, Cooldown & State Machine

    @Test func duplicateMessageAndReasonIsBlockedAndCooldownPreventsSpam() async {
        let clock = ManualClock()
        let receipt = LioAIContentReportReceipt(receiptID: "srv-123", receivedAt: clock.now(), acknowledgedOffline: false)
        let submitter = MockSubmitter([.accepted(receipt), .accepted(receipt)])
        let store = LioAIContentReportStore(
            persistence: InMemoryAIContentReportPersistence(),
            submitter: submitter,
            cooldownInterval: 15,
            clock: { clock.now() }
        )

        let first = await store.submit(messageID: "msg-42", reason: .unsafeOrHarmful, note: "unsafe", language: .english)
        guard case .submitted(let firstRecord) = first else {
            Issue.record("Expected .submitted, got \(first)")
            return
        }
        #expect(firstRecord.receipt?.receiptID == "srv-123")
        #expect(firstRecord.attemptCount == 1)

        // Exact same message + reason blocked immediately.
        let dup = await store.submit(messageID: "msg-42", reason: .unsafeOrHarmful, note: "again", language: .english)
        #expect(dup == .blocked(.duplicateReport(existingReceiptID: "srv-123", status: .submitted)))

        // Different reason during cooldown blocked.
        clock.advance(by: 5)
        let cool = await store.submit(messageID: "msg-42", reason: .inaccurateInfo, note: "also wrong", language: .english)
        guard case .blocked(.cooldownActive(let remaining)) = cool else {
            Issue.record("Expected cooldown, got \(cool)")
            return
        }
        #expect(remaining == 10)

        // After cooldown expires, distinct reason is allowed.
        clock.advance(by: 11)
        let second = await store.submit(messageID: "msg-42", reason: .inaccurateInfo, note: "also wrong", language: .english)
        guard case .submitted = second else {
            Issue.record("Expected second distinct reason .submitted, got \(second)")
            return
        }
        #expect(submitter.receivedPayloads.count == 2)
    }

    @Test func offlineQueuePersistsAndRetriesToSubmitted() async throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("ai-report-test-" + UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: dir) }

        let clock = ManualClock()
        let persistence = FileAIContentReportPersistence(directory: dir)
        let offlineStore = LioAIContentReportStore(
            persistence: persistence,
            submitter: MockSubmitter([.offline]),
            cooldownInterval: 0,
            clock: { clock.now() }
        )

        let queued = await offlineStore.submit(
            messageID: "msg-offline-1",
            reason: .medicalOrLegalOverreach,
            note: "Told me to stop prescription, email bob@example.org",
            language: .english,
            appVersion: "1.0.0"
        )
        guard case .queuedOffline(let queuedRecord) = queued else {
            Issue.record("Expected .queuedOffline, got \(queued)")
            return
        }
        #expect(queuedRecord.status == .queuedOffline)
        #expect(queuedRecord.receipt?.acknowledgedOffline == true)
        #expect(queuedRecord.payload.note?.contains("bob@example.org") == false)
        #expect(offlineStore.pendingRecords.count == 1)

        // Reload from disk in a fresh store backed by an online submitter.
        clock.advance(by: 60)
        let onlineReceipt = LioAIContentReportReceipt(receiptID: "srv-online-9", receivedAt: clock.now(), acknowledgedOffline: false)
        let reloaded = LioAIContentReportStore(
            persistence: persistence,
            submitter: MockSubmitter([.accepted(onlineReceipt)]),
            cooldownInterval: 0,
            clock: { clock.now() }
        )
        #expect(reloaded.pendingRecords.count == 1)
        let outcomes = await reloaded.retryPending()
        #expect(outcomes.count == 1)
        guard case .submitted(let finalRecord) = outcomes[0] else {
            Issue.record("Expected .submitted after retry, got \(outcomes[0])")
            return
        }
        #expect(finalRecord.status == .submitted)
        #expect(finalRecord.attemptCount == 2)
        #expect(finalRecord.receipt == onlineReceipt)
        #expect(reloaded.pendingRecords.isEmpty)

        // Account deletion erase removes file directory cleanly.
        let parent = dir.deletingLastPathComponent().appendingPathComponent("msg-erase-" + UUID().uuidString)
        let scopedDir = FileAIContentReportPersistence.storageDirectory(inMessageDirectory: parent)
        defer { try? FileManager.default.removeItem(at: parent) }
        try FileAIContentReportPersistence(directory: scopedDir).saveRecords([finalRecord])
        #expect(FileManager.default.fileExists(atPath: scopedDir.path))
        try FileAIContentReportPersistence.erase(inMessageDirectory: parent)
        #expect(!FileManager.default.fileExists(atPath: scopedDir.path))
    }

    @Test func stateMachineBlocksInvalidTransitionsAndRecoversStuckInFlight() throws {
        #expect(LioAIContentReportStatus.canTransition(from: .draft, to: .submitting))
        #expect(LioAIContentReportStatus.canTransition(from: .submitting, to: .queuedOffline))
        #expect(LioAIContentReportStatus.canTransition(from: .queuedOffline, to: .submitting))
        #expect(LioAIContentReportStatus.canTransition(from: .submitting, to: .submitted))
        #expect(!LioAIContentReportStatus.canTransition(from: .submitted, to: .queuedOffline))
        #expect(!LioAIContentReportStatus.canTransition(from: .submitted, to: .failedRetryable))
        #expect(!LioAIContentReportStatus.canTransition(from: .rejected, to: .submitting))

        // Persist a record stuck in `.submitting` and confirm store recovery moves it to `.failedRetryable`.
        let payload = try LioAIContentReportPayload.make(
            messageID: "msg-crash",
            reason: .other,
            language: .english,
            appVersion: "1.0.0"
        )
        var stuck = LioAIContentReportRecord(payload: payload, status: .draft)
        try stuck.transition(to: .submitting)
        let persistence = InMemoryAIContentReportPersistence(initial: [stuck])
        let store = LioAIContentReportStore(persistence: persistence)
        #expect(store.records.first?.status == .failedRetryable)
        #expect(store.pendingRecords.count == 1)
    }

    @Test func retryableFailureAndRejectedOutcomesAreHandledExplicitly() async {
        let submitter = MockSubmitter([.retryableFailure, .rejected])
        let store = LioAIContentReportStore(
            persistence: InMemoryAIContentReportPersistence(),
            submitter: submitter,
            cooldownInterval: 0
        )

        let transient = await store.submit(messageID: "msg-t", reason: .inaccurateInfo, language: .english)
        guard case .failedRetryable(let tRecord) = transient else {
            Issue.record("Expected .failedRetryable, got \(transient)")
            return
        }
        #expect(tRecord.status == .failedRetryable)
        #expect(store.pendingRecords.count == 1)

        let retried = await store.retry(reportID: tRecord.id)
        guard case .rejected(let rRecord) = retried else {
            Issue.record("Expected .rejected, got \(retried)")
            return
        }
        #expect(rRecord.status == .rejected)
        #expect(store.pendingRecords.isEmpty)
    }

    @Test func clearAllRemovesRecordsFromMemoryAndPersistence() async {
        let persistence = InMemoryAIContentReportPersistence()
        let store = LioAIContentReportStore(
            persistence: persistence,
            submitter: MockSubmitter([.offline]),
            cooldownInterval: 0
        )
        _ = await store.submit(messageID: "msg-clear", reason: .other, language: .chinese)
        #expect(store.records.count == 1)
        store.clearAll()
        #expect(store.records.isEmpty)
        #expect(((try? persistence.loadRecords()) ?? []).isEmpty)
    }
}
