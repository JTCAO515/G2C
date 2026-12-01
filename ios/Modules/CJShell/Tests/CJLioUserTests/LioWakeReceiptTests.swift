import Foundation
import Testing
@testable import CJLioUser

@MainActor struct LioWakeReceiptTests {
    @Test func reduceMotionGoesDirectlyToTheGreeting() {
        #expect(LioWakeCeremonyStage.dotting.visible(reduceMotion: true) == .greeting)
        #expect(LioWakeCeremonyStage.waking.visible(reduceMotion: true) == .greeting)
        #expect(LioWakeCeremonyStage.dotting.visible(reduceMotion: false) == .dotting)
        #expect(LioWakeCeremonyStage.waking.visible(reduceMotion: false) == .waking)
    }

    @Test func completionPersistsForThatAccountAndEnvironmentOnly() throws {
        let suite = "LioWakeReceiptTests.\(UUID())"
        let defaults = try #require(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }

        let owner = LioWakeReceipt.Scope(environment: UUID(), account: UUID())
        let secondOwner = LioWakeReceipt.Scope(environment: owner.environment, account: UUID())
        let otherEnvironment = LioWakeReceipt.Scope(environment: UUID(), account: owner.account)
        let receipt = LioWakeReceipt(defaults: defaults)

        #expect(!receipt.shouldPresent(for: owner, enabled: false))
        try receipt.requireAbsent(for: owner)
        #expect(receipt.shouldPresent(for: owner, enabled: true))
        receipt.complete(for: owner)

        let reopened = LioWakeReceipt(defaults: try #require(UserDefaults(suiteName: suite)))
        #expect(!reopened.shouldPresent(for: owner, enabled: true))
        #expect(reopened.shouldPresent(for: secondOwner, enabled: true))
        #expect(reopened.shouldPresent(for: otherEnvironment, enabled: true))
    }

    @Test func deletionRemovesOnlyTheDeletedAccountsReceipt() throws {
        let suite = "LioWakeReceiptTests.\(UUID())"
        let defaults = try #require(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }

        let owner = LioWakeReceipt.Scope(environment: UUID(), account: UUID())
        let secondOwner = LioWakeReceipt.Scope(environment: owner.environment, account: UUID())
        let receipt = LioWakeReceipt(defaults: defaults)
        receipt.complete(for: owner)
        receipt.complete(for: secondOwner)

        receipt.erase(for: owner)
        receipt.erase(for: owner)
        try receipt.requireAbsent(for: owner)
        #expect(receipt.shouldPresent(for: owner, enabled: true))
        #expect(!receipt.shouldPresent(for: secondOwner, enabled: true))
    }
}
