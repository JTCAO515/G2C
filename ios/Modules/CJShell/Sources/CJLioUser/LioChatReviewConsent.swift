import CJMessageHTTP
import Foundation
import Observation
import SwiftUI

/// #2790 (E-4 #2649): the separate consent (PIPL art. 39) to having a de-identified sample of the account's chats read
/// by staff and analysed with Anthropic's model in the United States to improve Lio (privacy policy 1.3). Behind
/// `G2CChatReviewConsentEnabled`, off unless the build says YES; with it off nothing is asked, kept or sent.
///
/// The question is asked once per account, for every account. Saying no changes nothing else in the App: no feature
/// reads this choice. It can be changed at any time under Me → Privacy. It does not depend on the account's consent
/// record (`LioConsent`): the choice has its own file.
enum LioChatReviewConsentFeature {
    static let infoKey = "G2CChatReviewConsentEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }

    static func enabled(info: [String: Any]?) -> Bool {
        guard !LioAppStoreReleaseFeature.isAppStoreRelease(info: info) else { return false }
        return enabled(infoValue: info?[infoKey])
    }

    static var enabledInBuild: Bool {
        if LioAppStoreReleaseFeature.isAppStoreRelease() { return false }
        if enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) { return true }
        #if DEBUG
        return ProcessInfo.processInfo.arguments.contains("--lio-chat-review-consent-preview")
        #else
        return false
        #endif
    }
}

/// The traveller's choice for one account, on this device: one file in the account's message folder, removed with the
/// account's other files on account deletion (`LioChatReviewConsentCleanup`). The server keeps its own record, written
/// from this one (`LioChatReviewConsentSync`).
@MainActor public struct LioChatReviewConsentStore {
    nonisolated public static let directoryName = "chat-review-consent"
    nonisolated public static let fileName = "chat-review-consent.json"

    nonisolated public static func storageDirectory(inMessageDirectory directory: URL) -> URL {
        directory.appendingPathComponent(directoryName, isDirectory: true)
    }

    let directory: URL
    private var file: URL { directory.appendingPathComponent(Self.fileName) }

    public init(directory: URL) {
        self.directory = directory
    }

    struct Record: Codable, Equatable {
        let version: Int
        let state: LioChatReviewConsentWire.State
        let changedAt: Date
        /// The `request_id` of the write that carries this choice to the server; a retry sends the same one.
        let requestID: String
        /// The consent text the traveller answered. A grant of an older text is asked again.
        let textVersion: String
        /// The server has answered this choice. Until then the choice is only on this device.
        let synced: Bool
        /// This account agreed at some point that this device knows of, so "off" now is a withdrawal (reading stops from
        /// the next sample) rather than never having agreed. Absent in files written before it existed.
        var everGranted: Bool? = nil
    }

    /// The saved choice, or nil. A damaged or newer file reads as no choice (the server is asked before the question).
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
}

enum LioChatReviewChoice: Equatable { case undecided, granted, withdrawn }

/// The account's choice, read once from its own folder when the home screen is made. A change is saved before it
/// takes effect, so a choice that could not be saved never looks made, and only for a session that is still current.
@MainActor @Observable
final class LioChatReviewConsent {
    @ObservationIgnored private let store: LioChatReviewConsentStore?
    private var record: LioChatReviewConsentStore.Record?
    /// The server was asked this launch whether the account has already chosen (or there is no server to ask).
    private(set) var serverChecked: Bool
    private(set) var revision = 0

    /// `store` nil keeps the choice in memory for this session only (previews). `hasServer` false (previews, tests)
    /// means there is no server record to consult before asking.
    init(store: LioChatReviewConsentStore?, hasServer: Bool) {
        self.store = store
        record = (try? store?.load()) ?? nil
        serverChecked = !hasServer
    }

    var choice: LioChatReviewChoice {
        switch record?.state {
        case .granted?: .granted
        case .withdrawn?: .withdrawn
        case nil: .undecided
        }
    }

    /// The account agreed at some point (as far as this device knows): "off" is then a withdrawal, not "never agreed".
    var everGranted: Bool { record?.everGranted == true }

    /// Consent to the text the App shows now. A grant of an older text is not.
    var grantedCurrentText: Bool {
        record?.state == .granted && record?.textVersion == LioChatReviewConsentCopy.textVersion
    }

    /// Whether this account still has to be asked: never answered here, or it agreed to an older text. A refusal is
    /// never asked again. Nothing is asked until the server has said whether the account already chose elsewhere.
    var needsAsking: Bool {
        guard serverChecked else { return false }
        switch record?.state {
        case nil: return true
        case .granted?: return !grantedCurrentText
        case .withdrawn?: return false
        }
    }

    /// The choice the server has not answered yet, to be written with exactly these values; nil when it has.
    var unsynced: LioChatReviewConsentWire.Request? {
        guard let record, !record.synced else { return nil }
        return LioChatReviewConsentWire.Request(state: record.state, textVersion: record.textVersion, requestID: record.requestID)
    }

    /// The answer to the question or a later change under Me → Privacy. Every change is a new user action with its own
    /// `request_id`; choosing what is already chosen (for the current text) changes nothing.
    @discardableResult
    func set(_ granted: Bool, requestID: String = LioChatReviewConsentSync.newRequestID(), at date: Date = .now,
             isCurrent: @MainActor () -> Bool = { true }) -> Bool {
        guard isCurrent() else { return false }
        let state: LioChatReviewConsentWire.State = granted ? .granted : .withdrawn
        if let record, record.state == state, !granted || record.textVersion == LioChatReviewConsentCopy.textVersion {
            return true
        }
        return replace(.init(version: 1, state: state, changedAt: date, requestID: requestID,
                             textVersion: LioChatReviewConsentCopy.textVersion, synced: false,
                             everGranted: granted || everGranted))
    }

    /// The server answered the write with this `request_id`. A later choice has another id and stays unsynced.
    func markSynced(requestID: String) {
        guard let record, record.requestID == requestID, !record.synced else { return }
        _ = replace(.init(version: 1, state: record.state, changedAt: record.changedAt, requestID: record.requestID,
                          textVersion: record.textVersion, synced: true, everGranted: record.everGranted))
    }

    /// The server's record, read once per launch. It is the record the export reads, so what this device shows follows
    /// it (a choice made on another device included), except a change made here that the server has not answered yet:
    /// that one is written next and wins. nil: nothing could be read; what is known here stands.
    func finishServerCheck(_ receipt: LioChatReviewConsentWire.Receipt?, at date: Date = .now) {
        serverChecked = true
        guard let receipt, receipt.recorded, let textVersion = receipt.textVersion, record?.synced != false else { return }
        if record?.state == receipt.state, record?.textVersion == textVersion { return }
        _ = replace(.init(version: 1, state: receipt.state, changedAt: date, requestID: "server",
                          textVersion: textVersion, synced: true, everGranted: receipt.state == .granted || everGranted))
    }

    private func replace(_ new: LioChatReviewConsentStore.Record) -> Bool {
        do { try store?.save(new) } catch { return false }
        record = new
        revision += 1
        return true
    }
}

/// Carries the device's choice to the server (`PUT /v1/lio/chat-review/consent`), with the same `request_id` on every
/// retry. Until the server has answered, a withdrawal is only on this device: the screen says so.
@MainActor
enum LioChatReviewConsentSync {
    /// One per user action. `A-Za-z0-9._:-`, at most 128 characters.
    static func newRequestID() -> String { "cr-" + UUID().uuidString.lowercased() }

    enum Result: Equatable { case upToDate, refused(Int), unavailable }

    static func run(consent: LioChatReviewConsent, client: LioChatReviewConsentClient?, attempts: Int = 4,
                    isCurrent: @MainActor () -> Bool = { true },
                    pause: (Int) async -> Bool = { failures in
                        (try? await Task.sleep(for: .seconds(min(60, 2 << failures)))) != nil
                    }) async -> Result {
        guard let client else { return consent.unsynced == nil ? .upToDate : .unavailable }
        var failures = 0
        while let request = consent.unsynced {
            guard !Task.isCancelled, isCurrent() else { return .unavailable }
            do {
                switch try await client.put(request) {
                case .accepted(let receipt) where receipt.state == request.state:
                    consent.markSynced(requestID: request.requestID)
                    continue
                case .accepted:
                    failures += 1
                case .refused(let status):
                    return .refused(status)
                }
            } catch {
                if error is CancellationError || Task.isCancelled { return .unavailable }
                failures += 1
            }
            guard failures < attempts, await pause(failures) else { return .unavailable }
        }
        return .upToDate
    }

    /// Once per launch, before anything is asked: what the server holds. A change made here and not yet answered is
    /// written instead (`run`). If the server cannot be read, a device that knows nothing asks nothing this time, and a
    /// device with a choice keeps showing it; the next launch reads again.
    static func check(consent: LioChatReviewConsent, client: LioChatReviewConsentClient?,
                      isCurrent: @MainActor () -> Bool = { true }) async {
        guard !consent.serverChecked else { return }
        guard consent.unsynced == nil else { consent.finishServerCheck(nil); return }
        guard let client else { return }
        let outcome = try? await client.current()
        guard isCurrent(), !Task.isCancelled else { return }
        if case .accepted(let receipt)? = outcome {
            consent.finishServerCheck(receipt)
        } else if consent.choice != .undecided {
            consent.finishServerCheck(nil)
        }
    }
}

/// The wording. DRAFT (#2790): it restates privacy policy 1.3 (#2775) and waits for JT's approval together with the
/// policy; `textVersion` changes with every changed text once one has shipped, which asks everyone who agreed to an
/// older one again.
enum LioChatReviewConsentCopy {
    /// Sent as `consent_text_version`; only the version leaves the device. It must change whenever the policy changes
    /// anything these lines restate, wherever in the policy that is (contract `LIO-CHAT-REVIEW-CONSENT-V1.md`), and only
    /// then; a test pins the wording to it.
    static let textVersion = "chat-review-2026-12"

    /// Review gate status for legal consent copy (I18N-03).
    /// Only reviewed English and Simplified Chinese copy may stand as native-reviewed legal text;
    /// the 5 new languages explicitly fall back to reviewed English until human legal review completes.
    enum ReviewStatus: String, Equatable, Sendable {
        case reviewed
        case aiDraft = "ai_draft"
        case fallbackToEnglish = "fallback_to_english"
    }

    static func reviewStatus(for l: LioLanguage) -> ReviewStatus {
        switch l {
        case .english, .chinese: .reviewed
        case .french, .japanese, .russian, .spanish, .korean, .german: .fallbackToEnglish
        }
    }

    static func isNativeReviewed(_ l: LioLanguage) -> Bool {
        switch l {
        case .english, .chinese: true
        case .french, .japanese, .russian, .spanish, .korean, .german: false
        }
    }

    /// Resolves the language used for legal consent text. Never presents unreviewed drafts as reviewed legal text.
    static func effectiveCopyLanguage(for l: LioLanguage) -> LioLanguage {
        isNativeReviewed(l) ? l : .english
    }

    /// Honest notice shown above the English legal text when the user's selected language is not yet native-reviewed.
    static func unreviewedNotice(_ l: LioLanguage) -> String? {
        switch l {
        case .english, .chinese: nil
        case .french: "Cet avis de consentement est actuellement affiché dans sa version anglaise relue."
        case .japanese: "この同意文は現在、確認済みの英語版で表示されています。"
        case .russian: "Это уведомление о согласии пока отображается в проверенной английской версии."
        case .spanish: "Este aviso de consentimiento se muestra actualmente en su versión revisada en inglés."
        case .korean: "이 동의 안내문은 현재 검토된 영어 버전으로 표시됩니다."
        case .german: "Dieser Einwilligungshinweis wird derzeit in der geprüften englischen Fassung angezeigt."
        }
    }

    static func title(_ l: LioLanguage) -> String {
        effectiveCopyLanguage(for: l).text("May we read your chats to improve Lio?", "可以阅读你的对话来改进 Lio 吗？")
    }
    /// One screen, one answer, covering what policy 1.3 §6 says the consent tells: who receives it (name, country,
    /// contact), our purpose and method, Anthropic's own processing, the kinds of information, how to exercise rights
    /// with Anthropic, the main effect on the traveller, retention, and what changes on withdrawal.
    static func lines(_ l: LioLanguage, paths: LioPrivacyPaths? = nil) -> [String] {
        let effective = effectiveCopyLanguage(for: l)
        let path = paths?.privacy(effective) ?? effective.text("Me → Privacy", "「我的」→「隐私」")
        return [effective.text("What: only if you agree, and only from chats after you agree, we take a small sample of your Lio chats from time to time (what you sent and Lio’s replies, not your saved memories). A program de-identifies it on our servers in Hong Kong first.",
                "做什么：只有你同意后，我们才会读取你的对话，而且只从你同意之后的对话中不定期抽取一小部分（你发的文字和 Lio 的回答，不含你保存的记忆），先在我们位于中国香港的服务器上由程序去标识。"),
         effective.text("Why and how: it goes to our staff’s work computers in mainland China, where they read it or analyse it with the AI model Claude, provided from mainland China to Anthropic, PBC in the United States, to find where Lio got things wrong or didn’t help. We do not use it to train AI models.",
                "目的和方式：去标识后传到我们工作人员在中国大陆的工作电脑上，由他们阅读，或者用 AI 模型 Claude 分析（从中国大陆提供给位于美国的 Anthropic, PBC），找出 Lio 答错或没帮上的地方。我们不用它训练 AI 模型。"),
         effective.text("We use Anthropic’s service for individual users. Anthropic handles these conversations under its own terms and privacy policy, not on our instructions (to provide and maintain its service, for safety and misuse review, to comply with law), and keeps them for a period it sets; we have turned off the setting that lets Anthropic use them to improve its models. Contact: privacy@anthropic.com; privacy policy: www.anthropic.com/legal/privacy, also where you exercise your rights with Anthropic. What we send carries no account, so Anthropic may be unable to find it by who you are.",
                "我们使用的是 Anthropic 面向个人用户的服务。Anthropic 按其自己的条款和隐私政策处理这些内容，不是受我们委托（为提供和维护服务、安全与防滥用审查、遵守法律等），保存期限由它确定；我们已关闭「用这些内容改进 Anthropic 模型」的选项。联系方式：privacy@anthropic.com；隐私政策：www.anthropic.com/legal/privacy，你也可以通过这些方式向 Anthropic 行使权利。发给 Anthropic 的内容不带你的账号，所以 Anthropic 可能无法按你的身份找出。"),
         effective.text("Main effect on you: de-identification only catches common formats. Names, addresses, where you went, or health information put in other words can stay in the text. They are not needed to improve the service, but once sent, Anthropic may keep them under its terms.",
                "对你的主要影响：去标识只能处理常见格式，人名、地址、行踪、换了说法的健康信息等可能留在文字里。这些信息不是改进服务所必需的，但一旦发出，可能由 Anthropic 按其条款保存。"),
         effective.text("Our copy is deleted once read, and kept no longer than 30 days.",
                "我们这边的副本读完即删，最长保存 30 天。"),
         effective.text("If you don’t agree, we do not read your chats, and nothing else in the app changes. You can withdraw at any time under \(path), or by emailing hello@go2china.space with your account (for example your invite code); withdrawing does not affect processing that already took place.",
                "不同意的，我们不读取你的对话，App 其他功能都不受影响。你可以随时在\(path)里撤回，也可以发邮件到 hello@go2china.space 撤回（请注明你的账号，例如邀请码）；撤回不影响撤回前已经进行的处理。")]
    }
    static func agree(_ l: LioLanguage) -> String { effectiveCopyLanguage(for: l).text("Agree", "同意") }
    static func decline(_ l: LioLanguage) -> String { effectiveCopyLanguage(for: l).text("Don’t agree", "不同意") }

    // Me → Privacy
    static func settingTitle(_ l: LioLanguage) -> String {
        effectiveCopyLanguage(for: l).text("Reading chats to improve Lio", "为改进服务阅读对话")
    }
    static func settingOnDetail(_ l: LioLanguage) -> String {
        effectiveCopyLanguage(for: l).text(
            "On: only chats after you agreed may be sampled, de-identified, read by our staff and analysed with Anthropic in the United States.",
            "已同意：只有你同意之后的对话可能被抽取、去标识后由工作人员阅读，并用位于美国的 Anthropic 分析。")
    }
    /// Never agreed (or agreed only to an older text, which the export does not count).
    static func settingOffDetail(_ l: LioLanguage) -> String {
        effectiveCopyLanguage(for: l).text("Off: we will not read your chats.", "未同意：我们不会读取你的对话。")
    }
    /// Agreed before and withdrew (policy 1.3 section 8).
    static func settingWithdrawnDetail(_ l: LioLanguage) -> String {
        effectiveCopyLanguage(for: l).text(
            "Withdrawn: from the next sample on, we no longer read your chats. Samples already taken are deleted within 30 days; withdrawing does not affect processing before it.",
            "已撤回：从下一次抽取起不再读取你的对话。已经抽取的副本最长 30 天内删除；撤回不影响撤回前已经进行的处理。")
    }
    static func turnOn(_ l: LioLanguage) -> String { effectiveCopyLanguage(for: l).text("Review and agree", "查看并同意") }
    static func turnOff(_ l: LioLanguage) -> String { effectiveCopyLanguage(for: l).text("Withdraw consent", "撤回同意") }
    static func syncing(_ l: LioLanguage) -> String {
        effectiveCopyLanguage(for: l).text("Saving your choice with your account…", "正在把你的选择保存到账号……")
    }
    static func failed(_ l: LioLanguage) -> String {
        effectiveCopyLanguage(for: l).text("Couldn’t save your choice. Try again.", "没能保存你的选择，请再试一次。")
    }
    static func ok(_ l: LioLanguage) -> String {
        switch l {
        case .english: "OK"
        case .chinese: "好"
        case .french: "OK"
        case .japanese: "OK"
        case .russian: "ОК"
        case .spanish: "OK"
        case .korean: "확인"
        case .german: "OK"
        }
    }
}

#if os(iOS)
/// The one-time question. Two answers, none preselected; "Don't agree" is an answer and is never asked again.
struct LioChatReviewConsentSheet: View {
    let language: LioLanguage
    let answer: (Bool) -> Void
    @Environment(\.lioPrivacyPaths) private var privacyPaths

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.sm) {
                if let notice = LioChatReviewConsentCopy.unreviewedNotice(language) {
                    Text(notice)
                        .font(.footnote)
                        .foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("lio.chat-review.consent.fallback-notice")
                }
                Text(LioChatReviewConsentCopy.title(language))
                    .font(.title3.weight(.semibold)).foregroundStyle(LioTheme.ink)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
                    .accessibilityIdentifier("lio.chat-review.consent.title")
                ForEach(LioChatReviewConsentCopy.lines(language, paths: privacyPaths), id: \.self) { line in
                    Text(line).font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                VStack(spacing: LioTheme.Spacing.xs) {
                    choice(LioChatReviewConsentCopy.agree(language), id: "lio.chat-review.consent.agree") { answer(true) }
                    choice(LioChatReviewConsentCopy.decline(language), id: "lio.chat-review.consent.decline") { answer(false) }
                }
                .padding(.top, LioTheme.Spacing.xs)
            }
            .padding(LioTheme.Spacing.md)
        }
        .background(LioTheme.paper)
        .interactiveDismissDisabled()
        .accessibilityIdentifier("lio.chat-review.consent")
    }

    /// Both answers look the same, so neither reads as the expected one.
    private func choice(_ title: String, id: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title)
                .font(.body.weight(.semibold)).foregroundStyle(LioTheme.vermilion)
                .multilineTextAlignment(.center)
                .frame(maxWidth: .infinity, minHeight: 48)
                .overlay(RoundedRectangle(cornerRadius: LioTheme.Radius.card)
                    .stroke(LioTheme.vermilion, lineWidth: LioTheme.outlineWidth))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier(id)
    }
}

/// Me → Privacy: the choice, on or off. Withdrawing needs no confirmation (never harder than agreeing).
struct LioChatReviewSection: View {
    let language: LioLanguage
    let consent: LioChatReviewConsent
    @State private var couldNotSave = false
    /// Agreeing here shows the same full notice as the one-time question: consent is never recorded from a button
    /// that showed less. Withdrawing is one tap.
    @State private var showsNotice = false
    @Environment(\.lioConsentSessionIsCurrent) private var sessionIsCurrent

    var body: some View {
        let on = consent.grantedCurrentText
        Section {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xs) {
                Text(LioChatReviewConsentCopy.settingTitle(language)).font(.headline).foregroundStyle(LioTheme.ink)
                Text(on ? LioChatReviewConsentCopy.settingOnDetail(language)
                     : consent.choice == .withdrawn && consent.everGranted
                        ? LioChatReviewConsentCopy.settingWithdrawnDetail(language)
                        : LioChatReviewConsentCopy.settingOffDetail(language))
                    .font(.subheadline).foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.privacy.chat-review-detail")
                if consent.unsynced != nil {
                    Text(LioChatReviewConsentCopy.syncing(language))
                        .font(.footnote).foregroundStyle(LioTheme.inkSecondary)
                        .accessibilityIdentifier("lio.privacy.chat-review-syncing")
                }
                Button {
                    if on {
                        if !consent.set(false, isCurrent: sessionIsCurrent) { couldNotSave = true }
                    } else {
                        showsNotice = true
                    }
                } label: {
                    Text(on ? LioChatReviewConsentCopy.turnOff(language) : LioChatReviewConsentCopy.turnOn(language))
                        .font(.body.weight(.semibold)).foregroundStyle(LioTheme.vermilion)
                        .frame(minHeight: 44, alignment: .leading)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("lio.privacy.chat-review-toggle")
            }
            .padding(.vertical, 4)
        }
        .lioRow()
        .alert(LioChatReviewConsentCopy.failed(language), isPresented: $couldNotSave) {
            Button(LioChatReviewConsentCopy.ok(language)) {}
        }
        .sheet(isPresented: $showsNotice) {
            LioChatReviewConsentSheet(language: language) { granted in
                showsNotice = false
                if !consent.set(granted, isCurrent: sessionIsCurrent) { couldNotSave = true }
            }
        }
    }
}

/// Me → Privacy where no consent record is kept (previews): only this choice.
struct LioChatReviewPrivacyView: View {
    let language: LioLanguage
    let consent: LioChatReviewConsent

    var body: some View {
        List { LioChatReviewSection(language: language, consent: consent) }
            .lioPage()
            .navigationTitle(LioConsentCopy.privacyTitle(language))
            .navigationBarTitleDisplayMode(.inline)
    }
}
#endif

private struct LioChatReviewConsentKey: EnvironmentKey {
    static let defaultValue: LioChatReviewConsent? = nil
}

extension EnvironmentValues {
    /// The account's chat review consent (#2790); nil when the build does not ask for it.
    var lioChatReviewConsent: LioChatReviewConsent? {
        get { self[LioChatReviewConsentKey.self] }
        set { self[LioChatReviewConsentKey.self] = newValue }
    }
}
