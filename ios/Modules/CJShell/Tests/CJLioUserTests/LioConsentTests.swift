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

    /// RT-01 / EX-02: signing in agrees to storage without locking out offline tools/SOS, while AI processing
    /// starts OFF (explicit Opt-In) until the traveller opts in for the current disclosure version & region.
    @Test func aSignedInAccountStartsWithExplicitOptInAndKeepsItsChoice() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let session = Session()
        let first = LioConsent.forSignedIn(store: store(root, session))
        #expect(first.storageAgreed && !first.aiProcessing && first.needsAIOptInPrompt && !first.needsAIReconfirmation)
        #expect(first.setAIProcessing(true))
        #expect(first.aiProcessing && !first.needsAIOptInPrompt)
        #expect(first.aiDisclosureVersion == LioConsent.currentAIDisclosureVersion)
        #expect(first.aiProcessingRegion == LioConsent.currentAIProcessingRegion)
        #expect(first.setAIProcessing(false))
        let again = LioConsent.forSignedIn(store: store(root, session))
        #expect(again.storageAgreed && !again.aiProcessing && !again.needsAIOptInPrompt, "a later start does not turn AI processing back on")
    }

    /// The initial storage record lives in memory at once (AI off until opt-in), is written once for a current
    /// session, and a file that exists but can't be read is never replaced (review: the unsynced memory withdrawal
    /// would be lost).
    @Test func theImpliedRecordIsWrittenOnceForACurrentSessionAndNeverOverUnreadableFiles() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let session = Session()
        let made = LioConsent.forSignedIn(store: store(root, session))
        #expect(made.storageAgreed && !made.aiProcessing && made.needsAIOptInPrompt)
        let file = LioConsentStore.storageDirectory(inMessageDirectory: root).appendingPathComponent(LioConsentStore.fileName)
        #expect(!FileManager.default.fileExists(atPath: file.path), "nothing is written while the home screen is only made")
        made.persistImpliedAgreement(isCurrent: { false })
        #expect(!FileManager.default.fileExists(atPath: file.path), "not for a session that has ended")
        made.persistImpliedAgreement(isCurrent: { true })
        #expect(FileManager.default.fileExists(atPath: file.path))
        let reloaded = LioConsent(store: store(root, session))
        #expect(reloaded.storageAgreed && !reloaded.aiProcessing && reloaded.needsAIOptInPrompt)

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

    /// RT-01 / EX-02: legacy consent files lacking version/region or bound to an older version / different region fail closed and
    /// trigger re-confirmation; declining keeps storageAgreed == true so offline tools, saved items & SOS stay usable.
    @Test func legacyOrCrossRegionRecordsRequireReconfirmationAndDeclineNeverLocksOffline() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let session = Session()
        let directory = LioConsentStore.storageDirectory(inMessageDirectory: root)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let file = directory.appendingPathComponent(LioConsentStore.fileName)

        // 1. Legacy v1 record with aiProcessing=true and NO aiDisclosureVersion/aiProcessingRegion -> fail-closed & re-confirm.
        try Data(#"{"version":1,"storageAgreedAt":0,"aiProcessing":true,"aiChangedAt":0}"#.utf8).write(to: file)
        let legacyOn = LioConsent.forSignedIn(store: store(root, session))
        #expect(legacyOn.storageAgreed)
        #expect(!legacyOn.aiProcessing, "legacy record without current Beijing version/region must not send AI traffic")
        #expect(legacyOn.needsAIReconfirmation)
        #expect(legacyOn.needsAIOptInPrompt)

        // 2. Old disclosure version or mismatched Singapore region record -> fail-closed & re-confirm.
        try Data(#"{"version":1,"storageAgreedAt":0,"aiProcessing":true,"aiChangedAt":0,"aiDisclosureVersion":"2026-12-bj-v1","aiProcessingRegion":"cn-beijing","aiChoiceExplicit":true}"#.utf8).write(to: file)
        let oldVersionOn = LioConsent.forSignedIn(store: store(root, session))
        #expect(oldVersionOn.storageAgreed && !oldVersionOn.aiProcessing && oldVersionOn.needsAIReconfirmation && oldVersionOn.needsAIOptInPrompt)

        // Re-confirming updates persisted version & region to default Beijing (`cn-beijing` / `2027-01-bj-v2`).
        #expect(oldVersionOn.setAIProcessing(true))
        #expect(oldVersionOn.aiProcessing && !oldVersionOn.needsAIReconfirmation && !oldVersionOn.needsAIOptInPrompt)
        #expect(oldVersionOn.aiDisclosureVersion == "2027-01-bj-v2")
        #expect(oldVersionOn.aiProcessingRegion == "cn-beijing")
        let persisted = LioConsent(store: store(root, session))
        #expect(persisted.aiProcessing && persisted.aiDisclosureVersion == "2027-01-bj-v2" && persisted.aiProcessingRegion == "cn-beijing")

        // 3. Explicit decline persists version/region, keeps AI off, stops prompting, and keeps storageAgreed == true (no lockout).
        #expect(persisted.setAIProcessing(false))
        let declined = LioConsent.forSignedIn(store: store(root, session))
        #expect(declined.storageAgreed && !declined.aiProcessing && !declined.needsAIOptInPrompt && !declined.needsAIReconfirmation)
        #expect(declined.aiDisclosureVersion == "2027-01-bj-v2")
        #expect(declined.aiProcessingRegion == "cn-beijing")

        // 4. Legacy explicit opt-out (aiProcessing=false, no version) stays off without re-nagging.
        try Data(#"{"version":1,"storageAgreedAt":0,"aiProcessing":false,"aiChangedAt":0}"#.utf8).write(to: file)
        let legacyOff = LioConsent.forSignedIn(store: store(root, session))
        #expect(legacyOff.storageAgreed && !legacyOff.aiProcessing && !legacyOff.needsAIOptInPrompt && !legacyOff.needsAIReconfirmation)

        // 5. Bidirectional region switching (cn-beijing <-> ap-southeast-1) & version bump ALWAYS require fresh Opt-In.
        let bjConsent = LioConsent.forSignedIn(store: store(root, session), region: .beijing)
        #expect(bjConsent.setAIProcessing(true))
        #expect(bjConsent.aiProcessing && bjConsent.aiProcessingRegion == "cn-beijing" && bjConsent.aiDisclosureVersion == "2027-01-bj-v2")

        // Switch runtime region to ap-southeast-1 -> previously approved Beijing consent fails closed & prompts re-confirmation.
        let switchedToSG = LioConsent.forSignedIn(store: store(root, session), region: .singaporeInternational)
        #expect(switchedToSG.storageAgreed && !switchedToSG.aiProcessing && switchedToSG.needsAIReconfirmation && switchedToSG.needsAIOptInPrompt)
        #expect(switchedToSG.setAIProcessing(true))
        #expect(switchedToSG.aiProcessing && switchedToSG.aiProcessingRegion == "ap-southeast-1" && switchedToSG.aiDisclosureVersion == "2027-01-sg-v2")

        // Switch runtime region back to cn-beijing -> previously approved Singapore consent fails closed & prompts re-confirmation.
        let switchedToBJ = LioConsent.forSignedIn(store: store(root, session), region: .beijing)
        #expect(switchedToBJ.storageAgreed && !switchedToBJ.aiProcessing && switchedToBJ.needsAIReconfirmation && switchedToBJ.needsAIOptInPrompt)

        // Same region with bumped disclosureVersion -> fails closed & prompts re-confirmation.
        let bumpedVersion = LioConsent.forSignedIn(store: store(root, session), region: .beijing, disclosureVersion: "2027-02-bj-v3")
        #expect(bumpedVersion.storageAgreed && !bumpedVersion.aiProcessing && bumpedVersion.needsAIReconfirmation && bumpedVersion.needsAIOptInPrompt)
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

    /// Every sentence on the pages (both `ap-southeast-1` and `cn-beijing` SSOTs) is in the approved file, byte for byte (#1961 / #3649).
    @Test func everyStringOnThePagesIsInTheApprovedText() throws {
        let repo = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let approved = try String(contentsOf: repo.appendingPathComponent("docs/privacy/consent-screens.md"), encoding: .utf8)
        for language in [LioLanguage.english, .chinese] {
            var strings = [
                LioConsentCopy.privacyTitle(language), LioConsentCopy.aiTitle(language),
                LioConsentCopy.aiOffDetail(language), LioConsentCopy.turnOff(language),
                LioConsentCopy.cancel(language), LioConsentCopy.turnOn(language),
                LioConsentCopy.optInTitle(language), LioConsentCopy.reconfirmTitle(language),
                LioConsentCopy.optInOfflineNote(language), LioConsentCopy.allowAI(language),
                LioConsentCopy.keepAIOff(language), LioConsentCopy.aiOff(language),
            ]
            for region in LioAIProcessingRegion.allCases {
                strings.append(contentsOf: [
                    LioConsentCopy.aiOnDetail(language, region: region),
                    LioConsentCopy.turnOffConfirm(language, region: region),
                    LioConsentCopy.turnOnConfirm(language, region: region),
                    LioConsentCopy.optInDetail(language, region: region),
                    LioConsentCopy.reconfirmDetail(language, region: region),
                ])
            }
            for string in strings {
                #expect(approved.contains(string), "not in consent-screens.md: \(string)")
            }
        }
    }

    /// RT-01: all 8 languages have zero DeepSeek references and parameterize accurately across BOTH
    /// `cn-beijing` (default Beijing, zero Singapore) and `ap-southeast-1` (Singapore International extension, zero Beijing).
    @Test func all8LanguagesSupportBothRegionsWithZeroDeepSeekAndZeroCrossRegionDrift() {
        #expect(LioAIProcessingRegion.defaultRegion == .beijing)
        let singaporeMarkers: [LioLanguage: String] = [
            .english: "Singapore",
            .chinese: "新加坡",
            .french: "Singapour",
            .japanese: "シンガポール",
            .russian: "Сингапур",
            .spanish: "Singapur",
            .korean: "싱가포르",
            .german: "Singapur",
        ]
        let beijingMarkers: [LioLanguage: String] = [
            .english: "Beijing",
            .chinese: "北京",
            .french: "Pékin",
            .japanese: "北京",
            .russian: "Пекин",
            .spanish: "Pekín",
            .korean: "베이징",
            .german: "Peking",
        ]
        for language in LioLanguage.allCases {
            let sg = singaporeMarkers[language]!
            let bj = beijingMarkers[language]!
            let provider = language == .chinese ? "阿里云百炼" : "Alibaba Cloud Model Studio"

            for region in LioAIProcessingRegion.allCases {
                let disclosed = [
                    LioConsentCopy.aiOnDetail(language, region: region),
                    LioConsentCopy.turnOffConfirm(language, region: region),
                    LioConsentCopy.turnOnConfirm(language, region: region),
                    LioConsentCopy.optInDetail(language, region: region),
                    LioConsentCopy.reconfirmDetail(language, region: region),
                ]
                for text in disclosed {
                    #expect(!text.isEmpty)
                    #expect(!text.localizedStandardContains("DeepSeek"), "\(language.wireCode)/\(region.rawValue) contains DeepSeek")
                    #expect(text.contains(provider), "\(language.wireCode)/\(region.rawValue) missing provider: \(text)")
                    switch region {
                    case .singaporeInternational:
                        #expect(text.contains(sg), "\(language.wireCode) SG copy missing \(sg): \(text)")
                        #expect(!text.contains(bj), "\(language.wireCode) SG copy leaked Beijing (\(bj)): \(text)")
                    case .beijing:
                        #expect(text.contains(bj), "\(language.wireCode) BJ copy missing \(bj): \(text)")
                        #expect(!text.contains(sg), "\(language.wireCode) BJ copy leaked Singapore (\(sg)): \(text)")
                    }
                }
            }
        }
    }
}
