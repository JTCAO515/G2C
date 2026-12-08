import Foundation
import Testing
@testable import G2CDevelopmentConfiguration

/// #2408 App side: the switch that sends CLEANUP-API@1.1 is off by default and registered like the others, and only
/// accounts that signed in with Apple on this device are asked for a fresh Apple authorization when deleting.
struct AppleRevocationTests {
    private static let app = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
    private static let repo = app.deletingLastPathComponent().deletingLastPathComponent()

    @Test func switchIsOnOnlyForYesAndOffInTheRelease() throws {
        #expect(AppleRevocationFeature.infoKey == "G2CAppleRevocationEnabled")
        #expect(AppleRevocationFeature.enabled(infoValue: "YES"))
        for value: Any? in [nil, "", "NO", "yes", "1", true, 1, "$(G2C_APPLE_REVOCATION_ENABLED)"] {
            #expect(!AppleRevocationFeature.enabled(infoValue: value), "\(String(describing: value))")
        }
        let plist = try String(contentsOf: Self.app.appendingPathComponent("Info.plist"), encoding: .utf8)
        #expect(plist.contains("<key>G2CAppleRevocationEnabled</key><string>$(G2C_APPLE_REVOCATION_ENABLED)</string>"))
        let project = try String(contentsOf: Self.app.deletingLastPathComponent()
            .appendingPathComponent("CJProbeApp.xcodeproj/project.pbxproj"), encoding: .utf8)
        #expect(!project.contains("G2C_APPLE_REVOCATION_ENABLED"), "the setting stays unset in the project")
        let manifest = try #require(JSONSerialization.jsonObject(with: Data(contentsOf:
            Self.repo.appendingPathComponent("tooling/release/app_flags.json"))) as? [String: Any])
        let flags = try #require(manifest["flags"] as? [[String: String]])
        #expect(flags.contains(["setting": "G2C_APPLE_REVOCATION_ENABLED", "plist": "G2CAppleRevocationEnabled"]))
        let on = try #require((manifest["release"] as? [String: Any])?["on"] as? [String])
        // Off until the build's server runs #2560 and #2571: an older server refuses @1.1 and the deletion would not confirm.
        #expect(!on.contains("G2C_APPLE_REVOCATION_ENABLED"))
    }

    @Test func onlyRememberedAccountsAreAskedAndForgettingIsExact() throws {
        let suite = "AppleRevocationTests." + UUID().uuidString
        let defaults = try #require(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let accounts = AppleSignInAccounts(defaults: defaults)
        let apple = UUID(), other = UUID()
        #expect(!accounts.contains(apple))
        accounts.remember(apple); accounts.remember(apple)
        #expect(accounts.contains(apple) && !accounts.contains(other))
        #expect(defaults.array(forKey: AppleSignInAccounts.key) as? [String] == [apple.uuidString])
        accounts.forget(other)
        #expect(accounts.contains(apple))
        accounts.forget(apple)
        #expect(!accounts.contains(apple) && defaults.object(forKey: AppleSignInAccounts.key) == nil)
        // Bounded, newest kept; junk entries are ignored rather than trusted.
        let many = (0..<20).map { _ in UUID() }
        many.forEach(accounts.remember)
        #expect(!accounts.contains(many[3]) && accounts.contains(many[4]) && accounts.contains(many[19]))
        defaults.set(["not-a-uuid", other.uuidString], forKey: AppleSignInAccounts.key)
        #expect(accounts.contains(other))
        accounts.remember(apple)
        #expect(defaults.array(forKey: AppleSignInAccounts.key) as? [String] == [other.uuidString, apple.uuidString])
    }
}
