import CJStrictJSON
import Foundation
import Observation
#if os(iOS)
import CJMessageHTTP
#endif

/// Build 101 (#3378): the preset avatars. `G2CMeAvatarEnabled` in the build's Info.plist; off unless it says YES, and
/// off nothing reads or writes `/v4/me/avatar`.
enum LioAvatarFeature {
    static let infoKey = "G2CMeAvatarEnabled"
    static func enabled(infoValue: Any?) -> Bool { infoValue as? String == "YES" }
    static var enabledInBuild: Bool { enabled(infoValue: Bundle.main.object(forInfoDictionaryKey: infoKey)) }
}

/// The sixteen pictures a traveler can pick from. The raw values are the codes of contracts/me/ME-AVATAR-V1.md.
enum LioAvatarPreset: String, CaseIterable, Sendable {
    case panda, monkey, koi, crane, lantern, xiaolongbao, train, teapot
    case dragon, rabbit, cat, yak, tiger, deer, camel, swallow

    var assetName: String { "LioAvatarPreset-" + rawValue }

    var english: String {
        switch self {
        case .panda: "Panda"
        case .monkey: "Monkey"
        case .koi: "Koi"
        case .crane: "Crane"
        case .lantern: "Lantern"
        case .xiaolongbao: "Soup dumplings"
        case .train: "High-speed train"
        case .teapot: "Teapot"
        case .dragon: "Dragon"
        case .rabbit: "Rabbit"
        case .cat: "Cat"
        case .yak: "Yak"
        case .tiger: "Tiger"
        case .deer: "Deer"
        case .camel: "Camel"
        case .swallow: "Swallow"
        }
    }

    var chinese: String {
        switch self {
        case .panda: "熊猫"
        case .monkey: "猴子"
        case .koi: "锦鲤"
        case .crane: "仙鹤"
        case .lantern: "灯笼"
        case .xiaolongbao: "小笼包"
        case .train: "高铁"
        case .teapot: "茶壶"
        case .dragon: "龙"
        case .rabbit: "兔子"
        case .cat: "猫"
        case .yak: "牦牛"
        case .tiger: "老虎"
        case .deer: "鹿"
        case .camel: "骆驼"
        case .swallow: "燕子"
        }
    }
}

enum LioAvatarFailure: Error, Equatable {
    /// 404: the server has the feature off.
    case off
    /// Anything else: no session, no answer, a refusal, or a reply this build cannot read.
    case unavailable
}

/// GET and PUT `/v4/me/avatar` with the session's bearer. A request goes out only for the session it was built for,
/// and an answer that arrives after that session ended is dropped.
@MainActor public struct LioAvatarClient {
    typealias Exchange = @MainActor (URLRequest) async throws -> (Data, URLResponse)

    nonisolated static let version = "ME-AVATAR.1"
    static let maximumResponseBytes = 1_024

    let sessionID = UUID()
    let owner: LioProfileSetupClient.Owner
    private let baseURL: URL
    private let isCurrent: @MainActor () -> Bool
    private let bearer: @MainActor () -> String?
    private let exchange: Exchange

    init(baseURL: URL, owner: LioProfileSetupClient.Owner, isCurrent: @escaping @MainActor () -> Bool,
         bearer: @escaping @MainActor () -> String?, exchange: @escaping Exchange) {
        self.baseURL = baseURL
        self.owner = owner
        self.isCurrent = isCurrent
        self.bearer = bearer
        self.exchange = exchange
    }

    private struct Body: Encodable {
        let version = LioAvatarClient.version
        let avatarID: String?

        enum CodingKeys: String, CodingKey { case version, avatarID = "avatar_id" }

        init(avatarID: String?) { self.avatarID = avatarID }

        func encode(to encoder: Encoder) throws {
            var out = encoder.container(keyedBy: CodingKeys.self)
            try out.encode(version, forKey: .version)
            // "No avatar" is an explicit `null`: the service requires the key.
            try out.encode(avatarID, forKey: .avatarID)
        }
    }

    private enum Policy: StrictJSONPolicy {
        static let failure = LioAvatarFailure.unavailable
        static let requiresObjectRoot = true
        static let maximumDepth = 2
    }

    enum Value: Equatable {
        case known(LioAvatarPreset?)
        case unknownCode

        var preset: LioAvatarPreset? {
            if case .known(let value) = self { return value }
            return nil
        }
    }

    // Older display consumers treat an unfamiliar preset as empty. Verification needs the original distinction.
    func read() async throws -> LioAvatarPreset? { try await readValue().preset }
    func readValue() async throws -> Value { try await send(nil) }

    @discardableResult
    func save(_ preset: LioAvatarPreset?) async throws -> LioAvatarPreset? {
        let kept = try await send(Body(avatarID: preset?.rawValue))
        guard kept == .known(preset) else { throw LioAvatarFailure.unavailable }
        return preset
    }

    private func send(_ body: Body?) async throws -> Value {
        try Task.checkCancellation()
        guard isCurrent(), let token = bearer(), !token.isEmpty else { throw LioAvatarFailure.unavailable }
        let url = baseURL.appending(path: "v4/me/avatar")
        var request = URLRequest(url: url, timeoutInterval: 15)
        request.httpMethod = body == nil ? "GET" : "PUT"
        request.cachePolicy = .reloadIgnoringLocalAndRemoteCacheData
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        if let body {
            request.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONEncoder().encode(body)
        }
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await exchange(request)
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            try requireCurrentSession()
            throw LioAvatarFailure.unavailable
        }
        try requireCurrentSession()
        guard let http = response as? HTTPURLResponse, http.url == url, data.count <= Self.maximumResponseBytes else {
            throw LioAvatarFailure.unavailable
        }
        switch http.statusCode {
        case 200:
            var reader = StrictJSONReader<Policy>(bytes: Array(data))
            guard case .object(let fields) = try reader.document(), fields.count == 2,
                  case .string(Self.version) = fields["version"], let raw = fields["avatar_id"] else {
                throw LioAvatarFailure.unavailable
            }
            switch raw {
            case .null: return .known(nil)
            case .string(let code):
                guard let preset = LioAvatarPreset(rawValue: code) else { return .unknownCode }
                return .known(preset)
            default: throw LioAvatarFailure.unavailable
            }
        case 404: throw LioAvatarFailure.off
        default: throw LioAvatarFailure.unavailable
        }
    }

    private func requireCurrentSession() throws {
        try Task.checkCancellation()
        guard isCurrent() else { throw CancellationError() }
    }
}

#if os(iOS)
extension LioAvatarClient {
    /// nil unless the endpoint allows the beta and `G2CMeAvatarEnabled` is on.
    public static func internalBeta(endpoint: MessageEndpoint, owner: LioProfileSetupClient.Owner,
                                    isCurrent: @escaping @MainActor () -> Bool,
                                    bearer: @escaping @MainActor () -> String?) -> LioAvatarClient? {
        guard endpoint.allowsDemoBetaActivation, LioAvatarFeature.enabledInBuild else { return nil }
        return LioAvatarClient(baseURL: endpoint.url, owner: owner, isCurrent: isCurrent, bearer: bearer) { request in
            let policy = URLSessionConfiguration.ephemeral
            policy.timeoutIntervalForResource = 20
            policy.urlCache = nil
            policy.httpCookieStorage = nil
            policy.urlCredentialStorage = nil
            let delegate = LioRelayNoRedirect(bodyLength: request.httpBody?.count ?? 0, uploadFinished: nil)
            let session = URLSession(configuration: policy, delegate: delegate, delegateQueue: nil)
            defer { session.invalidateAndCancel() }
            let (stream, response) = try await session.bytes(for: request)
            guard response.expectedContentLength <= Self.maximumResponseBytes else { throw LioAvatarFailure.unavailable }
            var body = Data()
            for try await byte in stream {
                guard body.count < Self.maximumResponseBytes else { throw LioAvatarFailure.unavailable }
                body.append(byte)
            }
            return (body, response)
        }
    }
}
#endif

/// What Me shows and changes. Nothing is kept on the device; the pick is read from the service each time Me appears.
@MainActor @Observable
final class LioMeAvatarModel {
    /// The service answered for this account, so the entry can be shown.
    private(set) var available = false
    private(set) var selected: LioAvatarPreset?
    private(set) var busy = false
    enum Notice: Equatable {
        case readFailed, unconfirmed, unknownCode, currentMatches, currentDiffers, disabled

        func text(_ language: LioLanguage) -> String {
            switch self {
            case .readFailed: language.text("Couldn’t load your avatar.", "暂时无法显示头像。")
            case .unconfirmed: language.text("Avatar change unconfirmed. Check the current avatar before choosing again.",
                                             "头像变更结果未确认。请先核对当前头像，再重新选择。")
            case .unknownCode: language.text("This version can’t display the current avatar.", "当前版本无法显示这个头像。")
            case .currentMatches: language.text("The current avatar matches your choice.", "当前头像与所选一致。")
            case .currentDiffers: language.text("The current avatar differs from your choice.", "当前头像与所选不同。")
            case .disabled: language.text("Avatar changes are unavailable.", "暂时无法更改头像。")
            }
        }
    }

    private(set) var notice: Notice?

    func accessibilityLabel(_ language: LioLanguage) -> String {
        if let notice, failed { return notice.text(language) }
        guard let selected else { return language.text("Avatar: none", "头像：未选") }
        return language.text("Avatar: \(selected.english)", "头像：\(selected.chinese)")
    }

    var failed: Bool { notice == .unconfirmed || notice == .readFailed || notice == .unknownCode }
    private(set) var sessionID: UUID?
    @ObservationIgnored private var client: LioAvatarClient?
    @ObservationIgnored private var pending: LioAvatarClient.Value?
    @ObservationIgnored private var generation = 0

    func reset() {
        generation += 1
        sessionID = nil
        client = nil
        selected = nil
        notice = nil
        pending = nil
        available = false
        busy = false
    }

    func load(_ client: LioAvatarClient?) async {
        guard !Task.isCancelled else { return }
        guard let client else { reset(); return }
        if client.owner != self.client?.owner { reset() }
        if busy && client.sessionID == sessionID { return }
        // A replacement session for this owner must read again. Retire the old write callback.
        if busy {
            busy = false
            notice = .unconfirmed
        }
        self.client = client
        sessionID = client.sessionID
        generation += 1
        let asked = generation
        do {
            let value = try await client.readValue()
            guard generation == asked else { return }
            selected = value.preset
            available = true
            guard case .known = value else {
                notice = .unknownCode
                return
            }
            notice = pending.map { $0 == value ? .currentMatches : .currentDiffers }
            pending = nil
        } catch LioAvatarFailure.off {
            guard generation == asked else { return }
            selected = nil
            available = false
            notice = pending == nil ? nil : .disabled
        } catch {
            guard generation == asked else { return }
            notice = pending == nil ? .readFailed : .unconfirmed
        }
    }

    func checkCurrent() async { await load(client) }

    /// No automatic replay. Only a verified receipt establishes the outcome of this write.
    @discardableResult
    func choose(_ preset: LioAvatarPreset?) async -> Bool {
        guard let client, available, !busy, pending == nil, !failed else { return false }
        generation += 1
        let asked = generation
        busy = true
        pending = .known(preset)
        notice = nil
        defer { if generation == asked { busy = false } }
        do {
            let kept = try await client.save(preset)
            guard generation == asked else { return false }
            selected = kept
            pending = nil
            return true
        } catch LioAvatarFailure.off {
            guard generation == asked else { return false }
            selected = nil
            available = false
            notice = .disabled
        } catch {
            if generation == asked { notice = .unconfirmed }
        }
        return false
    }
}

#if os(iOS)
import SwiftUI

private struct LioAvatarClientKey: EnvironmentKey {
    static var defaultValue: LioAvatarClient? { nil }
}

extension EnvironmentValues {
    var lioAvatarClient: LioAvatarClient? {
        get { self[LioAvatarClientKey.self] }
        set { self[LioAvatarClientKey.self] = newValue }
    }
}

public extension View {
    /// Gives Me the signed-in account's avatar service. nil (the build switch is off) leaves Me as it is.
    func lioAvatar(_ client: LioAvatarClient?) -> some View { environment(\.lioAvatarClient, client) }
}

/// One preset in a circle.
struct LioAvatarImage: View {
    let preset: LioAvatarPreset
    let size: CGFloat

    var body: some View {
        Image(preset.assetName, bundle: .module)
            .resizable()
            .scaledToFill()
            .frame(width: size, height: size)
            .clipShape(Circle())
            .accessibilityHidden(true)
    }
}

/// The presets to pick from, wrapping at narrow widths. Tapping the picked one again is handled by the caller.
struct LioAvatarGrid: View {
    let selected: LioAvatarPreset?
    let label: (LioAvatarPreset) -> String
    let pick: (LioAvatarPreset) -> Void

    var body: some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 64), spacing: LioTheme.Spacing.sm)],
                  spacing: LioTheme.Spacing.sm) {
            ForEach(LioAvatarPreset.allCases, id: \.self) { preset in
                let on = preset == selected
                Button { pick(preset) } label: {
                    LioAvatarImage(preset: preset, size: 56)
                        .padding(4)
                        .overlay {
                            Circle().stroke(on ? LioTheme.vermilion : Color.clear, lineWidth: 3)
                        }
                        .frame(minWidth: 44, minHeight: 64)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(Text(verbatim: label(preset)))
                .accessibilityAddTraits(on ? .isSelected : [])
                .accessibilityIdentifier("lio.avatar.\(preset.rawValue)")
            }
        }
    }
}

struct LioAvatarStatus: View {
    let language: LioLanguage
    let model: LioMeAvatarModel
    @Environment(\.lioAvatarClient) private var client

    var body: some View {
        if let client, model.sessionID == client.sessionID, let notice = model.notice {
            VStack(alignment: .leading, spacing: LioTheme.Spacing.xxs) {
                Text(notice.text(language))
                    .font(.footnote)
                    .foregroundStyle(LioTheme.inkSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("lio.avatar.notice")
                if model.failed {
                    Button(language.text("Check current avatar", "核对当前头像")) {
                        Task {
                            guard client.sessionID == model.sessionID else { return }
                            await model.checkCurrent()
                        }
                    }
                    .buttonStyle(.borderless)
                    .frame(minHeight: 44)
                    .accessibilityIdentifier("lio.avatar.check")
                }
            }
        }
    }
}

/// Me's avatar: shows `fallback` until the service answers for this account, then a button that opens the picker.
struct LioMeAvatarSlot<Fallback: View>: View {
    let language: LioLanguage
    let model: LioMeAvatarModel
    var size: CGFloat = 60
    var showsEditBadge = true
    @ViewBuilder let fallback: () -> Fallback
    @State private var picking = false
    @Environment(\.lioAvatarClient) private var client

    var body: some View {
        if let client, model.sessionID == client.sessionID, model.available {
            Button { picking = true } label: {
                Group {
                    if let preset = model.selected {
                        LioAvatarImage(preset: preset, size: size)
                    } else {
                        Image(systemName: "person.crop.circle")
                            .resizable()
                            .scaledToFit()
                            .foregroundStyle(LioTheme.vermilion)
                            .frame(width: size, height: size)
                            .accessibilityHidden(true)
                    }
                }
                .overlay(alignment: .bottomTrailing) {
                    if showsEditBadge {
                        Image(systemName: "pencil.circle.fill")
                            .font(.system(size: 20))
                            .foregroundStyle(LioTheme.ink, LioTheme.surface)
                            .accessibilityHidden(true)
                    }
                }
                .contentShape(Circle())
            }
            .buttonStyle(.borderless)
            .disabled(model.busy || model.failed)
            .accessibilityLabel(model.accessibilityLabel(language))
            .accessibilityHint(model.failed ? "" : language.text("Change your avatar", "更换头像"))
            .accessibilityIdentifier("lio.me.avatar")
            .sheet(isPresented: $picking) {
                LioMeAvatarSheet(language: language, model: model, sessionID: client.sessionID)
            }
            .onChange(of: client.sessionID) { _, _ in picking = false }
        } else {
            fallback()
        }
    }
}

private struct LioMeAvatarSheet: View {
    let language: LioLanguage
    let model: LioMeAvatarModel
    let sessionID: UUID
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: LioTheme.Spacing.md) {
                    LioAvatarStatus(language: language, model: model)
                    LioAvatarGrid(selected: model.selected, label: { language.text($0.english, $0.chinese) }) { preset in
                        save(preset)
                    }
                    .disabled(model.failed)
                    if model.selected != nil && !model.failed {
                        Button(role: .destructive) { save(nil) } label: {
                            Text(language.text("Remove avatar", "不用头像"))
                                .frame(maxWidth: .infinity, minHeight: 44)
                        }
                        .accessibilityIdentifier("lio.avatar.remove")
                    }
                }
                .padding(LioTheme.Spacing.lg)
            }
            .disabled(model.busy || sessionID != model.sessionID)
            .opacity(sessionID == model.sessionID ? 1 : 0)
            .accessibilityHidden(sessionID != model.sessionID)
            .background(LioTheme.paper.ignoresSafeArea())
            .navigationTitle(language.text("Choose an avatar", "选择头像"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(language.text("Close", "关闭")) { dismiss() }
                }
            }
        }
        .presentationDetents([.medium, .large])
        .tint(LioTheme.vermilion)
    }

    private func save(_ preset: LioAvatarPreset?) {
        Task {
            guard model.sessionID == sessionID else { return }
            if await model.choose(preset) { dismiss() }
        }
    }
}
#endif
