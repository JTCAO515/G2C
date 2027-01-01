import CJMessageHTTP
import Foundation
import Observation
import SwiftUI

/// Supported production AI processing regions for Alibaba Cloud Model Studio (DashScope) (RT-01 / EX-02).
/// Default is `.beijing` (`cn-beijing`, unified Alibaba Cloud Model Studio Beijing for text & realtime voice, zero DeepSeek);
/// `.singaporeInternational` (`ap-southeast-1`) is retained as a parameterized SSOT extension. Switching regions
/// or bumping `disclosureVersion` automatically invalidates prior consent and triggers explicit Opt-In re-confirmation.
public enum LioAIProcessingRegion: String, CaseIterable, Codable, Hashable, Sendable {
    case beijing = "cn-beijing"
    case singaporeInternational = "ap-southeast-1"

    /// Default configured production region (JT final decision: Alibaba Cloud Model Studio Beijing `cn-beijing`).
    public static let defaultRegion: LioAIProcessingRegion = .beijing

    /// Canonical disclosure version bound to each processing region.
    public var disclosureVersion: String {
        switch self {
        case .beijing: "2027-01-bj-v2"
        case .singaporeInternational: "2027-01-sg-v2"
        }
    }
}

/// The traveller's choices for one account, on this device only: one file in the account's message folder, removed
/// with the account's other files on account deletion. Nothing is uploaded (a server record is a separate ticket).
@MainActor public struct LioConsentStore {
    nonisolated public static let directoryName = "consent"
    nonisolated public static let fileName = "consent.json"

    nonisolated public static func storageDirectory(inMessageDirectory directory: URL) -> URL {
        directory.appendingPathComponent(directoryName, isDirectory: true)
    }

    let directory: URL
    private var file: URL { directory.appendingPathComponent(Self.fileName) }

    /// The folder belongs to one account, so the store needs no notion of the current session: a change is checked
    /// against the session that asks for it (`LioConsent`), not against whoever built the home screen.
    public init(directory: URL) {
        self.directory = directory
    }

    struct Record: Codable, Equatable {
        let version: Int
        /// When the traveller agreed to keep the account's data on the servers in Hong Kong.
        let storageAgreedAt: Date
        /// Whether content may be sent to Alibaba Cloud Model Studio (default: Beijing `cn-beijing`), and when that last changed.
        let aiProcessing: Bool
        let aiChangedAt: Date
        /// #1999: whether Lio may offer to remember preferences. Absent until the traveller has been asked once. It lives
        /// in this file, the account's one consent file, so it is kept and erased with the other choices.
        var memory: Memory? = nil
        /// #3436: independent of notification settings. Existing accounts have no opt-in.
        var shareMutedReminderKinds: Bool? = nil
        /// RT-01 / EX-02: disclosure text version accepted or declined by the traveller (e.g. `"2027-01-bj-v2"`).
        /// Optional for backward-compatible decoding of historical v1 `consent.json` files.
        var aiDisclosureVersion: String? = nil
        /// RT-01 / EX-02: AI processing region accepted or declined by the traveller (e.g. `"cn-beijing"`).
        /// Optional for backward-compatible decoding of historical v1 `consent.json` files.
        var aiProcessingRegion: String? = nil
        /// EX-02: true once the traveller explicitly answered the AI opt-in / update prompt or toggled AI in Privacy.
        var aiChoiceExplicit: Bool? = nil

        var sharesMutedReminders: Bool {
            sharesMutedReminders(
                forRegion: LioAIProcessingRegion.defaultRegion.rawValue,
                disclosureVersion: LioAIProcessingRegion.defaultRegion.disclosureVersion
            )
        }

        func sharesMutedReminders(forRegion region: String, disclosureVersion: String) -> Bool {
            aiProcessing
                && aiDisclosureVersion == disclosureVersion
                && aiProcessingRegion == region
                && shareMutedReminderKinds == true
        }

        struct Memory: Codable, Equatable {
            let state: LioMemoryConsentWire.State
            let changedAt: Date
            /// The `request_id` of the write that carries this choice to the server; a retry sends the same one.
            let requestID: String
            let textVersion: String
            /// The server has answered this choice. Until then the choice is only on this device.
            let synced: Bool
        }
    }

    /// The saved choices, or nil. A damaged or newer file reads as no choice (`hasFile` tells it from no file).
    func load() throws -> Record? {
        let data: Data
        do {
            data = try Data(contentsOf: file)
        } catch let error as CocoaError where error.code == .fileReadNoSuchFile {
            return nil
        }
        guard let record = try? JSONDecoder().decode(Record.self, from: data), record.version == 1 else { return nil }
        return record
    }

    /// Whether a file is there, readable or not.
    var hasFile: Bool { FileManager.default.fileExists(atPath: file.path) }

    func save(_ record: Record) throws {
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        var storedDirectory = directory
        var attributes = URLResourceValues()
        attributes.isExcludedFromBackup = true
        try storedDirectory.setResourceValues(attributes)
        let data = try JSONEncoder().encode(record)
        #if os(iOS)
        try data.write(to: file, options: [.atomic, .completeFileProtection])
        #else
        try data.write(to: file, options: .atomic)
        #endif
    }

    func clear() throws {
        do {
            try FileManager.default.removeItem(at: file)
        } catch let error as CocoaError where error.code == .fileNoSuchFile {
            return
        }
    }
}

/// The account's consent, read from its own folder once when the home screen is made. Until the traveller has agreed
/// to the data storage nothing is allowed; AI processing is an explicit opt-in choice bound to a specific disclosure
/// version and processing region (RT-01 / EX-02, Apple 5.1.1 / 5.1.2(i)), and can be changed at any time without
/// locking out offline tools, saved items, show cards or SOS.
@MainActor @Observable
final class LioConsent {
    /// Default AI disclosure version aligned with Singapore International (`ap-southeast-1`) processing (RT-01 / EX-02).
    static let currentAIDisclosureVersion = LioAIProcessingRegion.defaultRegion.disclosureVersion
    /// Default AI processing region (Alibaba Cloud Model Studio International, Singapore — excluding mainland China).
    static let currentAIProcessingRegion = LioAIProcessingRegion.defaultRegion.rawValue

    /// Active AI processing region & disclosure version enforced by this `LioConsent` instance.
    let activeRegion: LioAIProcessingRegion
    let activeDisclosureVersion: String

    @ObservationIgnored private let store: LioConsentStore?
    private var record: LioConsentStore.Record?
    private(set) var revision = 0
    /// The storage-only record was made at sign-in and is not on disk yet (AI processing remains off until opt-in).
    private var implied = false

    /// `store` nil keeps the choices in memory for this session only (previews).
    init(
        store: LioConsentStore?,
        region: LioAIProcessingRegion = .defaultRegion,
        disclosureVersion: String? = nil
    ) {
        self.store = store
        self.activeRegion = region
        self.activeDisclosureVersion = disclosureVersion ?? region.disclosureVersion
        record = (try? store?.load()) ?? nil
    }

    /// The home screen's consent for a signed-in account (RT-01 / EX-02).
    /// Signing in agrees to Hong Kong account storage so the app opens without locking out offline tools, saved
    /// trips, show cards, or SOS, while **AI processing starts OFF (`aiProcessing = false`)** until the traveller
    /// gives explicit Opt-In consent for `activeDisclosureVersion` and `activeRegion`.
    /// A file that exists but can't be read is never replaced here: the account stays unagreed (AI processing off)
    /// until it makes an explicit choice.
    static func forSignedIn(
        store: LioConsentStore?,
        at date: Date = .now,
        region: LioAIProcessingRegion = .defaultRegion,
        disclosureVersion: String? = nil
    ) -> LioConsent {
        let consent = LioConsent(store: store, region: region, disclosureVersion: disclosureVersion)
        guard !consent.storageAgreed, store?.hasFile != true else { return consent }
        consent.record = LioConsentStore.Record(
            version: 1,
            storageAgreedAt: date,
            aiProcessing: false,
            aiChangedAt: date,
            aiDisclosureVersion: nil,
            aiProcessingRegion: nil,
            aiChoiceExplicit: false
        )
        consent.implied = true
        return consent
    }

    /// Writes the record made by `forSignedIn`, once, for a session that is still current. Until it is written (or if it
    /// can't be) the choice holds for this run only and the next start makes it again.
    func persistImpliedAgreement(isCurrent: @MainActor () -> Bool = { true }) {
        guard implied, isCurrent(), let record else { return }
        do { try store?.save(record) } catch { return }
        implied = false
    }

    /// The account has agreed to the data storage (by signing in), so the app may be used.
    var storageAgreed: Bool { record != nil }

    /// Persisted AI disclosure version from the account's latest explicit AI choice.
    var aiDisclosureVersion: String? { record?.aiDisclosureVersion }

    /// Persisted AI processing region from the account's latest explicit AI choice.
    var aiProcessingRegion: String? { record?.aiProcessingRegion }

    /// True only when the persisted AI disclosure version and processing region match this instance's active endpoint.
    var aiDisclosureMatchesCurrent: Bool {
        record?.aiDisclosureVersion == activeDisclosureVersion
            && record?.aiProcessingRegion == activeRegion.rawValue
    }

    /// True when an account previously had `aiProcessing == true` under an older disclosure version or different region
    /// (e.g. legacy Beijing/DeepSeek record with nil or mismatched version/region) and must re-confirm before AI resumes.
    var needsAIReconfirmation: Bool {
        guard let record else { return false }
        return record.aiProcessing && !aiDisclosureMatchesCurrent
    }

    /// True when the explicit Opt-In (or region/version re-confirmation) AI consent prompt should be presented before
    /// AI features are used. False once the user has explicitly turned AI on for the current version/region, or has
    /// explicitly declined AI processing (including legacy explicit opt-outs where `aiProcessing == false` and
    /// `aiChoiceExplicit == nil` from disk).
    var needsAIOptInPrompt: Bool {
        guard let record else { return true }
        if record.aiProcessing {
            return !aiDisclosureMatchesCurrent
        }
        // Explicitly answered false (either current explicit opt-out or legacy v1 explicit off from disk).
        if record.aiChoiceExplicit == true {
            return false
        }
        if record.aiChoiceExplicit == nil {
            // Historical v1 file saved on disk with `aiProcessing: false` only happened when user explicitly turned AI off.
            return false
        }
        // `aiChoiceExplicit == false`: fresh signed-in account that has not yet answered the Opt-In modal.
        return true
    }

    /// Content may be sent to Alibaba Cloud Model Studio (Singapore International).
    /// Fail-closed: requires BOTH `aiProcessing == true` AND an exact match on `currentAIDisclosureVersion`
    /// and `currentAIProcessingRegion` (RT-01 / EX-02).
    var aiProcessing: Bool {
        guard let record else { return false }
        return record.aiProcessing && aiDisclosureMatchesCurrent
    }

    /// Records the account's storage agreement and explicit AI processing choice bound to the current disclosure
    /// version and processing region. False (nothing changes) when the session is no longer current or can't be saved.
    @discardableResult
    func agree(aiProcessing: Bool, at date: Date = .now, isCurrent: @MainActor () -> Bool = { true }) -> Bool {
        guard isCurrent() else { return false }
        let new = LioConsentStore.Record(
            version: 1,
            storageAgreedAt: date,
            aiProcessing: aiProcessing,
            aiChangedAt: date,
            aiDisclosureVersion: activeDisclosureVersion,
            aiProcessingRegion: activeRegion.rawValue,
            aiChoiceExplicit: true
        )
        return save(new)
    }

    /// Turns AI processing on or off (from the Opt-In sheet or Me → Privacy). Records the active disclosure version
    /// and processing region alongside the explicit choice. An account with no record yet (its file couldn't be read)
    /// is agreed by this explicit choice. False when it can't be saved.
    @discardableResult
    func setAIProcessing(_ on: Bool, at date: Date = .now, isCurrent: @MainActor () -> Bool = { true }) -> Bool {
        guard isCurrent() else { return false }
        guard let record else { return agree(aiProcessing: on, at: date, isCurrent: isCurrent) }
        let keepMuted = on && record.sharesMutedReminders(forRegion: activeRegion.rawValue, disclosureVersion: activeDisclosureVersion)
        let new = LioConsentStore.Record(
            version: 1,
            storageAgreedAt: record.storageAgreedAt,
            aiProcessing: on,
            aiChangedAt: date,
            memory: record.memory,
            shareMutedReminderKinds: keepMuted ? true : nil,
            aiDisclosureVersion: activeDisclosureVersion,
            aiProcessingRegion: activeRegion.rawValue,
            aiChoiceExplicit: true
        )
        return save(new)
    }

    var sharesMutedReminders: Bool { aiProcessing && record?.shareMutedReminderKinds == true }

    /// Turning AI off also withdraws this opt-in. Turning AI back on never reinstates it.
    func setMutedReminderSharing(_ on: Bool, isCurrent: @MainActor () -> Bool) -> Bool {
        guard isCurrent(), store != nil, var updated = record, !on || aiProcessing else { return false }
        updated.shareMutedReminderKinds = on ? true : nil
        return save(updated)
    }

    // MARK: memory (#1999)

    /// The traveller's choice about memory suggestions on this device. `undecided` until they have been asked once.
    var memoryChoice: LioMemoryChoice {
        switch record?.memory?.state {
        case .granted?: .granted
        case .withdrawn?: .withdrawn
        case nil: .undecided
        }
    }

    /// The choice the server has not answered yet, to be written with exactly these values; nil when it has.
    var memoryUnsynced: LioMemoryConsentWire.Request? {
        guard let memory = record?.memory, !memory.synced else { return nil }
        return LioMemoryConsentWire.Request(state: memory.state, textVersion: memory.textVersion, requestID: memory.requestID)
    }

    /// What the chat does with memory suggestions under an answer (see `LioMemoryCandidateGate`).
    var memoryCandidateGate: LioMemoryCandidateGate {
        guard storageAgreed else { return .hide }
        switch memoryChoice {
        case .granted: return .show
        case .withdrawn: return .hide
        // AI processing is what generates suggestions: while it is off nothing is asked (docs/privacy §3.3).
        case .undecided: return aiProcessing ? .ask : .hide
        }
    }

    /// Records the answer to the one question, or a later change under Me → Privacy, before it takes effect: a choice
    /// that could not be saved never looks made. Every change is a new user action with its own `request_id`; choosing
    /// what is already chosen changes nothing. The write to the server follows (`LioMemoryConsentSync`); until it
    /// succeeds the choice is on this device only, and a withdrawal already stops the suggestions here.
    @discardableResult
    func setMemory(_ granted: Bool, requestID: String = LioMemoryConsentSync.newRequestID(), at date: Date = .now,
                   isCurrent: @MainActor () -> Bool = { true }) -> Bool {
        guard isCurrent(), let record else { return false }
        let state: LioMemoryConsentWire.State = granted ? .granted : .withdrawn
        if record.memory?.state == state { return true }
        let memory = LioConsentStore.Record.Memory(state: state, changedAt: date, requestID: requestID,
                                                   textVersion: LioMemoryConsentCopy.textVersion, synced: false)
        return replace(memory)
    }

    /// The server answered the write with this `request_id`. A later choice has another id and stays unsynced.
    func markMemorySynced(requestID: String) {
        guard let memory = record?.memory, memory.requestID == requestID, !memory.synced else { return }
        _ = replace(LioConsentStore.Record.Memory(state: memory.state, changedAt: memory.changedAt, requestID: memory.requestID,
                                                  textVersion: memory.textVersion, synced: true))
    }

    private func replace(_ memory: LioConsentStore.Record.Memory) -> Bool {
        guard var updated = record else { return false }
        updated.memory = memory
        return save(updated)
    }

    private func save(_ new: LioConsentStore.Record) -> Bool {
        do { try store?.save(new) } catch { return false }
        self.record = new
        implied = false
        revision += 1
        return true
    }
}

enum LioMemoryChoice: Equatable { case undecided, granted, withdrawn }

/// What the chat does with the memory suggestions that come with an answer.
enum LioMemoryCandidateGate: Equatable {
    /// Shown as buttons under the answer.
    case show
    /// Not shown yet: the question "let Lio remember your preferences?" comes first.
    case ask
    /// Not shown, and nothing is asked.
    case hide
}

private struct LioConsentKey: EnvironmentKey {
    static let defaultValue: LioConsent? = nil
}

private struct LioConsentSessionKey: EnvironmentKey {
    static let defaultValue: @MainActor () -> Bool = { true }
}

extension EnvironmentValues {
    /// Active AI processing region exposed across `CJShell` & `CJLioUser` privacy views (RT-01 / EX-02).
    @Entry public var lioAIProcessingRegion: LioAIProcessingRegion = .defaultRegion

    /// The account's consent record (#1747); nil only where no home screen made one (previews, tests).
    var lioConsent: LioConsent? {
        get { self[LioConsentKey.self] }
        set { self[LioConsentKey.self] = newValue }
    }

    /// Whether the signed-in session is still the current one, from the home screen's latest state (#1747).
    var lioConsentSessionIsCurrent: @MainActor () -> Bool {
        get { self[LioConsentSessionKey.self] }
        set { self[LioConsentSessionKey.self] = newValue }
    }
}

extension Optional where Wrapped == LioConsent {
    /// Whether content may go to the AI model: always when the build does not ask for consent.
    @MainActor var allowsAIProcessing: Bool { self?.aiProcessing ?? true }

    /// What to do with memory suggestions (#1999). With the memory flag off, or in a build that keeps no consent, nothing
    /// is asked and nothing is withheld, as before.
    @MainActor func memoryCandidateGate(featureOn: Bool) -> LioMemoryCandidateGate {
        guard featureOn, let consent = self else { return .show }
        return consent.memoryCandidateGate
    }
}

#if os(iOS)
/// Explicit Opt-In / region-update AI consent sheet (RT-01 / EX-02, Apple 5.1.1 / 5.1.2(i)).
/// Declining keeps offline tools, saved items, show cards and SOS fully usable without locking the app.
struct LioAIOptInConsentSheet: View {
    let language: LioLanguage
    let isReconfirmation: Bool
    var region: LioAIProcessingRegion = .defaultRegion
    @Binding var saveFailed: Bool
    let onChoose: (Bool) -> Void

    init(
        language: LioLanguage,
        isReconfirmation: Bool,
        region: LioAIProcessingRegion = .defaultRegion,
        saveFailed: Binding<Bool> = .constant(false),
        onChoose: @escaping (Bool) -> Void
    ) {
        self.language = language
        self.isReconfirmation = isReconfirmation
        self.region = region
        self._saveFailed = saveFailed
        self.onChoose = onChoose
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: LioTheme.Spacing.md) {
                    Text(isReconfirmation ? LioConsentCopy.reconfirmTitle(language) : LioConsentCopy.optInTitle(language))
                        .font(.title2.weight(.semibold))
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.consent.optin.title")
                    Text(isReconfirmation ? LioConsentCopy.reconfirmDetail(language, region: region) : LioConsentCopy.optInDetail(language, region: region))
                        .font(.body)
                        .foregroundStyle(LioTheme.ink)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.consent.optin.detail")
                    Text(LioConsentCopy.optInOfflineNote(language))
                        .font(.subheadline)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.consent.optin.offline")
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(LioTheme.Spacing.lg)
            }
            .safeAreaInset(edge: .bottom) {
                VStack(spacing: LioTheme.Spacing.sm) {
                    Button {
                        onChoose(true)
                    } label: {
                        Text(LioConsentCopy.allowAI(language))
                            .font(.body.weight(.semibold))
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(LioTheme.vermilion)
                    .accessibilityIdentifier("lio.consent.optin.allow")

                    Button {
                        onChoose(false)
                    } label: {
                        Text(LioConsentCopy.keepAIOff(language))
                            .font(.body.weight(.medium))
                            .foregroundStyle(LioTheme.ink)
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }
                    .buttonStyle(.bordered)
                    .accessibilityIdentifier("lio.consent.optin.decline")
                }
                .padding(.horizontal, LioTheme.Spacing.lg)
                .padding(.vertical, LioTheme.Spacing.md)
                .background(LioTheme.paper)
            }
            .background(LioTheme.paper)
            .navigationTitle(LioConsentCopy.aiTitle(language))
            .navigationBarTitleDisplayMode(.inline)
        }
        .interactiveDismissDisabled(false)
        .alert(language.pick(
            en: "Could not save your choice. Try again.",
            zh: "没能保存你的选择，请再试一次。",
            fr: "Impossible d’enregistrer votre choix. Réessayez.",
            ja: "選択を保存できませんでした。もう一度お試しください。",
            ru: "Не удалось сохранить выбор. Попробуйте ещё раз.",
            es: "No se pudo guardar tu elección. Inténtalo de nuevo.",
            ko: "선택을 저장하지 못했습니다. 다시 시도해 주세요.",
            de: "Deine Auswahl konnte nicht gespeichert werden. Bitte versuche es erneut."
        ), isPresented: $saveFailed) {
            Button(language.pick(en: "OK", zh: "好", fr: "OK", ja: "OK", ru: "ОК", es: "Aceptar", ko: "확인", de: "OK")) {}
        }
    }
}
#endif
