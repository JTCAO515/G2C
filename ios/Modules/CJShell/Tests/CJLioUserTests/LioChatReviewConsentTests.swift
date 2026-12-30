import CJMessageHTTP
import CryptoKit
import Foundation
import Testing
@testable import CJLioUser

/// #2790 (E-4 #2649): the separate consent to having chats read to improve Lio, asked once per account, kept on the
/// device in its own file, changed under Me → Privacy and written to the server (red line: privacy, cross-border).
@MainActor
struct LioChatReviewConsentTests {
    private let current = LioChatReviewConsentCopy.textVersion

    private func temporaryRoot() throws -> URL {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("chat-review-consent-" + UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: false)
        return root
    }

    private func store(_ root: URL) -> LioChatReviewConsentStore {
        LioChatReviewConsentStore(directory: LioChatReviewConsentStore.storageDirectory(inMessageDirectory: root))
    }

    private func consent(_ root: URL, hasServer: Bool = true) -> LioChatReviewConsent {
        LioChatReviewConsent(store: store(root), hasServer: hasServer)
    }

    private func receipt(_ state: LioChatReviewConsentWire.State, recorded: Bool = true,
                         version: String? = LioChatReviewConsentCopy.textVersion) -> LioChatReviewConsentClient.Outcome {
        .accepted(.init(state: state, recorded: recorded, textVersion: recorded ? version : nil))
    }

    /// A server that answers reads with `read` and records every write.
    private final class Server {
        var read: () throws -> LioChatReviewConsentClient.Outcome
        var write: (LioChatReviewConsentWire.Request) throws -> LioChatReviewConsentClient.Outcome
        var puts: [LioChatReviewConsentWire.Request] = []
        var reads = 0
        init(read: @escaping () throws -> LioChatReviewConsentClient.Outcome = { throw URLError(.notConnectedToInternet) },
             write: @escaping (LioChatReviewConsentWire.Request) throws -> LioChatReviewConsentClient.Outcome = {
                 .accepted(.init(state: $0.state, recorded: true, textVersion: $0.textVersion)) }) {
            self.read = read
            self.write = write
        }

        @MainActor func client() -> LioChatReviewConsentClient {
            LioChatReviewConsentClient(send: { [self] request in puts.append(request); return try write(request) },
                                       read: { [self] in reads += 1; return try read() })
        }
    }

    // MARK: the flag

    @Test func flagIsOffUnlessTheBuildSaysYes() {
        #expect(LioChatReviewConsentFeature.infoKey == "G2CChatReviewConsentEnabled")
        #expect(!LioChatReviewConsentFeature.enabled(infoValue: nil))
        #expect(!LioChatReviewConsentFeature.enabled(infoValue: "NO"))
        #expect(!LioChatReviewConsentFeature.enabled(infoValue: true))
        #expect(LioChatReviewConsentFeature.enabled(infoValue: "YES"))
        #expect(!LioChatReviewConsentFeature.enabledInBuild, "the test bundle sets no flag")
    }

    @Test func infoPlistReadsTheFlagFromABuildSettingThatNoConfigurationSets() throws {
        let ios = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
        let plist = try String(contentsOf: ios.appendingPathComponent("App/Info.plist"), encoding: .utf8)
        let project = try String(contentsOf: ios.appendingPathComponent("CJProbeApp.xcodeproj/project.pbxproj"), encoding: .utf8)
        #expect(plist.contains("<key>G2CChatReviewConsentEnabled</key><string>$(G2C_CHAT_REVIEW_CONSENT_ENABLED)</string>"))
        #expect(!project.contains("G2C_CHAT_REVIEW_CONSENT_ENABLED"), "off unless the release script passes it")
    }

    @Test func flagIsListedAndNotOnInTheRelease() throws {
        let root = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let manifest = try #require(JSONSerialization.jsonObject(with: Data(contentsOf:
            root.appendingPathComponent("tooling/release/app_flags.json"))) as? [String: Any])
        let flags = try #require(manifest["flags"] as? [[String: String]])
        #expect(flags.contains(["setting": "G2C_CHAT_REVIEW_CONSENT_ENABLED", "plist": "G2CChatReviewConsentEnabled"]))
        let release = try #require(manifest["release"] as? [String: Any])
        let releaseOn = try #require(release["on"] as? [String])
        #expect(!releaseOn.contains("G2C_CHAT_REVIEW_CONSENT_ENABLED"))
        let appstore = try #require(manifest["appstore"] as? [String: Any])
        let appstoreOn = try #require(appstore["on"] as? [String])
        #expect(!appstoreOn.contains("G2C_CHAT_REVIEW_CONSENT_ENABLED"))
    }

    // MARK: asking once

    @Test func nothingIsAskedBeforeTheServerSaysWhetherTheAccountAlreadyChose() async throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let value = consent(root)
        #expect(value.choice == .undecided && !value.needsAsking)
        // Offline or a server error: still nothing asked; the next launch checks again.
        let offline = Server()
        await LioChatReviewConsentSync.check(consent: value, client: offline.client())
        #expect(!value.needsAsking && offline.reads == 1)
        let refused = Server(read: { .refused(status: 403) })
        await LioChatReviewConsentSync.check(consent: value, client: refused.client())
        #expect(!value.needsAsking)
        // Never chosen anywhere: ask.
        let never = Server(read: { self.receipt(.withdrawn, recorded: false) })
        await LioChatReviewConsentSync.check(consent: value, client: never.client())
        #expect(value.needsAsking && value.choice == .undecided)
        await LioChatReviewConsentSync.check(consent: value, client: never.client())
        #expect(never.reads == 1, "checked once per launch")
    }

    @Test func aChoiceTheServerAlreadyHasIsNotAskedAgainOnANewDevice() async throws {
        for (state, choice) in [(LioChatReviewConsentWire.State.granted, LioChatReviewChoice.granted), (.withdrawn, .withdrawn)] {
            let root = try temporaryRoot()
            defer { try? FileManager.default.removeItem(at: root) }
            let value = consent(root)
            await LioChatReviewConsentSync.check(consent: value, client: Server(read: { self.receipt(state) }).client())
            #expect(!value.needsAsking && value.choice == choice && value.unsynced == nil, "nothing to write back")
            #expect(consent(root).choice == choice, "kept on the device")
        }
    }

    @Test func aGrantOfAnOlderTextIsAskedAgainButARefusalNeverIs() async throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let old = consent(root)
        await LioChatReviewConsentSync.check(consent: old, client: Server(read: { self.receipt(.granted, version: "chat-review-2026-01") }).client())
        #expect(old.choice == .granted && !old.grantedCurrentText && old.needsAsking)
        #expect(old.set(true))
        #expect(old.grantedCurrentText && !old.needsAsking && old.unsynced?.textVersion == current)

        let other = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: other) }
        let refused = consent(other)
        await LioChatReviewConsentSync.check(consent: refused, client: Server(read: { self.receipt(.withdrawn, version: "chat-review-2026-01") }).client())
        #expect(refused.choice == .withdrawn && !refused.needsAsking)
    }

    @Test func anUnsentChoiceOnThisDeviceSkipsTheServerAndSurvivesARelaunch() async throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let first = consent(root, hasServer: false)
        #expect(first.needsAsking, "with no server to consult (previews) the question comes at once")
        #expect(first.set(false))
        #expect(first.choice == .withdrawn && !first.needsAsking)
        let again = consent(root)
        let server = Server(read: { self.receipt(.granted) })
        await LioChatReviewConsentSync.check(consent: again, client: server.client())
        #expect(server.reads == 0 && again.choice == .withdrawn && !again.needsAsking, "the unsent withdrawal wins")
    }

    @Test func aChoiceMadeOnAnotherDeviceIsShownHereOnTheNextLaunch() async throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let here = consent(root)
        await LioChatReviewConsentSync.check(consent: here, client: Server(read: { self.receipt(.withdrawn) }).client())
        #expect(here.choice == .withdrawn && here.unsynced == nil)
        // Another device agreed; the server now says granted. The next launch here shows that.
        let next = consent(root)
        await LioChatReviewConsentSync.check(consent: next, client: Server(read: { self.receipt(.granted) }).client())
        #expect(next.choice == .granted && next.grantedCurrentText && next.unsynced == nil && !next.needsAsking)
        // A launch where the server cannot be read keeps what is known and asks nothing.
        let offline = consent(root)
        await LioChatReviewConsentSync.check(consent: offline, client: Server().client())
        #expect(offline.choice == .granted && !offline.needsAsking && offline.serverChecked)
    }

    // MARK: changing it

    @Test func everyChangeIsSavedFirstWithItsOwnRequestAndRepeatsChangeNothing() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let value = consent(root, hasServer: false)
        #expect(value.set(true, requestID: "cr-1"))
        #expect(value.unsynced == LioChatReviewConsentWire.Request(state: .granted, textVersion: current, requestID: "cr-1"))
        #expect(value.set(true, requestID: "cr-2"))
        #expect(value.unsynced?.requestID == "cr-1", "choosing what is chosen writes nothing")
        #expect(value.set(false, requestID: "cr-3"))
        #expect(value.choice == .withdrawn && value.unsynced?.requestID == "cr-3")
        let ended = value.set(true, isCurrent: { false })
        #expect(!ended, "a session that ended changes nothing")
        #expect(consent(root).choice == .withdrawn)
    }

    @Test func aChoiceThatCannotBeSavedNeverLooksMade() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        // A file where the folder should be: the save fails.
        try Data().write(to: LioChatReviewConsentStore.storageDirectory(inMessageDirectory: root))
        let value = consent(root, hasServer: false)
        #expect(!value.set(true))
        #expect(value.choice == .undecided && value.needsAsking)
    }

    @Test func itsOwnFileLeavesTheFirstLaunchConsentAlone() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        #expect(consent(root, hasServer: false).set(true))
        let files = try FileManager.default.contentsOfDirectory(atPath: root.path)
        #expect(files == [LioChatReviewConsentStore.directoryName])
        #expect(LioChatReviewConsentStore.directoryName != LioConsentStore.directoryName)
    }

    // MARK: the server

    @Test func theChoiceIsWrittenWithTheSameRequestUntilTheServerAnswers() async throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let value = consent(root)
        #expect(value.set(true, requestID: "cr-a"))
        var failures = 0
        let server = Server(write: { request in
            failures += 1
            if failures < 3 { throw URLError(.timedOut) }
            return .accepted(.init(state: request.state, recorded: true, textVersion: request.textVersion))
        })
        let result = await LioChatReviewConsentSync.run(consent: value, client: server.client(), pause: { _ in true })
        #expect(result == .upToDate && value.unsynced == nil)
        #expect(server.puts.map(\.requestID) == ["cr-a", "cr-a", "cr-a"])
        #expect(consent(root).unsynced == nil, "the answer is kept")
    }

    @Test func aRefusalStopsAndKeepsTheChoiceOnTheDevice() async throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let value = consent(root)
        #expect(value.set(false))
        let result = await LioChatReviewConsentSync.run(consent: value, client: Server(write: { _ in .refused(status: 409) }).client())
        #expect(result == .refused(409) && value.choice == .withdrawn && value.unsynced != nil)
    }

    @Test func noClientWritesNothingAndSaysSo() async throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let value = consent(root, hasServer: false)
        #expect(await LioChatReviewConsentSync.run(consent: value, client: nil) == .upToDate)
        #expect(value.set(true))
        #expect(await LioChatReviewConsentSync.run(consent: value, client: nil) == .unavailable)
    }

    /// The wording and its version move together: once a text has shipped, any change to what the notice says must
    /// come with a new `textVersion` (contract LIO-CHAT-REVIEW-CONSENT-V1.md), and then this pin is updated with both.
    /// Before the first release (now: chat-review-2026-12 awaits JT) the draft may change under the same version.
    @Test func theWordingIsPinnedToItsVersionAndContainsZeroAnthropicResidue() throws {
        let shown = [LioLanguage.english, .chinese].flatMap { l in
            [LioChatReviewConsentCopy.title(l)] + LioChatReviewConsentCopy.lines(l)
                + [LioChatReviewConsentCopy.agree(l), LioChatReviewConsentCopy.decline(l)]
        }.joined(separator: "\n")
        let digest = SHA256.hash(data: Data(shown.utf8)).map { String(format: "%02x", $0) }.joined()
        #expect(LioChatReviewConsentCopy.textVersion == "chat-review-2026-12-v2")
        #expect(digest == "76d6cab293fe8986f6f59ee46a53d937c312a2496048d49a9350724e2f9e42e7", "the consent text changed: give it a new textVersion and update this pin")

        let allCopy = ([shown] + LioLanguage.allCases.flatMap { l in
            [
                LioChatReviewConsentCopy.settingTitle(l),
                LioChatReviewConsentCopy.settingOnDetail(l),
                LioChatReviewConsentCopy.settingOffDetail(l),
                LioChatReviewConsentCopy.settingWithdrawnDetail(l),
            ]
        }).joined(separator: "\n").lowercased()
        #expect(!allCopy.contains("anthropic"))
        #expect(!allCopy.contains("claude"))
        #expect(!allCopy.contains("privacy@anthropic.com"))

        let sourceURL = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Sources/CJLioUser/LioChatReviewConsent.swift")
        let source = try String(contentsOf: sourceURL, encoding: .utf8).lowercased()
        #expect(!source.contains("anthropic"))
        #expect(!source.contains("claude"))
    }

    /// Me → Privacy tells "never agreed" from "withdrew" (policy 1.3 section 8: reading stops from the next sample).
    @Test func offAfterAGrantIsAWithdrawalAndSurvivesARelaunch() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let first = consent(root, hasServer: false)
        #expect(first.set(false))
        #expect(first.choice == .withdrawn && !first.everGranted, "declining the question is not a withdrawal")
        #expect(first.set(true) && first.everGranted)
        #expect(first.set(false))
        #expect(first.choice == .withdrawn && first.everGranted)
        let again = consent(root, hasServer: false)
        #expect(again.choice == .withdrawn && again.everGranted)
        let other = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: other) }
        let adopted = consent(other)
        adopted.finishServerCheck(.init(state: .granted, recorded: true, textVersion: LioChatReviewConsentCopy.textVersion))
        #expect(adopted.everGranted)
        #expect(LioChatReviewConsentCopy.settingOffDetail(.chinese) == "未同意：我们不会读取你的对话。")
        #expect(LioChatReviewConsentCopy.settingWithdrawnDetail(.chinese).hasPrefix("已撤回：从下一次抽取起不再读取"))
    }

    @Test func theTextVersionIsTheContractsShape() {
        #expect(LioChatReviewConsentWire.Request(state: .granted, textVersion: current, requestID: LioChatReviewConsentSync.newRequestID()) != nil)
    }
}
