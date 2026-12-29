import CJCleanupClient
import Darwin
import Foundation
import Testing
@testable import CJLioUser
@testable import CJShell

/// P0-1 E2E Account Cleanup Verification:
/// Payment Readiness (`payment-readiness/payment-readiness.json`) and Visa Stay Countdown
/// (`visa-stay-countdown/visa-stay-countdown.json`) MUST live in dedicated per-account sibling
/// subdirectories outside `roadbooks/` so `LioRoadbookCleanup` never fails with `CleanupFailure.unavailable`,
/// and full account deletion (`LioRoadbookCleanup` + `LioPaymentReadinessCleanup` +
/// `LioVisaStayCountdownCleanup`) leaves `DeviceCleanupDirectory.requireEmpty()` completely clean.
@MainActor struct LioP0Fix5AccountCleanupTests {
    @Test func paymentReadinessAndVisaStayCoexistWithRoadbooksAndRequireEmptySucceeds() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let selected = try accountDirectory("selected", at: root)
        let adjacent = try accountDirectory("adjacent", at: root)

        let arrival = try #require(LioArrivalDay("2026-12-28"))
        for dir in [selected, adjacent] {
            // 1. Seed a real 64-hex roadbook file inside `roadbooks/`.
            let roadbookDir = LioAccountFolders.roadbooks(inMessageDirectory: dir)
            try FileManager.default.createDirectory(at: roadbookDir, withIntermediateDirectories: true,
                                                    attributes: [.posixPermissions: 0o700])
            let roadbookFile = roadbookDir.appendingPathComponent(String(repeating: "a", count: 64) + ".json")
            try Data("{\"roadbook\":true}".utf8).write(to: roadbookFile)

            // 2. Seed real Payment Readiness & Visa Stay Countdown files via their dedicated subdirectories.
            var pay = LioPaymentReadinessState()
            pay.toggle(.alipayLinked)
            try pay.save(in: LioPaymentReadinessState.storageDirectory(inMessageDirectory: dir))

            try LioVisaStayCountdownStore.save(
                arrival: arrival,
                policy: .transit240h,
                in: LioVisaStayCountdownStore.storageDirectory(inMessageDirectory: dir)
            )

            let living = LioLivingStore(directory: LioAccountFolders.living(inMessageDirectory: dir))
            living.selectCity(.dali)
            living.toggleOnboardingStep("dali.police")
        }

        // Guard: `roadbooks/` contains ONLY 64-hex roadbook filenames (neither payment nor visa files!).
        let roadbookEntries = try FileManager.default.contentsOfDirectory(
            atPath: LioAccountFolders.roadbooks(inMessageDirectory: selected).path
        )
        #expect(roadbookEntries.count == 1)
        #expect(roadbookEntries.allSatisfy(LioAccountFolders.isRoadbookFileName))

        let captured = try DeviceCleanupDirectory(existingPrivateDirectory: selected)

        // 1. Roadbook cleanup succeeds cleanly without tripping over non-hex payment/visa files!
        try LioRoadbookCleanup.erase(in: captured)

        // 2. Leaving payment-readiness, visa-stay, or living-os behind MUST keep `requireEmpty()` fail-closed!
        #expect(throws: CleanupFailure.unavailable) { try captured.requireEmpty() }
        try LioPaymentReadinessCleanup.erase(in: captured)
        #expect(throws: CleanupFailure.unavailable) { try captured.requireEmpty() }
        try LioVisaStayCountdownCleanup.erase(in: captured)
        #expect(throws: CleanupFailure.unavailable) { try captured.requireEmpty() }
        try LioLivingCleanup.erase(in: captured)

        // 3. All four erased -> account message folder reads back completely empty!
        try captured.requireEmpty()

        // Idempotent re-erase on empty folder succeeds cleanly.
        try LioPaymentReadinessCleanup.erase(in: captured)
        try LioVisaStayCountdownCleanup.erase(in: captured)
        try LioLivingCleanup.erase(in: captured)

        // 4. Adjacent account's files remain completely intact!
        let adjacentPay = LioPaymentReadinessState.load(
            from: LioPaymentReadinessState.storageDirectory(inMessageDirectory: adjacent)
        )
        let adjacentVisa = LioVisaStayCountdownStore.load(
            from: LioVisaStayCountdownStore.storageDirectory(inMessageDirectory: adjacent)
        )
        let adjacentLiving = LioLivingStore(directory: LioAccountFolders.living(inMessageDirectory: adjacent))
        adjacentLiving.reload()
        #expect(adjacentPay.isCompleted(.alipayLinked))
        #expect(adjacentVisa?.arrival == arrival)
        #expect(adjacentVisa?.policy == .transit240h)
        #expect(adjacentLiving.state.selectedCity == .dali)
        #expect(adjacentLiving.state.completedStepIDs.contains("dali.police"))
    }

    @Test func unknownFileInPaymentOrVisaDirectoryKeepsCleanupIncomplete() throws {
        let root = try temporaryRoot()
        defer { try? FileManager.default.removeItem(at: root) }
        let selected = try accountDirectory("selected", at: root)

        let payDir = LioPaymentReadinessState.storageDirectory(inMessageDirectory: selected)
        try FileManager.default.createDirectory(at: payDir, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        try Data([1]).write(to: payDir.appendingPathComponent("stray.bin"))

        let captured = try DeviceCleanupDirectory(existingPrivateDirectory: selected)
        #expect(throws: CleanupFailure.unavailable) { try LioPaymentReadinessCleanup.erase(in: captured) }
    }

    @Test func developmentTripHostWiresBothPaymentReadinessAndVisaStayCleanups() throws {
        let hostURL = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("App/DevelopmentTripHost.swift")
        let host = try String(contentsOf: hostURL, encoding: .utf8)
        #expect(host.contains("try LioPaymentReadinessCleanup.erase(in: captured[0])"))
        #expect(host.contains("try LioVisaStayCountdownCleanup.erase(in: captured[0])"))
        #expect(host.contains("try LioLivingCleanup.erase(in: captured[0])"))
    }

    private func temporaryRoot() throws -> URL {
        let physical = try #require(realpath(FileManager.default.temporaryDirectory.path, nil))
        defer { free(physical) }
        let root = URL(fileURLWithPath: String(cString: physical))
            .appendingPathComponent("p05-acct-cleanup-" + UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
        return root
    }

    private func accountDirectory(_ name: String, at root: URL) throws -> URL {
        let url = root.appendingPathComponent(name, isDirectory: true)
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
        return url
    }
}
