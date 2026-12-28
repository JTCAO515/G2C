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

    private final class FailingPersistence: LioAIContentReportPersistence, @unchecked Sendable {
        private let lock = NSLock()
        private var storage: [LioAIContentReportRecord]
        var failLoad = false
        var failSave = false
        var failClear = false

        init(initial: [LioAIContentReportRecord] = []) {
            self.storage = initial
        }

        func loadRecords() throws -> [LioAIContentReportRecord] {
            try lock.withLock {
                if failLoad { throw CocoaError(.fileReadUnknown) }
                return storage
            }
        }

        func saveRecords(_ records: [LioAIContentReportRecord]) throws {
            try lock.withLock {
                if failSave { throw CocoaError(.fileWriteOutOfSpace) }
                storage = records
            }
        }

        func clearRecords() throws {
            try lock.withLock {
                if failClear { throw CocoaError(.fileWriteNoPermission) }
                storage = []
            }
        }
    }

    private actor GatedSubmitter: LioAIContentReportSubmitting {
        private var enteredContinuation: CheckedContinuation<Void, Never>?
        private var releaseContinuation: CheckedContinuation<LioAIContentReportSubmitResult, Never>?
        private var hasEntered = false

        func submit(_ payload: LioAIContentReportPayload) async -> LioAIContentReportSubmitResult {
            hasEntered = true
            enteredContinuation?.resume()
            enteredContinuation = nil
            return await withCheckedContinuation { continuation in
                releaseContinuation = continuation
            }
        }

        func waitUntilEntered() async {
            if hasEntered { return }
            await withCheckedContinuation { continuation in
                enteredContinuation = continuation
            }
        }

        func release(with result: LioAIContentReportSubmitResult) {
            releaseContinuation?.resume(returning: result)
            releaseContinuation = nil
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

    // MARK: - 8-Language Copy & Disclaimers

    @Test func allSevenLanguagesHaveNonEmptyPlaceholderFreeDisclaimersAndReasons() {
        #expect(LioLanguage.allCases.count == 8)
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
                ("persistenceFailedTitle", LioAIContentReportCopy.persistenceFailedTitle(language)),
                ("persistenceFailedBody", LioAIContentReportCopy.persistenceFailedBody(language)),
                ("cancelledBody", LioAIContentReportCopy.cancelledBody(language)),
                ("noteByteLimitHint", LioAIContentReportCopy.noteByteLimitHint(language)),
                ("noteByteTruncatedHint", LioAIContentReportCopy.noteByteTruncatedHint(language)),
            ]
            for (name, value) in uiStrings {
                assertCleanCopy(value, context: "\(name).\(language.wireCode)")
            }
        }
    }

    @Test func unsupportedLanguageTagsFallBackToEnglish() {
        let english = LioAIContentReportCopy.disclaimer(for: .english)
        for unsupported in ["pt-BR", "ar-SA", "zh-Hant", "zh-TW", "", "xx-INVALID"] {
            #expect(LioAIContentReportCopy.disclaimer(forTag: unsupported) == english)
            #expect(LioAIContentReportReason.inaccurateInfo.title(forTag: unsupported) == LioAIContentReportReason.inaccurateInfo.title(for: .english))
        }
        #expect(LioAIContentReportCopy.disclaimer(forTag: "fr_FR") == LioAIContentReportCopy.disclaimer(for: .french))
        #expect(LioAIContentReportCopy.disclaimer(forTag: "zh-CN") == LioAIContentReportCopy.disclaimer(for: .chinese))
        #expect(LioAIContentReportCopy.disclaimer(forTag: "ja") == LioAIContentReportCopy.disclaimer(for: .japanese))
        #expect(LioAIContentReportCopy.disclaimer(forTag: "ko-KR") == LioAIContentReportCopy.disclaimer(for: .korean))
        #expect(LioAIContentReportCopy.disclaimer(forTag: "ru") == LioAIContentReportCopy.disclaimer(for: .russian))
        #expect(LioAIContentReportCopy.disclaimer(forTag: "es-ES") == LioAIContentReportCopy.disclaimer(for: .spanish))
        #expect(LioAIContentReportCopy.disclaimer(forTag: "de-DE") == LioAIContentReportCopy.disclaimer(for: .german))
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
        let cleared = store.clearAll()
        #expect(cleared)
        #expect(store.records.isEmpty)
        #expect(((try? persistence.loadRecords()) ?? []).isEmpty)
    }

    // MARK: - R1 Regression Coverage (P1-1, P1-2, P2-2)

    @Test func sanitizerBlocksFullwidthSpacedIDsDotCardsAndUnprefixedSecrets() throws {
        let jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
        let googleKey = "AIza" + "SyD1234567890abcdefghijklmnopqrstuv" // exactly 35 chars after AIza
        let aliyunKey = "LTAI5t1234567890abcd"
        let raw = """
        身份证１１０１０１１９９００１０１１２３Ｘ
        身份证 110101 19900101 123X and 110101-19900101-123x
        Card 4111.1111.1111.1111 and 4111\u{00A0}1111\u{00A0}1111\u{00A0}1111
        Keys: sk_live_51TestKeyValue12345 sk_test_51TestKeyValue12345 sk-proj1234567890abcdef
        GH: ghp_1234567890abcdefghijklmnop gho_1234567890abcdefghijklmnop
        Google: \(googleKey) Aliyun: \(aliyunKey)
        JWT: \(jwt)
        """
        let sanitized = LioAIContentReportSanitizer.sanitizeNote(raw)
        let text = try #require(sanitized.text)
        #expect(sanitized.wasRedacted)
        for leaked in [
            "２３Ｘ", "123X", "123x", "110101", "19900101",
            "4111", ".1111",
            "sk_live_51TestKeyValue12345", "sk_test_51TestKeyValue12345", "sk-proj1234567890abcdef",
            "ghp_1234567890abcdefghijklmnop", "gho_1234567890abcdefghijklmnop",
            googleKey, aliyunKey, jwt, "eyJhbGciOiJIUzI1NiJ9",
        ] {
            #expect(!text.contains(leaked), "Sensitive fragment leaked: \(leaked) in \(text)")
        }
        #expect(text.contains(LioAIContentReportSanitizer.idPlaceholder))
        #expect(text.contains(LioAIContentReportSanitizer.cardPlaceholder))
        #expect(text.contains(LioAIContentReportSanitizer.secretPlaceholder))

        // Benign fullwidth CJK punctuation must remain untouched and not falsely trigger redaction.
        let benign = LioAIContentReportSanitizer.sanitizeNote("行程信息有误，请核实。")
        #expect(!benign.wasRedacted)
        #expect(benign.text == "行程信息有误，请核实。")
    }

    @Test func failingPersistenceNeverReturnsFakeOfflineReceipt() async throws {
        // 1. Offline submit with failing save -> .blocked(.persistenceFailed), no fake receipt or stuck record.
        let failingSave = FailingPersistence()
        failingSave.failSave = true
        let offlineStore = LioAIContentReportStore(
            persistence: failingSave,
            submitter: MockSubmitter([.offline]),
            cooldownInterval: 0
        )
        let offlineOutcome = await offlineStore.submit(
            messageID: "msg-fail-offline",
            reason: .inaccurateInfo,
            note: "detail",
            language: .english
        )
        #expect(offlineOutcome == .blocked(.persistenceFailed))
        #expect(offlineStore.lastPersistenceFailed)
        #expect(offlineStore.records.isEmpty)

        // 2. Retryable failure with failing save -> .blocked(.persistenceFailed), no fake local retention.
        let retryFailOutcome = await offlineStore.submit(
            messageID: "msg-fail-retryable",
            reason: .other,
            language: .english
        )
        #expect(retryFailOutcome == .blocked(.persistenceFailed))
        #expect(offlineStore.records.isEmpty)

        // 3. Retry of an already persisted queued record when save fails restores prior record state.
        let retryPersistence = FailingPersistence()
        let retryStore = LioAIContentReportStore(
            persistence: retryPersistence,
            submitter: MockSubmitter([.offline, .offline]),
            cooldownInterval: 0
        )
        guard case .queuedOffline(let originalQueued) = await retryStore.submit(
            messageID: "msg-retry-fail",
            reason: .unsafeOrHarmful,
            language: .english
        ) else {
            Issue.record("Expected initial .queuedOffline")
            return
        }
        retryPersistence.failSave = true
        let failedRetry = await retryStore.retry(reportID: originalQueued.id)
        #expect(failedRetry == .blocked(.persistenceFailed))
        #expect(retryStore.records.first == originalQueued)
        #expect(retryStore.lastPersistenceFailed)

        // 4. Online accepted report still reports .submitted even if local cache write fails.
        let onlineFailPersistence = FailingPersistence()
        onlineFailPersistence.failSave = true
        let receipt = LioAIContentReportReceipt(receiptID: "srv-ok-1", receivedAt: .now, acknowledgedOffline: false)
        let onlineStore = LioAIContentReportStore(
            persistence: onlineFailPersistence,
            submitter: MockSubmitter([.accepted(receipt)]),
            cooldownInterval: 0
        )
        guard case .submitted(let submittedRecord) = await onlineStore.submit(
            messageID: "msg-online-cache-fail",
            reason: .other,
            language: .english
        ) else {
            Issue.record("Expected .submitted when server accepted")
            return
        }
        #expect(submittedRecord.receipt == receipt)
        #expect(onlineStore.lastPersistenceFailed)

        // 5. clearAll reports failure without crashing.
        onlineFailPersistence.failClear = true
        #expect(!onlineStore.clearAll())
        #expect(onlineStore.lastPersistenceFailed)
        #expect(onlineStore.records.isEmpty)
    }

    @Test func filePersistenceQuarantinesCorruptJSONAndTightensDirectoryPermissions() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("ai-report-corrupt-" + UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: dir) }

        // Create directory with overly permissive 0o755 mode and confirm saveRecords tightens it to 0o700.
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o755])
        let persistence = FileAIContentReportPersistence(directory: dir)
        let payload = try LioAIContentReportPayload.make(
            messageID: "msg-perm",
            reason: .other,
            language: .english,
            appVersion: "1.0.0"
        )
        try persistence.saveRecords([LioAIContentReportRecord(payload: payload, status: .queuedOffline)])
        let attrs = try FileManager.default.attributesOfItem(atPath: dir.path)
        let perms = (attrs[.posixPermissions] as? NSNumber)?.intValue
        #expect(perms == 0o700)

        // Overwrite with corrupt JSON and confirm loadRecords quarantines it and throws.
        let fileURL = dir.appendingPathComponent(FileAIContentReportPersistence.fileName)
        let corruptPayload = Data("{corrupt-json".utf8)
        try corruptPayload.write(to: fileURL, options: .atomic)
        #expect(throws: LioAIContentReportError.persistenceFailed) {
            _ = try persistence.loadRecords()
        }
        #expect(!FileManager.default.fileExists(atPath: fileURL.path))
        let files = try FileManager.default.contentsOfDirectory(atPath: dir.path)
        let backup = try #require(files.first(where: { $0.hasPrefix("reports-v1.corrupt-") && $0.hasSuffix(".json") }))
        #expect(try Data(contentsOf: dir.appendingPathComponent(backup)) == corruptPayload)

        // Store init surfaces persistence load error cleanly without overwriting quarantined backup.
        let store = LioAIContentReportStore(persistence: FailingPersistence(initial: []))
        #expect(!store.lastPersistenceFailed)
        let failingLoad = FailingPersistence()
        failingLoad.failLoad = true
        let failedInitStore = LioAIContentReportStore(persistence: failingLoad)
        #expect(failedInitStore.lastPersistenceFailed)
        #expect(failedInitStore.records.isEmpty)
    }

    @Test func clearAllDuringInFlightSubmitAndRetryReturnsCancelled() async {
        // Submit cancelled by clearAll().
        let submitGate = GatedSubmitter()
        let store = LioAIContentReportStore(
            persistence: InMemoryAIContentReportPersistence(),
            submitter: submitGate,
            cooldownInterval: 0
        )
        let submitTask = Task {
            await store.submit(messageID: "msg-race-submit", reason: .other, language: .english)
        }
        await submitGate.waitUntilEntered()
        #expect(store.clearAll())
        await submitGate.release(with: .offline)
        #expect(await submitTask.value == .blocked(.cancelled))
        #expect(store.records.isEmpty)

        // Retry cancelled by clearAll().
        let retryGate = GatedSubmitter()
        let payload = try! LioAIContentReportPayload.make(
            messageID: "msg-race-retry",
            reason: .inaccurateInfo,
            language: .english,
            appVersion: "1.0.0"
        )
        let queued = LioAIContentReportRecord(payload: payload, status: .queuedOffline)
        let retryStore = LioAIContentReportStore(
            persistence: InMemoryAIContentReportPersistence(initial: [queued]),
            submitter: retryGate,
            cooldownInterval: 0
        )
        let retryTask = Task {
            await retryStore.retry(reportID: queued.id)
        }
        await retryGate.waitUntilEntered()
        #expect(retryStore.clearAll())
        await retryGate.release(with: .offline)
        #expect(await retryTask.value == .blocked(.cancelled))
        #expect(retryStore.records.isEmpty)
    }

    @Test func retryDoesNotRefreshCooldownForAnotherReason() async {
        let clock = ManualClock()
        let store = LioAIContentReportStore(
            persistence: InMemoryAIContentReportPersistence(),
            submitter: MockSubmitter([.offline, .offline, .offline]),
            cooldownInterval: 15,
            clock: { clock.now() }
        )
        guard case .queuedOffline(let first) = await store.submit(
            messageID: "msg-cd",
            reason: .unsafeOrHarmful,
            language: .english
        ) else {
            Issue.record("Expected initial .queuedOffline")
            return
        }
        // Advance past cooldown and retry (updates lastUpdatedAt to t+20, reportedAt stays t+0).
        clock.advance(by: 20)
        guard case .queuedOffline = await store.retry(reportID: first.id) else {
            Issue.record("Expected retry .queuedOffline")
            return
        }
        #expect(store.remainingCooldownSeconds(for: "msg-cd", at: clock.now()) == 0)
        guard case .queuedOffline = await store.submit(
            messageID: "msg-cd",
            reason: .inaccurateInfo,
            language: .english
        ) else {
            Issue.record("Distinct reason must not be blocked by retry refreshing lastUpdatedAt")
            return
        }
    }
}
