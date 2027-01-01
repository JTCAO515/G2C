import CJMessageClient
@testable import CJMessageHTTP
import Foundation
import HTTPTypes
import OpenAPIRuntime
import Testing
@testable import CJLioUser

@MainActor private final class MutedSession: MessageCredentialsProvider, SecureMessageStorage {
    var current = true
    var beforeSend: (() -> Void)?
    func bearer(for scope: StorageScope, lease: Lease) async throws -> String? {
        beforeSend?()
        return "synthetic"
    }
    func load(scope: StorageScope) throws -> Snapshot? { nil }
    func save(_ snapshot: Snapshot, scope: StorageScope) throws {}
}

private actor MutedWire: ClientTransport {
    private(set) var headers: [String?] = []
    private(set) var bodies: [Data] = []

    func send(_ request: HTTPRequest, body: HTTPBody?, baseURL: URL, operationID: String) async throws
        -> (HTTPResponse, HTTPBody?) {
        #expect(request.method == .post)
        headers.append(request.headerFields[HTTPField.Name("X-G2C-Muted-Reminder-Kinds")!])
        let original = try #require(body)
        bodies.append(try await Data(collecting: original, upTo: 16384))
        var response = HTTPResponse(status: .tooManyRequests)
        response.headerFields[.contentType] = "application/json"
        return (response, HTTPBody(Data(#"{"failure":"quota"}"#.utf8)))
    }
}

@MainActor struct LioMutedReminderSharingTests {
    private let account = UUID()
    private let session = MutedSession()
    private var root: URL { FileManager.default.temporaryDirectory.appendingPathComponent(account.uuidString) }
    private var store: LioConsentStore { .init(directory: LioConsentStore.storageDirectory(inMessageDirectory: root)) }

    private func choose(_ consent: LioConsent, _ on: Bool) -> Bool {
        consent.setMutedReminderSharing(on, isCurrent: { session.current })
    }

    @Test func eachPostChecksLiveChoiceIncludingARetryAfterBearerWait() async throws {
        let suite = "muted-test-" + UUID().uuidString
        let defaults = try #require(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite); try? FileManager.default.removeItem(at: root) }
        let consent = LioConsent.forSignedIn(store: store)
        #expect(consent.setAIProcessing(true))
        let scope = try StorageScope(environment: "fixture", account: account.uuidString)
        let recovery = MessageRecovery(storage: session)
        let endpoint = try MessageEndpoint(url: #require(URL(string: "https://synthetic.invalid")),
                                           maximumRequestBytes: 16384, maximumResponseBytes: 65536)
        let wire = MutedWire()
        let transport = try NoRedirectTransport(interceptedTransport: wire, messageEndpoint: endpoint,
                                                validateMessage: {}, lio: true)
        let client = LioTimelineHTTP(scope: scope, lease: try recovery.activate(scope), credentials: session, transport: transport)
        client.mutedReminderKinds = LioReminderMutedKinds.provider(account: account, messageDirectory: root,
            isCurrent: { session.current }, enabled: true, defaults: defaults)
        let original = try LioTimelineWire.Send(messageID: "m", text: "Fixture", locale: .english)
        func post() async throws { _ = try await client.submit(original) }
        try await post()
        #expect(choose(consent, true))
        try await post()
        let levels = LioReminderSettingsStore(defaults: defaults, scope: .init(account: account.uuidString))
        levels.edit { $0.set(.closedDay, .off) }
        try await post()
        session.beforeSend = { #expect(self.choose(consent, false)) }
        try await post()
        session.beforeSend = nil
        #expect(levels.load().level(.closedDay) == .off)
        #expect(choose(consent, true))
        session.current = false
        try await post()
        session.current = true
        #expect(consent.setAIProcessing(false))
        #expect(!choose(consent, true))
        try await post()
        #expect(consent.setAIProcessing(true))
        try await post()
        #expect(choose(consent, true))
        levels.edit { settings in
            for kind in LioReminderKind.allCases { settings.set(kind, .inApp) }
        }
        try await post()
        let recorded = await wire.headers
        #expect(recorded == [nil, "flight_change,train_check,leave", "closed_day,flight_change,train_check,leave", nil, nil, nil, nil, nil])
        #expect(await wire.bodies == Array(repeating: original.originalUTF8, count: recorded.count))
    }

    @Test func aFailedWriteCannotLookLikeAnOptInOrWithdrawal() throws {
        defer { try? FileManager.default.removeItem(at: root) }
        let consent = LioConsent.forSignedIn(store: store)
        try Data().write(to: root)
        #expect(!choose(consent, true))
        #expect(!consent.sharesMutedReminders)
        try FileManager.default.removeItem(at: root)
        try #require(consent.setAIProcessing(true))
        try #require(choose(consent, true))
        let file = store.directory.appendingPathComponent(LioConsentStore.fileName)
        try FileManager.default.removeItem(at: file)
        try FileManager.default.createDirectory(at: file, withIntermediateDirectories: false)
        #expect(!choose(consent, false))
        #expect(consent.sharesMutedReminders)
        let read = LioReminderMutedKinds.provider(account: account, messageDirectory: root,
            isCurrent: { true }, enabled: true, defaults: .standard)
        let send = try #require(read)
        #expect(send().isEmpty)
    }

    @Test func coldStartOldRecordAccountSwitchUnreadableAndCleanup() throws {
        let suite = "muted-test-" + UUID().uuidString
        let defaults = try #require(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite); try? FileManager.default.removeItem(at: root) }
        func provider(_ id: UUID, _ directory: URL) -> (@MainActor () -> [String])? {
            LioReminderMutedKinds.provider(account: id, messageDirectory: directory,
                isCurrent: { session.current }, enabled: true, defaults: defaults)
        }
        let send = try #require(provider(account, root))
        #expect(send().isEmpty)
        try FileManager.default.createDirectory(at: store.directory, withIntermediateDirectories: true)
        let file = store.directory.appendingPathComponent(LioConsentStore.fileName)
        try Data(#"{"version":1,"storageAgreedAt":0,"aiProcessing":true,"aiChangedAt":0}"#.utf8).write(to: file)
        let consent = LioConsent(store: store)
        // RT-01 / EX-02: legacy v1 consent without current disclosure version/region fails closed until re-confirmed.
        #expect(!consent.aiProcessing && consent.needsAIReconfirmation && !consent.sharesMutedReminders && send().isEmpty)
        #expect(!choose(consent, true))
        #expect(consent.setAIProcessing(true))
        #expect(consent.aiProcessing && !consent.sharesMutedReminders && send().isEmpty)
        session.current = false
        #expect(!choose(consent, true))
        session.current = true
        #expect(send().isEmpty)
        #expect(choose(consent, true))
        #expect(consent.setMemory(true))
        let later = LioConsent(store: store)
        #expect(later.sharesMutedReminders && later.memoryChoice == .granted)
        let cold = try #require(provider(account, root))
        #expect(cold() == ["flight_change", "train_check", "leave"])
        let other = UUID()
        #expect(provider(other, root) == nil)
        let otherSend = try #require(provider(other, root.appendingPathComponent(other.uuidString)))
        #expect(otherSend().isEmpty)
        session.current = false
        #expect(send().isEmpty && cold().isEmpty)
        session.current = true
        #expect(choose(later, false))
        #expect(send().isEmpty && cold().isEmpty)
        #expect(LioConsent(store: store).memoryChoice == .granted)
        #expect(choose(later, true))
        let data = try Data(contentsOf: file)
        try Data(#"{"version":1,"storageAgreedAt":0,"aiProcessing":false,"aiChangedAt":0,"shareMutedReminderKinds":true}"#.utf8)
            .write(to: file)
        #expect(send().isEmpty)
        try Data("bad".utf8).write(to: file)
        #expect(send().isEmpty)
        try data.write(to: file)
        try store.clear()
        #expect(send().isEmpty)
    }
}
