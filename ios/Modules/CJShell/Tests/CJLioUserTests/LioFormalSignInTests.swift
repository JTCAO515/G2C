import Foundation
import Testing
@testable import CJLioUser

/// #1883 P4: formal sign-in is off unless the build says YES, not in release.on, and the screen module itself never
/// talks to the network or to Apple/Google.
struct LioFormalSignInTests {
    private static let ios = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()

    @Test func theSwitchIsOffUnlessTheBuildSaysYES() {
        #expect(LioFormalSignInFeature.infoKey == "G2CFormalSignInEnabled")
        #expect(LioFormalSignInFeature.enabled(infoValue: "YES"))
        for value: Any? in [nil, "", "NO", "yes", "1", true, 1, "$(G2C_FORMAL_SIGNIN_ENABLED)"] {
            #expect(!LioFormalSignInFeature.enabled(infoValue: value))
        }
    }

    @Test func flagComesFromABuildSettingAndIsNotReleased() throws {
        let plist = try String(contentsOf: Self.ios.appendingPathComponent("App/Info.plist"), encoding: .utf8)
        let project = try String(contentsOf: Self.ios.appendingPathComponent("CJProbeApp.xcodeproj/project.pbxproj"), encoding: .utf8)
        #expect(plist.contains("<key>G2CFormalSignInEnabled</key><string>$(G2C_FORMAL_SIGNIN_ENABLED)</string>"))
        #expect(!project.contains("G2C_FORMAL_SIGNIN_ENABLED"), "off unless the release script passes it")
        let manifestURL = Self.ios.deletingLastPathComponent().appendingPathComponent("tooling/release/app_flags.json")
        let manifest = try #require(JSONSerialization.jsonObject(with: Data(contentsOf: manifestURL)) as? [String: Any])
        let flags = try #require(manifest["flags"] as? [[String: String]])
        #expect(flags.contains(["setting": "G2C_FORMAL_SIGNIN_ENABLED", "plist": "G2CFormalSignInEnabled"]))
        let release = try #require(manifest["release"] as? [String: Any])
        #expect(!((release["on"] as? [String]) ?? []).contains("G2C_FORMAL_SIGNIN_ENABLED"), "default off (ADR-0011 section 8)")
    }

    @Test func localChecksOnlyShapeTheInput() {
        #expect(LioFormalInput.email(" trip@example.com ") == "trip@example.com")
        for bad in ["", "trip", "trip@", "@example.com", "trip@example", "trip@.com", "trip@example.", "a b@c.de", "a@b@c.de"] {
            #expect(LioFormalInput.email(bad) == nil, "\(bad)")
        }
        #expect(LioFormalInput.code("012 345") == "012345")
        for bad in ["", "12345", "1234567", "12a456", "１２３４５６"] { #expect(LioFormalInput.code(bad) == nil, "\(bad)") }
    }

    @Test func refusalsHaveMessagesInBothLanguagesThatNeverSayWhetherACodeWasSent() {
        let all: [LioFormalFailure] = [.denied, .notOpen, .unavailable, .invalidEmail, .invalidCode, .providerUnreachable]
        for failure in all {
            #expect(!failure.message(.english).isEmpty && !failure.message(.chinese).isEmpty)
            #expect(failure.message(.english) != failure.message(.chinese))
        }
    }

    /// Tokens, nonces and network calls belong to the App target; this module only shows pages and calls back.
    @Test func screenModuleHoldsNoNetworkOrProviderCode() throws {
        let sources = Self.ios.appendingPathComponent("Modules/CJShell/Sources/CJLioUser")
        for name in ["LioFormalSignIn.swift", "LioInvitationView.swift"] {
            let text = try String(contentsOf: sources.appendingPathComponent(name), encoding: .utf8)
            for forbidden in ["URLSession", "URLRequest", "AuthenticationServices", "ASAuthorization",
                              "ASWebAuthenticationSession", "UserDefaults", "@AppStorage", "Keychain", "id_token", "nonce"] {
                #expect(!text.contains(forbidden), "\(name): \(forbidden)")
            }
        }
    }
}
