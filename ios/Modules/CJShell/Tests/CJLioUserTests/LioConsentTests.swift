import Foundation
import Testing
@testable import CJLioUser

/// #1747 (W4-3): nothing is allowed until the account has a record (made at sign-in, JT 12-15); AI processing is a separate choice that can be
/// changed any time; choices stay per account on this device; and the wording is the approved text.
@MainActor
struct LioConsentTests {
    private final class Session { var current = true }

    private func store(_ root: URL, _ session: Session) -> LioConsentStore {
        LioConsentStore(directory: LioConsentStore.storageDirectory(inMessageDirectory: root))
    }

    private func temporaryRoot() throws -> URL {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("consent-" + UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: false)
        return root
    }

    /// Stop point 6 (JT 12-15, general control approved): the first-launch consent page and its switch are gone.
    @Test func noConsentSwitchRemains() throws {
        let ios = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
        let plist = try String(contentsOf: ios.appendingPathComponent("App/Info.plist"), encoding: .utf8)
        let project = try String(contentsOf: ios.appendingPathComponent("CJProbeApp.xcodeproj/project.pbxproj"), encoding: .utf8)
        #expect(!plist.contains("G2CConsentEnabled") && !plist.contains("G2C_CONSENT_ENABLED"))
        #expect(!project.contains("G2C_CONSENT_ENABLED"))
    }

    /// JT 12-15: signing in is the agreement; the account starts with a record (AI processing on), kept per account, and
    /// an existing choice is never overwritten.
    @Test func aSignedInAccountStartsAgreedAndKeepsItsChoice() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let session = Session()
        let first = LioConsent.forSignedIn(store: store(root, session))
        #expect(first.storageAgreed && first.aiProcessing)
        #expect(first.setAIProcessing(false))
        let again = LioConsent.forSignedIn(store: store(root, session))
        #expect(again.storageAgreed && !again.aiProcessing, "a later start does not turn AI processing back on")
    }

    /// The default record lives in memory at once, is written once for a current session, and a file that exists but
    /// can't be read is never replaced by the default (review: the unsynced memory withdrawal would be lost).
    @Test func theImpliedRecordIsWrittenOnceForACurrentSessionAndNeverOverUnreadableFiles() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let session = Session()
        let made = LioConsent.forSignedIn(store: store(root, session))
        #expect(made.storageAgreed && made.aiProcessing)
        let file = LioConsentStore.storageDirectory(inMessageDirectory: root).appendingPathComponent(LioConsentStore.fileName)
        #expect(!FileManager.default.fileExists(atPath: file.path), "nothing is written while the home screen is only made")
        made.persistImpliedAgreement(isCurrent: { false })
        #expect(!FileManager.default.fileExists(atPath: file.path), "not for a session that has ended")
        made.persistImpliedAgreement(isCurrent: { true })
        #expect(FileManager.default.fileExists(atPath: file.path))
        #expect(LioConsent(store: store(root, session)).aiProcessing)

        // An unreadable file stays as it is: unagreed, AI off, until an explicit choice under Me → Privacy.
        let other = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: other) }
        let directory = LioConsentStore.storageDirectory(inMessageDirectory: other)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let damaged = directory.appendingPathComponent(LioConsentStore.fileName)
        try Data(#"{"version":2,"storageAgreedAt":0,"aiProcessing":false,"aiChangedAt":0}"#.utf8).write(to: damaged)
        let held = LioConsent.forSignedIn(store: store(other, session))
        #expect(!held.storageAgreed && !held.aiProcessing)
        held.persistImpliedAgreement()
        #expect(try Data(contentsOf: damaged) == Data(#"{"version":2,"storageAgreedAt":0,"aiProcessing":false,"aiChangedAt":0}"#.utf8))
        #expect(held.setAIProcessing(true), "an explicit choice agrees the account")
        #expect(held.storageAgreed && held.aiProcessing)
    }

    @Test func nothingIsAllowedUntilTheFirstPageIsAnswered() throws {
        let consent = LioConsent(store: nil)
        #expect(!consent.storageAgreed && !consent.aiProcessing)
        let none: LioConsent? = nil
        #expect(none.allowsAIProcessing, "a build that does not ask withholds nothing")
        #expect(!Optional(consent).allowsAIProcessing)
    }

    @Test(arguments: [true, false]) func agreeingRecordsTheChoiceAndAIProcessingStaysSeparate(ai: Bool) throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let session = Session()
        let consent = LioConsent(store: store(root, session))
        #expect(consent.agree(aiProcessing: ai))
        #expect(consent.storageAgreed && consent.aiProcessing == ai)
        // Kept on this device: a new instance (a new launch) reads the same.
        let again = LioConsent(store: store(root, session))
        #expect(again.storageAgreed && again.aiProcessing == ai)
    }

    @Test func aiProcessingCanBeTurnedOffAndOnAgainAndTheStorageAgreementStays() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let session = Session()
        let consent = LioConsent(store: store(root, session))
        #expect(consent.agree(aiProcessing: true))
        let revision = consent.revision
        #expect(consent.setAIProcessing(false))
        #expect(!consent.aiProcessing && consent.storageAgreed && consent.revision > revision)
        #expect(!LioConsent(store: store(root, session)).aiProcessing, "kept")
        #expect(consent.setAIProcessing(true))
        #expect(consent.aiProcessing)
    }

    @Test func aChoiceThatCannotBeSavedNeverLooksMade() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        // A file where the folder should be: the write fails.
        try Data("x".utf8).write(to: LioConsentStore.storageDirectory(inMessageDirectory: root))
        let session = Session()
        let consent = LioConsent(store: store(root, session))
        #expect(!consent.agree(aiProcessing: true))
        #expect(!consent.storageAgreed && !consent.aiProcessing)
    }

    @Test func theChoicesAreKeptPerAccountOnThisDevice() throws {
        let rootA = try temporaryRoot(), rootB = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: rootA); try? FileManager.default.removeItem(at: rootB) }
        let session = Session()
        #expect(LioConsent(store: store(rootA, session)).agree(aiProcessing: true))
        let other = LioConsent(store: store(rootB, session))
        #expect(!other.storageAgreed, "another account has not agreed")
    }

    /// The review's P1: the app going to the background builds a new session for the same account without rebuilding
    /// the home screen. What is allowed must not depend on the session the screen was first made with, and a change must
    /// be judged by the session that asks for it.
    @Test func whatIsAllowedDoesNotDependOnAStaleSessionAndAChangeUsesTheLatestOne() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let first = Session(), later = Session()
        let consent = LioConsent(store: store(root, first))
        let agreed = consent.agree(aiProcessing: true, isCurrent: { first.current })
        #expect(agreed)
        // The first session ends (background); the account is the same, so nothing is withdrawn and the page stays gone.
        first.current = false
        #expect(consent.storageAgreed && consent.aiProcessing)
        // A change made from the new session works; one from the ended session does not.
        let fromEnded = consent.setAIProcessing(false, isCurrent: { first.current })
        #expect(!fromEnded)
        #expect(consent.aiProcessing)
        let fromLater = consent.setAIProcessing(false, isCurrent: { later.current })
        #expect(fromLater)
        #expect(!consent.aiProcessing && consent.storageAgreed)
        let fresh = LioConsent(store: store(root, first))
        #expect(fresh.storageAgreed && !fresh.aiProcessing, "kept")
    }

    @Test func aChangeFromASessionThatIsNotCurrentIsRefusedAndNothingIsWritten() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let consent = LioConsent(store: store(root, Session()))
        let refused = consent.agree(aiProcessing: true, isCurrent: { false })
        #expect(!refused)
        #expect(!consent.storageAgreed)
        #expect(!FileManager.default.fileExists(atPath: LioConsentStore.storageDirectory(inMessageDirectory: root).path))
    }

    @Test func aDamagedOrNewerFileReadsAsNoChoiceSoThePageComesBack() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let session = Session()
        let directory = LioConsentStore.storageDirectory(inMessageDirectory: root)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let file = directory.appendingPathComponent(LioConsentStore.fileName)
        try Data("not json".utf8).write(to: file)
        #expect(!LioConsent(store: store(root, session)).storageAgreed)
        try Data(#"{"version":2,"storageAgreedAt":0,"aiProcessing":true,"aiChangedAt":0}"#.utf8).write(to: file)
        #expect(!LioConsent(store: store(root, session)).storageAgreed)
    }

    @Test func folderNamesStayStableForAccountCleanup() {
        #expect(LioConsentStore.directoryName == "consent")
        #expect(LioConsentStore.fileName == "consent.json")
    }

    // MARK: wording

    /// Every sentence on the pages is in the approved file, byte for byte (#1961).
    @Test func everyStringOnThePagesIsInTheApprovedText() throws {
        let repo = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let approved = try String(contentsOf: repo.appendingPathComponent("docs/privacy/consent-screens.md"), encoding: .utf8)
        for language in [LioLanguage.english, .chinese] {
            let strings = [LioConsentCopy.aiTitle(language), LioConsentCopy.aiOnDetail(language),
                        LioConsentCopy.aiOffDetail(language), LioConsentCopy.turnOffConfirm(language), LioConsentCopy.turnOff(language),
                        LioConsentCopy.cancel(language), LioConsentCopy.turnOnConfirm(language), LioConsentCopy.turnOn(language),
                        LioConsentCopy.aiOff(language)]
            for string in strings {
                // The approved file writes "Cancel" and "Turn on"-style buttons inside quotes; a bare word is found as such.
                #expect(approved.contains(string), "not in consent-screens.md: \(string)")
            }
        }
    }
}
