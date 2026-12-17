import Foundation
import Testing
import SwiftUI
import CJSession
@testable import CJShell
@testable import CJLioUser

@MainActor private final class DevelopmentStore: SessionPersistence {
    var value: SessionMaterial?
    var clears = 0
    var loads = 0
    var blocked = false
    var saveFailure = false
    var clearFailure = false
    var loadFailure: SessionFailure?
    func load() throws -> SessionMaterial? {
        loads += 1
        if let loadFailure { throw loadFailure }
        if blocked { throw SessionFailure.restorationBlocked }
        return value
    }
    func save(_ material: SessionMaterial) throws {
        if saveFailure { throw SessionFailure.storageUnavailable }
        value = material; blocked = false
    }
    func clearAndBlock() throws {
        if clearFailure { throw SessionFailure.keychain(-25308) }
        value = nil; blocked = true; clears += 1
    }
}

@MainActor private final class DevelopmentChecks {
    var replies: [CheckedContinuation<DevelopmentSessionCheck, Never>] = []
    func check(_ material: SessionMaterial) async -> DevelopmentSessionCheck {
        await withCheckedContinuation { replies.append($0) }
    }
}

@Suite @MainActor struct DevelopmentAccountHostTests {
    @Test func unreadableExchangeResponseIsNotReportedAsANetworkFailure() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        var activations = 0
        let host = DevelopmentAccountHost(shell: shell, choices: [], persistence: store, demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { await checks.check($0) },
            activate: { _, _, _ in activations += 1 }, invalidate: {})
        host.signIn(exchanging: { throw DemoAccountExchangeFailure.responseUnavailable })
        await wait { host.state != .checking }
        #expect(host.state == .responseUnavailable)
        #expect(store.value == nil && checks.replies.isEmpty && activations == 0)
    }

    private func makeShell() throws -> ShellState {
        ShellState(preferences: try #require(UserDefaults(suiteName: "cj161.\(UUID().uuidString)")))
    }
    private func wait(_ predicate: () -> Bool) async {
        for _ in 0..<1000 { if predicate() { return }; await Task.yield() }
        #expect(predicate())
    }
    private func make(_ shell: ShellState, _ store: DevelopmentStore, _ checks: DevelopmentChecks,
                      activate: @escaping () -> Void = {}) -> DevelopmentAccountHost {
        DevelopmentAccountHost(shell: shell, choices: [.init(id: "A", label: "A"), .init(id: "B", label: "B")],
            persistence: store, material: { try SessionMaterial(trustedSDKBytes: Data($0.utf8)) },
            verify: { await checks.check($0) }, activate: { _, _, _ in activate() }, invalidate: {})
    }

    // MARK: #2854 the offline view's gate

    private func demoHost(_ shell: ShellState, _ store: DevelopmentStore, _ checks: DevelopmentChecks) -> DevelopmentAccountHost {
        DevelopmentAccountHost(shell: shell, choices: [], persistence: store, demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { await checks.check($0) },
            activate: { _, _, _ in }, invalidate: {})
    }
    private func unreachable(_ host: DevelopmentAccountHost) -> String? {
        host.unreachableSignIn { material in try material.withBytes { String(decoding: $0, as: UTF8.self) } }
    }

    @Test func onlyAnUnreachableServerOpensTheOfflineViewAndItSurvivesReturningToTheApp() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        store.value = try SessionMaterial(trustedSDKBytes: Data("saved-a".utf8))
        let host = demoHost(shell, store, checks)
        #expect(unreachable(host) == nil, "signed out")
        host.restore(); await wait { checks.replies.count == 1 }
        #expect(unreachable(host) == nil, "still checking the first time")
        checks.replies[0].resume(returning: .networkUnknown)
        await wait { host.state == .networkUnknown }
        #expect(unreachable(host) == "saved-a")
        // A phone call or the dial prompt: the same sign-in is checked again on return, and the view stays.
        host.suspend()
        #expect(host.state == .paused && unreachable(host) == "saved-a")
        host.resume(); await wait { checks.replies.count == 2 }
        #expect(host.state == .checking && unreachable(host) == "saved-a")
        checks.replies[1].resume(returning: .networkUnknown)
        await wait { host.state == .networkUnknown }
        #expect(unreachable(host) == "saved-a")
        // The server answers: the ordinary App takes over.
        host.resume(); await wait { checks.replies.count == 3 }
        checks.replies[2].resume(returning: .accepted(account: "demo"))
        await wait { host.state == .signedIn("demo") }
        #expect(unreachable(host) == nil)
        host.suspend()
        #expect(unreachable(host) == nil, "paused after a verified sign-in is not offline")
    }

    @Test(arguments: [DevelopmentSessionCheck.serverRejected, .rejected, .expired])
    func aServerAnswerClosesTheOfflineView(_ answer: DevelopmentSessionCheck) async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        store.value = try SessionMaterial(trustedSDKBytes: Data("saved-a".utf8))
        let host = demoHost(shell, store, checks)
        host.restore(); await wait { checks.replies.count == 1 }
        checks.replies[0].resume(returning: .networkUnknown)
        await wait { host.state == .networkUnknown }
        host.suspend(); host.resume(); await wait { checks.replies.count == 2 }
        checks.replies[1].resume(returning: answer)
        await wait { host.state != .checking }
        #expect(unreachable(host) == nil)
        host.restore()
        #expect(unreachable(host) == nil, "nothing saved any more, or a fresh check")
    }

    @Test func signOutAndCleanupCloseTheOfflineViewAndAFreshSignInNeverOpensIt() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        store.value = try SessionMaterial(trustedSDKBytes: Data("saved-a".utf8))
        let host = demoHost(shell, store, checks)
        host.restore(); await wait { checks.replies.count == 1 }
        checks.replies[0].resume(returning: .networkUnknown)
        await wait { host.state == .networkUnknown }
        host.signOut()
        #expect(host.state == .signedOut && unreachable(host) == nil)

        store.value = try SessionMaterial(trustedSDKBytes: Data("saved-a".utf8)); store.blocked = false
        host.restore(); await wait { checks.replies.count == 2 }
        #expect(host.state == .checking && unreachable(host) == nil, "a new restore starts from nothing")
        checks.replies[1].resume(returning: .networkUnknown)
        await wait { host.state == .networkUnknown }
        try host.clearForAccountCleanup()
        #expect(unreachable(host) == nil)

        // A new sign-in that cannot reach the server has nothing on this phone yet to show.
        let fresh = try SessionMaterial(trustedSDKBytes: Data("new-b".utf8))
        host.signIn { fresh }
        await wait { checks.replies.count == 3 }
        checks.replies[2].resume(returning: .networkUnknown)
        await wait { host.state == .networkUnknown }
        #expect(unreachable(host) == nil)
    }

    // MARK: #1883 the second tap on Restore after this phone's storage failed

    @Test(arguments: [SessionFailure.storageUnavailable, .keychain(-25308)])
    func aSecondRestoreAfterAnUnreadableKeychainStillAsksToSignInAgain(_ failure: SessionFailure) async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        store.value = try SessionMaterial(trustedSDKBytes: Data("saved-a".utf8))
        store.loadFailure = failure
        let host = DevelopmentAccountHost(shell: shell, choices: [], persistence: store, demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { await checks.check($0) },
            activate: { _, _, _ in }, invalidate: {}, clearOffline: {})
        host.restore()
        #expect(host.state == .storageUnavailable && host.savedSignInUnreadable)
        store.loadFailure = nil
        host.restore()
        #expect(host.state == .storageUnavailable && host.savedSignInUnreadable, "not reported as no saved sign-in")
        #expect(store.loads == 1 && checks.replies.isEmpty, "the safety block still holds: no read, no check")
        // What the message asks for works in the same process.
        let fresh = try SessionMaterial(trustedSDKBytes: Data("new-b".utf8))
        host.signIn { fresh }
        #expect(!host.savedSignInUnreadable)
        await wait { checks.replies.count == 1 }
        checks.replies[0].resume(returning: .accepted(account: "B"))
        await wait { host.state == .signedIn("B") }
    }

    @Test func aSecondRestoreAfterAFailedPermitWriteStillAsksToSignInAgain() throws {
        let manager = FileManager.default
        let directory = manager.temporaryDirectory.appending(path: "cj1883.\(UUID().uuidString)")
        try manager.createDirectory(at: directory, withIntermediateDirectories: true)
        defer {
            try? manager.setAttributes([.posixPermissions: 0o700], ofItemAtPath: directory.path)
            try? manager.removeItem(at: directory)
        }
        let store = DevelopmentStore(), checks = DevelopmentChecks()
        store.value = try SessionMaterial(trustedSDKBytes: Data("legacy-a".utf8))
        let host = DevelopmentAccountHost(shell: try makeShell(), choices: [], persistence: store, demoMode: true,
            providerReceipt: directory.appending(path: "receipt"),
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { await checks.check($0) },
            activate: { _, _, _ in }, invalidate: {})
        try manager.setAttributes([.posixPermissions: 0o500], ofItemAtPath: directory.path)
        host.restore()
        #expect(host.state == .storageUnavailable && host.savedSignInUnreadable)
        try manager.setAttributes([.posixPermissions: 0o700], ofItemAtPath: directory.path)
        host.restore()
        #expect(host.state == .storageUnavailable && host.savedSignInUnreadable)
        #expect(store.loads == 1 && checks.replies.isEmpty)
    }

    @Test func aLogoutMarkerIsStillNoSavedSignInOnEveryTap() throws {
        let store = DevelopmentStore(), checks = DevelopmentChecks()
        store.blocked = true
        let host = demoHost(try makeShell(), store, checks)
        host.restore()
        #expect(host.state == .signedOut && !host.savedSignInUnreadable)
        host.restore()
        #expect(host.state == .signedOut && !host.savedSignInUnreadable)
        #expect(checks.replies.isEmpty)
    }

    @Test func verifiedCredentialSurvivesLocalActivationFailureForAnExplicitRetry() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        let material = try SessionMaterial(trustedSDKBytes: Data("synthetic-local-activation".utf8))
        store.value = material
        var attempts = 0
        let host = DevelopmentAccountHost(shell: shell, choices: [], persistence: store, demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { await checks.check($0) },
            activate: { _,_,_ in attempts += 1; throw SessionFailure.storageUnavailable }, invalidate: {})
        host.restore()
        await wait { checks.replies.count == 1 }
        checks.replies[0].resume(returning: .accepted(account: "synthetic-owner"))
        await wait { host.state == .storageUnavailable }
        #expect(host.isResuming)
        #expect(shell.messageBindingBlocked)
        #expect(store.clears == 0 && store.loads == 1)
        host.suspend(); host.resume()
        await wait { checks.replies.count == 2 }
        if checks.replies.count == 2 {
            checks.replies[1].resume(returning: .accepted(account: "synthetic-owner"))
            await wait { attempts == 2 }
        }
        #expect(store.clears == 0 && store.loads == 1)
    }

    @Test func uncertainCredentialSaveDoesNotBecomeARetryableActivationCandidate() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        let material = try SessionMaterial(trustedSDKBytes: Data("synthetic-before-renewal".utf8))
        let renewed = try SessionMaterial(trustedSDKBytes: Data("synthetic-after-renewal".utf8))
        store.value = material
        var activations = 0
        let host = DevelopmentAccountHost(shell: shell, choices: [], persistence: store, demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { await checks.check($0) },
            refresh: { _ in renewed }, activate: { _,_,_ in activations += 1 }, invalidate: {})
        host.restore()
        await wait { checks.replies.count == 1 }
        checks.replies[0].resume(returning: .accepted(account: "synthetic-owner"))
        await wait { host.state == .signedIn("synthetic-owner") }
        store.saveFailure = true
        host.suspend(); host.resume()
        await wait { checks.replies.count == 2 }
        checks.replies[1].resume(returning: .accepted(account: "synthetic-owner"))
        await wait { host.state == .storageUnavailable }
        #expect(!host.isResuming)
        #expect(shell.messageBindingBlocked && activations == 1 && store.clears == 0)
        host.suspend(); host.resume()
        for _ in 0..<10 { await Task.yield() }
        #expect(checks.replies.count == 2)
    }

    @Test func interruptionRetainsTheVerifiedClientAndBackgroundStillFencesIt() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        let material = try SessionMaterial(trustedSDKBytes: Data("synthetic-interruption".utf8))
        var activations = 0, invalidations = 0
        let host = DevelopmentAccountHost(shell: shell, choices: [], persistence: store, demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { await checks.check($0) },
            activate: { _, _, _ in activations += 1 }, invalidate: { invalidations += 1 })
        host.signIn { material }
        await wait { checks.replies.count == 1 }
        checks.replies[0].resume(returning: .accepted(account: "demo"))
        await wait { host.state == .signedIn("demo") }
        let generation = shell.generation, before = invalidations
        host.sceneChanged(.inactive)
        host.sceneChanged(.active)
        #expect(host.state == .signedIn("demo") && shell.generation == generation)
        #expect(activations == 1 && invalidations == before && store.loads == 0)
        let recheck = Task { await host.recheckDemoSession() }
        await wait { checks.replies.count == 2 }
        checks.replies[1].resume(returning: .accepted(account: "demo"))
        await recheck.value
        #expect(activations == 1 && shell.generation == generation)
        host.sceneChanged(.background)
        #expect(host.state == .paused && shell.messageBindingBlocked && invalidations == before + 1)
        host.sceneChanged(.active)
        await wait { checks.replies.count == 3 }
        host.sceneChanged(.inactive)
        #expect(host.state == .checking && shell.messageBindingBlocked)
        host.signOut()
        checks.replies[2].resume(returning: .accepted(account: "demo"))
        for _ in 0..<20 { await Task.yield() }
        #expect(host.state == .signedOut && activations == 1 && store.value == nil)
    }

    private func removeReceipt(_ file: URL) {
        for url in [file, file.appendingPathExtension("permit")] {
            do { try FileManager.default.removeItem(at: url) }
            catch CocoaError.fileNoSuchFile { continue }
            catch { Issue.record("Could not clean up test receipt") }
        }
    }

    private func providerStore(_ file: URL) throws -> DevelopmentStore {
        let store = DevelopmentStore()
        let original = SessionLifecycle(persistence: store, restorePolicy: .confirmedProvider(receipt: file))
        try original.save(SessionMaterial(trustedSDKBytes: Data("A".utf8)),
                          for: original.beginTrustedSDKSave(), confirmedProvider: true)
        return store
    }

    @Test(arguments: ["none", "permit", "receipt", "keychain", "keychainOnlyFailure"])
    func failedExitCannotBecomeSignedOutThroughRestoreOrSceneChanges(surviving: String) async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let file = directory.appendingPathComponent("receipt")
        let permit = file.appendingPathExtension("permit")
        let manager = FileManager.default
        try manager.createDirectory(at: directory, withIntermediateDirectories: false)
        defer {
            do {
                try manager.setAttributes([.posixPermissions: 0o700], ofItemAtPath: directory.path)
                try manager.removeItem(at: directory)
            } catch { Issue.record("test directory cleanup failed") }
        }
        let store = try providerStore(file), checks = DevelopmentChecks()
        let host = demoHostWithReceipt(try makeShell(), store, checks, file)
        try host.restoreConfirmedProvider { _ in true }
        await wait { checks.replies.count == 1 }
        try #require(checks.replies.count == 1)
        if surviving != "permit" && surviving != "keychainOnlyFailure" {
            try manager.setAttributes([.posixPermissions: 0o400], ofItemAtPath: permit.path)
        }
        if surviving != "receipt" && surviving != "keychainOnlyFailure" {
            try manager.setAttributes([.posixPermissions: 0o500], ofItemAtPath: directory.path)
        }
        store.clearFailure = surviving != "keychain"
        let expected: DevelopmentAccountHost.SignOutIssue = surviving == "none" ? .unconfirmed : .cleanupPending
        host.signOut()
        #expect(host.signOutIssue == expected && !host.isResuming)
        checks.replies[0].resume(returning: .accepted(account: "A"))
        host.restore()
        try host.restoreConfirmedProvider { _ in Issue.record("blocked relaunch"); return true }
        await #expect(throws: CancellationError.self) {
            try await host.finishFormalSignIn(host.beginFormalSignInAttempt(), exchange: {
                Issue.record("blocked exchange")
                return Data([1])
            }, material: { try SessionMaterial(trustedSDKBytes: $0) })
        }
        host.sceneChanged(.background)
        host.sceneChanged(.active)
        await Task.yield()
        #expect(host.state == .storageUnavailable)
        #expect(!host.isResuming && unreachable(host) == nil && checks.replies.count == 1)
        host.signOut()
        #expect(host.state == .storageUnavailable)
        #expect(host.signOutIssue == expected)
        try manager.setAttributes([.posixPermissions: 0o700], ofItemAtPath: directory.path)
        try manager.setAttributes([.posixPermissions: 0o600], ofItemAtPath: permit.path)
        store.clearFailure = false
        host.signOut()
        #expect(host.state == .signedOut && store.blocked)
        #expect(host.signOutIssue == nil)
        let next = demoHostWithReceipt(try makeShell(), store, checks, file)
        try next.restoreConfirmedProvider { _ in true }
        next.restore()
        #expect(next.state == .signedOut && checks.replies.count == 1)
    }

    private func demoHostWithReceipt(_ shell: ShellState, _ store: DevelopmentStore,
                                     _ checks: DevelopmentChecks, _ file: URL) -> DevelopmentAccountHost {
        DevelopmentAccountHost(shell: shell, choices: [], persistence: store, demoMode: true,
            providerReceipt: file, material: { _ in throw SessionFailure.invalidConfiguration },
            verify: { await checks.check($0) },
            activate: { _, _, _ in Issue.record("activation after exit") }, invalidate: {}, clearOffline: {})
    }

    @Test func coldStartWaitsForVerificationEvenOfflineAndAcrossSceneReentry() async throws {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { removeReceipt(file) }
        let store = try providerStore(file), checks = DevelopmentChecks(), shell = try makeShell()
        var activations = 0
        let host = DevelopmentAccountHost(shell: shell, choices: [], persistence: store, demoMode: true,
            providerReceipt: file, material: { _ in throw SessionFailure.invalidConfiguration },
            verify: { await checks.check($0) }, refresh: { _ in Issue.record("renewal before verification"); return nil },
            activate: { _, _, _ in activations += 1 }, invalidate: {})
        try host.restoreConfirmedProvider { _ in true }
        try host.restoreConfirmedProvider { _ in Issue.record("duplicate launch"); return true }
        await wait { checks.replies.count == 1 }
        try #require(checks.replies.count == 1)
        #expect(host.isResuming && host.state == .checking && shell.messageBindingBlocked)
        #expect(activations == 0 && store.loads == 1)
        host.sceneChanged(.inactive)
        checks.replies[0].resume(returning: .accepted(account: "A"))
        host.sceneChanged(.active)
        await wait { checks.replies.count == 2 }
        try #require(checks.replies.count == 2)
        checks.replies[1].resume(returning: .networkUnknown)
        await wait { host.state == .networkUnknown }
        #expect(store.value != nil && unreachable(host) == nil && activations == 0 && host.isResuming)
        host.resume()
        await wait { checks.replies.count == 3 }
        try #require(checks.replies.count == 3)
        checks.replies[2].resume(returning: .accepted(account: "A"))
        await wait { host.state == .signedIn("A") }
        #expect(activations == 1 && store.clears == 0)
    }

    @Test(arguments: [DevelopmentSessionCheck.serverRejected, .expired, .accepted(account: "A")])
    func oldFormalSessionStaysPrivateUntilManualVerification(_ answer: DevelopmentSessionCheck) async throws {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { removeReceipt(file) }
        let store = DevelopmentStore(), checks = DevelopmentChecks()
        store.value = try SessionMaterial(trustedSDKBytes: Data("old-formal".utf8))
        var activations = 0
        let host = DevelopmentAccountHost(shell: try makeShell(), choices: [], persistence: store, demoMode: true,
            providerReceipt: file, mayUseSavedOffline: { _ in false },
            material: { _ in throw SessionFailure.invalidConfiguration },
            verify: { await checks.check($0) }, activate: { _, _, _ in activations += 1 }, invalidate: {})
        try host.restoreConfirmedProvider { _ in true }
        #expect(store.loads == 0 && checks.replies.isEmpty && host.state == .signedOut)
        host.restore()
        await wait { checks.replies.count == 1 }
        try #require(checks.replies.count == 1)
        #expect(unreachable(host) == nil && host.isResuming)
        checks.replies[0].resume(returning: .networkUnknown)
        await wait { host.state == .networkUnknown }
        #expect(unreachable(host) == nil && activations == 0 && store.value != nil)
        host.resume()
        await wait { checks.replies.count == 2 }
        try #require(checks.replies.count == 2)
        #expect(unreachable(host) == nil)
        host.sceneChanged(.inactive)
        host.sceneChanged(.background)
        checks.replies[1].resume(returning: .accepted(account: "A"))
        host.sceneChanged(.active)
        await wait { checks.replies.count == 3 }
        try #require(checks.replies.count == 3)
        checks.replies[2].resume(returning: .networkUnknown)
        await wait { host.state == .networkUnknown }
        #expect(unreachable(host) == nil && activations == 0 && store.value != nil)
        host.resume()
        await wait { checks.replies.count == 4 }
        try #require(checks.replies.count == 4)
        checks.replies[3].resume(returning: answer)
        await wait { host.state != .checking }
        if case .accepted = answer {
            #expect(activations == 1 && host.state == .signedIn("A"))
            host.suspend()
            host.resume()
            await wait { checks.replies.count == 5 }
            try #require(checks.replies.count == 5)
            checks.replies[4].resume(returning: .networkUnknown)
            await wait { host.state == .networkUnknown }
            #expect(unreachable(host) == "old-formal")
        } else {
            #expect(store.blocked && activations == 0 && unreachable(host) == nil)
        }
    }

    @Test func inviteRetainsItsExplicitOfflineFlowInBeta() async throws {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { removeReceipt(file) }
        let store = DevelopmentStore()
        store.value = try SessionMaterial(trustedSDKBytes: Data("invitation".utf8))
        let host = DevelopmentAccountHost(shell: try makeShell(), choices: [], persistence: store, demoMode: true,
            providerReceipt: file, mayUseSavedOffline: { _ in true },
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { _ in .networkUnknown },
            activate: { _, _, _ in Issue.record("offline activation") }, invalidate: {})
        host.restore()
        await wait { host.state == .networkUnknown }
        #expect(unreachable(host) == "invitation")
    }

    @Test(arguments: [DevelopmentSessionCheck.serverRejected, .expired])
    func coldStartDenialBlocksRelaunch(_ denial: DevelopmentSessionCheck) async throws {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { removeReceipt(file) }
        let store = try providerStore(file)
        let host = DevelopmentAccountHost(shell: try makeShell(), choices: [], persistence: store, demoMode: true,
            providerReceipt: file, material: { _ in throw SessionFailure.invalidConfiguration },
            verify: { _ in denial }, activate: { _, _, _ in Issue.record("denied") }, invalidate: {})
        try host.restoreConfirmedProvider { _ in true }
        await wait { host.state != .checking }
        #expect(host.state == (denial == .expired ? .expired : .rejected))
        #expect(store.blocked && store.value == nil)
        let next = SessionLifecycle(persistence: store, restorePolicy: .confirmedProvider(receipt: file))
        #expect(try next.beginConfirmedRestore() == nil)
    }

    @Test(arguments: ["switch", "logout", "cleanup"])
    func lateColdStartCannotUndoDeparture(_ action: String) async throws {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { removeReceipt(file) }
        let store = try providerStore(file), checks = DevelopmentChecks()
        var activated: [String] = []
        let host = DevelopmentAccountHost(shell: try makeShell(), choices: [], persistence: store, demoMode: true,
            providerReceipt: file, material: { _ in throw SessionFailure.invalidConfiguration },
            verify: { value in
                if value.withBytes({ $0 == Data("A".utf8) }) { return await checks.check(value) }
                return .accepted(account: "B")
            }, activate: { value, _, _ in activated.append(value.withBytes { String(decoding: $0, as: UTF8.self) }) },
            invalidate: {}, clearOffline: {})
        try host.restoreConfirmedProvider { _ in true }
        await wait { checks.replies.count == 1 }
        try #require(checks.replies.count == 1)
        if action == "switch" {
            // Password sign-in must not inherit A's provider receipt.
            try await host.finishFormalSignIn(host.beginFormalSignInAttempt(), exchange: { "B" },
                material: { try SessionMaterial(trustedSDKBytes: Data($0.utf8)) })
        } else if action == "cleanup" {
            try host.clearForAccountCleanup()
        } else {
            host.signOut()
        }
        checks.replies[0].resume(returning: .accepted(account: "A"))
        await Task.yield()
        #expect(activated == (action == "switch" ? ["B"] : []))
        #expect(host.state == (action == "switch" ? .signedIn("B") : .signedOut))
        let next = SessionLifecycle(persistence: store, restorePolicy: .confirmedProvider(receipt: file))
        #expect(try next.beginConfirmedRestore() == nil)
    }

    @Test func verifiedRenewalReplacesTheColdStartBindingOnlyForTheSameSession() async throws {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { removeReceipt(file) }
        let store = try providerStore(file)
        let old = store.value
        var activations = 0
        let host = DevelopmentAccountHost(shell: try makeShell(), choices: [], persistence: store, demoMode: true,
            providerReceipt: file, material: { _ in throw SessionFailure.invalidConfiguration },
            verify: { _ in .accepted(account: "A") },
            refresh: { _ in try SessionMaterial(trustedSDKBytes: Data("renewed-A".utf8)) },
            activate: { _, _, _ in activations += 1 }, invalidate: {})
        try host.restoreConfirmedProvider { _ in true }
        await wait { activations == 1 }
        host.suspend()
        host.resume()
        await wait { activations == 2 }
        let next = SessionLifecycle(persistence: store, restorePolicy: .confirmedProvider(receipt: file))
        let (renewed, _) = try #require(try next.beginConfirmedRestore())
        #expect(renewed.withBytes { $0 == Data("renewed-A".utf8) })
        store.value = old
        #expect(try next.beginConfirmedRestore() == nil)
    }

    @Test func launchExcludesDevelopmentAndNonProviderMaterial() throws {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { removeReceipt(file) }
        let store = try providerStore(file)
        for demo in [false, true] {
            let host = DevelopmentAccountHost(shell: try makeShell(), choices: [], persistence: store, demoMode: demo,
                providerReceipt: file, material: { _ in throw SessionFailure.invalidConfiguration },
                verify: { _ in Issue.record("unexpected verification"); return .rejected },
                activate: { _, _, _ in Issue.record("unexpected activation") }, invalidate: {})
            try host.restoreConfirmedProvider { _ in false }
            #expect(host.state == .signedOut && !host.isResuming)
            #expect(store.loads == (demo ? 1 : 0))
        }
    }

    @Test func sceneActivationNeverRestoresKeychainWithoutTheUser() throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        store.value = try SessionMaterial(trustedSDKBytes: Data("synthetic-saved-account".utf8))
        let host = make(shell, store, checks)
        host.sceneChanged(.active)
        host.sceneChanged(.inactive)
        host.sceneChanged(.active)
        #expect(host.state == .signedOut && store.loads == 0 && checks.replies.isEmpty)
    }

    @Test func demoResumeSurvivesAnotherBackgroundDuringVerification() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        let material = try SessionMaterial(trustedSDKBytes: Data("synthetic-active-session".utf8))
        var activations = 0
        let host = DevelopmentAccountHost(shell: shell, choices: [], persistence: store, demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { await checks.check($0) },
            activate: { _, _, _ in activations += 1 }, invalidate: {})
        host.signIn { material }
        await wait { checks.replies.count == 1 }
        try #require(checks.replies.first).resume(returning: .accepted(account: "demo"))
        await wait { host.state == .signedIn("demo") }

        host.suspend()
        host.resume()
        await wait { checks.replies.count == 2 }
        let stale = try #require(checks.replies.dropFirst().first)
        #expect(host.state == .checking && shell.messageBindingBlocked)
        host.suspend()
        #expect(host.state == .paused && shell.messageBindingBlocked)
        host.resume()
        stale.resume(returning: .expired)
        await wait { checks.replies.count == 3 }
        #expect(host.state == .checking && activations == 1 && store.clears == 0)
        try #require(checks.replies.dropFirst(2).first).resume(returning: .accepted(account: "demo"))
        await wait { host.state == .signedIn("demo") }
        #expect(activations == 2 && store.loads == 0 && store.clears == 0)
    }

    @Test func demoExchangeSavesOnlyAfterVerificationAndRevocationClearsTheSlot() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        let material = try SessionMaterial(trustedSDKBytes: Data("synthetic-invite-session".utf8))
        let host = DevelopmentAccountHost(shell: shell, choices: [], persistence: store, demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { await checks.check($0) },
            activate: { _, _, _ in }, invalidate: {})
        host.signIn { material }
        await wait { checks.replies.count == 1 }
        #expect(store.value == nil && shell.messageBindingBlocked)
        checks.replies[0].resume(returning: .accepted(account: "demo"))
        await wait { host.state == .signedIn("demo") }
        #expect(store.value?.withBytes { $0 } == material.withBytes { $0 })
        let recheck = Task { await host.recheckDemoSession() }
        await wait { checks.replies.count == 2 }
        checks.replies[1].resume(returning: .serverRejected)
        await recheck.value
        #expect(host.state == .rejected && store.value == nil && store.blocked && shell.messageBindingBlocked)
    }

    @Test func demoOfflineForegroundCanRetryAndOnlyAnAuthoritativeExpiryClearsSignIn() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        let material = try SessionMaterial(trustedSDKBytes: Data("synthetic-session".utf8))
        var activations = 0
        let host = DevelopmentAccountHost(shell: shell, choices: [], persistence: store, demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { await checks.check($0) },
            activate: { _, _, _ in activations += 1 }, invalidate: {})
        host.signIn { material }
        await wait { checks.replies.count == 1 }
        checks.replies[0].resume(returning: .accepted(account: "demo"))
        await wait { host.state == .signedIn("demo") }
        host.suspend(); host.resume()
        await wait { checks.replies.count == 2 }
        checks.replies[1].resume(returning: .networkUnknown)
        await wait { host.state == .networkUnknown }
        #expect(host.isResuming && shell.messageBindingBlocked && store.clears == 0)
        host.suspend()
        #expect(host.state == .paused)
        host.resume()
        await wait { checks.replies.count == 3 }
        checks.replies[2].resume(returning: .networkUnknown)
        await wait { host.state == .networkUnknown }
        host.resume() // Explicit connection retry, without another Keychain load.
        await wait { checks.replies.count == 4 }
        checks.replies[3].resume(returning: .accepted(account: "demo"))
        await wait { host.state == .signedIn("demo") }
        #expect(!host.isResuming && activations == 2 && store.loads == 0 && store.clears == 0)
        host.suspend(); host.resume()
        await wait { checks.replies.count == 5 }
        checks.replies[4].resume(returning: .expired)
        await wait { host.state == .expired }
        #expect(!host.isResuming && store.value == nil && store.clears == 1 && shell.messageBindingBlocked)
    }

    @Test func signOutDuringForegroundCheckCannotBeReversedByItsLateSuccess() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        let material = try SessionMaterial(trustedSDKBytes: Data("synthetic-session".utf8))
        var activations = 0
        let host = DevelopmentAccountHost(shell: shell, choices: [], persistence: store, demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { await checks.check($0) },
            activate: { _, _, _ in activations += 1 }, invalidate: {})
        host.signIn { material }
        await wait { checks.replies.count == 1 }
        checks.replies[0].resume(returning: .accepted(account: "demo"))
        await wait { host.state == .signedIn("demo") }
        host.suspend(); host.resume()
        await wait { checks.replies.count == 2 }
        host.signOut()
        checks.replies[1].resume(returning: .accepted(account: "demo"))
        for _ in 0..<30 { await Task.yield() }
        host.resume()
        #expect(host.state == .signedOut && !host.isResuming && activations == 1)
        #expect(store.value == nil && store.clears == 1 && checks.replies.count == 2)
    }

    @Test func renewedMaterialIsVerifiedAndSavedEvenAfterAnotherBackground() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        let old = try SessionMaterial(trustedSDKBytes: Data("synthetic-old".utf8))
        let renewed = try SessionMaterial(trustedSDKBytes: Data("synthetic-renewed".utf8))
        var refreshes = 0
        let host = DevelopmentAccountHost(shell: shell, choices: [], persistence: store, demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { await checks.check($0) },
            refresh: { _ in refreshes += 1; return renewed },
            activate: { _, _, _ in }, invalidate: {})
        host.signIn { old }
        await wait { checks.replies.count == 1 }
        checks.replies[0].resume(returning: .accepted(account: "demo"))
        await wait { host.state == .signedIn("demo") }
        host.suspend(); host.resume()
        await wait { checks.replies.count == 2 }
        #expect(store.value?.withBytes { $0 } == old.withBytes { $0 })
        host.suspend(); host.resume()
        checks.replies[1].resume(returning: .serverRejected)
        await wait { checks.replies.count == 3 }
        #expect(host.isResuming && store.clears == 0 && refreshes == 1)
        checks.replies[2].resume(returning: .accepted(account: "demo"))
        await wait { host.state == .signedIn("demo") }
        #expect(store.value?.withBytes { $0 } == renewed.withBytes { $0 })
        #expect(store.loads == 0 && store.clears == 0)
    }

    @Test func renewalUnavailableKeepsTheOldCredentialButDoesNotSkipItsVerification() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        let material = try SessionMaterial(trustedSDKBytes: Data("synthetic-old".utf8))
        var activations = 0, refreshes = 0
        let host = DevelopmentAccountHost(shell: shell, choices: [], persistence: store, demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { candidate in
                #expect(candidate.withBytes { $0 } == material.withBytes { $0 })
                return await checks.check(candidate)
            }, refresh: { _ in refreshes += 1; throw DemoAccountExchangeFailure.unavailable },
            activate: { _, _, _ in activations += 1 }, invalidate: {})
        host.signIn { material }
        await wait { checks.replies.count == 1 }
        checks.replies[0].resume(returning: .accepted(account: "demo"))
        await wait { host.state == .signedIn("demo") }
        host.suspend(); host.resume()
        await wait { checks.replies.count == 2 }
        #expect(host.state == .checking && activations == 1 && shell.messageBindingBlocked)
        checks.replies[1].resume(returning: .networkUnknown)
        await wait { host.state == .networkUnknown }
        #expect(host.isResuming && store.clears == 0 && activations == 1)
        host.resume()
        await wait { checks.replies.count == 3 }
        checks.replies[2].resume(returning: .accepted(account: "demo"))
        await wait { host.state == .signedIn("demo") }
        #expect(store.value?.withBytes { $0 } == material.withBytes { $0 } && store.clears == 0 && refreshes == 1)
    }

    @Test func lateRenewalAfterSignOutCannotSaveOrActivate() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        let material = try SessionMaterial(trustedSDKBytes: Data("synthetic-old".utf8))
        var pending: CheckedContinuation<SessionMaterial?, Never>?
        var activations = 0
        let host = DevelopmentAccountHost(shell: shell, choices: [], persistence: store, demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { await checks.check($0) },
            refresh: { _ in await withCheckedContinuation { pending = $0 } },
            activate: { _, _, _ in activations += 1 }, invalidate: {})
        host.signIn { material }
        await wait { checks.replies.count == 1 }
        checks.replies[0].resume(returning: .accepted(account: "demo"))
        await wait { host.state == .signedIn("demo") }
        host.suspend(); host.resume()
        await wait { pending != nil }
        host.signOut()
        try #require(pending).resume(returning: material)
        for _ in 0..<30 { await Task.yield() }
        #expect(host.state == .signedOut && !host.isResuming && store.value == nil && store.clears == 1)
        #expect(activations == 1 && checks.replies.count == 1)
    }

    /// The network transport may finish even after cancellation. These are the same begin/finish methods
    /// used by AccountSignInClient, with a local grant in place of the HTTP response.
    @Test(arguments: [false, true])
    func delayedFormalGrantNeverReplacesTheNextAccount(cancelOldPage: Bool) async throws {
        let store = DevelopmentStore()
        var installed: [String] = []
        let host = DevelopmentAccountHost(shell: try makeShell(), choices: [], persistence: store, demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration },
            verify: { body in .accepted(account: body.withBytes { String(decoding: $0, as: UTF8.self) }) },
            activate: { body, _, _ in installed.append(body.withBytes { String(decoding: $0, as: UTF8.self) }) },
            invalidate: {})
        var pending: CheckedContinuation<String, Never>?
        let attemptA = host.beginFormalSignInAttempt()
        let first = Task {
            try await host.finishFormalSignIn(attemptA, exchange: {
                await withCheckedContinuation { pending = $0 }
            }, material: { try SessionMaterial(trustedSDKBytes: Data($0.utf8)) })
        }
        await wait { pending != nil }
        let attemptB = host.beginFormalSignInAttempt()
        if cancelOldPage { first.cancel() } // a disappearing A must not cancel B
        try await host.finishFormalSignIn(attemptB, exchange: { "B" },
            material: { try SessionMaterial(trustedSDKBytes: Data($0.utf8)) })
        await wait { host.state == .signedIn("B") }
        try #require(pending).resume(returning: "A")
        await #expect(throws: CancellationError.self) { try await first.value }
        #expect(host.state == .signedIn("B"))
        #expect(installed == ["B"])
        #expect(store.value?.withBytes { String(decoding: $0, as: UTF8.self) } == "B")
    }

    @Test func leavingFormalLoginWhileWaitingCannotInstallAGrantEvenWithoutAnotherLogin() async throws {
        let store = DevelopmentStore()
        let host = DevelopmentAccountHost(shell: try makeShell(), choices: [], persistence: store, demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { _ in .accepted(account: "A") },
            activate: { _, _, _ in Issue.record("abandoned grant activated") }, invalidate: {})
        var pending: CheckedContinuation<Void, Never>?
        let page = LioFormalSubmission()
        var finished = false
        page.start({
            defer { finished = true }
            let attempt = host.beginFormalSignInAttempt()
            do {
                try await host.finishFormalSignIn(attempt, exchange: { await withCheckedContinuation { pending = $0 } },
                    material: { _ in try SessionMaterial(trustedSDKBytes: Data("A".utf8)) })
                return .signedIn
            } catch {
                #expect(error is CancellationError)
                return .cancelled
            }
        }, then: { _ in Issue.record("callback reached the page after leaving") })
        await wait { pending != nil }
        page.cancel()
        try #require(pending).resume()
        await wait { finished }
        #expect(!page.busy)
        #expect(host.state == .signedOut && store.value == nil)
    }

    @Test(arguments: [false, true])
    func leavingOrReplacingFormalLoginWhileVerifyingCannotActivateA(replace: Bool) async throws {
        let store = DevelopmentStore(), checks = DevelopmentChecks()
        var installed: [String] = []
        let host = DevelopmentAccountHost(shell: try makeShell(), choices: [], persistence: store, demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { body in
                let name = body.withBytes { String(decoding: $0, as: UTF8.self) }
                if name == "A" { return await checks.check(body) }
                return .accepted(account: name)
            }, activate: { body, _, _ in installed.append(body.withBytes { String(decoding: $0, as: UTF8.self) }) },
            invalidate: {})
        let page = LioFormalSubmission()
        var finished = false
        page.start({
            defer { finished = true }
            do {
                try await host.finishFormalSignIn(host.beginFormalSignInAttempt(), exchange: { "A" },
                    material: { try SessionMaterial(trustedSDKBytes: Data($0.utf8)) })
                Issue.record("abandoned verification succeeded")
                return .signedIn
            } catch {
                #expect(error is CancellationError)
                return .cancelled
            }
        }, then: { _ in })
        await wait { checks.replies.count == 1 }
        if replace {
            try await host.finishFormalSignIn(host.beginFormalSignInAttempt(), exchange: { "B" },
                material: { try SessionMaterial(trustedSDKBytes: Data($0.utf8)) })
        } else {
            page.cancel()
        }
        checks.replies[0].resume(returning: .accepted(account: "A"))
        await wait { finished }
        #expect(installed == (replace ? ["B"] : []))
        #expect(store.value?.withBytes { String(decoding: $0, as: UTF8.self) } == (replace ? "B" : nil))
        #expect(host.state == (replace ? .signedIn("B") : .signedOut))
    }

    @Test func demoRestoreRetiresAnExpiredSessionAndKeepsTheExpiryNotice() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        store.value = try SessionMaterial(trustedSDKBytes: Data("synthetic-expired-session".utf8))
        let host = DevelopmentAccountHost(shell: shell, choices: [], persistence: store, demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { await checks.check($0) },
            activate: { _, _, _ in Issue.record("An expired session must not activate") }, invalidate: {})
        host.restore()
        await wait { checks.replies.count == 1 }
        checks.replies[0].resume(returning: .expired)
        await wait { host.state == .expired }
        #expect(store.value == nil && store.blocked && shell.messageBindingBlocked)
    }

    @Test func demoExchangeReturningAfterSignOutCannotVerifyOrSave() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        let material = try SessionMaterial(trustedSDKBytes: Data("synthetic-invite-session".utf8))
        var pending: CheckedContinuation<SessionMaterial, Never>?
        let host = DevelopmentAccountHost(shell: shell, choices: [], persistence: store, demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration }, verify: { await checks.check($0) },
            activate: { _, _, _ in Issue.record("A late exchange must not activate") }, invalidate: {})
        host.signIn { await withCheckedContinuation { pending = $0 } }
        await wait { pending != nil }
        host.signOut()
        try #require(pending).resume(returning: material)
        for _ in 0..<30 { await Task.yield() }
        #expect(host.state == .signedOut && store.value == nil && checks.replies.isEmpty && shell.messageBindingBlocked)
    }

    @Test func lateLoginCannotReplaceSwitchedIdentityOrRevivePrivateUI() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        var activations = 0
        let host = make(shell, store, checks) { activations += 1 }
        shell.draft = "private A draft"
        host.signIn("A")
        #expect(shell.draft.isEmpty && shell.memoryPath == [.account])
        await wait { checks.replies.count == 1 }
        host.signIn("B")
        await wait { checks.replies.count == 2 }
        checks.replies[1].resume(returning: .accepted(account: "B"))
        await wait { host.state == .signedIn("B") }
        checks.replies[0].resume(returning: .accepted(account: "A"))
        for _ in 0..<20 { await Task.yield() }
        #expect(host.state == .signedIn("B") && activations == 1)
        #expect(!shell.messageBindingBlocked)
        #expect(store.value?.withBytes { String(data: $0, encoding: .utf8) } == "B")
    }

    @Test func restoreNetworkUnknownPreservesCredentialAndLogoutRejectsLateResult() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        store.value = try SessionMaterial(trustedSDKBytes: Data("A".utf8))
        var activations = 0
        let host = make(shell, store, checks) { activations += 1 }
        host.restore(); await wait { checks.replies.count == 1 }
        checks.replies[0].resume(returning: .networkUnknown)
        await wait { host.state == .networkUnknown }
        #expect(store.value != nil && store.clears == 0 && activations == 0)
        #expect(shell.messageBindingBlocked)
        host.restore(); await wait { checks.replies.count == 2 }
        shell.draft = "private visible content"
        host.signOut()
        #expect(shell.draft.isEmpty && store.value == nil && store.clears == 1)
        checks.replies[1].resume(returning: .accepted(account: "A"))
        for _ in 0..<20 { await Task.yield() }
        #expect(host.state == .signedOut && activations == 0)
        #expect(shell.messageBindingBlocked)
    }

    @Test func onlyServerRejectionEntersDeviceContextAndCanonicalClearDoesNotCancelItsReceiptTask() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        store.value = try SessionMaterial(trustedSDKBytes: Data("original-a".utf8))
        var contexts = 0, completed = false
        var host: DevelopmentAccountHost!
        host = DevelopmentAccountHost(shell: shell, choices: [.init(id: "A", label: "A")], persistence: store,
            material: { _ in try SessionMaterial(trustedSDKBytes: Data("original-a".utf8)) },
            verify: { await checks.check($0) }, activate: { _,_,_ in }, invalidate: {},
            rejectedContext: { material, session, operation in
                #expect(session.isCurrent(operation))
                #expect(material.withBytes { $0 } == Data("original-a".utf8))
                contexts += 1; try host.clearForAccountCleanup()
                await Task.yield()
                #expect(!Task.isCancelled)
                completed = true
            })
        for result in [DevelopmentSessionCheck.networkUnknown, .expired, .rejected] {
            let index = checks.replies.count
            host.restore(); await wait { checks.replies.count == index + 1 }
            checks.replies[index].resume(returning: result)
            await wait { host.state != .checking }
            #expect(contexts == 0 && !store.blocked)
        }
        host.restore(); await wait { checks.replies.count == 4 }
        checks.replies[3].resume(returning: .serverRejected)
        await wait { completed }
        #expect(contexts == 1 && store.blocked && host.state == .signedOut)
    }
    @Test func cleanupClearsCanonicalSDKAndCannotResumeRetainedActiveMaterial() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        var changes = 0, activations = 0
        let host = DevelopmentAccountHost(shell: shell, choices: [.init(id: "A", label: "A")], persistence: store,
            material: { try SessionMaterial(trustedSDKBytes: Data($0.utf8)) }, verify: { await checks.check($0) },
            activate: { _,_,_ in activations += 1 }, invalidate: {}, identityWillChange: { changes += 1 })
        host.signIn("A"); await wait { checks.replies.count == 1 }
        checks.replies[0].resume(returning: .accepted(account: "A")); await wait { host.state == .signedIn("A") }
        try host.clearForAccountCleanup()
        #expect(store.blocked && store.value == nil && host.state == .signedOut && shell.messageBindingBlocked)
        #expect(changes == 1) // The original restricted workflow is retained.
        host.suspend(); host.resume()
        for _ in 0..<20 { await Task.yield() }
        #expect(checks.replies.count == 1 && activations == 1)
        host.signOut(); #expect(changes == 2)
    }
    @Test func foregroundRevalidatesMemoryWithoutAutomaticKeychainRestore() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        let host = make(shell, store, checks)
        host.resume()
        #expect(store.loads == 0 && checks.replies.isEmpty)
        host.signIn("A"); await wait { checks.replies.count == 1 }
        checks.replies[0].resume(returning: .accepted(account: "A"))
        await wait { host.state == .signedIn("A") }
        shell.draft = "private content"
        host.suspend()
        #expect(host.state == .paused && shell.draft.isEmpty && store.clears == 0)
        host.resume(); await wait { checks.replies.count == 2 }
        #expect(store.loads == 0)
        checks.replies[1].resume(returning: .networkUnknown)
        await wait { host.state == .networkUnknown }
        #expect(store.value != nil && store.clears == 0)
    }
    @Test func offlineCleanupOnlyOnDepartureAndExplicitServerRejection() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        var localClears = 0, denials = 0
        let host = DevelopmentAccountHost(shell: shell, choices: [.init(id: "A", label: "A"), .init(id: "B", label: "B")],
            persistence: store, material: { try SessionMaterial(trustedSDKBytes: Data($0.utf8)) },
            verify: { await checks.check($0) }, activate: { _, _, _ in }, invalidate: {},
            clearOffline: { localClears += 1 }, serverRejected: { _ in denials += 1 })
        host.signIn("A"); await wait { checks.replies.count == 1 }
        checks.replies[0].resume(returning: .accepted(account: "A")); await wait { host.state == .signedIn("A") }
        #expect(localClears == 1)
        for result in [DevelopmentSessionCheck.networkUnknown, .expired, .rejected] {
            let index = checks.replies.count
            host.restore(); await wait { checks.replies.count == index + 1 }
            checks.replies[index].resume(returning: result)
            await wait { host.state != .checking }
            #expect(localClears == 1 && denials == 0 && store.value != nil)
        }
        let index = checks.replies.count
        host.restore(); await wait { checks.replies.count == index + 1 }
        checks.replies[index].resume(returning: .serverRejected); await wait { host.state == .rejected }
        #expect(denials == 1 && localClears == 1)
        host.signIn("B"); await wait { checks.replies.count == index + 2 }
        #expect(localClears == 2 && store.blocked)
        checks.replies[index + 1].resume(returning: .accepted(account: "B")); await wait { host.state == .signedIn("B") }
        host.signOut()
        #expect(localClears == 3 && store.blocked && host.state == .signedOut)
    }
    @Test func lateRejectionCannotClearTheNewAccountCache() async throws {
        let shell = try makeShell(), store = DevelopmentStore(), checks = DevelopmentChecks()
        var denials = 0
        let host = DevelopmentAccountHost(shell: shell, choices: [.init(id: "A", label: "A"), .init(id: "B", label: "B")],
            persistence: store, material: { try SessionMaterial(trustedSDKBytes: Data($0.utf8)) },
            verify: { await checks.check($0) }, activate: { _, _, _ in }, invalidate: {},
            clearOffline: {}, serverRejected: { _ in denials += 1 })
        host.signIn("A"); await wait { checks.replies.count == 1 }
        host.signIn("B"); await wait { checks.replies.count == 2 }
        checks.replies[1].resume(returning: .accepted(account: "B")); await wait { host.state == .signedIn("B") }
        checks.replies[0].resume(returning: .serverRejected)
        for _ in 0..<30 { await Task.yield() }
        #expect(denials == 0 && host.state == .signedIn("B"))
    }

}
