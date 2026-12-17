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
    /// Posted after the service kept a pick or a removal. It carries nothing: a listener reads for its own account.
    nonisolated static let didSave = Notification.Name("LioAvatarClient.didSave")
    static let maximumResponseBytes = 1_024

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

    private struct Body: Codable {
        var version = LioAvatarClient.version
        let avatarID: String?

        enum CodingKeys: String, CodingKey { case version, avatarID = "avatar_id" }

        init(avatarID: String?) { self.avatarID = avatarID }

        init(from decoder: Decoder) throws {
            let values = try decoder.container(keyedBy: CodingKeys.self)
            version = try values.decode(String.self, forKey: .version)
            avatarID = try values.decode(String?.self, forKey: .avatarID)
        }

        func encode(to encoder: Encoder) throws {
            var out = encoder.container(keyedBy: CodingKeys.self)
            try out.encode(version, forKey: .version)
            // "No avatar" is an explicit `null`: the service requires the key.
            try out.encode(avatarID, forKey: .avatarID)
        }
    }

    /// The stored pick, or nil for none. A code this build does not know reads as none.
    func read() async throws -> LioAvatarPreset? { try await send(nil) }

    @discardableResult
    func save(_ preset: LioAvatarPreset?) async throws -> LioAvatarPreset? {
        let kept = try await send(Body(avatarID: preset?.rawValue))
        NotificationCenter.default.post(name: Self.didSave, object: nil)
        return kept
    }

    private func send(_ body: Body?) async throws -> LioAvatarPreset? {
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
            guard let answer = try? JSONDecoder().decode(Body.self, from: data), answer.version == Self.version else {
                throw LioAvatarFailure.unavailable
            }
            return answer.avatarID.flatMap(LioAvatarPreset.init(rawValue:))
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
    private(set) var failed = false

    @ObservationIgnored private var client: LioAvatarClient?
    /// Bumped on every account change, so an answer for the previous account changes nothing.
    @ObservationIgnored private var generation = 0
    /// Bumped when a save starts, so a read that was already on its way is dropped.
    @ObservationIgnored private var saves = 0

    func load(_ client: LioAvatarClient?) async {
        if client?.owner != self.client?.owner {
            generation += 1
            available = false
            selected = nil
            busy = false
            failed = false
        }
        self.client = client
        guard let client, !busy else { return }
        let asked = generation, savesBefore = saves
        do {
            let stored = try await client.read()
            guard generation == asked, saves == savesBefore, !busy else { return }
            selected = stored
            available = true
        } catch LioAvatarFailure.off {
            if generation == asked { available = false; selected = nil }
        } catch {
            // Offline or a server problem: what was last shown stays.
        }
    }

    /// True when the service kept the change. A failure leaves the previous pick on screen.
    @discardableResult
    func choose(_ preset: LioAvatarPreset?) async -> Bool {
        guard let client, available, !busy else { return false }
        let asked = generation
        busy = true
        saves += 1
        failed = false
        do {
            let kept = try await client.save(preset)
            guard generation == asked else { return false }
            selected = kept
            busy = false
            return true
        } catch {
            guard generation == asked else { return false }
            busy = false
            failed = !(error is CancellationError)
            return false
        }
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

/// The presets to pick from, four to a row. Tapping the picked one again is handled by the caller.
struct LioAvatarGrid: View {
    let selected: LioAvatarPreset?
    let label: (LioAvatarPreset) -> String
    let pick: (LioAvatarPreset) -> Void

    var body: some View {
        LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: LioTheme.Spacing.sm), count: 4),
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

/// Me's avatar: shows `fallback` until the service answers for this account, then a button that opens the picker.
struct LioMeAvatarSlot<Fallback: View>: View {
    let language: LioLanguage
    let model: LioMeAvatarModel
    var size: CGFloat = 60
    @ViewBuilder let fallback: () -> Fallback
    @State private var picking = false

    var body: some View {
        if model.available {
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
                    Image(systemName: "pencil.circle.fill")
                        .font(.system(size: 20))
                        .foregroundStyle(LioTheme.ink, LioTheme.surface)
                        .accessibilityHidden(true)
                }
                .contentShape(Circle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(model.selected.map { language.text("Avatar: \($0.english)", "头像：\($0.chinese)") }
                                ?? language.text("Avatar: none", "头像：未选"))
            .accessibilityHint(language.text("Change your avatar", "更换头像"))
            .accessibilityIdentifier("lio.me.avatar")
            .sheet(isPresented: $picking) { LioMeAvatarSheet(language: language, model: model) }
        } else {
            fallback()
        }
    }
}

private struct LioMeAvatarSheet: View {
    let language: LioLanguage
    let model: LioMeAvatarModel
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: LioTheme.Spacing.md) {
                    LioAvatarGrid(selected: model.selected, label: { language.text($0.english, $0.chinese) }) { preset in
                        save(preset)
                    }
                    if model.selected != nil {
                        Button(role: .destructive) { save(nil) } label: {
                            Text(language.text("Remove avatar", "不用头像"))
                                .frame(maxWidth: .infinity, minHeight: 44)
                        }
                        .accessibilityIdentifier("lio.avatar.remove")
                    }
                    if model.failed {
                        Text(language.text("Couldn’t save this just now. Try again.", "暂时没能保存，请再试一次。"))
                            .font(.footnote)
                            .foregroundStyle(LioTheme.danger)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                .padding(LioTheme.Spacing.lg)
            }
            .disabled(model.busy)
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
        Task { if await model.choose(preset) { dismiss() } }
    }
}
#endif
