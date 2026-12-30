import CryptoKit
import CJSession
import Foundation
import Testing
@testable import CJLioUser
@testable import CJShell

private final class ShellTestVaultKeyStore: LioVaultKeyStore, @unchecked Sendable {
    private let lock = NSLock()
    private var keys: [String: SymmetricKey] = [:]
    var failRemoveAll = false

    func readKey(accountScope: String) throws -> SymmetricKey? {
        lock.lock(); defer { lock.unlock() }
        return keys[accountScope]
    }

    func createKey(accountScope: String) throws -> SymmetricKey {
        lock.lock(); defer { lock.unlock() }
        let key = SymmetricKey(size: .bits256)
        keys[accountScope] = key
        return key
    }

    func removeKey(accountScope: String) throws {
        lock.lock(); defer { lock.unlock() }
        keys.removeValue(forKey: accountScope)
    }

    func removeAllKeys() throws {
        lock.lock(); defer { lock.unlock() }
        if failRemoveAll {
            throw LioEncryptedVaultError.keychainStatus(-25308)
        }
        keys.removeAll()
    }

    var keyCount: Int {
        lock.lock(); defer { lock.unlock() }
        return keys.count
    }
}

@MainActor private final class VaultTestPersistence: SessionPersistence {
    var value: SessionMaterial?
    func load() throws -> SessionMaterial? { value }
    func save(_ material: SessionMaterial) throws { value = material }
    func clearAndBlock() throws { value = nil }
}

@Suite("B110-3 Offline Vault Lifecycle Cleanup (CJShell)")
@MainActor struct LioOfflineVaultCleanupTests {
    private func makeTempDir() throws -> URL {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("b1103-shell-vault-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }

    @Test func signOutAndConfirmedDeletionEraseEncryptedOfflineVault() async throws {
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let keyStore = ShellTestVaultKeyStore()

        let vaultA = LioEncryptedOfflineVault(directory: dir, accountScope: "acct-alpha", keyStore: keyStore)
        let vaultB = LioEncryptedOfflineVault(directory: dir, accountScope: "acct-beta", keyStore: keyStore)
        try await vaultA.save(LioOfflineCredentialMirror(offlineLanguagePackReady: true))
        try await vaultB.save(LioOfflineCredentialMirror(offlineLanguagePackReady: false))
        // Also seed a legacy filename to verify clearAll removes both hashed and legacy files.
        let legacyURL = dir.appendingPathComponent(LioEncryptedOfflineVault.legacyFileName)
        try Data("legacy".utf8).write(to: legacyURL)
        #expect(keyStore.keyCount == 2)

        let shell = ShellState(preferences: try #require(UserDefaults(suiteName: "b1103.vault.\(UUID().uuidString)")))
        let host = DevelopmentAccountHost(
            shell: shell,
            choices: [],
            persistence: VaultTestPersistence(),
            demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration },
            verify: { _ in .rejected },
            activate: { _, _, _ in },
            invalidate: {},
            clearOfflineVault: { try LioOfflineVaultCleanup.eraseAll(directory: dir, keyStore: keyStore) }
        )

        host.signOut()
        #expect(host.state == .signedOut)
        #expect(keyStore.keyCount == 0)
        #expect(!FileManager.default.fileExists(atPath: await vaultA.ciphertextFileURL.path))
        #expect(!FileManager.default.fileExists(atPath: await vaultB.ciphertextFileURL.path))
        #expect(!FileManager.default.fileExists(atPath: legacyURL.path))

        // Re-seed and verify confirmed account deletion also wipes the vault.
        try await vaultA.save(LioOfflineCredentialMirror(offlineLanguagePackReady: true))
        #expect(keyStore.keyCount == 1)
        host.finishConfirmedDeletion()
        #expect(host.state == .signedOut)
        #expect(keyStore.keyCount == 0)
        #expect(!FileManager.default.fileExists(atPath: await vaultA.ciphertextFileURL.path))
    }

    @Test func clearForAccountCleanupErasesVaultAndFailsClosedOnKeychainError() async throws {
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let keyStore = ShellTestVaultKeyStore()
        let vault = LioEncryptedOfflineVault(directory: dir, accountScope: "acct-delete", keyStore: keyStore)
        try await vault.save(LioOfflineCredentialMirror(offlineLanguagePackReady: true))

        let shell = ShellState(preferences: try #require(UserDefaults(suiteName: "b1103.cleanup.\(UUID().uuidString)")))
        let host = DevelopmentAccountHost(
            shell: shell,
            choices: [],
            persistence: VaultTestPersistence(),
            demoMode: true,
            material: { _ in throw SessionFailure.invalidConfiguration },
            verify: { _ in .rejected },
            activate: { _, _, _ in },
            invalidate: {},
            clearOfflineVault: { try LioOfflineVaultCleanup.eraseAll(directory: dir, keyStore: keyStore) }
        )

        try host.clearForAccountCleanup()
        #expect(host.state == .signedOut)
        #expect(keyStore.keyCount == 0)
        #expect(!FileManager.default.fileExists(atPath: await vault.ciphertextFileURL.path))
        try LioOfflineVaultCleanup.requireAbsent(directory: dir)

        // Keychain failure must fail closed rather than silently reporting cleanup success.
        try await vault.save(LioOfflineCredentialMirror(offlineLanguagePackReady: true))
        #expect(throws: LioOfflineVaultCleanup.Failure.stillPresent) {
            try LioOfflineVaultCleanup.requireAbsent(directory: dir)
        }
        keyStore.failRemoveAll = true
        #expect(throws: LioEncryptedVaultError.keychainStatus(-25308)) {
            try host.clearForAccountCleanup()
        }
        #expect(host.state == .storageUnavailable)
    }
}
