import CJCleanupClient
import Foundation
import Testing
@testable import CJShell

struct LioDeviceDefaultsCleanupTests {
    private func isolated() throws -> (UserDefaults, String) {
        let suite = "lio.defaults-cleanup." + UUID().uuidString
        return (try #require(UserDefaults(suiteName: suite)), suite)
    }

    @Test func deletingTheAccountLeavesNationalityArrivalAndBannerDismissalsEmpty() throws {
        let (defaults, suite) = try isolated()
        defer { defaults.removePersistentDomain(forName: suite) }
        defaults.set("GB", forKey: "lio.local-support.nationality")
        defaults.set("entry,payment", forKey: "lio.arrival.progress.v1")
        defaults.set(["trip-legacy|2026-03-10"], forKey: "lio.toolkit.arrival.dismissed.v1")
        defaults.set(["trip-a|2026-03-10"], forKey: "lio.toolkit.arrival.dismissed.v1.acctA")
        defaults.set(["trip-b|2026-04-12"], forKey: "lio.toolkit.arrival.dismissed.v1.acctB")
        defaults.set(["trip-a|daytime|2026-03-11"], forKey: "lio.stageBanner.dismissed.v1.acctA")
        defaults.set(["trip-b|evening|2026-04-12"], forKey: "lio.stageBanner.dismissed.v1.acctB")
        defaults.set(true, forKey: "lio.welcome.dismissed.v1.acctA")
        defaults.set(false, forKey: "lio.welcome.dismissed.v1.acctB")
        defaults.set("2026-12-20", forKey: "lio.visaStay.arrivalDay")
        defaults.set("transit240h", forKey: "lio.visaStay.policy")
        defaults.set("en", forKey: "cj.ui.language.v1")
        #expect(throws: LioDeviceDefaultsCleanup.Failure.stillPresent) { try LioDeviceDefaultsCleanup.requireAbsent(in: defaults) }

        LioDeviceDefaultsCleanup.erase(in: defaults)

        try LioDeviceDefaultsCleanup.requireAbsent(in: defaults)
        #expect(defaults.string(forKey: "lio.local-support.nationality") == nil)
        #expect(defaults.string(forKey: "lio.arrival.progress.v1") == nil)
        #expect(defaults.object(forKey: "lio.toolkit.arrival.dismissed.v1") == nil)
        #expect(defaults.object(forKey: "lio.toolkit.arrival.dismissed.v1.acctA") == nil)
        #expect(defaults.object(forKey: "lio.toolkit.arrival.dismissed.v1.acctB") == nil)
        #expect(defaults.object(forKey: "lio.stageBanner.dismissed.v1.acctA") == nil)
        #expect(defaults.object(forKey: "lio.stageBanner.dismissed.v1.acctB") == nil)
        #expect(defaults.object(forKey: "lio.welcome.dismissed.v1.acctA") == nil)
        #expect(defaults.object(forKey: "lio.welcome.dismissed.v1.acctB") == nil)
        #expect(defaults.object(forKey: "lio.visaStay.arrivalDay") == nil)
        #expect(defaults.object(forKey: "lio.visaStay.policy") == nil)
        // Unrelated preferences such as the language stay.
        #expect(defaults.string(forKey: "cj.ui.language.v1") == "en")
        // Running it again (a resumed cleanup) is harmless.
        LioDeviceDefaultsCleanup.erase(in: defaults)
        try LioDeviceDefaultsCleanup.requireAbsent(in: defaults)
    }

    /// JT approved clearing on account deletion only: a session found invalid or expired offline data keeps them.
    @Test func onlyAccountDeletionClearsThem() {
        #expect(LioDeviceDefaultsCleanup.applies(to: DeviceCleanupReason.accountCleanup.rawValue))
        #expect(!LioDeviceDefaultsCleanup.applies(to: DeviceCleanupReason.sessionInvalid.rawValue))
        #expect(!LioDeviceDefaultsCleanup.applies(to: DeviceCleanupReason.offlineExpired.rawValue))
        #expect(!LioDeviceDefaultsCleanup.applies(to: ""))
    }

    @Test func eachKeyAndPrefixAloneKeepsTheCheckIncomplete() throws {
        let samples = LioDeviceDefaultsCleanup.keys + LioDeviceDefaultsCleanup.keyPrefixes.map { $0 + "sample-scope" }
        for key in samples {
            let (defaults, suite) = try isolated()
            defer { defaults.removePersistentDomain(forName: suite) }
            defaults.set(["trip|2026-03-10"], forKey: key)
            #expect(throws: LioDeviceDefaultsCleanup.Failure.stillPresent) { try LioDeviceDefaultsCleanup.requireAbsent(in: defaults) }
            LioDeviceDefaultsCleanup.erase(in: defaults)
            try LioDeviceDefaultsCleanup.requireAbsent(in: defaults)
        }
    }

    /// The cleanup names the keys and scoped prefixes the app actually stores (as `@AppStorage` literals or named constants);
    /// a renamed key would otherwise survive deletion.
    @Test func keysMatchTheStoredValuesInTheApp() throws {
        var root = URL(fileURLWithPath: #filePath)
        for _ in 0..<3 { root.deleteLastPathComponent() }
        let sources = root.appendingPathComponent("Sources/CJLioUser")
        let enumerator = try #require(FileManager.default.enumerator(at: sources, includingPropertiesForKeys: nil))
        var files: [URL] = []
        for case let url as URL in enumerator where url.pathExtension == "swift" {
            files.append(url)
        }
        let text = try files.map { try String(contentsOf: $0, encoding: .utf8) }.joined()
        #expect(LioDeviceDefaultsCleanup.legacyKeys.isSubset(of: Set(LioDeviceDefaultsCleanup.keys)))
        #expect(LioDeviceDefaultsCleanup.legacyKeys.isSubset(of: Set(LioDeviceDefaultsCleanup.signOutKeys)))
        for key in LioDeviceDefaultsCleanup.keys where !LioDeviceDefaultsCleanup.legacyKeys.contains(key) {
            #expect(text.contains("\"" + key + "\""), "\(key) is no longer stored by the app")
        }
        for prefix in LioDeviceDefaultsCleanup.keyPrefixes {
            #expect(text.contains("\"" + prefix + "\""), "\(prefix) is no longer stored by the app")
        }
        // No other version of these values is stored that the cleanup would miss.
        #expect(!text.contains("lio.arrival.progress.v2"))
        #expect(!text.contains("lio.local-support.nationality.v"))
        #expect(!text.contains("lio.stageBanner.dismissed.v2"))
        #expect(!text.contains("lio.welcome.dismissed.v2"))
        #expect(!text.contains("lio.toolkit.arrival.dismissed.v2"))
    }

    @Test func signOutCleanupErasesAllAccountScopedAndMissedKeysPlusTemporaryExports() throws {
        let (defaults, suite) = try isolated()
        defer { defaults.removePersistentDomain(forName: suite) }

        defaults.set("GB", forKey: "lio.local-support.nationality")
        defaults.set("entry,payment", forKey: "lio.arrival.progress.v1")
        defaults.set("2026-12-20", forKey: "lio.visaStay.arrivalDay")
        defaults.set("transit240h", forKey: "lio.visaStay.policy")
        defaults.set("alipay,wechat", forKey: "lio.paymentReadiness.completed")
        defaults.set("note-acct-a", forKey: "g2c.lio.problem-notes.v1")
        defaults.set("timing-acct-a", forKey: "lio.timing.v1")
        defaults.set("Shanghai", forKey: "lio.taxi.search-city.v1")
        defaults.set(true, forKey: "lio.taxi.seen-guide.v1")
        defaults.set(["trip-a|2026-12-28"], forKey: "lio.stageBanner.dismissed.v1.acctA")
        defaults.set("en", forKey: "cj.ui.language.v1")

        let tmpRoot = FileManager.default.temporaryDirectory
            .appendingPathComponent("p0-fix-5-export-test-\(UUID().uuidString)", isDirectory: true)
        let roadbookTmp = tmpRoot.appendingPathComponent("LioRoadbookExport", isDirectory: true)
        let dataTmp = tmpRoot.appendingPathComponent("go2china-export", isDirectory: true)
        try FileManager.default.createDirectory(at: roadbookTmp, withIntermediateDirectories: true)
        try FileManager.default.createDirectory(at: dataTmp, withIntermediateDirectories: true)
        try Data("pdf".utf8).write(to: roadbookTmp.appendingPathComponent("trip.pdf"))
        try Data("{}".utf8).write(to: dataTmp.appendingPathComponent("Go2China-my-data.json"))
        defer { try? FileManager.default.removeItem(at: tmpRoot) }

        LioDeviceDefaultsCleanup.eraseForSignOut(in: defaults)
        LioDeviceDefaultsCleanup.removeTemporaryExports(temporaryDirectory: tmpRoot)

        for key in LioDeviceDefaultsCleanup.signOutKeys {
            #expect(defaults.object(forKey: key) == nil, "sign-out leaked UserDefaults key \(key)")
        }
        #expect(defaults.object(forKey: "lio.stageBanner.dismissed.v1.acctA") == nil)
        #expect(defaults.string(forKey: "cj.ui.language.v1") == "en")
        #expect(!FileManager.default.fileExists(atPath: roadbookTmp.path))
        #expect(!FileManager.default.fileExists(atPath: dataTmp.path))
    }
}
